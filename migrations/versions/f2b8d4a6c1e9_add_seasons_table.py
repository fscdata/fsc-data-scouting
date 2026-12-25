"""add the seasons table (year + game name), with 2026 REBUILT

Used for the season drop-down on the team report page. New seasons are added
from SEASON_NAMES in season_fields.py, by a migration like this one or by
`flask seed-fields`.

Revision ID: f2b8d4a6c1e9
Revises: e5a1c9d7f3b2
Create Date: 2026-12-18 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f2b8d4a6c1e9'
down_revision = 'e5a1c9d7f3b2'
branch_labels = None
depends_on = None


def upgrade():
    seasons = op.create_table(
        'seasons',
        sa.Column('season_year', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('season_name', sa.String(length=50), nullable=False),
        sa.PrimaryKeyConstraint('season_year'),
    )
    op.bulk_insert(seasons, [{'season_year': 2026, 'season_name': 'REBUILT'}])


def downgrade():
    op.drop_table('seasons')
