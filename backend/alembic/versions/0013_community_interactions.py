"""Review reactions, threaded comments and comment moderation."""
from alembic import op
import sqlalchemy as sa
revision = '0013_community_interactions'
down_revision = '0012_social_connections'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('review_comments',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('review_id', sa.Integer, sa.ForeignKey('reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('parent_id', sa.Integer, sa.ForeignKey('review_comments.id', ondelete='CASCADE'), nullable=True),
        sa.Column('body', sa.Text, nullable=False),
        *[sa.Column(n, sa.Boolean, nullable=False) for n in ('spoiler','hidden','deleted')],
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True))
    for key in ('review_id','user_id','parent_id'):
        op.create_index('ix_review_comments_'+key, 'review_comments', [key])
    for table, key, target, constraint in (
        ('review_reactions','review_id','reviews','valid_review_reaction'),
        ('comment_reactions','comment_id','review_comments','valid_comment_reaction')):
        op.create_table(table,
            sa.Column(key, sa.Integer, sa.ForeignKey(target+'.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('value', sa.String(7), nullable=False),
            sa.CheckConstraint("value IN ('like','dislike')", name=constraint))
        op.create_index('ix_'+table+'_user_id', table, ['user_id'])
    op.create_table('comment_reports',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('comment_id', sa.Integer, sa.ForeignKey('review_comments.id'), nullable=False),
        sa.Column('reason', sa.Text, nullable=False), sa.Column('body_snapshot', sa.Text, nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.CheckConstraint("status IN ('pending','hidden','dismissed')", name='valid_comment_report_status'))
    for key in ('user_id','comment_id'):
        op.create_index('ix_comment_reports_'+key, 'comment_reports', [key])


def downgrade():
    for table in ('comment_reports','comment_reactions','review_reactions','review_comments'):
        op.drop_table(table)
