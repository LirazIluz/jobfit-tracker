"""Entry requirements of a job compared with the profile."""
import datetime

import pytest
from rest_framework.test import APIClient

from jobs import views
from jobs.eligibility import check_eligibility, current_semester, semesters_left
from jobs.models import FoundJob, Profile

INFO = {"graduation": "February 2028", "gpa": "85.5", "availability": "2-3 days a week",
        "degree": "B.Sc. Computer Science", "year_of_study": "3"}
TODAY = datetime.date(2026, 11, 29)


def texts(posting, info=INFO):
    return [(c["ok"], c["text"]) for c in check_eligibility(posting, info, TODAY)]


def test_graduation_year_a_must():
    assert texts("Computer Science student: graduation date September ’27- a must!") == [
        (False, "graduation by 2027 required (yours: 2028)")]


def test_engineering_degree_and_semesters_left():
    result = texts("B.Sc student of Computer Engineering/Electrical Engineering "
                   "(with at least 3 semesters left before graduation). 2–3 days per week.")
    assert (True, "3+ semesters left") in result
    assert (False, "asks for Electrical/Computer Engineering (yours: Computer Science)") in result


def test_gpa_and_semester_range():
    result = texts("Bachelor’s student (3rd–5th semester) with GPA ≥ 85. Computer Science or a related field.")
    assert result == [(True, "GPA 85+"), (True, "semester 3-5")]


def test_requirements_she_does_not_meet():
    result = texts("Student for 4 days a week, at least 2 years left to graduation, average of 90 and above")
    assert [ok for ok, _ in result] == [False, False, False]


def test_nothing_to_check():
    assert texts("We are looking for a Python developer.") == []
    assert texts("GPA 85 and above", info={}) == []   # no GPA in the profile - no guess


def test_semester_math():
    assert semesters_left((2028, 2), TODAY) == 3
    assert current_semester(3, TODAY) == 5
    assert current_semester(3, datetime.date(2027, 4, 1)) == 6


@pytest.mark.django_db
def test_found_jobs_include_eligibility():
    profile = Profile.get_current()
    profile.application_info = INFO
    profile.save()
    FoundJob.objects.create(company="Dell", title="Software Engineer Student", url="https://example.com/1",
                            description="graduation date September 2027 - a must")
    job = APIClient().get("/api/found-jobs/").data[0]
    assert job["eligibility"][0]["ok"] is False


@pytest.mark.django_db
def test_analysis_includes_eligibility(monkeypatch):
    def no_ai(*args):
        raise RuntimeError("no AI in tests")

    monkeypatch.setattr(views, "analyze_with_ai", no_ai)
    profile = Profile.get_current()
    profile.application_info = INFO
    profile.save()
    response = APIClient().post("/api/analyze-smart/", {"text": "Python student, GPA 80 and above"}, format="json")
    assert response.data["eligibility"] == [{"ok": True, "text": "GPA 80+"}]


@pytest.mark.django_db
def test_saving_a_job_hides_it_in_new_jobs():
    FoundJob.objects.create(company="Qualcomm", title="Camera Intern", url="https://www.linkedin.com/jobs/view/7/",
                            origin="LinkedIn email")
    APIClient().post("/api/jobs/", {"company": "Qualcomm", "title": "Camera Intern",
                                    "url": "https://www.linkedin.com/jobs/view/7/"}, format="json")
    assert APIClient().get("/api/found-jobs/").data == []
