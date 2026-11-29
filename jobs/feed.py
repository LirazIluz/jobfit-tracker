"""Automatic job feed: fetch open positions from companies' public job boards.

Many companies publish their open positions through the public APIs of their
recruiting systems (Greenhouse, Lever, SmartRecruiters). These APIs are meant to be
read by other sites, so no scraping is needed.

Comeet (used by many Israeli companies) renders each company's open positions into its
public careers page as JSON (COMPANY_POSITIONS_DATA), which is read here. It is less
stable than an API: if Comeet changes the page, the company shows an error.

Workday (NVIDIA, Intel, Marvell) and LinkedIn have no public API and block automatic
requests, so they are not supported here - use the browser extension for them, or
their email alerts (see email_alerts.py).
"""
import html
import json
import re

import requests

from .analyzer import CITIES, find_job_type, find_location, find_skills, fit_score, has_skill

TIMEOUT = 15  # seconds
HEADERS = {"Accept": "application/json", "User-Agent": "JobFit-Tracker (personal job search)"}
STUDENT_SEARCHES = ["student", "intern"]  # SmartRecruiters searches on its side
PAGE_SIZE = 100
MAX_PAGES = 5  # per search, so one company can't make the refresh endless
STUDENT_TITLE = re.compile(r"(?<![a-z])(student|intern|internship)(?![a-z])", re.IGNORECASE)
# Student jobs that are not in tech (a CS student wouldn't apply to them).
# Checked on the title only: "Software Engineer - Marketing Tech team" is rare, a PR student job isn't.
NON_TECH_TITLE = re.compile(
    r"(?<![a-z])(marketing|brand|branding|sales|business development|account manager|accountant|accounting|"
    r"finance|financial|payroll|bookkeep\w*|legal|paralegal|lawyer|recruit\w*|talent acquisition|"
    r"human resources|hr|people operations|office|front desk|receptionist|public relations|pr|"
    r"communications?|social media|content|copywrit\w*|customer success|customer support|procurement|"
    r"purchasing|logistics|administrative|admin assistant|pmo|project management office|"
    r"phd|ph\.d|msc|m\.sc|master'?s|postdoc)(?![a-z])",  # graduate degrees: not for B.Sc. students
    re.IGNORECASE,
)

API_URLS = {
    "GREENHOUSE": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    # EU boards (job-boards.eu.greenhouse.io) are served by the same API host
    "GREENHOUSE_EU": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "LEVER": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "LEVER_EU": "https://api.eu.lever.co/v0/postings/{slug}?mode=json",
}
# Greenhouse's own job page, with the application form. Some companies set their
# careers site as the job link instead, where the user has to search for the job again.
GREENHOUSE_JOB_PAGES = {
    "GREENHOUSE": "https://job-boards.greenhouse.io/{slug}",
    "GREENHOUSE_EU": "https://job-boards.eu.greenhouse.io/{slug}",
}
SMARTRECRUITERS_API = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"
COMEET_PAGE = "https://www.comeet.com/jobs/{slug}"  # slug = "company-name/UID", e.g. "acme/A1.00B"


def html_to_text(raw):
    """Turn an HTML job description into plain text."""
    text = html.unescape(raw or "")  # Greenhouse sends escaped HTML (&lt;p&gt;)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)  # remove all the other tags
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def parse_greenhouse(data, board_url=None):
    jobs = []
    for job in data.get("jobs", []):
        url = job.get("absolute_url", "")
        if board_url and job.get("id"):
            url = f"{board_url}/jobs/{job['id']}"  # direct link to the job and its form
        jobs.append({
            "title": job.get("title", ""),
            "url": url,
            "location": (job.get("location") or {}).get("name", ""),
            "description": html_to_text(job.get("content", "")),
        })
    return jobs


def parse_lever(data):
    jobs = []
    for job in data:
        parts = [job.get("descriptionPlain", "")]
        for section in job.get("lists", []):
            parts.append(section.get("text", ""))
            parts.append(html_to_text(section.get("content", "")))
        parts.append(job.get("additionalPlain", ""))
        jobs.append({
            "title": job.get("text", ""),
            "url": job.get("hostedUrl", ""),
            "location": (job.get("categories") or {}).get("location", ""),
            "description": "\n".join(p for p in parts if p),
        })
    return jobs


def fetch_smartrecruiters(slug):
    """Search the company's SmartRecruiters board for student/intern positions.

    The description isn't in the search results, so each job gets a details_url
    that is loaded only for new jobs (see load_description).
    """
    jobs = {}
    for search in STUDENT_SEARCHES:
        for page in range(MAX_PAGES):
            url = f"{SMARTRECRUITERS_API.format(slug=slug)}?q={search}&limit={PAGE_SIZE}&offset={page * PAGE_SIZE}"
            response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            response.raise_for_status()
            postings = response.json().get("content", [])
            for posting in postings:
                job_id = posting.get("id")
                if job_id and job_id not in jobs:
                    location = posting.get("location") or {}
                    jobs[job_id] = {
                        "title": posting.get("name", ""),
                        "url": f"https://jobs.smartrecruiters.com/{slug}/{job_id}",
                        "location": ", ".join(p for p in [location.get("city"), location.get("country")] if p),
                        "description": None,
                        "details_url": f"{SMARTRECRUITERS_API.format(slug=slug)}/{job_id}",
                    }
            if len(postings) < PAGE_SIZE:
                break
    return list(jobs.values())


def parse_smartrecruiters_details(data):
    """The description of one SmartRecruiters job."""
    sections = (data.get("jobAd") or {}).get("sections") or {}
    parts = [html_to_text((sections.get(name) or {}).get("text", ""))
             for name in ["jobDescription", "qualifications", "additionalInformation"]]
    return "\n".join(p for p in parts if p)


def load_description(job):
    """Load the description of a new job whose list didn't include it."""
    if job.get("description") is not None:
        return
    if job.get("details_kind") == "comeet_page":
        job["description"] = comeet_position_description(job["details_url"])
        return
    response = requests.get(job["details_url"], headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    job["description"] = parse_smartrecruiters_details(response.json())


def comeet_position_description(url):
    """The description from a Comeet job page: its JobPosting data for Google,
    or the "details" list that the page keeps for the position."""
    from .job_link import find_job_posting_data  # here: job_link imports this module

    response = requests.get(url, headers={"Accept": "text/html", "User-Agent": HEADERS["User-Agent"]},
                            timeout=TIMEOUT)
    response.raise_for_status()
    page = response.text
    posting = find_job_posting_data(page)
    if posting and posting.get("description"):
        return html_to_text(posting["description"])
    match = re.search(r'"details"\s*:\s*(?=\[)', page)
    if match:
        details, _ = json.JSONDecoder().raw_decode(page[match.end():])
        return "\n".join(html_to_text(d.get("value", "")) for d in details if isinstance(d, dict)).strip()
    return ""


def parse_comeet_page(page):
    """The positions that a Comeet careers page holds in COMPANY_POSITIONS_DATA."""
    match = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*", page)
    if not match:
        raise ValueError("No positions found on the Comeet page (the page format may have changed)")
    # raw_decode reads exactly one JSON value and ignores the rest of the script
    positions, _ = json.JSONDecoder().raw_decode(page[match.end():])
    jobs = []
    for position in positions:
        location = position.get("location") or {}
        place = location.get("name") or ", ".join(
            p for p in [location.get("city"), location.get("country")] if p)
        details = [html_to_text(d.get("value", "")) for d in position.get("details") or []
                   if isinstance(d, dict)]
        url = position.get("url_comeet_hosted_page") or position.get("url_active_page") or ""
        description = "\n".join(d for d in details if d)
        job = {"title": position.get("name", ""), "url": url, "location": place or "",
               "description": description}
        if not description:
            # The careers page often lists positions without their text: it is
            # loaded from the job's own page, only for jobs that are new
            job.update(description=None, details_url=url, details_kind="comeet_page")
        jobs.append(job)
    return jobs


def fetch_comeet(slug):
    response = requests.get(COMEET_PAGE.format(slug=slug),
                            headers={"Accept": "text/html", "User-Agent": HEADERS["User-Agent"]},
                            timeout=TIMEOUT)
    response.raise_for_status()
    return parse_comeet_page(response.text)


def fetch_company_jobs(source, slug):
    """Return all open positions of one company as a list of dicts."""
    if source == "SMARTRECRUITERS":
        return fetch_smartrecruiters(slug)
    if source == "COMEET":
        return fetch_comeet(slug)
    url = API_URLS[source].format(slug=slug)
    response = requests.get(url, timeout=TIMEOUT)
    response.raise_for_status()  # 404 = wrong company name (slug)
    data = response.json()
    if source.startswith("GREENHOUSE"):
        return parse_greenhouse(data, GREENHOUSE_JOB_PAGES[source].format(slug=slug))
    return parse_lever(data)


COMPANY_WORDS = re.compile(r"\b(ltd|inc|corp|corporation|israel|technologies|technology|co)\b")
PLACE_IN_TITLE = re.compile(r"\((?:hybrid|remote|on-?site)\)", re.IGNORECASE)


def job_key(company, title):
    """The same job from two sources gets the same key, for example
    ("NVIDIA", "Chip Design Student - Yokneam") and ("Nvidia Israel", "Chip Design Student")."""
    def clean(text):
        return " ".join(re.sub(r"[^a-z0-9+#]+", " ", (text or "").lower()).split())

    title = PLACE_IN_TITLE.sub("", title or "")
    parts = re.split(r"\s[-–|,]\s", title)
    places = [city.lower() for city in CITIES] + ["israel"]
    if len(parts) > 1 and any(place in parts[-1].lower() for place in places):
        title = " - ".join(parts[:-1])  # "Software Student - Haifa" -> "Software Student"
    return " ".join(COMPANY_WORDS.sub("", clean(company)).split()), clean(title)


def is_student_job(job):
    """A student/intern job in a technical field (not marketing, PR, HR, finance...)."""
    title = job["title"]
    return bool(STUDENT_TITLE.search(title)) and not NON_TECH_TITLE.search(title)


def refresh_feed(my_skills):
    """Fetch new student positions from all watched companies and save them.

    Also marks jobs as closed when the company doesn't publish them anymore.
    Uses only the regex analysis (free and fast). The AI analysis runs only when
    the user asks for it on a specific job, to save tokens.
    """
    from .models import FoundJob, WatchedCompany  # here to avoid a circular import
    from django.utils import timezone

    new_jobs = 0
    closed_jobs = 0
    errors = []
    # Jobs that came from email alerts: if a company's feed has the same job, the feed's
    # copy (with the description and the score) replaces the one from the email
    from_emails = {}
    for job in FoundJob.objects.exclude(origin="").filter(closed=False):
        from_emails.setdefault(job_key(job.company, job.title), []).append(job)
    for company in WatchedCompany.objects.all():
        try:
            jobs = fetch_company_jobs(company.source, company.slug)
            company.last_error = ""
        except Exception as e:
            company.last_error = str(e)[:300]
            errors.append(f"{company.name}: {company.last_error}")
            company.last_checked = timezone.now()
            company.save()
            continue  # don't close its jobs - we just couldn't check them
        company.last_checked = timezone.now()
        company.save()

        student_jobs = [job for job in jobs if job["url"] and is_student_job(job)]
        open_urls = {job["url"] for job in student_jobs}
        for job in student_jobs:
            known = FoundJob.objects.filter(url=job["url"]).first()
            if not known:
                # Maybe a job we know whose link changed: same title, and its old link is gone.
                # (Not just "same title" - a company can have two "Software Student" jobs.)
                known = (FoundJob.objects.filter(company=company.name, title=job["title"][:300], origin="")
                         .exclude(url__in=open_urls).first())
            if known:
                # Same job: update its link (it may have changed) and reopen it if needed
                if known.url != job["url"] or known.closed:
                    known.url = job["url"]
                    known.closed = False
                    known.save()
                continue
            try:
                load_description(job)  # SmartRecruiters: only for new jobs
            except Exception as e:
                job["description"] = ""  # keep the job, the title is still useful
                errors.append(f"{company.name}: could not load '{job['title']}' ({str(e)[:100]})")
            text = f'{job["title"]}\n{job["location"]}\n{job["description"]}'
            skills = find_skills(text)
            FoundJob.objects.create(
                company=company.name,
                title=job["title"][:300],
                url=job["url"],
                location=job["location"][:200] or find_location(text),
                description=job["description"],
                job_type=find_job_type(text),
                skills_found=skills,
                skills_missing=[s for s in skills if not has_skill(s, my_skills)],
                fit_score=fit_score(skills, my_skills) if skills else None,  # no tech skills found
            )
            new_jobs += 1
            for duplicate in from_emails.pop(job_key(company.name, job["title"]), []):
                duplicate.closed = True
                duplicate.save()

        # Jobs of this company that are no longer published were closed
        # (only jobs from this feed - a job of the same company from an email alert stays)
        closed_jobs += (FoundJob.objects.filter(company=company.name, closed=False, origin="")
                        .exclude(url__in=open_urls).update(closed=True))
    return {"new_jobs": new_jobs, "closed_jobs": closed_jobs, "errors": errors}
