"""Independent follows, canonical friendships and explicit blocks."""
from alembic import op
import sqlalchemy as sa

revision = '0012_social_connections'
down_revision = '0011_personal_collections'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('allow_friend_requests', sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column('users', sa.Column('relationships_public', sa.Boolean, nullable=False, server_default=sa.false()))
    for table, left, right, check in (
        ('user_follows', 'follower_id', 'followed_id', 'follower_id <> followed_id'),
        ('user_blocks', 'blocker_id', 'blocked_id', 'blocker_id <> blocked_id'),
        ('friendships', 'low_id', 'high_id', 'low_id < high_id'),
        ('person_follows', 'user_id', 'person_id', None),
    ):
        columns = [sa.Column(left, sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
                   sa.Column(right, sa.Integer, sa.ForeignKey(('persons' if table == 'person_follows' else 'users')+'.id', ondelete='CASCADE'), primary_key=True),
                   sa.Column('created_at', sa.DateTime(timezone=True), nullable=False)]
        if check: columns.append(sa.CheckConstraint(check, name='valid_'+table+'_pair'))
        if table == 'friendships':
            columns += [sa.Column('requester_id', sa.Integer, nullable=False), sa.Column('status', sa.String(8), nullable=False),
                        sa.CheckConstraint('requester_id = low_id OR requester_id = high_id', name='valid_friend_requester'),
                        sa.CheckConstraint("status IN ('pending','accepted')", name='valid_friend_status')]
        op.create_table(table, *columns)
        op.create_index('ix_'+table+'_'+right, table, [right])


def downgrade():
    for table in ('person_follows','friendships','user_blocks','user_follows'): op.drop_table(table)
    op.drop_column('users','relationships_public')
    op.drop_column('users','allow_friend_requests')
