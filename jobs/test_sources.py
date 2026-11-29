"""More job sources: Comeet careers pages and job alert emails."""
import email.policy
import json
from email.message import EmailMessage
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from jobs import email_alerts, feed
from jobs.feed import parse_comeet_page
from jobs.models import FoundJob, WatchedCompany

POSITIONS = [
    {"name": "Software Engineer Student", "url_comeet_hosted_page": "https://www.comeet.com/jobs/acme/A1.00B/se-student/11.111",
     "location": {"name": "Haifa, Israel"},
     "details": [{"name": "Description", "value": "<p>Python and C++</p>"}, {"name": "Requirements", "value": "<ul><li>Git</li></ul>"}]},
    {"name": "Senior Backend Engineer", "url_comeet_hosted_page": "https://www.comeet.com/jobs/acme/A1.00B/senior/22.222",
     "location": {"city": "Tel Aviv", "country": "IL"}, "details": []},
]
COMEET_PAGE = ('<html><script>var COMPANY_DATA = {"name": "Acme"};\n'
               'COMPANY_POSITIONS_DATA = ' + json.dumps(POSITIONS) + ';\nvar other = [1];</script></html>')


def test_parse_comeet_page():
    jobs = parse_comeet_page(COMEET_PAGE)
    assert jobs[0]["title"] == "Software Engineer Student"
    assert jobs[0]["location"] == "Haifa, Israel"
    assert jobs[0]["description"] == "Python and C++\nGit"
    assert jobs[1]["location"] == "Tel Aviv, IL"


def test_comeet_page_without_positions():
    with pytest.raises(ValueError):
        parse_comeet_page("<html>no data</html>")


@pytest.mark.django_db
def test_comeet_link_is_detected():
    response = APIClient().post("/api/companies/", {
        "name": "Acme", "source": "LEVER",
        "slug": "https://www.comeet.com/jobs/acme/A1.00B/software-engineer-student/11.111"}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["source"] == "COMEET"
    assert response.data["slug"] == "acme/A1.00B"


@pytest.mark.django_db
def test_refresh_reads_comeet(monkeypatch):
    monkeypatch.setattr(feed.requests, "get",
                        lambda url, headers, timeout: SimpleNamespace(raise_for_status=lambda: None, text=COMEET_PAGE))
    WatchedCompany.objects.create(name="Acme", source="COMEET", slug="acme/A1.00B")
    assert APIClient().post("/api/found-jobs/refresh/").data["new_jobs"] == 1  # only the student job
    assert FoundJob.objects.get().title == "Software Engineer Student"


def alert_email():
    message = EmailMessage(policy=email.policy.default)
    message["From"] = "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>"
    message.set_content("Your job alert")
    message.add_alternative("""<html><body>
        <a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc"><img src="logo.png"></a>
        <a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc">Software Engineering Student</a>
        <p>Nimbus Robotics · Haifa, Israel</p>
        <a href="https://www.linkedin.com/comm/jobs/view/4099999999/?x=1">Marketing Intern</a><p>Orbit Data</p>
        <a href="https://www.linkedin.com/comm/jobs/alerts/manage">Manage alerts</a>
        </body></html>""", subtype="html")
    return message


def test_jobs_from_linkedin_email():
    jobs = email_alerts.jobs_from_email(alert_email())
    assert jobs[0] == {"title": "Software Engineering Student", "company": "Nimbus Robotics",
                       "location": "Haifa, Israel", "url": "https://www.linkedin.com/jobs/view/4012345678/",
                       "origin": "LinkedIn email"}
    assert len(jobs) == 2  # "Manage alerts" is not a job


def test_jobs_from_workday_email():
    message = EmailMessage(policy=email.policy.default)
    message["From"] = "NVIDIA Careers <nvidia@myworkday.com>"
    message.set_content("x")
    message.add_alternative('<a href="https://nvidia.wd5.myworkdayjobs.com/en-US/Site/job/Israel-Yokneam/'
                            'Chip-Design-Student_JR1?source=alert">Chip Design Student</a><br>Israel, Yokneam',
                            subtype="html")
    job = email_alerts.jobs_from_email(message)[0]
    assert job["company"] == "Nvidia"
    assert job["location"] == "Israel, Yokneam"
    assert "?" not in job["url"]


@pytest.mark.django_db
def test_import_email_alerts(monkeypatch):
    monkeypatch.setenv("EMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "app-password")
    monkeypatch.setattr(email_alerts, "fetch_alert_messages", lambda: [alert_email()])

    response = APIClient().post("/api/found-jobs/refresh/")
    assert response.data["email_jobs"] == 1   # the marketing job is skipped
    job = FoundJob.objects.get()
    assert job.origin == "LinkedIn email"
    assert job.fit_score is None              # no description in the email

    # The same email again: no duplicates
    assert APIClient().post("/api/found-jobs/refresh/").data["email_jobs"] == 0


@pytest.mark.django_db
def test_email_alerts_not_configured():
    response = APIClient().post("/api/found-jobs/refresh/")
    assert response.data["email_configured"] is False
    assert response.data["errors"] == []


@pytest.mark.django_db
def test_feed_does_not_close_jobs_from_emails(monkeypatch):
    FoundJob.objects.create(company="Acme", title="Software Engineering Student",
                            url="https://www.linkedin.com/jobs/view/1/", origin="LinkedIn email")
    monkeypatch.setattr(feed.requests, "get",
                        lambda url, headers, timeout: SimpleNamespace(raise_for_status=lambda: None, text=COMEET_PAGE))
    WatchedCompany.objects.create(name="Acme", source="COMEET", slug="acme/A1.00B")
    APIClient().post("/api/found-jobs/refresh/")
    assert not FoundJob.objects.get(origin="LinkedIn email").closed


@pytest.mark.django_db
def test_comeet_description_from_the_job_page(monkeypatch):
    """The careers page has no details: the description comes from the job's own page."""
    no_details = [{"name": "Software Student", "url_comeet_hosted_page": "https://www.comeet.com/jobs/acme/A1.00B/s/33.333",
                   "location": {"name": "Haifa"}}]
    careers_page = "<script>COMPANY_POSITIONS_DATA = " + json.dumps(no_details) + ";</script>"
    job_page = ('<script type="application/ld+json">{"@type": "JobPosting", "title": "Software Student",'
                ' "description": "&lt;p&gt;Python and Linux&lt;/p&gt;"}</script>')

    def fake_get(url, headers, timeout):
        page = job_page if url.endswith("33.333") else careers_page
        return SimpleNamespace(raise_for_status=lambda: None, text=page)

    monkeypatch.setattr(feed.requests, "get", fake_get)
    WatchedCompany.objects.create(name="Acme", source="COMEET", slug="acme/A1.00B")
    APIClient().post("/api/found-jobs/refresh/")
    job = FoundJob.objects.get()
    assert job.description == "Python and Linux"
    assert job.fit_score is not None


def test_pmo_student_is_skipped():
    assert not feed.is_student_job({"title": "PMO Student - Temporary position"})


def linkedin_email_with_details_inside_the_link():
    message = EmailMessage(policy=email.policy.default)
    message["From"] = "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>"
    message.set_content("x")
    message.add_alternative("""<a href="https://www.linkedin.com/comm/jobs/view/555/?t=1">
        <table><tr><td><p>QA Automation Student</p><p>Blue Wave · Yokneam, Israel</p><p>Actively recruiting</p>
        </td></tr></table></a>""", subtype="html")
    return message


def test_title_company_and_place_inside_one_link():
    job = email_alerts.jobs_from_email(linkedin_email_with_details_inside_the_link())[0]
    assert (job["title"], job["company"], job["location"]) == ("QA Automation Student", "Blue Wave", "Yokneam, Israel")


@pytest.mark.django_db
def test_job_saved_badly_from_an_email_is_fixed(monkeypatch):
    FoundJob.objects.create(company="Unknown company", url="https://www.linkedin.com/jobs/view/555/",
                            title="QA Automation Student Blue Wave · Yokneam, Israel", origin="LinkedIn email")
    monkeypatch.setenv("EMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "app-password")
    monkeypatch.setattr(email_alerts, "fetch_alert_messages", lambda: [linkedin_email_with_details_inside_the_link()])
    APIClient().post("/api/found-jobs/refresh/")
    job = FoundJob.objects.get()
    assert (job.title, job.company, job.location) == ("QA Automation Student", "Blue Wave", "Yokneam, Israel")


@pytest.mark.django_db
def test_old_email_jobs_that_fail_the_filter_are_closed(monkeypatch):
    FoundJob.objects.create(company="Google", url="https://www.linkedin.com/jobs/view/9/",
                            title="Software Engineering PhD Intern", origin="LinkedIn email")
    monkeypatch.setenv("EMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "app-password")
    monkeypatch.setattr(email_alerts, "fetch_alert_messages", lambda: [])
    APIClient().post("/api/found-jobs/refresh/")
    assert FoundJob.objects.get().closed
