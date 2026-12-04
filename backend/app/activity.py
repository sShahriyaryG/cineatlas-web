"""Transactional notification writers and live-authorized, opt-in activity reads.

No user-generated review/comment text is copied into either event table.
"""
from datetime import timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, delete, update, or_, case
from sqlalchemy.orm import Session
from .db import get_db
from .models import (ActivityPreferences, ActivityEvent, Notification, User, UserFollow, Friendship,
                     Review, ReviewComment, ReviewReaction, CommentReaction, Collection, Movie, utcnow)
from .security import current_user
from .social_access import blocked, visible_to
from .catalog_lock import lock_catalog

router = APIRouter(prefix='/api')
DEFAULTS = dict(social=True, reactions=True, comments=True, share_reviews=False, share_collections=False, include_followers=False)
CATEGORIES = {'social': ('follow','friend_request','friend_accepted'),
              'reactions': ('review_like','comment_like'), 'comments': ('review_comment','comment_reply')}
CATEGORY = {kind: category for category, kinds in CATEGORIES.items() for kind in kinds}

class Preferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    social: bool
    reactions: bool
    comments: bool
    share_reviews: bool
    share_collections: bool
    include_followers: bool = False

class NotificationAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['read','unread','dismiss']


def preferences(db, uid):
    row = db.get(ActivityPreferences, uid)
    return {key: getattr(row,key) if row else default for key,default in DEFAULTS.items()}


def emit_notification(db, recipient, actor, kind, subject=0, review_id=None, comment_id=None):
    # Call only after authorization, within the originating mutation transaction.
    if recipient is None or recipient == actor or blocked(db, recipient, actor): return
    target = db.get(User, recipient)
    if not target or not target.is_active or not preferences(db,recipient)[CATEGORY[kind]]: return
    db.flush()
    exists = db.scalar(select(Notification).where(Notification.recipient_id==recipient,
        Notification.actor_id==actor,Notification.kind==kind,Notification.subject_id==subject))
    if exists is not None and kind in ('friend_request','friend_accepted'):
        # A new authorized friendship lifecycle reuses the same row.
        exists.created_at=utcnow(); exists.read=False; exists.dismissed=False
    if exists is None:
        db.add(Notification(recipient_id=recipient,actor_id=actor,kind=kind,subject_id=subject,
                            review_id=review_id,comment_id=comment_id))


def emit_review(db, user, review):
    if user.profile_public and preferences(db,user.id)['share_reviews']:
        db.flush(); db.add(ActivityEvent(actor_id=user.id,review_id=review.id))


def emit_collection(db, user, collection):
    db.flush()
    event = db.scalar(select(ActivityEvent).where(ActivityEvent.collection_id==collection.id))
    if not (user.profile_public and collection.is_public and preferences(db,user.id)['share_collections']):
        if event: db.delete(event)
        return
    if event: event.created_at=utcnow()
    else: db.add(ActivityEvent(actor_id=user.id,collection_id=collection.id))


def dismiss_pair(db,a,b):
    db.execute(update(Notification).where(or_(
        (Notification.actor_id==a)&(Notification.recipient_id==b),
        (Notification.actor_id==b)&(Notification.recipient_id==a))).values(dismissed=True))


def cleanup_review_events(db,ids):
    db.execute(delete(Notification).where(Notification.review_id.in_(ids)))
    db.execute(delete(ActivityEvent).where(ActivityEvent.review_id.in_(ids)))


def cleanup_account_events(db,identity):
    db.execute(delete(Notification).where(or_(Notification.actor_id==identity,Notification.recipient_id==identity)))
    db.execute(delete(ActivityEvent).where(ActivityEvent.actor_id==identity))
    db.execute(delete(ActivityPreferences).where(ActivityPreferences.user_id==identity))


def active_visible(db, viewer, uid):
    actor = db.get(User,uid) if uid is not None else None
    return actor if actor and actor.is_active and not blocked(db,viewer.id,uid) else None


def date_out(value):
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def notification_out(db, row, viewer, prefs):
    if not prefs[CATEGORY[row.kind]]: return None
    actor = active_visible(db,viewer,row.actor_id)
    if not actor: return None
    a,b = actor.id,viewer.id
    href = '/community/connections'
    if row.kind=='follow':
        if not db.get(UserFollow,(a,b)): return None
    elif row.kind in ('friend_request','friend_accepted'):
        pair = db.get(Friendship,(min(a,b),max(a,b)))
        if not pair or (row.kind=='friend_request' and (pair.status!='pending' or pair.requester_id!=a)) or (row.kind=='friend_accepted' and (pair.status!='accepted' or pair.requester_id!=b)):
            return None
        if not actor.profile_public or not viewer.profile_public: return None
    else:
        review = db.get(Review,row.review_id) if row.review_id is not None else None
        if not review or review.hidden or not active_visible(db,viewer,review.user_id): return None
        if not db.get(Movie,review.movie_id): return None
        href=f'/movies/{review.movie_id}'
        if row.comment_id is not None:
            c=db.get(ReviewComment,row.comment_id)
            if not c or c.review_id!=review.id or c.hidden or c.deleted or not active_visible(db,viewer,c.user_id): return None
            parent=db.get(ReviewComment,c.parent_id) if c.parent_id else None
            if c.parent_id and (not parent or parent.hidden or (parent.user_id is not None and not active_visible(db,viewer,parent.user_id))): return None
            if row.kind=='comment_like':
                reaction=db.get(CommentReaction,(c.id,a))
                if c.user_id!=b or not reaction or reaction.value!='like': return None
            elif row.kind=='comment_reply':
                if c.user_id!=a or not parent or parent.deleted or parent.user_id!=b: return None
            elif row.kind=='review_comment':
                if c.user_id!=a or review.user_id!=b: return None
        elif row.kind=='review_like':
            reaction=db.get(ReviewReaction,(review.id,a))
            if review.user_id!=b or not reaction or reaction.value!='like': return None
        else: return None
    return dict(id=row.id,kind=row.kind,actor=actor.username,href=href,created_at=date_out(row.created_at),read=row.read)


def visible_notifications(db,user):
    prefs=preferences(db,user.id)
    stmt=visible_to(select(Notification).where(Notification.recipient_id==user.id,Notification.dismissed.is_(False)),Notification.actor_id,user)
    for row in db.scalars(stmt.order_by(Notification.created_at.desc(),Notification.id.desc())):
        item=notification_out(db,row,user,prefs)
        if item: yield item


def page_out(items,page,size):
    return dict(items=items[(page-1)*size:page*size],total=len(items),page=page,size=size)


def lock_user(db,user):
    lock_catalog(db); db.refresh(user)
    if not user.is_active: raise HTTPException(403,'Account suspended')


@router.get('/me/activity/preferences')
def get_preferences(user:User=Depends(current_user),db:Session=Depends(get_db)):
    return preferences(db,user.id)


@router.patch('/me/activity/preferences')
def set_preferences(payload:Preferences,user:User=Depends(current_user),db:Session=Depends(get_db)):
    lock_user(db,user)
    values=payload.model_dump(exclude_unset=True); row=db.get(ActivityPreferences,user.id)
    if not row: db.add(ActivityPreferences(user_id=user.id,**values))
    else:
        for key,value in values.items(): setattr(row,key,value)
    for category,kinds in CATEGORIES.items():
        if not values[category]:
            db.execute(update(Notification).where(Notification.recipient_id==user.id,Notification.kind.in_(kinds)).values(dismissed=True))
    for key,subject in [('share_reviews',ActivityEvent.review_id),('share_collections',ActivityEvent.collection_id)]:
        if not values[key]: db.execute(delete(ActivityEvent).where(ActivityEvent.actor_id==user.id,subject.is_not(None)))
    db.commit(); return preferences(db, user.id)


@router.get('/me/notifications')
def notifications(page:int=Query(1,ge=1,le=100000),size:int=Query(12,ge=1,le=50),unread:bool=False,user:User=Depends(current_user),db:Session=Depends(get_db)):
    items=[x for x in visible_notifications(db,user) if not unread or not x['read']]
    return page_out(items,page,size)


@router.get('/me/notifications/count')
def notification_count(user:User=Depends(current_user),db:Session=Depends(get_db)):
    return {'unread':sum(not x['read'] for x in visible_notifications(db,user))}


@router.post('/me/notifications/read-all')
def read_all(user:User=Depends(current_user),db:Session=Depends(get_db)):
    lock_user(db,user)
    ids=[x['id'] for x in visible_notifications(db,user) if not x['read']]
    # Bounded batches avoid SQL bind limits on large histories.
    for i in range(0,len(ids),500): db.execute(update(Notification).where(Notification.id.in_(ids[i:i+500])).values(read=True))
    db.commit(); return {'ok':True}


@router.patch('/me/notifications/{identity}')
def change_notification(identity:int,payload:NotificationAction,user:User=Depends(current_user),db:Session=Depends(get_db)):
    lock_user(db,user)
    row=db.get(Notification,identity)
    if not row or row.recipient_id!=user.id or row.dismissed or not notification_out(db,row,user,preferences(db,user.id)):
        raise HTTPException(404,'Notification not available')
    if payload.action=='dismiss': row.dismissed=True
    else: row.read=payload.action=='read'
    db.commit(); return {'ok':True}


@router.get('/me/activity')
def activity_feed(page:int=Query(1,ge=1,le=100000),size:int=Query(12,ge=1,le=50),user:User=Depends(current_user),db:Session=Depends(get_db)):
    following = (select(UserFollow.followed_id)
                 .join(ActivityPreferences, ActivityPreferences.user_id == UserFollow.followed_id)
                 .where(UserFollow.follower_id == user.id, ActivityPreferences.include_followers.is_(True)))
    friends=select(case((Friendship.low_id==user.id,Friendship.high_id),else_=Friendship.low_id)).where(
        or_(Friendship.low_id==user.id,Friendship.high_id==user.id),Friendship.status=='accepted')
    stmt=visible_to(select(ActivityEvent).join(User,User.id==ActivityEvent.actor_id).where(
        User.is_active.is_(True),User.profile_public.is_(True),
        or_(ActivityEvent.actor_id.in_(following),ActivityEvent.actor_id.in_(friends))),ActivityEvent.actor_id,user)
    items=[]
    for event in db.scalars(stmt.order_by(ActivityEvent.created_at.desc(),ActivityEvent.id.desc())):
        actor=db.get(User,event.actor_id); prefs=preferences(db,actor.id)
        if event.review_id is not None:
            review=db.get(Review,event.review_id)
            if not prefs['share_reviews'] or not review or review.hidden or review.user_id!=actor.id: continue
            movie=db.get(Movie,review.movie_id)
            if not movie: continue
            kind='review'; title=movie.title; href=f'/movies/{movie.id}'; spoiler=review.spoiler
        else:
            collection=db.get(Collection,event.collection_id)
            if not prefs['share_collections'] or not collection or not collection.is_public or collection.user_id!=actor.id: continue
            kind='collection'; title=collection.title; href=f'/collections/{collection.id}'; spoiler=False
        items.append(dict(id=event.id,kind=kind,actor=actor.display_name or actor.username,actor_id=actor.id,
                          title=title,href=href,spoiler=spoiler,created_at=date_out(event.created_at)))
    return page_out(items,page,size)
