"""Gemini busy errors, direct job links and closed jobs."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from jobs import ai_analyzer, feed, views
from jobs.ai_analyzer import AIBusyError, ask_gemini_json
from jobs.feed import parse_greenhouse
from jobs.models import FoundJob, Profile, WatchedCompany


class FakeAPIError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


class FakeModels:
    """Answers with the given results in order: an error code (int) or a JSON text."""

    def __init__(self, results):
        self.results = list(results)
        self.models_used = []

    def generate_content(self, model, contents, config):
        self.models_used.append(model)
        result = self.results.pop(0)
        if isinstance(result, int):
            raise FakeAPIError(result)
        return SimpleNamespace(text=result)


@pytest.fixture
def fake_gemini(monkeypatch):
    waits = []
    monkeypatch.setattr(ai_analyzer.time, "sleep", waits.append)  # don't really wait
    monkeypatch.setattr(ai_analyzer, "errors", SimpleNamespace(APIError=FakeAPIError))

    def install(results):
        models = FakeModels(results)
        monkeypatch.setattr(ai_analyzer, "genai",
                            SimpleNamespace(Client=lambda **kwargs: SimpleNamespace(models=models)))
        return models

    return install, waits


def test_gemini_busy_waits_longer_each_time(fake_gemini):
    install, waits = fake_gemini
    models = install([503, 503, '{"ok": true}'])
    assert ask_gemini_json("hi") == {"ok": True}
    assert waits == [2, 4]
    assert models.models_used == [ai_analyzer.MODEL] * 3


def test_gemini_uses_the_second_model_when_the_first_is_busy(fake_gemini):
    install, _ = fake_gemini
    models = install([503, 429, 503, '{"ok": true}'])
    assert ask_gemini_json("hi") == {"ok": True}
    assert models.models_used[-1] == ai_analyzer.FALLBACK_MODEL


def test_gemini_all_busy_gives_a_short_message(fake_gemini):
    install, _ = fake_gemini
    install([503] * 6)
    with pytest.raises(AIBusyError):
        ask_gemini_json("hi")


def test_gemini_real_error_is_not_retried(fake_gemini):
    install, waits = fake_gemini
    models = install([400])  # e.g. a bad API key - retrying won't help
    with pytest.raises(FakeAPIError):
        ask_gemini_json("hi")
    assert len(models.models_used) == 1
    assert waits == []


@pytest.mark.django_db
def test_tailor_busy_message(monkeypatch):
    profile = Profile.get_current()
    profile.cv_template = b"template"
    profile.save()

    def busy(docx_bytes, posting):
        raise AIBusyError("Gemini is very busy right now. Try again in a minute.")

    monkeypatch.setattr(views, "tailor_cv", busy)
    response = APIClient().post("/api/tailor-cv/", {"text": "Student job"}, format="json")
    assert response.status_code == 503
    assert "Try again in a minute" in response.data["error"]


def test_greenhouse_link_goes_to_the_job_page():
    data = {"jobs": [{"id": 123, "title": "Student", "absolute_url": "https://company.com/careers?gh_jid=123"}]}
    job = parse_greenhouse(data, "https://job-boards.greenhouse.io/augury")[0]
    assert job["url"] == "https://job-boards.greenhouse.io/augury/jobs/123"


def lever_jobs(*jobs):
    """Fake Lever answer with (title, url) pairs."""
    return [{"text": title, "hostedUrl": url, "categories": {"location": "Haifa"},
             "descriptionPlain": "Python", "lists": []} for title, url in jobs]


class FakeBoard:
    """A fake job board whose open jobs the test can change."""

    def __init__(self, monkeypatch):
        self.jobs = []
        self.broken = False
        monkeypatch.setattr(feed.requests, "get", self.get)

    def get(self, url, timeout):
        if self.broken:
            raise feed.requests.ConnectionError("no internet")
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: lever_jobs(*self.jobs))


@pytest.mark.django_db
def test_closed_jobs_leave_the_list_and_come_back_if_reopened(monkeypatch):
    board = FakeBoard(monkeypatch)
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    client = APIClient()

    board.jobs = [("Software Student", "https://jobs.lever.co/demo/1")]
    client.post("/api/found-jobs/refresh/")
    assert len(client.get("/api/found-jobs/").data) == 1

    board.jobs = []  # the company removed the job
    assert client.post("/api/found-jobs/refresh/").data["closed_jobs"] == 1
    assert client.get("/api/found-jobs/").data == []

    board.jobs = [("Software Student", "https://jobs.lever.co/demo/1")]  # published again
    response = client.post("/api/found-jobs/refresh/")
    assert response.data["new_jobs"] == 0
    assert len(client.get("/api/found-jobs/").data) == 1


@pytest.mark.django_db
def test_jobs_are_not_closed_when_the_board_is_down(monkeypatch):
    board = FakeBoard(monkeypatch)
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    board.jobs = [("Software Student", "https://jobs.lever.co/demo/1")]
    client = APIClient()
    client.post("/api/found-jobs/refresh/")

    board.broken = True
    assert client.post("/api/found-jobs/refresh/").data["closed_jobs"] == 0
    assert len(client.get("/api/found-jobs/").data) == 1


@pytest.mark.django_db
def test_changed_link_updates_the_known_job(monkeypatch):
    board = FakeBoard(monkeypatch)
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    FoundJob.objects.create(company="Demo", title="Software Student", url="https://demo.com/careers?id=1")

    board.jobs = [("Software Student", "https://jobs.lever.co/demo/1")]
    assert APIClient().post("/api/found-jobs/refresh/").data["new_jobs"] == 0
    assert FoundJob.objects.get().url == "https://jobs.lever.co/demo/1"


@pytest.mark.django_db
def test_two_jobs_with_the_same_title_are_both_kept(monkeypatch):
    board = FakeBoard(monkeypatch)
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    board.jobs = [("Software Student", "https://jobs.lever.co/demo/haifa"),
                  ("Software Student", "https://jobs.lever.co/demo/tel-aviv")]
    assert APIClient().post("/api/found-jobs/refresh/").data["new_jobs"] == 2


def test_ai_missing_skill_that_she_has_is_fixed(monkeypatch):
    """The AI said "git / gitlab" is missing, but she knows git - the code corrects it."""
    monkeypatch.setattr(ai_analyzer, "ask_gemini_json", lambda prompt: {
        "required_skills": ["python", "git / gitlab", "kubernetes"],
        "skills_missing": ["git / gitlab", "kubernetes"],
        "nice_to_have": [], "nice_missing": [],
    })
    result = ai_analyzer.analyze_with_ai("posting", my_skills=["python", "Git"])
    assert result["skills_missing"] == ["kubernetes"]
    assert result["fit_score"] == 67


def test_required_skill_is_not_also_nice_to_have(monkeypatch):
    monkeypatch.setattr(ai_analyzer, "ask_gemini_json", lambda prompt: {
        "required_skills": ["python", "git / gitlab"], "skills_missing": [],
        "nice_to_have": ["git / gitlab", "docker"], "nice_missing": ["docker"],
    })
    result = ai_analyzer.analyze_with_ai("posting", my_skills=["python", "git"])
    assert result["nice_to_have"] == ["docker"]


def test_two_names_of_one_skill_are_shown_once(monkeypatch):
    """The AI listed "version control" and "git" - the same skill, shown once."""
    monkeypatch.setattr(ai_analyzer, "ask_gemini_json", lambda prompt: {
        "required_skills": ["python"], "skills_missing": [],
        "nice_to_have": ["version control", "firmware", "Git"], "nice_missing": ["firmware"],
    })
    result = ai_analyzer.analyze_with_ai("posting", my_skills=["python", "git"])
    assert result["nice_to_have"] == ["version control", "firmware"]
