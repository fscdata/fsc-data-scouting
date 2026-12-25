# Automated Testing Plan (2027 and beyond)

This repository has no automated tests yet. This document says **what** to build and **how to run it on GitHub** on every commit. The code itself is your project: it gives the goals, hints, and gotchas, not finished tests.

**What you'll build:**

- Three groups of tests, written with [pytest](https://docs.pytest.org/).
- One GitHub Actions workflow that runs them on every push and pull request.

Read [CLAUDE.md](../CLAUDE.md) and [README.md](../README.md) first. They explain how the app, the database, and the season fields fit together.

---

## Ground rules for every test

1. **Never touch a real database.**
   - Each test run builds its own throwaway SQLite file in a temp folder.
   - `instance/` is gitignored, so GitHub's machine won't have any database anyway.
2. **Never call the internet.**
   - No FIRST API, TBA, or Statbotics calls.
   - Tests must pass with no API keys. If code you test would call an API, test the code around it instead, or use a fake response. The admin import code has saved real responses in [docs/first_api_examples/](first_api_examples/).
3. **No secrets in the workflow.**
   - Use dummy values, e.g. `ADMIN_PASSWORD=test-password`.
4. **Tests are fast.** The whole run should finish in well under a minute.

---

## Suggested layout

```
requirements-dev.txt      # pytest (and anything else only tests need)
tests/
    conftest.py           # shared setup ("fixtures"): temp database, test client, sample data
    test_config.py        # Test 1
    test_routes.py        # Test 2
    test_data_rules.py    # Test 3
.github/
    workflows/
        tests.yml         # the GitHub Action
```

Run the tests on your own computer with `pip install -r requirements.txt -r requirements-dev.txt`, then `pytest`.

### The one tricky part: `conftest.py`

`main.py` builds the Flask app **the moment it is imported**, and it reads the database location from the `SQLALCHEMY_DB_URI` environment variable at that moment.

So `conftest.py` must set the environment variables **before** anything imports `main`:

```python
# tests/conftest.py (outline only)
import os, tempfile
TEST_DIR = tempfile.mkdtemp()
os.environ['SQLALCHEMY_DB_URI'] = 'sqlite:///' + os.path.join(TEST_DIR, 'test.db')
os.environ['ADMIN_PASSWORD'] = 'test-password'

from main import app          # only now is it safe to import
# fixtures to write:
#   - build the database the same way the README does for a fresh install:
#     db.create_all(), then the "seed-fields" CLI command
#     (app.test_cli_runner().invoke(args=['seed-fields']))
#   - add a small set of sample data (see below)
#   - a test client: app.test_client()
#   - an admin header: HTTP Basic auth with user "admin" and the dummy password
```

**Sample data** to add with the models in `database_model.py`:

- 1 season year (2026)
- 1 active event
- about 8 teams
- 2–3 qualification matches with scores
- a few scouting reports, including one with `record_hidden=True`
- a human-player score on one alliance

Keep the numbers small and simple, so you can work out the expected stats by hand.

---

## Test 1: Configuration and database setup

**Why:** Production runs on one SQLite file (`instance/scouting.db`). If someone accidentally changes the default database path, the server starts with a new, empty database, and it looks like all the data vanished. A broken migration chain stops the next deployment.

**Check that:**

1. **The default database path didn't change.**
   - With `SQLALCHEMY_DB_URI` and `INSTANCE_CONNECTION_NAME` unset, `main.get_db_uri()` returns `sqlite:///scouting.db`.
   - Use pytest's `monkeypatch.delenv` to unset them inside the test.
2. **The stats job uses the same file.** The default path in `cron/calculate_report_data.py` ends in `instance/scouting.db`. Flask puts the app's `sqlite:///scouting.db` in `instance/`, so both must point at the same file.
3. **There is exactly one migration head.**
   - In `migrations/versions/`, every file has `revision` and `down_revision`.
   - Exactly one revision should be nobody's `down_revision`.
   - Two heads happen when two branches both add a migration, and `flask db upgrade` then refuses to run.
   - You can parse the files, or run `flask db heads` and count the lines.
4. **A fresh install works.** `db.create_all()` and `seed-fields` succeed on an empty database, and running `seed-fields` a second time adds nothing (it's meant to be safe to re-run).
5. **Season fields are complete.** Every year in `SEASON_FIELDS` (`season_fields.py`) has a name in `SEASON_NAMES`, and no field name appears twice in the same year.

---

## Test 2: Every page loads (routes ↔ templates)

**Why:** Routes and templates are separate files. Renaming a variable in a route, or deleting a template, doesn't fail until someone opens that page, possibly during a competition. A "smoke test" opens every page and makes sure none of them crash.

**Check that:**

1. **Every public GET page returns 200** with the sample data loaded.
   - Don't hard-code a list of pages that goes stale. Loop over `app.url_map.iter_rules()` and keep the rules whose `methods` include `GET`.
   - For rules with a URL parameter (like `/report/event/<int:event_id>`), fill in an ID from your sample data. Keep a small dict of sample values, and **fail** the test if a new parameter appears that the dict doesn't cover. That reminds the next person to add it.
   - Some pages take query strings, e.g. `/report/team?number=<team>`. Add these by hand.
2. **Every `/admin/...` page** returns 401 without the admin header and 200 with it.
   - Skip admin links that **change data or call APIs**, such as:
     - `/admin/hide`
     - `/admin/do_some_math`
     - `/admin/trigger_query_*`
     - `/admin/make_practice_schedule`
   - Keep a short "skip" list with a comment saying why each one is skipped.
3. **No page shows the error page by accident.** A 200 isn't enough on its own, because errors render `error.html` with status 200. Check that the response text doesn't contain "Something went wrong!", the heading of `templates/error.html`.
4. **Optional, stricter:** set `app.jinja_env.undefined = jinja2.StrictUndefined` in the test, so a template that uses a variable the route forgot to pass fails loudly. Some templates may rely on missing values quietly showing as blank. If so, fix the template or write down the exception.

---

## Test 3: Data rules that must never break

**Why:** These rules are easy to break by accident and hard to notice by eye. Teams use these numbers to pick alliance partners, so a silent mistake does real harm.

**Check that:**

1. **Hidden records never show.** A report with `record_hidden=True` must not appear in:
   - the team stats (`field_values.build_event_team_stats`, so match counts and totals leave it out)
   - the CSV export (`POST /report/export/generate_CSV`)
   - the raw data page (`/report/raw/?event_id=...`)

   Make the hidden report's numbers unusual (e.g. 999), so they're easy to search for.
2. **Stats math matches a hand calculation.** For one team in your sample data, work out by hand and compare:
   - the average of one scouted field
   - a missing value is **skipped**, not counted as 0
   - an alliance-level value (human player) is **divided by 3**
3. **The CSV format.**
   - The header has no `record_id`.
   - Yes/no values are `0`/`1`, never `True`/`False`.
4. **TEST events stay out of reports.** Add a second event with `event_is_test=True` that is **not** active. It must not appear in the export drop-down or the raw data drop-down, and its event page must not show.
5. **The EPA math.** `run_epa` in `cron/calculate_report_data.py` is a plain function that needs no database. Give it a two-match example and compare with a hand calculation. [docs/epa.md](epa.md) explains the formula and has a worked example.

---

## The GitHub Action

### What it is

A **GitHub Action workflow** is a YAML file in `.github/workflows/`. GitHub reads it after every push and pull request, starts a fresh Linux machine (a **runner**), follows your steps, and shows a green check ✅ or red X ❌ on the commit and the pull request.

There's nothing to install or turn on: committing the file is enough.

### Vocabulary

| Term | Meaning |
|---|---|
| **workflow** | One YAML file. It can contain several jobs. |
| **`on`** | What starts the workflow (a push, a pull request, a schedule...). |
| **job** | A group of steps that run on one machine. Jobs run in parallel unless told otherwise. |
| **`runs-on`** | Which machine image to use, e.g. `ubuntu-latest`. |
| **step** | One command (`run:`) or one ready-made action (`uses:`). Steps run in order, and the job stops at the first failure. |
| **action** (`uses:`) | A reusable step someone else published, e.g. `actions/checkout` downloads the repo onto the runner. |

### Outline of `.github/workflows/tests.yml`

```yaml
name: Tests                      # the name shown on GitHub

on:                              # when to run
  push:                          # every push to any branch...
  pull_request:                  # ...and every pull request
    branches: [main, develop]

jobs:
  test:                          # job id (any name)
    runs-on: ubuntu-latest       # a fresh Linux machine each time

    steps:
      - name: Get the code
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.8"  # match the production server (see note below)
          cache: pip             # reuses downloaded packages, so runs are faster

      - name: Install packages
        run: pip install -r requirements.txt -r requirements-dev.txt

      - name: Run the tests
        run: pytest -v
        env:                     # dummy values only, never real secrets
          ADMIN_PASSWORD: test-password
```

**Notes:**

- **Python version.**
  - Local development uses Python 3.8.6. Check the server with `python --version` and use the same version, so the tests catch code that won't run there.
  - If `setup-python` can't find 3.8 on `ubuntu-latest`, change `runs-on` to `ubuntu-22.04`.
  - Moving the project to a newer Python is a separate decision.
- **Seeing results.** Open the repository's **Actions** tab on GitHub. Click a run, then a step, to see its output. A failing pytest shows exactly which assertion failed.
- **Trying it out.** Push the workflow on a branch and open a pull request into `develop`. Then break something on purpose (e.g. change the default database path) and confirm the run turns red. Undo it before merging.
- **Making it required (later, with the team).** In the repository's Settings → Branches, a branch protection rule can require the "Tests" check to pass before a pull request into `main` can merge. Pull requests are reviewed and merged by hand on GitHub, so this makes the tests part of that review.

---

## When you're done

- Update the "There are no tests, linter, or CI" line in `CLAUDE.md`, and the README's run instructions, to explain how to run `pytest`.
- Add a short "Adding a page? Add it to the sample values in `test_routes.py`" note to the README, if Test 2 needs one.
