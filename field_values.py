"""Shared helpers for season fields.

Every page that reads or saves season-specific data should use these functions
instead of naming fields in its own code. See docs/schema.md for the tables and
docs/schema-migration-plan.md for the plan.

Quick reminder of where values live (picked by GameFieldSchema.level):
    report   -> MatchTeamFieldValue (one value per scouting report)
    station  -> MatchFieldValue     (one value per robot slot in a match, station 1-3)
    alliance -> MatchFieldValue     (one value per alliance in a match, station 0)
"""
from database_model import db, Event, Team, MatchData, MatchTeamData, \
    GameFieldSchema, MatchTeamFieldValue, MatchFieldValue

# order of the form sections and table columns
PHASE_ORDER = ['auto', 'teleop', 'endgame', 'strategy', 'match', 'general']
STATIONS = [('red', 1), ('red', 2), ('red', 3), ('blue', 1), ('blue', 2), ('blue', 3)]
# alliance-level values (like the human player score) are shared by the alliance's robots
ROBOTS_PER_ALLIANCE = 3


'''
field lists
'''
def get_fields(event_year, level=None, source=None, active_only=True):
    """The season's fields, in form/table order.

    level:  'report', 'station', 'alliance', or a list of them (None = all)
    source: 'scout', 'official_api', 'human_form', or a list of them (None = all)
    """
    query = db.session\
        .query(GameFieldSchema)\
        .filter(GameFieldSchema.event_year == event_year)
    if level is not None:
        levels = [level] if isinstance(level, str) else level
        query = query.filter(GameFieldSchema.level.in_(levels))
    if source is not None:
        sources = [source] if isinstance(source, str) else source
        query = query.filter(GameFieldSchema.source.in_(sources))
    if active_only:
        query = query.filter(GameFieldSchema.active == True)
    fields = query.all()

    def sort_key(field):
        phase_position = PHASE_ORDER.index(field.phase) if field.phase in PHASE_ORDER else len(PHASE_ORDER)
        return (phase_position, field.display_order, field.field_name)
    return sorted(fields, key=sort_key)


def get_event_year(event_id):
    return db.session\
        .query(Event.event_year)\
        .filter(Event.event_id == event_id)\
        .scalar()


def field_options(field):
    """'0=no motion,1=within alliance zone' -> [(0, 'no motion'), (1, 'within alliance zone')]"""
    if not field.options:
        return []
    choices = []
    for option in field.options.split(','):
        value, _, label = option.partition('=')
        choices.append((int(value) if field.type in ('int', 'bool') else value, label or value))
    return choices


'''
reading values
'''
def read_value(value_row, field_type):
    """Pick the right value_* column for the field's type."""
    if value_row is None:
        return None
    if field_type == 'int':
        return value_row.value_int
    if field_type == 'float':
        return value_row.value_float
    if field_type == 'bool':
        return None if value_row.value_bool is None else bool(value_row.value_bool)
    return value_row.value_string


def get_report_values(record_ids):
    """{record_id: {field_name: value}} for report-level fields. Missing values are left out."""
    record_ids = list(record_ids)
    result = {record_id: {} for record_id in record_ids}
    if not record_ids:
        return result
    rows = db.session\
        .query(MatchTeamFieldValue, GameFieldSchema.field_name, GameFieldSchema.type)\
        .join(GameFieldSchema, MatchTeamFieldValue.field_id == GameFieldSchema.field_id)\
        .filter(MatchTeamFieldValue.record_id.in_(record_ids))\
        .all()
    for value_row, field_name, field_type in rows:
        result[value_row.record_id][field_name] = read_value(value_row, field_type)
    return result


def get_match_values(match_ids):
    """{match_id: {(alliance, station): {field_name: value}}} for station- and alliance-level fields.

    Alliance-level values are under station 0, for example ('red', 0).
    """
    match_ids = list(match_ids)
    result = {match_id: {} for match_id in match_ids}
    if not match_ids:
        return result
    rows = db.session\
        .query(MatchFieldValue, GameFieldSchema.field_name, GameFieldSchema.type)\
        .join(GameFieldSchema, MatchFieldValue.field_id == GameFieldSchema.field_id)\
        .filter(MatchFieldValue.match_id.in_(match_ids))\
        .all()
    for value_row, field_name, field_type in rows:
        slot = (value_row.alliance, value_row.station)
        result[value_row.match_id].setdefault(slot, {})[field_name] = read_value(value_row, field_type)
    return result


def robot_official_values(match_values, report):
    """The station values plus the alliance values that belong to one report's robot.

    match_values is the result of get_match_values(). Returns {} if the report
    isn't linked to a robot slot (no match_id or no station).
    """
    if report.match_id is None or report.station is None:
        return {}
    slots = match_values.get(report.match_id, {})
    values = dict(slots.get((report.alliance, 0), {}))
    values.update(slots.get((report.alliance, report.station), {}))
    return values


def get_robot_official_values(report):
    """Same as robot_official_values() for a single report."""
    if report.match_id is None:
        return {}
    return robot_official_values(get_match_values([report.match_id]), report)


def format_value(value):
    """How a value looks on a page: '--' for missing, Yes/No, floats rounded to 2 places.

    Registered in main.py as the Jinja filter `field_value`.
    """
    if value is None:
        return '--'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, float):
        return round(value, 2)
    return value


def read_api_value(alliance_data, api_path, station=None):
    """Find a value in one alliance's FIRST API score data.

    api_path 'hubScore.autoPoints' means alliance_data['hubScore']['autoPoints'];
    '{station}' is replaced with 1, 2, or 3. Returns None if the path isn't there.
    """
    path = api_path.replace('{station}', str(station)) if station else api_path
    value = alliance_data
    for key in path.split('.'):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def find_station(match, team_number):
    """('red', 2) if the team is in Red 2 of this MatchData row, or (None, None) if it isn't in the match."""
    for alliance, station in STATIONS:
        if getattr(match, f'{alliance}_{station}_id') == team_number:
            return alliance, station
    return None, None


'''
saving values
'''
class FieldValueError(ValueError):
    """A form value that doesn't fit its field. The message is safe to show to a scout."""


def parse_form_value(field, raw):
    """Turn text from a form into the field's type. Empty text -> None.

    Checkbox fields: pass the raw value if the box was in the form, else None
    (an unchecked checkbox isn't sent at all, so it counts as False).
    """
    if field.type == 'bool':
        if raw is None or raw == '':
            return False
        if str(raw).strip().lower() in ('1', 'true', 'yes', 'on'):
            return True
        if str(raw).strip().lower() in ('0', 'false', 'no', 'off'):
            return False
        raise FieldValueError(f'{field.label} must be yes or no, not "{raw}".')
    if raw is None or str(raw).strip() in ('', 'None'):
        return None
    raw = str(raw).strip()
    try:
        if field.type == 'int':
            value = int(raw)
        elif field.type == 'float':
            value = float(raw)
        else:
            value = raw
    except ValueError:
        raise FieldValueError(f'{field.label} must be a number, not "{raw}".')
    if field.type in ('int', 'float') and value < 0:
        raise FieldValueError(f'{field.label} can\'t be negative.')
    allowed = [choice for choice, _ in field_options(field)]
    if allowed and value not in allowed:
        raise FieldValueError(f'{field.label} must be one of {allowed}, not "{raw}".')
    return value


def put_value(value_row, field_type, value):
    """Store value in the right value_* column and clear the others."""
    value_row.value_int = value if field_type == 'int' else None
    value_row.value_float = value if field_type == 'float' else None
    value_row.value_bool = value if field_type == 'bool' else None
    value_row.value_string = value if field_type == 'string' else None


def save_report_values(record_id, values, event_year):
    """Save {field_name: value} for one scouting report. None deletes the value.

    Adds to the session but doesn't commit, so the caller can commit the report
    and its values together.
    """
    fields = {f.field_name: f for f in get_fields(event_year, level='report', active_only=False)}
    existing = {
        row.field_id: row for row in db.session
            .query(MatchTeamFieldValue)
            .filter(MatchTeamFieldValue.record_id == record_id)
            .all()}
    for field_name, value in values.items():
        field = fields.get(field_name)
        if field is None:
            raise KeyError(f'{field_name} is not a {event_year} report field')
        row = existing.get(field.field_id)
        if value is None:
            if row is not None:
                db.session.delete(row)
            continue
        if row is None:
            row = MatchTeamFieldValue(record_id=record_id, field_id=field.field_id)
            db.session.add(row)
        put_value(row, field.type, value)


def save_match_value(match_id, field_name, alliance, station, value, event_year):
    """Save one station-level (station 1-3) or alliance-level (station 0) value. None deletes it.

    Adds to the session but doesn't commit.
    """
    field = db.session\
        .query(GameFieldSchema)\
        .filter(
            GameFieldSchema.event_year == event_year,
            GameFieldSchema.field_name == field_name,
            GameFieldSchema.level.in_(['station', 'alliance']))\
        .first()
    if field is None:
        raise KeyError(f'{field_name} is not a {event_year} match field')
    if field.level == 'alliance':
        station = 0
    row = db.session\
        .query(MatchFieldValue)\
        .filter(
            MatchFieldValue.match_id == match_id,
            MatchFieldValue.field_id == field.field_id,
            MatchFieldValue.alliance == alliance,
            MatchFieldValue.station == station)\
        .first()
    if value is None:
        if row is not None:
            db.session.delete(row)
        return
    if row is None:
        row = MatchFieldValue(match_id=match_id, field_id=field.field_id, alliance=alliance, station=station)
        db.session.add(row)
    put_value(row, field.type, value)


'''
team stats
'''
def aggregate(field, values):
    """Roll one field's values (one per report) into a team stat, using field.agg.

    Missing values (None) are skipped, so a match with no data doesn't count as 0.
        sum  -> total of the values
        avg  -> average of the values (for yes/no fields: the share of matches that were yes)
        none -> None
    Alliance-level values are divided by ROBOTS_PER_ALLIANCE first, because the
    alliance's robots share them.
    """
    values = [v for v in values if v is not None]
    if field.level == 'alliance':
        values = [v / ROBOTS_PER_ALLIANCE for v in values]
    if field.agg == 'none' or not values:
        return None
    numbers = [float(v) for v in values]  # True/False count as 1/0
    if field.agg == 'sum':
        return round(sum(numbers), 2)
    if field.agg == 'avg':
        return round(sum(numbers) / len(numbers), 2)
    return None


def build_event_team_stats(event_id, include_all_teams=False, team_number=None):
    """Stats for every team at an event, from visible (not hidden) scouting reports.

    Returns {team_number: {
        'team_name', 'match_count',
        'fields':       {field_name: stat}           every active field, using its agg rule
        'score_groups': {group: {'total', 'avg'}}    e.g. 'fuel': auto + teleop fuel
        'opr', 'dpr', 'ccwm', 'tba_rank', 'epa'      placeholders for pull_archived_stats()
    }}

    include_all_teams: also list teams in frc_teams with no reports at this event.
    team_number: only build stats for this one team.
    Teams with reports but missing from frc_teams are still included (name 'Unknown team').
    """
    event_year = get_event_year(event_id)
    fields = get_fields(event_year) if event_year else []

    query = db.session\
        .query(MatchTeamData)\
        .join(MatchData, MatchTeamData.match_id == MatchData.match_id)\
        .filter(
            MatchData.event_id == event_id,
            MatchTeamData.record_hidden == False)
    if team_number is not None:
        query = query.filter(MatchTeamData.team_number == team_number)
    reports = query.all()

    report_values = get_report_values(r.record_id for r in reports)
    match_values = get_match_values({r.match_id for r in reports})

    teams_query = db.session.query(Team.team_id, Team.team_name)
    if team_number is not None:
        teams_query = teams_query.filter(Team.team_id == team_number)
    team_names = dict(teams_query.all())
    team_numbers = {r.team_number for r in reports}
    if include_all_teams:
        team_numbers |= set(team_names)

    team_stats = {}
    for number in sorted(team_numbers):
        team_stats[number] = {
            'team_name': team_names.get(number, 'Unknown team'),
            'match_count': 0,
            'fields': {},
            'score_groups': {},
            'opr': 0, 'dpr': 0, 'ccwm': 0, 'tba_rank': 0, 'epa': 0,
        }

    # every value of every field, per team (one entry per report)
    values_by_team = {number: {f.field_name: [] for f in fields} for number in team_stats}
    group_totals = {number: {} for number in team_stats}
    for report in reports:
        stats = team_stats[report.team_number]
        stats['match_count'] += 1
        values = dict(report_values[report.record_id])
        values.update(robot_official_values(match_values, report))
        for field in fields:
            values_by_team[report.team_number][field.field_name].append(values.get(field.field_name))
            if field.score_group and field.level == 'report':
                group = group_totals[report.team_number]
                group[field.score_group] = group.get(field.score_group, 0) + (values.get(field.field_name) or 0)

    for number, stats in team_stats.items():
        for field in fields:
            stats['fields'][field.field_name] = aggregate(field, values_by_team[number][field.field_name])
        for group, total in group_totals[number].items():
            stats['score_groups'][group] = {
                'total': total,
                'avg': round(total / stats['match_count'], 2) if stats['match_count'] else 0,
            }
    return team_stats
