import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (  # pyright: ignore[reportMissingImports]
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Allow overriding the SQLite path (e.g. Render persistent disk mount).
_database_override = os.environ.get("DATABASE_PATH")
if _database_override:
    DATABASE = _database_override
# Serverless environments often provide only /tmp as writable storage.
# SQLite data in /tmp is ephemeral and not shared across instances.
elif os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    DATABASE = os.path.join("/tmp", "hackathon.db")
else:
    DATABASE = os.path.join(BASE_DIR, "instance", "hackathon.db")

# Hackathon configuration
THEME_TITLE = "Meri Samasya, Mera Samadhan (My Problem, My Solution)"
THEME_DESCRIPTION = (
    "Students solve a real problem from their own home, school, or village. "
    "Judges reward thinking about the problem over technical polish."
)

TRACKS = [
    {
        "name": "Safe and healthy communities",
        "examples": "Medicine reminder for a grandparent, clean-water checklist, first-aid game",
    },
    {
        "name": "Farming and local livelihoods",
        "examples": "Crop-price record, a small seller’s profit calculator, pest identification guide",
    },
    {
        "name": "Climate and environment",
        "examples": "Water-tank overflow alert, waste-sorting game, heat-safety awareness tool",
    },
    {
        "name": "Better learning at school",
        "examples": "Local-language maths game, attendance tracker, science model with sensors",
    },
    {
        "name": "Inclusion and girls’ safety",
        "examples": "Tool for a classmate with a disability, safe-route map, story game about rights",
    },
    {
        "name": "AI for good (optional, Class 8-9)",
        "examples": "Simple image or sound classifier, plus a discussion of where it could go wrong",
    },
]

JUDGING_PARAMETERS = [
    {
        "key": "problem_understanding",
        "label": "Understanding of the Real Problem",
        "description": "Understanding the real problem, including talking to people affected.",
        "weight": 25,
    },
    {
        "key": "creativity",
        "label": "Creativity and Originality",
        "description": "Creativity, originality, and thoughtfulness of the idea.",
        "weight": 20,
    },
    {
        "key": "solution_usefulness",
        "label": "Working and Useful Solution",
        "description": "Whether the solution works and is useful to its users.",
        "weight": 20,
    },
    {
        "key": "technology_use",
        "label": "Use of Technology",
        "description": "Appropriate use of technology relative to the students' age and available resources.",
        "weight": 15,
    },
    {
        "key": "teamwork",
        "label": "Teamwork and Understanding",
        "description": "Teamwork and each member's understanding of the project.",
        "weight": 10,
    },
    {
        "key": "project_explanation",
        "label": "Project Explanation and Learning",
        "description": "How clearly the team explains the project and what they learned.",
        "weight": 10,
    },
]

EVALUATION_LEVELS = [
    {
        "key": "school",
        "label": "Level 1: School Round",
        "short_label": "School Round",
        "participants": "Every student, about 50 teams per school",
        "teams": "4,500",
        "students": "18,000",
        "mode": "Paper scoresheets, with a panel at each school",
    },
    {
        "key": "online_screening",
        "label": "Level 2: Online Screening",
        "short_label": "Online Screening",
        "participants": "2 teams per age group from each school",
        "teams": "360",
        "students": "1,440",
        "mode": "Short video and project form, scored online",
    },
    {
        "key": "regional_finals",
        "label": "Level 3: Regional Finals",
        "short_label": "Regional Finals",
        "participants": "30 teams per region",
        "teams": "180",
        "students": "720",
        "mode": "Live demos at 6 venues",
    },
    {
        "key": "national_finals",
        "label": "Level 4: National Finals",
        "short_label": "National Finals",
        "participants": "Top 5 teams per region",
        "teams": "30",
        "students": "120",
        "mode": "Live demos, user-feedback sprint and showcase",
    },
]
DEFAULT_EVALUATION_LEVEL = EVALUATION_LEVELS[0]["key"]
EVALUATION_LEVEL_KEYS = {level["key"] for level in EVALUATION_LEVELS}

MIN_SCORE = 0
MAX_TOTAL_SCORE = 100

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")


def get_db():
    if "db" not in g:
        os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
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
            solution_usefulness INTEGER NOT NULL,
            technology_use INTEGER NOT NULL,
            teamwork INTEGER NOT NULL,
            project_explanation INTEGER NOT NULL,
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
            team_type TEXT NOT NULL CHECK(team_type IN ('solo', 'group')),
            track TEXT NOT NULL,
            problem_title TEXT NOT NULL,
            problem_description TEXT NOT NULL,
            school_name TEXT NOT NULL,
            leader_name TEXT NOT NULL,
            leader_class TEXT NOT NULL,
            leader_contact TEXT,
            leader_email TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS team_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id INTEGER NOT NULL,
            member_name TEXT NOT NULL,
            member_class TEXT NOT NULL,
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
        """
    )

    _create_evaluations_table(db)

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
    required_eval_columns = {
        "round",
        "problem_understanding",
        "creativity",
        "solution_usefulness",
        "technology_use",
        "teamwork",
        "project_explanation",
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

    # Seed default admin and judge accounts if missing
    now = datetime.utcnow().isoformat(timespec="seconds")
    existing_admin = db.execute(
        "SELECT id FROM users WHERE username = ?", ("admin",)
    ).fetchone()
    if not existing_admin:
        db.execute(
            "INSERT INTO users (username, password_hash, role, name, created_at) VALUES (?, ?, ?, ?, ?)",
            ("admin", generate_password_hash("admin123"), "admin", "Administrator", now),
        )
    existing_judge = db.execute(
        "SELECT id FROM users WHERE username = ?", ("judge",)
    ).fetchone()
    if not existing_judge:
        db.execute(
            "INSERT INTO users (username, password_hash, role, name, created_at) VALUES (?, ?, ?, ?, ?)",
            ("judge", generate_password_hash("judge123"), "judge", "Demo Judge", now),
        )

    db.execute(
        """
        INSERT OR IGNORE INTO registration_rounds (registration_id, round, status, updated_at)
        SELECT id, ?, 'pending', ? FROM registrations
        """,
        (DEFAULT_EVALUATION_LEVEL, now),
    )
    db.commit()


REGISTRATION_DEADLINE_KEY = "registration_deadline"
RESULTS_ANNOUNCED_KEY = "results_announced"
RESULTS_TITLE_KEY = "results_title"
RESULTS_MESSAGE_KEY = "results_message"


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
    db = get_db()
    year = datetime.utcnow().year
    prefix = f"AIH-{year}-"
    row = db.execute(
        "SELECT registration_number FROM registrations WHERE registration_number LIKE ? ORDER BY id DESC LIMIT 1",
        (f"{prefix}%",),
    ).fetchone()
    if row:
        try:
            last_seq = int(row["registration_number"].split("-")[-1])
        except (ValueError, IndexError):
            last_seq = 0
    else:
        last_seq = 0
    return f"{prefix}{last_seq + 1:04d}"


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


@app.before_request
def ensure_db():
    init_db()


@app.context_processor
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
        "judging_parameters": JUDGING_PARAMETERS,
        "max_total_score": MAX_TOTAL_SCORE,
        "current_user": session.get("user"),
        "registration_deadline": deadline,
        "registration_open": is_registration_open() if deadline is not None else True,
        "results_announced": results_announced,
        "results_title": get_setting(RESULTS_TITLE_KEY, "Hackathon Results"),
        "results_message": get_setting(RESULTS_MESSAGE_KEY, ""),
        "legacy_evaluation_count": legacy_evaluation_count,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/track", methods=["GET", "POST"])
def track_hackathon():
    registration_number = ""
    registration = None
    round_statuses = []

    if request.method == "POST":
        registration_number = (request.form.get("registration_number") or "").strip().upper()
    else:
        registration_number = (request.args.get("registration_number") or "").strip().upper()

    if registration_number:
        db = get_db()
        registration = db.execute(
            "SELECT * FROM registrations WHERE UPPER(registration_number) = ?",
            (registration_number,),
        ).fetchone()
        if registration:
            statuses = {
                row["round"]: row["status"]
                for row in db.execute(
                    "SELECT round, status FROM registration_rounds WHERE registration_id = ?",
                    (registration["id"],),
                ).fetchall()
            }
            for level in EVALUATION_LEVELS:
                status = statuses.get(level["key"])
                round_statuses.append({
                    "label": level["label"],
                    "status": status or "not_started",
                })
        else:
            flash("No registration was found for that registration number.", "error")

    return render_template(
        "track.html",
        registration_number=registration_number,
        registration=registration,
        round_statuses=round_statuses,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    registration_open = is_registration_open()
    deadline = get_registration_deadline()
    if request.method == "POST":
        if not registration_open:
            flash("Registration deadline has passed. New registrations are closed.", "error")
            return render_template("register.html", form=request.form)
        team_type = (request.form.get("team_type") or "").strip()
        track = (request.form.get("track") or "").strip()
        problem_title = (request.form.get("problem_title") or "").strip()
        problem_description = (request.form.get("problem_description") or "").strip()
        school_name = (request.form.get("school_name") or "").strip()
        leader_name = (request.form.get("leader_name") or "").strip()
        leader_class = (request.form.get("leader_class") or "").strip()
        leader_contact = (request.form.get("leader_contact") or "").strip()
        leader_email = (request.form.get("leader_email") or "").strip()

        errors = []
        if team_type != "group":
            errors.append("Only group registrations are accepted. Please register as a group.")
        valid_track_names = {t["name"] for t in TRACKS}
        if track not in valid_track_names:
            errors.append("Please select a valid track.")
        if not problem_title:
            errors.append("Problem/solution title is required.")
        if not problem_description:
            errors.append("Problem description is required.")
        if not school_name:
            errors.append("School name is required.")
        if not leader_name:
            errors.append("Leader/student name is required.")
        if not leader_class:
            errors.append("Leader/student class is required.")

        members = []
        if team_type == "group":
            member_indices = set()
            for key in request.form.keys():
                if key.startswith("member_") and key.endswith("_name"):
                    middle = key[len("member_") : -len("_name")]
                    if middle.isdigit():
                        member_indices.add(int(middle))
            for i in sorted(member_indices):
                name = (request.form.get(f"member_{i}_name") or "").strip()
                cls = (request.form.get(f"member_{i}_class") or "").strip()
                if name or cls:
                    if not name or not cls:
                        errors.append(f"Member {i}: please provide both name and class, or leave both blank.")
                    else:
                        members.append((name, cls))
            # Group registration must include at least one additional member besides the leader.
            if len(members) < 1:
                errors.append("Group registration must include at least one additional member besides the leader.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "register.html",
                form=request.form,
            )

        db = get_db()
        reg_no = generate_registration_number()
        now = datetime.utcnow().isoformat(timespec="seconds")
        cur = db.execute(
            """
            INSERT INTO registrations
            (registration_number, team_type, track, problem_title, problem_description,
             school_name, leader_name, leader_class, leader_contact, leader_email, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                reg_no,
                team_type,
                track,
                problem_title,
                problem_description,
                school_name,
                leader_name,
                leader_class,
                leader_contact or None,
                leader_email or None,
                now,
            ),
        )
        reg_id = cur.lastrowid
        for m_name, m_class in members:
            db.execute(
                "INSERT INTO team_members (registration_id, member_name, member_class) VALUES (?, ?, ?)",
                (reg_id, m_name, m_class),
            )
        db.execute(
            "INSERT OR IGNORE INTO registration_rounds (registration_id, round, status, updated_at) VALUES (?, ?, 'pending', ?)",
            (reg_id, DEFAULT_EVALUATION_LEVEL, now),
        )
        db.commit()
        return redirect(url_for("register_success", reg_no=reg_no))

    return render_template("register.html", form={})


@app.route("/register/success/<reg_no>")
def register_success(reg_no):
    db = get_db()
    reg = db.execute(
        "SELECT * FROM registrations WHERE registration_number = ?", (reg_no,)
    ).fetchone()
    if not reg:
        flash("Registration not found.", "error")
        return redirect(url_for("index"))
    members = db.execute(
        "SELECT member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
        (reg["id"],),
    ).fetchall()
    return render_template("register_success.html", registration=reg, members=members)


def authenticate(username, password, role):
    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username = ? AND role = ?", (username, role)
    ).fetchone()
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = authenticate(username, password, "admin")
        if user:
            session["user"] = {
                "id": user["id"],
                "username": user["username"],
                "role": user["role"],
                "name": user["name"],
            }
            flash("Welcome, admin.", "success")
            return redirect(url_for("admin_dashboard"))
        flash("Invalid admin credentials.", "error")
    return render_template("login.html", role="admin")


@app.route("/judge/login", methods=["GET", "POST"])
def judge_login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = authenticate(username, password, "judge")
        if user:
            session["user"] = {
                "id": user["id"],
                "username": user["username"],
                "role": user["role"],
                "name": user["name"],
            }
            flash(f"Welcome, {user['name']}.", "success")
            return redirect(url_for("judge_dashboard"))
        flash("Invalid judge credentials.", "error")
    return render_template("login.html", role="judge")


@app.route("/logout")
def logout():
    session.pop("user", None)
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


def _registration_filters(args):
    reg_round = (args.get("reg_round") or "all").strip()
    if reg_round != "all" and reg_round not in EVALUATION_LEVEL_KEYS:
        reg_round = "all"
    track = (args.get("track") or "all").strip()
    valid_tracks = {t["name"] for t in TRACKS}
    if track != "all" and track not in valid_tracks:
        track = "all"
    team_type = (args.get("team_type") or "all").strip()
    if team_type not in {"all", "solo", "group"}:
        team_type = "all"
    q = (args.get("q") or "").strip()
    return {"reg_round": reg_round, "track": track, "team_type": team_type, "q": q}


def _query_registrations(db, filters, include_round_status=False):
    params = []
    where = []
    reg_round = filters["reg_round"]
    if reg_round == "all":
        base = "SELECT r.* FROM registrations r"
    else:
        select_extra = ", rr.status as current_round_status" if include_round_status else ""
        base = (
            f"SELECT r.*{select_extra} FROM registrations r "
            "INNER JOIN registration_rounds rr ON rr.registration_id = r.id AND rr.round = ?"
        )
        params.append(reg_round)
    if filters["track"] != "all":
        where.append("r.track = ?")
        params.append(filters["track"])
    if filters["team_type"] != "all":
        where.append("r.team_type = ?")
        params.append(filters["team_type"])
    if filters["q"]:
        like = f"%{filters['q']}%"
        where.append("(r.registration_number LIKE ? OR r.school_name LIKE ? OR r.leader_name LIKE ? OR r.problem_title LIKE ?)")
        params.extend([like, like, like, like])
    sql = base
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.created_at DESC, r.id DESC"
    return db.execute(sql, params).fetchall()


@app.route("/admin/registrations/<int:registration_id>/team")
@login_required(role="admin")
def admin_manage_team(registration_id):
    db = get_db()
    registration = db.execute(
        "SELECT * FROM registrations WHERE id = ?",
        (registration_id,),
    ).fetchone()
    if not registration:
        flash("Registration not found.", "error")
        return redirect(url_for("admin_dashboard"))

    members = db.execute(
        "SELECT id, member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
        (registration_id,),
    ).fetchall()
    return render_template(
        "admin_team.html",
        registration=registration,
        members=members,
    )


@app.route("/admin/registrations/<int:registration_id>/team/leader", methods=["POST"])
@login_required(role="admin")
def admin_update_team_leader(registration_id):
    db = get_db()
    registration = db.execute(
        "SELECT id FROM registrations WHERE id = ?",
        (registration_id,),
    ).fetchone()
    if not registration:
        flash("Registration not found.", "error")
        return redirect(url_for("admin_dashboard"))

    leader_name = (request.form.get("leader_name") or "").strip()
    leader_class = (request.form.get("leader_class") or "").strip()
    school_name = (request.form.get("school_name") or "").strip()
    leader_contact = (request.form.get("leader_contact") or "").strip()
    leader_email = (request.form.get("leader_email") or "").strip()
    if not leader_name or not leader_class or not school_name:
        flash("Leader name, class, and school name are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        """
        UPDATE registrations
        SET leader_name = ?, leader_class = ?, school_name = ?, leader_contact = ?, leader_email = ?
        WHERE id = ?
        """,
        (
            leader_name,
            leader_class,
            school_name,
            leader_contact or None,
            leader_email or None,
            registration_id,
        ),
    )
    db.commit()
    flash("Team leader details updated.", "success")
    return redirect(url_for("admin_manage_team", registration_id=registration_id))


@app.route("/admin/registrations/<int:registration_id>/team/members", methods=["POST"])
@login_required(role="admin")
def admin_add_team_member(registration_id):
    db = get_db()
    registration = db.execute(
        "SELECT id FROM registrations WHERE id = ?",
        (registration_id,),
    ).fetchone()
    if not registration:
        flash("Registration not found.", "error")
        return redirect(url_for("admin_dashboard"))

    member_name = (request.form.get("member_name") or "").strip()
    member_class = (request.form.get("member_class") or "").strip()
    if not member_name or not member_class:
        flash("Member name and class are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        "INSERT INTO team_members (registration_id, member_name, member_class) VALUES (?, ?, ?)",
        (registration_id, member_name, member_class),
    )
    db.execute(
        "UPDATE registrations SET team_type = 'group' WHERE id = ?",
        (registration_id,),
    )
    db.commit()
    flash(f"Team member '{member_name}' added.", "success")
    return redirect(url_for("admin_manage_team", registration_id=registration_id))


@app.route(
    "/admin/registrations/<int:registration_id>/team/members/<int:member_id>/update",
    methods=["POST"],
)
@login_required(role="admin")
def admin_update_team_member(registration_id, member_id):
    db = get_db()
    member = db.execute(
        """
        SELECT id FROM team_members
        WHERE id = ? AND registration_id = ?
        """,
        (member_id, registration_id),
    ).fetchone()
    if not member:
        flash("Team member not found.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    member_name = (request.form.get("member_name") or "").strip()
    member_class = (request.form.get("member_class") or "").strip()
    if not member_name or not member_class:
        flash("Member name and class are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        "UPDATE team_members SET member_name = ?, member_class = ? WHERE id = ? AND registration_id = ?",
        (member_name, member_class, member_id, registration_id),
    )
    db.commit()
    flash(f"Team member '{member_name}' updated.", "success")
    return redirect(url_for("admin_manage_team", registration_id=registration_id))


@app.route(
    "/admin/registrations/<int:registration_id>/team/members/<int:member_id>/delete",
    methods=["POST"],
)
@login_required(role="admin")
def admin_delete_team_member(registration_id, member_id):
    db = get_db()
    registration = db.execute(
        "SELECT id, team_type FROM registrations WHERE id = ?",
        (registration_id,),
    ).fetchone()
    if not registration:
        flash("Registration not found.", "error")
        return redirect(url_for("admin_dashboard"))

    member = db.execute(
        "SELECT id, member_name FROM team_members WHERE id = ? AND registration_id = ?",
        (member_id, registration_id),
    ).fetchone()
    if not member:
        flash("Team member not found.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    member_count = db.execute(
        "SELECT COUNT(*) FROM team_members WHERE registration_id = ?",
        (registration_id,),
    ).fetchone()[0]
    if registration["team_type"] == "group" and member_count <= 1:
        flash("A group must have at least one member in addition to its leader.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        "DELETE FROM team_members WHERE id = ? AND registration_id = ?",
        (member_id, registration_id),
    )
    db.commit()
    flash(f"Team member '{member['member_name']}' removed.", "success")
    return redirect(url_for("admin_manage_team", registration_id=registration_id))


@app.route("/admin")
@login_required(role="admin")
def admin_dashboard():
    db = get_db()
    selected_round = request.args.get("round", DEFAULT_EVALUATION_LEVEL)
    if selected_round not in EVALUATION_LEVEL_KEYS:
        selected_round = DEFAULT_EVALUATION_LEVEL
    reg_filters = _registration_filters(request.args)
    reg_round = reg_filters["reg_round"]
    registrations = _query_registrations(db, reg_filters, include_round_status=True)
    members_by_reg = {}
    for r in registrations:
        members_by_reg[r["id"]] = db.execute(
            "SELECT member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
            (r["id"],),
        ).fetchall()

    results = db.execute(
        """
        SELECT r.id, r.registration_number, r.team_type, r.track, r.problem_title,
               r.school_name, r.leader_name,
               rr.status as round_status,
               COUNT(e.id) as eval_count,
               ROUND(AVG(e.total_score), 1) as avg_total,
               ROUND(AVG(e.problem_understanding), 2) as avg_problem_understanding,
               ROUND(AVG(e.creativity), 2) as avg_creativity,
               ROUND(AVG(e.solution_usefulness), 2) as avg_solution_usefulness,
               ROUND(AVG(e.technology_use), 2) as avg_technology_use,
               ROUND(AVG(e.teamwork), 2) as avg_teamwork,
               ROUND(AVG(e.project_explanation), 2) as avg_project_explanation
        FROM registrations r
        INNER JOIN registration_rounds rr ON rr.registration_id = r.id AND rr.round = ?
        LEFT JOIN evaluations e ON e.registration_id = r.id AND e.round = ?
        GROUP BY r.id, rr.status
        ORDER BY avg_total IS NULL, avg_total DESC, r.created_at ASC
        """,
        (selected_round, selected_round),
    ).fetchall()

    round_counts = {}
    for level in EVALUATION_LEVELS:
        row = db.execute(
            """
            SELECT
                SUM(CASE WHEN status != 'not_qualified' THEN 1 ELSE 0 END) as active_count,
                SUM(CASE WHEN status = 'qualified' THEN 1 ELSE 0 END) as qualified_count,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_count
            FROM registration_rounds WHERE round = ?
            """,
            (level["key"],),
        ).fetchone()
        eval_row = db.execute(
            """
            SELECT COUNT(DISTINCT e.registration_id) as evaluated_count
            FROM evaluations e
            INNER JOIN registration_rounds rr ON rr.registration_id = e.registration_id AND rr.round = e.round
            WHERE e.round = ? AND rr.status != 'not_qualified'
            """,
            (level["key"],),
        ).fetchone()
        round_counts[level["key"]] = {
            "active": (row["active_count"] or 0) if row else 0,
            "qualified": (row["qualified_count"] or 0) if row else 0,
            "pending": (row["pending_count"] or 0) if row else 0,
            "evaluated": (eval_row["evaluated_count"] or 0) if eval_row else 0,
        }

    judges = db.execute(
        "SELECT id, username, name, created_at FROM users WHERE role = 'judge' ORDER BY created_at DESC"
    ).fetchall()
    all_reg_stats = db.execute(
        """
        SELECT
            COUNT(*) as total_registrations,
            SUM(CASE WHEN team_type = 'solo' THEN 1 ELSE 0 END) as solo,
            SUM(CASE WHEN team_type = 'group' THEN 1 ELSE 0 END) as group_count
        FROM registrations
        """
    ).fetchone()
    stats = {
        "total_registrations": all_reg_stats["total_registrations"] or 0,
        "solo": all_reg_stats["solo"] or 0,
        "group": all_reg_stats["group_count"] or 0,
        "evaluated": sum(1 for r in results if r["eval_count"] and r["eval_count"] > 0),
        "judges": len(judges),
    }
    track_count_rows = db.execute(
        """
        SELECT r.track,
               COUNT(DISTINCT r.id) as registrations,
               COUNT(DISTINCT e.registration_id) as evaluated,
               COUNT(DISTINCT CASE WHEN rr.status = 'qualified' THEN r.id END) as qualified
        FROM registrations r
        LEFT JOIN registration_rounds rr
            ON rr.registration_id = r.id AND rr.round = ?
        LEFT JOIN evaluations e
            ON e.registration_id = r.id AND e.round = ?
        GROUP BY r.track
        """,
        (selected_round, selected_round),
    ).fetchall()
    track_counts = {
        row["track"]: {
            "registrations": row["registrations"],
            "evaluated": row["evaluated"],
            "qualified": row["qualified"],
        }
        for row in track_count_rows
    }
    track_registration_max = max(
        (counts["registrations"] for counts in track_counts.values()),
        default=0,
    )
    selected_round_info = next(level for level in EVALUATION_LEVELS if level["key"] == selected_round)
    selected_reg_round_info = next((level for level in EVALUATION_LEVELS if level["key"] == reg_round), None)
    return render_template(
        "admin_dashboard.html",
        registrations=registrations,
        members_by_reg=members_by_reg,
        results=results,
        judges=judges,
        stats=stats,
        track_counts=track_counts,
        track_registration_max=track_registration_max,
        evaluation_levels=EVALUATION_LEVELS,
        selected_round=selected_round,
        selected_round_info=selected_round_info,
        round_counts=round_counts,
        reg_round=reg_round,
        selected_reg_round_info=selected_reg_round_info,
        reg_filters=reg_filters,
        tracks=TRACKS,
    )


@app.route("/admin/registrations/<int:registration_id>/round-status", methods=["POST"])
@login_required(role="admin")
def admin_update_round_status(registration_id):
    db = get_db()
    round_key = (request.form.get("round") or "").strip()
    status = (request.form.get("status") or "").strip()
    if round_key not in EVALUATION_LEVEL_KEYS:
        flash("Invalid evaluation round.", "error")
        return redirect(url_for("admin_dashboard"))
    if status not in {"pending", "qualified", "not_qualified"}:
        flash("Invalid round status.", "error")
        return redirect(url_for("admin_dashboard", round=round_key))

    reg = db.execute("SELECT id, registration_number FROM registrations WHERE id = ?", (registration_id,)).fetchone()
    if not reg:
        flash("Registration not found.", "error")
        return redirect(url_for("admin_dashboard", round=round_key))

    now = datetime.utcnow().isoformat(timespec="seconds")
    db.execute(
        """
        INSERT INTO registration_rounds (registration_id, round, status, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(registration_id, round) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at
        """,
        (registration_id, round_key, status, now),
    )

    if status == "qualified":
        keys = [level["key"] for level in EVALUATION_LEVELS]
        try:
            idx = keys.index(round_key)
        except ValueError:
            idx = -1
        if idx >= 0 and idx + 1 < len(keys):
            next_round = keys[idx + 1]
            db.execute(
                """
                INSERT OR IGNORE INTO registration_rounds (registration_id, round, status, updated_at)
                VALUES (?, ?, 'pending', ?)
                """,
                (registration_id, next_round, now),
            )
            flash(
                f"{reg['registration_number']} marked qualified in {round_key.replace('_', ' ').title()} and moved to next round.",
                "success",
            )
        else:
            flash(f"{reg['registration_number']} marked qualified in {round_key.replace('_', ' ').title()}.", "success")
    else:
        flash(f"{reg['registration_number']} marked {status.replace('_', ' ')} in {round_key.replace('_', ' ').title()}.", "success")

    db.commit()
    return redirect(url_for("admin_dashboard", round=round_key))


@app.route("/admin/settings/deadline", methods=["POST"])
@login_required(role="admin")
def admin_set_registration_deadline():
    deadline_raw = (request.form.get("registration_deadline") or "").strip()
    if not deadline_raw:
        delete_setting(REGISTRATION_DEADLINE_KEY)
        flash("Registration deadline cleared. Registrations are now open.", "success")
        return redirect(url_for("admin_dashboard"))

    try:
        deadline = datetime.strptime(deadline_raw, "%Y-%m-%dT%H:%M")
    except ValueError:
        flash("Invalid deadline format. Please use the datetime picker.", "error")
        return redirect(url_for("admin_dashboard"))

    set_setting(REGISTRATION_DEADLINE_KEY, deadline.isoformat(timespec="seconds"))
    flash(f"Registration deadline set to {deadline.strftime('%d %b %Y, %I:%M %p')}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/settings/results", methods=["POST"])
@login_required(role="admin")
def admin_set_results_announcement():
    announced = request.form.get("results_announced") == "true"
    title = (request.form.get("results_title") or "").strip()
    message = (request.form.get("results_message") or "").strip()

    set_setting(RESULTS_ANNOUNCED_KEY, "true" if announced else "false")
    set_setting(RESULTS_TITLE_KEY, title or "Hackathon Results")
    set_setting(RESULTS_MESSAGE_KEY, message)

    if announced:
        flash("Results announcement has been published on the public site.", "success")
    else:
        flash("Results announcement has been hidden from the public site.", "success")
    return redirect(url_for("admin_dashboard"))


def _registration_export_rows(db, filters):
    registrations = _query_registrations(db, filters)
    headers = [
        "Registration Number",
        "Team Type",
        "Track",
        "Problem Title",
        "Problem Description",
        "School Name",
        "Leader Name",
        "Leader Class",
        "Leader Contact",
        "Leader Email",
        "Team Members",
        "Registered At (UTC)",
    ] + [f"{level['short_label']} Status" for level in EVALUATION_LEVELS]
    rows = []
    for reg in registrations:
        members = db.execute(
            "SELECT member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
            (reg["id"],),
        ).fetchall()
        members_text = "; ".join(
            f"{m['member_name']} (Class {m['member_class']})" for m in members
        )
        round_statuses = []
        for level in EVALUATION_LEVELS:
            rr = db.execute(
                "SELECT status FROM registration_rounds WHERE registration_id = ? AND round = ?",
                (reg["id"], level["key"]),
            ).fetchone()
            round_statuses.append(rr["status"] if rr else "")
        rows.append(
            [
                reg["registration_number"],
                reg["team_type"],
                reg["track"],
                reg["problem_title"],
                reg["problem_description"],
                reg["school_name"],
                reg["leader_name"],
                reg["leader_class"],
                reg["leader_contact"] or "",
                reg["leader_email"] or "",
                members_text,
                reg["created_at"],
            ] + round_statuses
        )
    return headers, rows


@app.route("/admin/export/registrations.csv")
@login_required(role="admin")
def admin_export_registrations_csv():
    import csv
    from io import BytesIO, StringIO

    db = get_db()
    filters = _registration_filters(request.args)
    headers, rows = _registration_export_rows(db, filters)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    mem = BytesIO(output.getvalue().encode("utf-8-sig"))
    filename = f"registrations-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.csv"
    return send_file(
        mem,
        as_attachment=True,
        download_name=filename,
        mimetype="text/csv",
    )


@app.route("/admin/judges", methods=["GET", "POST"])
@login_required(role="admin")
def admin_judges():
    db = get_db()
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        errors = []
        if not name:
            errors.append("Judge name is required.")
        if not username:
            errors.append("Username is required.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if username:
            existing = db.execute(
                "SELECT id FROM users WHERE username = ?", (username,)
            ).fetchone()
            if existing:
                errors.append("That username is already taken.")
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            now = datetime.utcnow().isoformat(timespec="seconds")
            db.execute(
                "INSERT INTO users (username, password_hash, role, name, created_at) VALUES (?, ?, 'judge', ?, ?)",
                (username, generate_password_hash(password), name, now),
            )
            db.commit()
            session["new_judge_credentials"] = {
                "name": name,
                "username": username,
                "password": password,
            }
            flash(f"Judge '{name}' created successfully.", "success")
            return redirect(url_for("admin_judges"))

    judges = db.execute(
        "SELECT id, username, name, created_at FROM users WHERE role = 'judge' ORDER BY created_at DESC"
    ).fetchall()
    new_judge_credentials = session.pop("new_judge_credentials", None)
    reset_judge_credentials = session.pop("reset_judge_credentials", None)
    return render_template(
        "admin_judges.html",
        judges=judges,
        new_judge_credentials=new_judge_credentials,
        reset_judge_credentials=reset_judge_credentials,
    )


@app.route("/admin/judges/<int:judge_id>/reset-password", methods=["POST"])
@login_required(role="admin")
def admin_reset_judge_password(judge_id):
    db = get_db()
    judge = db.execute(
        "SELECT id, name, username FROM users WHERE id = ? AND role = 'judge'",
        (judge_id,),
    ).fetchone()
    if not judge:
        flash("Judge account not found.", "error")
        return redirect(url_for("admin_judges"))

    password = request.form.get("password") or ""
    if len(password) < 6:
        flash("Password must be at least 6 characters.", "error")
        return redirect(url_for("admin_judges"))

    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND role = 'judge'",
        (generate_password_hash(password), judge_id),
    )
    db.commit()
    session["reset_judge_credentials"] = {
        "name": judge["name"],
        "username": judge["username"],
        "password": password,
    }
    flash(f"Password reset for judge '{judge['name']}'.", "success")
    return redirect(url_for("admin_judges"))


@app.route("/admin/judges/<int:judge_id>/update", methods=["POST"])
@login_required(role="admin")
def admin_update_judge(judge_id):
    db = get_db()
    judge = db.execute(
        "SELECT id, name, username FROM users WHERE id = ? AND role = 'judge'",
        (judge_id,),
    ).fetchone()
    if not judge:
        flash("Judge account not found.", "error")
        return redirect(url_for("admin_judges"))

    name = (request.form.get("name") or "").strip()
    username = (request.form.get("username") or "").strip()
    errors = []
    if not name:
        errors.append("Judge name is required.")
    if not username:
        errors.append("Username is required.")
    elif db.execute(
        "SELECT id FROM users WHERE username = ? AND id != ?",
        (username, judge_id),
    ).fetchone():
        errors.append("That username is already taken.")

    if errors:
        for error in errors:
            flash(error, "error")
        return redirect(url_for("admin_judges"))

    db.execute(
        "UPDATE users SET name = ?, username = ? WHERE id = ? AND role = 'judge'",
        (name, username, judge_id),
    )
    db.commit()
    flash(f"Judge account '{username}' updated successfully.", "success")
    return redirect(url_for("admin_judges"))


@app.route("/admin/judges/<int:judge_id>/delete", methods=["POST"])
@login_required(role="admin")
def admin_delete_judge(judge_id):
    db = get_db()
    judge = db.execute(
        "SELECT id, name FROM users WHERE id = ? AND role = 'judge'",
        (judge_id,),
    ).fetchone()
    if not judge:
        flash("Judge account not found.", "error")
        return redirect(url_for("admin_judges"))

    evaluation_count = db.execute(
        "SELECT COUNT(*) FROM evaluations WHERE judge_id = ?",
        (judge_id,),
    ).fetchone()[0]
    for legacy_table in ("evaluations_legacy", "evaluations_legacy_previous"):
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (legacy_table,),
        ).fetchone():
            evaluation_count += db.execute(
                f"SELECT COUNT(*) FROM {legacy_table} WHERE judge_id = ?",
                (judge_id,),
            ).fetchone()[0]

    db.execute("DELETE FROM users WHERE id = ? AND role = 'judge'", (judge_id,))
    db.commit()
    flash(
        f"Judge '{judge['name']}' deleted. {evaluation_count} evaluation(s) were also deleted.",
        "success",
    )
    return redirect(url_for("admin_judges"))


@app.route("/judge")
@login_required(role="judge")
def judge_dashboard():
    db = get_db()
    judge_id = session["user"]["id"]
    selected_round = request.args.get("round", DEFAULT_EVALUATION_LEVEL)
    if selected_round not in EVALUATION_LEVEL_KEYS:
        selected_round = DEFAULT_EVALUATION_LEVEL

    rows = db.execute(
        """
        SELECT r.*, rr.status as round_status, rr.notes as round_notes,
               e.id as evaluation_id, e.total_score, e.updated_at as eval_updated_at
        FROM registrations r
        INNER JOIN registration_rounds rr ON rr.registration_id = r.id AND rr.round = ?
        LEFT JOIN evaluations e ON e.registration_id = r.id AND e.judge_id = ? AND e.round = ?
        WHERE rr.status != 'not_qualified'
        ORDER BY e.id IS NULL DESC, r.created_at ASC
        """,
        (selected_round, judge_id, selected_round),
    ).fetchall()
    members_by_reg = {}
    for r in rows:
        members_by_reg[r["id"]] = db.execute(
            "SELECT member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
            (r["id"],),
        ).fetchall()

    round_counts = {}
    for level in EVALUATION_LEVELS:
        count_row = db.execute(
            "SELECT COUNT(*) as cnt FROM registration_rounds WHERE round = ? AND status != 'not_qualified'",
            (level["key"],),
        ).fetchone()
        round_counts[level["key"]] = count_row["cnt"] if count_row else 0

    pending = sum(1 for r in rows if not r["evaluation_id"])
    completed = sum(1 for r in rows if r["evaluation_id"])
    selected_round_info = next(level for level in EVALUATION_LEVELS if level["key"] == selected_round)
    return render_template(
        "judge_dashboard.html",
        registrations=rows,
        members_by_reg=members_by_reg,
        pending=pending,
        completed=completed,
        evaluation_levels=EVALUATION_LEVELS,
        selected_round=selected_round,
        selected_round_info=selected_round_info,
        round_counts=round_counts,
    )


@app.route("/judge/evaluate/<int:registration_id>", methods=["GET", "POST"])
@app.route("/judge/evaluate/<int:registration_id>/<round_key>", methods=["GET", "POST"])
@login_required(role="judge")
def evaluate(registration_id, round_key=DEFAULT_EVALUATION_LEVEL):
    db = get_db()
    judge_id = session["user"]["id"]
    if round_key not in EVALUATION_LEVEL_KEYS:
        flash("Invalid evaluation round.", "error")
        return redirect(url_for("judge_dashboard"))

    registration = db.execute(
        "SELECT * FROM registrations WHERE id = ?", (registration_id,)
    ).fetchone()
    if not registration:
        flash("Registration not found.", "error")
        return redirect(url_for("judge_dashboard"))

    members = db.execute(
        "SELECT member_name, member_class FROM team_members WHERE registration_id = ? ORDER BY id",
        (registration_id,),
    ).fetchall()
    existing = db.execute(
        "SELECT * FROM evaluations WHERE registration_id = ? AND judge_id = ? AND round = ?",
        (registration_id, judge_id, round_key),
    ).fetchone()
    round_info = next(level for level in EVALUATION_LEVELS if level["key"] == round_key)

    if request.method == "POST":
        scores = {}
        errors = []
        for p in JUDGING_PARAMETERS:
            raw = (request.form.get(p["key"]) or "").strip()
            try:
                val = int(raw)
            except ValueError:
                errors.append(f"{p['label']}: please enter a number between {MIN_SCORE} and {p['weight']}.")
                continue
            if val < MIN_SCORE or val > p["weight"]:
                errors.append(f"{p['label']}: score must be between {MIN_SCORE} and {p['weight']}.")
            scores[p["key"]] = val
        comments = (request.form.get("comments") or "").strip()

        if errors:
            for e in errors:
                flash(e, "error")
        else:
            total = sum(scores[p["key"]] for p in JUDGING_PARAMETERS)
            now = datetime.utcnow().isoformat(timespec="seconds")
            if existing:
                db.execute(
                    """
                    UPDATE evaluations SET
                        problem_understanding = ?, creativity = ?, solution_usefulness = ?,
                        technology_use = ?, teamwork = ?, project_explanation = ?,
                        comments = ?, total_score = ?, scoring_version = 2, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        scores["problem_understanding"],
                        scores["creativity"],
                        scores["solution_usefulness"],
                        scores["technology_use"],
                        scores["teamwork"],
                        scores["project_explanation"],
                        comments or None,
                        total,
                        now,
                        existing["id"],
                    ),
                )
                flash(f"Evaluation updated for {round_info['short_label']}.", "success")
            else:
                db.execute(
                    """
                    INSERT INTO evaluations
                    (registration_id, judge_id, round, problem_understanding, creativity,
                     solution_usefulness, technology_use, teamwork, project_explanation,
                     comments, total_score, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        registration_id,
                        judge_id,
                        round_key,
                        scores["problem_understanding"],
                        scores["creativity"],
                        scores["solution_usefulness"],
                        scores["technology_use"],
                        scores["teamwork"],
                        scores["project_explanation"],
                        comments or None,
                        total,
                        now,
                        now,
                    ),
                )
                flash(f"Evaluation submitted for {round_info['short_label']}.", "success")
            db.commit()
            return redirect(url_for("judge_dashboard", round=round_key))

    return render_template(
        "evaluate.html",
        registration=registration,
        members=members,
        existing=existing,
        min_score=MIN_SCORE,
        round_key=round_key,
        round_info=round_info,
        evaluation_levels=EVALUATION_LEVELS,
    )


if __name__ == "__main__":
    with app.app_context():
        init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=True, host="0.0.0.0", port=port)

