from flask import Blueprint, render_template, request, redirect
from database_model import db, Event, Season
from field_values import get_fields
from routes.report_routes import load_season_config, season_labels

bp = Blueprint("info", __name__, url_prefix="/info")

'''
Info routes for info pages
'''
@bp.route("/")
def info_general():
    print(' > Rendering general info page')
    return render_template('info/info_general.html')

@bp.route("/dictionary")
def info_dictionary():
    print(' > Rendering info dictionary page')
    return render_template('info/info_dictionary.html')

@bp.route("/how-to-scout")
def info_how_to_scout():
    print(' > Rendering info how to scout page')
    return render_template('info/info_how_to_scout.html')

@bp.route("/season-notes")
def info_season_notes():
    '''One section per season, newest first. What is scouted and what comes from FIRST
    is built from the season's fields; the notes come from config/<year>.json.'''
    print(' > Rendering info season notes page')
    years = {year for (year,) in db.session.query(Season.season_year)} | \
            {year for (year,) in db.session.query(Event.event_year).filter(Event.event_is_test == False)}
    labels = season_labels(years)
    seasons = []
    for year in sorted(years, reverse=True):
        seasons.append({
            'label': labels[year],
            'scouted': get_fields(year, source='scout', active_only=False),
            'human_form': get_fields(year, source='human_form', active_only=False),
            'official': get_fields(year, source='official_api', active_only=False),
            'notes': load_season_config(year).get('season_notes', []),
        })
    return render_template('info/info_season_notes.html', seasons=seasons)

@bp.route("/2027-upgrades")
def info_2027_upgrades():
    print(' > Rendering info 2027 upgrades page')
    return render_template('info/info_2027_upgrades.html')