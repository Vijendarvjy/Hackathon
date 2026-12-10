import os
import sqlite3
from contextlib import closing

import click
from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import TooManyRequests
from werkzeug.middleware.proxy_fix import ProxyFix

from .auth import get_current_user
from .config import (
    BASE_DIR,
    DATABASE,
    DISTRICT_NAMES,
    EVALUATION_LEVELS,
    JUDGING_PARAMETERS,
    MAX_TOTAL_SCORE,
    MIN_JUDGE_PASSWORD_LENGTH,
    RESULTS_ANNOUNCED_KEY,
    RESULTS_MESSAGE_KEY,
    RESULTS_TITLE_KEY,
    SCHOOL_NAMES,
    SCHOOL_OPTIONS,
    THEME_DESCRIPTION,
    THEME_TITLE,
    TRACKS,
)
from .database import (
    close_db,
    get_db,
    get_registration_deadline,
    get_setting,
    init_db,
    is_registration_open,
)

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)


def required_secret(name, minimum_length):
    value = os.environ.get(name, "")
    if len(value.strip()) < minimum_length:
        raise RuntimeError(f"{name} must contain at least {minimum_length} characters.")
    return value


def env_bool(name, default):
    value = os.environ.get(name, str(default)).lower()
    if value not in {"true", "false"}:
        raise RuntimeError(f"{name} must be true or false.")
    return value == "true"


app.config.update(
    SECRET_KEY=required_secret("SECRET_KEY", 32),
    ADMIN_PASSWORD=required_secret("ADMIN_PASSWORD", 16),
    DATABASE=os.path.abspath(os.environ.get("DATABASE_PATH") or DATABASE),
    SESSION_COOKIE_SECURE=env_bool("SESSION_COOKIE_SECURE", True),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
if env_bool("TRUST_PROXY", False):
    # Only enable behind one trusted reverse proxy, with no public container port.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.teardown_appcontext(close_db)
CSRFProtect(app)


@app.after_request
def protect_response(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.errorhandler(CSRFError)
def csrf_error(error):
    app.logger.warning("Rejected a request with an invalid or expired CSRF token.")
    return render_template(
        "error.html", message="This form expired or is invalid. Refresh the page and try again."
    ), 400


@app.errorhandler(TooManyRequests)
def login_rate_limit_error(error):
    app.logger.warning("Login rate limit exceeded.")
    response = app.make_response((
        render_template("error.html", message=error.description), 429
    ))
    response.headers["Retry-After"] = str(error.retry_after)
    return response


@app.route("/healthz")
def health():
    get_db().execute("SELECT key FROM settings LIMIT 1").fetchone()
    return {"status": "ok"}


@app.cli.command("backup-db")
@click.option("--output", required=True, type=click.Path(dir_okay=False, resolve_path=True))
def backup_db(output):
    """Create a consistent SQLite backup without overwriting existing files."""
    if os.path.exists(output):
        raise click.ClickException("Backup destination already exists; choose a new filename.")
    try:
        with closing(sqlite3.connect(output)) as backup:
            get_db().backup(backup)
    except sqlite3.Error as error:
        raise click.ClickException(f"Database backup failed: {error}") from error
    click.echo(f"Database backup saved to {output}")


def inject_globals():
    deadline = get_registration_deadline()
    results_announced = get_setting(RESULTS_ANNOUNCED_KEY) == "true"
    legacy_eval_table = next(
        (
            table_name
            for table_name in ("evaluations_legacy", "evaluations_legacy_previous")
            if get_db().execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table_name,),
            ).fetchone()
        ),
        None,
    )
    legacy_evaluation_count = (
        get_db().execute(f"SELECT COUNT(*) FROM {legacy_eval_table}").fetchone()[0]
        if legacy_eval_table
        else 0
    )
    return {
        "theme_title": THEME_TITLE,
        "theme_description": THEME_DESCRIPTION,
        "tracks": TRACKS,
        "district_names": DISTRICT_NAMES,
        "school_options": SCHOOL_OPTIONS,
        "school_names": SCHOOL_NAMES,
        "judging_parameters": JUDGING_PARAMETERS,
        "max_total_score": MAX_TOTAL_SCORE,
        "min_judge_password_length": MIN_JUDGE_PASSWORD_LENGTH,
        "current_user": get_current_user(),
        "registration_deadline": deadline,
        "registration_open": is_registration_open() if deadline is not None else True,
        "results_announced": results_announced,
        "results_title": get_setting(RESULTS_TITLE_KEY, "Hackathon Results"),
        "results_message": get_setting(RESULTS_MESSAGE_KEY, ""),
        "legacy_evaluation_count": legacy_evaluation_count,
    }

app.context_processor(inject_globals)

from .routes import admin, judge, public  # noqa: E402,F401

with app.app_context():
    init_db()
