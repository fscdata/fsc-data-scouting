# FIRST South Carolina Data Scouting
FIRST SC Scouting Alliance data collection and sharing website

## Purpose

This project creates a website that is publicly accessible during FIRST Robotics Competition (FRC) matches to collect scouting data. Additional subpages provide endpoints for downloading data, viewing simple analyses, and documentation and help pages to introduce rookie teams to scouting and data analysis.

### Application Structure

The FIRST SC Scouting Alliance website is written using Python Flask library and leverages Jinja templates to create dynamic, on-demand web pages to keep up with regularly changing scouting data.

- [main.py](main.py): creates the app, configures the DB, registers blueprints, and defines the `init-db` CLI command.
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
```

`flask db stamp head` is required. The tables created by `init-db` already contain every column, so running `flask db upgrade` on a new database would try to add those columns a second time and fail.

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



## FAQ

#### Why aren't you scouting [data]?

The Scouting Alliance is founded with the goal of meeting the needs of the majority of teams. More uncommon questions can bloat data and add complexity for scouting volunteers to track, and so we focus on the basic quantitative information that can reduce the scouting workload for everyone.

#### Why isn't this in [other language]?

Great question. Python was chosen for ease of teaching to new students, availability of analytical libraries, and lightweight web applications. We're happy to consider replatforming in other languages but consider whether you have time to recode the entire project.