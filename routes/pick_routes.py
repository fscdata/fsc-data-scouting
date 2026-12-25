from flask import Blueprint, render_template
from database_model import db, Event
from field_values import build_event_team_stats
from routes.report_routes import pull_archived_stats, season_labels, summary_columns

bp = Blueprint("pick", __name__, url_prefix="/pick-list")

@bp.route("/")
def pick_landing_page():
    print(' > Rendering pick landing page')

    active_event = db.session\
        .query(Event)\
        .filter(Event.event_currently_active == True)\
        .first()
    if active_event is None:
        return render_template('error.html', error_message='No event is active right now.')

    # always the active event: its teams, and the columns of its season's fields
    team_stats = build_event_team_stats(active_event.event_id, include_all_teams=False)
    team_stats = pull_archived_stats(team_stats, active_event.event_id)

    return render_template('pick_list/main_pick_page.html',
                            team_stats=team_stats,
                            columns=summary_columns(active_event.event_year),
                            active_event_id=active_event.event_id,
                            active_event_name=active_event.event_name,
                            season_label=season_labels([active_event.event_year])[active_event.event_year])
