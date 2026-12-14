from datetime import datetime

from flask import abort, flash, redirect, render_template, request, session, url_for

from ..application import app
from ..auth import authenticate, login_required, sign_in
from ..config import (
    DEFAULT_EVALUATION_LEVEL,
    DISTRICT_NAMES,
    EVALUATION_LEVELS,
    SCHOOL_OPTIONS,
    TRACKS,
    get_category_for_class,
)
from ..database import (
    generate_registration_number,
    get_db,
    is_registration_open,
)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/favicon.ico")
def favicon():
    return redirect(url_for("static", filename="images/nirmaan-logo.png"))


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
            "SELECT id, registration_number FROM registrations WHERE registration_number = ?",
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
    if request.method == "POST":
        if not registration_open:
            flash("Registration deadline has passed. New registrations are closed.", "error")
            return render_template("register.html", form=request.form)
        team_type = "group"
        project_type = (request.form.get("project_type") or "").strip()
        track = (request.form.get("track") or "").strip()
        problem_title = (request.form.get("problem_title") or "").strip()
        problem_description = (request.form.get("problem_description") or "").strip()
        district_name = (request.form.get("district_name") or "").strip()
        state_name = (request.form.get("state_name") or "").strip()
        school_name = (request.form.get("school_name") or "").strip()
        leader_name = (request.form.get("leader_name") or "").strip()
        leader_class = (request.form.get("leader_class") or "").strip()
        category = get_category_for_class(leader_class)
        leader_gender = (request.form.get("leader_gender") or "").strip()
        leader_contact = (request.form.get("leader_contact") or "").strip()
        leader_email = (request.form.get("leader_email") or "").strip()

        errors = []
        if project_type not in {"Ideathon", "Buildathon"}:
            errors.append("Please select a valid project type.")
        valid_track_names = {t["name"] for t in TRACKS}
        if track not in valid_track_names:
            errors.append("Please select a valid track.")
        if not problem_title:
            errors.append("Problem/solution title is required.")
        if not problem_description:
            errors.append("Problem description is required.")
        if not district_name or district_name not in DISTRICT_NAMES:
            errors.append("Please select a valid district.")
        if not state_name or state_name not in SCHOOL_OPTIONS.get(district_name, {}):
            errors.append("Please select a valid state.")
        if not school_name:
            errors.append("School name is required.")
        elif school_name not in SCHOOL_OPTIONS.get(district_name, {}).get(state_name, []):
            errors.append("Please select a valid school.")
        if not leader_name:
            errors.append("Leader/student name is required.")
        if not leader_class:
            errors.append("Leader/student class is required.")
        elif category is None:
            errors.append("Class/grade must be from 6 to 9.")
        if leader_gender not in {"Boy", "Girl"}:
            errors.append("Please select a valid gender.")
        if not leader_contact:
            errors.append("Contact number is required.")
        if not leader_email:
            errors.append("Email is required.")

        members = []
        member_indices = set()
        for key in request.form.keys():
            if key.startswith("member_") and key.endswith("_name"):
                middle = key[len("member_") : -len("_name")]
                if middle.isdigit():
                    member_indices.add(int(middle))
        for i in sorted(member_indices):
            name = (request.form.get(f"member_{i}_name") or "").strip()
            cls = (request.form.get(f"member_{i}_class") or "").strip()
            gender = (request.form.get(f"member_{i}_gender") or "").strip()
            if name or cls or gender:
                if not name or not cls or gender not in {"Boy", "Girl"}:
                    errors.append(
                        f"Member {i}: please provide name, class, and gender, or leave all three blank."
                    )
                else:
                    members.append((name, cls, gender))
        if len(members) < 1:
            errors.append("A group must include at least 2 students in total.")
        elif len(members) > 3:
            errors.append("A group can include at most 4 students in total.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "register.html",
                form=request.form,
            )

        db = get_db()
        with db:
            reg_no = generate_registration_number()
            now = datetime.utcnow().isoformat(timespec="seconds")
            cur = db.execute(
                """
                INSERT INTO registrations
                (registration_number, team_type, project_type, track, problem_title, problem_description,
                 school_name, leader_name, leader_class, category, leader_gender, leader_contact, leader_email, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reg_no,
                    team_type,
                    project_type,
                    track,
                    problem_title,
                    problem_description,
                    school_name,
                    leader_name,
                    leader_class,
                    category,
                    leader_gender,
                    leader_contact,
                    leader_email,
                    now,
                ),
            )
            reg_id = cur.lastrowid
            for m_name, m_class, m_gender in members:
                db.execute(
                    "INSERT INTO team_members "
                    "(registration_id, member_name, member_class, member_gender) "
                    "VALUES (?, ?, ?, ?)",
                    (reg_id, m_name, m_class, m_gender),
                )
            db.execute(
                "INSERT OR IGNORE INTO registration_rounds (registration_id, round, status, updated_at) VALUES (?, ?, 'pending', ?)",
                (reg_id, DEFAULT_EVALUATION_LEVEL, now),
            )
        session["registration_number"] = reg_no
        return redirect(url_for("registration_confirmation"))

    return render_template("register.html", form={})


@app.route("/register/confirmation")
def registration_confirmation():
    reg_no = session.get("registration_number")
    if not reg_no:
        abort(404)
    return render_template(
        "register_success.html", registration_number=reg_no, registration=None
    )


@app.route("/register/success/<reg_no>")
@login_required(role="admin")
def register_success(reg_no):
    db = get_db()
    reg = db.execute(
        "SELECT * FROM registrations WHERE registration_number = ?", (reg_no,)
    ).fetchone()
    if not reg:
        flash("Registration not found.", "error")
        return redirect(url_for("index"))
    members = db.execute(
        "SELECT member_name, member_class, member_gender "
        "FROM team_members WHERE registration_id = ? ORDER BY id",
        (reg["id"],),
    ).fetchall()
    return render_template(
        "register_success.html",
        registration_number=reg_no,
        registration=reg,
        members=members,
    )


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = authenticate(username, password, "admin")
        if user:
            sign_in(user)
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
            sign_in(user)
            flash(f"Welcome, {user['name']}.", "success")
            return redirect(url_for("judge_dashboard"))
        flash("Invalid judge credentials.", "error")
    return render_template("login.html", role="judge")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))
