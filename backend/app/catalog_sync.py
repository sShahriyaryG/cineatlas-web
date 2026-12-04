"""Reconcile a validated Wikidata snapshot. The caller owns the transaction."""
from collections import Counter
import csv
from dataclasses import dataclass, field
import json

from sqlalchemy import select

from .catalog import parse_genres, set_movie_genres
from .catalog_lock import lock_catalog
from .ingestion import COLUMNS, SOURCE, normalize, title_key
from .models import Movie, MovieSource, MovieMetadataOverride, MovieEnrichmentField, WikidataSyncState


@dataclass
class SyncReport:
    preview: bool
    inserted: int = 0
    updated: int = 0
    adopted: int = 0
    unchanged: int = 0
    conflicts: int = 0
    duplicate_input: int = 0
    changes: list[dict] = field(default_factory=list)


def sync_snapshot(db, stream, *, apply=False):
    reader = csv.DictReader(stream, strict=True)
    headers = reader.fieldnames or []
    if not COLUMNS.issubset(headers) or len(headers) != len(set(headers)):
        raise ValueError('Expected unique CSV headers including film,title,year,genres,runtime')
    report = SyncReport(preview=not apply)
    records = {}
    for line, row in enumerate(reader, 2):
        try:
            if None in row or any(row[k] is None for k in COLUMNS):
                raise ValueError('incorrect number of columns')
            record = normalize(row)
            if record.source_id in records:
                if records[record.source_id] != record:
                    raise ValueError(f'conflicting rows for {record.source_id}')
                report.duplicate_input += 1
            records[record.source_id] = record
        except ValueError as exc:
            raise ValueError(f'CSV line {line}: {exc}') from exc
    if not records:
        raise ValueError('Snapshot contains no films')

    lock_catalog(db)
    titles = {title_key(t, y) for t, y in db.execute(select(Movie.title, Movie.year))}
    incoming_titles = Counter(title_key(r.title, r.year) for r in records.values())
    for record in records.values():
        link = db.get(MovieSource, (SOURCE, record.source_id))
        key = title_key(record.title, record.year)
        incoming_genres = json.dumps(sorted(parse_genres(record.genres))) if record.genres else None
        if link is None:
            if key in titles or incoming_titles[key] > 1:
                report.conflicts += 1
                report.changes.append({'id': record.source_id, 'conflict': 'title/year already present or ambiguous in snapshot'})
                continue
            titles.add(key)
            report.inserted += 1
            report.changes.append({'id': record.source_id, 'insert': record.title})
            if apply:
                movie = Movie(title=record.title, year=record.year, runtime=record.runtime)
                set_movie_genres(db, movie, record.genres)
                db.add(movie)
                db.flush()
                db.add(MovieSource(source=SOURCE, external_id=record.source_id, movie_id=movie.id))
                db.add(WikidataSyncState(movie_id=movie.id, runtime=record.runtime, genre_keys=incoming_genres))
            continue

        movie = db.get(Movie, link.movie_id)
        state = db.get(WikidataSyncState, movie.id)
        current_genres = json.dumps(sorted(g.key for g in movie.genre_entries)) if movie.genre_entries else None
        fields = [('runtime', 'runtime', movie.runtime, record.runtime),
                  ('genres', 'genre_keys', current_genres, incoming_genres)]
        updated, adopted, protected = [], [], []
        for field_name, state_key, current, incoming in fields:
            if incoming is None:
                continue
            previous = getattr(state, state_key, None)
            if (db.get(MovieMetadataOverride, (movie.id, field_name)) or
                    db.scalar(select(MovieEnrichmentField.movie_id).where(
                        MovieEnrichmentField.movie_id == movie.id, MovieEnrichmentField.field == field_name).limit(1))):
                if current != incoming:
                    protected.append(field_name)
                continue
            if (previous is not None and current != previous) or (previous is None and current not in (None, incoming)):
                protected.append(field_name)
                continue
            if current == incoming and previous == incoming:
                continue
            if current == incoming:
                adopted.append(field_name)
            else:
                updated.append(field_name)
            if apply:
                if state is None:
                    state = WikidataSyncState(movie_id=movie.id)
                    db.add(state)
                setattr(state, state_key, incoming)
                if current != incoming:
                    if field_name == 'runtime':
                        movie.runtime = incoming
                    else:
                        set_movie_genres(db, movie, record.genres)
        if updated:
            report.updated += 1
        elif adopted:
            report.adopted += 1
        elif not protected:
            report.unchanged += 1
        if protected:
            report.conflicts += 1
        if updated or adopted or protected:
            report.changes.append({'id': record.source_id, 'update': updated, 'adopt': adopted, 'preserve': protected})
    return report
