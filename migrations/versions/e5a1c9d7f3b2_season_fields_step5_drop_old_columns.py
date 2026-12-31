"""schema overhaul step 5: remove the old 2026 season columns

Step 1 (c7e2a9d41f3b) copied every season value into the field value tables,
and the code stopped using the old columns in Step 3. This removes them:

  match_team_data: event_id, match_number (the report links to its match by
                   match_id), every 2026 game column, the copy columns
                   (auto_climbed, endgame_climb_level, alliance_human_fuel),
                   and the always-empty calc_auto_score / calc_teleop_score
  match_data:      the 12 climb columns and red/blue_human_score
  calculated_data: event_climb, event_avg_score

BEFORE running this, run cron/verify_field_backfill.py: it compares the new
tables with these old columns, so it can't run after them. Take a copy of the
database first, too.

downgrade() adds the columns back EMPTY. The data is not restored; use the copy.

Revision ID: e5a1c9d7f3b2
Revises: d3f8b1c6e2a7
Create Date: 2026-12-18 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5a1c9d7f3b2'
down_revision = 'd3f8b1c6e2a7'
branch_labels = None
depends_on = None


# table: [(column, type it had)], so downgrade() can add them back
OLD_COLUMNS = {
    'match_team_data': [
        ('event_id', sa.Integer()),
        ('match_number', sa.Integer()),
        ('auto_fuel_score', sa.Integer()),
        ('auto_climb_try', sa.Boolean()),
        ('auto_climbed', sa.Integer()),
        ('auto_traveled', sa.String(50)),
        ('teleop_fuel_score', sa.Integer()),
        ('teleop_traveled', sa.String(50)),
        ('endgame_climb_try', sa.Boolean()),
        ('endgame_climb_level', sa.Integer()),
        ('strategy_active_scored', sa.Boolean()),
        ('strategy_active_ferrying', sa.Boolean()),
        ('strategy_active_defense', sa.Boolean()),
        ('strategy_inactive_scored', sa.Boolean()),
        ('strategy_inactive_ferrying', sa.Boolean()),
        ('strategy_inactive_defense', sa.Boolean()),
        ('strategy_defense_actions', sa.Integer()),
        ('match_beached', sa.Boolean()),
        ('alliance_human_fuel', sa.Integer()),
        ('calc_auto_score', sa.Integer()),
        ('calc_teleop_score', sa.Integer()),
    ],
    'match_data': [
        (f'{alliance}_{station}_{phase}_climb', sa.Integer())
        for phase in ('auto', 'endgame')
        for alliance in ('red', 'blue')
        for station in (1, 2, 3)
    ] + [
        ('red_human_score', sa.Integer()),
        ('blue_human_score', sa.Integer()),
    ],
    'calculated_data': [
        ('event_climb', sa.Integer()),
        ('event_avg_score', sa.Integer()),
    ],
}


def drop_named_foreign_keys(table, columns):
    """Drop named foreign keys on columns about to be removed.

    MySQL won't drop a column that still has a foreign key. SQLite's keys have
    no name, and batch mode leaves them out when it rebuilds the table.
    """
    for fk in sa.inspect(op.get_bind()).get_foreign_keys(table):
        if fk.get('name') and set(fk['constrained_columns']) & set(columns):
            op.drop_constraint(fk['name'], table, type_='foreignkey')


def upgrade():
    for table, columns in OLD_COLUMNS.items():
        names = [name for name, _ in columns]
        drop_named_foreign_keys(table, names)
        with op.batch_alter_table(table) as batch_op:
            for name in names:
                batch_op.drop_column(name)


def downgrade():
    for table, columns in OLD_COLUMNS.items():
        with op.batch_alter_table(table) as batch_op:
            for name, column_type in columns:
                batch_op.add_column(sa.Column(name, column_type, nullable=True))
