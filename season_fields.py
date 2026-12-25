"""Each season's scouted fields, used by `flask seed-fields` to fill game_field_schema.

How to add a new season (for example at kickoff):
  1. Add a list like FIELDS_2026 below and put it in SEASON_FIELDS. 
     Add the game's name to SEASON_NAMES (shown in the team page's
     season drop-down).
  2. Write alembic migration that inserts the same rows into
     game_field_schema, and the name into seasons (see
     migrations/versions/c7e2a9d41f3b_... and f2b8d4a6c1e9_... for
     examples), so existing databases get them with `flask db upgrade`.
  3. New databases get them with `flask seed-fields`.
  4. Add config/<year>.json (see config/2026.json):
     * "team_page_highlights": which stats the team page lists under "Average
       Information". Each entry is {"group": "<score_group>"} or
       {"field": "<field_name>"}; without it, every score group is listed.
     * "season_notes": a list of sentences shown under the season on the
       Info > Season Notes page. Add notes here any time.
No route or template changes should be needed.

Columns, in order:
  field_name    key for the value; also the form input (computer) name
  label         (friendly) text shown to people
  type          [int / float / bool / string]
  phase         form section: [auto / teleop / endgame / strategy / match / general]
  agg           how reports roll up into a team stat: [sum / avg / none]
  display_order order inside the phase
  level         report (per scouting report), station (per robot, official),
                alliance (per alliance per match)
  source        scout / official_api / human_form
  api_path      where an official_api value is in the FIRST API score response
                ('a.b' = nested key, {station} = 1, 2, or 3)
  options       drop-down choices, 'value=label,value=label'
  score_group   fields that add up to a total (e.g. auto + teleop fuel)
  active        False hides the field from forms, but keeps its data
"""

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

FIELDS_2027 = [
    
]

SEASON_FIELDS = {
    2026: FIELDS_2026,
    2027: FIELDS_2027
}

# each season game name, stored in the seasons table
SEASON_NAMES = {
    2026: 'REBUILT',
    2027: 'BIOCORE'
}

COLUMNS = ['field_name', 'label', 'type', 'phase', 'agg', 'display_order', 'level',
           'source', 'api_path', 'options', 'score_group', 'active']

# official_api fields store text from FIRST; this turns it into the stored number
# (see README "Season Notes"). Values not listed are stored as-is.
API_VALUE_CONVERSIONS = {
    'auto_tower': {'None': 0, 'Level1': 1, 'Level2': 2, 'Level3': 3},
    'endgame_tower': {'None': 0, 'Level1': 1, 'Level2': 2, 'Level3': 3},
}
