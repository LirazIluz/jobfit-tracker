import pytest
from rest_framework.test import APIClient

from jobs import views

POSTING = "Student in Haifa. Python and Verilog."


@pytest.mark.django_db
def test_smart_analyze_uses_ai_when_available(monkeypatch):
    def fake_ai(text, my_skills, background):
        return {"required_skills": ["python"], "skills_missing": [], "fit_score": 100}

    monkeypatch.setattr(views, "analyze_with_ai", fake_ai)
    client = APIClient()
    response = client.post("/api/analyze-smart/", {"text": POSTING}, format="json")
    assert response.status_code == 200
    assert response.data["source"] == "ai"
    assert response.data["fit_score"] == 100


@pytest.mark.django_db
def test_smart_analyze_falls_back_to_regex(monkeypatch):
    def broken_ai(text, my_skills, background):
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(views, "analyze_with_ai", broken_ai)
    client = APIClient()
    response = client.post("/api/analyze-smart/", {"text": POSTING}, format="json")
    assert response.status_code == 200
    assert response.data["source"] == "basic"
    assert response.data["required_skills"] == ["python", "verilog"]
    assert response.data["skills_missing"] == ["verilog"]
    assert response.data["fit_score"] == 50


@pytest.mark.django_db
def test_smart_analyze_without_text():
    client = APIClient()
    response = client.post("/api/analyze-smart/", {}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_saved_job_keeps_the_score_that_was_shown():
    client = APIClient()
    response = client.post(
        "/api/jobs/",
        {"company": "Demo", "title": "Student", "description": POSTING, "fit_score": 90},
        format="json",
    )
    assert response.status_code == 201
    assert response.data["fit_score"] == 90
    # The location is still filled automatically from the description
    assert response.data["location"] == "Haifa"


@pytest.mark.django_db
def test_saved_job_without_score_is_calculated():
    client = APIClient()
    response = client.post(
        "/api/jobs/",
        {"company": "Demo", "title": "Student", "description": POSTING},
        format="json",
    )
    assert response.data["fit_score"] == 50


def test_posting_closed():
    from jobs.analyzer import posting_closed
    assert posting_closed("Haifa · 4 days ago\nNot currently accepting applications")
    assert posting_closed("No longer accepting applications")
    assert not posting_closed("We are accepting applications from 3rd year students")


@pytest.mark.django_db
def test_closed_posting_is_removed_from_new_jobs(monkeypatch):
    from jobs.models import FoundJob
    monkeypatch.setattr(views, "analyze_with_ai", lambda text, my_skills, background: {"fit_score": 80})
    url = "https://www.linkedin.com/jobs/view/7/"
    FoundJob.objects.create(company="Intel", title="Software student", url=url, origin="LinkedIn email")
    client = APIClient()
    response = client.post("/api/analyze-smart/",
                           {"text": POSTING + "\nNo longer accepting applications", "url": url}, format="json")
    assert response.data["closed"] is True
    assert client.get("/api/found-jobs/").data == []


@pytest.mark.django_db
def test_open_posting_stays_in_new_jobs(monkeypatch):
    from jobs.models import FoundJob
    monkeypatch.setattr(views, "analyze_with_ai", lambda text, my_skills, background: {"fit_score": 80})
    url = "https://www.linkedin.com/jobs/view/8/"
    FoundJob.objects.create(company="Intel", title="Software student", url=url, origin="LinkedIn email")
    response = APIClient().post("/api/analyze-smart/", {"text": POSTING, "url": url}, format="json")
    assert response.data["closed"] is False
    assert len(APIClient().get("/api/found-jobs/").data) == 1
