# Developer To-Do List

## Short Term Projects

### Add logo and icon for branding

* Lightweight effort, easy HTML adjustments to templates. Logos available in Discord server.
* Make a favicon from minimal logo, adjust design of template to include logo on header of all pages.

### Additional graphs

* Specific graphs/data to be prioritized by Scouting Alliance members.
* Backend integration may get interesting based on multi-season transition of data fields, but this can still be started on.

## Medium Term Projects

### Bring more color to the website

* First year's focus was functionality, this year we want some more visual appeal.
* Need alliance input and iteration on designs/colors (Postpone until after SCRIW [Oct 2026])

### Include Statbotics EPA (replaced by our own EPA, 2026-12-18)

* Statbotics was down for months (every v3 data endpoint returned 500, and www.statbotics.io showed "402 Payment required / DEPLOYMENT_DISABLED" on 2026-12-18). An unofficial mirror (api-statbotics.popcornpenguins.com) works but is run by one person.
* **Done instead:** the stats job calculates EPA itself (`run_epa` in `epa.py`, also used by the `/report/epa` step-by-step page), with the core of Statbotics' method, from the qualification matches we import. Checked on the 2026 SC season (full scores fetched from FIRST): correlation 0.997 with Statbotics, average gap 2.1 points.
* Limits: only matches at our events count, no starting values from past seasons, total points only (no auto/teleop/endgame EPA). 2026 EPA uses the stored hub-only scores (README Season Notes); from our database it ranks SCCMP teams with correlation 0.960 to Statbotics' full-points EPA. Several 2026 events are missing results for their later matches (SCHOP 37/52, SCHAR 41/62, SCCMP 45/62 imported), which lowers that.
* Possible later: starting values from the previous season, or auto/teleop EPA.

### Calculate TBA statistics locally? (decide in the 2027 season)

1. In `cron/calculate_report_data.py`, use the event's qualification matches that have results. The score is `red_total_score`/`blue_total_score` (FIRST `totalPoints`, fouls included). Don't use auto + teleop or playoff matches: TBA doesn't.
2. Build one row per alliance per match: a 1 in each of its 3 teams' columns, and its score. `numpy.linalg.lstsq` gives OPR. Solve again with the opponent's score to get DPR. CCWM = OPR − DPR.
3. Get the rank from the FIRST API rankings endpoint (`/{year}/rankings/{event_code}`), not TBA.
4. Save to `event_opr`, `event_dpr`, `event_ccwm`, `tba_rank` in place of the TBA call (and rename `tba_rank` with a migration if TBA is dropped).

## Long Term Projects

### Pit scouting

* The `/report/` link to the old Google Sheet is commented out in `templates/report/main_report_page.html` until this is built.


### Improve admin tools

Before and during events, there are a number of "background" processes which need to happen to prepare the system for upcoming matches. (Ensuring teams are entered, new events are entered, match participants are pulled from FIRST API...)

* Improve workflow of background operations for API queries
  * Webhooks?
  * Add error handling to avoid re-doing operations that might bork data
* Add documentation
* Determine how to arrange access for scouting leads during events
* Outline procedures and create documentation
  * how-to
  * responsibilities

### QA warning: scheduled teams missing from `frc_teams`

* The schedule import saves every team in the FIRST schedule, even if the team isn't in `frc_teams`. Scouting still works, but that team's report page fails.
* Add a WARN section to the admin QA page that lists scheduled teams for the active event that aren't in `frc_teams`, so an admin can add them before scouting starts. Not adding teams automatically, admin adds them on the teams page.

### "Test week" for testing and training

* Set aside a practice event before the season (or between events) where the full system runs end to end with fake or practice-match data.
* Testing: try new code and schema changes on a real event workflow (event setup, schedule import, scouting, official results, reports) before it matters.
* Training: new scouts practice the forms on their phones, and admins and scouting leads practice the background steps.
* Keep test data separate and easy to remove, so it doesn't end up mixed into real event data (as happened with the WEEK0 test reports in 2026).

### Admin page for scouted field maintenance

* After the schema overhaul, each season's scouted fields live in the `game_field_schema` table.
* For 2027, the new season's fields are added with a backend migration.
* Idea: an admin page to add, edit, reorder, and retire fields without a code change or migration.
* Revisit in upcoming developer discussions.

### Overhaul schema to be dynamic and accomodate points from any season

* Big project, may require multiple developer involvement simultaneously.
* Not to be started until ~November 2026, after all 2026 season events are completed and data is accumulated.
* Take database archive before ANY work starts.
* Merge 2026-season-revision branch to develop and main.
* Begin new 2027-season branch from develop.
* Ref. `schema.md` outline of changes.