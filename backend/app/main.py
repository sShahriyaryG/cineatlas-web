from contextlib import asynccontextmanager
from .recommendations import router as recommendations_router
from datetime import datetime
from typing import Annotated, Literal
from fastapi import FastAPI, Depends, HTTPException, Query, Response, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, EmailStr, ConfigDict, field_validator
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from .db import Base,engine,get_db,PRODUCTION
from functools import lru_cache
from pathlib import Path
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from .release import mount_web
from .models import User,Movie,Rating,Review,Watchlist,EditSuggestion,Report,MovieSource,Genre,MovieGenre,Person,MovieCredit,MovieEnrichmentField,AuthSession,MovieMetadataOverride,PersonMetadataOverride
from .catalog import set_movie_genres, parse_genres
from .catalog_lock import lock_catalog
from .contributions import router as contributions_router
from .admin import router as admin_router
from .profiles import router as profiles_router
from .collections import router as collections_router, ensure_watched, lock_owner
from .social import router as social_router
from .social_access import visible_to
from .activity import router as activity_router, emit_review
from .interactions import router as interactions_router, review_out, review_access, cleanup_reviews, mutation, ReviewEdit
from .models import WatchedFilm, CollectionFilm, WikidataSyncState
from .audit import log_action
from .metadata import (MovieMetadataPatch, PersonMetadataPatch, CreditRole, movie_summary,
    movie_metadata_out, person_metadata_out, apply_movie_metadata, apply_person_metadata,
    sync_legacy_labels, check_legacy_update, MOVIE_EXTENSION_MODELS, record_overrides)
from .directory import Category, people_page, classification_page, filter_options, CLASSIFICATIONS, movie_classifications
from .models import PersonMetadata, MovieCertification, Country
from .search import catalog_page, SearchMode, SortMode, GenreMode
from .security import (hash_password, verify_password, current_user, require_role, authenticate, optional_user,
    issue_session, transport_for, quota, event, active_sessions, revoke_all, now, aware,
    WEB_ORIGINS, _DUMMY_HASH)

@asynccontextmanager
async def lifespan(app):
    if not PRODUCTION:
        Base.metadata.create_all(bind=engine)
    yield
app=FastAPI(title='CineAtlas API',version='0.9.0',lifespan=lifespan, openapi_url=None if PRODUCTION else '/openapi.json')
app.include_router(contributions_router)
app.include_router(admin_router)
app.include_router(recommendations_router)
app.include_router(profiles_router)
app.include_router(collections_router)
app.include_router(social_router)
app.include_router(interactions_router)
app.include_router(activity_router)
app.add_middleware(CORSMiddleware,allow_origins=list(WEB_ORIGINS),allow_credentials=True,allow_methods=['GET','POST','PUT','DELETE','PATCH'],allow_headers=['Authorization','Content-Type','X-Auth-Transport','X-Session-ID'])

@app.middleware('http')
async def prevent_api_caching(request:Request,call_next):
    response=await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control']='no-store'
    return response

class SignUp(BaseModel):
    username: str=Field(min_length=3,max_length=40,pattern=r'^[A-Za-z0-9_]+$')
    email: EmailStr
    password: str=Field(min_length=10,max_length=128)
    remember: bool=False
class Login(BaseModel):
    identifier: str=Field(min_length=1,max_length=255)
    password: str=Field(min_length=1,max_length=128)
    remember: bool=False
class PasswordChange(BaseModel):
    current_password: str=Field(min_length=1,max_length=128)
    new_password: str=Field(min_length=10,max_length=128)
class MovieInput(BaseModel):
    title: str=Field(min_length=1,max_length=240)
    year: int=Field(ge=1888,le=2200)
    genres: str=Field(max_length=4096)
    @field_validator("genres")
    @classmethod
    def valid_genres(cls, value):
        parse_genres(value)
        return value
    synopsis: str=Field(default='',max_length=10000)
    poster_url: str=Field(default='',max_length=600)
    runtime: int | None=Field(default=None,ge=1,le=10000)
    language: str=Field(default='',max_length=100)
    country: str=Field(default='',max_length=100)
    @field_validator('language','country')
    @classmethod
    def valid_legacy_label(cls,value):
        if '\x00' in value: raise ValueError('Invalid label')
        return value
class ScoreInput(BaseModel): score:int=Field(ge=1,le=10)
class ReviewInput(ReviewEdit): pass
class SuggestionInput(BaseModel):
    synopsis:str=Field(min_length=5,max_length=10000)
    reason:str=Field(min_length=5,max_length=1000)
class ReportInput(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True)
    reason:str=Field(min_length=5,max_length=1000)
class ProfileInput(BaseModel): bio:str=Field(max_length=1000)
class UserRoleInput(BaseModel): role:Literal["member", "editor"]

def safe_user(u): return {'id':u.id,'username':u.username,'role':u.role,'bio':u.bio}
def movie_out(db,m,summary=None):
    avg,count=summary if summary is not None else db.execute(select(func.avg(Rating.score),func.count(Rating.id)).where(Rating.movie_id==m.id)).one()
    return {'id':m.id,'title':m.title,'year':m.year,'genres':[g.name for g in m.genre_entries],'synopsis':m.synopsis,'poster_url':m.poster_url,'runtime':m.runtime,'language':m.language,'country':m.country,**movie_summary(m),'average_rating':round(float(avg),1) if avg is not None else None,'rating_count':count}
def movie_cards(db, movie_ids):
    """Fetch card fields and community aggregates for the entire requested set."""
    stmt = (select(Movie, func.avg(Rating.score), func.count(Rating.id))
            .outerjoin(Rating, Rating.movie_id == Movie.id)
            .where(Movie.id.in_(movie_ids)).group_by(Movie.id).order_by(Movie.id))
    return [movie_out(db, movie, (average, count)) for movie, average, count in db.execute(stmt)]


def must_movie(db,id):
    m=db.get(Movie,id)
    if not m:raise HTTPException(404,'Movie not found')
    return m

@app.get('/api/health')
def health():return {'status':'ok'}

@lru_cache(maxsize=1)
def migration_head():
    return ScriptDirectory(str(Path(__file__).resolve().parents[1] / 'alembic')).get_current_head()


@app.get('/api/ready')
def readiness(db:Session=Depends(get_db)):
    try:
        revisions = db.scalars(text('SELECT version_num FROM alembic_version')).all()
    except SQLAlchemyError:
        revisions = []
    if revisions != [migration_head()]:
        raise HTTPException(503, 'Database is not ready')
    return {'status': 'ready'}

@app.post('/api/auth/register',status_code=201)
def register(payload:SignUp,request:Request,response:Response,db:Session=Depends(get_db)):
    transport=transport_for(request)
    quota(db,request,'register')
    u=User(username=payload.username,email=str(payload.email).lower(),password_hash=hash_password(payload.password))
    db.add(u)
    try:
        db.flush()
        result=issue_session(db,u,request,response,transport,payload.remember)
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Username or email already exists')
    return {**result,'user':safe_user(u)}
@app.post('/api/auth/login')
def login(payload:Login,request:Request,response:Response,db:Session=Depends(get_db)):
    transport=transport_for(request)
    quota(db,request,'login',payload.identifier)
    u=db.scalar(select(User).where(or_(User.email==payload.identifier.lower(),User.username==payload.identifier)).with_for_update())
    valid=verify_password(payload.password,u.password_hash if u else _DUMMY_HASH)
    if not u or not u.is_active or not valid:
        event(db,'login_failed');db.commit();raise HTTPException(401,'Invalid credentials')
    return {**issue_session(db,u,request,response,transport,payload.remember),'user':safe_user(u)}
@app.get('/api/auth/me')
def me(user:User=Depends(current_user)):return safe_user(user)
@app.post('/api/auth/logout',status_code=204)
def logout(auth=Depends(authenticate),db:Session=Depends(get_db)):
    session,user=auth
    session.revoked_at=now();event(db,'session_revoked',user.id);db.commit()
    # Do not send a cookie deletion that could overwrite a newer cross-tab login.
    return Response(status_code=204)
@app.get('/api/auth/sessions')
def sessions(auth=Depends(authenticate),db:Session=Depends(get_db)):
    session,user=auth
    return [{'id':s.id,'device':s.device,'transport':s.transport,'created_at':aware(s.created_at),
             'expires_at':aware(s.expires_at),'current':s.id==session.id} for s in active_sessions(db,user.id)]
@app.delete('/api/auth/sessions/{session_id}',status_code=204)
def terminate_session(session_id:str,auth=Depends(authenticate),db:Session=Depends(get_db)):
    session,user=auth
    target=db.get(AuthSession,session_id)
    if not target or target.user_id!=user.id:raise HTTPException(404,'Session not found')
    if target.revoked_at is None:
        target.revoked_at=now();event(db,'session_revoked',user.id);db.commit()
    return Response(status_code=204)
@app.post('/api/auth/logout-all',status_code=204)
def logout_all(auth=Depends(authenticate),db:Session=Depends(get_db)):
    session,user=auth
    user=db.scalar(select(User).where(User.id==user.id).with_for_update().execution_options(populate_existing=True))
    db.refresh(session)
    if not user or not user.is_active or session.revoked_at is not None or aware(session.expires_at)<=now():
        raise HTTPException(401,'Session expired; sign in again')
    revoke_all(db,user.id);event(db,'all_sessions_revoked',user.id);db.commit()
    return Response(status_code=204)
@app.post('/api/auth/password',status_code=204)
def change_password(payload:PasswordChange,request:Request,auth=Depends(authenticate),db:Session=Depends(get_db)):
    session,user=auth
    quota(db,request,'password',str(user.id))
    user=db.scalar(select(User).where(User.id==user.id).with_for_update().execution_options(populate_existing=True))
    db.refresh(session)
    if not user or not user.is_active or session.revoked_at is not None or aware(session.expires_at)<=now():
        raise HTTPException(401,'Session expired; sign in again')
    if not verify_password(payload.current_password,user.password_hash):
        event(db,'password_change_failed',user.id);db.commit();raise HTTPException(400,'Current password is incorrect')
    if payload.new_password==payload.current_password:raise HTTPException(422,'Choose a different password')
    user.password_hash=hash_password(payload.new_password)
    revoke_all(db,user.id,except_id=session.id);event(db,'password_changed',user.id);db.commit()
    return Response(status_code=204)
@app.patch('/api/auth/me')
def update_profile(payload:ProfileInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    user.bio=payload.bio;db.commit();return safe_user(user)

FilterIds = Annotated[list[Annotated[int,Query(ge=1,le=2147483647)]]|None,Query(max_length=20)]
CreditFilters = Annotated[list[str]|None,Query(max_length=20)]

def film_search_options(q:str=Query('',max_length=200),mode:SearchMode='title',
           genre:str=Query('',max_length=512),genres:Annotated[list[str]|None,Query(max_length=20)]=None,
           genre_mode:GenreMode='and',year:int|None=Query(None,ge=1888,le=2200),
           year_min:int|None=Query(None,ge=1888,le=2200),year_max:int|None=Query(None,ge=1888,le=2200),
           rating_min:float|None=Query(None,ge=1,le=10),rating_max:float|None=Query(None,ge=1,le=10),
           sort:SortMode='relevance',page:int=Query(1,ge=1,le=100000),size:int=Query(12,ge=1,le=50),
           language_ids:Annotated[list[Annotated[int,Query(ge=1,le=2147483647)]]|None,Query(max_length=20)]=None,
           country_ids:Annotated[list[Annotated[int,Query(ge=1,le=2147483647)]]|None,Query(max_length=20)]=None,
           tag_ids:Annotated[list[Annotated[int,Query(ge=1,le=2147483647)]]|None,Query(max_length=20)]=None,
           language_mode:GenreMode='and',country_mode:GenreMode='and',tag_mode:GenreMode='and',
           genre_ids:FilterIds=None,exclude_genre_ids:FilterIds=None,exclude_language_ids:FilterIds=None,
           exclude_country_ids:FilterIds=None,exclude_tag_ids:FilterIds=None,
           credit:CreditFilters=None,exclude_credit:CreditFilters=None,credit_mode:GenreMode='and',
           runtime_min:int|None=Query(None,ge=1,le=10080),runtime_max:int|None=Query(None,ge=1,le=10080),
           certification_country:int|None=Query(None,ge=1,le=2147483647),
           certification_rating:str|None=Query(None,min_length=1,max_length=32)):
    def credit_pairs(values):
        pairs=[]
        for item in values or []:
            ident,sep,role=item.partition(':')
            if not sep or not ident.isascii() or not ident.isdecimal() or len(ident)>10 or not 0<int(ident)<=2147483647 or role not in {'any','actor','director','writer','producer','composer','cinematographer','editor','other'}:
                raise HTTPException(422,'Invalid person/role filter')
            pairs.append((int(ident),role))
        return pairs
    if runtime_min is not None and runtime_max is not None and runtime_min>runtime_max:
        raise HTTPException(422,'Minimum runtime must not exceed maximum runtime')
    if certification_rating is not None and certification_country is None:
        raise HTTPException(422,'Certification requires a country')
    labels=[genre,*(genres or [])]
    if any(len(g)>512 or '\x00' in g for g in labels) or '\x00' in q:
        raise HTTPException(422,'Invalid search text or genre label')
    if year_min is not None and year_max is not None and year_min>year_max:
        raise HTTPException(422,'Minimum year must not exceed maximum year')
    if rating_min is not None and rating_max is not None and rating_min>rating_max:
        raise HTTPException(422,'Minimum rating must not exceed maximum rating')
    return dict(q=q,mode=mode,genres=labels,genre_mode=genre_mode,year=year,
        year_min=year_min,year_max=year_max,rating_min=rating_min,rating_max=rating_max,sort=sort,page=page,size=size,
        runtime_min=runtime_min,runtime_max=runtime_max,certification_country=certification_country,certification_rating=certification_rating,
        credits=credit_pairs(credit),excluded_credits=credit_pairs(exclude_credit),credit_mode=credit_mode,
        exclusions={'genres':exclude_genre_ids,'languages':exclude_language_ids,'countries':exclude_country_ids,'tags':exclude_tag_ids},
        classifications={'genres':(genre_ids or [],genre_mode),'languages':(language_ids or [],language_mode),'countries':(country_ids or [],country_mode),'tags':(tag_ids or [],tag_mode)})


def movie_search_result(db, options, scope=None):
    items,total=catalog_page(db,**options,scope=scope)
    return {'items':[movie_out(db,m,(avg,count)) for m,avg,count in items],'total':total,'page':options['page'],'size':options['size']}


@app.get('/api/movies')
def movies(options:dict=Depends(film_search_options),db:Session=Depends(get_db)):
    return movie_search_result(db,options)
@app.get('/api/genres')
def genres(db:Session=Depends(get_db)):
    return list(db.scalars(select(Genre.name).join(MovieGenre).distinct().order_by(Genre.name)))
@app.get('/api/movies/{movie_id}')
def movie_detail(movie_id:int,db:Session=Depends(get_db)):
    return movie_out(db,must_movie(db,movie_id))
@app.post('/api/movies',status_code=201)
def create_movie(payload:MovieInput,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    lock_catalog(db)
    m=Movie(**payload.model_dump(exclude={'genres'}));set_movie_genres(db,m,payload.genres);db.add(m);db.flush()
    sync_legacy_labels(db,m);db.commit();db.refresh(m);return movie_out(db,m)
@app.put('/api/movies/{movie_id}')
def update_movie(movie_id:int,payload:MovieInput,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    lock_catalog(db)
    m=must_movie(db,movie_id)
    values=payload.model_dump(exclude={'genres'})
    for field in ('language','country'):
        if field not in payload.model_fields_set: values[field]=getattr(m,field)
    try: check_legacy_update(m,values['language'],values['country'])
    except ValueError as exc: raise HTTPException(409,str(exc)) from exc
    language_changed=values['language']!=m.language;country_changed=values['country']!=m.country
    fields={k for k in ('synopsis','poster_url','runtime') if values[k]!=getattr(m,k)}
    for k,v in values.items():setattr(m,k,v)
    set_movie_genres(db,m,payload.genres)
    sync_legacy_labels(db,m,language_changed=language_changed,country_changed=country_changed)
    if language_changed:
        fields.add('unspecified_languages')
        if not m.language.strip(): fields.update(('original_language','spoken_languages'))
    if country_changed: fields.add('production_countries')
    record_overrides(db,MovieMetadataOverride,'movie_id',m.id,fields)
    db.commit();return movie_out(db,m)
@app.delete('/api/movies/{movie_id}',status_code=204)
def delete_movie(movie_id:int,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    lock_catalog(db)
    m=must_movie(db,movie_id)
    review_ids=select(Review.id).where(Review.movie_id==movie_id)
    comment_history=cleanup_reviews(db,review_ids,archive=True)
    if comment_history:log_action(db,user,'catalog.movie.delete_comment_reports','movie',movie_id,m.title,{'comment_reports':comment_history})
    db.query(Report).filter(Report.review_id.in_(review_ids)).delete(synchronize_session=False)
    for model in [Rating,Review,Watchlist,WatchedFilm,CollectionFilm,WikidataSyncState,EditSuggestion,MovieSource,MovieEnrichmentField]:db.query(model).filter(model.movie_id==movie_id).delete(synchronize_session=False)
    # Language/country associations have ORM delete-orphan cascades. Explicitly
    # remove the remaining extension rows even in SQLite without FK enforcement.
    for model in MOVIE_EXTENSION_MODELS[2:]: db.query(model).filter(model.movie_id==movie_id).delete(synchronize_session=False)
    db.delete(m);db.commit();return Response(status_code=204)

@app.put('/api/movies/{movie_id}/rating')
def rate(movie_id:int,payload:ScoreInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    lock_owner(db, user)
    must_movie(db,movie_id)
    ensure_watched(db, user.id, movie_id)
    r=db.scalar(select(Rating).where(Rating.user_id==user.id,Rating.movie_id==movie_id))
    if r:r.score=payload.score
    else:db.add(Rating(user_id=user.id,movie_id=movie_id,score=payload.score))
    db.commit();return movie_out(db,must_movie(db,movie_id))
@app.get('/api/movies/{movie_id}/reviews')
def reviews(movie_id:int,sort:Literal['recent','oldest','liked','discussed']='recent',viewer:User|None=Depends(optional_user),db:Session=Depends(get_db)):
    must_movie(db,movie_id)
    items=db.scalars(visible_to(select(Review).options(selectinload(Review.user)).where(Review.movie_id==movie_id,Review.hidden==False),Review.user_id,viewer).order_by(Review.created_at.desc(),Review.id.desc())).all()
    data=[review_out(db,r,viewer) for r in items]
    if sort=='oldest':data.reverse()
    elif sort=='liked':data.sort(key=lambda r:r['likes'],reverse=True)
    elif sort=='discussed':data.sort(key=lambda r:r['comment_count'],reverse=True)
    return data
@app.post('/api/movies/{movie_id}/reviews',status_code=201)
def write_review(movie_id:int,payload:ReviewInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user);must_movie(db,movie_id);r=Review(movie_id=movie_id,user_id=user.id,**payload.model_dump());db.add(r);emit_review(db,user,r);db.commit();return {'id':r.id}
@app.delete('/api/reviews/{review_id}',status_code=204)
def remove_review(review_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user);r=db.get(Review,review_id)
    if not r:raise HTTPException(404,'Review not found')
    if user.id!=r.user_id and user.role!='admin':raise HTTPException(403,'Not authorized')
    if db.scalar(select(Report.id).where(Report.review_id==review_id).limit(1)):raise HTTPException(409,'Review has report history; contact an administrator')
    cleanup_reviews(db,[review_id]);db.delete(r);db.commit();return Response(status_code=204)
@app.post('/api/reviews/{review_id}/reports',status_code=201)
def report_review(review_id:int,payload:ReportInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user);review_access(db,review_id,user)
    r=Report(review_id=review_id,user_id=user.id,reason=payload.reason);db.add(r);db.commit();return {'id':r.id}

@app.get('/api/me/watchlist')
def get_watchlist(user:User=Depends(current_user),db:Session=Depends(get_db)):
    return movie_cards(db, select(Watchlist.movie_id).where(Watchlist.user_id == user.id))
@app.put('/api/me/watchlist/{movie_id}')
def add_watchlist(movie_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    must_movie(db,movie_id)
    if not db.scalar(select(Watchlist).where(Watchlist.user_id==user.id,Watchlist.movie_id==movie_id)):
        db.add(Watchlist(user_id=user.id,movie_id=movie_id));db.commit()
    return {'saved':True}
@app.delete('/api/me/watchlist/{movie_id}')
def del_watchlist(movie_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    w=db.scalar(select(Watchlist).where(Watchlist.user_id==user.id,Watchlist.movie_id==movie_id))
    if w:db.delete(w);db.commit()
    return {'saved':False}
@app.get('/api/me/ratings')
def my_ratings(user:User=Depends(current_user),db:Session=Depends(get_db)):
    # Aggregate community scores once, without exposing another member's personal rating.
    summaries=(select(Rating.movie_id.label('movie_id'),func.avg(Rating.score).label('average'),
                      func.count(Rating.id).label('count')).group_by(Rating.movie_id).subquery())
    rows=db.execute(select(Movie,Rating.score,summaries.c.average,summaries.c.count)
        .join(Rating,Rating.movie_id==Movie.id)
        .join(summaries,summaries.c.movie_id==Movie.id)
        .where(Rating.user_id==user.id).order_by(Movie.title.asc(),Movie.id.asc())).all()
    return [{**movie_out(db,m,(average,count)), 'my_score':score} for m,score,average,count in rows]

@app.post('/api/movies/{movie_id}/suggestions',status_code=201)
def suggest(movie_id:int,payload:SuggestionInput,user:User=Depends(require_role('editor','admin')),db:Session=Depends(get_db)):
    must_movie(db,movie_id)
    s=EditSuggestion(movie_id=movie_id,user_id=user.id,**payload.model_dump());db.add(s);db.commit();return {'id':s.id,'status':s.status}
@app.get('/api/me/suggestions')
def my_suggestions(user:User=Depends(require_role('editor','admin')),db:Session=Depends(get_db)):
    items=db.scalars(select(EditSuggestion).where(EditSuggestion.user_id==user.id).order_by(EditSuggestion.id.desc())).all()
    return [{'id':s.id,'movie_id':s.movie_id,'movie_title':s.movie.title,'synopsis':s.synopsis,'reason':s.reason,'status':s.status} for s in items]

@app.get('/api/admin/users')
def list_users(user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    items=db.scalars(select(User).order_by(User.username)).all()
    return [{'id':u.id,'username':u.username,'email':u.email,'role':u.role,'is_active':u.is_active} for u in items]

@app.patch('/api/admin/users/{user_id}/role')
def change_user_role(user_id:int,payload:UserRoleInput,user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    target=db.get(User,user_id)
    if not target:raise HTTPException(404,'User not found')
    if target.role=='admin':raise HTTPException(409,'Admin accounts must be managed locally')
    if not target.is_active:raise HTTPException(409,'Cannot change an inactive account')
    old_role=target.role
    target.role=payload.role
    log_action(db,user,'member.role','user',target.id,target.username,{'before':old_role,'after':target.role})
    db.commit()
    return {'id':target.id,'username':target.username,'role':target.role}

@app.get('/api/admin/suggestions')
def suggestions(user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    return [{'id':s.id,'movie_id':s.movie_id,'movie_title':s.movie.title,'current_synopsis':s.movie.synopsis,'submitted_by':db.get(User,s.user_id).username,'synopsis':s.synopsis,'reason':s.reason,'status':s.status} for s in db.scalars(select(EditSuggestion).order_by(EditSuggestion.id.desc()))]
@app.post('/api/admin/suggestions/{id}/{decision}')
def decide(id:int,decision:str,user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    lock_catalog(db)
    if decision not in ('approved','rejected'):raise HTTPException(422,'Invalid decision')
    s=db.scalar(select(EditSuggestion).where(EditSuggestion.id==id).with_for_update())
    if not s:raise HTTPException(404,'Suggestion not found')
    if s.status!='pending':raise HTTPException(409,'Already reviewed')
    if s.user_id==user.id:raise HTTPException(403,'A different administrator must review your proposal')
    if decision=='approved':
        must_movie(db,s.movie_id).synopsis=s.synopsis
        record_overrides(db,MovieMetadataOverride,'movie_id',s.movie_id,{'synopsis'})
    s.status=decision
    log_action(db,user,'contribution.'+decision,'synopsis',id,s.movie.title,{'proposal_id':s.id})
    db.commit();return {'status':s.status}
@app.get('/api/admin/reports')
def reports(user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    return [{'id':r.id,'review_id':r.review_id,'review_title':db.get(Review,r.review_id).title,'review_body':db.get(Review,r.review_id).body,'movie_title':db.get(Movie,db.get(Review,r.review_id).movie_id).title,'reported_by':db.get(User,r.user_id).username,'reason':r.reason,'status':r.status} for r in db.scalars(select(Report).order_by(Report.id.desc()))]
@app.post('/api/admin/reports/{id}/{decision}')
def decide_report(id:int,decision:str,user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    mutation(db,user)
    if decision not in ('dismissed','hidden'):raise HTTPException(422,'Invalid decision')
    r=db.get(Report,id)
    if not r:raise HTTPException(404,'Report not found')
    if r.status!='pending':raise HTTPException(409,'Already reviewed')
    if decision=='hidden':db.get(Review,r.review_id).hidden=True
    r.status=decision
    review=db.get(Review,r.review_id)
    log_action(db,user,'report.'+decision,'report',id,review.title if review else 'Review',{'review_id':r.review_id})
    db.commit();return {'status':r.status}
@app.get('/api/admin/stats')
def stats(user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    return {'users':db.scalar(select(func.count(User.id))),'movies':db.scalar(select(func.count(Movie.id))),'reviews':db.scalar(select(func.count(Review.id))),'ratings':db.scalar(select(func.count(Rating.id)))}

class PersonInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=240)
    biography: str = Field(default='', max_length=10000)

class CreditInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    person_id: int = Field(gt=0)
    role: CreditRole
    character: str = Field(default='', max_length=240)

def person_out(person):
    return {'id': person.id, 'name': person.name, 'biography': person.biography}

def credit_out(credit):
    return {'id': credit.id, 'person_id': credit.person_id, 'name': credit.person.name,
            'role': credit.role, 'character': credit.character, 'position': credit.position}

def must_person(db, person_id):
    person = db.get(Person, person_id)
    if not person:
        raise HTTPException(404, 'Person not found')
    return person

@app.get('/api/persons')
def list_persons(q: str = '', page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)):
    stmt = select(Person)
    if q:
        stmt = stmt.where(Person.name.icontains(q, autoescape=True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(Person.name, Person.id).offset((page-1)*size).limit(size))
    return {'items': [person_out(p) for p in items], 'total': total, 'page': page, 'size': size}

@app.get('/api/persons/{person_id}')
def person_detail(person_id: int, db: Session = Depends(get_db)):
    person = must_person(db, person_id)
    credits = db.execute(select(MovieCredit, Movie.title, Movie.year, Movie.poster_url).join(Movie, Movie.id == MovieCredit.movie_id)
                         .where(MovieCredit.person_id == person_id).order_by(Movie.year.desc(), Movie.id, MovieCredit.id))
    return {**person_out(person), 'credits': [dict(movie_id=c.movie_id, title=title, year=year, role=c.role, character=c.character, poster_url=poster_url) for c, title, year, poster_url in credits]}

@app.post('/api/persons', status_code=201)
def create_person(payload: PersonInput, db: Session = Depends(get_db), user: User = Depends(require_role('admin'))):
    lock_catalog(db)
    person = Person(**payload.model_dump())
    db.add(person); db.commit()
    return person_out(person)

@app.put('/api/persons/{person_id}')
def update_person(person_id: int, payload: PersonInput, db: Session = Depends(get_db), user: User = Depends(require_role('admin'))):
    lock_catalog(db)
    person = must_person(db, person_id)
    if person.biography != payload.biography:
        record_overrides(db,PersonMetadataOverride,'person_id',person.id,{'biography'})
    person.name = payload.name; person.biography = payload.biography
    db.commit()
    return person_out(person)

@app.get('/api/movies/{movie_id}/credits')
def movie_credits(movie_id: int, db: Session = Depends(get_db)):
    movie = must_movie(db, movie_id)
    credits = sorted(movie.credits, key=lambda c: (c.role, c.position is None, c.position or 0, c.person.name.casefold(), c.id))
    ids = {c.person_id for c in credits}
    photos = dict(db.execute(select(PersonMetadata.person_id, PersonMetadata.profile_url).where(PersonMetadata.person_id.in_(ids))).all()) if ids else {}
    return [{**credit_out(c), 'profile_url': photos.get(c.person_id)} for c in credits]

@app.post('/api/movies/{movie_id}/credits', status_code=201)
def create_credit(movie_id: int, payload: CreditInput, db: Session = Depends(get_db), user: User = Depends(require_role('admin'))):
    lock_catalog(db)
    must_movie(db, movie_id)
    must_person(db, payload.person_id)
    if payload.role != 'actor' and payload.character:
        raise HTTPException(422, 'Only actors may have a character name')
    credit = MovieCredit(movie_id=movie_id, **payload.model_dump())
    db.add(credit)
    try:
        record_overrides(db,MovieMetadataOverride,'movie_id',movie_id,{'credits_'+payload.role})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Credit already exists or catalog changed')
    return credit_out(credit)

@app.delete('/api/movies/{movie_id}/credits/{credit_id}', status_code=204)
def delete_credit(movie_id: int, credit_id: int, db: Session = Depends(get_db), user: User = Depends(require_role('admin'))):
    lock_catalog(db)
    credit = db.get(MovieCredit, credit_id)
    if not credit or credit.movie_id != movie_id:
        raise HTTPException(404, 'Credit not found')
    record_overrides(db,MovieMetadataOverride,'movie_id',movie_id,{'credits_'+credit.role})
    db.delete(credit); db.commit()
    return Response(status_code=204)


@app.get('/api/movies/{movie_id}/metadata')
def movie_metadata(movie_id:int,db:Session=Depends(get_db)):
    return {**movie_metadata_out(db,must_movie(db,movie_id)), 'classifications': movie_classifications(db,movie_id)}

@app.patch('/api/movies/{movie_id}/metadata')
def update_movie_metadata(movie_id:int,payload:MovieMetadataPatch,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    lock_catalog(db)
    m=must_movie(db,movie_id)
    try:
        apply_movie_metadata(db,m,payload)
        record_overrides(db,MovieMetadataOverride,'movie_id',m.id,payload.model_fields_set)
        db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Catalog changed; reload and retry') from exc
    return {**movie_metadata_out(db,m), 'classifications': movie_classifications(db,m.id)}

@app.get('/api/persons/{person_id}/metadata')
def person_metadata(person_id:int,db:Session=Depends(get_db)):
    return person_metadata_out(db,must_person(db,person_id))

@app.patch('/api/persons/{person_id}/metadata')
def update_person_metadata(person_id:int,payload:PersonMetadataPatch,db:Session=Depends(get_db),user:User=Depends(require_role('admin'))):
    lock_catalog(db)
    p=must_person(db,person_id)
    try:
        apply_person_metadata(db,p,payload)
        record_overrides(db,PersonMetadataOverride,'person_id',p.id,payload.model_fields_set)
        db.commit()
    except ValueError as exc:
        db.rollback();raise HTTPException(422,str(exc)) from exc
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Catalog changed; reload and retry') from exc
    return person_metadata_out(db,p)


DirectorySort = Literal['relevance','name','name_desc','count_desc','count_asc']

@app.get('/api/directory/people')
def directory_people(q: str = Query('', max_length=200), role: CreditRole | None = None,
                     page: int = Query(1, ge=1, le=100000), size: int = Query(24, ge=1, le=50), sort:DirectorySort='name',
                     db: Session = Depends(get_db)):
    if '\x00' in q:
        raise HTTPException(422, 'Invalid search text')
    return people_page(db, q.strip(), role, page, size, sort)


@app.get('/api/directory/classifications/{category}')
def directory_classifications(category: Category, q: str = Query('', max_length=200),
                              page: int = Query(1, ge=1, le=100000), size: int = Query(24, ge=1, le=50), sort:DirectorySort='name',
                              db: Session = Depends(get_db)):
    if '\x00' in q:
        raise HTTPException(422, 'Invalid search text')
    return classification_page(db, category, q.strip(), page, size, sort)


@app.get('/api/directory/filter-options')
def directory_filter_options(db:Session=Depends(get_db)):
    return filter_options(db)


@app.get('/api/directory/classifications/{category}/{classification_id}')
def directory_films(category: Category, classification_id: int,
                    options:dict=Depends(film_search_options), db: Session = Depends(get_db)):
    if not 0 < classification_id <= 2147483647:
        raise HTTPException(404, 'Classification not found')
    model, _, _ = CLASSIFICATIONS[category]
    item = db.get(model, classification_id)
    if item is None:
        raise HTTPException(404, 'Classification not found')
    return {'classification':{'id':item.id,'name':item.name},
            **movie_search_result(db,options,scope=(category,classification_id))}


@app.get('/api/directory/certification-options')
def certification_options(db:Session=Depends(get_db)):
    rows=db.execute(select(Country.id,Country.name,MovieCertification.rating).join(MovieCertification,MovieCertification.country_id==Country.id).distinct().order_by(Country.name,Country.id,MovieCertification.rating))
    return [dict(country_id=i,country=n,rating=r) for i,n,r in rows]


@app.get('/api/search')
def archive_search(q:str=Query(...,min_length=1,max_length=200),db:Session=Depends(get_db)):
    q=' '.join(q.split())
    if not q or '\x00' in q:
        raise HTTPException(422,'Enter a valid search query')
    # Reuse the same catalog/directory queries; preview bounds are fixed.
    options=dict(q=q,mode='title',genres=[],genre_mode='and',year=None,year_min=None,year_max=None,
                 rating_min=None,rating_max=None,sort='relevance',page=1,size=5)
    return {'films':movie_search_result(db,options),
            'people':people_page(db,q,None,1,5,'relevance'),
            **{category:classification_page(db,category,q,1,5,'relevance') for category in CLASSIFICATIONS}}


if PRODUCTION:
    mount_web(app, Path(__file__).resolve().parents[1] / 'web')
