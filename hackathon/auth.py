from functools import wraps

from flask import flash, redirect, session, url_for
from werkzeug.security import check_password_hash

from .database import get_db


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = session.get("user")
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
    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username = ? AND role = ?", (username, role)
    ).fetchone()
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None
