"""add events.event_is_test, for a TEST event used in demos, experiments, and training

A test event gets a practice schedule from the admin page instead of the FIRST
API, and it stays out of the reports unless it is the active event.

Revision ID: a7c3e5f9b1d4
Revises: f2b8d4a6c1e9
Create Date: 2026-12-18 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a7c3e5f9b1d4'
down_revision = 'f2b8d4a6c1e9'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('events') as batch_op:
        batch_op.add_column(sa.Column('event_is_test', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('events') as batch_op:
        batch_op.drop_column('event_is_test')
