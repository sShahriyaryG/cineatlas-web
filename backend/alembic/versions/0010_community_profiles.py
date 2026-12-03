"""Opt-in community identity; existing profiles remain private."""
from alembic import op
import sqlalchemy as sa

revision = '0010_community_profiles'
down_revision = '0009_admin_audit'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('display_name', sa.String(80), nullable=False, server_default=''))
    op.add_column('users', sa.Column('profile_public', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('avatar', sa.LargeBinary(), nullable=True))


def downgrade():
    with op.batch_alter_table('users') as batch:
        batch.drop_column('avatar')
        batch.drop_column('profile_public')
        batch.drop_column('display_name')
