import pytest
from rest_framework.test import APIClient

from jobs import feed
from jobs.feed import html_to_text, is_student_job, parse_greenhouse, parse_smartrecruiters_details, parse_lever
from jobs.models import FoundJob, JobApplication, WatchedCompany

LEVER_DATA = [
    {
        "text": "Software Engineering Student",
        "hostedUrl": "https://jobs.lever.co/demo/1",
        "categories": {"location": "Haifa"},
        "descriptionPlain": "Student position.",
        "lists": [{"text": "Requirements", "content": "<li>Python</li><li>Verilog</li>"}],
        "additionalPlain": "",
    },
    {
        "text": "Senior Backend Engineer",
        "hostedUrl": "https://jobs.lever.co/demo/2",
        "categories": {"location": "Tel Aviv"},
        "descriptionPlain": "5+ years. Python.",
        "lists": [],
    },
]


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_html_to_text():
    assert html_to_text("&lt;p&gt;Python &amp;amp; C++&lt;/p&gt;&lt;li&gt;Git&lt;/li&gt;") == "Python & C++\nGit"


def test_parse_greenhouse():
    data = {"jobs": [{"title": "Intern", "absolute_url": "https://x.com/1",
                      "location": {"name": "Haifa"}, "content": "&lt;p&gt;Python&lt;/p&gt;"}]}
    assert parse_greenhouse(data) == [
        {"title": "Intern", "url": "https://x.com/1", "location": "Haifa", "description": "Python"}
    ]


def test_parse_lever_includes_the_lists():
    job = parse_lever(LEVER_DATA)[0]
    assert job["title"] == "Software Engineering Student"
    assert "Verilog" in job["description"]


def test_is_student_job():
    assert is_student_job({"title": "Software Engineering Student"})
    assert is_student_job({"title": "Algorithm Intern"})
    assert not is_student_job({"title": "Internal Tools Engineer"})
    assert not is_student_job({"title": "Senior Backend Engineer"})


def test_non_tech_student_jobs_are_skipped():
    assert not is_student_job({"title": "AI, Tech & Brand - Student"})
    assert not is_student_job({"title": "Front Desk Coordinator (Student Position)"})
    assert not is_student_job({"title": "Marketing Intern"})
    assert not is_student_job({"title": "HR Student"})
    assert not is_student_job({"title": "AI Researcher (AV) Internship (PhD Student)"})
    assert not is_student_job({"title": "Part-Time Software Engineering PhD Intern, 2027"})
    assert not is_student_job({"title": "Algorithm Engineer - M.Sc. Student"})
    # Technical jobs stay, even with words that look similar
    assert is_student_job({"title": "Product Security Student"})
    assert is_student_job({"title": "Data Analyst Student"})
    assert is_student_job({"title": "Hardware Validation & Automation Student"})


@pytest.mark.django_db
def test_refresh_saves_only_new_student_jobs(monkeypatch):
    monkeypatch.setattr(feed.requests, "get", lambda url, timeout: FakeResponse(LEVER_DATA))
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    client = APIClient()

    response = client.post("/api/found-jobs/refresh/")
    assert response.data["new_jobs"] == 1  # only the student position
    job = FoundJob.objects.get()
    assert job.fit_score == 50  # python yes, verilog no

    # Running again doesn't add the same job twice
    response = client.post("/api/found-jobs/refresh/")
    assert response.data["new_jobs"] == 0


@pytest.mark.django_db
def test_refresh_reports_errors(monkeypatch):
    def broken_get(url, timeout):
        raise feed.requests.ConnectionError("no internet")

    monkeypatch.setattr(feed.requests, "get", broken_get)
    WatchedCompany.objects.create(name="Demo", source="LEVER", slug="demo")
    response = APIClient().post("/api/found-jobs/refresh/")
    assert response.data["new_jobs"] == 0
    assert "Demo" in response.data["errors"][0]


@pytest.mark.django_db
def test_save_found_job_to_my_applications():
    found = FoundJob.objects.create(company="Demo", title="Student", url="https://x.com/1",
                                    location="Haifa", fit_score=80)
    client = APIClient()
    response = client.post(f"/api/found-jobs/{found.id}/save/")
    assert response.status_code == 201, response.data  # shows the error if it fails
    assert JobApplication.objects.get().fit_score == 80
    # The saved job disappears from the found list
    assert client.get("/api/found-jobs/").data == []


@pytest.mark.django_db
def test_company_slug_is_validated():
    client = APIClient()
    response = client.post("/api/companies/", {"name": "X", "source": "LEVER", "slug": "my company!"}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_company_can_be_added_with_a_link():
    client = APIClient()
    response = client.post(
        "/api/companies/",
        {"name": "Mobileye", "source": "LEVER", "slug": "https://jobs.eu.lever.co/mobileye/abc?x=1"},
        format="json",
    )
    assert response.status_code == 201, response.data  # shows the error if it fails
    assert response.data["slug"] == "mobileye"
    assert response.data["source"] == "LEVER_EU"


@pytest.mark.django_db
def test_company_with_an_eu_greenhouse_link():
    response = APIClient().post(
        "/api/companies/",
        {"name": "NiCE", "source": "LEVER", "slug": "https://job-boards.eu.greenhouse.io/nice/jobs/5036389101"},
        format="json",
    )
    assert response.status_code == 201, response.data  # shows the error if it fails
    assert response.data["slug"] == "nice"
    assert response.data["source"] == "GREENHOUSE_EU"


@pytest.mark.django_db
def test_workday_link_explains_to_use_the_extension():
    response = APIClient().post(
        "/api/companies/",
        {"name": "NVIDIA", "source": "LEVER",
         "slug": "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/Israel-Yokneam/Student_JR1"},
        format="json",
    )
    assert response.status_code == 400
    assert "extension" in str(response.data["slug"])
    assert not WatchedCompany.objects.exists()


@pytest.mark.django_db
def test_company_with_a_smartrecruiters_link():
    response = APIClient().post(
        "/api/companies/",
        {"name": "Wix", "source": "LEVER", "slug": "https://jobs.smartrecruiters.com/Wix2/744000125462939-student"},
        format="json",
    )
    assert response.status_code == 201, response.data  # shows the error if it fails
    assert response.data["source"] == "SMARTRECRUITERS"
    assert response.data["slug"] == "Wix2"


def test_parse_smartrecruiters_details():
    data = {"jobAd": {"sections": {"jobDescription": {"text": "<p>Build things</p>"},
                                   "qualifications": {"text": "<li>Java</li>"}}}}
    assert parse_smartrecruiters_details(data) == "Build things\nJava"


@pytest.mark.django_db
def test_refresh_smartrecruiters(monkeypatch):
    details_requested = []

    def fake_get(url, headers, timeout):
        if "/postings?" in url:
            return FakeResponse({"content": [
                {"id": "111", "name": "Student xEngineer", "location": {"city": "Tel Aviv", "country": "il"}},
            ]})
        details_requested.append(url)
        return FakeResponse({"jobAd": {"sections": {"jobDescription": {"text": "<p>Java and React</p>"}}}})

    monkeypatch.setattr(feed.requests, "get", fake_get)
    WatchedCompany.objects.create(name="Wix", source="SMARTRECRUITERS", slug="Wix2")
    client = APIClient()
    assert client.post("/api/found-jobs/refresh/").data["new_jobs"] == 1
    job = FoundJob.objects.get()
    assert job.url == "https://jobs.smartrecruiters.com/Wix2/111"
    assert job.location == "Tel Aviv, il"
    assert "Java" in job.description

    # Second refresh: the job is known, so its details aren't loaded again
    assert client.post("/api/found-jobs/refresh/").data["new_jobs"] == 0
    assert len(details_requested) == 1
