"""Server-side validation of the Engineering Student Profile form (GIN446 – Chapter 9 lab).

validate_profile(form) receives request.form and returns (errors, cleaned):
  errors  – dict  {field_name: "message"}   (empty dict = the form is valid)
  cleaned – dict  {field_name: clean value} (stripped, converted, normalised)
"""
import re
from datetime import date, datetime

# ---------- 1. Patterns (regular expressions) ----------
STUDENT_ID_RE = re.compile(r"^\d{9}$")                          # exactly 9 digits
NAME_RE = re.compile(r"^[A-Za-zÀ-ÿ' -]{3,60}$")                 # letters, space, ' and -
EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@usek\.edu\.lb$")         # university e-mail only
PHONE_RE = re.compile(r"^\+961 ?\d{1,2} ?\d{3} ?\d{3}$")         # +961 3 123 456 / +96171123456
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")                      # #336699
TIME_RE = re.compile(r"^\d{2}:\d{2}$")                           # 14:30

# ---------- 2. Allow-lists ----------
MAJORS = {"computer", "communication", "electrical", "mechanical", "civil", "chemical"}
GRADUATION_TERMS = {"spring", "summer", "fall"}
SKILLS = {"html", "css", "javascript", "python", "git"}
SOFTWARE = {"vscode", "github", "figma", "matlab", "autocad"}

REQUIRED = ["student_id", "fullname", "email", "major", "gpa", "credits",
            "graduation", "project_title", "team_size", "confirmation"]

MAX_TITLE = 120
MAX_DESCRIPTION = 1000


# ---------- 3. Helpers ----------
def to_number(text):
    """'85.5' -> 85.5 ; 'abc' or '' -> None"""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def to_int(text):
    """'12' -> 12 ; '12.5', 'abc' or '' -> None"""
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def parse_date(text):
    """'2004-05-17' -> date(2004, 5, 17) ; anything else -> None"""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def age_on(birth, today):
    """Age in full years on the given day."""
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


# ---------- 4. The validator ----------
def validate_profile(form, today=None):
    today = today or date.today()
    errors, cleaned = {}, {}

    def text(name):
        return (form.get(name) or "").strip()

    # 4.1 required fields
    for name in REQUIRED:
        if not text(name):
            errors[name] = "This field is required."

    # 4.2 student ID  (done for you as an example)
    student_id = text("student_id")
    if student_id and not STUDENT_ID_RE.match(student_id):
        errors["student_id"] = "Student ID must be exactly 9 digits."
    cleaned["student_id"] = student_id

    fullname = " ".join(text("fullname").split())
    if fullname and not NAME_RE.fullmatch(fullname):
        errors["fullname"] = "Name: 3 to 60 letters, spaces, ' or - only."
    cleaned["fullname"] = fullname

    email = text("email").lower()
    if email and not EMAIL_RE.fullmatch(email):
        errors["email"] = "Use your university e-mail (…@usek.edu.lb)."
    cleaned["email"] = email

    phone = text("phone")
    if phone and not PHONE_RE.fullmatch(phone):
        errors["phone"] = "Phone must be a Lebanese number, e.g. +961 3 123 456."
    cleaned["phone"] = phone

    birthdate = text("birthdate")
    if birthdate:
        birth = parse_date(birthdate)
        if birth is None or birth.isoformat() != birthdate:
            errors["birthdate"] = "Birth date must be a valid date (YYYY-MM-DD)."
        elif birth > today:
            errors["birthdate"] = "Birth date cannot be in the future."
        elif not 15 <= age_on(birth, today) <= 100:
            errors["birthdate"] = "Age must be between 15 and 100."
    cleaned["birthdate"] = birthdate

    major = text("major")
    if major and major not in MAJORS:
        errors["major"] = "Choose a major from the list."
    cleaned["major"] = major

    gpa = to_number(text("gpa"))
    if text("gpa") and (gpa is None or not 40 <= gpa <= 100):
        errors["gpa"] = "GPA must be a number between 40 and 100."
    cleaned["gpa"] = text("gpa") if "gpa" in errors else gpa

    credits = to_int(text("credits"))
    if text("credits") and (credits is None or not 0 <= credits <= 148):
        errors["credits"] = "Credits must be a whole number between 0 and 148."
    cleaned["credits"] = text("credits") if "credits" in errors else credits

    graduation = text("graduation")
    if graduation and graduation not in GRADUATION_TERMS:
        errors["graduation"] = "Choose spring, summer or fall."
    cleaned["graduation"] = graduation

    for name, allowed in [("skills", SKILLS), ("software", SOFTWARE)]:
        selected = form.getlist(name)
        for value in selected:
            if value not in allowed:
                errors[name] = "Unknown value selected."
        cleaned[name] = selected

    title = text("project_title")
    if len(title) > MAX_TITLE:
        errors["project_title"] = "Title: at most 120 characters."
    cleaned["project_title"] = title
    description = text("description")
    if len(description) > MAX_DESCRIPTION:
        errors["description"] = "Description: at most 1000 characters."
    cleaned["description"] = description

    team_size = to_int(text("team_size"))
    if text("team_size") and (team_size is None or not 1 <= team_size <= 4):
        errors["team_size"] = "Team size must be 1, 2, 3 or 4."
    cleaned["team_size"] = text("team_size") if "team_size" in errors else team_size

    color = (text("project_color") or "#336699").lower()
    if not COLOR_RE.fullmatch(color):
        errors["project_color"] = "Colour must look like #336699."
    cleaned["project_color"] = color

    meeting = text("meeting_time")
    if meeting and (not TIME_RE.fullmatch(meeting) or int(meeting[3:]) >= 60 or not "08:00" <= meeting <= "18:00"):
        errors["meeting_time"] = "Meeting time must be between 08:00 and 18:00."
    cleaned["meeting_time"] = meeting

    cleaned["confirmation"] = text("confirmation") == "yes"
    if not cleaned["confirmation"]:
        errors["confirmation"] = "This field is required."

    return errors, cleaned
