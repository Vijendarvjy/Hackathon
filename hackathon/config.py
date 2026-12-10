import csv
import os
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
MIN_JUDGE_PASSWORD_LENGTH = 6

with open(
    os.path.join(DATA_DIR, "schools.csv"),
    encoding="utf-8",
    newline="",
) as schools_file:
    _school_records = [
        {
            "district": row["district"].strip(),
            "state": row["state"].strip(),
            "school_name": row["school_name"].strip(),
        }
        for row in csv.DictReader(schools_file)
        if row["district"].strip()
        and row["state"].strip()
        and row["school_name"].strip()
    ]

SCHOOL_OPTIONS = {}
for record in _school_records:
    district = record["district"]
    state = record["state"]
    school_name = record["school_name"]
    district_states = SCHOOL_OPTIONS.setdefault(district, {})
    district_states.setdefault(state, [])
    if school_name not in district_states[state]:
        district_states[state].append(school_name)

DISTRICT_NAMES = tuple(SCHOOL_OPTIONS)
SCHOOL_NAMES = tuple(
    dict.fromkeys(record["school_name"] for record in _school_records)
)


def get_category_for_class(value):
    match = re.search(r"\d+", value)
    if not match:
        return None
    class_number = int(match.group())
    if 6 <= class_number <= 7:
        return "Junior"
    if 8 <= class_number <= 9:
        return "Senior"
    return None

# Allow overriding the SQLite path (for example, a Render persistent disk).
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
    {
        "name": "Gaming creativity and fun",
        "examples": "An educational game, creative game design, or a fun solution with a positive purpose",
    },
]


JUDGING_PARAMETERS = [
    {
        "key": "problem_understanding",
        "label": "Understanding of the Real Problem",
        "description": "Understanding the real problem, including talking to people affected.",
        "weight": 35,
    },
    {
        "key": "creativity",
        "label": "Creativity and Originality",
        "description": "Creativity, originality, and thoughtfulness of the idea.",
        "weight": 20,
    },
    {
        "key": "solution_and_technology",
        "label": "Solution and Use of Technology",
        "description": "Whether the solution is useful and uses technology appropriately for the students' age and available resources.",
        "weight": 25,
    },
    {
        "key": "teamwork_and_presentation",
        "label": "Teamwork and Presentation",
        "description": "Teamwork, each member's understanding, and how clearly the team presents what they learned.",
        "weight": 20,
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


REGISTRATION_DEADLINE_KEY = "registration_deadline"


RESULTS_ANNOUNCED_KEY = "results_announced"


RESULTS_TITLE_KEY = "results_title"


RESULTS_MESSAGE_KEY = "results_message"
