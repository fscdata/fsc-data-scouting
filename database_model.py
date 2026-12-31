from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey, UniqueConstraint, false
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Team(db.Model):
    __tablename__ = 'frc_teams'
    team_id = Column(Integer, primary_key=True)
    team_name = Column(String(100), nullable=False)

class Event(db.Model):
    __tablename__ = 'events'
    event_id = Column(Integer, primary_key=True)
    event_code = Column(String(10), nullable=False)
    event_code_tba = Column(String(10), nullable=True)
    event_name = Column(String(100), nullable=False)
    event_date = Column(String(20), nullable=False)
    event_year = Column(Integer, nullable=False)
    event_currently_active = Column(Boolean, nullable=False)
    # a TEST event for demos and training: practice schedule, hidden from reports unless active
    event_is_test = Column(Boolean, nullable=False, default=False, server_default=false())

class Season(db.Model):
    __tablename__ = 'seasons'
    season_year = Column(Integer, primary_key=True, autoincrement=False)  # matches Event.event_year
    season_name = Column(String(50), nullable=False)                      # the game's name, e.g. REBUILT

class MatchTeamData(db.Model):
    __tablename__ = 'match_team_data'
    record_id = Column(Integer, primary_key=True)
    # which match and robot slot this report is for (empty only for old test records)
    match_id = Column(Integer, ForeignKey('match_data.match_id'), nullable=True)
    alliance = Column(String(4), nullable=True)   # 'red' or 'blue'
    station = Column(Integer, nullable=True)      # 1, 2, or 3
    # the team the scout reported (usually the schedule's team for that slot)
    team_number = Column(Integer)
    # every-season columns; season values live in MatchTeamFieldValue
    match_fouls = Column(Integer)
    match_tipped = Column(Boolean)
    match_broken = Column(Boolean)
    match_carded = Column(Boolean)
    match_disabled = Column(Boolean)
    match_absent = Column(Boolean)
    record_ip_address = Column(String(20))
    record_hidden = Column(Boolean, default=False)

class MatchData(db.Model):
    __tablename__ = 'match_data'
    __table_args__ = (
        UniqueConstraint('event_id', 'match_type', 'match_number', name='uq_match_data_event_match'),
    )
    match_id = Column(Integer, primary_key=True)
    event_id = Column(Integer)
    match_type = Column(String(50))
    match_number = Column(Integer)
    red_1_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    red_2_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    red_3_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    blue_1_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    blue_2_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    blue_3_id = Column(Integer, ForeignKey('frc_teams.team_id'))
    red_rp = Column(Integer)
    blue_rp = Column(Integer)
    # alliance scores, every season (2026 values are hub points only, see README Season Notes)
    red_auto_score = Column(Integer)
    red_teleop_score = Column(Integer)
    blue_auto_score = Column(Integer)
    blue_teleop_score = Column(Integer)
    red_total_score = Column(Integer)
    blue_total_score = Column(Integer)
    # season values (climbs, human player score, ...) live in MatchFieldValue

class Calculation(db.Model):
    __tablename__ = 'calculated_data'
    __table_args__ = (
        UniqueConstraint('team_number', 'event_id', name='uq_calculated_data_team_event'),
    )
    record_id = Column(Integer, primary_key=True)
    team_number = Column(Integer, ForeignKey('frc_teams.team_id'))
    event_id = Column(Integer)
    # season stats (average climb, ...) live in CalculatedFieldValue
    event_epa = Column(Float)
    event_opr = Column(Float)
    event_dpr = Column(Float)
    event_ccwm = Column(Float)
    tba_rank = Column(Integer)
    last_updated = Column(DateTime)


'''
Season fields (see docs/schema.md and docs/schema-migration-plan.md)

GameFieldSchema lists every season-specific field. The values live in one of
three value tables, picked by the field's `level`:
    report   -> MatchTeamFieldValue (one value per scouting report)
    station  -> MatchFieldValue     (one value per robot slot in a match)
    alliance -> MatchFieldValue     (one value per alliance in a match, station 0)
Only one value_* column is filled in on each value row, picked by the field's `type`.
'''
class GameFieldSchema(db.Model):
    __tablename__ = 'game_field_schema'
    __table_args__ = (
        UniqueConstraint('event_year', 'field_name', name='uq_game_field_schema_year_name'),
    )
    field_id = Column(Integer, primary_key=True)
    event_year = Column(Integer, nullable=False)
    field_name = Column(String(50), nullable=False)
    label = Column(String(100), nullable=False)
    type = Column(String(10), nullable=False)        # int / float / bool / string
    phase = Column(String(20), nullable=False)       # auto / teleop / endgame / strategy / match / general
    agg = Column(String(20), nullable=False)         # sum / avg / none
    display_order = Column(Integer, nullable=False)
    level = Column(String(10), nullable=False)       # report / station / alliance
    source = Column(String(20), nullable=False)      # scout / official_api / human_form
    api_path = Column(String(100), nullable=True)    # for official_api fields, e.g. 'endGameTowerRobot{station}'
    options = Column(String(200), nullable=True)     # comma-separated choices for drop-down fields
    score_group = Column(String(20), nullable=True)  # fields that add up to a total, e.g. 'fuel'
    active = Column(Boolean, nullable=False, default=True)

class MatchTeamFieldValue(db.Model):
    __tablename__ = 'match_team_field_values'
    __table_args__ = (
        UniqueConstraint('record_id', 'field_id', name='uq_match_team_field_values_record_field'),
    )
    value_id = Column(Integer, primary_key=True)
    record_id = Column(Integer, ForeignKey('match_team_data.record_id'), nullable=False)
    field_id = Column(Integer, ForeignKey('game_field_schema.field_id'), nullable=False)
    value_int = Column(Integer, nullable=True)
    value_float = Column(Float, nullable=True)
    value_bool = Column(Boolean, nullable=True)
    value_string = Column(String(100), nullable=True)

class MatchFieldValue(db.Model):
    __tablename__ = 'match_field_values'
    __table_args__ = (
        UniqueConstraint('match_id', 'field_id', 'alliance', 'station', name='uq_match_field_values_match_field_slot'),
    )
    value_id = Column(Integer, primary_key=True)
    match_id = Column(Integer, ForeignKey('match_data.match_id'), nullable=False)
    field_id = Column(Integer, ForeignKey('game_field_schema.field_id'), nullable=False)
    alliance = Column(String(4), nullable=False)     # 'red' or 'blue'
    station = Column(Integer, nullable=False)        # 1, 2, 3 for one robot; 0 for the whole alliance
    value_int = Column(Integer, nullable=True)
    value_float = Column(Float, nullable=True)
    value_bool = Column(Boolean, nullable=True)
    value_string = Column(String(100), nullable=True)

class CalculatedFieldValue(db.Model):
    __tablename__ = 'calculated_field_values'
    __table_args__ = (
        UniqueConstraint('calc_record_id', 'field_id', name='uq_calculated_field_values_calc_field'),
    )
    value_id = Column(Integer, primary_key=True)
    calc_record_id = Column(Integer, ForeignKey('calculated_data.record_id'), nullable=False)
    field_id = Column(Integer, ForeignKey('game_field_schema.field_id'), nullable=False)
    value_int = Column(Integer, nullable=True)
    value_float = Column(Float, nullable=True)
    value_bool = Column(Boolean, nullable=True)
    value_string = Column(String(100), nullable=True)