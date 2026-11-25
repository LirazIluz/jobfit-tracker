import datetime

import pytest
from rest_framework.test import APIClient

from jobs import views
from jobs.models import FoundJob, JobApplication, Profile
from jobs.test_tailor import SKILLS, PROFILE, make_template


@pytest.mark.django_db
def test_applied_date_is_set_automatically():
    client = APIClient()
    response = client.post("/api/jobs/", {"company": "A", "title": "Student"}, format="json")
    assert response.data["applied_date"] is None

    response = client.patch(f"/api/jobs/{response.data['id']}/", {"status": "APPLIED"}, format="json")
    assert response.data["applied_date"] == datetime.date.today().isoformat()


@pytest.mark.django_db
def test_mark_seen_removes_the_new_marks():
    FoundJob.objects.create(company="A", title="Student", url="https://x.com/1")
    client = APIClient()
    assert client.get("/api/found-jobs/").data[0]["seen"] is False
    client.post("/api/found-jobs/mark-seen/")
    assert client.get("/api/found-jobs/").data[0]["seen"] is True


@pytest.mark.django_db
def test_found_job_saved_as_applied_with_the_score_i_saw():
    found = FoundJob.objects.create(company="A", title="Student", url="https://x.com/1", fit_score=50)
    response = APIClient().post(
        f"/api/found-jobs/{found.id}/save/",
        {"status": "APPLIED", "fit_score": 80, "cv_version": "Tailored"},
        format="json",
    )
    assert response.status_code == 201
    job = JobApplication.objects.get()
    assert job.status == "APPLIED"
    assert job.fit_score == 80
    assert job.applied_date == datetime.date.today()


def upload_template():
    profile = Profile.get_current()
    profile.cv_template = make_template()
    profile.save()


@pytest.mark.django_db
def test_pdf_download_without_word(monkeypatch):
    monkeypatch.setattr(views, "docx_to_pdf", lambda data: None)
    upload_template()
    response = APIClient().post(
        "/api/tailor-cv/download/",
        {"title": "Developer", "profile": PROFILE, "skills": SKILLS, "format": "pdf"},
        format="json",
    )
    assert response.status_code == 501


@pytest.mark.django_db
def test_pdf_download_with_a_converter(monkeypatch):
    monkeypatch.setattr(views, "docx_to_pdf", lambda data: b"%PDF-1.4 fake")
    upload_template()
    response = APIClient().post(
        "/api/tailor-cv/download/",
        {"title": "Developer", "profile": PROFILE, "skills": SKILLS, "format": "pdf"},
        format="json",
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
