"""schema overhaul step 1: add season field tables and copy 2026 data into them

This migration only ADDS things. Every old column stays, so the original data
can still be checked against the copies (cron/verify_field_backfill.py).
Removing the old columns is a later migration (Step 5 of
docs/schema-migration-plan.md).

What it does, in order:
  1. Deletes duplicate match_data rows (SCHAR's schedule was imported twice),
     keeping the lowest match_id, then adds a unique rule so it can't happen again.
  2. Adds red_total_score / blue_total_score to match_data, and match_id /
     alliance / station to match_team_data.
  3. Creates game_field_schema and the three value tables.
  4. Adds the 17 fields for 2026 to game_field_schema.
  5. Links every scouting report to its match and robot slot.
  6. Copies the 2026 values from the old columns into the value tables,
     converting climb text ('None', 'Level1', ...) to numbers 0-3.

SQLite can't undo half of a migration, so take a copy of the database first.
downgrade() removes everything this adds, but does NOT bring back the deleted
duplicate match_data rows (they were empty copies with no results).

Revision ID: c7e2a9d41f3b
Revises: a1c3e9f2d4b6
Create Date: 2026-12-16 22:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c7e2a9d41f3b'
down_revision = 'a1c3e9f2d4b6'
branch_labels = None
depends_on = None


SEASON_YEAR = 2026

# One row per 2026 field. Columns:
# field_name, label, type, phase, agg, display_order, level, source, api_path, options, score_group, active
CLIMB_OPTIONS = '0=None,1=Level1,2=Level2,3=Level3'
FIELDS_2026 = [
    ('auto_fuel_score', 'Auto Fuel Scored', 'int', 'auto', 'sum', 1, 'report', 'scout', None, None, 'fuel', True),
    ('auto_climb_try', 'Auto Climb Attempted', 'bool', 'auto', 'avg', 2, 'report', 'scout', None, '0=did not attempt,1=attempted', None, True),
    ('auto_traveled', 'Auto Traveled', 'int', 'auto', 'none', 3, 'report', 'scout', None, '0=no motion,1=within alliance zone,2=to neutral zone', None, False),
    ('auto_tower', 'Auto Climb Level (official)', 'int', 'auto', 'avg', 4, 'station', 'official_api', 'autoTowerRobot{station}', CLIMB_OPTIONS, None, True),
    ('teleop_fuel_score', 'Teleop Fuel Scored', 'int', 'teleop', 'sum', 1, 'report', 'scout', None, None, 'fuel', True),
    ('teleop_traveled', 'Teleop Traveled', 'int', 'teleop', 'none', 2, 'report', 'scout', None, '0=no motion,1=within alliance zone,2=to neutral zone,3=to opponent zone', None, False),
    ('endgame_climb_try', 'Endgame Climb Attempted', 'bool', 'endgame', 'avg', 1, 'report', 'scout', None, '0=did not attempt,1=attempted', None, True),
    ('endgame_tower', 'Endgame Climb Level (official)', 'int', 'endgame', 'avg', 2, 'station', 'official_api', 'endGameTowerRobot{station}', CLIMB_OPTIONS, None, True),
    ('strategy_active_scored', 'Active Periods: Scored Fuel', 'bool', 'strategy', 'avg', 1, 'report', 'scout', None, None, None, True),
    ('strategy_active_ferrying', 'Active Periods: Ferried Fuel', 'bool', 'strategy', 'avg', 2, 'report', 'scout', None, None, None, True),
    ('strategy_active_defense', 'Active Periods: Played Defense', 'bool', 'strategy', 'avg', 3, 'report', 'scout', None, None, None, True),
    ('strategy_inactive_scored', 'Inactive Periods: Scored Fuel', 'bool', 'strategy', 'avg', 4, 'report', 'scout', None, None, None, True),
    ('strategy_inactive_ferrying', 'Inactive Periods: Ferried Fuel', 'bool', 'strategy', 'avg', 5, 'report', 'scout', None, None, None, True),
    ('strategy_inactive_defense', 'Inactive Periods: Played Defense', 'bool', 'strategy', 'avg', 6, 'report', 'scout', None, None, None, True),
    ('strategy_defense_actions', 'Defensive Actions', 'int', 'strategy', 'avg', 7, 'report', 'scout', None, None, None, True),
    ('match_beached', 'Got Stuck on Fuel', 'bool', 'match', 'avg', 1, 'report', 'scout', None, None, None, True),
    ('human_fuel_score', 'Human Player Fuel Scored (alliance)', 'int', 'general', 'avg', 1, 'alliance', 'human_form', None, None, None, True),
]

# report-level fields: the old match_team_data column has the same name as the field
REPORT_FIELDS = [f[0] for f in FIELDS_2026 if f[6] == 'report']
TRAVELED_FIELDS = ['auto_traveled', 'teleop_traveled']

# climb text from the FIRST API -> number (see README "Season Notes")
CLIMB_TEXT_TO_NUMBER = {'None': 0, 'Level1': 1, 'Level2': 2, 'Level3': 3}

# Hidden typo reports whose typed match number doesn't exist (see
# docs/schema-migration-plan.md, Decisions). Each entry is only applied when the
# record still has exactly the typed values, so other databases are never mislinked.
# record_id: (event_id, typed match_number, team_number, correct match_number)
MATCH_NUMBER_TYPOS = {
    107: (2, 177, 4083, 17),
    130: (2, 211, 8137, 21),
}

STATIONS = [('red', 1), ('red', 2), ('red', 3), ('blue', 1), ('blue', 2), ('blue', 3)]


# lightweight table definitions for bulk_insert (don't import the app's models:
# they will keep changing after this migration is written)
game_field_schema_table = sa.table(
    'game_field_schema',
    sa.column('event_year', sa.Integer), sa.column('field_name', sa.String),
    sa.column('label', sa.String), sa.column('type', sa.String),
    sa.column('phase', sa.String), sa.column('agg', sa.String),
    sa.column('display_order', sa.Integer), sa.column('level', sa.String),
    sa.column('source', sa.String), sa.column('api_path', sa.String),
    sa.column('options', sa.String), sa.column('score_group', sa.String),
    sa.column('active', sa.Boolean),
)
match_team_field_values_table = sa.table(
    'match_team_field_values',
    sa.column('record_id', sa.Integer), sa.column('field_id', sa.Integer),
    sa.column('value_int', sa.Integer), sa.column('value_bool', sa.Boolean),
)
match_field_values_table = sa.table(
    'match_field_values',
    sa.column('match_id', sa.Integer), sa.column('field_id', sa.Integer),
    sa.column('alliance', sa.String), sa.column('station', sa.Integer),
    sa.column('value_int', sa.Integer),
)


def climb_to_number(value, where):
    if value is None:
        return None
    if value in CLIMB_TEXT_TO_NUMBER:
        return CLIMB_TEXT_TO_NUMBER[value]
    if isinstance(value, int) and 0 <= value <= 3:
        return value  # already a number (for example on a future MySQL copy)
    raise RuntimeError(f'Unknown climb value {value!r} in {where}. Add it to CLIMB_TEXT_TO_NUMBER or fix the data, then run again.')


def traveled_to_number(value, where):
    # The admin edit form saved some empty values as the text 'None'
    if value is None or value == 'None' or value == '':
        return None
    if str(value) in ('0', '1', '2', '3'):
        return int(value)
    raise RuntimeError(f'Unknown traveled value {value!r} in {where}. Fix the data, then run again.')


def remove_duplicate_matches(conn):
    rows = conn.execute(sa.text(
        'SELECT match_id, event_id, match_type, match_number, '
        'red_1_id, red_2_id, red_3_id, blue_1_id, blue_2_id, blue_3_id, red_rp '
        'FROM match_data ORDER BY match_id')).fetchall()
    kept = {}
    to_delete = []
    for row in rows:
        key = (row.event_id, row.match_type, row.match_number)
        if key not in kept:
            kept[key] = row
            continue
        first = kept[key]
        same_teams = tuple(row[4:10]) == tuple(first[4:10])
        if not same_teams or row.red_rp is not None:
            raise RuntimeError(f'match_data {row.match_id} duplicates {first.match_id} but has different teams or has results. Check it by hand before migrating.')
        to_delete.append(row.match_id)
    for match_id in to_delete:
        conn.execute(sa.text('DELETE FROM match_data WHERE match_id = :m'), {'m': match_id})
    print(f' > Deleted {len(to_delete)} duplicate match_data rows')


def link_reports_to_matches(conn):
    matches = {}
    for m in conn.execute(sa.text(
            'SELECT match_id, event_id, match_number, '
            'red_1_id, red_2_id, red_3_id, blue_1_id, blue_2_id, blue_3_id '
            "FROM match_data WHERE match_type = 'Qualification'")).fetchall():
        matches[(m.event_id, m.match_number)] = m

    reports = conn.execute(sa.text(
        'SELECT record_id, event_id, match_number, team_number FROM match_team_data')).fetchall()
    updates = []
    no_match = []
    no_station = []
    for r in reports:
        match_number = r.match_number
        typo = MATCH_NUMBER_TYPOS.get(r.record_id)
        if typo and (r.event_id, r.match_number, r.team_number) == typo[:3]:
            match_number = typo[3]
            print(f' > Record {r.record_id}: typed match {r.match_number} linked to match {match_number}')

        m = matches.get((r.event_id, match_number))
        if m is None:
            no_match.append(r.record_id)
            continue
        alliance = station = None
        slot_teams = [m.red_1_id, m.red_2_id, m.red_3_id, m.blue_1_id, m.blue_2_id, m.blue_3_id]
        for (slot_alliance, slot_station), slot_team in zip(STATIONS, slot_teams):
            if slot_team == r.team_number:
                alliance, station = slot_alliance, slot_station
        if station is None:
            no_station.append(r.record_id)
        updates.append({'r': r.record_id, 'm': m.match_id, 'a': alliance, 's': station})

    if updates:
        conn.execute(sa.text(
            'UPDATE match_team_data SET match_id = :m, alliance = :a, station = :s WHERE record_id = :r'),
            updates)
    print(f' > Linked {len(updates)} reports to a match. No match: {no_match}. Team not in match (no station): {no_station}')


def copy_report_values(conn, field_ids):
    columns = ', '.join(REPORT_FIELDS)
    reports = conn.execute(sa.text(f'SELECT record_id, {columns} FROM match_team_data')).fetchall()
    field_types = {f[0]: f[2] for f in FIELDS_2026}
    new_rows = []
    for r in reports:
        for field_name in REPORT_FIELDS:
            value = getattr(r, field_name)
            where = f'match_team_data record {r.record_id}, {field_name}'
            if field_name in TRAVELED_FIELDS:
                value = traveled_to_number(value, where)
            if value is None:
                continue  # no row means "no data"
            row = {'record_id': r.record_id, 'field_id': field_ids[field_name], 'value_int': None, 'value_bool': None}
            if field_types[field_name] == 'bool':
                if value not in (0, 1):
                    raise RuntimeError(f'Expected 0 or 1 in {where}, found {value!r}')
                row['value_bool'] = bool(value)
            else:
                row['value_int'] = int(value)
            new_rows.append(row)
    op.bulk_insert(match_team_field_values_table, new_rows)
    print(f' > Copied {len(new_rows)} report values')


def copy_match_values(conn, field_ids):
    climb_columns = []
    for alliance, station in STATIONS:
        climb_columns += [f'{alliance}_{station}_auto_climb', f'{alliance}_{station}_endgame_climb']
    matches = conn.execute(sa.text(
        f"SELECT match_id, red_human_score, blue_human_score, {', '.join(climb_columns)} FROM match_data")).fetchall()
    new_rows = []
    for m in matches:
        for alliance, station in STATIONS:
            for field_name, old_column in (('auto_tower', f'{alliance}_{station}_auto_climb'),
                                           ('endgame_tower', f'{alliance}_{station}_endgame_climb')):
                value = climb_to_number(getattr(m, old_column), f'match_data {m.match_id}, {old_column}')
                if value is not None:
                    new_rows.append({'match_id': m.match_id, 'field_id': field_ids[field_name],
                                     'alliance': alliance, 'station': station, 'value_int': value})
        for alliance in ('red', 'blue'):
            value = getattr(m, f'{alliance}_human_score')
            if value is not None:
                new_rows.append({'match_id': m.match_id, 'field_id': field_ids['human_fuel_score'],
                                 'alliance': alliance, 'station': 0, 'value_int': int(value)})
    op.bulk_insert(match_field_values_table, new_rows)
    print(f' > Copied {len(new_rows)} match values')


def upgrade():
    conn = op.get_bind()

    # 1. duplicate matches, then the unique rule and the new total score columns
    remove_duplicate_matches(conn)
    with op.batch_alter_table('match_data', schema=None) as batch_op:
        batch_op.add_column(sa.Column('red_total_score', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('blue_total_score', sa.Integer(), nullable=True))
        batch_op.create_unique_constraint('uq_match_data_event_match', ['event_id', 'match_type', 'match_number'])

    # 2. link columns on scouting reports
    with op.batch_alter_table('match_team_data', schema=None) as batch_op:
        batch_op.add_column(sa.Column('match_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('alliance', sa.String(length=4), nullable=True))
        batch_op.add_column(sa.Column('station', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_match_team_data_match_id', 'match_data', ['match_id'], ['match_id'])

    # 3. new tables
    op.create_table(
        'game_field_schema',
        sa.Column('field_id', sa.Integer(), nullable=False),
        sa.Column('event_year', sa.Integer(), nullable=False),
        sa.Column('field_name', sa.String(length=50), nullable=False),
        sa.Column('label', sa.String(length=100), nullable=False),
        sa.Column('type', sa.String(length=10), nullable=False),
        sa.Column('phase', sa.String(length=20), nullable=False),
        sa.Column('agg', sa.String(length=20), nullable=False),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('level', sa.String(length=10), nullable=False),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('api_path', sa.String(length=100), nullable=True),
        sa.Column('options', sa.String(length=200), nullable=True),
        sa.Column('score_group', sa.String(length=20), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint('field_id'),
        sa.UniqueConstraint('event_year', 'field_name', name='uq_game_field_schema_year_name'),
    )
    op.create_table(
        'match_team_field_values',
        sa.Column('value_id', sa.Integer(), nullable=False),
        sa.Column('record_id', sa.Integer(), nullable=False),
        sa.Column('field_id', sa.Integer(), nullable=False),
        sa.Column('value_int', sa.Integer(), nullable=True),
        sa.Column('value_float', sa.Float(), nullable=True),
        sa.Column('value_bool', sa.Boolean(), nullable=True),
        sa.Column('value_string', sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(['field_id'], ['game_field_schema.field_id']),
        sa.ForeignKeyConstraint(['record_id'], ['match_team_data.record_id']),
        sa.PrimaryKeyConstraint('value_id'),
        sa.UniqueConstraint('record_id', 'field_id', name='uq_match_team_field_values_record_field'),
    )
    op.create_table(
        'match_field_values',
        sa.Column('value_id', sa.Integer(), nullable=False),
        sa.Column('match_id', sa.Integer(), nullable=False),
        sa.Column('field_id', sa.Integer(), nullable=False),
        sa.Column('alliance', sa.String(length=4), nullable=False),
        sa.Column('station', sa.Integer(), nullable=False),
        sa.Column('value_int', sa.Integer(), nullable=True),
        sa.Column('value_float', sa.Float(), nullable=True),
        sa.Column('value_bool', sa.Boolean(), nullable=True),
        sa.Column('value_string', sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(['field_id'], ['game_field_schema.field_id']),
        sa.ForeignKeyConstraint(['match_id'], ['match_data.match_id']),
        sa.PrimaryKeyConstraint('value_id'),
        sa.UniqueConstraint('match_id', 'field_id', 'alliance', 'station', name='uq_match_field_values_match_field_slot'),
    )
    op.create_table(
        'calculated_field_values',
        sa.Column('value_id', sa.Integer(), nullable=False),
        sa.Column('calc_record_id', sa.Integer(), nullable=False),
        sa.Column('field_id', sa.Integer(), nullable=False),
        sa.Column('value_int', sa.Integer(), nullable=True),
        sa.Column('value_float', sa.Float(), nullable=True),
        sa.Column('value_bool', sa.Boolean(), nullable=True),
        sa.Column('value_string', sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(['calc_record_id'], ['calculated_data.record_id']),
        sa.ForeignKeyConstraint(['field_id'], ['game_field_schema.field_id']),
        sa.PrimaryKeyConstraint('value_id'),
        sa.UniqueConstraint('calc_record_id', 'field_id', name='uq_calculated_field_values_calc_field'),
    )

    # 4. the 2026 fields
    op.bulk_insert(game_field_schema_table, [
        dict(zip(['field_name', 'label', 'type', 'phase', 'agg', 'display_order', 'level',
                  'source', 'api_path', 'options', 'score_group', 'active'], f), event_year=SEASON_YEAR)
        for f in FIELDS_2026
    ])
    field_ids = dict(conn.execute(sa.text(
        'SELECT field_name, field_id FROM game_field_schema WHERE event_year = :y'), {'y': SEASON_YEAR}).fetchall())

    # 5. and 6. link reports, then copy values
    link_reports_to_matches(conn)
    copy_report_values(conn, field_ids)
    copy_match_values(conn, field_ids)


def downgrade():
    op.drop_table('calculated_field_values')
    op.drop_table('match_field_values')
    op.drop_table('match_team_field_values')
    op.drop_table('game_field_schema')
    with op.batch_alter_table('match_team_data', schema=None) as batch_op:
        batch_op.drop_constraint('fk_match_team_data_match_id', type_='foreignkey')
        batch_op.drop_column('station')
        batch_op.drop_column('alliance')
        batch_op.drop_column('match_id')
    with op.batch_alter_table('match_data', schema=None) as batch_op:
        batch_op.drop_constraint('uq_match_data_event_match', type_='unique')
        batch_op.drop_column('blue_total_score')
        batch_op.drop_column('red_total_score')
    # the duplicate match_data rows deleted by upgrade() are not restored
