"""Index movie-side rating lookups for catalog cards."""
from alembic import op

revision = '0017_rating_movie_index'
down_revision = '0016_personalized_discovery'
branch_labels = None
depends_on = None


def upgrade():
    # A new database bootstraps the historical ratings table from current metadata.
    op.create_index('ix_ratings_movie_id', 'ratings', ['movie_id'], if_not_exists=True)


def downgrade():
    op.drop_index('ix_ratings_movie_id', table_name='ratings')
