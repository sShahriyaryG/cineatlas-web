"""Review discussion and moderation; public reads honor the signed-in block boundary."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, delete, update, func, or_
from sqlalchemy.orm import Session
from .db import get_db
from .models import User, Movie, Review, Report, ReviewComment, ReviewReaction, CommentReaction, CommentReport, utcnow
from .security import current_user, optional_user, require_role
from .social_access import blocked, blocked_ids, visible_to
from .catalog_lock import lock_catalog
from .audit import log_action
from .activity import emit_notification, cleanup_review_events

router = APIRouter(prefix='/api')

class TextInput(BaseModel):
    @field_validator('*',mode='after')
    @classmethod
    def no_nul(cls,value):
        if isinstance(value,str) and "\x00" in value:raise ValueError('Invalid text')
        return value

class ReviewEdit(TextInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1,max_length=140)
    body: str = Field(min_length=5,max_length=5000)
    spoiler: bool = False

class CommentInput(TextInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    body: str = Field(min_length=1,max_length=3000)
    spoiler: bool = False

class NewComment(CommentInput):
    parent_id: int | None = Field(default=None,ge=1)

class ReactionInput(BaseModel):
    value: Literal['like','dislike','none']

class Reason(TextInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    reason: str = Field(min_length=5,max_length=1000)


def mutation(db,user):
    lock_catalog(db)
    # Authentication may have preceded the lock; recheck suspension.
    db.refresh(user)
    if not user.is_active: raise HTTPException(403,'Account suspended')


def review_access(db,identity,viewer):
    r=db.get(Review,identity)
    if not r or r.hidden or (viewer and blocked(db,viewer.id,r.user_id)):
        raise HTTPException(404,'Review not found')
    return r


def comment_access(db,identity,viewer,allow_deleted=False):
    c=db.get(ReviewComment,identity)
    if not c or c.hidden or (c.deleted and not allow_deleted): raise HTTPException(404,'Comment not found')
    review_access(db,c.review_id,viewer)
    if viewer and c.user_id is not None and blocked(db,viewer.id,c.user_id): raise HTTPException(404,'Comment not found')
    if c.parent_id:
        p=db.get(ReviewComment,c.parent_id)
        if not p or p.hidden or (viewer and p.user_id is not None and blocked(db,viewer.id,p.user_id)):
            raise HTTPException(404,'Comment not found')
    return c


def reaction_summary(db,model,key,identity,viewer):
    stmt=visible_to(select(model.value,func.count()).join(User,User.id==model.user_id).where(key==identity,User.is_active.is_(True)),model.user_id,viewer).group_by(model.value)
    counts=dict(db.execute(stmt).all())
    own=db.get(model,(identity,viewer.id)) if viewer else None
    return {'likes':counts.get('like',0),'dislikes':counts.get('dislike',0),'my_reaction':own.value if own else 'none'}


def visible_comments(db,review_id,viewer):
    stmt=select(ReviewComment).where(ReviewComment.review_id==review_id,ReviewComment.hidden.is_(False))
    if viewer: stmt=stmt.where(or_(ReviewComment.user_id.is_(None),ReviewComment.user_id.not_in(blocked_ids(viewer.id))))
    rows=db.scalars(stmt.order_by(ReviewComment.created_at,ReviewComment.id)).all()
    parents={c.id for c in rows if c.parent_id is None}
    return [c for c in rows if c.parent_id is None or c.parent_id in parents]


def review_out(db,r,viewer,owner=False):
    author=r.user
    return {'id':r.id,'username':author.username,'profile_id':r.user_id if author.is_active and author.profile_public else None,
        'title':r.title,'body':r.body,'spoiler':r.spoiler,'created_at':r.created_at.isoformat(),
        'own':bool(viewer and viewer.id==r.user_id),'hidden':r.hidden if owner else False,
        'comment_count':sum(not c.deleted for c in visible_comments(db,r.id,viewer)),
        **reaction_summary(db,ReviewReaction,ReviewReaction.review_id,r.id,viewer)}


def comment_out(db,c,viewer):
    author=db.get(User,c.user_id) if c.user_id is not None else None
    return {'id':c.id,'parent_id':c.parent_id,'username':author.username if author and not c.deleted else None,
        'profile_id':author.id if author and author.is_active and author.profile_public and not c.deleted else None,
        'body':c.body if not c.deleted else '', 'spoiler':c.spoiler if not c.deleted else False,'deleted':c.deleted,
        'created_at':c.created_at.isoformat(),'edited':c.updated_at is not None,
        'own':bool(viewer and c.user_id==viewer.id and not c.deleted),
        **(reaction_summary(db,CommentReaction,CommentReaction.comment_id,c.id,viewer) if not c.deleted else {'likes':0,'dislikes':0,'my_reaction':'none'})}


def set_reaction(db,model,key,identity,user,value,recipient,review_id,comment_id=None):
    old=db.get(model,(identity,user.id))
    changed=old is None or old.value!=value
    if value=='none':
        if old: db.delete(old)
    elif old: old.value=value
    else: db.add(model(**{key.key:identity,'user_id':user.id,'value':value}))
    if value=='like' and changed: emit_notification(db,recipient,user.id,'comment_like' if comment_id else 'review_like',identity,review_id,comment_id)
    db.commit()
    return reaction_summary(db,model,key,identity,user)

@router.put('/reviews/{identity}/reaction')
def react_review(identity:int,payload:ReactionInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); r=review_access(db,identity,user)
    if r.user_id==user.id: raise HTTPException(422,'Cannot react to your own review')
    return set_reaction(db,ReviewReaction,ReviewReaction.review_id,identity,user,payload.value,r.user_id,r.id)

@router.patch('/reviews/{identity}')
def edit_review(identity:int,payload:ReviewEdit,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); r=review_access(db,identity,user)
    if r.user_id!=user.id: raise HTTPException(403,'Not authorized')
    if db.scalar(select(Report.id).where(Report.review_id==identity,Report.status=='pending').limit(1)):raise HTTPException(409,'Review has a pending report; editing is unavailable until moderation')
    for key,value in payload.model_dump().items(): setattr(r,key,value)
    db.commit(); return review_out(db,r,user)

@router.get('/me/reviews')
def my_reviews(page:int=Query(1,ge=1),size:int=Query(10,ge=1,le=50),user:User=Depends(current_user),db:Session=Depends(get_db)):
    stmt=select(Review).where(Review.user_id==user.id)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    items=db.scalars(stmt.order_by(Review.created_at.desc(),Review.id.desc()).offset((page-1)*size).limit(size)).all()
    return {'total':total,'page':page,'size':size,'items':[dict(review_out(db,r,user,owner=True),movie_id=r.movie_id,movie_title=db.get(Movie,r.movie_id).title) for r in items]}

@router.get('/reviews/{identity}/comments')
def comments(identity:int,page:int=Query(1,ge=1),size:int=Query(10,ge=1,le=30),viewer:User|None=Depends(optional_user),db:Session=Depends(get_db)):
    review_access(db,identity,viewer)
    rows=visible_comments(db,identity,viewer)
    roots=[c for c in rows if c.parent_id is None]
    selected=roots[(page-1)*size:page*size]
    return {'total':len(roots),'page':page,'size':size,'items':[dict(comment_out(db,c,viewer),replies=[comment_out(db,x,viewer) for x in rows if x.parent_id==c.id]) for c in selected]}

@router.post('/reviews/{identity}/comments',status_code=201)
def create_comment(identity:int,payload:NewComment,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); review=review_access(db,identity,user)
    parent=None
    if payload.parent_id:
        parent=comment_access(db,payload.parent_id,user)
        if parent.review_id!=identity or parent.parent_id is not None: raise HTTPException(422,'Replies must belong to a top-level comment in this review')
    c=ReviewComment(review_id=identity,user_id=user.id,**payload.model_dump());db.add(c);db.flush()
    if parent and parent.user_id is not None:
        emit_notification(db,parent.user_id,user.id,'comment_reply',c.id,identity,c.id)
    if not parent or parent.user_id!=review.user_id:
        emit_notification(db,review.user_id,user.id,'review_comment',c.id,identity,c.id)
    db.commit()
    return comment_out(db,c,user)

@router.patch('/comments/{identity}')
def edit_comment(identity:int,payload:CommentInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); c=comment_access(db,identity,user)
    if c.user_id!=user.id: raise HTTPException(403,'Not authorized')
    c.body=payload.body;c.spoiler=payload.spoiler;c.updated_at=utcnow();db.commit();return comment_out(db,c,user)

@router.delete('/comments/{identity}',status_code=204)
def delete_comment(identity:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); c=db.get(ReviewComment,identity)
    if not c: raise HTTPException(404,'Comment not found')
    if c.user_id!=user.id: raise HTTPException(403,'Not authorized')
    c.deleted=True;c.body='';c.spoiler=False
    db.execute(delete(CommentReaction).where(CommentReaction.comment_id==identity));db.commit()
    return Response(status_code=204)

@router.put('/comments/{identity}/reaction')
def react_comment(identity:int,payload:ReactionInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); c=comment_access(db,identity,user)
    if c.user_id==user.id: raise HTTPException(422,'Cannot react to your own comment')
    return set_reaction(db,CommentReaction,CommentReaction.comment_id,identity,user,payload.value,c.user_id,c.review_id,c.id)

@router.post('/comments/{identity}/reports',status_code=201)
def report_comment(identity:int,payload:Reason,user:User=Depends(current_user),db:Session=Depends(get_db)):
    mutation(db,user); c=comment_access(db,identity,user)
    if db.scalar(select(CommentReport.id).where(CommentReport.comment_id==identity,CommentReport.user_id==user.id,CommentReport.status=='pending')):
        raise HTTPException(409,'You already have a pending report for this comment')
    r=CommentReport(comment_id=identity,user_id=user.id,reason=payload.reason,body_snapshot=c.body);db.add(r);db.commit();return {'id':r.id}

@router.get('/admin/comment-report-history')
def comment_reports(status:Literal['all','pending','hidden','dismissed']='all',page:int=Query(1,ge=1),size:int=Query(5,ge=1,le=50),user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    stmt=select(CommentReport)
    if status!='all':stmt=stmt.where(CommentReport.status==status)
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    items=[]
    for r in db.scalars(stmt.order_by(CommentReport.id.desc()).offset((page-1)*size).limit(size)):
        c=db.get(ReviewComment,r.comment_id);review=db.get(Review,c.review_id)
        items.append({'id':r.id,'comment_id':c.id,'review_id':review.id,'review_title':'Comment on '+review.title,'review_body':r.body_snapshot,'movie_title':db.get(Movie,review.movie_id).title,'reported_by':db.get(User,r.user_id).username,'reason':r.reason,'status':r.status})
    return {'items':items,'total':total}

@router.post('/admin/comment-reports/{identity}/{decision}')
def decide_comment_report(identity:int,decision:Literal['hidden','dismissed'],user:User=Depends(require_role('admin')),db:Session=Depends(get_db)):
    mutation(db,user);r=db.get(CommentReport,identity)
    if not r:raise HTTPException(404,'Report not found')
    if r.status!='pending':raise HTTPException(409,'Already reviewed')
    if decision=='hidden':db.get(ReviewComment,r.comment_id).hidden=True
    r.status=decision
    log_action(db,user,'comment_report.'+decision,'comment_report',r.id,'Comment report',{'comment_id':r.comment_id})
    db.commit();return {'status':r.status}


def cleanup_reviews(db,ids,archive=False):
    """Explicit deletes also support SQLite test databases without FK enforcement."""
    comments=select(ReviewComment.id).where(ReviewComment.review_id.in_(ids))
    reports=db.scalars(select(CommentReport).where(CommentReport.comment_id.in_(comments))).all()
    if reports and not archive:raise HTTPException(409,'Review has comment report history; contact an administrator')
    history=[{'id':r.id,'comment_id':r.comment_id,'reason':r.reason,'status':r.status,'body_snapshot':r.body_snapshot} for r in reports]
    cleanup_review_events(db,ids)
    db.execute(delete(CommentReport).where(CommentReport.comment_id.in_(comments)))
    db.execute(delete(CommentReaction).where(CommentReaction.comment_id.in_(comments)))
    db.execute(delete(ReviewComment).where(ReviewComment.review_id.in_(ids),ReviewComment.parent_id.is_not(None)))
    db.execute(delete(ReviewComment).where(ReviewComment.review_id.in_(ids)))
    db.execute(delete(ReviewReaction).where(ReviewReaction.review_id.in_(ids)))
    return history


def cleanup_member(db,identity):
    if db.scalar(select(CommentReport.id).where(or_(CommentReport.user_id==identity,CommentReport.comment_id.in_(select(ReviewComment.id).where(ReviewComment.user_id==identity)))).limit(1)):
        raise HTTPException(409,'Account has comment report history; keep it suspended')
    cleanup_reviews(db,select(Review.id).where(Review.user_id==identity))
    db.execute(delete(ReviewReaction).where(ReviewReaction.user_id==identity))
    db.execute(delete(CommentReaction).where(or_(CommentReaction.user_id==identity,CommentReaction.comment_id.in_(select(ReviewComment.id).where(ReviewComment.user_id==identity)))))
    db.execute(update(ReviewComment).where(ReviewComment.user_id==identity).values(user_id=None,body='',spoiler=False,deleted=True))
