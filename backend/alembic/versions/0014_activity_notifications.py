"""Private notifications and opt-in community activity."""
from alembic import op
import sqlalchemy as sa
revision = '0014_activity_notifications'
down_revision = '0013_community_interactions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('activity_preferences',
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        *[sa.Column(n, sa.Boolean, nullable=False) for n in ('social','reactions','comments','share_reviews','share_collections')])
    op.create_table('notifications',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('recipient_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('subject_id', sa.Integer, nullable=False),
        sa.Column('review_id', sa.Integer, sa.ForeignKey('reviews.id', ondelete='CASCADE'), nullable=True),
        sa.Column('comment_id', sa.Integer, sa.ForeignKey('review_comments.id', ondelete='CASCADE'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read', sa.Boolean, nullable=False), sa.Column('dismissed', sa.Boolean, nullable=False),
        sa.UniqueConstraint('recipient_id','actor_id','kind','subject_id',name='unique_notification_event'),
        sa.CheckConstraint("kind IN ('follow','friend_request','friend_accepted','review_like','comment_like','review_comment','comment_reply')", name='valid_notification_kind'),
        sa.CheckConstraint('recipient_id <> actor_id', name='valid_notification_pair'))
    for key in ('recipient_id','actor_id','review_id','comment_id'):
        op.create_index('ix_notifications_'+key,'notifications',[key])
    op.create_table('activity_events',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('actor_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('review_id', sa.Integer, sa.ForeignKey('reviews.id', ondelete='CASCADE'), nullable=True, unique=True),
        sa.Column('collection_id', sa.Integer, sa.ForeignKey('collections.id', ondelete='CASCADE'), nullable=True, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('(review_id IS NULL) <> (collection_id IS NULL)', name='valid_activity_subject'))
    op.create_index('ix_activity_events_actor_id','activity_events',['actor_id'])


def downgrade():
    for table in ('activity_events','notifications','activity_preferences'):
        op.drop_table(table)
