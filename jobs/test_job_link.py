"""Getting a job posting from its link."""
import io

import pytest
import requests
from rest_framework.test import APIClient

from jobs import job_link

pytestmark = pytest.mark.django_db

JOB_PAGE = b"""<html><head><title>Careers</title>
<script type="application/ld+json">{"@type": "JobPosting", "title": "Software Student",
 "hiringOrganization": {"name": "Acme"},
 "jobLocation": {"address": {"addressLocality": "Haifa", "addressCountry": "IL"}},
 "description": "&lt;p&gt;We are looking for a student with Python, SQL and Git. Studying CS, available 2-3 days a week. You will build internal tools and automation for the R&amp;D teams.&lt;/p&gt;"}</script>
</head><body><div id="root"></div></body></html>"""


class FakeRaw(io.BytesIO):
    def read(self, size=-1, decode_content=False):
        return super().read(size)


class FakeResponse:
    def __init__(self, data=None, page=b"", content_type="application/json", status=200, location=None):
        self.data = data
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        if location:
            self.headers["Location"] = location
        self.is_redirect = status in (301, 302)
        self.raw = FakeRaw(page)
        self.encoding = "utf-8"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self.data


@pytest.fixture
def web(monkeypatch):
    """A fake internet: pages[url] = FakeResponse. 'intranet' is a private address."""
    pages = {}
    requested = []

    def fake_get(url, headers, timeout, **kwargs):
        requested.append(url)
        return pages[url]

    def fake_dns(host, port):
        address = "10.0.0.5" if host == "intranet" else "93.184.216.34"
        return [(0, 0, 0, "", (address, 0))]

    monkeypatch.setattr(job_link.requests, "get", fake_get)
    monkeypatch.setattr(job_link.socket, "getaddrinfo", fake_dns)
    return pages, requested


def fetch(url):
    return APIClient().post("/api/fetch-job/", {"url": url}, format="json")


def test_lever_link_uses_the_api(web):
    pages, _ = web
    pages["https://api.eu.lever.co/v0/postings/mobileye/abc?mode=json"] = FakeResponse({
        "text": "Algorithm Student", "categories": {"location": "Jerusalem"},
        "descriptionPlain": "C++ and Python", "lists": [],
    })
    response = fetch("https://jobs.eu.lever.co/mobileye/abc")
    assert response.status_code == 200
    assert response.data["title"] == "Algorithm Student"
    assert response.data["company"] == "Mobileye"
    assert response.data["url"] == "https://jobs.eu.lever.co/mobileye/abc"


def test_greenhouse_link_uses_the_api(web):
    pages, _ = web
    pages["https://boards-api.greenhouse.io/v1/boards/nice/jobs/123"] = FakeResponse({
        "title": "Student Software Engineer", "company_name": "NICE",
        "location": {"name": "Raanana"}, "content": "&lt;p&gt;Java&lt;/p&gt;",
    })
    response = fetch("https://job-boards.eu.greenhouse.io/nice/jobs/123?gh_jid=123")
    assert response.data["company"] == "NICE"
    assert response.data["description"] == "Java"


def test_career_page_with_job_posting_data(web):
    pages, _ = web
    pages["https://careers.acme.com/jobs/1"] = FakeResponse(page=JOB_PAGE, content_type="text/html")
    response = fetch("https://careers.acme.com/jobs/1")
    assert response.status_code == 200
    assert response.data["title"] == "Software Student"
    assert response.data["company"] == "Acme"
    assert response.data["location"] == "Haifa, IL"
    assert "Python, SQL and Git" in response.data["description"]


def test_page_built_with_javascript_suggests_the_extension(web):
    pages, _ = web
    pages["https://careers.acme.com/app"] = FakeResponse(page=b"<html><body><div id='root'></div></body></html>",
                                                         content_type="text/html")
    response = fetch("https://careers.acme.com/app")
    assert response.status_code == 400
    assert "extension" in response.data["error"]


def test_linkedin_is_not_downloaded(web):
    _, requested = web
    response = fetch("https://www.linkedin.com/jobs/view/123")
    assert response.status_code == 400
    assert "extension" in response.data["error"]
    assert requested == []


def test_private_addresses_are_blocked(web):
    """The server must not be used to read pages from my own computer or network (SSRF)."""
    _, requested = web
    assert fetch("http://intranet/admin").status_code == 400
    assert fetch("file:///C:/Users/secret.txt").status_code == 400
    assert requested == []


def test_redirect_to_a_private_address_is_blocked(web):
    pages, requested = web
    pages["https://short.link/x"] = FakeResponse(status=302, location="http://intranet/admin")
    response = fetch("https://short.link/x")
    assert response.status_code == 400
    assert requested == ["https://short.link/x"]  # the private page was never requested


def test_closed_job(web):
    pages, _ = web
    pages["https://api.lever.co/v0/postings/demo/old?mode=json"] = FakeResponse(status=404)
    response = fetch("https://jobs.lever.co/demo/old")
    assert response.status_code == 400
    assert "not found" in response.data["error"]
