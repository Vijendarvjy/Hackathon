import os

from flask import Flask, session

from .config import (
    BASE_DIR,
    DEFAULT_EVALUATION_LEVEL,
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
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.teardown_appcontext(close_db)


def ensure_db():
    init_db()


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
        "current_user": session.get("user"),
        "registration_deadline": deadline,
        "registration_open": is_registration_open() if deadline is not None else True,
        "results_announced": results_announced,
        "results_title": get_setting(RESULTS_TITLE_KEY, "Hackathon Results"),
        "results_message": get_setting(RESULTS_MESSAGE_KEY, ""),
        "legacy_evaluation_count": legacy_evaluation_count,
    }

app.before_request(ensure_db)
app.context_processor(inject_globals)

from .routes import admin, judge, public  # noqa: E402,F401
