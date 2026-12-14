from datetime import datetime

from flask import flash, redirect, render_template, request, session, url_for

from ..application import app
from ..auth import login_required
from ..config import (
    DEFAULT_EVALUATION_LEVEL,
    EVALUATION_LEVELS,
    EVALUATION_LEVEL_KEYS,
    JUDGING_PARAMETERS,
    MIN_SCORE,
)
from ..database import get_db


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
            "SELECT member_name, member_class, member_gender "
            "FROM team_members WHERE registration_id = ? ORDER BY id",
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

    round_entry = db.execute(
        """
        SELECT status FROM registration_rounds
        WHERE registration_id = ? AND round = ?
        """,
        (registration_id, round_key),
    ).fetchone()
    if not round_entry or round_entry["status"] == "not_qualified":
        flash("This team is not available in the selected evaluation round.", "error")
        return redirect(url_for("judge_dashboard", round=round_key))

    members = db.execute(
        "SELECT member_name, member_class, member_gender "
        "FROM team_members WHERE registration_id = ? ORDER BY id",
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
                        problem_understanding = ?, creativity = ?, solution_and_technology = ?,
                        teamwork_and_presentation = ?,
                        comments = ?, total_score = ?, scoring_version = 4, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        scores["problem_understanding"],
                        scores["creativity"],
                        scores["solution_and_technology"],
                        scores["teamwork_and_presentation"],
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
                     solution_and_technology, teamwork_and_presentation,
                     comments, total_score, scoring_version, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        registration_id,
                        judge_id,
                        round_key,
                        scores["problem_understanding"],
                        scores["creativity"],
                        scores["solution_and_technology"],
                        scores["teamwork_and_presentation"],
                        comments or None,
                        total,
                        4,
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
