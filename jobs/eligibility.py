"""Check a job's entry requirements against the student's profile.

Many student jobs rule a candidate out before any skill is checked: "graduation date
September '27 - a must", "at least 3 semesters left", "GPA 85 and above", "3rd-5th
semester", "3 days a week", "B.Sc. in Electrical Engineering". These rules find such
requirements in the posting with regular expressions and compare them with the details
in "My profile" (graduation, GPA, year of study, availability, degree).

Each check returns {"ok": True/False, "text": "..."}. A requirement that is not in the
posting, or a detail that is missing from the profile, gives no check at all - it is
better to say nothing than to guess.
"""
import datetime
import math
import re

MONTHS = {name: number for number, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
NUMBER = r"(\d|one|two|three|four|five|six|first|second|third|fourth|fifth)"
ORDINAL = r"(\d)(?:st|nd|rd|th)?"


def to_number(text):
    text = text.lower()
    return WORD_NUMBERS.get(text) or int(text)


# ---------- the student's details (from "My profile") ----------

def graduation_date(text):
    """"February 2028" / "Feb 2028" / "02/2028" / "2028" -> (year, month)."""
    if not text:
        return None
    year = re.search(r"(20\d\d)", text)
    if not year:
        return None
    month = next((number for name, number in MONTHS.items() if name in text.lower()), None)
    if month is None:
        numeric = re.search(r"\b(\d{1,2})\s*[/.-]\s*20\d\d", text)
        month = int(numeric.group(1)) if numeric and 1 <= int(numeric.group(1)) <= 12 else 6
    return int(year.group(1)), month


def semesters_left(graduation, today):
    """Semesters from today until graduation (a semester is about 6 months)."""
    year, month = graduation
    months = (year - today.year) * 12 + (month - today.month)
    return max(0, math.ceil(months / 6))


def current_semester(year_of_study, today):
    """Year 3 in November is the 5th semester, in April the 6th (semester A: Oct-Feb)."""
    in_first_semester = today.month >= 10 or today.month <= 2
    return (year_of_study - 1) * 2 + (1 if in_first_semester else 2)


def max_days(availability):
    """"2-3 days a week" -> 3"""
    numbers = [int(n) for n in re.findall(r"\d", availability or "")]
    return max(numbers) if numbers else None


def number_or_none(text):
    match = re.search(r"\d+(?:\.\d+)?", text or "")
    return float(match.group()) if match else None


# ---------- the checks ----------

def check_gpa(posting, gpa):
    match = re.search(r"(?:gpa|grade point average|average grade|average of)[^0-9\n]{0,30}(\d{2}(?:\.\d+)?)",
                      posting) or re.search(r"(\d{2}(?:\.\d+)?)\s*(?:\+|and above|or above|or higher)?\s*(?:gpa|average)",
                                            posting)
    if not match or gpa is None:
        return None
    required = float(match.group(1))
    if not 60 <= required <= 100:
        return None
    if gpa >= required:
        return {"ok": True, "text": f"GPA {required:g}+"}
    return {"ok": False, "text": f"GPA {required:g}+ required (yours: {gpa:g})"}


def check_graduation_year(posting, graduation):
    match = re.search(r"graduat\w*[^.\n]{0,40}?(?:20(\d\d)|['’](\d\d))\b", posting)
    if not match or graduation is None:
        return None
    required = 2000 + int(match.group(1) or match.group(2))
    sentence = posting[match.start():match.end() + 40]
    yours = graduation[0]
    if re.search(r"or later|and later|or after|onwards|not before", sentence):
        ok = yours >= required
        rule = f"graduation {required} or later"
    else:
        ok = yours <= required
        rule = f"graduation by {required}"
    return {"ok": ok, "text": rule if ok else f"{rule} required (yours: {yours})"}


def check_semesters_left(posting, graduation, today):
    match = re.search(rf"(?:at least\s+)?{NUMBER}\s+(?:more\s+)?(semesters?|years?)\s+(?:of studies\s+)?"
                      r"(?:left|remaining|until graduation|before graduation|to graduation)", posting)
    if not match or graduation is None:
        return None
    required = to_number(match.group(1)) * (2 if match.group(2).startswith("year") else 1)
    yours = semesters_left(graduation, today)
    if yours >= required:
        return {"ok": True, "text": f"{required}+ semesters left"}
    return {"ok": False, "text": f"{required}+ semesters left required (yours: about {yours})"}


def check_year_of_study(posting, year_of_study, today):
    if not year_of_study:
        return None
    match = re.search(rf"{ORDINAL}\s*(?:[-–]|to|or)\s*{ORDINAL}\s+(semester|year)", posting) or \
        re.search(rf"(first|second|third|fourth)\s*(?:[-–]|to|or)\s*(first|second|third|fourth)\s+(semester|year)", posting)
    if not match:
        return None
    low, high, unit = to_number(match.group(1)), to_number(match.group(2)), match.group(3)
    yours = current_semester(year_of_study, today) if unit == "semester" else year_of_study
    if low <= yours <= high:
        return {"ok": True, "text": f"{unit} {low}-{high}"}
    return {"ok": False, "text": f"{unit} {low}-{high} required (yours: {yours})"}


def check_days(posting, availability):
    match = re.search(r"(\d)\s*(?:[-–]|to)?\s*(\d)?\s*(?:full\s+)?days?\s*(?:a|per|/)\s*week", posting)
    yours = max_days(availability)
    if not match or yours is None:
        return None
    required = int(match.group(1))  # the minimum they ask for
    if yours >= required:
        return {"ok": True, "text": f"{match.group(0).strip()}"}
    return {"ok": False, "text": f"{required} days a week required (yours: up to {yours})"}


def check_degree(posting, degree):
    if not degree or "computer science" not in degree.lower():
        return None
    asks_engineering = re.search(r"electrical engineering|computer engineering|electronics engineering", posting)
    accepts_cs = re.search(r"computer science|software engineering|\bcs\b|related field|similar field", posting)
    if asks_engineering and not accepts_cs:
        return {"ok": False, "text": "asks for Electrical/Computer Engineering (yours: Computer Science)"}
    return None


def check_eligibility(posting, info, today=None):
    """All the checks for one posting. info = the profile's application details."""
    if not posting:
        return []
    today = today or datetime.date.today()
    text = " ".join(posting.lower().split())
    info = info or {}
    graduation = graduation_date(info.get("graduation", ""))
    year_of_study = number_or_none(info.get("year_of_study"))
    checks = [
        check_gpa(text, number_or_none(info.get("gpa"))),
        check_graduation_year(text, graduation),
        check_semesters_left(text, graduation, today),
        check_year_of_study(text, int(year_of_study) if year_of_study else None, today),
        check_days(text, info.get("availability")),
        check_degree(text, info.get("degree")),
    ]
    return [check for check in checks if check]
