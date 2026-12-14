from datetime import datetime

from flask import flash, redirect, render_template, request, send_file, url_for
from werkzeug.security import generate_password_hash

from ..application import app
from ..auth import login_required
from ..config import (
    DEFAULT_EVALUATION_LEVEL,
    EVALUATION_LEVELS,
    EVALUATION_LEVEL_KEYS,
    MIN_JUDGE_PASSWORD_LENGTH,
    REGISTRATION_DEADLINE_KEY,
    RESULTS_ANNOUNCED_KEY,
    RESULTS_MESSAGE_KEY,
    RESULTS_TITLE_KEY,
    TRACKS,
    get_category_for_class,
)
from ..database import (
    delete_setting,
    get_db,
    set_setting,
)


def _registration_filters(args):
    reg_round = (args.get("reg_round") or "all").strip()
    if reg_round != "all" and reg_round not in EVALUATION_LEVEL_KEYS:
        reg_round = "all"
    track = (args.get("track") or "all").strip()
    valid_tracks = {t["name"] for t in TRACKS}
    if track != "all" and track not in valid_tracks:
        track = "all"
    q = (args.get("q") or "").strip()
    return {"reg_round": reg_round, "track": track, "q": q}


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
    if filters["q"]:
        like = f"%{filters['q']}%"
        where.append("(r.registration_number LIKE ? OR r.school_name LIKE ? OR r.leader_name LIKE ? OR r.problem_title LIKE ?)")
        params.extend([like, like, like, like])
    sql = base
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.created_at DESC, r.id DESC"
    return db.execute(sql, params).fetchall()


def _round_results(db, round_key):
    return db.execute(
        """
        SELECT r.id, r.registration_number, r.team_type, r.track, r.problem_title,
               r.school_name, r.leader_name,
               rr.status as round_status,
               COUNT(e.id) as eval_count,
               ROUND(AVG(e.total_score), 1) as avg_total,
               ROUND(AVG(e.problem_understanding), 2) as avg_problem_understanding,
               ROUND(AVG(e.creativity), 2) as avg_creativity,
               ROUND(AVG(e.solution_and_technology), 2) as avg_solution_and_technology,
               ROUND(AVG(e.teamwork_and_presentation), 2) as avg_teamwork_and_presentation
        FROM registrations r
        INNER JOIN registration_rounds rr ON rr.registration_id = r.id AND rr.round = ?
        LEFT JOIN evaluations e ON e.registration_id = r.id AND e.round = ?
        GROUP BY r.id, rr.status
        ORDER BY avg_total IS NULL, avg_total DESC, r.created_at ASC
        """,
        (round_key, round_key),
    ).fetchall()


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
        "SELECT id, member_name, member_class, member_gender "
        "FROM team_members WHERE registration_id = ? ORDER BY id",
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
    category = get_category_for_class(leader_class)
    leader_gender = (request.form.get("leader_gender") or "").strip()
    school_name = (request.form.get("school_name") or "").strip()
    leader_contact = (request.form.get("leader_contact") or "").strip()
    leader_email = (request.form.get("leader_email") or "").strip()
    if (
        not leader_name
        or not leader_class
        or category is None
        or leader_gender not in {"Boy", "Girl"}
        or not school_name
        or not leader_contact
        or not leader_email
    ):
        flash("Leader name, class, gender, school, contact number, and email are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        """
        UPDATE registrations
        SET leader_name = ?, leader_class = ?, category = ?, leader_gender = ?, school_name = ?, leader_contact = ?, leader_email = ?
        WHERE id = ?
        """,
        (
            leader_name,
            leader_class,
            category,
            leader_gender,
            school_name,
            leader_contact,
            leader_email,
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

    member_count = db.execute(
        "SELECT COUNT(*) FROM team_members WHERE registration_id = ?",
        (registration_id,),
    ).fetchone()[0]
    if member_count >= 3:
        flash("A group can have at most 4 students in total.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    member_name = (request.form.get("member_name") or "").strip()
    member_class = (request.form.get("member_class") or "").strip()
    member_gender = (request.form.get("member_gender") or "").strip()
    if not member_name or not member_class or member_gender not in {"Boy", "Girl"}:
        flash("Member name, class, and gender are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        "INSERT INTO team_members "
        "(registration_id, member_name, member_class, member_gender) "
        "VALUES (?, ?, ?, ?)",
        (registration_id, member_name, member_class, member_gender),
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
    member_gender = (request.form.get("member_gender") or "").strip()
    if not member_name or not member_class or member_gender not in {"Boy", "Girl"}:
        flash("Member name, class, and gender are required.", "error")
        return redirect(url_for("admin_manage_team", registration_id=registration_id))

    db.execute(
        "UPDATE team_members "
        "SET member_name = ?, member_class = ?, member_gender = ? "
        "WHERE id = ? AND registration_id = ?",
        (member_name, member_class, member_gender, member_id, registration_id),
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
    if member_count <= 1:
        flash("A group must include at least 2 students in total.", "error")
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
    reg_filters = _registration_filters(request.args)
    reg_round = reg_filters["reg_round"]
    registrations = _query_registrations(db, reg_filters, include_round_status=True)
    members_by_reg = {}
    for r in registrations:
        members_by_reg[r["id"]] = db.execute(
            "SELECT member_name, member_class, member_gender "
            "FROM team_members WHERE registration_id = ? ORDER BY id",
            (r["id"],),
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
            SUM(CASE WHEN team_type = 'group' THEN 1 ELSE 0 END) as group_count
        FROM registrations
        """
    ).fetchone()
    stats = {
        "total_registrations": all_reg_stats["total_registrations"] or 0,
        "group": all_reg_stats["group_count"] or 0,
        "evaluated": db.execute(
            "SELECT COUNT(DISTINCT registration_id) FROM evaluations"
        ).fetchone()[0],
        "judges": len(judges),
    }
    track_count_rows = db.execute(
        """
        SELECT r.track,
               COUNT(DISTINCT r.id) as registrations,
               COUNT(DISTINCT e.registration_id) as evaluated,
               COUNT(DISTINCT CASE WHEN rr.status = 'qualified' THEN r.id END) as qualified
        FROM registrations r
        LEFT JOIN registration_rounds rr ON rr.registration_id = r.id
        LEFT JOIN evaluations e ON e.registration_id = r.id AND e.round = rr.round
        GROUP BY r.track
        """,
    ).fetchall()
    track_counts = {
        row["track"]: {
            "registrations": row["registrations"],
            "evaluated": row["evaluated"],
            "qualified": row["qualified"],
        }
        for row in track_count_rows
    }
    selected_reg_round_info = next((level for level in EVALUATION_LEVELS if level["key"] == reg_round), None)
    return render_template(
        "admin_dashboard.html",
        registrations=registrations,
        members_by_reg=members_by_reg,
        judges=judges,
        stats=stats,
        track_counts=track_counts,
        evaluation_levels=EVALUATION_LEVELS,
        round_counts=round_counts,
        reg_round=reg_round,
        selected_reg_round_info=selected_reg_round_info,
        reg_filters=reg_filters,
        tracks=TRACKS,
    )


@app.route("/admin/evaluations/<round_key>")
@login_required(role="admin")
def admin_evaluations(round_key):
    if round_key not in EVALUATION_LEVEL_KEYS:
        flash("Invalid evaluation round.", "error")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    selected_round = round_key
    selected_round_info = next(
        level for level in EVALUATION_LEVELS if level["key"] == round_key
    )
    return render_template(
        "admin_evaluations.html",
        results=_round_results(db, round_key),
        evaluation_levels=EVALUATION_LEVELS,
        selected_round=selected_round,
        selected_round_info=selected_round_info,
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
        return redirect(url_for("admin_evaluations", round_key=round_key))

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
            "SELECT member_name, member_class, member_gender "
            "FROM team_members WHERE registration_id = ? ORDER BY id",
            (reg["id"],),
        ).fetchall()
        members_text = "; ".join(
            f"{m['member_name']} (Class {m['member_class']}, Gender: {m['member_gender'] or 'Not set'})"
            for m in members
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
        if len(password) < MIN_JUDGE_PASSWORD_LENGTH:
            errors.append(
                f"Password must be at least {MIN_JUDGE_PASSWORD_LENGTH} characters."
            )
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
            flash(f"Judge '{name}' created successfully. Share the password securely with the judge.", "success")
            return redirect(url_for("admin_judges"))

    judges = db.execute(
        "SELECT id, username, name, created_at FROM users WHERE role = 'judge' ORDER BY created_at DESC"
    ).fetchall()
    return render_template(
        "admin_judges.html",
        judges=judges,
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
    if len(password) < MIN_JUDGE_PASSWORD_LENGTH:
        flash(
            f"Password must be at least {MIN_JUDGE_PASSWORD_LENGTH} characters.",
            "error",
        )
        return redirect(url_for("admin_judges"))

    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND role = 'judge'",
        (generate_password_hash(password), judge_id),
    )
    db.commit()
    flash(f"Password reset for judge '{judge['name']}'. Share the password securely with the judge.", "success")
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
