import hashlib
import hmac
import time
from functools import wraps

from flask import current_app, flash, redirect, request, session, url_for
from werkzeug.exceptions import TooManyRequests
from werkzeug.security import check_password_hash

from .database import get_db


def sign_in(user):
    session.clear()
    session["user"] = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "name": user["name"],
    }
    # Bind sessions to the stored password hash so password resets revoke old logins.
    session["auth_version"] = hashlib.sha256(user["password_hash"].encode()).hexdigest()


def get_current_user():
    saved_user = session.get("user")
    if not saved_user:
        return None
    user = get_db().execute(
        "SELECT * FROM users WHERE id = ?", (saved_user["id"],)
    ).fetchone()
    if not user or not hmac.compare_digest(
        session.get("auth_version", ""),
        hashlib.sha256(user["password_hash"].encode()).hexdigest(),
    ):
        session.clear()
        return None
    session["user"] = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "name": user["name"],
    }
    return session["user"]


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                flash("Please log in to continue.", "error")
                target = "admin_login" if role == "admin" else "judge_login" if role == "judge" else "index"
                return redirect(url_for(target))
            if role and user.get("role") != role:
                flash("You do not have access to that page.", "error")
                return redirect(url_for("index"))
            return view(*args, **kwargs)

        return wrapped

    return decorator


def authenticate(username, password, role):
    _limit_login_attempts(username, role)
    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username = ? AND role = ?", (username, role)
    ).fetchone()
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


def _limit_login_attempts(username, role):
    now = int(time.time())
    window = 15 * 60
    buckets = (
        (f"account:{role}:{username}", 5),
        (f"address:{request.remote_addr}", 30),
    )
    db = get_db()
    with db:
        # Serialize counter checks and increments across concurrent login requests.
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM login_attempts WHERE expires_at <= ?", (now,))
        for identifier, limit in buckets:
            key = hmac.new(
                current_app.secret_key.encode(), identifier.encode(), hashlib.sha256
            ).hexdigest()
            row = db.execute(
                "SELECT attempts, expires_at FROM login_attempts WHERE key = ?", (key,)
            ).fetchone()
            if row and row["attempts"] >= limit:
                raise TooManyRequests(
                    description="Too many login attempts. Please wait up to 15 minutes and try again.",
                    retry_after=row["expires_at"] - now,
                )
            db.execute(
                "INSERT INTO login_attempts (key, attempts, expires_at) VALUES (?, 1, ?) "
                "ON CONFLICT(key) DO UPDATE SET attempts = attempts + 1",
                (key, now + window),
            )
