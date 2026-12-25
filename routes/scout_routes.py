from flask import Blueprint, render_template, request, redirect
from database_model import db, MatchData, MatchTeamData, Event
from field_values import get_fields, parse_form_value, save_report_values, save_match_value, FieldValueError

bp = Blueprint("scout", __name__, url_prefix="/scout")

# every-season robot issue checkboxes: (form input name, match_team_data column, label)
ROBOT_ISSUES = [
    ('tipped', 'match_tipped', 'Tipped?'),
    ('broken', 'match_broken', 'Broken?'),
    ('carded', 'match_carded', 'Red or Yellow Card?'),
    ('disabled', 'match_disabled', 'Disabled? (A-Stop or E-Stop)'),
    ('absent', 'match_absent', 'Absent from Field?'),
]


def show_error(error_message):
    print(f' ! {error_message}')
    return render_template('error.html', error_message=error_message)


def get_active_event():
    return db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()


def find_match(event, match_number_text):
    """The active event's Qualification match with this number, or None."""
    if not match_number_text or not match_number_text.strip().isdigit():
        return None
    return db.session\
        .query(MatchData)\
        .filter(
            MatchData.event_id == event.event_id,
            MatchData.match_type == 'Qualification',
            MatchData.match_number == int(match_number_text))\
        .first()


def fields_by_phase(fields):
    """[(phase, [fields...]), ...] in form order (fields are already sorted by get_fields)."""
    groups = []
    for field in fields:
        if not groups or groups[-1][0] != field.phase:
            groups.append((field.phase, []))
        groups[-1][1].append(field)
    return groups


def parse_alliance_station(text):
    """'red_2' -> ('red', 2). Returns (None, None) if it isn't a robot slot."""
    alliance, _, station = (text or '').partition('_')
    if alliance in ('red', 'blue') and station in ('1', '2', '3'):
        return alliance, int(station)
    return None, None


@bp.route('/')
def scout_landing_page():
    # ask scouter what they are scouting and in what match number
    print(' > Rendering scouter routing page')
    return render_template('scout/scout_routing_page.html')


@bp.route('/robot_data', methods=['POST'])
def scout_a_robot():
    event = get_active_event()
    if event is None:
        return show_error('No active event found. Please find a Scouting Alliance admin to set an active event. (CONTACT PFISTER.)')

    match_number_text = request.form.get('match_number', '')
    match = find_match(event, match_number_text)
    if match is None:
        return show_error(f'Match "{match_number_text}" is not on the schedule for {event.event_code}. Please hit "Back," check the match number, and try again.')

    alliance, station = parse_alliance_station(request.form.get('alliance_bot'))
    if station is None:
        return show_error('Please hit "Back" and pick a robot (Red 1 to Blue 3).')

    return render_template(
        'scout/scout_robot_page.html',
        match=match,
        alliance=alliance,
        station=station,
        team_number=getattr(match, f'{alliance}_{station}_id'),
        fields_by_phase=fields_by_phase(get_fields(event.event_year, level='report', source='scout')),
        robot_issues=[(name, label) for name, _, label in ROBOT_ISSUES])


@bp.route('/human_data', methods=['POST'])
def scout_a_human():
    event = get_active_event()
    if event is None:
        return show_error('No active event found. Please find a Scouting Alliance admin to set an active event. (CONTACT PFISTER.)')

    match_number_text = request.form.get('match_number', '')
    match = find_match(event, match_number_text)
    if match is None:
        return show_error(f'Match "{match_number_text}" is not on the schedule for {event.event_code}. Please hit "Back," check the match number, and try again.')

    alliance = request.form.get('alliance_human', '').split('_')[0]
    if alliance not in ('red', 'blue'):
        return show_error('Please hit "Back" and pick Red Human or Blue Human.')

    return render_template(
        'scout/scout_human_page.html',
        match=match,
        alliance=alliance,
        fields=get_fields(event.event_year, level='alliance', source='human_form'))


def load_posted_match():
    """The MatchData row from the form's hidden match_id, if it belongs to the active event."""
    event = get_active_event()
    match_id = request.form.get('match_id', '')
    if event is None or not match_id.isdigit():
        return event, None
    match = db.session.get(MatchData, int(match_id))
    if match is None or match.event_id != event.event_id:
        return event, None
    return event, match


@bp.route('/add_human_data', methods=['POST'])
def add_scout_data_human():
    event, match = load_posted_match()
    if match is None:
        return show_error('This match is not part of the active event. Please hit "Back," and start again from the scouting page.')
    alliance = request.form.get('alliance')
    if alliance not in ('red', 'blue'):
        return show_error('Alliance must be either red or blue. Please hit "Back," and start again from the scouting page.')

    try:
        for field in get_fields(event.event_year, level='alliance', source='human_form'):
            value = parse_form_value(field, request.form.get(field.field_name))
            save_match_value(match.match_id, field.field_name, alliance, 0, value, event.event_year)
        db.session.commit()
    except FieldValueError as e:
        db.session.rollback()
        return show_error(f'{e} Please hit "Back," check your inputs, and try again.')
    except Exception as e:
        db.session.rollback()
        return show_error(f'An error occurred while adding the record to the database: {str(e)}. Please hit "Back," check your inputs, and try again. If you have seen this multiple times CONTACT PFISTER.')

    print(f' > Saved human player data for match {match.match_number}, {alliance}')
    return redirect('/confirmed')


@bp.route('/add_data', methods=['POST'])
def add_scout_data_robot():
    event, match = load_posted_match()
    if match is None:
        return show_error('This match is not part of the active event. Please hit "Back," and start again from the scouting page.')
    alliance = request.form.get('alliance')
    station = request.form.get('station', '')
    if alliance not in ('red', 'blue') or station not in ('1', '2', '3'):
        return show_error('Robot position is missing. Please hit "Back," and start again from the scouting page.')
    station = int(station)

    # check every season field before saving anything
    try:
        values = {
            field.field_name: parse_form_value(field, request.form.get(field.field_name))
            for field in get_fields(event.event_year, level='report', source='scout')
        }
    except FieldValueError as e:
        return show_error(f'{e} Please hit "Back," check your inputs, and try again.')

    new_record = MatchTeamData(
        match_id=match.match_id,
        alliance=alliance,
        station=station,
        # the team comes from the schedule, not from the form, so it can't be mistyped
        team_number=getattr(match, f'{alliance}_{station}_id'),
        record_ip_address=request.remote_addr or '0.0.0.0',
        record_hidden=False)
    for name, column, _ in ROBOT_ISSUES:
        setattr(new_record, column, name in request.form)

    try:
        db.session.add(new_record)
        db.session.flush()  # gives new_record its record_id
        save_report_values(new_record.record_id, values, event.event_year)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return show_error(f'An error occurred while adding the record to the database: {str(e)}. Please hit "Back," check your inputs, and try again. If you have seen this multiple times CONTACT PFISTER.')

    print(f' > Saved scouting record {new_record.record_id}: match {match.match_number}, team {new_record.team_number}')
    return redirect('/confirmed')
