"""Independent watched status and opt-in custom collections."""
from alembic import op
import sqlalchemy as sa

revision = '0011_personal_collections'
down_revision = '0010_community_profiles'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('watched_films',
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('movie_id', sa.Integer, sa.ForeignKey('movies.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_watched_films_movie_id', 'watched_films', ['movie_id'])
    op.create_table('collections',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('description', sa.Text, nullable=False),
        sa.Column('is_public', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_collections_user_id', 'collections', ['user_id'])
    op.create_table('collection_films',
        sa.Column('collection_id', sa.Integer, sa.ForeignKey('collections.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('movie_id', sa.Integer, sa.ForeignKey('movies.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('position', sa.Integer, nullable=False),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('position >= 0', name='valid_collection_position'))
    op.create_index('ix_collection_films_movie_id', 'collection_films', ['movie_id'])


def downgrade():
    op.drop_table('collection_films')
    op.drop_table('collections')
    op.drop_table('watched_films')
