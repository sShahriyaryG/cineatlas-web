from io import StringIO
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Movie, MovieSource, MovieMetadataOverride, WikidataSyncState
from app.catalog_sync import sync_snapshot
from ingest_movies import main

HEADER = 'film,title,year,genres,runtime\n'
ROW = 'Q18,Example,2000,Drama,90\n'


def sync(rows, *, apply=True):
    with SessionLocal.begin() as db:
        return sync_snapshot(db, StringIO(HEADER+rows), apply=apply)


def test_preview_insert_refresh_and_idempotence(client):
    assert sync(ROW,apply=False).inserted == 1
    with SessionLocal() as db:
        assert db.get(Movie,1) is None
    assert sync(ROW+ROW).duplicate_input == 1
    changed = ROW.replace('Drama,90','Comedy,97')
    assert sync(changed,apply=False).updated == 1
    with SessionLocal() as db:
        assert db.get(Movie,1).runtime == 90
    assert sync(changed).updated == 1
    assert sync(changed).unchanged == 1
    with SessionLocal() as db:
        movie = db.get(Movie,1)
        assert movie.runtime == 97 and [g.name for g in movie.genre_entries] == ['Comedy']


def test_manual_edits_blanks_and_absent_movies_survive(client):
    sync(ROW+'Q19,Other,2020,Comedy,75\n')
    with SessionLocal.begin() as db:
        movie = db.get(Movie,1)
        movie.runtime = None
        db.add(MovieMetadataOverride(movie_id=1,field='runtime'))
    report = sync(ROW.replace('Drama,90',',102'))
    assert report.conflicts == 1
    with SessionLocal() as db:
        movie = db.get(Movie,1)
        assert movie.runtime is None and movie.genre_entries[0].name == 'Drama'
        assert db.get(Movie,2).runtime == 75


def test_conflicting_input_is_atomic_and_ambiguous_titles_are_skipped(client,tmp_path):
    path = tmp_path/'snapshot.csv'
    path.write_text(HEADER+ROW+ROW.replace(',90',',91'),encoding='utf-8')
    assert main(['sync',str(path),'--apply']) == 1
    with SessionLocal() as db:
        assert db.scalar(select(Movie.id)) is None
    report = sync(ROW+ROW.replace('Q18','Q19'))
    assert report.conflicts == 2 and report.inserted == 0


def test_legacy_link_adoption_and_editorial_divergence(client):
    with SessionLocal.begin() as db:
        movie = Movie(title='Local title',year=2000,runtime=90)
        db.add(movie)
        db.flush()
        db.add(MovieSource(source='wikidata',external_id='Q18',movie_id=movie.id))
    assert sync(ROW.replace('Drama,90',',90')).adopted == 1
    with SessionLocal.begin() as db:
        db.get(Movie,1).runtime = 110
    assert sync(ROW.replace(',90',',92')).conflicts == 1
    with SessionLocal() as db:
        assert db.get(Movie,1).runtime == 110 and db.get(Movie,1).title=='Local title'
        assert db.get(WikidataSyncState,1).runtime == 90
