import base64
import csv
import json
import os
from datetime import datetime
from io import BytesIO, StringIO
from matplotlib.figure import Figure
from flask import Blueprint, current_app, make_response, render_template, request
from sqlalchemy import or_
from database_model import db, Team, MatchData, MatchTeamData, Event, Calculation, Season
from epa import run_epa, season_epa_matches, ROBOTS_PER_ALLIANCE
from field_values import build_event_team_stats, get_fields, get_report_values, get_match_values, \
    robot_official_values

bp = Blueprint("report", __name__, url_prefix="/report")

# every-season robot issue columns on match_team_data: (column, label)
ROBOT_ISSUE_COLUMNS = [
    ('match_tipped', 'Tipped'),
    ('match_broken', 'Broken'),
    ('match_carded', 'Carded'),
    ('match_disabled', 'Disabled'),
    ('match_absent', 'Absent'),
]


def pull_archived_stats(team_stats, event_id):
    """Merge archived OPR/DPR/CCWM/rank/EPA from the Calculation table into team_stats.

    Reads whatever cron/calculate_report_data.py last saved instead of calling
    TBA/Statbotics live, so report pages don't hit those APIs on every view.
    """
    archived_rows = db.session\
        .query(Calculation)\
        .filter(
            Calculation.event_id == event_id,
            Calculation.team_number.in_(team_stats.keys()))\
        .all()
    archived_by_team = {row.team_number: row for row in archived_rows}

    for team in team_stats:
        row = archived_by_team.get(team)
        team_stats[team]['opr'] = row.event_opr if row and row.event_opr is not None else 'N/A'
        team_stats[team]['dpr'] = row.event_dpr if row and row.event_dpr is not None else 'N/A'
        team_stats[team]['ccwm'] = row.event_ccwm if row and row.event_ccwm is not None else 'N/A'
        team_stats[team]['tba_rank'] = row.tba_rank if row and row.tba_rank is not None else 'N/A'
        team_stats[team]['epa'] = row.event_epa if row and row.event_epa is not None else 'N/A'

    return team_stats


def summary_columns(event_year):
    """Season columns for the event and pick list tables.

    Score group averages (e.g. "Avg Total Fuel"), then every official or alliance-level
    field with a stat (e.g. average climb level, human player score per robot).
    Returns a list of {'label', 'kind', 'key'}; kind is 'group' or 'field'.
    """
    columns = []
    for field in get_fields(event_year, level='report'):
        if field.score_group and not any(c['key'] == field.score_group for c in columns):
            columns.append({'label': f'Avg Total {field.score_group.capitalize()}', 'kind': 'group', 'key': field.score_group})
    for field in get_fields(event_year, level=['station', 'alliance']):
        if field.agg == 'none':
            continue
        suffix = 'avg per robot' if field.level == 'alliance' else 'avg'
        columns.append({'label': f'{field.label}, {suffix}', 'kind': 'field', 'key': field.field_name})
    return columns


def load_season_config(event_year):
    """A season's settings from config/<year>.json, as a dict. {} if the file is missing or broken."""
    config_path = os.path.join(current_app.root_path, 'config', f'{event_year}.json')
    try:
        with open(config_path, encoding='utf-8') as config_file:
            return json.load(config_file)
    except FileNotFoundError:
        print(f' ! No {config_path}, using the defaults')
    except ValueError as error:
        print(f' ! Could not read {config_path}: {error}')
    return {}


def team_page_highlights(event_year, fields):
    """Stats to list under "Average Information" on the team page, from config/<year>.json.

    Each entry in the file's "team_page_highlights" is {"group": "<score_group>"} or
    {"field": "<field_name>"}. With no list there, every score group is shown.
    Returns the same {'label', 'kind', 'key'} columns as summary_columns.
    """
    groups = []
    for field in fields:
        if field.score_group and field.score_group not in groups:
            groups.append(field.score_group)
    fields_by_name = {field.field_name: field for field in fields}

    entries = load_season_config(event_year).get('team_page_highlights')
    if entries is None:
        entries = [{'group': group} for group in groups]

    highlights = []
    for entry in entries:
        group = entry.get('group')
        field = fields_by_name.get(entry.get('field'))
        if group in groups:
            highlights.append({'label': f'Average total {group} score', 'kind': 'group', 'key': group})
        elif field and field.agg != 'none':
            suffix = ' per robot' if field.level == 'alliance' else ''
            highlights.append({'label': f'{field.label}, {field.agg}{suffix}', 'kind': 'field', 'key': field.field_name})
        else:
            print(f' ! Skipping unknown team page highlight {entry} in config/{event_year}.json')
    return highlights


def season_labels(years):
    """{year: '2026 REBUILT'} from the seasons table; just the year if it has no name yet."""
    names = {season.season_year: season.season_name for season in db.session.query(Season).all()}
    return {year: f'{year} {names[year]}' if year in names else str(year) for year in years}


def shown_events():
    """Filter for the events reports may show: every real event, plus a TEST event only while it is active."""
    return or_(Event.event_is_test == False, Event.event_currently_active == True)


def event_is_shown(event):
    """Same rule as shown_events(), for one event already loaded."""
    return event is not None and (not event.event_is_test or event.event_currently_active)


def get_active_event():
    return db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()


def event_reports(event_id, team_number=None, min_match_number=0):
    """Visible reports for an event (optionally one team), with their match, in match order."""
    query = db.session\
        .query(MatchTeamData, MatchData)\
        .join(MatchData, MatchTeamData.match_id == MatchData.match_id)\
        .filter(
            MatchData.event_id == event_id,
            MatchData.match_number >= min_match_number,
            MatchTeamData.record_hidden == False)
    if team_number is not None:
        query = query.filter(MatchTeamData.team_number == team_number)
    return query\
        .order_by(MatchData.match_number, MatchTeamData.team_number)\
        .all()


def report_rows(reports):
    """One dict per report: the report, its match, and all its values (scouted + official)."""
    report_values = get_report_values(report.record_id for report, _ in reports)
    match_values = get_match_values({match.match_id for _, match in reports})
    rows = []
    for report, match in reports:
        values = dict(report_values[report.record_id])
        values.update(robot_official_values(match_values, report))
        rows.append({'report': report, 'match': match, 'values': values})
    return rows


def group_total(values, fields, group):
    """A report's total for a score group, e.g. auto fuel + teleop fuel."""
    return sum(values.get(f.field_name) or 0 for f in fields if f.score_group == group)


@bp.route("/")
def report_landing_page():
    print(' > Rendering report landing page')
    return render_template('report/main_report_page.html')


@bp.route("/export/")
def export_data_page():
    print(' > Rendering CSV export page')
    event_list = db.session\
        .query(
            Event.event_id,
            Event.event_code,
            Event.event_year,
            Event.event_currently_active)\
        .filter(shown_events())\
        .order_by(Event.event_year.desc(), Event.event_date.desc())\
        .all()
    return render_template(
        'report/export_page.html',
        event_list=event_list)


def csv_value(value):
    """Yes/no values export as 1 or 0 (not True/False), so spreadsheets can add them up."""
    if isinstance(value, bool):
        return int(value)
    return value


@bp.route("/export/generate_CSV", methods = ['POST', 'GET'])
def deliver_csv_file():
    if request.method == 'POST':
        if request.remote_addr:
            print(f'Captured IP address: {request.remote_addr}')
        else:
            print('No IP address found in request')

        min_match_id = int(request.form.get('min_match_id', 0))
        event = db.session.get(Event, request.form.get('event_id'))
        if not event_is_shown(event):
            return render_template('error.html', error_message='Please pick an event.')
        timestamp = datetime.now().strftime('%y%m%d-%H%M')
        export_filename = f'fscdata_export_{timestamp}.csv'

        rows = report_rows(event_reports(event.event_id, min_match_number=min_match_id))
        print(f' > Exporting {len(rows)} records to CSV file {export_filename}')
        if not rows:
            error_message = 'No match data has been scouted yet, the CSV is empty. Please try again later.'
            print(f' ! {error_message}')
            return render_template('error.html', error_message=error_message)

        # one column per season field (scouted, then official), plus the every-season columns
        fields = get_fields(event.event_year, level='report', active_only=False) + \
            get_fields(event.event_year, level=['station', 'alliance'])
        si = StringIO()
        cw = csv.writer(si)
        cw.writerow(['match_number', 'team_number', 'alliance', 'station']
                    + [f.field_name for f in fields]
                    + ['match_fouls'] + [column for column, _ in ROBOT_ISSUE_COLUMNS])
        for row in rows:
            report = row['report']
            values = [row['match'].match_number, report.team_number, report.alliance, report.station]\
                + [row['values'].get(f.field_name) for f in fields]\
                + [report.match_fouls] + [getattr(report, column) for column, _ in ROBOT_ISSUE_COLUMNS]
            cw.writerow([csv_value(value) for value in values])

        output = make_response(si.getvalue())
        output.headers["Content-Disposition"] = f"attachment; filename={export_filename}"
        output.headers["Content-type"] = "text/csv"
        return output


@bp.route("/event/<int:event_id>")
def report_event_page(event_id):
    print(f' > Rendering team stats for event {event_id}')
    event_data = db.session.get(Event, event_id)
    if not event_is_shown(event_data):
        return render_template(
            'error.html',
            error_message=f'No event found with ID {event_id}.')

    team_stats = build_event_team_stats(event_id, include_all_teams=False)
    team_stats = pull_archived_stats(team_stats, event_id)

    return render_template(
        'report/event_teams_page.html',
        event=event_data,
        team_stats=team_stats,
        columns=summary_columns(event_data.event_year))


def score_plot(team_rows, event_rows, fields, group):
    """Bar graph of a team's score group total per match, with the event average as a line.

    The event line averages every team's 1st match, 2nd match, and so on, so it lines
    up with the team's own matches.
    """
    team_totals = [group_total(row['values'], fields, group) for row in team_rows]

    totals_by_team = {}
    for row in event_rows:
        totals_by_team.setdefault(row['report'].team_number, []).append(group_total(row['values'], fields, group))
    event_average = []
    for i in range(len(team_totals)):
        at_index = [totals[i] for totals in totals_by_team.values() if i < len(totals)]
        event_average.append(sum(at_index) / len(at_index))

    matches_played = list(range(1, len(team_totals) + 1))
    # Generate figure without using pyplot (pyplot isn't thread-safe under gunicorn)
    fig = Figure()
    ax = fig.subplots()
    ax.bar(matches_played, team_totals)
    ax.plot(matches_played, event_average, color="red", marker="o", label="Event avg (per match)")
    for x, y in zip(matches_played, event_average):
        ax.annotate(
            f"{y:.1f}",
            (x, y),
            textcoords="offset points",
            xytext=(0, 8),  # nudge the label up 8 points so it doesn't sit on top of the dot
            ha="center",
            fontsize=8,
            color="red")
    ax.set_xlabel("Matches Played")
    ax.set_ylabel(f"{group.capitalize()} Scored")
    ax.legend()

    buf = BytesIO()
    fig.savefig(buf, format="png")
    return base64.b64encode(buf.getbuffer()).decode("ascii")


@bp.route("/team")
def report_team_page():
    active_event = get_active_event()

    team_number = request.args.get('number')
    if team_number is None:
        print(f' > Rendering all teams with links')
        active_event_id = active_event.event_id if active_event else None
        team_stats = build_event_team_stats(active_event_id, include_all_teams=True)

        all_events = db.session\
            .query(Event)\
            .filter(shown_events())\
            .order_by(Event.event_year.desc(), Event.event_id.desc())\
            .all()
        events_by_year = {}
        for event in all_events:
            events_by_year.setdefault(event.event_year, []).append(event)

        return render_template(
            'report/main_teams_page.html',
            team_stats=team_stats,
            active_event_name=active_event.event_name if active_event else None,
            events_by_year=events_by_year,
            season_labels=season_labels(events_by_year))

    print(f' > Rendering team report page for team number {team_number}')
    if not team_number.isdigit():
        return render_template('error.html', error_message=f'"{team_number}" is not a team number.')
    team_number = int(team_number)

    team_events = db.session\
        .query(Event)\
        .join(MatchData, MatchData.event_id == Event.event_id)\
        .join(MatchTeamData, MatchTeamData.match_id == MatchData.match_id)\
        .filter(
            MatchTeamData.team_number == team_number,
            MatchTeamData.record_hidden == False,
            shown_events())\
        .distinct()\
        .order_by(Event.event_id.desc())\
        .all()
    if len(team_events) == 0:
        return render_template(
            'error.html',
            error_message=f'No scouting data found for team {team_number} in any event.')

    # season drop-down: only seasons with data for this team, newest first (the default)
    years = sorted({event.event_year for event in team_events}, reverse=True)
    year = request.args.get('year', '')
    selected_year = int(year) if year.isdigit() and int(year) in years else years[0]
    team_events = [event for event in team_events if event.event_year == selected_year]

    all_team_events = []
    for event in team_events:
        fields = get_fields(event.event_year, level=['report', 'station', 'alliance'])
        score_groups = []
        for field in fields:
            if field.score_group and field.score_group not in score_groups:
                score_groups.append(field.score_group)

        event_rows = report_rows(event_reports(event.event_id))
        team_rows = [row for row in event_rows if row['report'].team_number == team_number]
        for row in team_rows:
            row['group_totals'] = {group: group_total(row['values'], fields, group) for group in score_groups}

        stats = build_event_team_stats(event.event_id, team_number=team_number)
        stats = pull_archived_stats(stats, event.event_id)[team_number]

        all_team_events.append({
            'event': event,
            'fields': fields,
            'score_groups': score_groups,
            'highlights': team_page_highlights(event.event_year, fields),
            'stats': stats,
            'rows': team_rows,
            'plots': {group: score_plot(team_rows, event_rows, fields, group) for group in score_groups},
        })

    return render_template(
        'report/team_report_page.html',
        team_number=team_number,
        seasons=season_labels(years),
        selected_year=selected_year,
        all_team_events=all_team_events)


@bp.route("/epa")
def report_epa():
    '''EPA shown step by step for one team at one event, using the same code (epa.py)
    as the stats job. TEST events are left out: their practice matches have no scores.'''
    print(' > Rendering EPA report page')
    events = db.session\
        .query(Event)\
        .filter(Event.event_is_test == False)\
        .order_by(Event.event_year.desc(), Event.event_date.desc())\
        .all()
    event = None
    event_id = request.args.get('event_id', type=int)
    for candidate in events:
        if candidate.event_id == event_id or (event_id is None and candidate.event_currently_active):
            event = candidate
    if event is None and events and event_id is None:
        event = events[0]  # no active real event: show the newest one
    if event is None:
        return render_template('report/report_epa.html', events=events, event=None)

    rows, matches = season_epa_matches(event)
    explain = {}
    epas = run_epa(matches, explain)

    # matches per event, in the order they count, e.g. [('SCCHA', 54), ('SCHOP', 37)]
    events_used = []
    for _, event_code in rows:
        if events_used and events_used[-1][0] == event_code:
            events_used[-1][1] += 1
        else:
            events_used.append([event_code, 1])
    event_teams = sorted({team for (m, _), match in zip(rows, matches)
                          if m.event_id == event.event_id for team in match[0] + match[1]})

    team = request.args.get('team', type=int)
    if team not in event_teams:
        team = None
    steps = []
    saved_epa = None
    if team is not None:
        for step in explain['steps']:
            if team not in step['teams']:
                continue
            match, event_code = rows[step['match_index']]
            steps.append({
                'label': f'{event_code} {match.match_number}',
                'partners': [(t, step['before'][t]) for t in step['teams'] if t != team],
                'before': step['before'][team],
                'predicted': step['predicted'],
                'actual': step['actual'],
                'miss': step['miss'],
                'share': step['share'],
                'played': step['played'][team],
                'rate': step['rates'][team],
                'change': step['after'][team] - step['before'][team],
                'after': step['after'][team],
            })
        saved_epa = db.session\
            .query(Calculation.event_epa)\
            .filter(Calculation.event_id == event.event_id, Calculation.team_number == team)\
            .scalar()

    return render_template(
        'report/report_epa.html',
        events=events, event=event, event_teams=event_teams, team=team,
        events_used=events_used, match_count=len(matches), explain=explain,
        steps=steps, final_epa=epas.get(team), saved_epa=saved_epa,
        robots=ROBOTS_PER_ALLIANCE)


@bp.route("/raw/", methods = ['POST', 'GET'])
def report_page():
    print(' > Rendering report page')
    active_event = get_active_event()

    display_event_id = request.values.get('event_id')
    if not display_event_id and active_event:
        print(' > No event ID provided, defaulting to active event')
        display_event_id = active_event.event_id
    display_event = db.session.get(Event, display_event_id) if display_event_id else None
    if not event_is_shown(display_event):
        display_event = None

    event_list = db.session\
        .query(Event.event_id,
               Event.event_code,
               Event.event_year,
               Event.event_currently_active)\
        .filter(shown_events())\
        .order_by(Event.event_year.desc(), Event.event_date.desc())\
        .all()

    if display_event is None:
        return render_template(
            'report/report_raw_matchdata.html',
            rows=[], fields=[], robot_issues=ROBOT_ISSUE_COLUMNS,
            event_list=event_list, display_event_name=None)

    return render_template(
        'report/report_raw_matchdata.html',
        rows=report_rows(event_reports(display_event.event_id)),
        fields=get_fields(display_event.event_year, level=['report', 'station', 'alliance'], active_only=False),
        robot_issues=ROBOT_ISSUE_COLUMNS,
        event_list=event_list,
        display_event_name=display_event.event_name)
