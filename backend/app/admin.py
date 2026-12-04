"""Direct administration, classification reconciliation and compact history."""
from __future__ import annotations
import json
import re
from types import SimpleNamespace
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, func, or_, delete
from .models import WatchedFilm, Collection, CollectionFilm, CommentReport
from .interactions import cleanup_reviews, cleanup_member
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .db import get_db
from .security import require_role, revoke_all
from .models import (User, Movie, Person, Genre, Country, Language, Tag, MovieGenre, MovieLanguage,
    MovieCountry, MovieTag, MovieCertification, PersonNationality, MovieCredit, PersonSource,
    PersonEnrichmentField, PersonMetadata, PersonAlternativeName, PersonMetadataOverride,
    AuthSession, AuthAttempt, Rating, Review, Watchlist, EditSuggestion, Report,
    MovieSource, MovieEnrichmentField, MovieMetadata, MovieAlternativeTitle, MovieSoundtrack,
    MovieQuote, MovieMetadataOverride, Contribution, AdminAudit)
from .catalog_lock import lock_catalog
from .social_access import clear_user
from .models import PersonFollow
from .models import FavoriteGenre, WikidataSyncState
from .catalog import set_movie_genres
from .metadata import label as validate_label
from .contributions import Changes, Entity, snapshot, normalize, difference, dump, apply, friendly_validation
from .audit import log_action, audit_out

router=APIRouter(prefix='/api/admin')
ADMIN=Depends(require_role('admin'))

class CatalogChange(BaseModel):
    changes: Changes
    baseline: dict | None = None

class ConfirmDelete(BaseModel):
    confirmation: Literal['DELETE']

class ClassificationInput(BaseModel):
    name: str=Field(min_length=1,max_length=120)
    code: str | None=Field(default=None,max_length=12)

class MergeInput(BaseModel):
    target_id: int=Field(gt=0)
    confirmation: Literal['MERGE']

class MemberState(BaseModel):
    active: bool

Category=Literal['genres','countries','languages','tags']
CATEGORIES={'genres':Genre,'countries':Country,'languages':Language,'tags':Tag}
LINKS={
    'genres':[(MovieGenre,'genre_id',('movie_id',)),(FavoriteGenre,'genre_id',('user_id',))],
    'countries':[(MovieCountry,'country_id',('movie_id',)),(PersonNationality,'country_id',('person_id',)),(MovieCertification,'country_id',('movie_id','rating'))],
    'languages':[(MovieLanguage,'language_id',('movie_id','kind'))],
    'tags':[(MovieTag,'tag_id',('movie_id',))]
}


def page_of(db,stmt,page,size):
    total=db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    return {'items':list(db.scalars(stmt.offset((page-1)*size).limit(size))), 'total':total}


def normalized_classification(name,code,category):
    try:name=validate_label(name)
    except ValueError as exc:raise HTTPException(422,'Enter a nonempty classification name (at most 120 characters).') from exc
    if category in ('genres','tags'):
        if code:raise HTTPException(422,'Codes are only supported for countries and languages.')
        return name,None
    code=(code or '').strip().upper() if category=='countries' else (code or '').strip().lower()
    if code and not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,11}',code):
        raise HTTPException(422,'Enter a valid classification code (up to 12 letters, digits or hyphens).')
    return name,code or None


def label_of(model,obj):return obj.title if model is Movie else obj.name


@router.get('/overview')
def overview(_user:User=ADMIN, db:Session=Depends(get_db)):
    return {name:db.scalar(select(func.count()).select_from(model)) or 0 for name,model in {
        'movies':Movie,'people':Person,'members':User,'reports':Report,'contributions':Contribution,'audit_events':AdminAudit}.items()} | {
        'suspended':db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(False))) or 0,
        'reports':(db.scalar(select(func.count()).select_from(Report)) or 0)+(db.scalar(select(func.count()).select_from(CommentReport)) or 0),
        'pending_reports':(db.scalar(select(func.count()).select_from(Report).where(Report.status=='pending')) or 0)+(db.scalar(select(func.count()).select_from(CommentReport).where(CommentReport.status=='pending')) or 0),
        'pending_contributions':(db.scalar(select(func.count()).select_from(Contribution).where(Contribution.status=='pending')) or 0)
        +(db.scalar(select(func.count()).select_from(EditSuggestion).where(EditSuggestion.status=='pending')) or 0)}


@router.post('/catalog/{entity}',status_code=201)
def create_catalog(entity:Entity,payload:CatalogChange,user:User=ADMIN,db:Session=Depends(get_db)):
    if payload.baseline is not None:raise HTTPException(422,'New records must not have a catalog baseline.')
    lock_catalog(db)
    normalized=normalize(entity,payload.changes)
    item=SimpleNamespace(entity=entity,target_id=None,baseline=dump({'core':{},'metadata':{},'credits':[]}),changes=dump(normalized))
    try:identity=apply(db,item)
    except (ValueError,ValidationError) as exc:raise HTTPException(422,friendly_validation(exc) if isinstance(exc,ValidationError) else str(exc)) from exc
    log_action(db,user,'catalog.create',entity,identity,normalized['core'].get('title') or normalized['core'].get('name',''),{'changes':normalized})
    try:db.commit()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Catalog relationship or identity conflict') from exc
    return {'id':identity,'entity':entity}


@router.patch('/catalog/{entity}/{identity}')
def update_catalog(entity:Entity,identity:int,payload:CatalogChange,user:User=ADMIN,db:Session=Depends(get_db)):
    if payload.baseline is None:raise HTTPException(422,'Reopen the record to load its latest catalog snapshot.')
    lock_catalog(db)
    actual=snapshot(db,entity,identity)
    if payload.baseline!=actual:raise HTTPException(409,'Catalog changed since you started editing. Reopen the record.')
    normalized=normalize(entity,payload.changes)
    changes=difference(actual,normalized)
    if not (changes['core'] or changes['metadata'] or 'credits' in changes):raise HTTPException(422,'No changes to publish')
    item=SimpleNamespace(entity=entity,target_id=identity,baseline=dump(actual),changes=dump(changes))
    try:apply(db,item)
    except (ValueError,ValidationError) as exc:raise HTTPException(422,friendly_validation(exc) if isinstance(exc,ValidationError) else str(exc)) from exc
    log_action(db,user,'catalog.update',entity,identity,actual['core'].get('title') or actual['core'].get('name',''),{'before':actual,'changes':changes})
    try:db.commit()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Catalog relationship conflict') from exc
    return {'id':identity,'entity':entity}


def delete_movie_data(db,identity):
    # Preserve archived legacy proposals and reports in audit, not as dangling foreign keys.
    reports=db.execute(select(Report).join(Review,Review.id==Report.review_id).where(Review.movie_id==identity)).scalars().all()
    suggestions=db.scalars(select(EditSuggestion).where(EditSuggestion.movie_id==identity)).all()
    archive={'reports':[{'id':r.id,'reason':r.reason,'status':r.status} for r in reports],
             'suggestions':[{'id':s.id,'synopsis':s.synopsis,'reason':s.reason,'status':s.status} for s in suggestions]}
    archive['comment_reports']=cleanup_reviews(db,select(Review.id).where(Review.movie_id==identity),archive=True)
    for r in reports:db.delete(r)
    for s in suggestions:db.delete(s)
    db.flush()
    for model in (Rating,Review,Watchlist,WatchedFilm,CollectionFilm,WikidataSyncState,MovieSource,MovieEnrichmentField,
                  MovieTag,MovieCertification,MovieMetadata,MovieAlternativeTitle,MovieSoundtrack,MovieQuote,
                  MovieMetadataOverride):
        db.execute(delete(model).where(model.movie_id==identity))
    db.delete(db.get(Movie,identity))
    db.flush()
    return archive


@router.delete('/catalog/{entity}/{identity}',status_code=204)
def remove_catalog(entity:Entity,identity:int,confirmation:str=Query(...),user:User=ADMIN,db:Session=Depends(get_db)):
    if confirmation!='DELETE':raise HTTPException(422,'Type DELETE to confirm permanent removal.')
    lock_catalog(db)
    model=Movie if entity=='movie' else Person
    record=db.get(model,identity)
    if record is None:raise HTTPException(404,'Catalog record not found')
    old=snapshot(db,entity,identity)
    label=label_of(model,record)
    if entity=='movie':extra=delete_movie_data(db,identity)
    else:
        extra={}
        for child in (MovieCredit,PersonSource,PersonEnrichmentField,PersonMetadata,PersonAlternativeName,PersonNationality,PersonMetadataOverride,PersonFollow):
            db.execute(delete(child).where(child.person_id==identity))
        db.delete(record);db.flush()
    log_action(db,user,'catalog.delete',entity,identity,label,{'deleted_snapshot':old,**extra})
    db.commit();return Response(status_code=204)


@router.get('/classifications/{category}')
def classifications(category:Category,q:str='',page:int=Query(1,ge=1),size:int=Query(6,ge=1,le=50),user:User=ADMIN,db:Session=Depends(get_db)):
    model=CATEGORIES[category]
    stmt=select(model).where(model.name.ilike('%'+q.strip().replace('%','\\%').replace('_','\\_')+'%',escape='\\')) if q.strip() else select(model)
    data=page_of(db,stmt.order_by(model.name,model.id),page,size)
    return {'items':[{'id':x.id,'name':x.name,'code':getattr(x,'code',None)} for x in data['items']],'total':data['total']}


@router.post('/classifications/{category}',status_code=201)
def add_classification(category:Category,payload:ClassificationInput,user:User=ADMIN,db:Session=Depends(get_db)):
    lock_catalog(db);name,code=normalized_classification(payload.name,payload.code,category)
    model=CATEGORIES[category]
    if db.scalar(select(model.id).where(model.key==name.casefold())):raise HTTPException(409,'Classification already exists')
    item=model(key=name.casefold(),name=name,**({'code':code} if category in ('countries','languages') else {}))
    db.add(item)
    try:db.flush()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Classification name or code already exists') from exc
    log_action(db,user,'classification.create',category,item.id,name,{'code':code});db.commit()
    return {'id':item.id,'name':item.name,'code':code}


@router.patch('/classifications/{category}/{identity}')
def edit_classification(category:Category,identity:int,payload:ClassificationInput,user:User=ADMIN,db:Session=Depends(get_db)):
    lock_catalog(db);model=CATEGORIES[category];item=db.get(model,identity)
    if not item:raise HTTPException(404,'Classification not found')
    name,code=normalized_classification(payload.name,payload.code,category)
    previous={'name':item.name,'code':getattr(item,'code',None)}
    item.name=name;item.key=name.casefold()
    if category in ('countries','languages'):item.code=code
    try:db.flush()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Classification name or code already exists') from exc
    if category=='genres':sync_genre_labels(db,[identity])
    log_action(db,user,'classification.update',category,identity,name,{'before':previous,'after':{'name':name,'code':code}})
    db.commit();return {'id':identity,'name':name,'code':code}


def sync_genre_labels(db,genre_ids):
    mids=set(db.scalars(select(MovieGenre.movie_id).where(MovieGenre.genre_id.in_(genre_ids))))
    for mid in mids:
        movie=db.get(Movie,mid)
        if movie:
            values=list(db.scalars(select(Genre.name).join(MovieGenre,MovieGenre.genre_id==Genre.id).where(MovieGenre.movie_id==mid).order_by(Genre.name)))
            movie.genres=', '.join(values)[:255]


def usage_count(db,category,identity):
    total=0
    for model,field,_ in LINKS[category]:total+=(db.scalar(select(func.count()).select_from(model).where(getattr(model,field)==identity)) or 0)
    return total


@router.delete('/classifications/{category}/{identity}',status_code=204)
def delete_classification(category:Category,identity:int,confirmation:str=Query(...),user:User=ADMIN,db:Session=Depends(get_db)):
    if confirmation!='DELETE':raise HTTPException(422,'Type DELETE to confirm deletion')
    lock_catalog(db);model=CATEGORIES[category];item=db.get(model,identity)
    if not item:raise HTTPException(404,'Classification not found')
    if usage_count(db,category,identity):raise HTTPException(409,'Classification is in use. Merge it or reassign its associations first.')
    label=item.name;db.delete(item)
    log_action(db,user,'classification.delete',category,identity,label)
    db.commit();return Response(status_code=204)


@router.post('/classifications/{category}/{identity}/merge')
def merge_classification(category:Category,identity:int,payload:MergeInput,user:User=ADMIN,db:Session=Depends(get_db)):
    lock_catalog(db);model=CATEGORIES[category]
    source=db.get(model,identity);dest=db.get(model,payload.target_id)
    if not source or not dest:raise HTTPException(404,'Source or destination classification not found')
    if identity==payload.target_id:raise HTTPException(422,'Choose a different destination')
    if category in ('countries','languages') and source.code and dest.code and source.code.casefold()!=dest.code.casefold():
        raise HTTPException(409,'Classification codes conflict; reconcile them before merging')
    moved=0;old_name=source.name;old_ids=[]
    for assoc,field,other_pk in LINKS[category]:
        entries=list(db.scalars(select(assoc).where(getattr(assoc,field)==identity)))
        for row in entries:
            qualifiers={k:getattr(row,k) for k in other_pk}
            if assoc is MovieGenre:old_ids.append(row.movie_id)
            exists_=db.scalar(select(assoc).where(getattr(assoc,field)==dest.id,*[getattr(assoc,k)==v for k,v in qualifiers.items()]))
            if exists_ is None:
                db.add(assoc(**{field:dest.id,**qualifiers}));moved+=1
            db.delete(row)
        db.flush()
    if category=='genres':
        for mid in set(old_ids):
            movie=db.get(Movie,mid)
            if movie:
                values=list(db.scalars(select(Genre.name).join(MovieGenre,MovieGenre.genre_id==Genre.id).where(MovieGenre.movie_id==mid).order_by(Genre.name)))
                movie.genres=', '.join(values)[:255]
    db.delete(source)
    log_action(db,user,'classification.merge',category,dest.id,dest.name,{'source_id':identity,'source_name':old_name,'moved':moved})
    try:db.commit()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Merge conflicts with an existing association') from exc
    return {'id':dest.id,'name':dest.name,'moved':moved}


@router.get('/members')
def members(q:str='',status:Literal['all','active','suspended']='all',page:int=Query(1,ge=1),size:int=Query(6,ge=1,le=50),user:User=ADMIN,db:Session=Depends(get_db)):
    stmt=select(User)
    if q.strip():stmt=stmt.where(or_(User.username.ilike('%'+q.strip()+'%'),User.email.ilike('%'+q.strip()+'%')))
    if status=='active':stmt=stmt.where(User.is_active.is_(True))
    if status=='suspended':stmt=stmt.where(User.is_active.is_(False))
    data=page_of(db,stmt.order_by(User.username,User.id),page,size)
    return {'items':[{'id':x.id,'username':x.username,'email':x.email,'role':x.role,'is_active':x.is_active} for x in data['items']],'total':data['total']}


@router.patch('/members/{identity}/state')
def member_state(identity:int,payload:MemberState,user:User=ADMIN,db:Session=Depends(get_db)):
    lock_catalog(db)
    target=db.get(User,identity)
    if not target:raise HTTPException(404,'Account not found')
    if target.role=='admin' or target.id==user.id:raise HTTPException(403,'Administrator accounts cannot be managed here')
    if target.is_active==payload.active:raise HTTPException(409,'Account already has this status')
    target.is_active=payload.active
    if not payload.active:revoke_all(db,identity)
    log_action(db,user,'member.reactivate' if payload.active else 'member.suspend','user',identity,target.username)
    db.commit();return {'id':identity,'is_active':target.is_active}


@router.delete('/members/{identity}',status_code=204)
def remove_member(identity:int,confirmation:str=Query(...),user:User=ADMIN,db:Session=Depends(get_db)):
    if confirmation!='DELETE':raise HTTPException(422,'Type DELETE to confirm permanent removal')
    lock_catalog(db)
    target=db.get(User,identity)
    if not target:raise HTTPException(404,'Account not found')
    if target.role=='admin' or target.id==user.id:raise HTTPException(403,'Administrator accounts cannot be removed here')
    if target.is_active:raise HTTPException(409,'Suspend the account before removal')
    # Historical synopsis submissions and reports have FK references that should not be silently erased.
    authored_review_ids=select(Review.id).where(Review.user_id==identity)
    if db.scalar(select(Report.id).where(Report.review_id.in_(authored_review_ids)).limit(1)):
        raise HTTPException(409,'Member reviews have report history; keep the account suspended')
    if db.scalar(select(EditSuggestion.id).where(EditSuggestion.user_id==identity).limit(1)) or db.scalar(select(Report.id).where(Report.user_id==identity).limit(1)):
        raise HTTPException(409,'Account has historical proposal or report references; keep it suspended')
    cleanup_member(db,identity)
    db.execute(delete(CollectionFilm).where(CollectionFilm.collection_id.in_(select(Collection.id).where(Collection.user_id==identity))))
    for model in (Rating,Review,Watchlist,WatchedFilm,FavoriteGenre,Collection,AuthSession):
        db.execute(delete(model).where(model.user_id==identity))
    # All reports concerning this person's reviews must remain reviewable; refuse removal.
    # (query above already handles reports authored by the member)
    clear_user(db,identity)
    db.delete(target)
    log_action(db,user,'member.delete','user',identity,target.username)
    try:db.commit()
    except IntegrityError as exc:db.rollback();raise HTTPException(409,'Account has other historical references; keep it suspended') from exc
    return Response(status_code=204)


@router.get('/report-history')
def report_history(status:Literal['all','pending','dismissed','hidden']='all',page:int=Query(1,ge=1),size:int=Query(5,ge=1,le=50),user:User=ADMIN,db:Session=Depends(get_db)):
    stmt=select(Report)
    if status!='all':stmt=stmt.where(Report.status==status)
    data=page_of(db,stmt.order_by(Report.id.desc()),page,size)
    entries=[]
    for r in data['items']:
        rev=db.get(Review,r.review_id)
        movie=db.get(Movie,rev.movie_id) if rev else None
        author=db.get(User,r.user_id)
        entries.append({'id':r.id,'review_id':r.review_id,'review_title':rev.title if rev else 'Review unavailable',
                        'review_body':rev.body if rev else '', 'movie_title':movie.title if movie else 'Movie unavailable',
                        'reported_by':author.username if author else 'Former member','reason':r.reason,'status':r.status})
    return {'items':entries,'total':data['total']}


@router.get('/audit')
def audit(q:str='',action:str='',page:int=Query(1,ge=1),size:int=Query(5,ge=1,le=50),user:User=ADMIN,db:Session=Depends(get_db)):
    stmt=select(AdminAudit)
    if q.strip():
        s='%'+q.strip()+'%';stmt=stmt.where(or_(AdminAudit.actor_name.ilike(s),AdminAudit.label.ilike(s),AdminAudit.action.ilike(s)))
    if action.strip():stmt=stmt.where(AdminAudit.action==action.strip())
    data=page_of(db,stmt.order_by(AdminAudit.id.desc()),page,size)
    return {'items':[audit_out(x) for x in data['items']],'total':data['total']}
