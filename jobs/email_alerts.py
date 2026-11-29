"""Add jobs from job alert emails (LinkedIn, Workday sites like NVIDIA and Intel, Amazon).

These sites don't allow reading their jobs automatically, but they send job alerts by
email - so JobFit reads those emails. It connects to the mailbox with IMAP, in read-only
mode (emails stay unread), and opens only emails from known job alert senders. From each
email it keeps only the job title, company, location and link - nothing else is stored.

Settings, in the .env file (never in the code):
    EMAIL_ADDRESS=you@gmail.com
    EMAIL_APP_PASSWORD=...        a Gmail "app password", not the real password
    EMAIL_IMAP_HOST=imap.gmail.com   (optional)
    ALERT_SENDERS=...             (optional, comma separated, replaces the default list)
"""
import datetime
import email
import email.policy
import imaplib
import os
import re
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import urlparse

from .analyzer import find_job_type
from .feed import is_student_job, job_key

DEFAULT_SENDERS = [
    "jobalerts-noreply@linkedin.com",
    "jobs-noreply@linkedin.com",
    "myworkday.com",       # Workday job alerts (NVIDIA, Intel, Marvell...)
    "amazon.jobs",         # Amazon / Annapurna Labs
]
DAYS_BACK = 14
MAX_EMAILS = 100
TIMEOUT = 30
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Links that point to a single job, and the site's name
JOB_LINKS = [
    (re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)"), "LinkedIn"),
    (re.compile(r"myworkdayjobs\.com/.+/job/"), "Workday"),
    (re.compile(r"amazon\.jobs/[a-z-]*/?jobs/\d+"), "Amazon"),
]
GENERIC_LINK_TEXT = {"view job", "apply", "apply now", "see job", "see all jobs", "view all jobs",
                     "learn more", "unsubscribe", "manage alerts", "view more jobs"}


def imap_date(day):
    """IMAP wants English month names, whatever the computer's language is."""
    return f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}"


def is_configured():
    return bool(os.getenv("EMAIL_ADDRESS") and os.getenv("EMAIL_APP_PASSWORD"))


def alert_senders():
    custom = os.getenv("ALERT_SENDERS", "")
    senders = [s.strip().lower() for s in custom.split(",") if s.strip()]
    return senders or DEFAULT_SENDERS


def fetch_alert_messages(days=DAYS_BACK):
    """Job alert emails from the last days (read-only: they stay unread)."""
    since = imap_date(datetime.date.today() - datetime.timedelta(days=days))
    senders = alert_senders()
    messages = []
    with imaplib.IMAP4_SSL(os.getenv("EMAIL_IMAP_HOST", "imap.gmail.com"), timeout=TIMEOUT) as imap:
        imap.login(os.environ["EMAIL_ADDRESS"], os.environ["EMAIL_APP_PASSWORD"])
        imap.select("INBOX", readonly=True)
        ids = set()
        for sender in senders:
            status, data = imap.search(None, "FROM", f'"{sender}"', "SINCE", since)
            if status == "OK" and data and data[0]:
                ids.update(data[0].split())
        for message_id in sorted(ids, key=int)[-MAX_EMAILS:]:
            status, data = imap.fetch(message_id, "(BODY.PEEK[])")  # PEEK = don't mark as read
            if status != "OK" or not data or not isinstance(data[0], tuple):
                continue
            message = email.message_from_bytes(data[0][1], policy=email.policy.default)
            # IMAP "FROM" matches anywhere in the header, so check the sender again
            sender_address = parseaddr(str(message.get("From", "")))[1].lower()
            if any(sender in sender_address for sender in senders):
                messages.append(message)
    return messages


class LinkCollector(HTMLParser):
    """Turns an email's HTML into a list of ("link", url, text, pieces) and ("text", text) items.

    pieces are the separate texts inside the link: LinkedIn puts the title, the company
    and the place inside one link, as separate lines.
    """

    def __init__(self):
        super().__init__()
        self.items = []
        self.href = None
        self.link_text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href") or ""
            self.link_text = []

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.items.append(("link", self.href, " ".join(self.link_text), list(self.link_text)))
            self.href = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text:
            return
        if self.href is not None:
            self.link_text.append(text)
        else:
            self.items.append(("text", text))


def clean_job_url(url):
    """Remove tracking from the link, so the same job always has the same link."""
    linkedin = re.search(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)", url)
    if linkedin:
        return f"https://www.linkedin.com/jobs/view/{linkedin.group(1)}/"
    return url.split("?")[0]


def company_from_sender(message):
    name = parseaddr(str(message.get("From", "")))[0]
    return re.sub(r"\b(careers?|jobs?|recruiting|talent|team|alerts?)\b", "", name, flags=re.IGNORECASE).strip(" -|")


def company_from_url(url):
    host = urlparse(url).hostname or ""
    if host.endswith("myworkdayjobs.com"):
        return host.split(".")[0].capitalize()        # nvidia.wd5.myworkdayjobs.com -> Nvidia
    if host.endswith("amazon.jobs"):
        return "Amazon"
    return ""


def jobs_from_email(message):
    """Find the jobs in one alert email: [{title, company, location, url, origin}]."""
    part = message.get_body(preferencelist=("html",))
    if part is None:
        return []
    collector = LinkCollector()
    collector.feed(part.get_content())
    items = collector.items

    jobs = {}
    for index, item in enumerate(items):
        if item[0] != "link":
            continue
        _, url, text, pieces = item
        site = next((name for pattern, name in JOB_LINKS if pattern.search(url)), None)
        if not site or not pieces or pieces[0].lower() in GENERIC_LINK_TEXT or len(pieces[0]) > 150:
            continue
        clean_url = clean_job_url(url)
        if clean_url in jobs:
            continue  # the same job appears as a picture link and a title link

        # "Company · Location" is inside the link (after the title) or in the texts right after it
        text = pieces[0]
        after = pieces[1:]
        for following in items[index + 1:index + 6]:
            if following[0] == "link":
                break
            after.append(following[1])
        with_dot = next((piece for piece in after if "·" in piece), None)
        if with_dot:
            after = [with_dot] + [piece for piece in after if piece is not with_dot]
        company, location = "", ""
        if after:
            if "·" in after[0]:
                company, _, location = (piece.strip() for piece in after[0].partition("·"))
            else:
                company = after[0]
                location = after[1] if len(after) > 1 else ""
        if site != "LinkedIn":  # the company is in the link or the sender, the text after is the place
            company = company_from_url(url) or company_from_sender(message) or company
            location = after[0] if after else ""
        jobs[clean_url] = {"title": text, "company": company[:200], "location": location[:200],
                           "url": clean_url, "origin": f"{site} email"}
    return list(jobs.values())


def import_email_alerts():
    """Save the new student jobs from the job alert emails as found jobs."""
    from .models import FoundJob  # here to avoid a circular import

    if not is_configured():
        return {"configured": False, "new_jobs": 0, "errors": []}
    try:
        messages = fetch_alert_messages()
    except (imaplib.IMAP4.error, OSError) as e:
        return {"configured": True, "new_jobs": 0, "errors": [f"Email alerts: {str(e)[:150]}"]}

    # Jobs from emails leave the list when they no longer pass the filters (e.g. PhD jobs
    # after that filter was added) or when a company's feed has the same job
    feed_keys = {job_key(job.company, job.title) for job in FoundJob.objects.filter(origin="", closed=False)}
    seen_keys = set()
    for old in FoundJob.objects.exclude(origin="").filter(closed=False).order_by("id"):
        key = job_key(old.company, old.title)
        # the same job twice from emails (saved before duplicates were checked): keep the first
        if not is_student_job({"title": old.title}) or key in feed_keys or key in seen_keys:
            old.closed = True
            old.save()
        seen_keys.add(key)

    # The same job may already be in the list from a company's feed or another alert
    known_keys = {job_key(job.company, job.title) for job in FoundJob.objects.filter(closed=False)}

    new_jobs = 0
    for message in messages:
        for job in jobs_from_email(message):
            if not is_student_job(job):
                continue
            known = FoundJob.objects.filter(url=job["url"]).first()
            if known:
                # A job saved from an email before: refresh its details (they may be better now)
                if known.origin == job["origin"] and job["company"] and (
                        known.company != job["company"] or known.title != job["title"][:300]):
                    known.company, known.title, known.location = job["company"], job["title"][:300], job["location"]
                    known.save()
                continue
            key = job_key(job["company"], job["title"])
            if key in known_keys:
                continue
            known_keys.add(key)
            # The email has no description, so there is no fit score yet:
            # the user opens the job and analyzes it with the extension
            FoundJob.objects.create(
                company=job["company"] or "Unknown company",
                title=job["title"][:300],
                url=job["url"],
                location=job["location"],
                job_type=find_job_type(job["title"]),
                fit_score=None,
                origin=job["origin"],
            )
            new_jobs += 1
    return {"configured": True, "new_jobs": new_jobs, "errors": []}
