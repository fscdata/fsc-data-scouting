# FIRST South Carolina Data Scouting
FIRST SC Scouting Alliance data collection and sharing website

## Purpose

This project creates a website that is publicly accessible during FIRST Robotics Competition (FRC) matches to collect scouting data. Additional subpages provide endpoints for downloading data, viewing simple analyses, and documentation and help pages to introduce rookie teams to scouting and data analysis.

### Application Structure

The FIRST SC Scouting Alliance website is written using Python Flask library and leverages Jinja templates to create dynamic, on-demand web pages to keep up with regularly changing scouting data.

![Project workflow diagram](ProjectWorkflow.png)

- [main.py](main.py): creates the app, configures the DB, registers blueprints, and defines the `init-db` and `seed-fields` CLI commands.
- [season_fields.py](season_fields.py): each season's scouted fields (name, label, type, form section, and how it is averaged). Adding a season starts here.
- [config/](config/): one JSON file per season year (e.g. `2026.json`) that picks which stats the team report page lists under "Average Information".
- [field_values.py](field_values.py): shared helpers that read and save season field values and build team stats. Routes use these instead of naming fields themselves.
- [extensions.py](extensions.py): shared `basic_auth` and `migrate` instances. Import them from here to avoid circular imports.
- [database_model.py](database_model.py): defines the schema  (tables and fields) of the scouting database.
- [routes/](routes/): one blueprint per area of the website.
  - `main_routes.py`: `/` home page and `/confirmed`.
  - `scout_routes.py` (`/scout`): routing page, robot scouting data input, and data insert functions.
  - `report_routes.py` (`/report`): event and team stats, matplotlib graphs, raw data view, CSV export.
  - `pick_routes.py` (`/pick-list`): pick-list table. The picked list lives client-side in `localStorage` ([static/js/picklist.js](static/js/picklist.js)).
  - `info_routes.py` (`/info`): static help pages.
  - `admin_routes.py` (`/admin`): Covers team and event maintenance, data editing, the QA page (duplicate and missing reports), and FIRST API imports.
- [cron/](cron/): standalone scripts. Each builds its own minimal Flask app for DB access.
- [templates/](templates/): Jinja templates, organized by blueprint folder, extending `base.html`

## Install

This is a Python Flask application which can be deployed locally for testing, or on a web-accessible server for use in a competition.

### Local install

These steps assume Python 3 and Git are installed. Commands are shown for PowerShell on Windows; macOS/Linux equivalents are noted where they differ.

1. **Clone the repository**

   ```powershell
   git clone https://github.com/fscdata/fsc-data-scouting.git
   cd fsc-data-scouting
   ```

2. **Create and activate a virtual environment** (recommended)

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1      # macOS/Linux: source venv/bin/activate
   ```

3. **Install dependencies**

   ```powershell
   pip install -r requirements.txt
   ```

4. **Create a `.env` file** in the project root. The Flask CLI loads it automatically. It is gitignored because developers must **never commit it**. The file contains secrets which should not be public.

   ```ini
   FLASK_APP=main.py
   ADMIN_PASSWORD=choose-a-password
   FIRST_API_USERNAME=your-first-api-username
   FIRST_API_KEY=your-first-api-key
   TBA_API_KEY=your-tba-api-key
   ```

   - `ADMIN_PASSWORD` protects the `/admin` pages (username `admin`).
   - The FIRST API credentials are needed to import match schedules and results. Request them at [frc-events.firstinspires.org/services/API](https://frc-events.firstinspires.org/services/API).
   - The TBA key is needed for calculated stats (OPR, rank, etc.). Create one on your [The Blue Alliance account page](https://www.thebluealliance.com/account).
   - By default the app uses a local SQLite database at `instance/scouting.db`. To use a different database, set `SQLALCHEMY_DB_URI`.

### Database initialization

**New database:** create the tables from the current models, then mark all migrations as already applied:

```powershell
flask init-db
flask db stamp head
flask seed-fields
```

`flask db stamp head` is required. The tables created by `init-db` already contain every column, so running `flask db upgrade` on a new database would try to add those columns a second time and fail.

`flask seed-fields` fills the `game_field_schema` table with each season's scouted fields from [season_fields.py](season_fields.py), and the `seasons` table with each season's game name (like 2026 REBUILT, shown in the team page's season drop-down). Without it, the scouting forms and reports have no fields to show. It only adds what is missing, so running it again is safe.

**Existing database** (for example, after pulling changes that include new migrations): apply any pending migrations:

```powershell
flask db upgrade
```

### Run the app

```powershell
flask run          # http://127.0.0.1:5000
python main.py     # debug mode, http://localhost:8080
```

### First-time setup in the app

Scouts can't submit data until an event and its schedule exist. Log in to `/admin` and:

1. Add the teams and the event, then set the event as active. Only one event can be active at a time.
2. Import the qualification schedule from the FIRST API.

After that, the scouting form at `/scout` lists the matches.

## Season Notes

Things to know about each season's data, especially changes made after the season ended. The site's **Info → Season Notes** page (`/info/season-notes`) shows the same notes for every season, plus what is scouted and what comes from FIRST. Its notes live in `config/<year>.json` under `season_notes`; add new ones there.

### 2026 REBUILT

**Climb levels are stored as numbers.** The FIRST API reports tower climbs as text: `None`, `Level1`, `Level2`, or `Level3`. During the 2026 season, the database stored that text. The 2027 schema migration changes every 2026 climb value (auto and endgame) to a number, so averages like "average climb level" can be calculated:

| Old text value | New number |
|---|---|
| `None` (didn't climb) | `0` |
| `Level1` | `1` |
| `Level2` | `2` |
| `Level3` | `3` |
| empty (match not scored yet) | empty |

If you are comparing a CSV exported during the 2026 season with one exported after the migration, the climb columns will look different, but they hold the same information.

**Alliance scores are hub points only.** In 2026, each match's alliance auto and teleop scores (`red_auto_score`, `red_teleop_score`, and the blue versions) were saved from the FIRST API's *hub* score (`hubScore.autoPoints` and `hubScore.teleopPoints`). These numbers don't include any other points, such as tower climbs or fouls, so they may be lower than the official alliance score. The alliance final score was not saved in 2026.

We are keeping these values as they were recorded, on purpose. They are what we used for data entry and analysis during the 2026 season, and changing them would change past results. Starting in 2027, these columns hold FIRST's full alliance totals, along with a new final score column. Keep this in mind when comparing 2026 scores to later seasons.

**2026 EPA is based on hub points only.** The site calculates EPA (Expected Points Added) itself from each match's alliance auto + teleop score. For 2026 those are the hub-only scores above, so 2026 EPA measures the hub points a robot adds, not its full scoring (tower climbs are left out, and fouls are left out in every season). It is still a good measure for 2026, because hub points made up most of an alliance's score that season. That isn't true of most games, which is why later seasons use FIRST's full auto and teleop totals. Don't compare 2026 EPA directly with other seasons or with Statbotics' 2026 EPA, which includes tower points. [docs/epa.md](docs/epa.md) explains the EPA formula step by step.

## FAQ

#### Why aren't you scouting [data]?

The Scouting Alliance is founded with the goal of meeting the needs of the majority of teams. More uncommon questions can bloat data and add complexity for scouting volunteers to track, and so we focus on the basic quantitative information that can reduce the scouting workload for everyone.

#### Why isn't this in [other language]?

Great question. Python was chosen for ease of teaching to new students, availability of analytical libraries, and lightweight web applications. We're happy to consider replatforming in other languages but consider whether you have time to recode the entire project.