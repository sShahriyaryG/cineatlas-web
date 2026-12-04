"""Owner-only discovery using explicit interests and viewing history."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import blake2b

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .collections import lock_owner
from .db import get_db
from .models import FavoriteGenre, Genre, Movie, MovieCredit, MovieGenre, Person, PersonFollow, Rating, User, WatchedFilm
from .security import current_user

router = APIRouter(prefix='/api/me')


class GenreSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre_ids: list[int] = Field(max_length=100)


@router.get('/favorite-genres')
def genre_choices(user: User = Depends(current_user), db: Session = Depends(get_db)):
    favorites = set(db.scalars(select(FavoriteGenre.genre_id).where(FavoriteGenre.user_id == user.id)))
    choices = db.execute(select(Genre.id, Genre.name).order_by(Genre.name, Genre.id))
    return [dict(id=identity, name=name, selected=identity in favorites) for identity, name in choices]


@router.put('/favorite-genres')
def save_choices(payload: GenreSelection, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user)
    ids = set(payload.genre_ids)
    known = set(db.scalars(select(Genre.id).where(Genre.id.in_(ids))))
    if ids != known:
        raise HTTPException(422, 'One or more selected genres are no longer available')
    db.execute(delete(FavoriteGenre).where(FavoriteGenre.user_id == user.id))
    db.add_all(FavoriteGenre(user_id=user.id, genre_id=g) for g in ids)
    db.commit()
    return genre_choices(user, db)


@router.get('/recommendations')
def recommendations(mix: int = Query(0, ge=0, le=1000000), user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .main import movie_out

    ratings = dict(db.execute(select(Rating.movie_id, Rating.score).where(Rating.user_id == user.id)).all())
    watched = set(db.scalars(select(WatchedFilm.movie_id).where(WatchedFilm.user_id == user.id)))
    favorites = set(db.scalars(select(FavoriteGenre.genre_id).where(FavoriteGenre.user_id == user.id)))
    genres = defaultdict(list)
    for movie_id, genre_id, name in db.execute(select(MovieGenre.movie_id, Genre.id, Genre.name)
                                               .join(Genre, Genre.id == MovieGenre.genre_id).order_by(Genre.name, Genre.id)):
        genres[movie_id].append((genre_id, name))
    affinity = Counter()
    for movie_id in watched | ratings.keys():
        # An explicit score overrides the weaker implicit watched signal.
        score = ratings.get(movie_id)
        weight = 1
        if score is not None:
            weight = score - 5 if score >= 7 or score <= 4 else 0
        for genre_id, _ in genres[movie_id]:
            affinity[genre_id] += weight
    people = defaultdict(list)
    matches = (select(MovieCredit.movie_id, Person.id, Person.name).distinct()
               .join(Person, Person.id == MovieCredit.person_id)
               .join(PersonFollow, PersonFollow.person_id == Person.id)
               .where(PersonFollow.user_id == user.id).order_by(Person.name, Person.id))
    for movie_id, _, name in db.execute(matches):
        people[movie_id].append(name)
    day = datetime.now(timezone.utc).date()
    ranked = []
    for mid in db.scalars(select(Movie.id)):
        if mid in watched or mid in ratings:
            continue
        labels = genres[mid]
        liked = [name for gid, name in labels if gid in favorites]
        history_score = sum(max(-6, min(6, affinity[gid])) for gid, _ in labels)
        score = history_score + 6 * len(liked) + 10 * len(people[mid])
        if people[mid]:
            reason = f'Features {people[mid][0]}, someone you follow.'
        elif liked:
            reason = f'{liked[0]} is one of your favorite genres.'
        elif history_score > 0:
            genre = max(labels, key=lambda g: affinity[g[0]])[1]
            reason = f'{genre} matches your viewing history.'
        else:
            reason = 'Discover a film from the catalog.'
        tie = blake2b(f'{user.id}:{day}:{mid}'.encode(), digest_size=8).digest()
        ranked.append((score, tie, mid, reason))
    ranked.sort(reverse=True)
    # Browse successive groups without repeats before wrapping to the first group.
    pages = (len(ranked) + 7) // 8
    start = (mix % pages) * 8 if pages else 0
    picks = ranked[start:start + 8]
    movies = {m.id: m for m in db.scalars(select(Movie).where(Movie.id.in_([p[2] for p in picks])))}
    return [dict(**movie_out(db, movies[mid]), recommendation_reason=reason,
                 recommendation_pages=pages) for _, _, mid, reason in picks if mid in movies]
