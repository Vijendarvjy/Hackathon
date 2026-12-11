import os
import secrets
import sqlite3
from datetime import datetime

from flask import current_app, g
from werkzeug.security import check_password_hash, generate_password_hash

from .config import (
    DEFAULT_EVALUATION_LEVEL,
    REGISTRATION_DEADLINE_KEY,
    get_category_for_class,
)


def get_db():
    if "db" not in g:
        database = current_app.config["DATABASE"]
        os.makedirs(os.path.dirname(database), exist_ok=True)
        g.db = sqlite3.connect(database, timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _create_evaluations_table(db):
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id INTEGER NOT NULL,
            judge_id INTEGER NOT NULL,
            round TEXT NOT NULL DEFAULT 'school',
            problem_understanding INTEGER NOT NULL,
            creativity INTEGER NOT NULL,
            solution_and_technology INTEGER NOT NULL,
            teamwork_and_presentation INTEGER NOT NULL,
            comments TEXT,
            total_score REAL NOT NULL,
            scoring_version INTEGER NOT NULL DEFAULT 2,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(registration_id, judge_id, round),
            FOREIGN KEY(registration_id) REFERENCES registrations(id) ON DELETE CASCADE,
            FOREIGN KEY(judge_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def init_db():
    db = get_db()
    db.executescript(
        """
        BEGIN IMMEDIATE;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'judge')),
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_number TEXT UNIQUE NOT NULL,
            team_type TEXT NOT NULL CHECK(team_type = 'group'),
            project_type TEXT NOT NULL CHECK(project_type IN ('Ideathon', 'Buildathon')),
            track TEXT NOT NULL,
            problem_title TEXT NOT NULL,
            problem_description TEXT NOT NULL,
            school_name TEXT NOT NULL,
            leader_name TEXT NOT NULL,
            leader_class TEXT NOT NULL,
            category TEXT NOT NULL CHECK(category IN ('Junior', 'Senior')),
            leader_gender TEXT NOT NULL,
            leader_contact TEXT,
            leader_email TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS team_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id INTEGER NOT NULL,
            member_name TEXT NOT NULL,
            member_class TEXT NOT NULL,
            member_gender TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(registration_id) REFERENCES registrations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS registration_rounds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id INTEGER NOT NULL,
            round TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'qualified', 'not_qualified')),
            notes TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(registration_id, round),
            FOREIGN KEY(registration_id) REFERENCES registrations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS login_attempts (
            key TEXT PRIMARY KEY,
            attempts INTEGER NOT NULL,
            expires_at INTEGER NOT NULL
        );
        """
    )

    _create_evaluations_table(db)

    registration_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(registrations)").fetchall()
    }
    if "project_type" not in registration_columns:
        db.execute(
            "ALTER TABLE registrations ADD COLUMN project_type TEXT NOT NULL DEFAULT 'Buildathon'"
        )
    if "leader_gender" not in registration_columns:
        db.execute(
            "ALTER TABLE registrations ADD COLUMN leader_gender TEXT NOT NULL DEFAULT 'Prefer not to say'"
        )
    db.execute(
        """
        UPDATE registrations
        SET leader_gender = CASE
            WHEN leader_gender = 'Male' THEN 'Boy'
            WHEN leader_gender = 'Female' THEN 'Girl'
            ELSE ''
        END
        WHERE leader_gender NOT IN ('Boy', 'Girl')
        """
    )
    if "category" not in registration_columns:
        db.execute(
            "ALTER TABLE registrations ADD COLUMN category TEXT NOT NULL DEFAULT 'Junior'"
        )
        for registration in db.execute(
            "SELECT id, leader_class FROM registrations"
        ).fetchall():
            category = get_category_for_class(registration["leader_class"])
            if category:
                db.execute(
                    "UPDATE registrations SET category = ? WHERE id = ?",
                    (category, registration["id"]),
                )

    team_member_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(team_members)").fetchall()
    }
    if "member_gender" not in team_member_columns:
        db.execute(
            "ALTER TABLE team_members ADD COLUMN member_gender TEXT NOT NULL DEFAULT ''"
        )

    # Keep historical scores intact, but require re-evaluation under the weighted criteria.
    eval_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(evaluations)").fetchall()
    }
    weighted_eval_columns = {
        "problem_understanding",
        "creativity",
        "solution_usefulness",
        "technology_use",
        "teamwork",
        "project_explanation",
    }
    if weighted_eval_columns.issubset(eval_columns) and "scoring_version" not in eval_columns:
        db.execute(
            "ALTER TABLE evaluations ADD COLUMN scoring_version INTEGER NOT NULL DEFAULT 1"
        )
        db.execute(
            """
            UPDATE evaluations SET
                problem_understanding = ROUND(problem_understanding * 25.0 / 10),
                creativity = ROUND(creativity * 20.0 / 10),
                solution_usefulness = ROUND(solution_usefulness * 20.0 / 10),
                technology_use = ROUND(technology_use * 15.0 / 10),
                teamwork = ROUND(teamwork * 10.0 / 10),
                project_explanation = ROUND(project_explanation * 10.0 / 10),
                total_score =
                    ROUND(problem_understanding * 25.0 / 10) +
                    ROUND(creativity * 20.0 / 10) +
                    ROUND(solution_usefulness * 20.0 / 10) +
                    ROUND(technology_use * 15.0 / 10) +
                    ROUND(teamwork * 10.0 / 10) +
                    ROUND(project_explanation * 10.0 / 10),
                scoring_version = 2
            WHERE scoring_version = 1
            """
        )
        eval_columns.add("scoring_version")
    consolidated_eval_columns = {
        "solution_and_technology",
        "teamwork_and_presentation",
    }
    if not consolidated_eval_columns.issubset(eval_columns):
        if "solution_and_technology" not in eval_columns:
            db.execute(
                "ALTER TABLE evaluations ADD COLUMN solution_and_technology INTEGER NOT NULL DEFAULT 0"
            )
        if "teamwork_and_presentation" not in eval_columns:
            db.execute(
                "ALTER TABLE evaluations ADD COLUMN teamwork_and_presentation INTEGER NOT NULL DEFAULT 0"
            )
        if weighted_eval_columns.issubset(eval_columns):
            db.execute(
                """
                UPDATE evaluations SET
                    solution_and_technology = solution_usefulness + technology_use,
                    teamwork_and_presentation = teamwork + project_explanation,
                    scoring_version = 3
                WHERE scoring_version < 3
                """
            )
        eval_columns.update(consolidated_eval_columns)
    if "scoring_version" in eval_columns and "solution_and_technology" in eval_columns:
        db.execute(
            """
            UPDATE evaluations SET
                problem_understanding = ROUND(problem_understanding * 35.0 / 25),
                solution_and_technology = ROUND(solution_and_technology * 25.0 / 35),
                total_score =
                    ROUND(problem_understanding * 35.0 / 25) +
                    creativity +
                    ROUND(solution_and_technology * 25.0 / 35) +
                    teamwork_and_presentation,
                scoring_version = 4
            WHERE scoring_version = 3
            """
        )
    required_eval_columns = {
        "round",
        "problem_understanding",
        "creativity",
        "solution_and_technology",
        "teamwork_and_presentation",
        "total_score",
        "scoring_version",
    }
    if not required_eval_columns.issubset(eval_columns):
        legacy_table = "evaluations_legacy"
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (legacy_table,),
        ).fetchone():
            legacy_table = "evaluations_legacy_previous"
        db.execute(f"ALTER TABLE evaluations RENAME TO {legacy_table}")
        _create_evaluations_table(db)

    now = datetime.utcnow().isoformat(timespec="seconds")
    existing_admin = db.execute(
        "SELECT id, role, password_hash FROM users WHERE username = ?", ("admin",)
    ).fetchone()
    admin_password = current_app.config["ADMIN_PASSWORD"]
    if not existing_admin:
        db.execute(
            "INSERT INTO users (username, password_hash, role, name, created_at) VALUES (?, ?, ?, ?, ?)",
            ("admin", generate_password_hash(admin_password), "admin", "Administrator", now),
        )
    elif existing_admin["role"] != "admin":
        raise RuntimeError("The reserved username 'admin' belongs to a non-admin account.")
    elif not check_password_hash(existing_admin["password_hash"], admin_password):
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(admin_password), existing_admin["id"]),
        )

    existing_judge = db.execute(
        "SELECT id, role, password_hash FROM users WHERE username = ?", ("judge",)
    ).fetchone()
    if (
        existing_judge
        and existing_judge["role"] == "judge"
        and check_password_hash(existing_judge["password_hash"], "judge123")
    ):
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(secrets.token_urlsafe(32)), existing_judge["id"]),
        )
        current_app.logger.warning(
            "Disabled the legacy demo judge password. Reset it from Manage Judges if needed."
        )

    db.execute(
        """
        INSERT OR IGNORE INTO registration_rounds (registration_id, round, status, updated_at)
        SELECT id, ?, 'pending', ? FROM registrations
        """,
        (DEFAULT_EVALUATION_LEVEL, now),
    )
    db.commit()


def get_setting(key, default=None):
    db = get_db()
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db = get_db()
    db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    db.commit()


def delete_setting(key):
    db = get_db()
    db.execute("DELETE FROM settings WHERE key = ?", (key,))
    db.commit()


def get_registration_deadline():
    value = get_setting(REGISTRATION_DEADLINE_KEY)
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def is_registration_open():
    deadline = get_registration_deadline()
    if deadline is None:
        return True
    return datetime.utcnow() <= deadline


def generate_registration_number():
    """Reserve the next number while holding the registration transaction's write lock."""
    db = get_db()
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    prefix = "NSH-2026-27-"
    row = db.execute(
        "SELECT MAX(CAST(SUBSTR(registration_number, ?) AS INTEGER)) AS last_seq "
        "FROM registrations WHERE registration_number LIKE ?",
        (len(prefix) + 1, f"{prefix}%"),
    ).fetchone()
    last_seq = row["last_seq"] or 0
    return f"{prefix}{last_seq + 1:04d}"
