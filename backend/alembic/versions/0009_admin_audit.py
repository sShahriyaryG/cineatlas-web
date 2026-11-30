"""Transactional administrative action audit records."""
from alembic import op
import sqlalchemy as sa

revision='0009_admin_audit'
down_revision='0008_contributions'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('admin_audit',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('actor_id',sa.Integer,sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('actor_name',sa.String(40),nullable=False),
        sa.Column('action',sa.String(64),nullable=False),
        sa.Column('entity',sa.String(40),nullable=False),
        sa.Column('target_id',sa.Integer),
        sa.Column('label',sa.String(240),nullable=False),
        sa.Column('details',sa.Text,nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_admin_audit_created_at','admin_audit',['created_at'])
    op.create_index('ix_admin_audit_action','admin_audit',['action'])

def downgrade():
    op.drop_table('admin_audit')
