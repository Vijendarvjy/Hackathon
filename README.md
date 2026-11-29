# Hackathon Website (School Students)

A simple, working website for a school Hackathon under the theme **"Meri Samasya, Mera Samadhan" (My Problem, My Solution)**.

Students solve a real problem from their own home, school, or village. Judges reward thinking about the problem over technical polish.

## Features

- **Public pages**
  - Home page with theme, tracks/example problems, and judging parameters
  - Group registration (two or more students) with a unique auto-generated **registration number**
- **Admin login**
  - Dashboard with registration stats
  - Theme-wise registration, evaluation, and qualification dashboard with filtered team lists
  - View all registrations (team details, members, problem/solution)
  - View evaluation results (average total and per-parameter scores across judges)
  - Add, update, and remove team leaders and members
  - Add, update, reset passwords, and delete judge accounts
- **Judge panel login**
  - View assigned/available registrations and evaluation status
  - Evaluate each registration against **six weighted criteria** (1–10 each) with optional comments
  - Submit or update evaluations

## Tracks included

- Safe and healthy communities
- Farming and local livelihoods
- Climate and environment
- Better learning at school
- Inclusion and girls’ safety
- AI for good (optional, Class 8-9)

## Judging criteria

Each criterion awards points up to its percentage weight, for a total out of 100:

1. **Understanding of the real problem (25%)** – including talking to people affected
2. **Creativity and originality (20%)**
3. **Whether the solution works and is useful to its users (20%)**
4. **Use of technology (15%)** – relative to age and resources
5. **Teamwork and each member’s understanding (10%)**
6. **Explaining the project and what they learned (10%)**

Judges enter up to 25, 20, 20, 15, 10, and 10 points for criteria 1–6 respectively. The criterion points add directly to the final score.

Existing evaluations made under the previous criteria are preserved in the database archive and must be re-entered under the new criteria.

## Registration rules (as implemented)

- **Type:** Group only
- **Group size:** **two or more** students (the team must include at least one member besides the leader; there is no upper limit)
- **Registration number:** auto-generated unique number on successful submission (format: `AIH-<year>-<sequence>`, e.g. `AIH-2026-0001`)
- Captures track, project/solution title and description, school, team leader details, and group member details/contact info

## Tech stack

- Python 3 + Flask
- SQLite database (`instance/hackathon.db`, auto-created on first run)
- HTML/CSS (Jinja templates)

## Setup and run (Windows / PowerShell)

1. **Install dependencies** (from the project folder):

   ```powershell
   python -m pip install -r requirements.txt
   ```

2. **Run the app**:

   ```powershell
   python app.py
   ```

3. Open in your browser: **http://localhost:5000**

The database and default accounts are created automatically on first run.

## Default demo accounts

> **Change these credentials before using in a real event.**

- **Admin**
  - Username: `admin`
  - Password: `admin123`
- **Judge (demo)**
  - Username: `judge`
  - Password: `judge123`

Admins can create additional judge accounts from **Admin Dashboard → Manage Judges**.

## Project structure

- `app.py` – WSGI and development-server entry point
- `hackathon/application.py` – Flask application setup and request hooks
- `hackathon/config.py` – database path, tracks, judging criteria, and evaluation rounds
- `hackathon/database.py` – SQLite connection, schema initialization, and settings helpers
- `hackathon/auth.py` – authentication and role-checking helpers
- `hackathon/routes/public.py` – public pages, registration, and login routes
- `hackathon/routes/admin.py` – admin dashboard and management routes
- `hackathon/routes/judge.py` – judge dashboard and evaluation routes
- `requirements.txt` – Python dependencies
- `templates/` – HTML templates (home, registration, admin, judge, evaluation)
- `static/style.css` – styles
- `instance/hackathon.db` – SQLite database (created at runtime)

## Notes / customization

- Judging parameters, theme/track text, and evaluation rounds are defined in `hackathon/config.py` for easy customization. Group size is unlimited, with at least two students per team.
- Set a secure `SECRET_KEY` environment variable for production-like use.
- For a real deployment, use a production WSGI server and secure credential management.

## Render deployment (full Flask app)

This repo includes a Render Blueprint for deploying the full Flask app:

- [render.yaml](render.yaml) - Render web service config
- [requirements.txt](requirements.txt) - includes `gunicorn` for production serving
- `DATABASE_PATH` env var support in [hackathon/config.py](hackathon/config.py) for optional persistent-disk SQLite

### Deploy steps

1. Push the repository to GitHub.
2. In Render, create a new **Blueprint** instance from the repo (or create a Web Service manually).
3. Render will use `render.yaml` defaults:
   - Branch: `master`
   - Plan: Free
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
4. Confirm environment variables:
   - `SECRET_KEY` - generate a strong value
   - `PYTHON_VERSION` - `3.11.11` (set in `render.yaml`)
5. Deploy. The app will be available at your Render service URL.

### SQLite persistence note

The free Render configuration stores SQLite at `/tmp/hackathon.db`, which is **ephemeral** (registration and evaluation data resets on restart/redeploy). For persistence:

- Attach a Render persistent disk and set `DATABASE_PATH=/var/data/hackathon.db`, or
- Migrate to a managed database (e.g., Render PostgreSQL) and update the app DB configuration.
