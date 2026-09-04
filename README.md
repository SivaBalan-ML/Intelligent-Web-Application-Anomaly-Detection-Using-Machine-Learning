# Intelligent Web Application Anomaly Detection Using Machine Learning

A behavioural anomaly detection system for web applications. It learns what
normal behaviour looks like **for each individual user** and flags sessions
that deviate from that user's own baseline.

> **Phase 1 (this release): the foundation / data layer only.**
> Database, activity model, synthetic data generator, 25 labelled anomaly
> scenarios, and a small monitored demo website.
> There is **no machine learning in this release** — that is Phase 3.

---

## The idea in one paragraph

A fixed threshold cannot work, because different users are normally different:

| User | Their normal | They do 20 actions | Verdict |
|---|---|---|---|
| `user_005` (light) | ~6 actions/session | 3.3x their normal | **Very unusual** |
| `user_001` (heavy) | ~59 actions/session | well below normal | **Completely normal** |

Same number, opposite conclusions. That is why this project compares each user
against **their own history** rather than one global cut-off — and why it
needs machine learning rather than an `if` statement.

---

## Requirements

| Software | Version used | Notes |
|---|---|---|
| Python | 3.13 | `py --version` |
| PostgreSQL | 18.6 | must be running |
| Git | any recent | |

---

## Setup

### 1. Create the virtual environment and install dependencies

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Create the PostgreSQL database

`psql` is usually not on PATH on Windows, so call it by full path:

```powershell
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres anomaly_db
```

It will prompt for the `postgres` password you set during installation.

### 3. Configure the connection

```powershell
Copy-Item .env.example .env
```

Then open `.env` and replace `YOUR_PASSWORD_HERE` with your PostgreSQL password:

```
DATABASE_URL=postgresql+psycopg://postgres:mypassword@localhost:5432/anomaly_db
```

`.env` is in `.gitignore`, so the password is never committed.

### 4. Create the tables

```powershell
.venv\Scripts\python.exe -m scripts.init_db
```

This checks the connection and creates all six tables. If it cannot connect it
prints exactly what to check.

---

## Generating data

### Seed a full history (the main command)

```powershell
.venv\Scripts\python.exe -m data_generator.seed --reset
```

Defaults to 60 users over 45 days. Takes about a minute and produces roughly
4,000 sessions and 140,000 activities, including 3 labelled examples of each
of the 25 anomaly scenarios.

Options:

```powershell
.venv\Scripts\python.exe -m data_generator.seed --users 100 --days 60
.venv\Scripts\python.exe -m data_generator.seed --per-scenario 5
.venv\Scripts\python.exe -m data_generator.seed --reset --seed 123
```

| Flag | Meaning |
|---|---|
| `--reset` | Drop all tables first (start clean) |
| `--users` | How many users to create |
| `--days` | How many days of history |
| `--per-scenario` | Labelled examples of each of the 25 scenarios |
| `--seed` | Random seed — the same seed always gives the same data |

### Inspect what was generated

```powershell
.venv\Scripts\python.exe -m scripts.inspect_data
```

Prints row counts, the activity mix, **normal behaviour broken down by
persona**, and how many sessions each scenario produced. The persona table is
the one to show in a viva — it is the evidence behind the argument above.

---

## The demo website

```powershell
.venv\Scripts\python.exe -m demo_app.app
```

Then open <http://localhost:5001>.

* Accounts: `demo_alice`, `demo_bob`, `demo_carol`
* **Any password is accepted.** Type `wrongpassword` to record a failed login.

Every click — login, page view, download, logout — is written to the same
`activities` table the generator writes to, through the same session rules.
This is what proves the pipeline consumes real HTTP traffic and not just a
pre-made CSV file.

---

## Running the tests

```powershell
.venv\Scripts\python.exe -m pytest tests/ -v
```

36 tests. They run against a temporary SQLite file, so they work on any
machine without needing database credentials. To run them against PostgreSQL
instead:

```powershell
$env:TEST_DATABASE_URL="postgresql+psycopg://postgres:mypassword@localhost:5432/anomaly_test"
.venv\Scripts\python.exe -m pytest tests/ -v
```

---

## Project structure

```
ML/
├── app/                        Core: config, database, models
│   ├── config.py               Reads .env, holds all settings
│   ├── database.py             Engine, session_scope(), table creation
│   ├── models.py               The six database tables
│   ├── activity_types.py       What an "activity" is; pages; files
│   └── session_manager.py      Session start/close rules (SHARED)
│
├── data_generator/             Synthetic data
│   ├── personas.py             light / moderate / heavy / night_shift
│   ├── session_plan.py         Description of a session before it is stored
│   ├── generator.py            Turns plans into database rows
│   ├── scenarios.py            The 25 anomaly scenarios
│   └── seed.py                 CLI: generate a full history
│
├── demo_app/                   The monitored website (Flask)
│   ├── app.py
│   └── templates/
│
├── scripts/
│   ├── init_db.py              Create tables, check connection
│   └── inspect_data.py         Human-readable data summary
│
├── tests/                      36 validation tests
└── docs/                       Architecture plan and scenario review
```

### The one design decision worth explaining in a viva

`app/session_manager.py` is used by **both** the synthetic generator and the
live demo website. A session created by a real browser click and one created
by the generator are built by identical code.

If the two used different rules, the model would later be trained on data that
did not match what it scores in production. That failure is called *train/serve
skew*, and it is silent — nothing errors, the numbers are just wrong.

---

## Database schema

Six tables:

| Table | Holds | Key relationships |
|---|---|---|
| `users` | Accounts and their persona | — |
| `user_devices` | Devices each account has been seen on | → `users` |
| `sessions` | One period of website usage | → `users`, `user_devices` |
| `activities` | Individual recorded actions (raw data) | → `users`, `sessions`, `user_devices` |
| `anomaly_results` | Model scores — **empty until Phase 3** | → `sessions` |
| `scenario_labels` | The answer key: which sessions were made unusual | → `sessions` |

```
users ──< user_devices
  │
  └──< sessions ──< activities
         │
         ├──< anomaly_results     (Phase 3)
         └──1  scenario_labels    (answer key)
```

**Two schema decisions to be ready to defend:**

1. **`activities` is append-only.** Rows are never updated or deleted. Any
   feature invented later can always be recomputed from the raw data.
2. **`scenario_labels` is a separate table.** Keeping the answer key out of
   `sessions` and `activities` makes it structurally harder to accidentally
   feed the answers into the model in Phase 3. Isolation Forest trains
   *without* labels; they exist only to score it afterwards.

### The six activity types

`LOGIN_SUCCESS` · `LOGIN_FAILED` · `LOGOUT` · `PAGE_VIEW` · `DOWNLOAD` ·
`DEVICE_CHANGE`

### Session rules

* A session starts at a login.
* Every activity updates `last_activity_at`.
* A session ends on logout, or after **30 minutes** with no activity.
* An idle session ends at its **last activity**, not when the sweep ran —
  otherwise a forgotten browser tab would look like a 12-hour session.

---

## The four user personas

Different personas are the whole point — if every user behaved the same, one
threshold would be enough.

| Persona | Share | Sessions/day | Pages/session | Downloads | Active hours |
|---|---|---|---|---|---|
| light | 40% | 0.7 | ~4 | ~0.4 | 09–17 |
| moderate | 35% | 1.8 | ~14 | ~2 | 08–18 |
| heavy | 18% | 3.2 | ~45 | ~8 | 07–20 |
| night_shift | 7% | 1.2 | ~18 | ~2.5 | 22–06 |

Each individual user also gets ±25% random jitter, so two "moderate" users are
similar but not identical.

**`night_shift` exists for a specific reason.** It stops the project
degenerating into "activity at 3 a.m. is suspicious". For those users 3 a.m.
is completely normal, and the system has to learn that from their own history.

---

## The 25 anomaly scenarios

These are **data generation** scenarios, not detection code. Phase 1 only
creates the data and records in `scenario_labels` what was done. Phase 3 will
measure how many of them Isolation Forest can find.

| Family | Scenarios |
|---|---|
| Volume | S01 volume spike · S02 excessive downloads · S03 unique pages · S04 same-page repeat · S05 data volume |
| Rate | S06 rapid burst · S07 machine-like timing |
| Duration / auth | S08 long session · S09 failed logins · S10 login–logout churn |
| Session pattern | S11 too many sessions · S12 overlapping sessions · S13 activity after dormancy |
| Temporal | S14 unusual hour · S15 weekend activity · S16 schedule shift |
| Device | S17 new device · S18 multiple devices |
| Ratio | S19 download-to-browse · S20 access failures |
| Novelty | S21 first-time section · S22 rare navigation path |
| Composite | **S23 multi-behaviour (~2.5x)** · **S24 low-and-slow (~1.4x)** |
| Cold start | S25 new account, no history |

**S24 is the most important scenario in the project.** Six behaviours each only
about 1.4x normal — no single number would trip any sensible threshold. Only
looking at all of them together reveals the combination is rare. That is the
case a rule cannot catch and a model can, and it is the core justification for
using machine learning here.

### The design rule the scenarios follow

A scenario may only describe **behaviour** — "download 47 files at 3 a.m. from
a new device". It may never set a number the model will later calculate for
itself. This is why every scenario returns a `SessionPlan` and nothing else:
`data_generator/scenarios.py` has no idea what features the model will use.

Without this rule the project would be circular — writing both the anomalies
and the detector to the same definition, then claiming success.

---

## What is deliberately NOT in this release

| Not built | Arrives in |
|---|---|
| Isolation Forest / any ML | Phase 3 |
| Feature engineering | Phase 2 |
| Anomaly scoring | Phase 3 |
| FastAPI backend | Phase 4 |
| React dashboard | Phase 5 |
| Real authentication | not planned (single-operator tool) |

`anomaly_results` exists as an empty table so the schema is complete and the
relationships are visible, but nothing writes to it yet.

---

## Troubleshooting

**`FAILED to connect to the database`**
Check the `postgresql-x64-18` service is running (Windows Services), that
`anomaly_db` exists, and that the password in `.env` is correct.

**`ModuleNotFoundError: No module named 'app'`**
Run commands from the project root using `-m`, e.g.
`.venv\Scripts\python.exe -m scripts.init_db` — not
`python scripts/init_db.py`.

**Port 5001 already in use**
Change `DEMO_APP_PORT` in `.env`.
