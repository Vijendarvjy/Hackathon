# Hackathon Website (School Students)

A simple, working website for a school Hackathon under the theme **"Meri Samasya, Mera Samadhan" (My Problem, My Solution)**.

Students solve a real problem from their own home, school, or village. Judges reward thinking about the problem over technical polish.

## Features

- **Public pages**
  - Home page with theme, tracks/example problems, and judging parameters
  - Group registration (two or more students) with a unique auto-generated **registration number**
  - Registration confirmation with the number only; public tracking shows round statuses, not student details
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

2. **Set environment variables** in the same terminal:

   ```powershell
   $env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
   $env:ADMIN_PASSWORD = Read-Host "Set an admin password (at least 16 characters)"
   $env:SESSION_COOKIE_SECURE = "false"
   $env:TRUST_PROXY = "false"
   ```

   Keep the same secret key between restarts. `SESSION_COOKIE_SECURE=false` is
   only for local HTTP development, never for a public deployment.

3. **Run the app**:

   ```powershell
   python app.py
   ```

4. Open **http://localhost:5000**.

The database schema is initialized once per application process at startup,
not on requests. Startup fails explicitly if required secrets are absent or too short.

## Accounts

- Admin username: **`admin`**.
- Admin password: your **`ADMIN_PASSWORD`** environment variable (minimum 16 characters).
- No password-change screen is needed: change `ADMIN_PASSWORD` in the host and restart
  the application. Startup creates the admin or updates its password on an existing database.
- No demo judge is created. Create judges under **Admin Dashboard -> Manage Judges**
  using unique passwords of at least 12 characters.
- Upgrading an existing database preserves registrations and evaluations. The legacy
  demo judge's known default password is disabled; reset that account from Manage Judges
  if you need it. Its evaluations are retained.
- Password changes and account deletions invalidate that account's existing sessions.
- All POST forms, including login and logout, require CSRF tokens. Login is limited
  to 5 attempts per account/role and 30 attempts per client IP in a 15-minute window.
  Counters are stored in SQLite and survive process restarts.
- Full registration receipts require admin login. Students receive their number
  immediately after submission and can check round statuses without exposing names,
  schools, contact information, or project descriptions.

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
- `Dockerfile` – non-root Gunicorn deployment for Coolify, listening on port 8000
- `.env.example` – documented environment variables; never commit actual secrets
- `tests/test_deployment.py` – production configuration and request-flow regression tests
- `templates/` – HTML templates (home, registration, admin, judge, evaluation)
- `static/style.css` – styles
- `instance/hackathon.db` – SQLite database (created at runtime)

## Notes / customization

- Judging parameters, theme/track text, and evaluation rounds are defined in `hackathon/config.py` for easy customization. Group size is unlimited, with at least two students per team.
- Always set a secure, stable `SECRET_KEY` (minimum 32 characters) and a separate `ADMIN_PASSWORD`.
- The app does not load `.env` files itself. Set variables in your shell or hosting dashboard.
- Keep HTTPS enabled publicly. Secure, HTTP-only, SameSite=Lax session cookies are the defaults.

## Coolify deployment

1. Connect the Git repository as a new application and choose the **Dockerfile** build pack.
2. Use the repository root as the base directory and the included `Dockerfile`.
   It installs dependencies and starts Gunicorn automatically; no custom start command is needed.
3. Set **Ports Exposes** / internal application port to **8000**. Do not publish a
   host-port mapping: requests should come only through Coolify's trusted reverse proxy.
4. Add a **persistent volume** with container destination **`/data`** before first deployment.
   The image runs as UID 10001; existing bind mounts must be writable by that user.
5. Set these **runtime** environment variables (not build arguments):

   | Variable | Value |
   | --- | --- |
   | `SECRET_KEY` | A unique random secret of at least 32 characters |
   | `ADMIN_PASSWORD` | A separate random password of at least 16 characters |
   | `DATABASE_PATH` | `/data/hackathon.db` |
   | `SESSION_COOKIE_SECURE` | `true` (default) |
   | `TRUST_PROXY` | `true` when directly behind Coolify's single trusted proxy |

   Generate each secret separately, for example in a server terminal:

   ```sh
   openssl rand -hex 32
   ```

   Keep these values private and stable across deployments. No database server,
   database password, `DATABASE_URL`, or `PORT` variable is needed with this Dockerfile.
   `TRUST_PROXY=true` trusts one forwarded client IP and scheme; do not enable it if
   clients can bypass the proxy. Reassess the trusted-hop configuration if adding
   another proxy/CDN.

6. Configure a domain, DNS, and **HTTPS**, then deploy.
7. Use **GET `/healthz` on port 8000** for health checks. It checks database access
   without running schema initialization.
8. Log in at `/admin/login`, create your judges, submit a test registration, score
   it, and redeploy to confirm the same registration/evaluation remains.

Use **one container replica on one server**, and keep the default single Gunicorn
worker initially. Registration-number allocation uses a SQLite write transaction
to prevent duplicates under concurrent submissions. SQLite still serializes writes;
load-test expected event traffic before increasing concurrency. Do not share the
database over a network filesystem or scale it across servers. PostgreSQL would
require a database-layer migration, not just an environment-variable change.

### Existing data and backups

- If registrations already exist, stop writes and take a backup before upgrading.
  The local runtime database is ignored by Git and is **not included in deployments**.
  Restore a consistent copy to the mounted `/data/hackathon.db` before starting the
  new container, with write access for UID 10001.
- In the application container terminal, create a consistent live SQLite backup:

  ```sh
  python -m flask --app app backup-db --output /data/backup-2026-12-03.db
  ```

  Use a new filename each time. This uses SQLite's backup API rather than copying
  an actively written file. Schedule it using your server scheduler/container
  execution tooling, and copy backups to secure storage **outside the server**.
  A persistent volume alone does not protect against disk loss or accidental deletion.
- To restore, stop the application, replace the database with a verified backup,
  restore ownership, and restart. Test restoration before the event.

## Validation

With dependencies installed:

```powershell
python -m unittest discover -s tests -v
```

Tests create isolated temporary databases and random test credentials; no production
environment variables or database are needed.

## Render compatibility

[render.yaml](render.yaml) remains available for Render deployments. Supply
`ADMIN_PASSWORD` when prompted, in addition to the generated `SECRET_KEY`.
Gunicorn uses Render's `$PORT` and health checks use `/healthz`.

**The included free Render plan is not suitable for durable event data**:
its `/tmp/hackathon.db` is ephemeral. Use a disk-capable plan, attach persistent
storage, and change `DATABASE_PATH` to that mount before collecting registrations.
