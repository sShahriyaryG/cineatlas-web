"""Private favorite genres and last accepted Wikidata field values."""
from alembic import op
import sqlalchemy as sa

revision = '0016_personalized_discovery'
down_revision = '0015_activity_audience'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('favorite_genres',
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('genre_id', sa.Integer, sa.ForeignKey('genres.id', ondelete='CASCADE'), primary_key=True))
    op.create_table('wikidata_sync_state',
        sa.Column('movie_id', sa.Integer, sa.ForeignKey('movies.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('runtime', sa.Integer, nullable=True),
        sa.Column('genre_keys', sa.Text, nullable=True))


def downgrade():
    op.drop_table('wikidata_sync_state')
    op.drop_table('favorite_genres')
