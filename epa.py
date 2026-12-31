'''
EPA (Expected Points Added), the SC Scouting Alliace version of the Statbotics rating.

Each team has one number: the points it adds to its alliance's score.
  * An alliance's predicted score is the sum of its 3 teams' EPAs.
  * After a match, the miss (actual - predicted) is split evenly over the 3 teams,
    and each team's EPA moves part of the way toward it.
  * A team's EPA moves more in its first matches (it's still being learned)
    and less once it has played about 12.
Scores leave out foul points (auto + teleop), like Statbotics. Only matches we
import count: our events, qualification matches, from the current season.

2026 is different: its stored auto/teleop scores are hub points only (see README
"Season Notes"), so 2026 EPA is hub-point EPA.

Used by the stats job (cron/calculate_report_data.py), which saves EPA, and by the
/report/epa page, which shows the same math step by step. docs/epa.md explains it.
'''
import statistics

from database_model import db, Event, MatchData

ROBOTS_PER_ALLIANCE = 3


def epa_rate(matches_played):
    """How far a team's EPA moves after a match: 1/3 for its first 6 matches, down to 1/5 by its 12th (Statbotics' rate)."""
    return 2 / 3 * min(0.5, max(0.3, 0.5 - 0.2 / 6 * (matches_played - 6)))


def run_epa(matches, explain=None):
    """EPA for every team, from matches in the order they were played.

    matches: list of (red_teams, blue_teams, red_score, blue_score), with 3 team numbers
    per alliance and scores without foul points.
    Returns {team_number: epa}, rounded to 2 decimals. {} if there are no matches.

    explain: an optional dict. If given, it is filled with every step of the math:
    'mean', 'stdev', 'start_epa', and 'steps' (one dict per alliance per match).
    """
    scores = [score for _, _, red, blue in matches for score in (red, blue)]
    if not scores:
        return {}
    # every team starts a little below an average robot (season average / 3, minus 0.2 standard deviations)
    mean, stdev = statistics.mean(scores), statistics.pstdev(scores)
    start_epa = mean / ROBOTS_PER_ALLIANCE - 0.2 * stdev
    if explain is not None:
        explain.update(mean=mean, stdev=stdev, start_epa=start_epa, steps=[])

    epas = {}
    matches_played = {}
    for match_index, (red_teams, blue_teams, red_score, blue_score) in enumerate(matches):
        # predict both alliances before changing anyone's EPA
        updates = []
        for alliance, teams, actual in (('red', red_teams, red_score), ('blue', blue_teams, blue_score)):
            before = {team: epas.get(team, start_epa) for team in teams}
            predicted = sum(before.values())
            share_of_miss = (actual - predicted) / ROBOTS_PER_ALLIANCE
            updates.append((alliance, teams, before, predicted, actual, share_of_miss))
        for alliance, teams, before, predicted, actual, share_of_miss in updates:
            played = {team: matches_played.get(team, 0) for team in teams}
            rates = {team: epa_rate(played[team]) for team in teams}
            for team in teams:
                epas[team] = before[team] + rates[team] * share_of_miss
                matches_played[team] = played[team] + 1
            if explain is not None:
                explain['steps'].append({
                    'match_index': match_index, 'alliance': alliance, 'teams': teams,
                    'before': before, 'predicted': predicted, 'actual': actual,
                    'miss': actual - predicted, 'share': share_of_miss,
                    'played': played, 'rates': rates,
                    'after': {team: epas[team] for team in teams},
                })

    return {team: round(epa, 2) for team, epa in epas.items()}


def season_epa_matches(event):
    """The matches EPA uses as of `event`: its season's real (non-TEST) qualification matches
    with official results, at this event and the events before it, in the order they were played.

    A match counts once its results are imported (RP set) and it has auto and teleop
    scores for both alliances.
    Returns (rows, matches): rows are (MatchData, event_code) for labels, and matches are
    the (red_teams, blue_teams, red_score, blue_score) tuples run_epa() takes.
    """
    rows = db.session\
        .query(MatchData, Event.event_code)\
        .join(Event, Event.event_id == MatchData.event_id)\
        .filter(
            Event.event_year == event.event_year,
            Event.event_date <= event.event_date,
            Event.event_is_test == False,
            MatchData.match_type == 'Qualification',
            MatchData.red_rp != None,
            MatchData.red_auto_score != None,
            MatchData.red_teleop_score != None,
            MatchData.blue_auto_score != None,
            MatchData.blue_teleop_score != None)\
        .order_by(Event.event_date, Event.event_id, MatchData.match_number)\
        .all()
    matches = [
        ([m.red_1_id, m.red_2_id, m.red_3_id],
         [m.blue_1_id, m.blue_2_id, m.blue_3_id],
         m.red_auto_score + m.red_teleop_score,
         m.blue_auto_score + m.blue_teleop_score)
        for m, _ in rows]
    return rows, matches
