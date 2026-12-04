"""Limit feed sharing to accepted friends until the author includes followers."""
import sqlalchemy as sa
from alembic import op

revision = '0015_activity_audience'
down_revision = '0014_activity_notifications'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('activity_preferences', sa.Column(
        'include_followers', sa.Boolean(), nullable=False, server_default=sa.false()
    ))


def downgrade():
    op.drop_column('activity_preferences', 'include_followers')
