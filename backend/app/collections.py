"""Personal lists: existing watchlist and ratings are intentionally independent."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, func, delete
from sqlalchemy.orm import Session
from .db import get_db
from .models import Collection, CollectionFilm, WatchedFilm, Movie, Rating, User
from .security import current_user, optional_user
from .social_access import visible_to
from .catalog_lock import lock_catalog
from .activity import emit_collection
from .models import ActivityEvent

router = APIRouter(prefix='/api', tags=['personal collections'])
MAX_COLLECTIONS = 100
MAX_FILMS = 500
Sort = Literal['position', 'title', 'year', 'added', 'rating']


class CollectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default='', max_length=1000)
    is_public: bool = False

    @field_validator('title', 'description')
    @classmethod
    def no_nul(cls, value):
        if '\x00' in value:
            raise ValueError('Invalid text')
        return value


class MoveInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    direction: Literal['up', 'down']


def lock_owner(db, user):
    # Catalog lock first, consistently with catalog deletion. Account lock serializes
    # writes from different tabs and prevents concurrent duplicates or limit bypass.
    lock_catalog(db)
    owner = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    if not owner or not owner.is_active:
        raise HTTPException(401, 'Account unavailable')


def owned(db, user, identity):
    row = db.scalar(select(Collection).where(Collection.id == identity, Collection.user_id == user.id))
    if row is None:
        raise HTTPException(404, 'Collection not available')
    return row


def public(db, identity, viewer=None):
    row = db.scalar(visible_to(select(Collection).join(User, User.id == Collection.user_id).where(
        Collection.id == identity, Collection.is_public.is_(True), User.profile_public.is_(True), User.is_active.is_(True)), User.id, viewer))
    if row is None:
        raise HTTPException(404, 'Collection not available')
    return row


def require_movie(db, identity):
    if db.get(Movie, identity) is None:
        raise HTTPException(404, 'Film not found')


def summary(db, row):
    films = select(Movie.poster_url).join(CollectionFilm, CollectionFilm.movie_id == Movie.id).where(CollectionFilm.collection_id == row.id)
    return {'id': row.id, 'user_id': row.user_id, 'title': row.title, 'description': row.description,
            'is_public': row.is_public, 'created_at': row.created_at.isoformat(),
            'count': db.scalar(select(func.count()).select_from(CollectionFilm).where(CollectionFilm.collection_id == row.id)),
            'covers': list(db.scalars(films.where(Movie.poster_url != '').order_by(CollectionFilm.position, Movie.id).limit(4)))}


def items_page(db, model, condition, q, year, sort, page, size):
    from .main import movie_out
    stmt = select(Movie, model).join(model, model.movie_id == Movie.id).where(condition)
    if q.strip():
        stmt = stmt.where(Movie.title.icontains(q.strip(), autoescape=True))
    if year is not None:
        stmt = stmt.where(Movie.year == year)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rating = select(func.avg(Rating.score)).where(Rating.movie_id == Movie.id).correlate(Movie).scalar_subquery()
    position = model.position if model is CollectionFilm else model.added_at.desc()
    order = {'position': position, 'title': func.lower(Movie.title), 'year': Movie.year.desc(),
             'added': model.added_at.desc(), 'rating': rating.desc().nulls_last()}[sort]
    rows = db.execute(stmt.order_by(order, Movie.id).offset((page-1)*size).limit(size))
    return {'items': [movie_out(db, movie) for movie, entry in rows], 'total': total, 'page': page, 'size': size}


def page_params(q: str = Query('', max_length=240), year: int | None = Query(None, ge=1888, le=2200),
                sort: Sort = 'position', page: int = Query(1, ge=1, le=100000), size: int = Query(24, ge=1, le=48)):
    return dict(q=q, year=year, sort=sort, page=page, size=size)


@router.get('/me/collections')
def own_collections(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [summary(db, row) for row in db.scalars(select(Collection).where(Collection.user_id == user.id).order_by(Collection.id))]


@router.post('/me/collections', status_code=201)
def create_collection(payload: CollectionInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user)
    if db.scalar(select(func.count()).select_from(Collection).where(Collection.user_id == user.id)) >= MAX_COLLECTIONS:
        raise HTTPException(409, 'Collection limit reached')
    row = Collection(user_id=user.id, **payload.model_dump()); db.add(row); emit_collection(db,user,row); db.commit()
    return summary(db, row)


@router.get('/me/collections/{identity}')
def own_collection(identity: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return summary(db, owned(db, user, identity))


@router.patch('/me/collections/{identity}')
def update_collection(identity: int, payload: CollectionInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user); row = owned(db, user, identity)
    changed=any(getattr(row,key)!=value for key,value in payload.model_dump().items())
    for key, value in payload.model_dump().items(): setattr(row, key, value)
    if changed: emit_collection(db,user,row)
    db.commit(); return summary(db, row)


@router.delete('/me/collections/{identity}', status_code=204)
def delete_collection(identity: int, confirmation: str = Query(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    if confirmation != 'DELETE': raise HTTPException(422, 'Type DELETE to confirm')
    lock_owner(db, user); row = owned(db, user, identity)
    db.execute(delete(ActivityEvent).where(ActivityEvent.collection_id==identity))
    db.execute(delete(CollectionFilm).where(CollectionFilm.collection_id == identity)); db.delete(row); db.commit()
    return Response(status_code=204)


@router.get('/me/collections/{identity}/films')
def own_films(identity: int, params: dict = Depends(page_params), user: User = Depends(current_user), db: Session = Depends(get_db)):
    owned(db, user, identity)
    return items_page(db, CollectionFilm, CollectionFilm.collection_id == identity, **params)


@router.put('/me/collections/{identity}/films/{movie_id}')
def add_film(identity: int, movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user); collection=owned(db, user, identity); require_movie(db, movie_id)
    if not db.get(CollectionFilm, (identity, movie_id)):
        count, last = db.execute(select(func.count(), func.max(CollectionFilm.position)).where(CollectionFilm.collection_id == identity)).one()
        if count >= MAX_FILMS: raise HTTPException(409, 'Collection film limit reached')
        db.add(CollectionFilm(collection_id=identity, movie_id=movie_id, position=(last+1 if last is not None else 0))); emit_collection(db,user,collection); db.commit()
    return {'saved': True}


@router.delete('/me/collections/{identity}/films/{movie_id}')
def remove_film(identity: int, movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user); collection=owned(db, user, identity)
    result=db.execute(delete(CollectionFilm).where(CollectionFilm.collection_id == identity, CollectionFilm.movie_id == movie_id))
    if result.rowcount: emit_collection(db,user,collection)
    db.commit()
    return {'saved': False}


@router.patch('/me/collections/{identity}/films/{movie_id}/position')
def move_film(identity: int, movie_id: int, payload: MoveInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user); owned(db, user, identity)
    rows = list(db.scalars(select(CollectionFilm).where(CollectionFilm.collection_id == identity).order_by(CollectionFilm.position, CollectionFilm.movie_id)))
    index = next((i for i, row in enumerate(rows) if row.movie_id == movie_id), None)
    if index is None: raise HTTPException(404, 'Film not in collection')
    target = index + (-1 if payload.direction == 'up' else 1)
    if 0 <= target < len(rows): rows[index], rows[target] = rows[target], rows[index]
    for i, row in enumerate(rows): row.position = i
    db.commit(); return {'ok': True}


@router.get('/me/watched')
def watched(params: dict = Depends(page_params), user: User = Depends(current_user), db: Session = Depends(get_db)):
    return items_page(db, WatchedFilm, WatchedFilm.user_id == user.id, **params)


def ensure_watched(db, user_id, movie_id):
    if not db.get(WatchedFilm, (user_id, movie_id)):
        db.add(WatchedFilm(user_id=user_id, movie_id=movie_id))


@router.put('/me/watched/{movie_id}')
def mark_watched(movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user); require_movie(db, movie_id)
    ensure_watched(db, user.id, movie_id)
    db.commit()
    return {'watched': True}


@router.delete('/me/watched/{movie_id}')
def unmark_watched(movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_owner(db, user)
    db.execute(delete(WatchedFilm).where(WatchedFilm.user_id == user.id, WatchedFilm.movie_id == movie_id)); db.commit()
    return {'watched': False}


@router.get('/me/library/films/{movie_id}')
def membership(movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_movie(db, movie_id)
    selected = set(db.scalars(select(CollectionFilm.collection_id).where(CollectionFilm.movie_id == movie_id)))
    return {'watched': db.get(WatchedFilm, (user.id, movie_id)) is not None,
            'collections': [{'id': row.id, 'title': row.title, 'saved': row.id in selected} for row in db.scalars(select(Collection).where(Collection.user_id == user.id).order_by(Collection.id))]}


@router.get('/community/members/{user_id}/collections')
def public_collections(user_id: int, viewer: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    if not db.scalar(visible_to(select(User.id).where(User.id == user_id, User.is_active.is_(True), User.profile_public.is_(True)), User.id, viewer)):
        raise HTTPException(404, 'Profile not available')
    rows = db.scalars(visible_to(select(Collection).join(User, User.id == Collection.user_id).where(Collection.user_id == user_id,
        Collection.is_public.is_(True), User.profile_public.is_(True), User.is_active.is_(True)), User.id, viewer).order_by(Collection.id))
    return [summary(db, row) for row in rows]


@router.get('/community/collections/{identity}')
def public_collection(identity: int, viewer: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return summary(db, public(db, identity, viewer))


@router.get('/community/collections/{identity}/films')
def public_films(identity: int, params: dict = Depends(page_params), viewer: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    public(db, identity, viewer)
    return items_page(db, CollectionFilm, CollectionFilm.collection_id == identity, **params)
