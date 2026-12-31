"""Check that schema overhaul Step 1 (migration c7e2a9d41f3b) copied the data correctly.

Run it after `flask db upgrade`, before trusting the new tables:

    python cron/verify_field_backfill.py
    python cron/verify_field_backfill.py --original instance/scouting_fixed.db

It works out every expected value again from the OLD columns (which Step 1
leaves in place) and compares it with the NEW tables. It's written separately
from the migration on purpose, so a mistake in one doesn't hide in the other.

With --original (an untouched copy of the database from before the migration),
it also checks that every original column of every original table is unchanged.

Prints each problem and ends with a total. 0 problems = pass. It only reads.

Step 5 (migration e5a1c9d7f3b2) removes the old columns, so run this BEFORE it:
    flask db upgrade d3f8b1c6e2a7
    python cron/verify_field_backfill.py --original <untouched copy>
    flask db upgrade
"""
import argparse
import os
import sys

from sqlalchemy import create_engine, inspect, text

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SEASON_YEAR = 2026
CLIMB_TEXT_TO_NUMBER = {'None': 0, 'Level1': 1, 'Level2': 2, 'Level3': 3}
BOOL_REPORT_FIELDS = [
    'auto_climb_try', 'endgame_climb_try',
    'strategy_active_scored', 'strategy_active_ferrying', 'strategy_active_defense',
    'strategy_inactive_scored', 'strategy_inactive_ferrying', 'strategy_inactive_defense',
    'match_beached',
]
INT_REPORT_FIELDS = ['auto_fuel_score', 'teleop_fuel_score', 'strategy_defense_actions']
TRAVELED_REPORT_FIELDS = ['auto_traveled', 'teleop_traveled']
STATIONS = [('red', 1), ('red', 2), ('red', 3), ('blue', 1), ('blue', 2), ('blue', 3)]

# known exceptions, decided in docs/schema-migration-plan.md
REPORTS_WITHOUT_MATCH = {1, 5}               # WEEK0 test records
TYPO_MATCH_NUMBERS = {107: 17, 130: 21}      # record_id: correct match_number (event 2)

problems = []


def problem(message):
    problems.append(message)
    print(f' ! {message}')


def expected_climb(value):
    if value is None:
        return None
    return CLIMB_TEXT_TO_NUMBER.get(value, value)


def expected_traveled(value):
    if value is None or value in ('None', ''):
        return None
    return int(value)


def check_matches(conn):
    duplicates = conn.execute(text(
        'SELECT event_id, match_type, match_number, COUNT(*) AS n FROM match_data '
        'GROUP BY event_id, match_type, match_number HAVING COUNT(*) > 1')).fetchall()
    for d in duplicates:
        problem(f'match_data still has {d.n} rows for event {d.event_id} {d.match_type} match {d.match_number}')
    events_2026 = [e for (e,) in conn.execute(text('SELECT event_id FROM events WHERE event_year = :y'), {'y': SEASON_YEAR})]
    if events_2026:
        filled = conn.execute(text(
            'SELECT COUNT(*) FROM match_data WHERE (red_total_score IS NOT NULL OR blue_total_score IS NOT NULL) '
            f"AND event_id IN ({','.join(str(e) for e in events_2026)})")).scalar()
        if filled:
            problem(f'{filled} 2026 matches have a total score; 2026 totals should stay empty')
    print(f' > match_data: {len(duplicates)} duplicate groups')


def check_report_links(conn):
    matches = {m.match_id: m for m in conn.execute(text('SELECT * FROM match_data')).fetchall()}
    reports = conn.execute(text(
        'SELECT record_id, event_id, match_number, team_number, match_id, alliance, station FROM match_team_data')).fetchall()
    no_station = []
    for r in reports:
        if r.match_id is None:
            if r.record_id not in REPORTS_WITHOUT_MATCH:
                problem(f'report {r.record_id} has no match_id')
            continue
        m = matches.get(r.match_id)
        if m is None:
            problem(f'report {r.record_id} points at match_id {r.match_id}, which does not exist')
            continue
        want_number = TYPO_MATCH_NUMBERS.get(r.record_id, r.match_number)
        if (m.event_id, m.match_number) != (r.event_id, want_number):
            problem(f'report {r.record_id} (event {r.event_id}, match {r.match_number}) linked to event {m.event_id} match {m.match_number}')
        slot_team = getattr(m, f'{r.alliance}_{r.station}_id') if r.station else None
        team_in_match = r.team_number in [getattr(m, f'{a}_{s}_id') for a, s in STATIONS]
        if r.station is None:
            no_station.append(r.record_id)
            if team_in_match:
                problem(f'report {r.record_id} has no station, but team {r.team_number} is in the match')
        elif slot_team != r.team_number:
            problem(f'report {r.record_id} team {r.team_number} is in slot {r.alliance} {r.station}, which holds team {slot_team}')
    for record_id in REPORTS_WITHOUT_MATCH:
        if any(r.record_id == record_id and r.match_id is not None for r in reports):
            problem(f'test report {record_id} should have no match_id')
    print(f' > reports: {len(reports)} checked. No station: {sorted(no_station)}')


def load_field_ids(conn):
    rows = conn.execute(text(
        'SELECT field_name, field_id, level FROM game_field_schema WHERE event_year = :y'), {'y': SEASON_YEAR}).fetchall()
    if len(rows) != 17:
        problem(f'game_field_schema has {len(rows)} rows for {SEASON_YEAR}, expected 17')
    return {r.field_name: r.field_id for r in rows}


def check_report_values(conn, field_ids):
    columns = BOOL_REPORT_FIELDS + INT_REPORT_FIELDS + TRAVELED_REPORT_FIELDS
    reports = conn.execute(text(f"SELECT record_id, {', '.join(columns)} FROM match_team_data")).fetchall()
    stored = {}
    for v in conn.execute(text('SELECT * FROM match_team_field_values')).fetchall():
        key = (v.record_id, v.field_id)
        if key in stored:
            problem(f'two values for report {v.record_id} field {v.field_id}')
        stored[key] = v
    checked = 0
    for r in reports:
        for field_name in columns:
            old = getattr(r, field_name)
            if field_name in TRAVELED_REPORT_FIELDS:
                want = expected_traveled(old)
            elif field_name in BOOL_REPORT_FIELDS:
                want = None if old is None else bool(old)
            else:
                want = old
            v = stored.pop((r.record_id, field_ids.get(field_name)), None)
            if v is None:
                got = None
            elif field_name in BOOL_REPORT_FIELDS:
                got = None if v.value_bool is None else bool(v.value_bool)
            else:
                got = v.value_int
            checked += 1
            if got != want:
                problem(f'report {r.record_id} {field_name}: old column {old!r}, expected {want!r}, new table {got!r}')
    for (record_id, field_id) in stored:
        problem(f'unexpected value row for report {record_id} field {field_id}')
    print(f' > report values: {checked} checked')


def check_match_values(conn, field_ids):
    matches = conn.execute(text('SELECT * FROM match_data')).fetchall()
    stored = {}
    for v in conn.execute(text('SELECT * FROM match_field_values')).fetchall():
        key = (v.match_id, v.field_id, v.alliance, v.station)
        if key in stored:
            problem(f'two values for match {v.match_id} field {v.field_id} {v.alliance} {v.station}')
        stored[key] = v.value_int
    checked = 0
    for m in matches:
        wanted = []
        for a, s in STATIONS:
            wanted.append((field_ids.get('auto_tower'), a, s, expected_climb(getattr(m, f'{a}_{s}_auto_climb'))))
            wanted.append((field_ids.get('endgame_tower'), a, s, expected_climb(getattr(m, f'{a}_{s}_endgame_climb'))))
        for a in ('red', 'blue'):
            wanted.append((field_ids.get('human_fuel_score'), a, 0, getattr(m, f'{a}_human_score')))
        for field_id, a, s, want in wanted:
            got = stored.pop((m.match_id, field_id, a, s), None)
            checked += 1
            if got != want:
                problem(f'match {m.match_id} field {field_id} {a} {s}: expected {want!r}, new table {got!r}')
    for key in stored:
        problem(f'unexpected match value row {key}')
    print(f' > match values: {checked} checked')


def check_original_unchanged(conn, original_uri):
    original = create_engine(original_uri).connect()
    tables = [t for (t,) in original.execute(text(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'alembic_version'"))]
    for table in tables:
        key = {'frc_teams': 'team_id', 'events': 'event_id', 'match_data': 'match_id'}.get(table, 'record_id')
        old_rows = {r._mapping[key]: dict(r._mapping) for r in original.execute(text(f'SELECT * FROM {table}'))}
        new_rows = {r._mapping[key]: dict(r._mapping) for r in conn.execute(text(f'SELECT * FROM {table}'))}
        changed = 0
        for row_id, old in old_rows.items():
            new = new_rows.get(row_id)
            if new is None:
                if table == 'match_data' and old['red_rp'] is None:
                    continue  # deleted duplicate (checked by check_matches)
                problem(f'{table} row {row_id} is missing')
                continue
            for column, old_value in old.items():
                if new[column] != old_value:
                    if table == 'match_team_data' and column == 'record_hidden' and row_id in REPORTS_WITHOUT_MATCH:
                        continue  # test records hidden on the working copy
                    if table == 'events' and column == 'event_code_tba' and old_value \
                            and old_value.lower() == f"{old['event_year']}{new[column]}":
                        continue  # year removed from the TBA code (migration d3f8b1c6e2a7)
                    changed += 1
                    problem(f'{table} row {row_id} column {column} changed: {old_value!r} -> {new[column]!r}')
        for row_id in set(new_rows) - set(old_rows):
            problem(f'{table} has a new row {row_id}')
        print(f' > {table}: {len(old_rows)} original rows compared, {changed} changed values')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--original', help='untouched SQLite copy from before the migration, to check nothing else changed')
    args = parser.parse_args()

    db_uri = os.environ.get('SQLALCHEMY_DB_URI', f"sqlite:///{os.path.join(ROOT_DIR, 'instance', 'scouting.db')}")
    print(f' > Checking {db_uri}')
    with create_engine(db_uri).connect() as conn:
        report_columns = [c['name'] for c in inspect(conn).get_columns('match_team_data')]
        if 'auto_fuel_score' not in report_columns:
            print(' ! The old season columns are gone (Step 5 already ran), so there is nothing to compare.')
            print(' ! Run this check before Step 5: flask db upgrade d3f8b1c6e2a7')
            sys.exit(2)
        check_matches(conn)
        check_report_links(conn)
        field_ids = load_field_ids(conn)
        check_report_values(conn, field_ids)
        check_match_values(conn, field_ids)
        if args.original:
            check_original_unchanged(conn, f'sqlite:///{os.path.abspath(args.original)}')

    print(f'\n{len(problems)} problems found' + (' - PASS' if not problems else ' - FAIL'))
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
