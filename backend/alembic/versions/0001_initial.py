"""Initial relational schema.

Revision ID: 0001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa
from app.db import Base
from app import models
revision='0001_initial'
down_revision=None
branch_labels=None
depends_on=None

# Pin the initial table set: later models must not be created by this revision.
_INITIAL_TABLES = ('users', 'movies', 'ratings', 'reviews', 'watchlist', 'edit_suggestions', 'reports')

def upgrade():
    # Freeze the original users schema: 0010 adds community columns later.
    op.create_table('users',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('username', sa.String(40), nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('role', sa.String(12), nullable=False),
        sa.Column('bio', sa.Text, nullable=False),
        sa.Column('is_active', sa.Boolean, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_users_username', 'users', ['username'], unique=True)
    op.create_index('ix_users_email', 'users', ['email'], unique=True)
    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables[name] for name in _INITIAL_TABLES if name != 'users'])

def downgrade():
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables[name] for name in _INITIAL_TABLES])
