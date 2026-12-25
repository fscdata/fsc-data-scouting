import os
import base64
import random
import requests
from flask import Blueprint, render_template, request, redirect
# import the shared basic_auth instance from extensions to avoid circular imports
from extensions import basic_auth
from database_model import db, Event, Team, MatchData, MatchTeamData
from field_values import get_fields, get_report_values, read_api_value, parse_form_value, \
    save_report_values, save_match_value, FieldValueError, STATIONS
from season_fields import API_VALUE_CONVERSIONS

bp = Blueprint("admin", __name__, url_prefix="/admin")

first_api_base_url = 'https://frc-api.firstinspires.org/v3.0'

# Where each alliance's every-season scores are in the FIRST API score response
# (confirmed against a real response, saved in docs/first_api_examples/).
# total_score includes foul points; auto + teleop don't.
ALLIANCE_SCORE_API_PATHS = {
    'auto_score': 'totalAutoPoints',
    'teleop_score': 'totalTeleopPoints',
    'total_score': 'totalPoints',
}

# every-season robot issue columns on match_team_data: (form input name, column, label)
ROBOT_ISSUES = [
    ('tipped', 'match_tipped', 'Tipped?'),
    ('broken', 'match_broken', 'Broken?'),
    ('carded', 'match_carded', 'Red or Yellow Card?'),
    ('disabled', 'match_disabled', 'Disabled? (A-Stop or E-Stop)'),
    ('absent', 'match_absent', 'Absent from Field?'),
]

def get_api_token():
    '''
    Helper function to retrieve and encode FIRST API credentials for authentication.
    Returns:
        dict: Headers containing the Authorization token for API requests.
    '''
    first_api_username = os.environ.get('FIRST_API_USERNAME')
    first_api_key = os.environ.get('FIRST_API_KEY')
    if not first_api_username or not first_api_key:
        print("Error: FIRST API credentials not found in environment variables.")
        exit(1)
    # encode the token in base 64
    encoded_token = base64.b64encode(bytes(f'{first_api_username}:{first_api_key}', 'utf-8'))
    headers = {
        'Authorization' : f'Basic {encoded_token.decode("utf-8")}'
    }

    return headers

def api_call_schedule_data(event_year, match_level = 'Qualification'):
    '''
    Query the FIRST API for match schedule data for the active event and push it to the database.
    Returns:
        tuple(bool, str): whether the import succeeded, and a friendly message describing the outcome.
    '''
    # find active event in database
    active_event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()

    if active_event is None:
        message = 'No active event is set. Activate an event on the Active Events Maintenance page before importing a match schedule.'
        print(f' ! {message}')
        return False, message

    event_id = active_event.event_id
    event_code = active_event.event_code

    if active_event.event_is_test:
        message = 'This is a TEST event, so it has no FIRST schedule. Use "Make Practice Schedule" instead.'
        print(f' ! {message}')
        return False, message

    # a schedule has already been imported for this event once MatchData rows exist for it
    existing_match = db.session\
        .query(MatchData.match_id)\
        .filter(MatchData.event_id == event_id)\
        .first()
    if existing_match is not None:
        message = f'Match schedule for event {event_code} was already imported and cannot be re-triggered. Contact the scouting programmer if it needs to be re-imported.'
        print(f' ! {message}')
        return False, message

    # call FIRST API to get match schedule data for the event
    match_schedule_url = f'{first_api_base_url}/{event_year}/matches/{event_code}?tournamentLevel={match_level}'
    # print(match_schedule_url)

    headers = get_api_token()

    schedule_response  = requests.get(match_schedule_url, headers=headers)
    print(f'Status Code: {schedule_response.status_code}')
    if not schedule_response.status_code == 200:
        message = f'FIRST API call failed, status code {schedule_response.status_code}. The schedule was not imported; you can try again. FIND SCOUTING PROGRAMMER ASAP if this persists.'
        print(f' !!! {message}')
        return False, message

    match_schedule_data = schedule_response.json()
    matches = match_schedule_data.get('Matches', [])
    if not matches:
        message = f'FIRST API returned no matches for event {event_code}. The schedule may not be published yet; try again later.'
        print(f' ! {message}')
        return False, message

    for match in matches:
        match_number = match['matchNumber']
        print(f' > Processing match {match_number} from schedule data')
        for i in range(6):
            team_record = match['teams'][i]
            # print(f"Station: {team_record['station']}, Team Number: {team_record['teamNumber']}")
            if team_record['station'] == 'Red1':
                red_1_id = team_record['teamNumber']
            elif team_record['station'] == 'Red2':
                red_2_id = team_record['teamNumber']
            elif team_record['station'] == 'Red3':
                red_3_id = team_record['teamNumber']
            elif team_record['station'] == 'Blue1':
                blue_1_id = team_record['teamNumber']
            elif team_record['station'] == 'Blue2':
                blue_2_id = team_record['teamNumber']
            elif team_record['station'] == 'Blue3':
                blue_3_id = team_record['teamNumber']

        # structure data into MatchData object and push to database
        match_record = MatchData(
            event_id=event_id,
            match_number=match_number,
            match_type=match_level,
            red_1_id=red_1_id,
            red_2_id=red_2_id,
            red_3_id=red_3_id,
            blue_1_id=blue_1_id,
            blue_2_id=blue_2_id,
            blue_3_id=blue_3_id
        )

        db.session.add(match_record)
        db.session.commit()
        print(f' > Match data for match {match_number} successfully added to database.')

    message = f'Successfully imported match schedule ({len(matches)} matches) for event {event_code}.'
    print(f' > {message}')
    return True, message

PRACTICE_MATCHES_PER_CLICK = 4

def make_practice_schedule():
    '''
    Add 4 more practice matches to the active TEST event, each with 6 different
    random teams from frc_teams. Numbering continues after the last match.
    Returns:
        tuple(bool, str): whether matches were added, and a message describing the outcome.
    '''
    event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()
    if event is None:
        return False, 'No active event is set.'
    if not event.event_is_test:
        return False, f'{event.event_code} is a real event. Practice schedules are only for TEST events.'

    team_numbers = [team for (team,) in db.session.query(Team.team_id).all()]
    if len(team_numbers) < 6:
        return False, 'Practice matches need at least 6 teams on the FRC Teams page.'

    last_match = db.session\
        .query(db.func.max(MatchData.match_number))\
        .filter(MatchData.event_id == event.event_id, MatchData.match_type == 'Qualification')\
        .scalar() or 0

    for match_number in range(last_match + 1, last_match + 1 + PRACTICE_MATCHES_PER_CLICK):
        teams = random.sample(team_numbers, 6)
        db.session.add(MatchData(
            event_id=event.event_id,
            match_type='Qualification',
            match_number=match_number,
            red_1_id=teams[0],
            red_2_id=teams[1],
            red_3_id=teams[2],
            blue_1_id=teams[3],
            blue_2_id=teams[4],
            blue_3_id=teams[5]))
    db.session.commit()

    message = f'Added practice matches {last_match + 1}-{last_match + PRACTICE_MATCHES_PER_CLICK} to {event.event_code}.'
    print(f' > {message}')
    return True, message

def find_next_match_to_query():
    event_id = db.session\
        .query(Event.event_id)\
        .filter(Event.event_currently_active == True)\
        .scalar()

    # query maximum match_number in local database for the given event_id
    max_match_number = db.session\
        .query(db.func.max(MatchData.match_number))\
        .filter(MatchData.event_id == event_id, MatchData.red_rp != None)\
        .scalar()

    if max_match_number is not None:
        print(f' >> Most recent match results for event {event_id}: Match {max_match_number}')
        next_match_number = max_match_number + 1
        print(f' >> Next match to query for event {event_id}: Match {next_match_number}')
        return next_match_number
    else:
        print(f' >> No match results found yet for event {event_id}.')
        return 1

def api_call_match_data(match_number, match_level = 'Qualification'):
    '''
    Query the FIRST API for one match's official results and save them:
      * RP and the every-season alliance scores onto match_data
      * every official_api season field into match_field_values
    Returns:
        tuple(bool, str): whether results were saved, and a message describing the outcome.
    '''
    event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()
    if event is None:
        return False, 'No active event is set.'
    if event.event_is_test:
        return False, 'This is a TEST event. Practice matches have no official results to import.'

    existing_match = db.session\
        .query(MatchData)\
        .filter(
            MatchData.event_id == event.event_id,
            MatchData.match_type == match_level,
            MatchData.match_number == match_number)\
        .first()
    if not existing_match:
        message = f'No schedule row found for match {match_number}, unable to update match results. Please check that the match schedule has been imported.'
        print(f' ! {message}')
        return False, message

    single_match_scores_url = f'{first_api_base_url}/{event.event_year}/scores/{event.event_code}/{match_level}?matchNumber={match_number}'
    single_match_response = requests.get(single_match_scores_url, headers=get_api_token())
    print(f'Status Code: {single_match_response.status_code}')
    if not single_match_response.status_code == 200:
        message = f'FIRST API call failed, status code {single_match_response.status_code}. FIND SCOUTING PROGRAMMER ASAP.'
        print(f' !!! {message}')
        return False, message

    single_match_score_data = single_match_response.json()
    if len(single_match_score_data.get('MatchScores', [])) == 0:
        message = f'Match {match_number} not found in score data, validate it is completed and posted.'
        print(f' ! {message}')
        return False, message

    match_dict = single_match_score_data['MatchScores'][0]
    alliances = {a['alliance'].lower(): a for a in match_dict['alliances']}
    if 'red' not in alliances or 'blue' not in alliances or \
            'rp' not in alliances['red'] or 'rp' not in alliances['blue']:
        message = 'RP data not found for both alliances, validate match is completed and posted.'
        print(f' ! {message}')
        return False, message

    # every-season columns on match_data
    for alliance, alliance_data in alliances.items():
        setattr(existing_match, f'{alliance}_rp', alliance_data['rp'] or 0)
        for column, api_path in ALLIANCE_SCORE_API_PATHS.items():
            setattr(existing_match, f'{alliance}_{column}', read_api_value(alliance_data, api_path))

    # season fields from the API
    for field in get_fields(event.event_year, source='official_api'):
        conversions = API_VALUE_CONVERSIONS.get(field.field_name, {})
        stations = [1, 2, 3] if field.level == 'station' else [0]
        for alliance, alliance_data in alliances.items():
            for station in stations:
                value = read_api_value(alliance_data, field.api_path, station or None)
                value = conversions.get(value, value)
                save_match_value(existing_match.match_id, field.field_name, alliance, station, value, event.event_year)

    db.session.commit()
    message = f'Match {match_number} results saved.'
    print(f' > {message}')
    return True, message

'''
data QA helpers
'''
def report_signature(report, values):
    '''Everything a scout entered on one report, for telling full from partial duplicates.'''
    issues = tuple(getattr(report, column) for _, column, _ in ROBOT_ISSUES)
    return issues + tuple(sorted(values.items()))

def event_reports(event_id):
    '''Visible scouting reports for an event, found through their match, with the match number.'''
    return db.session\
        .query(MatchTeamData, MatchData.match_number)\
        .join(MatchData, MatchTeamData.match_id == MatchData.match_id)\
        .filter(
            MatchData.event_id == event_id,
            MatchTeamData.record_hidden == False)\
        .order_by(MatchData.match_number, MatchTeamData.team_number, MatchTeamData.record_id)\
        .all()

def comparison_rows(records, values, fields):
    '''
    Side-by-side rows for the partial duplicate table: one row per season field, robot
    issue, and IP address, with differs=True when the reports don't agree.
    '''
    rows = []
    for field in fields:
        rows.append((field.label, [values[r.record_id].get(field.field_name) for r in records]))
    for _, column, label in ROBOT_ISSUES:
        rows.append((label, [getattr(r, column) for r in records]))
    rows.append(('Scouter IP Address', [r.record_ip_address for r in records]))
    return [{'label': label, 'values': row_values, 'differs': len(set(row_values)) > 1}
            for label, row_values in rows]

def find_duplicate_reports(event_id, fields=()):
    '''
    Find matches/teams with more than one non-hidden scouting report for the given event.
    fields: the season's report fields, for the side-by-side comparison rows.
    Returns:
        list[dict]: one entry per (match_number, team_number) with more than one report, tagged
        as 'full' (every scouted value is identical across records) or 'partial' (data differs),
        along with the record details needed to review/hide the offending row(s).
    '''
    if event_id is None:
        return []

    groups = {}
    for report, match_number in event_reports(event_id):
        groups.setdefault((match_number, report.team_number), []).append(report)
    duplicate_groups = {key: records for key, records in groups.items() if len(records) > 1}
    values = get_report_values(r.record_id for records in duplicate_groups.values() for r in records)

    duplicates = []
    for (match_number, team_number), records in duplicate_groups.items():
        signatures = {report_signature(r, values[r.record_id]) for r in records}
        duplicates.append({
            'match_number': match_number,
            'team_number': team_number,
            'report_count': len(records),
            'duplicate_type': 'full' if len(signatures) == 1 else 'partial',
            'record_ids': [r.record_id for r in records],
            'records': records,
            'rows': comparison_rows(records, values, fields),
        })
    return duplicates

def find_missing_reports(event_id):
    '''
    Find alliance slots on played matches (official results recorded) with no non-hidden scouting report.
    Returns:
        list[dict]: one entry per missing (match_number, station, team_number).
    '''
    if event_id is None:
        return []

    # only consider matches that have actually been played, so an event's full schedule
    # doesn't show as "missing" before matches happen
    played_matches = db.session\
        .query(MatchData)\
        .filter(
            MatchData.event_id == event_id,
            MatchData.red_rp != None)\
        .order_by(MatchData.match_number)\
        .all()

    reported_set = {(report.match_id, report.team_number) for report, _ in event_reports(event_id)}

    missing = []
    for match in played_matches:
        for alliance, station in STATIONS:
            team_number = getattr(match, f'{alliance}_{station}_id')
            if team_number is None:
                continue
            if (match.match_id, team_number) not in reported_set:
                missing.append({
                    'match_number': match.match_number,
                    'station': f'{alliance.capitalize()} {station}',
                    'team_number': team_number,
                })
    return missing

def find_reports_without_station(event_id):
    '''
    Visible reports whose team isn't in the match's schedule (usually a typo in an old report).
    They get no official values (climbs, human player score) until fixed on the edit page.
    '''
    if event_id is None:
        return []
    return [
        {'record_id': report.record_id, 'match_number': match_number, 'team_number': report.team_number}
        for report, match_number in event_reports(event_id)
        if report.station is None]

'''
app routes
'''
@bp.route("/")
@basic_auth.required
def admin_index():
    return render_template('admin/admin_navigation.html')

'''
maintain Teams tables
'''
@bp.route("/maintenance_frc_teams")
@basic_auth.required
def admin_maintenance_frc_teams():
    print(' > Rendering admin FRC teams maintenance page')
    team_data = db.session.query(Team.team_id, Team.team_name).all()
    return render_template(
        'admin/maintenance_frc_teams.html',
        team_data=team_data)

@bp.route("/addto_frc_teams", methods=['POST'])
@basic_auth.required
def add_new_team():
    if request.method == 'POST':
        new_team_data = {
            'team_id': int(request.form.get('team_number', 0)),
            'team_name': request.form.get('team_name', ''),
        }

        valid_keys = [c.name for c in Team.__table__.columns]
        filtered_data = {k: v for k, v in new_team_data.items() if k in valid_keys}

        new_team_record = Team(**filtered_data)

        db.session.add(new_team_record)
        db.session.commit()

        print(f' > Successfully added team to database')
        return redirect('/admin/maintenance_frc_teams')

@bp.route("/update_frc_teams")
@basic_auth.required
def update_frc_teams():
    team_number = request.args.get('team', 0)
    print(f' > Attempting to remove team {team_number}')
    db.session\
        .query(Team)\
        .filter(Team.team_id == team_number)\
        .delete()
    db.session.commit()
    print(f' > Successfully removed team {team_number}')
    return redirect('/admin/maintenance_frc_teams')

'''
maintain Active Events table
'''
def clean_tba_code(code, event_year):
    """TBA event code as stored: lowercase, without the year ('2026SCCHA' -> 'sccha').

    The TBA key is built later as f"{event_year}{event_code_tba}", so a code typed
    with the year would end up with the year twice. Empty -> None (use event_code).
    """
    code = (code or '').strip().lower()
    if code.startswith(str(event_year)):
        code = code[len(str(event_year)):]
    return code or None

@bp.route("/maintenance_active_events")
@basic_auth.required
def admin_maintenance_active_events():
    print(' > Rendering admin active events maintenance page')
    event_data = db.session.query(
        Event.event_id,
        Event.event_code,
        Event.event_code_tba,
        Event.event_name,
        Event.event_date,
        Event.event_currently_active,
        Event.event_is_test).all()
    return render_template('admin/maintenance_active_events.html', event_data=event_data)

@bp.route("/addto_active_events", methods=['POST'])
@basic_auth.required
def add_new_active_event():
    if request.method == 'POST':
        # capture fields from form
        event_year = int(request.form.get('event_year', 2026))
        new_event_data = {
            'event_code': request.form.get('event_code', ''),
            'event_code_tba': clean_tba_code(request.form.get('event_code_tba'), event_year),
            'event_name': request.form.get('event_name', ''),
            'event_date': request.form.get('event_date', ''),
            'event_year': event_year,
            'event_currently_active': False,
            'event_is_test': request.form.get('event_is_test') == 'on',
        }

        # Filter out keys that are not in the Event model
        valid_keys = [c.name for c in Event.__table__.columns]
        filtered_data = {k: v for k, v in new_event_data.items() if k in valid_keys}

        new_event_record = Event(**filtered_data)

        db.session.add(new_event_record)
        db.session.commit()

        print(f' > Successfully added event to database')
        return redirect('/admin/maintenance_active_events')

@bp.route("/edit_event")
@basic_auth.required
def edit_event():
    event_id = request.args.get('event', 0)
    event = db.session.query(Event).filter(Event.event_id == event_id).first()
    if event is None:
        print(f' > Event {event_id} not found in database')
        return redirect('/admin/maintenance_active_events')
    return render_template('admin/edit_event.html', event=event)

@bp.route("/update_event", methods=['POST'])
@basic_auth.required
def update_event():
    event_id = request.form.get('event_id', 0)
    event_year = int(request.form.get('event_year', 2026))
    updated_event_data = {
        'event_code': request.form.get('event_code', ''),
        'event_code_tba': clean_tba_code(request.form.get('event_code_tba'), event_year),
        'event_name': request.form.get('event_name', ''),
        'event_date': request.form.get('event_date', ''),
        'event_year': event_year,
        'event_is_test': request.form.get('event_is_test') == 'on',
    }

    # Filter out keys that are not in the Event model
    valid_keys = [c.name for c in Event.__table__.columns]
    filtered_data = {k: v for k, v in updated_event_data.items() if k in valid_keys}

    db.session\
        .query(Event)\
        .filter(Event.event_id == event_id)\
        .update(filtered_data)
    db.session.commit()

    print(f' > Successfully updated event {event_id}')
    return redirect('/admin/maintenance_active_events')

@bp.route("/update_events")
@basic_auth.required
def update_events():
    event_id = request.args.get('event', 0)
    print(f' > Attempting to remove event {event_id}')
    db.session\
        .query(Event)\
        .filter(Event.event_id == event_id)\
        .delete()
    db.session.commit()
    print(f' > Successfully removed event {event_id}')
    return redirect('/admin/maintenance_active_events')

@bp.route("/toggle_active_events")
@basic_auth.required
def toggle_active_events():
    event_id = request.args.get('event', 0)
    print(f' > Toggle event {event_id} active status')
    event = db.session.query(Event).filter(Event.event_id == event_id).first()
    if event is None:
        print(f' > Event {event_id} not found in database')
        return redirect('/admin/maintenance_active_events')
    if event.event_currently_active:
        # If the event is currently active, set it to inactive
        db.session\
            .query(Event)\
            .filter(Event.event_id == event_id)\
            .update({Event.event_currently_active: False})
        db.session.commit()
        print(f' > Successfully deactivated event {event_id}')
        return redirect('/admin/maintenance_active_events')
    if not event.event_currently_active:
        # Only one event may be active at a time, so deactivate any others first
        db.session\
            .query(Event)\
            .filter(Event.event_currently_active == True)\
            .update({Event.event_currently_active: False})
        db.session\
            .query(Event)\
            .filter(Event.event_id == event_id)\
            .update({Event.event_currently_active: True})
        db.session.commit()
        print(f' > Successfully activated event {event_id} (all other events deactivated)')
        return redirect('/admin/maintenance_active_events')

'''
fiddle with the data
'''
def report_event(report, match):
    '''The event a report belongs to: its match's event, or the active event if it has no match.'''
    if match is not None:
        return db.session.get(Event, match.event_id)
    return db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()

@bp.route("/data_adjustments")
@basic_auth.required
def risky_business():
    fix_record_id = request.args.get('record')

    if fix_record_id:
        report = db.session.get(MatchTeamData, fix_record_id)
        if report is None:
            return redirect('/admin/data_adjustments')
        match = db.session.get(MatchData, report.match_id) if report.match_id else None
        event = report_event(report, match)
        return render_template(
            'admin/adjust_specific_record.html',
            report=report,
            match=match,
            event=event,
            # inactive fields too, so old values can still be fixed
            fields=get_fields(event.event_year, level='report', active_only=False) if event else [],
            values=get_report_values([report.record_id])[report.record_id],
            robot_issues=ROBOT_ISSUES,
            stations=STATIONS)

    active_event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()
    if active_event is None:
        return render_template('error.html', error_message='No active event is set.')
    # every report for the active event, hidden ones too
    reports = db.session\
        .query(MatchTeamData, MatchData.match_number)\
        .join(MatchData, MatchTeamData.match_id == MatchData.match_id)\
        .filter(MatchData.event_id == active_event.event_id)\
        .order_by(MatchData.match_number, MatchTeamData.team_number, MatchTeamData.record_id)\
        .all()
    return render_template(
        'admin/adjust_data.html',
        event=active_event,
        reports=reports,
        fields=get_fields(active_event.event_year, level='report', active_only=False),
        values=get_report_values(r.record_id for r, _ in reports),
        robot_issues=ROBOT_ISSUES)

@bp.route("/adjust_data", methods=['POST'])
@basic_auth.required
def update_match_team_data():
    record_id = request.form.get('record_id', '')
    report = db.session.get(MatchTeamData, int(record_id)) if record_id.isdigit() else None
    if report is None:
        return redirect('/admin/data_adjustments')
    old_match = db.session.get(MatchData, report.match_id) if report.match_id else None
    event = report_event(report, old_match)
    if event is None:
        return render_template('error.html', error_message='Could not tell which event this report belongs to.')

    # which match and robot slot
    match_number = request.form.get('match_number', '').strip()
    match = db.session\
        .query(MatchData)\
        .filter(
            MatchData.event_id == event.event_id,
            MatchData.match_type == 'Qualification',
            MatchData.match_number == int(match_number))\
        .first() if match_number.isdigit() else None
    if match is None:
        return render_template('error.html', error_message=f'Match "{match_number}" is not on the {event.event_code} schedule. Hit "Back" and fix the match number.')

    slot = request.form.get('robot_slot', '')
    if slot == 'none':
        # team isn't in the match's schedule: keep the team number typed on the form
        team_text = request.form.get('team_number', '').strip()
        if not team_text.isdigit():
            return render_template('error.html', error_message='Pick a robot slot, or type a team number. Hit "Back" to fix it.')
        alliance, station, team_number = None, None, int(team_text)
    else:
        valid_slots = {f'{a}_{s}': (a, s) for a, s in STATIONS}
        if slot not in valid_slots:
            return render_template('error.html', error_message='Pick a robot slot. Hit "Back" to fix it.')
        alliance, station = valid_slots[slot]
        team_number = getattr(match, f'{alliance}_{station}_id')

    try:
        values = {
            field.field_name: parse_form_value(field, request.form.get(field.field_name))
            for field in get_fields(event.event_year, level='report', active_only=False)
        }
    except FieldValueError as e:
        return render_template('error.html', error_message=f'{e} Hit "Back" to fix it.')

    report.match_id = match.match_id
    report.alliance = alliance
    report.station = station
    report.team_number = team_number
    for name, column, _ in ROBOT_ISSUES:
        setattr(report, column, name in request.form)
    save_report_values(report.record_id, values, event.event_year)
    db.session.commit()

    print(f' > Successfully updated match team data record {report.record_id}')
    return redirect(f'/admin/data_adjustments?record={report.record_id}')

@bp.route("/data_qa")
@basic_auth.required
def admin_data_qa():
    active_event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()
    active_event_id = active_event.event_id if active_event else None
    fields = get_fields(active_event.event_year, level='report', active_only=False) if active_event else []

    return render_template(
        'admin/data_qa.html',
        active_event_id=active_event_id,
        duplicate_reports=find_duplicate_reports(active_event_id, fields),
        missing_reports=find_missing_reports(active_event_id),
        reports_without_station=find_reports_without_station(active_event_id))

@bp.route("/hide")
@basic_auth.required
def hide_the_bad():
    hide_record_id = request.args.get('record')

    if not hide_record_id:
        return redirect('/admin/data_adjustments')
    else:
        print(f' !! > hiding record ID {hide_record_id}')
        currently_hidden = db.session\
            .query(MatchTeamData.record_hidden)\
            .filter(MatchTeamData.record_id == hide_record_id)\
            .scalar()
        if currently_hidden:
            db.session\
                .query(MatchTeamData)\
                .filter(MatchTeamData.record_id == hide_record_id)\
                .update({MatchTeamData.record_hidden: False})
        else:
            db.session\
                .query(MatchTeamData)\
                .filter(MatchTeamData.record_id == hide_record_id)\
                .update({MatchTeamData.record_hidden: True})
        db.session.commit()
        # return redirect('/admin/data_adjustments')
        return redirect('/admin/' \
        'data_qa')

'''
trigger backend / external data updates
'''
@bp.route("/do_some_math")
@basic_auth.required
def trigger_calculate_report_data():
    # ?event=all -> every real event; ?event=<id> -> that event; nothing -> the active event
    event_choice = request.args.get('event', '')
    if event_choice != 'all' and not event_choice.isdigit():
        event_choice = ''   # only 'all' or a number is ever passed to the command below
    print(f' > Triggering job to calculate report data ({event_choice or "active event"})')
    # kick off external script to calculate report data
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script_path = os.path.join(root_dir, 'cron', 'calculate_report_data.py')
    os.system(f'python "{script_path}" {event_choice}')
    return redirect('/admin/')

def render_official_data_page(message=None, message_status=None):
    active_event_data = db.session\
        .query(
            Event.event_id,
            Event.event_code,
            Event.event_year,
            Event.event_name,
            Event.event_date,
            Event.event_currently_active,
            Event.event_is_test)\
        .filter(Event.event_currently_active == True)\
        .all()
    event_match_data = db.session\
        .query(
            MatchData.match_number,
            MatchData.red_1_id,
            MatchData.red_2_id,
            MatchData.red_3_id,
            MatchData.blue_1_id,
            MatchData.blue_2_id,
            MatchData.blue_3_id,
            MatchData.red_rp,
            MatchData.blue_rp)\
        .filter(MatchData.event_id.in_([event.event_id for event in active_event_data]))\
        .all()
    return render_template(
        'admin/query_official_data.html',
        active_event_data=active_event_data,
        event_match_data=event_match_data,
        message=message,
        message_status=message_status)

@bp.route("/query_official_data")
@basic_auth.required
def trigger_query_official_data():
    return render_official_data_page()

@bp.route("/trigger_query_schedule")
@basic_auth.required
def trigger_query_schedule():
    active_event_year = db.session\
        .query(Event.event_year)\
        .filter(Event.event_currently_active == True)\
        .scalar()

    print(' > Triggering job to query official match schedule data from FIRST API')
    success, message = api_call_schedule_data(
        event_year = active_event_year,
        match_level = 'Qualification')
    return render_official_data_page(
        message=message,
        message_status='success' if success else 'error')

@bp.route("/make_practice_schedule")
@basic_auth.required
def trigger_make_practice_schedule():
    print(' > Adding practice matches to the TEST event')
    success, message = make_practice_schedule()
    return render_official_data_page(
        message=message,
        message_status='success' if success else 'error')

@bp.route("/trigger_query_match_data")
@basic_auth.required
def trigger_query_match_data():
    print(' > Triggering job to query official match result data from FIRST API')

    next_match_number = find_next_match_to_query()
    try:
        success, message = api_call_match_data(
            match_number = next_match_number,
            match_level = 'Qualification')
    except Exception as e:
        db.session.rollback()
        success, message = False, f'Error while saving match {next_match_number} results: {e}. FIND SCOUTING PROGRAMMER ASAP.'
        print(f' !!! {message}')
    return render_official_data_page(
        message=message,
        message_status='success' if success else 'error')