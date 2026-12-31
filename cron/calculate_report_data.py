import os
import sys
from datetime import datetime, timezone
from flask import Flask
import requests

# Ensure project root is on sys.path so `database_model` can be imported
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from database_model import db, Event, Calculation, CalculatedFieldValue
from field_values import build_event_team_stats, get_fields
from epa import run_epa, season_epa_matches

# Create a minimal Flask app for database access
app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    'SQLALCHEMY_DB_URI', f"sqlite:///{os.path.join(ROOT_DIR, 'instance', 'scouting.db')}")
db.init_app(app)

def fetch_tba_event_stats(event_key: str):
    """Bulk-fetch OPR/DPR/CCWM/rank for every team at an event from TBA.

    Returns {team_number: {'opr', 'dpr', 'ccwm', 'rank'}}, only including
    teams TBA has data for. Returns {} on any API failure.
    """
    tba_api_key = os.environ.get('TBA_API_KEY')
    base_tba_url = 'https://www.thebluealliance.com/api/v3'
    if not tba_api_key:
        print("Error: Blue Alliance API credentials not found in environment variables.")
        return {}

    headers = {'X-TBA-Auth-Key': tba_api_key}
    tba_stats = {}

    try:
        oprs_response = requests.get(f'{base_tba_url}/event/{event_key}/oprs', headers=headers)
        if oprs_response.status_code == 200:
            oprs_data = oprs_response.json()
            for team_key in oprs_data.get('oprs', {}):
                team_num = int(team_key[3:])
                tba_stats.setdefault(team_num, {})
                tba_stats[team_num]['opr'] = round(oprs_data['oprs'][team_key], 2)
                tba_stats[team_num]['dpr'] = round(oprs_data.get('dprs', {}).get(team_key, 0), 2)
                tba_stats[team_num]['ccwm'] = round(oprs_data.get('ccwms', {}).get(team_key, 0), 2)
        else:
            print(f'Status Code: {oprs_response.status_code}')
            print(' !!! TBA oprs api error')
    except requests.RequestException:
        print(' !!! TBA oprs api error')

    try:
        rankings_response = requests.get(f'{base_tba_url}/event/{event_key}/rankings', headers=headers)
        if rankings_response.status_code == 200:
            rankings_data = rankings_response.json()
            for team in rankings_data.get('rankings', []):
                team_num = int(team['team_key'][3:])
                tba_stats.setdefault(team_num, {})
                tba_stats[team_num]['rank'] = team['rank']
        else:
            print(f'Status Code: {rankings_response.status_code}')
            print(' !!! TBA rankings api error')
    except requests.RequestException:
        print(' !!! TBA rankings api error')

    return tba_stats

def calculate_season_epa(event):
    """EPA for every team as of `event` (the math is in epa.py, shared with the /report/epa page)."""
    _, matches = season_epa_matches(event)
    print(f' > EPA from {len(matches)} {event.event_year} matches, up to {event.event_code}')
    return run_epa(matches)

def save_field_stats(event, team_stats):
    """Save each team's season field stats (the field's agg rule) into calculated_field_values.

    Stats are averages or totals, so they're always stored in value_float.
    Visible reports only: build_event_team_stats() skips hidden ones.
    """
    fields = get_fields(event.event_year)
    calculations = {
        row.team_number: row for row in db.session
            .query(Calculation)
            .filter(Calculation.event_id == event.event_id)
            .all()}
    for team_number, stats in team_stats.items():
        calculation = calculations[team_number]
        existing = {
            row.field_id: row for row in db.session
                .query(CalculatedFieldValue)
                .filter(CalculatedFieldValue.calc_record_id == calculation.record_id)
                .all()}
        for field in fields:
            value = stats['fields'].get(field.field_name)
            row = existing.get(field.field_id)
            if value is None:
                if row is not None:
                    db.session.delete(row)
                continue
            if row is None:
                row = CalculatedFieldValue(calc_record_id=calculation.record_id, field_id=field.field_id)
                db.session.add(row)
            row.value_float = value
    db.session.commit()


def calculate_event(event):
    """Save one event's stats: field averages, TBA OPR/DPR/CCWM/rank, and EPA as of this event."""
    print(f'\n > Calculating stats for {event.event_year} {event.event_code} (event {event.event_id})')
    event_id = event.event_id

    team_stats = build_event_team_stats(event_id)
    teams_to_update = db.session\
        .query(Calculation.team_number)\
        .filter(Calculation.event_id == event_id)\
        .all()
    teams_to_add = set(team_stats) - set(team[0] for team in teams_to_update)
    print(f'Teams to add calculations for: {teams_to_add}')

    for team_number in teams_to_add:
        print(f"Inserting row for team {team_number}")
        new_calculation = Calculation(
            event_id=event_id,
            team_number=team_number
        )
        db.session.add(new_calculation)
    db.session.commit()

    print(f' > Saving field stats for {len(team_stats)} teams')
    save_field_stats(event, team_stats)

    if event.event_is_test:
        print(' > TEST event: TBA has no data for it and practice matches have no scores for EPA, skipping them')
        return

    tba_code = event.event_code_tba or event.event_code
    event_key = f'{event.event_year}{tba_code.lower()}'
    print(f'> Fetching archived stats for event {event_key}')
    tba_stats = fetch_tba_event_stats(event_key)
    # EPA so far this season (this event and our earlier ones), saved on this event's rows
    season_epa = calculate_season_epa(event)
    now = datetime.now(timezone.utc)

    for team_num in team_stats:
        update_values = {Calculation.last_updated: now}
        if team_num in tba_stats:
            update_values[Calculation.event_opr] = tba_stats[team_num].get('opr')
            update_values[Calculation.event_dpr] = tba_stats[team_num].get('dpr')
            update_values[Calculation.event_ccwm] = tba_stats[team_num].get('ccwm')
            update_values[Calculation.tba_rank] = tba_stats[team_num].get('rank')
        if team_num in season_epa:
            update_values[Calculation.event_epa] = season_epa[team_num]
        db.session.query(Calculation)\
            .filter(Calculation.event_id == event_id, Calculation.team_number == team_num)\
            .update(update_values)
    db.session.commit()


def do_some_math(event_choice=None):
    """Calculate stats for the active event (default), one event by ID, or 'all' real (non-TEST)
    events in date order. Which event is active doesn't change."""
    with app.app_context():
        if event_choice == 'all':
            events = db.session\
                .query(Event)\
                .filter(Event.event_is_test == False)\
                .order_by(Event.event_year, Event.event_date, Event.event_id)\
                .all()
        elif event_choice is not None:
            events = db.session\
                .query(Event)\
                .filter(Event.event_id == int(event_choice))\
                .all()
        else:
            events = db.session\
                .query(Event)\
                .filter(Event.event_currently_active == True)\
                .all()
        if not events:
            print(' ! No event to calculate')
            return
        for event in events:
            calculate_event(event)
        print(f'\n > Done: calculated {len(events)} event(s)')

if __name__ == "__main__":
    # python cron/calculate_report_data.py            -> the active event
    # python cron/calculate_report_data.py 5          -> event 5
    # python cron/calculate_report_data.py all        -> every real event
    do_some_math(sys.argv[1] if len(sys.argv) > 1 else None)