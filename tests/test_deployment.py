import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix

BOOTSTRAP_DIRECTORY = tempfile.TemporaryDirectory()
TEST_SECRET = secrets.token_hex(32)
TEST_PASSWORD = secrets.token_urlsafe(24)
JUDGE_PASSWORD = secrets.token_urlsafe(24)

with patch.dict(os.environ, {
    "SECRET_KEY": TEST_SECRET,
    "ADMIN_PASSWORD": TEST_PASSWORD,
    "DATABASE_PATH": str(Path(BOOTSTRAP_DIRECTORY.name) / "bootstrap.db"),
    "SESSION_COOKIE_SECURE": "false",
    "TRUST_PROXY": "false",
}):
    from hackathon.application import app
    from hackathon.config import JUDGING_PARAMETERS, SCHOOL_OPTIONS, TRACKS
    from hackathon.database import get_db, init_db


def tearDownModule():
    BOOTSTRAP_DIRECTORY.cleanup()


class FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = {"method": attrs.get("method", "get").lower(), "csrf": False}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None:
            if attrs.get("name") == "csrf_token" and attrs.get("value"):
                self.current["csrf"] = True

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        original_config = dict(app.config)
        self.addCleanup(app.config.update, original_config)
        app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.directory.name) / "hackathon.db"),
            ADMIN_PASSWORD=TEST_PASSWORD,
            SECRET_KEY=TEST_SECRET,
            SESSION_COOKIE_SECURE=False,
        )
        with app.app_context():
            init_db()
        self.client = app.test_client()

    def rows(self, sql, params=()):
        with app.app_context():
            return get_db().execute(sql, params).fetchall()

    def execute(self, sql, params=()):
        with app.app_context():
            db = get_db()
            db.execute(sql, params)
            db.commit()

    def post(self, path, data=None, client=None):
        client = client or self.client
        page = client.get("/")
        token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
        return client.post(path, data={**(data or {}), "csrf_token": token})

    def login(self, client=None, role="admin", password=TEST_PASSWORD):
        username = "admin" if role == "admin" else "panel"
        response = self.post(
            f"/{role}/login",
            {"username": username, "password": password},
            client=client,
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith(f"/{role}"))

    def register(self, client=None):
        district = next(iter(SCHOOL_OPTIONS))
        state = next(iter(SCHOOL_OPTIONS[district]))
        return self.post("/register", {
            "team_type": "group",
            "project_type": "Buildathon",
            "track": TRACKS[0]["name"],
            "problem_title": "Private project title",
            "problem_description": "Private project description",
            "district_name": district,
            "state_name": state,
            "school_name": SCHOOL_OPTIONS[district][state][0],
            "leader_name": "Private leader",
            "leader_class": "8",
            "leader_gender": "Boy",
            "leader_contact": "private-contact",
            "leader_email": "private@example.invalid",
            "member_2_name": "Private member",
            "member_2_class": "8",
            "member_2_gender": "Girl",
        }, client=client)

    def create_judge(self):
        self.login()
        response = self.post("/admin/judges", {
            "name": "Panel judge",
            "username": "panel",
            "password": JUDGE_PASSWORD,
        })
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as saved:
            self.assertNotIn(JUDGE_PASSWORD, str(dict(saved)))
        return self.rows("SELECT id FROM users WHERE username = 'panel'")[0]["id"]

    def subprocess_env(self):
        return {
            **os.environ,
            "SECRET_KEY": TEST_SECRET,
            "ADMIN_PASSWORD": TEST_PASSWORD,
            "DATABASE_PATH": app.config["DATABASE"],
            "SESSION_COOKIE_SECURE": "false",
            "TRUST_PROXY": "false",
        }

    def test_startup_rejects_missing_or_short_secrets(self):
        for key, value in (
            ("SECRET_KEY", None),
            ("SECRET_KEY", "short"),
            ("ADMIN_PASSWORD", None),
            ("ADMIN_PASSWORD", "admin123"),
        ):
            with self.subTest(key=key, missing=value is None):
                env = self.subprocess_env()
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
                result = subprocess.run(
                    [sys.executable, "-c", "import app"],
                    env=env, capture_output=True, text=True, timeout=30,
                    cwd=Path(__file__).resolve().parents[1],
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"{key} must contain at least", result.stderr)

    def test_startup_replaces_legacy_passwords_without_losing_evaluations(self):
        self.register()
        self.execute(
            "UPDATE users SET password_hash = ? WHERE username = 'admin'",
            (generate_password_hash("admin123"),),
        )
        self.execute(
            "INSERT INTO users (username, password_hash, role, name, created_at) "
            "VALUES ('judge', ?, 'judge', 'Demo Judge', '2026-01-01')",
            (generate_password_hash("judge123"),),
        )
        self.execute("DROP TABLE evaluations")
        self.execute(
            """
            CREATE TABLE evaluations (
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
                UNIQUE(registration_id, judge_id, round)
            )
            """
        )
        self.execute(
            "INSERT INTO evaluations (registration_id, judge_id, round, "
            "problem_understanding, creativity, solution_usefulness, technology_use, "
            "teamwork, project_explanation, total_score, created_at, updated_at) "
            "VALUES (1, 2, 'school', 25, 20, 20, 15, 10, 10, 100, '2026-01-01', '2026-01-01')"
        )
        with self.assertLogs(app.logger, level="WARNING"), app.app_context():
            init_db()
        users = self.rows("SELECT * FROM users ORDER BY id")
        self.assertTrue(check_password_hash(users[0]["password_hash"], TEST_PASSWORD))
        self.assertFalse(check_password_hash(users[0]["password_hash"], "admin123"))
        self.assertFalse(check_password_hash(users[1]["password_hash"], "judge123"))
        self.assertEqual(self.rows("SELECT total_score FROM evaluations")[0][0], 100)

    def test_requests_do_not_run_schema_initialization_or_seed_demo_judges(self):
        with patch("hackathon.application.init_db", side_effect=AssertionError("request init")):
            for path in ("/", "/healthz", "/register", "/admin/login", "/static/style.css"):
                with self.client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rows("SELECT username FROM users WHERE role = 'judge'"), [])
        self.assertEqual(self.client.get("/healthz").json, {"status": "ok"})

    def test_public_pages_use_nirmaan_national_school_hackathon_title(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"<h1>Nirmaan National School Hackathon</h1>", response.data)
        self.assertIn(
            b"<title>Nirmaan National School Hackathon - Home</title>",
            response.data,
        )
        self.assertNotIn(b"Hackathon for School Students", response.data)

    def test_admin_settings_save_clear_and_publish(self):
        self.login()
        response = self.post("/admin/settings/deadline", {
            "registration_deadline": "2099-12-01T10:00",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"2099", self.client.get("/").data)
        self.post("/admin/settings/deadline", {"registration_deadline": "2000-01-01T10:00"})
        self.assertIn(b"Registrations are closed", self.register().data)
        self.assertEqual(self.rows("SELECT * FROM registrations"), [])
        response = self.post("/admin/settings/deadline", {"registration_deadline": ""})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.rows("SELECT * FROM settings WHERE key = 'registration_deadline'"), [])
        response = self.post("/admin/settings/results", {
            "results_announced": "true",
            "results_title": "Final results",
            "results_message": "Results have been published.",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"Results have been published.", self.client.get("/").data)

    def test_admin_dashboard_hides_theme_chart_and_solo_stat(self):
        self.login()
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(b"theme-registration-chart", dashboard.data)
        self.assertNotIn(b"theme-chart-track", dashboard.data)
        self.assertNotIn(b">Solo</div>", dashboard.data)
        self.assertIn(b"Total registrations", dashboard.data)
        self.assertIn(b"Group", dashboard.data)
        self.assertIn(b'aria-label="Admin panel navigation"', dashboard.data)
        self.assertIn(b">Manage Judges</a>", dashboard.data)
        self.assertIn(b">Public Site</a>", dashboard.data)
        self.assertNotIn(b'class="hero"', dashboard.data)

    def test_admin_dashboard_separates_registration_and_evaluation_views(self):
        self.login()
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Evaluation Tracking", dashboard.data)
        self.assertIn(b"All Registrations", dashboard.data)
        self.assertNotIn(b"Evaluation Results", dashboard.data)

        for level in ("school", "online_screening", "regional_finals", "national_finals"):
            with self.subTest(level=level):
                response = self.client.get(f"/admin/evaluations/{level}")
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Evaluation tracking", response.data)
                self.assertIn(b"compact-evaluations", response.data)
                self.assertIn(b"No teams are currently in this round.", response.data)

        self.assertEqual(self.client.get("/admin/evaluations/invalid").status_code, 302)

    def test_judge_panel_has_round_navigation_without_hero(self):
        self.create_judge()
        judge = app.test_client()
        self.login(judge, role="judge", password=JUDGE_PASSWORD)
        dashboard = judge.get("/judge")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'aria-label="Judge panel navigation"', dashboard.data)
        self.assertIn(b">Dashboard</a>", dashboard.data)
        self.assertIn(b">School Round</a>", dashboard.data)
        self.assertIn(b">Online Screening</a>", dashboard.data)
        self.assertNotIn(b'class="hero"', dashboard.data)

    def test_concurrent_registrations_have_unique_numbers_and_complete_teams(self):
        count = 8
        barrier = threading.Barrier(count)

        def submit(_):
            client = app.test_client()
            client.get("/")
            barrier.wait(timeout=15)
            response = self.register(client)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith("/register/confirmation"))

        with ThreadPoolExecutor(max_workers=count) as executor:
            list(executor.map(submit, range(count)))
        registrations = self.rows("SELECT registration_number FROM registrations")
        self.assertEqual(len({row[0] for row in registrations}), count)
        self.assertEqual(len(self.rows("SELECT * FROM team_members")), count)
        self.assertEqual(len(self.rows("SELECT * FROM registration_rounds")), count)

    def test_registration_requires_boy_or_girl_for_every_team_member(self):
        district = next(iter(SCHOOL_OPTIONS))
        state = next(iter(SCHOOL_OPTIONS[district]))
        data = {
            "team_type": "group",
            "project_type": "Buildathon",
            "track": TRACKS[0]["name"],
            "problem_title": "Gender test",
            "problem_description": "Gender test description",
            "district_name": district,
            "state_name": state,
            "school_name": SCHOOL_OPTIONS[district][state][0],
            "leader_name": "Leader",
            "leader_class": "8",
            "leader_gender": "Boy",
            "leader_contact": "leader-contact",
            "leader_email": "leader@example.invalid",
            "member_2_name": "Member",
            "member_2_class": "8",
        }

        response = self.post("/register", data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"please provide name, class, and gender", response.data)
        self.assertEqual(self.rows("SELECT * FROM registrations"), [])

        data["member_2_gender"] = "Girl"
        response = self.post("/register", data)
        self.assertEqual(response.status_code, 302)
        member = self.rows(
            "SELECT member_name, member_class, member_gender FROM team_members"
        )[0]
        self.assertEqual(tuple(member), ("Member", "8", "Girl"))

    def test_registration_rejects_invalid_choices_and_out_of_range_class(self):
        district = next(iter(SCHOOL_OPTIONS))
        state = next(iter(SCHOOL_OPTIONS[district]))
        data = {
            "project_type": "Invalid",
            "track": "Invalid",
            "problem_title": "Invalid form",
            "problem_description": "Invalid form description",
            "district_name": district,
            "state_name": state,
            "school_name": SCHOOL_OPTIONS[district][state][0],
            "leader_name": "Leader",
            "leader_class": "5",
            "leader_gender": "Other",
            "leader_contact": "contact",
            "leader_email": "leader@example.invalid",
            "member_2_name": "Member",
            "member_2_class": "8",
            "member_2_gender": "Girl",
        }

        response = self.post("/register", data)
        self.assertEqual(response.status_code, 200)
        for message in (
            b"valid project type",
            b"valid track",
            b"Class/grade must be from 6 to 9",
            b"valid gender",
        ):
            self.assertIn(message, response.data)
        self.assertEqual(self.rows("SELECT * FROM registrations"), [])

        data.update({
            "project_type": "Buildathon",
            "track": TRACKS[0]["name"],
            "leader_class": "8",
            "leader_gender": "Boy",
            "district_name": "Invalid",
            "state_name": "Invalid",
            "school_name": "Invalid",
        })
        response = self.post("/register", data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid district", response.data)
        self.assertIn(b"valid state", response.data)
        self.assertIn(b"valid school", response.data)
        self.assertEqual(self.rows("SELECT * FROM registrations"), [])

    def test_admin_team_management_updates_and_enforces_group_limits(self):
        self.register()
        self.login()

        response = self.post("/admin/registrations/1/team/leader", {
            "leader_name": "Updated Leader",
            "leader_class": "9",
            "leader_gender": "Girl",
            "school_name": "Updated School",
            "leader_contact": "updated-contact",
            "leader_email": "updated@example.invalid",
        })
        self.assertEqual(response.status_code, 302)
        leader = self.rows(
            "SELECT leader_name, leader_class, category, leader_gender, school_name "
            "FROM registrations"
        )[0]
        self.assertEqual(tuple(leader), ("Updated Leader", "9", "Senior", "Girl", "Updated School"))

        for index, gender in ((1, "Boy"), (2, "Girl")):
            response = self.post("/admin/registrations/1/team/members", {
                "member_name": f"Member {index}",
                "member_class": "7",
                "member_gender": gender,
            })
            self.assertEqual(response.status_code, 302)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM team_members")[0][0], 3)

        response = self.post("/admin/registrations/1/team/members", {
            "member_name": "Overflow",
            "member_class": "7",
            "member_gender": "Girl",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM team_members")[0][0], 3)

        member_id = self.rows(
            "SELECT id FROM team_members WHERE member_name = 'Member 1'"
        )[0][0]
        response = self.post(
            f"/admin/registrations/1/team/members/{member_id}/update",
            {
                "member_name": "Updated Member",
                "member_class": "6",
                "member_gender": "Girl",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            tuple(self.rows(
                "SELECT member_name, member_class, member_gender "
                "FROM team_members WHERE id = ?",
                (member_id,),
            )[0]),
            ("Updated Member", "6", "Girl"),
        )

        response = self.post(
            f"/admin/registrations/1/team/members/{member_id}/delete"
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM team_members")[0][0], 2)

    def test_round_progression_and_invalid_status_updates(self):
        self.register()
        self.login()

        response = self.post("/admin/registrations/1/round-status", {
            "round": "school",
            "status": "qualified",
        })
        self.assertEqual(response.status_code, 302)
        statuses = {
            row["round"]: row["status"]
            for row in self.rows(
                "SELECT round, status FROM registration_rounds WHERE registration_id = 1"
            )
        }
        self.assertEqual(statuses, {"school": "qualified", "online_screening": "pending"})

        response = self.post("/admin/registrations/1/round-status", {
            "round": "school",
            "status": "invalid",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.rows(
                "SELECT status FROM registration_rounds "
                "WHERE registration_id = 1 AND round = 'school'"
            )[0][0],
            "qualified",
        )

        response = self.post("/admin/registrations/1/round-status", {
            "round": "invalid",
            "status": "pending",
        })
        self.assertEqual(response.status_code, 302)

    def test_admin_judge_update_delete_and_registration_export(self):
        self.register()
        self.login()
        judge_id = self.create_judge()

        response = self.post(f"/admin/judges/{judge_id}/update", {
            "name": "Updated Judge",
            "username": "updated-panel",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            tuple(self.rows(
                "SELECT name, username FROM users WHERE id = ?", (judge_id,)
            )[0]),
            ("Updated Judge", "updated-panel"),
        )

        response = self.client.get("/admin/export/registrations.csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["Content-Type"],
            "text/csv; charset=utf-8",
        )
        csv_text = response.data.decode("utf-8-sig")
        self.assertIn("Registration Number", csv_text)
        self.assertIn("Private project title", csv_text)
        self.assertIn("Private member (Class 8, Gender: Girl)", csv_text)
        self.assertIn("School Round Status", csv_text)

        response = self.post(f"/admin/judges/{judge_id}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.rows("SELECT * FROM users WHERE id = ?", (judge_id,)),
            [],
        )

    def test_registration_failure_rolls_back_whole_team(self):
        self.execute(
            "CREATE TRIGGER reject_member BEFORE INSERT ON team_members "
            "BEGIN SELECT RAISE(ABORT, 'test rejection'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.register()
        self.assertEqual(self.rows("SELECT * FROM registrations"), [])
        self.assertEqual(self.rows("SELECT * FROM registration_rounds"), [])

    def test_confirmation_and_tracking_do_not_disclose_student_details(self):
        response = self.register()
        self.assertEqual(response.status_code, 302)
        reg_no = self.rows("SELECT registration_number FROM registrations")[0][0]
        confirmation = self.client.get(response.location)
        tracking = self.client.get("/track", query_string={"registration_number": reg_no})
        for page in (confirmation, tracking):
            self.assertEqual(page.status_code, 200)
            self.assertIn(reg_no.encode(), page.data)
            for private_value in (
                b"Private leader", b"Private member", b"Private school",
                b"Private project", b"private-contact", b"private@example.invalid",
            ):
                self.assertNotIn(private_value, page.data)
            self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(app.test_client().get("/register/confirmation").status_code, 404)
        receipt_path = f"/register/success/{reg_no}"
        self.assertEqual(self.client.get(receipt_path).status_code, 302)
        self.create_judge()
        judge_client = app.test_client()
        self.login(judge_client, "judge", JUDGE_PASSWORD)
        self.assertEqual(judge_client.get(receipt_path).status_code, 302)
        receipt = self.client.get(receipt_path)
        self.assertEqual(receipt.status_code, 200)
        self.assertIn(b"private@example.invalid", receipt.data)

    def test_csrf_required_for_posts_and_logout_is_not_a_get(self):
        for path in (
            "/register", "/admin/login", "/judge/login", "/logout",
            "/admin/settings/deadline", "/admin/settings/results",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 400)
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.login()
        self.assertEqual(self.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/admin").status_code, 302)

    def test_rendered_post_forms_all_have_csrf_tokens(self):
        self.register()
        public_paths = ("/", "/register", "/track", "/admin/login", "/judge/login")
        self.create_judge()
        admin_paths = ("/admin", "/admin/judges", "/admin/registrations/1/team")
        for path in public_paths + admin_paths:
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200)
                parser = FormParser()
                parser.feed(page.get_data(as_text=True))
                forms = [form for form in parser.forms if form["method"] == "post"]
                self.assertTrue(forms)
                self.assertTrue(all(form["csrf"] for form in forms))
        judge = app.test_client()
        self.login(judge, "judge", JUDGE_PASSWORD)
        evaluation = judge.get("/judge/evaluate/1")
        self.assertEqual(evaluation.status_code, 200)
        parser = FormParser()
        parser.feed(evaluation.get_data(as_text=True))
        forms = [form for form in parser.forms if form["method"] == "post"]
        self.assertTrue(forms)
        self.assertTrue(all(form["csrf"] for form in forms))

    def test_environment_admin_password_rotation_invalidates_old_sessions(self):
        self.login()
        replacement = secrets.token_urlsafe(24)
        app.config["ADMIN_PASSWORD"] = replacement
        with app.app_context():
            init_db()
        self.assertEqual(self.client.get("/admin").status_code, 302)
        self.login(password=replacement)
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_judge_evaluation_and_password_reset_invalidates_session(self):
        self.register()
        judge_id = self.create_judge()
        judge = app.test_client()
        self.login(judge, "judge", JUDGE_PASSWORD)
        response = self.post(
            "/judge/evaluate/1",
            {parameter["key"]: parameter["weight"] for parameter in JUDGING_PARAMETERS},
            client=judge,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.rows("SELECT total_score FROM evaluations")[0][0], 100)
        replacement = secrets.token_urlsafe(24)
        self.assertEqual(self.post(
            f"/admin/judges/{judge_id}/reset-password", {"password": replacement}
        ).status_code, 302)
        with self.client.session_transaction() as saved:
            self.assertNotIn(replacement, str(dict(saved)))
        self.assertEqual(judge.get("/judge").status_code, 302)
        self.login(judge, "judge", replacement)
        self.assertEqual(judge.get("/judge").status_code, 200)

    def test_judge_cannot_evaluate_round_team_has_not_entered(self):
        self.register()
        judge_id = self.create_judge()
        judge = app.test_client()
        self.login(judge, role="judge", password=JUDGE_PASSWORD)

        response = judge.get("/judge/evaluate/1/online_screening")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/judge?round=online_screening"))
        self.assertEqual(
            self.rows(
                "SELECT COUNT(*) FROM evaluations WHERE judge_id = ?", (judge_id,)
            )[0][0],
            0,
        )

        response = self.post(
            "/judge/evaluate/1/online_screening",
            {parameter["key"]: parameter["weight"] for parameter in JUDGING_PARAMETERS},
            client=judge,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.rows(
                "SELECT COUNT(*) FROM evaluations WHERE judge_id = ?", (judge_id,)
            )[0][0],
            0,
        )

    def test_login_throttle_persists_between_requests_and_expires(self):
        for _ in range(5):
            response = self.post("/admin/login", {"username": "admin", "password": "wrong"})
            self.assertEqual(response.status_code, 200)
        response = self.post("/admin/login", {"username": "admin", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        with patch("hackathon.auth.time.time", return_value=time.time() + 901):
            self.login()

    def test_login_ip_throttle_covers_different_usernames(self):
        for index in range(30):
            response = self.post("/judge/login", {
                "username": f"unknown-{index}", "password": "wrong",
            })
            self.assertEqual(response.status_code, 200)
        response = self.post("/admin/login", {"username": "admin", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 429)

    def test_backup_survives_cold_start_and_refuses_overwrite(self):
        self.register()
        backup = Path(self.directory.name) / "snapshot.db"
        runner = app.test_cli_runner()
        result = runner.invoke(args=["backup-db", "--output", str(backup)])
        self.assertEqual(result.exit_code, 0, result.output)
        result = runner.invoke(args=["backup-db", "--output", str(backup)])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("already exists", result.output)
        env = self.subprocess_env()
        env["DATABASE_PATH"] = str(backup)
        result = subprocess.run([
            sys.executable, "-c",
            "from app import app; from hackathon.database import get_db; "
            "ctx = app.app_context(); ctx.push(); "
            "print(get_db().execute('SELECT COUNT(*) FROM registrations').fetchone()[0]); "
            "print(get_db().execute('PRAGMA integrity_check').fetchone()[0]); ctx.pop()",
        ], env=env, capture_output=True, text=True, timeout=30,
            cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(), ["1", "ok"])

    def test_https_cookie_has_secure_session_flags(self):
        app.config["SESSION_COOKIE_SECURE"] = True
        response = self.client.get("/admin/login", base_url="https://event.example.invalid")
        cookie = response.headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, cookie)

    def test_login_csrf_works_behind_trusted_https_proxy(self):
        app.config["SESSION_COOKIE_SECURE"] = True
        proxy_headers = {
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": "192.0.2.1",
        }
        with patch.object(app, "wsgi_app", ProxyFix(app.wsgi_app, x_for=1, x_proto=1)):
            client = app.test_client()
            page = client.get(
                "/admin/login", base_url="http://event.example.invalid", headers=proxy_headers
            )
            token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
            response = client.post(
                "/admin/login",
                base_url="http://event.example.invalid",
                headers={**proxy_headers, "Referer": "https://event.example.invalid/admin/login"},
                data={"username": "admin", "password": TEST_PASSWORD, "csrf_token": token},
            )
            self.assertEqual(response.status_code, 302)
            response = client.get(
                "/admin", base_url="http://event.example.invalid", headers=proxy_headers
            )
            self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
