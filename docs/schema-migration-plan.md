# Schema Overhaul: Migration Plan

> **Status: Steps 0–5 done on the local working copy (2026-12-18). Production not changed;
> Step 6 is next.**
> Branch: `feature/2027-season-revision`.
> Companion to [schema.md](schema.md), which describes the target tables for scouting
> data. This plan **extends** schema.md: it also normalizes `match_data`, which
> schema.md left out. It covers what the 2026 data actually looks like, the
> order of work, and how we test.

## Ground rules

* Production is SQLite. All work happens on a **local copy** first. Production is not
  changed until the local migration is done and tested.
* Database files in `instance/`:
  * `scouting_fixed.db`: untouched copy of production from 2026-12-16, downloaded
    **after** the admin fixes (records 19, 96, and 111 corrected; teams 9976 and 9982
    added). This is the real test data. Never write to it.
  * `scouting_prod_20261216.db`: production earlier the same day, before those fixes.
    Reference only.
  * `scouting_2026_archive.db`: older local copy (Sep 2026). Backup only.
  * `scouting.db`: the working copy. If anything goes wrong, delete it, copy
    `scouting_fixed.db` again, and hide records 1 and 5.
* Production will move to Cloud SQL (MySQL) some day, so migrations use Alembic
  operations and portable SQL only, with nothing that works only in SQLite.
* The migration happens in two steps. Step 1 **adds** new tables and copies data into
  them. Step 2 **removes** the old columns, only after the Scouting Alliance confirms the
  new pages show the right numbers.

## The rule for every table

> Anything that exists in **every** season stays as a normal column.
> Anything that is **season-specific** moves out into a value table and links back
> to its parent row (`match_data` by `match_id`, `match_team_data` by `record_id`).

## What the production data looks like

From `scouting_prod_20261216.db`: 7 events, 361 matches, 1,702 scouting reports. Where
the admin fixes changed a finding, the table says so.

| Finding | What it means for us |
|---|---|
| **SCHAR (event 4) has its schedule imported twice**: 62 matches, each with two rows. The teams are the same in both copies, and only the first copy has results. | The copy step must remove the second copies first. Then a unique rule on `(event_id, match_type, match_number)` stops this from happening again. No scouting report points at a `match_id` yet, so deleting them is safe. |
| Climb values are **text** (`'None'`, `'Level1'`, `'Level2'`, `'Level3'`) in both `match_data` and `match_team_data`, even though the columns are `Integer`. (The older archive had no `Level3`; production does.) | The copy step converts them to numbers 0–3 (see Decisions). |
| `match_team_data.auto_climbed`, `endgame_climb_level`, and `alliance_human_fuel` are **copies** of `match_data` values, made by `enhance_match_team_data()`. | They don't get migrated. The new design reads them from the match, so there's only one copy. |
| Where both exist, the climb copies always match. But 25 reports are missing climb copies, 158 are missing human-player copies, and 2 human copies are out of date (event 5, match 15: copy says 32, the match says 29). | Reading straight from the match fixes all of these. Some numbers on the reports **will** change. This is expected, and the "before" comparison must account for it. |
| 4 reports point at a match that doesn't exist: record 1 (match 999, team 123456), record 5 (match 200), record 107 (match 177), and record 130 (match 211). All 4 are hidden. | Records 1 and 5 are WEEK0 test entries. They get no `match_id`. Records 107 and 130 are typos for matches 17 and 21, and they get linked to those matches (see Decisions). |
| 8 reports listed a team that isn't in that match. **Fixed in production:** record 19 (10615 → 10619), record 96 (3485 → 3489), and record 111 (11242 → 11424) were typos. **5 remain** in `scouting_fixed.db`: records 15, 17, 251, and 1188 (hidden) and record 328 (event 2, match 54, team 6167, visible). | They keep their `match_id` but get no station, so no official climb or human values attach to them. The QA page should list them. |
| 5 teams with visible reports weren't in `frc_teams`, so their team pages failed (500). **Fixed in production:** 9976 and 9982 (SCCOL off-season numbers) were added, and the other three were the typos above. | A QA warning for this is a separate goal in [todo.md](todo.md), not part of the migration. |
| `calc_auto_score`, `calc_teleop_score`, and `event_avg_score` are always empty. `event_climb` is always 0 (averaging text gives 0). | Drop them. Average climb gets recalculated. |
| `auto_traveled` and `teleop_traveled` have some 2026 data, but the form no longer asks for them. One report (1490) stores the text `'None'` in both. | Copy them over as numbers, marked inactive. `'None'` text counts as empty. |
| `strategy_defense_actions` has values of 60 and 99. Everything else is 0–17. | Copy them as-is. A later QA check can flag them. |

## Target tables

### `match_data`: keep what exists every season

| Keep | Move out (2026-only) |
|---|---|
| `match_id`, `event_id`, `match_type`, `match_number` | `red_1_auto_climb` … `blue_3_auto_climb` (6) |
| `red_1_id` … `blue_3_id` (3 robots per alliance, every year) | `red_1_endgame_climb` … `blue_3_endgame_climb` (6) |
| `red_rp`, `blue_rp` | `red_human_score`, `blue_human_score` |
| `red_auto_score`, `red_teleop_score`, `blue_auto_score`, `blue_teleop_score` | |
| **New:** `red_total_score`, `blue_total_score` | |

Add a unique rule on `(event_id, match_type, match_number)`.

**Alliance score columns.** Every FRC game has an alliance auto score, teleop score, and
final score, and FIRST reports them, so they stay on `match_data`. The auto and teleop
columns already exist. The final score is new.

* **Where they come from:** the alliance-level totals in the FIRST API score response,
  covering **every** way to score that season. Past seasons had `autoPoints`,
  `teleopPoints`, and `totalPoints` on each alliance, and the `/matches` endpoint has
  `scoreRedAuto` and `scoreRedFinal`. Before writing the import code, save one real 2026
  response to confirm the names, and keep it in `docs/` for next season.
* **The 2026 values stay exactly as recorded.** They are hub points only
  (`hubScore.autoPoints` and `hubScore.teleopPoints`), not full alliance totals. The 2026
  final score stays empty. The migration does not change these columns, and nothing
  re-fetches 2026 scores. They were used for 2026 analysis, and reports must not change.
  The README's Season Notes ("2026 REBUILT") explain this for data users.

### `match_field_values`: new, holds season-specific match values

| column | purpose |
|---|---|
| `value_id` | PK |
| `match_id` | FK → `match_data.match_id` |
| `field_id` | FK → `game_field_schema.field_id` |
| `alliance` | `red` or `blue` |
| `station` | `1`, `2`, or `3` for one robot. `0` for the whole alliance. We use `0` instead of empty so the unique rule works, because the database treats every empty value as different. |
| `value_int`, `value_float`, `value_bool`, `value_string` | Only one is filled in, picked by the field's `type` (same as schema.md) |

Unique rule on `(match_id, field_id, alliance, station)`.

Example: in match 12, red robot 2's endgame climb to Level 1 is stored as
`(match_id=…, field=endgame_tower, alliance='red', station=2, value_int=1)`.

### `match_team_data`: keep what exists every season

Same as schema.md, plus three new columns that link each report to its match:

| new column | purpose |
|---|---|
| `match_id` | FK → `match_data.match_id`. Filled in from `event_id` + `match_number`, plus the two typo fixes in Decisions. Empty only for test records 1 and 5, so this column allows empty values. |
| `alliance`, `station` | Which robot slot the scout watched. The scout already picks this on the routing page, but it isn't saved today. Filled in by finding the team in its match. Empty for the 8 reports whose team isn't in the match. |

With `match_id` + `alliance` + `station`, a report can find its robot's official
values directly, so nothing needs to be copied onto the report anymore.

`event_id` and `match_number` are copied into `match_id` in Step 1 and dropped in Step 5
(see Decisions). Between those steps they stay only so the check script can compare.

### `game_field_schema`: one list of fields for every level

Columns from schema.md, plus:

| column | purpose |
|---|---|
| `level` | `report` (one value per scouting report → `match_team_field_values`), `station` (one value per robot per match → `match_field_values`), or `alliance` (one value per alliance per match → `match_field_values`, station `0`) |
| `source` | `scout`, `official_api`, or `human_form`. The robot scout form shows only `scout` fields. |
| `api_path` | For `official_api` fields, where the value is found in the FIRST API response, such as `autoTowerRobot{station}` or `endGameTowerRobot{station}`. `api_call_match_data` loops over these instead of naming each value. |
| `options` | Choices for drop-down fields (`None,Level1,Level2`). |
| `score_group` | Fields that add up to a total (such as `fuel`), so graphs and "total fuel" aren't hardcoded. |
| `active` | `False` hides a field from forms but keeps its data. |

**2026 fields: 17 rows in total**

| level | source | fields |
|---|---|---|
| report | scout | `auto_fuel_score`, `auto_climb_try`, `auto_traveled` (inactive), `teleop_fuel_score`, `teleop_traveled` (inactive), `endgame_climb_try`, 6 × `strategy_*` flags, `strategy_defense_actions`, `match_beached` (14) |
| station | official_api | `auto_tower` (`autoTowerRobot{station}`), `endgame_tower` (`endGameTowerRobot{station}`): type `int`, values 0–3 (2) |
| alliance | human_form | `human_fuel_score` (1) |

### `calculated_data` / `calculated_field_values`

Same as schema.md. `event_climb` and `event_avg_score` move out, and the cron job fills
`calculated_field_values` using each field's `agg` rule.

## Steps

### 0. Set up and save a "before" snapshot

1. Copy `scouting_fixed.db` to `scouting.db`. Check that `flask db upgrade`
   reports `a1c3e9f2d4b6` (already up to date).
2. Hide test reports 1 and 5 in `scouting.db` (`record_hidden = 1`). This was done
   on 2026-12-16. Do it again whenever `scouting.db` is recopied from the snapshot.
3. **Before changing any code**, use the current app to save every report page for all 7
   events: event stats, team pages, the pick list, the raw data view, and CSV exports.
   Keep them in a folder that isn't committed. This is the answer key.

**Done 2026-12-16**, from `scouting_fixed.db` (git commit `3fb2f40` code, plus the
uncommitted doc and template edits, none of which affect report output). Saved in
`instance/before_snapshot_fixed/`. **Every page returns 200.**

| Folder or file | Contents |
|---|---|
| `pages/` | 78 HTML pages: home, report landing, all-teams, pick list, event stats and raw data for all 7 events, a team page for each of the 58 teams with visible reports, admin QA, admin data list. Pages with graphs also have a `.noimg.html` copy, with each image replaced by a short hash, for easier comparing. |
| `csv/` | CSV export for each of the 7 events (`min_match_id` 0). |
| `stats/` | The `build_event_team_stats` + `pull_archived_stats` dictionaries for each event as JSON. These are the numbers to compare by script. |
| `manifest.json` | Every URL with its status code and size. |
| `save_snapshot.py` | The script that made it. Run it into a new folder for the "after" snapshot: `python instance/before_snapshot_fixed/save_snapshot.py <new folder>`. It uses Flask's test client and only reads from the database. |

`instance/before_snapshot_20261216_SUPERSEDED/` was taken before the production fixes.
Don't compare against it.

**Windows gotcha:** team 9477 is named "Lambda (λ)". `report_team_page` prints team
names, and on Windows a redirected stdout uses cp1252, which can't write λ, so the page
returned 500 during capture. Production (Linux, UTF-8) isn't affected. The script now
forces UTF-8 output. The new code should not `print` user-entered text, or should be
safe if it does.

### 1. Additive migration (one Alembic revision)

In this order:
1. Delete the duplicate SCHAR `match_data` rows: for each `(event_id, match_type,
   match_number)`, keep the row with the lowest `match_id`. Then add the unique rule.
2. Create `game_field_schema`, `match_team_field_values`, `match_field_values`, and
   `calculated_field_values`. Add `match_id`, `alliance`, and `station` to `match_team_data`.
   Add the empty `red_total_score` and `blue_total_score` columns to `match_data`.
3. Insert the 17 rows for 2026 into `game_field_schema` (`op.bulk_insert`).
4. Copy the data:
   * fill in `match_id`, `alliance`, and `station` on each report. Records 107 and 130
     use the corrected match (event 2, matches 17 and 21), not their typed match number.
     The fix is only applied when the record still has exactly the typed values (event 2,
     match 177 / 211, team 4083 / 8137). On any other database it's skipped, so a
     different record that happens to have the same `record_id` is never mislinked.
   * copy the 14 report-level columns into `match_team_field_values`
   * copy the 14 season-specific `match_data` columns into `match_field_values`,
     converting climb text to numbers: `'None'`→0, `'Level1'`→1, `'Level2'`→2,
     `'Level3'`→3, empty stays empty. Any other value stops the migration with an
     error instead of guessing.
5. Don't remove anything yet.

Add a check script, `cron/verify_field_backfill.py`, that compares every old column with
its new value (after applying the climb conversion) and prints the mismatch count. The count must be 0. It also checks:
* the number of `match_data` rows = the number of distinct matches (no duplicates left)
* every report has a `match_id` except test records 1 and 5
* every report has a station except test records 1 and 5 and the 5 known team mismatches
  (records 15, 17, 251, 328, 1188)

**Done 2026-12-16 on the working copy.** Files:
* [database_model.py](../database_model.py): the new models and columns. The old
  columns are still there, each marked with a `TODO (schema overhaul Step 5)` comment.
* [migrations/versions/c7e2a9d41f3b_season_fields_step1_additive.py](../migrations/versions/c7e2a9d41f3b_season_fields_step1_additive.py)
* [cron/verify_field_backfill.py](../cron/verify_field_backfill.py): run
  `python cron/verify_field_backfill.py --original instance/scouting_fixed.db`.
  It works out the expected values separately from the migration's code. With
  `--original`, it also checks that every original column of every original table is
  unchanged.

Results on `scouting.db` (copy of `scouting_fixed.db`, records 1 and 5 hidden):

| Check | Result |
|---|---|
| Duplicate `match_data` rows deleted | 62 (all SCHAR, no results, same teams as the kept row) |
| Reports linked to a match | 1,700 of 1,702. Not linked: 1, 5. Records 107 → match 17 and 130 → match 21. |
| Reports with no station | 15, 17, 251, 328, 1188 (as expected) |
| Values copied | 21,092 report values, 3,258 match values |
| Check script | **0 problems**: 23,828 report values and 4,186 match values checked; all 2,270 original rows in the 5 original tables unchanged |
| Check script catches errors | Yes. On a scratch copy with 4 planted errors (a changed value, a deleted value, a wrong station, a changed original column), it reported all of them. |
| Undo and run again | `flask db downgrade a1c3e9f2d4b6` removes every new table and column. `flask db upgrade` again gives the same result and passes the check. |
| Current app after Step 1 | All 78 pages and 7 stats files are identical to the before snapshot. The 7 CSV exports gain 3 columns (`match_id`, `alliance`, `station`), because the export includes every column in the table. All original values are identical. Step 3 rewrites the export, and production only gets Step 1 together with Step 3. |

Things found while building it:
* Record 1490 (event 6) stores the **text** `'None'` in `auto_traveled` and
  `teleop_traveled`, probably saved by the admin edit form. The migration treats it
  as empty. The rewritten admin edit form (Step 3) must not turn empty values into
  `'None'`.
* The "traveled" fields are drop-downs with 3–4 choices (0 = no motion, 1 = within
  alliance zone, ...), not yes/no, so they're stored as `int` with `options`.
* Bool fields use `agg` = `avg`, which means "share of matches" (for example, 0.25 =
  attempted a climb in 25% of matches). `phase` also allows `strategy` and `match`, to
  match the form's sections.
* **New database gap:** `flask init-db` creates the new tables from the models, but it
  doesn't add the 2026 rows to `game_field_schema` (only the migration does). A brand
  new database therefore has no fields. Fix this in Step 3, for example with a
  `flask seed-fields` command that adds the 2026 rows, and update the README's
  database setup steps.

### 2. Shared helpers (new file `field_values.py`)

* `get_field_headers(year, level)`: the field list in display order.
* `get_report_values(record_ids)`: `{record_id: {field_name: value}}`.
* `get_match_values(match_ids)`: `{match_id: {(alliance, station): {field_name: value}}}`.
* `get_robot_official_values(report)`: the station values plus the alliance values for
  that report's robot. This replaces the copies `enhance_match_team_data()` used to make.
* `save_report_values(...)` and `save_match_value(...)`.
* `build_event_team_stats(event_id)`: **one** version, used by the event page, team
  page, and pick list. "Avg human" = that alliance's `human_fuel_score` ÷ 3, read from
  the match.

**Done 2026-12-16:** [field_values.py](../field_values.py). Nothing uses it yet; Step 3
switches the routes over. It contains:

| Function | What it does |
|---|---|
| `get_fields(year, level, source, active_only)` | The season's fields in form/table order (`PHASE_ORDER`, then `display_order`) |
| `get_event_year(event_id)`, `field_options(field)` | Small lookups. `field_options` turns `'0=no motion,...'` into `[(0, 'no motion'), ...]`. |
| `get_report_values(record_ids)` | `{record_id: {field_name: value}}` |
| `get_match_values(match_ids)` | `{match_id: {(alliance, station): {field_name: value}}}`. Alliance values are under station 0. |
| `robot_official_values(match_values, report)`, `get_robot_official_values(report)` | One report's station values plus its alliance's values. This replaces the copies. |
| `find_station(match, team_number)` | `('red', 2)`, or `(None, None)` if the team isn't in the match |
| `parse_form_value(field, raw)` | Form text to the field's type. Raises `FieldValueError` with a message safe to show a scout (negative numbers, not a number, not one of the options). Text `'None'` counts as empty. |
| `save_report_values(record_id, values, year)`, `save_match_value(...)` | Add, update, or (with `None`) delete values. They don't commit, so a report and its values are saved together. |
| `aggregate(field, values)` | One field's team stat from its `agg` rule. Skips missing values. Divides alliance-level values by 3. |
| `build_event_team_stats(event_id, include_all_teams, team_number)` | The single stats builder. Reports are found through `match_id`. It includes teams with reports even if they're not in `frc_teams` ('Unknown team'). |

Tested on the working copy:
* `build_event_team_stats` against `before_snapshot_fixed/stats` for all 7 events:
  the same teams, and **identical** `match_count`, total fuel, and average fuel.
* Average human player score: changes at SCHAR and SCCMP (copy fixes) and at SCHOP
  and SCCOL (missing scores now skipped). See Decisions.
* `parse_form_value`, `save_report_values`, and `save_match_value` were tried inside a
  transaction that was then rolled back. The database checksum didn't change.

### 3. Update the code

| Area | Files | Change |
|---|---|---|
| Schedule import | `admin_routes.api_call_schedule_data` | Same as now. The new unique rule turns a double import into an error message instead of duplicate rows. |
| Official results | `admin_routes.api_call_match_data` | Save RP and the alliance auto, teleop, and total scores onto `match_data`, using the full alliance totals instead of `hubScore`. Loop over `official_api` fields and read each one with its `api_path`. Convert climb text from the API to 0–3 before saving, using the same conversion as the migration. |
| Copying onto reports | `admin_routes.request_api_match_data`, `enhance_match_team_data` | **Remove.** Nothing gets copied anymore. |
| Human-player form | `scout_routes.add_scout_data_human` | Save `human_fuel_score` into `match_field_values` (alliance level). |
| Robot scout form | `scout_routes.py`, `scout/scout_robot_page.html` | Build the form from `scout` fields. Save `match_id`, `alliance`, and `station` with the report (no `event_id` or `match_number`). |
| Everything that filters reports by event or match | `report_routes.py`, `admin_routes.py`, `cron/calculate_report_data.py` | Join `match_data` on `match_id` and filter by `match_data.event_id`. About 9 queries remain after the rewrites above: event stats, CSV export (`match_number >=`), team page event list, raw view, duplicate check, missing-reports check, admin data list, admin edit. The admin edit form picks a match instead of typing a match number, and the station is found again from that match. |
| Admin edit and QA | `admin_routes.py`, `admin/*.html` | Build the edit form from the field list. Duplicate check compares all fields for the year. Missing-reports check stays the same (`red_rp`). Add a list of reports whose team isn't in the match. |
| Reports and pick list | `report_routes.py`, `pick_routes.py`, `report/*.html` | Use the shared helpers. Tables loop over the fields. The CSV export has one column per field (report and official values). |
| Stats job | `cron/calculate_report_data.py` | Use the `agg` rules → `calculated_field_values`. |
| Old scripts | `cron/query_official_match_data.py`, `cron/enhance_match_data.py` | Delete. They're old copies of the admin code and would break against the new tables. |

**Done 2026-12-17** (on the working copy; nothing committed). What changed:

* New [season_fields.py](../season_fields.py) holds the field rows (the same 17 as the
  migration) and the climb text → number conversion. `flask seed-fields` adds missing
  rows to a new database (README updated). Jinja gets the filter `field_value` (`--`,
  Yes/No, 2 decimals) and the global `field_options`.
* New [templates/field_input.html](../templates/field_input.html): one `field_input`
  macro for every form (drop-down, checkbox, number box with +/- buttons, text box).
* Scout forms, admin edit/list/QA pages, report pages, pick list, and CSV export all
  loop over `get_fields(...)`. No route or template names a 2026 field anymore. The
  event page and pick list share the column list (`summary_columns`) and the cell macro
  ([templates/report/summary_column.html](../templates/report/summary_column.html)).
  `picklist.js` now copies every cell instead of exactly 9.
* The admin edit form keeps a typed match number and adds a robot slot drop-down
  (Red 1 … Blue 3, or "not in this match" with a typed team number). Picking a slot
  sets the team from the schedule.
* The stats job saves each team's field stats into `calculated_field_values`
  (`value_float`), from visible reports only, and no longer touches `event_climb`.
* The two old cron scripts are deleted.

Test results:

| Check | Result |
|---|---|
| App import, all templates compile, cron scripts compile | OK |
| After snapshot (85 pages and CSVs, all 200) vs `before_snapshot_fixed` | Match count, total fuel, average fuel, OPR/DPR/CCWM/rank/EPA **identical** for every team at all 7 events. Every team page has the same match rows. |
| Average human player score | Differs exactly where expected: SCHAR 31/31, SCCMP 31/31, SCHOP 10/26, SCCOL 16/21 teams. No change at WEEK0, SCCHA, SCCAM. |
| CSV exports | Same rows at every event. All values identical except: climb columns now 0–3 (and filled in for 28 reports that had no copy: the 25 known ones plus records 19, 96, 111, whose copies were blank after their team numbers were fixed in production); human score filled in or corrected for 146 reports at SCHAR/SCCMP; record 1490's `'None'` text is now empty. New columns: `alliance`, `station`, and the official fields. |
| `verify_field_backfill.py` | 0 problems, PASS |
| Flow test on a scratch copy (scout robot and human forms, bad input, admin edit and slot change, hide, report pages, CSV, stats job run twice with TBA/Statbotics stubbed) | 36 checks, 0 failures. The working copy's checksum was unchanged. |

Not tested yet: importing official results from the FIRST API (needs a real response;
see Open questions), and a phone-sized screen.

### 4. Test locally (see Testing)

**Run 2026-12-17.** Test scripts are kept locally in `instance/overhaul_tests/`
(gitignored). They only run against a database in the scratchpad.

| Testing item | Result |
|---|---|
| Rehearsal of Step 6 on a fresh copy of `scouting_fixed.db`: hide 1 and 5 with the admin link, `flask db upgrade` (both migrations), check script with `--original` | **PASS, 0 problems.** 62 duplicates deleted, 1700 reports linked, 21092 + 3258 values copied, 7 TBA codes fixed, every other original value unchanged. `scouting_fixed.db` checksum unchanged. |
| Pages show the same numbers except the expected changes | Done in Step 3 (see above). |
| Hand check of changed numbers | Average human player score for 2 teams at each of SCHAR, SCCMP, SCHOP, SCCOL, worked out by hand from the old `match_data` columns: all 8 match the page. |
| Import a schedule twice | First import saves the matches; second is refused; no duplicates. *(Fake FIRST API response.)* |
| Import official results for one match | RP, alliance auto/teleop/total, and all 6 robots' climbs (text → 0–3) saved; a scout report shows its robot's official climbs; the next click asks for the next match. *(Fake response.)* |
| **Real FIRST API import** (`real_import_test.py`): the real 2026 SCCHA schedule and qualification matches 1–5 imported through the admin buttons into a new test event on a scratch copy | All 54 matches have the same teams in the same slots as the stored SCCHA schedule. Matches 1–5: climbs and RP identical to the stored 2026 values; alliance auto, teleop, and total scores identical to TBA. |
| Hide a record | Gone from stats (match count and fuel total drop by exactly that report), CSV, raw view, and team page. Unhiding gives back identical stats. |
| Made-up 2027 fields at every level (2 report fields in a score group, 1 report yes/no, 1 station `official_api`, 1 alliance `official_api` with a nested path, 1 alliance `human_form`) inserted the way a migration would | With **no code or template changes**: robot, human, and admin edit forms show only the 2027 fields; official import fills the station and alliance values; CSV has a column per 2027 field and none for 2026; stats correct (score group total/avg, station avg, alliance ÷ 3); event page, pick list, team page (with a coral graph), raw view, and QA page all show them. |
| TBA lookup | Live lookup of `2026sccha` returned 27 teams (done with the TBA code fix). |

**FIRST API field names (confirmed 2026-12-17).** A first 401 Unauthorized turned out to
be an out-of-date key in the local `.env`. With the right key, a real score response
(saved in [first_api_examples/](first_api_examples/)) showed the guessed names
`autoPoints`/`teleopPoints` were wrong: the real names are `totalAutoPoints` and
`totalTeleopPoints` (`totalPoints` was right, and includes foul points).
`ALLIANCE_SCORE_API_PATHS` is fixed. The 2026 climb `api_path`s were right.

**Skipped (decided 2026-12-17):** the phone-sized screen test. Look-and-feel testing
happens later in season development. Only numbers have been compared so far, not
layout.

**Step 4 is done.**

### 5. Second migration: remove old columns

After the Scouting Alliance signs off. Remove the 14 season-specific `match_data` columns,
the game columns on `match_team_data` (including the copy columns), `event_id` and
`match_number` on `match_team_data`, and the old `calculated_data` columns. SQLite needs `op.batch_alter_table` for this. Take a fresh
copy of the database first.

**Done 2026-12-18** (migration `e5a1c9d7f3b2`; models updated). 37 columns removed:
21 on `match_team_data`, 14 on `match_data`, 2 on `calculated_data`. The working copy
was backed up first to `instance/scouting_before_step5_20261217.db`.

* `downgrade()` adds the columns back **empty**; the data comes back only from the copy.
* `cron/verify_field_backfill.py` needs the old columns, so it must run **before** this
  migration. After it, the script stops with a message instead of a SQL error.
* Named foreign keys on dropped columns are dropped first, so the migration also works
  on MySQL (SQLite's keys have no name).

Rehearsed on scratch copies of the pre-Step-5 working copy
(tests in `instance/overhaul_tests/`):

| Check | Result |
|---|---|
| Schema | Exactly the 37 columns gone; every unique rule and every foreign key on kept columns still there; `integrity_check` ok |
| Kept data | Every kept column of every row of every table identical (1,702 reports, 299 matches, 21,092 report values, 3,270 match values, 140 stats rows) |
| Pages (`snapshot_pages.py`) | 1,804 responses before and after, all 200, **all identical** (every public page, every team page, raw data and CSV for every event, admin pages, and the edit page for every record) |
| Hand check | Avg human player score for 12 teams at SCHAR, SCCMP, SCHOP, SCCOL, worked out from the old `*_human_score` columns of the backup, equals the stats builder after the drop |
| Broken links | 94 rows point at teams missing from `frc_teams` both before and after (the known QA item in [todo.md](todo.md)); no new ones |
| Flow and Step 4 tests | Both PASS after the drop (scouting, imports, hide, 2027 fields). Their checks of old columns now skip. |
| Stats job | Saved 310 field stats and OPR for 137 teams (Statbotics still on hold) |
| Downgrade | Down to `d3f8b1c6e2a7` (columns back, empty) and up again: OK |

Verify on the working copy before the drop reported 17 differences, all from using the
app locally after Step 4: event 7 made active, and match 359's results imported with the
new code (stored only in the new tables). These are expected and don't apply to the
server, where verify runs before anyone uses the new code.

### 6. Production

Follow the full checklist in [production-deployment.md](production-deployment.md). In summary:

Download a fresh copy of the production database and keep it untouched. Hide test
reports 1 and 5 with the admin hide link (`/admin/hide?record=1` and `?record=5`). Then
upgrade in two parts, because the check script needs the old columns:

1. `flask db upgrade d3f8b1c6e2a7` (Step 1 and the TBA code fix)
2. `python cron/verify_field_backfill.py --original <the untouched copy>`: must PASS
3. `flask db upgrade` (Step 5 removes the old columns; `f2b8d4a6c1e9` adds the `seasons`
   table for the team page's season drop-down)

Spot-check the pages.

## Testing

No automated tests exist, so we compare pages:

* The check script reports 0 mismatches on a fresh copy of the prod snapshot.
* Every page in the "before" snapshot shows the same numbers, **except** these expected
  changes:
  * Average human player score changes for teams whose reports were missing copies
    (158 reports) or had an out-of-date copy (2 reports): every team at SCHAR and SCCMP.
  * Average human player score also changes at SCHOP (10 teams) and SCCOL (16 teams),
    because matches with no human score entered are now skipped instead of counted as 0
    (see Decisions).
  * Climb stats now count the 25 reports that were missing climb copies.
  * Average climb was always 0 and now shows real values.
  * Climb columns in the raw data view and the CSV export show 0–3 instead of
    `None`/`LevelN` text (explained in the README's Season Notes).

  Write down each changed number, and check a few of them by hand against `match_data`.
* CSV exports have the same rows. The columns may be in a different order.
* Import a schedule twice for a test event. The second try is refused and doesn't make
  duplicates.
* Import official results for one match. Check that the climb values appear, that RP is
  set, and that the auto, teleop, and total scores match the FIRST website.
* The check script confirms the 2026 `*_auto_score` and `*_teleop_score` values are
  unchanged and `*_total_score` is empty for 2026 matches.
* Submit a robot report and a human-player report on a phone-sized screen. Check that
  they appear in the raw data view and the stats.
* Hide a record. Check that it disappears from every report, export, and stat.
* Add a made-up 2027 field at each level (report, station, alliance) in a test migration.
  Check that it appears on the form, in the reports, and in the CSV export **with no code
  or template changes**.

## Decisions

* **`match_data` is part of this overhaul.** Columns that exist in every season stay.
  Season-specific columns move to `match_field_values`, linked by `match_id`.
* **Adding next season's fields:** for 2027, a backend migration. An admin page for
  maintaining fields is in [todo.md](todo.md) for a future developer discussion.
* **`teleop_fuel_miss`:** removed from the form. It was never used or saved.
* **Test data:** `scouting_fixed.db` (production downloaded on 2026-12-16, after the
  team-number fixes made through the admin page).
* **Climb values become numbers:** `None`=0, `Level1`=1, `Level2`=2, `Level3`=3, so they
  can be averaged. This applies to old 2026 data (in the migration) and new imports
  (in `api_call_match_data`). It's explained for data users in the README under
  "Season Notes → 2026 REBUILT".

* **Alliance scores:** `red_auto_score`, `red_teleop_score`, and the blue columns are
  every-season columns and stay on `match_data`. A new `*_total_score` column holds the
  final score. All of them come from FIRST's full alliance totals. In 2026 the hub was
  the main way to score, so the code read `hubScore`. There is no separate hub field.
* **2026 scores are not backfilled.** The hub-only values stay as recorded, because they
  were used for 2026 data entry and analysis, and reports must not change. They may be
  used later for accuracy-over-time metrics, so the README documents how they were
  recorded.
* **Test reports 1 and 5 are hidden** (WEEK0, match 999 with team 123456, and match 200
  with 1,000 auto fuel). They're hidden rather than deleted, like every other bad
  record. They get no `match_id` and are otherwise ignored.
* **Typo reports 107 and 130 link to their intended matches.** Both are in event 2
  (SCCHA), which only has matches 1–54:
  * Record 107 (team 4083, typed match 177) → **match 17**. The team is scheduled in 17,
    and the reports entered just before it (103–106) are match 17.
  * Record 130 (team 8137, typed match 211) → **match 21**. The team is scheduled in 21,
    and the reports around it (126–131) are match 21.

  Both were entered again correctly (records 257 and 256, with the same values), so they
  **stay hidden** as duplicates.
* **Scouting reports link to their match only by `match_id`.** `event_id` and
  `match_number` are dropped from `match_team_data` in Step 5. All new code (Step 3)
  uses `match_id` from the start, and gets the event and match number by joining
  `match_data`. `team_number` stays, because it's what the scout reported, and for 8
  reports it doesn't match the schedule.

* **Remaining team mismatches are a QA task, not a migration task.** The 5 reports whose
  team isn't in their match (records 15, 17, 251, 328, 1188) are migrated as-is, with no
  station.
* **Scheduled teams missing from `frc_teams`:** not part of this migration. It's a
  separate goal in [todo.md](todo.md), to add a WARN section on the admin QA page.

* **TBA event codes are stored without the year** (decided 2026-12-17). Every event had
  `event_code_tba` saved with the year (`2026sccha`), and the stats job adds the year
  again, so the key was `20262026sccha` and the TBA lookup failed (an existing bug, not
  caused by this overhaul). Migration `d3f8b1c6e2a7` removes the year from stored codes
  (all 7 events changed on the working copy), and the admin add/edit event forms now
  strip a typed year (`clean_tba_code`). Tested: a live lookup of `2026sccha` returned
  27 teams. Production gets the fix with the same `flask db upgrade` in Step 6.

* **Missing values are skipped in team stats, not counted as 0** (decided 2026-12-16).
  172 of 361 matches have no human player score entered. The 2026 code counted those
  matches as 0. `aggregate()` now divides only by matches that have a value. This is
  more accurate, and it applies to every field and every season. It changes 2026
  "Avg human" numbers at SCHOP (10 of 26 teams) and SCCOL (16 of 21 teams), in addition
  to the expected copy fixes at SCHAR and SCCMP (all teams).

## Open questions

None right now.
