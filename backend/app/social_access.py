"""Shared signed-in blocking predicates; guest public access is unchanged."""
from sqlalchemy import select, or_, delete
from .models import UserBlock, UserFollow, Friendship


def blocked_ids(viewer_id):
    return select(UserBlock.blocked_id).where(UserBlock.blocker_id == viewer_id).union(
        select(UserBlock.blocker_id).where(UserBlock.blocked_id == viewer_id))


def visible_to(stmt, column, viewer):
    return stmt.where(column.not_in(blocked_ids(viewer.id))) if viewer is not None else stmt


def blocked(db, a, b):
    return db.get(UserBlock, (a,b)) is not None or db.get(UserBlock, (b,a)) is not None


def clear_pair(db, a, b):
    from .activity import dismiss_pair
    dismiss_pair(db,a,b)
    db.execute(delete(UserFollow).where(or_(
        (UserFollow.follower_id == a) & (UserFollow.followed_id == b),
        (UserFollow.follower_id == b) & (UserFollow.followed_id == a))))
    db.execute(delete(Friendship).where(Friendship.low_id == min(a,b), Friendship.high_id == max(a,b)))


def clear_user(db, identity):
    from .models import PersonFollow
    from .activity import cleanup_account_events
    cleanup_account_events(db,identity)
    for model, a, b in ((UserFollow,UserFollow.follower_id,UserFollow.followed_id),
                        (UserBlock,UserBlock.blocker_id,UserBlock.blocked_id),
                        (Friendship,Friendship.low_id,Friendship.high_id)):
        db.execute(delete(model).where(or_(a==identity,b==identity)))
    db.execute(delete(PersonFollow).where(PersonFollow.user_id==identity))
