"""Social connections; no relationship grants access to private profile content."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func, or_, case, delete
from sqlalchemy.orm import Session
from .db import get_db
from .models import User, UserFollow, Friendship, PersonFollow, UserBlock, Person, Review
from .security import current_user, optional_user
from .catalog_lock import lock_catalog
from .activity import emit_notification
from .social_access import blocked, clear_pair, visible_to

router = APIRouter(prefix='/api', tags=['social connections'])
Kind = Literal['followers','following','friends','incoming','outgoing','blocked','people']
PublicKind = Literal['followers','following','friends']
Action = Literal['follow','unfollow','request','accept','decline','cancel','remove','block','unblock']

class Preferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    allow_friend_requests: bool
    relationships_public: bool

class Change(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Action


def locked_users(db, actor, target_id=None):
    # Same catalog lock used by administrative deletion. Account locks in ID order.
    lock_catalog(db)
    ids = {actor.id} if target_id is None else {actor.id,target_id}
    rows = {u.id:u for u in db.scalars(select(User).where(User.id.in_(ids)).order_by(User.id).with_for_update().execution_options(populate_existing=True))}
    if actor.id not in rows or not rows[actor.id].is_active: raise HTTPException(401,'Account unavailable')
    return rows.get(target_id) if target_id is not None else rows[actor.id]


def public_target(db, identity, viewer):
    target = db.scalar(visible_to(select(User).where(User.id==identity,User.is_active.is_(True),User.profile_public.is_(True)),User.id,viewer))
    if target is None: raise HTTPException(404,'Profile not available')
    return target


def prefs(user):
    return {'allow_friend_requests':user.allow_friend_requests,'relationships_public':user.relationships_public}


def state(db, actor, target):
    if actor.id == target.id: return {'self':True,'following':False,'friendship':'none','can_request':False}
    row = db.get(Friendship, (min(actor.id,target.id),max(actor.id,target.id)))
    friendship = 'none' if row is None else 'friends' if row.status=='accepted' else 'outgoing' if row.requester_id==actor.id else 'incoming'
    return {'self':False,'following':db.get(UserFollow,(actor.id,target.id)) is not None,
            'friendship':friendship,'can_request':target.allow_friend_requests and actor.profile_public}


def peer_stmt(identity, kind):
    if kind=='followers': return select(User).join(UserFollow,UserFollow.follower_id==User.id).where(UserFollow.followed_id==identity)
    if kind=='following': return select(User).join(UserFollow,UserFollow.followed_id==User.id).where(UserFollow.follower_id==identity)
    if kind=='blocked': return select(User).join(UserBlock,UserBlock.blocked_id==User.id).where(UserBlock.blocker_id==identity)
    other = case((Friendship.low_id==identity,Friendship.high_id),else_=Friendship.low_id)
    stmt = select(User).join(Friendship,User.id==other).where(or_(Friendship.low_id==identity,Friendship.high_id==identity))
    if kind=='friends': return stmt.where(Friendship.status=='accepted')
    return stmt.where(Friendship.status=='pending',Friendship.requester_id != identity if kind=='incoming' else Friendship.requester_id==identity)


def public_peers(identity, kind, viewer):
    stmt=peer_stmt(identity,kind).where(User.profile_public.is_(True),User.is_active.is_(True),User.relationships_public.is_(True))
    return visible_to(stmt,User.id,viewer)


def identity_out(user):
    available = user.is_active and user.profile_public
    return {'id':user.id,'username':user.username if user.is_active else 'Unavailable member',
            'display_name':user.display_name if available else '', 'available':available}


def page_of(db, stmt, order, page, size, serializer):
    total=db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows=db.scalars(stmt.order_by(*order).offset((page-1)*size).limit(size))
    return {'items':[serializer(row) for row in rows],'total':total,'page':page,'size':size}


@router.get('/me/social/preferences')
def get_preferences(user:User=Depends(current_user)):
    return prefs(user)

@router.patch('/me/social/preferences')
def update_preferences(payload:Preferences,user:User=Depends(current_user),db:Session=Depends(get_db)):
    owner=locked_users(db,user)
    for key,value in payload.model_dump().items(): setattr(owner,key,value)
    db.commit();return prefs(owner)

@router.get('/community/members/{identity}/social')
def public_social(identity:int,viewer:User|None=Depends(optional_user),db:Session=Depends(get_db)):
    target=public_target(db,identity,viewer)
    counts=None
    if target.relationships_public:
        counts={kind:db.scalar(select(func.count()).select_from(public_peers(identity,kind,viewer).subquery())) for kind in ('followers','following','friends')}
    return {'counts':counts,'relationship':state(db,viewer,target) if viewer else None}

@router.get('/community/members/{identity}/social/{kind}')
def public_list(identity:int,kind:PublicKind,page:int=Query(1,ge=1,le=100000),size:int=Query(12,ge=1,le=48),viewer:User|None=Depends(optional_user),db:Session=Depends(get_db)):
    target=public_target(db,identity,viewer)
    if not target.relationships_public: raise HTTPException(404,'Relationship list not available')
    return page_of(db,public_peers(identity,kind,viewer),(func.lower(User.username),User.id),page,size,identity_out)

@router.get('/me/social/lists/{kind}')
def own_list(kind:Kind,page:int=Query(1,ge=1,le=100000),size:int=Query(12,ge=1,le=48),user:User=Depends(current_user),db:Session=Depends(get_db)):
    if kind=='people':
        stmt=select(Person).join(PersonFollow,PersonFollow.person_id==Person.id).where(PersonFollow.user_id==user.id)
        return page_of(db,stmt,(func.lower(Person.name),Person.id),page,size,lambda p:{'id':p.id,'name':p.name})
    return page_of(db,peer_stmt(user.id,kind),(func.lower(User.username),User.id),page,size,identity_out)

@router.post('/me/social/members/{identity}')
def change_relationship(identity:int,payload:Change,user:User=Depends(current_user),db:Session=Depends(get_db)):
    if identity==user.id: raise HTTPException(422,'Cannot create a relationship with yourself')
    target=locked_users(db,user,identity)
    action=payload.action
    if target is None:
        if action in ('unfollow','unblock'): return {'ok':True}
        if action in ('cancel','decline','remove'): raise HTTPException(409,'Relationship has changed')
        raise HTTPException(404,'Member not available')
    a,b=user.id,identity; pair=(min(a,b),max(a,b))
    row=db.get(Friendship,pair)
    follow=db.get(UserFollow,(a,b))
    if action=='block':
        own_block=db.get(UserBlock,(a,b))
        known=row is not None or follow is not None or db.get(UserFollow,(b,a)) is not None
        discoverable=target.is_active and target.profile_public and not blocked(db,a,b)
        if not (own_block or known or discoverable): raise HTTPException(404,'Member not available')
        if not own_block: db.add(UserBlock(blocker_id=a,blocked_id=b))
        clear_pair(db,a,b)
    elif action=='unblock':
        db.execute(delete(UserBlock).where(UserBlock.blocker_id==a,UserBlock.blocked_id==b))
    elif action=='unfollow':
        if follow: db.delete(follow)
    elif action in ('cancel','decline','remove'):
        allowed=row is not None and ((action=='remove' and row.status=='accepted') or (row.status=='pending' and ((action=='cancel' and row.requester_id==a) or (action=='decline' and row.requester_id==b))))
        if not allowed: raise HTTPException(409,'Relationship has changed')
        db.delete(row)
    else:
        if not target.is_active or not target.profile_public or blocked(db,a,b): raise HTTPException(404,'Member not available')
        if action=='follow':
            if not follow:
                db.add(UserFollow(follower_id=a,followed_id=b)); emit_notification(db,b,a,'follow')
        elif action=='request':
            if not user.profile_public or not target.allow_friend_requests: raise HTTPException(403,'Friend requests not available')
            if row is not None: raise HTTPException(409,'Relationship already exists')
            db.add(Friendship(low_id=pair[0],high_id=pair[1],requester_id=a,status='pending')); emit_notification(db,b,a,'friend_request')
        elif action=='accept':
            if not user.profile_public: raise HTTPException(403,'Make your profile public to accept requests')
            if row is None or row.status!='pending' or row.requester_id!=b: raise HTTPException(409,'No incoming request to accept')
            row.status='accepted'; emit_notification(db,b,a,'friend_accepted')
    db.commit();return {'ok':True}

@router.get('/me/social/people/{identity}')
def person_state(identity:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    if db.get(Person,identity) is None: raise HTTPException(404,'Person not found')
    return {'following':db.get(PersonFollow,(user.id,identity)) is not None}

@router.put('/me/social/people/{identity}')
def follow_person(identity:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    locked_users(db,user)
    if db.get(Person,identity) is None: raise HTTPException(404,'Person not found')
    if not db.get(PersonFollow,(user.id,identity)): db.add(PersonFollow(user_id=user.id,person_id=identity))
    db.commit();return {'following':True}

@router.delete('/me/social/people/{identity}')
def unfollow_person(identity:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    locked_users(db,user)
    db.execute(delete(PersonFollow).where(PersonFollow.user_id==user.id,PersonFollow.person_id==identity))
    db.commit();return {'following':False}


@router.post('/me/social/reviews/{review_id}/block')
def block_review_author(review_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    # A published review is an explicit discovery surface, even for private
    # profiles. Do not expose private account IDs in the review response.
    lock_catalog(db)
    review=db.scalar(visible_to(select(Review).where(Review.id==review_id,Review.hidden.is_(False)),Review.user_id,user))
    if review is None: raise HTTPException(404,'Review not available')
    identity=review.user_id
    if identity==user.id: raise HTTPException(422,'Cannot block yourself')
    target=locked_users(db,user,identity)
    if not target: raise HTTPException(404,'Review not available')
    if not db.get(UserBlock,(user.id,identity)): db.add(UserBlock(blocker_id=user.id,blocked_id=identity))
    clear_pair(db,user.id,identity);db.commit();return {'ok':True}
