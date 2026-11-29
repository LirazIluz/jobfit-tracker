"""Skill synonyms and the same job from two sources."""
import email.policy
from email.message import EmailMessage
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from jobs import email_alerts, feed
from jobs.ai_analyzer import remove_skills_she_has
from jobs.analyzer import canonical_skill, find_skills, fit_score
from jobs.feed import job_key
from jobs.models import FoundJob, WatchedCompany


def test_synonyms_are_found_by_their_main_name():
    found = find_skills("Experience with K8s, version control (GitLab), object-oriented design and RESTful APIs")
    assert {"kubernetes", "git", "oop", "rest"} <= set(found)
    assert canonical_skill(" Version Control ") == "git"


def test_fit_counts_another_name_of_a_skill():
    assert fit_score(["git", "kubernetes"], ["GitHub", "python"]) == 50


def test_missing_skills_with_synonyms_and_slashes():
    missing = ["git / gitlab", "version control", "ci/cd", "tcp/ip", "kubernetes", "js / typescript"]
    assert remove_skills_she_has(missing, ["git", "ci/cd", "tcp/ip", "typescript"]) == ["kubernetes"]


def test_job_key_ignores_place_and_company_words():
    assert job_key("NVIDIA", "Chip Design Student - Yokneam") == job_key("Nvidia Israel Ltd", "Chip Design Student")
    assert job_key("Mobileye", "Algorithm Student (Hybrid)") == job_key("mobileye", "Algorithm Student")
    assert job_key("Intel", "Software Student") != job_key("Intel", "Hardware Student")


def email_with(title, company, job_id):
    message = EmailMessage(policy=email.policy.default)
    message["From"] = "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>"
    message.set_content("x")
    message.add_alternative(f'<a href="https://www.linkedin.com/comm/jobs/view/{job_id}/?t=1">'
                            f'<p>{title}</p><p>{company} · Haifa, Israel</p></a>', subtype="html")
    return message


@pytest.fixture
def mailbox(monkeypatch):
    monkeypatch.setenv("EMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "app-password")
    messages = []
    monkeypatch.setattr(email_alerts, "fetch_alert_messages", lambda: messages)
    return messages


@pytest.mark.django_db
def test_email_job_already_in_the_feed_is_skipped(mailbox):
    FoundJob.objects.create(company="Mobileye", title="Algorithm Student", url="https://jobs.lever.co/mobileye/1",
                            description="Python")
    mailbox.append(email_with("Algorithm Student - Haifa", "Mobileye", 1))
    assert APIClient().post("/api/found-jobs/refresh/").data["email_jobs"] == 0


@pytest.mark.django_db
def test_feed_copy_replaces_the_email_copy(mailbox, monkeypatch):
    FoundJob.objects.create(company="Acme", title="Software Student", origin="LinkedIn email",
                            url="https://www.linkedin.com/jobs/view/2/")
    lever = [{"text": "Software Student - Haifa", "hostedUrl": "https://jobs.lever.co/acme/2",
              "categories": {"location": "Haifa"}, "descriptionPlain": "Python", "lists": []}]
    monkeypatch.setattr(feed.requests, "get",
                        lambda url, timeout: SimpleNamespace(raise_for_status=lambda: None, json=lambda: lever))
    WatchedCompany.objects.create(name="Acme", source="LEVER", slug="acme")
    APIClient().post("/api/found-jobs/refresh/")
    listed = APIClient().get("/api/found-jobs/").data
    assert [job["url"] for job in listed] == ["https://jobs.lever.co/acme/2"]


@pytest.mark.django_db
def test_two_alerts_with_the_same_job(mailbox):
    mailbox.extend([email_with("QA Student", "Blue Wave", 3), email_with("QA Student", "Blue Wave", 4)])
    assert APIClient().post("/api/found-jobs/refresh/").data["email_jobs"] == 1


@pytest.mark.django_db
def test_old_email_duplicates_are_closed(mailbox):
    # Saved twice before duplicates were checked: the next refresh keeps only the first
    for job_id in (5, 6):
        FoundJob.objects.create(company="Altera", title="Engineering Compute student", origin="LinkedIn email",
                                url=f"https://www.linkedin.com/jobs/view/{job_id}/")
    APIClient().post("/api/found-jobs/refresh/")
    listed = APIClient().get("/api/found-jobs/").data
    assert [job["url"] for job in listed] == ["https://www.linkedin.com/jobs/view/5/"]


def test_title_estimate_for_validation_and_compute_jobs():
    from jobs.analyzer import title_estimate
    for title in ["V&V Intern", "System Integration Student", "Design Emulation/Validation Intern",
                  "Engineering Compute student"]:
        assert title_estimate(title, ["python"]) is not None, title


# ---------- a guess from the title (jobs from alert emails have no description) ----------

def test_title_estimate_from_the_kind_of_job():
    from jobs.analyzer import title_estimate
    my_skills = ["python", "java", "c++", "sql", "git", "oop"]
    assert title_estimate("Software Engineering Student", my_skills) == 100
    assert title_estimate("Chip Design Student", my_skills) == 0
    assert title_estimate("Student Position", my_skills) is None  # the title says nothing


def test_title_estimate_uses_skills_named_in_the_title():
    from jobs.analyzer import title_estimate
    assert title_estimate("Kubernetes Student", ["python"]) == 0
    assert title_estimate("Python Student", ["python"]) == 100


@pytest.mark.django_db
def test_title_estimate_is_sent_only_for_jobs_without_a_score():
    from jobs.models import FoundJob
    from rest_framework.test import APIClient
    FoundJob.objects.create(company="A", title="Software Student", url="https://a.example/1", fit_score=None)
    FoundJob.objects.create(company="B", title="Software Student", url="https://b.example/1", fit_score=55)
    jobs = {job["company"]: job for job in APIClient().get("/api/found-jobs/").json()}
    assert jobs["A"]["title_estimate"] is not None
    assert jobs["B"]["title_estimate"] is None
