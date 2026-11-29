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
