"""Read a job posting from its link, so the user doesn't have to copy the text.

Links to Lever, Greenhouse and SmartRecruiters jobs are read through their public
APIs. Other pages are downloaded and their text is extracted - first from the
JobPosting data that many career sites add for Google (JSON-LD), otherwise from the
page itself. Sites that block this or build the page with JavaScript (LinkedIn,
Workday) can't be read - for them the user gets a message to use the extension.
"""
import html
import ipaddress
import json
import re
import socket
from urllib.parse import urljoin, urlparse

import requests

from .feed import HEADERS, TIMEOUT, html_to_text, parse_greenhouse, parse_lever, parse_smartrecruiters_details

MAX_PAGE_SIZE = 3 * 1024 * 1024  # 3 MB
MAX_REDIRECTS = 3
MIN_TEXT_LENGTH = 200  # less than this is not a real job posting
BLOCKED_SITES = {
    "linkedin.com": "LinkedIn",
    "myworkdayjobs.com": "Workday",
    "indeed.com": "Indeed",
    "glassdoor.com": "Glassdoor",
}
EXTENSION_HINT = "Open the job page and use the JobFit browser extension instead."


class JobLinkError(Exception):
    """A message for the user: why this link can't be read."""


def check_public_address(url):
    """Allow only http(s) links to public internet addresses.

    The server downloads the link, so without this check a link like
    http://127.0.0.1:8000/admin/ or http://192.168.1.1 would make it read
    pages from my own computer or network (SSRF).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise JobLinkError("Please paste a full link that starts with https://")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, None)}
    except socket.gaierror:
        raise JobLinkError("This site was not found. Check the link.")
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            raise JobLinkError("This link points to a private address and can't be read.")


def get(url, **kwargs):
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
    response.raise_for_status()
    return response


def job(title, company, location, description, url):
    return {"title": title or "", "company": company or "", "location": location or "",
            "description": description or "", "url": url}


# ---------- job boards with an API ----------

def from_lever(host, parts, url):
    """jobs.lever.co/<company>/<job id>"""
    api = "https://api.eu.lever.co" if host.startswith("jobs.eu.") else "https://api.lever.co"
    data = get(f"{api}/v0/postings/{parts[0]}/{parts[1]}?mode=json").json()
    parsed = parse_lever([data])[0]
    return job(parsed["title"], parts[0].capitalize(), parsed["location"], parsed["description"], url)


def from_greenhouse(parts, url):
    """job-boards.greenhouse.io/<company>/jobs/<job id> (also the EU and old 'boards.' links)"""
    data = get(f"https://boards-api.greenhouse.io/v1/boards/{parts[0]}/jobs/{parts[2]}").json()
    parsed = parse_greenhouse({"jobs": [data]})[0]
    company = data.get("company_name") or parts[0].capitalize()
    return job(parsed["title"], company, parsed["location"], parsed["description"], url)


def from_smartrecruiters(parts, url):
    """jobs.smartrecruiters.com/<company>/<job id>-<job-name>"""
    job_id = parts[1].split("-")[0]
    data = get(f"https://api.smartrecruiters.com/v1/companies/{parts[0]}/postings/{job_id}").json()
    location = data.get("location") or {}
    return job(data.get("name"), (data.get("company") or {}).get("name") or parts[0],
               ", ".join(p for p in [location.get("city"), location.get("country")] if p),
               parse_smartrecruiters_details(data), url)


# ---------- any other page ----------

def download_page(url):
    """Download a page, checking every redirect too (a redirect could lead to a private address)."""
    for _ in range(MAX_REDIRECTS + 1):
        check_public_address(url)
        response = get(url, allow_redirects=False, stream=True)
        if response.is_redirect:
            url = urljoin(url, response.headers.get("Location", ""))
            continue
        if "html" not in response.headers.get("Content-Type", ""):
            raise JobLinkError("This link is not a web page.")
        content = response.raw.read(MAX_PAGE_SIZE + 1, decode_content=True)
        if len(content) > MAX_PAGE_SIZE:
            raise JobLinkError("This page is too large.")
        has_charset = "charset" in response.headers.get("Content-Type", "").lower()
        encoding = response.encoding if has_charset else "utf-8"  # most sites today are utf-8
        return content.decode(encoding, errors="replace"), url
    raise JobLinkError("This link redirects too many times.")


def find_job_posting_data(page):
    """The JobPosting data (JSON-LD) that many career sites add to the page for Google Jobs."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page,
                            flags=re.IGNORECASE | re.DOTALL):
        try:
            data = json.loads(html.unescape(block.strip()))
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def posting_location(data):
    places = data.get("jobLocation") or []
    if isinstance(places, dict):
        places = [places]
    cities = []
    for place in places:
        address = (place.get("address") or {}) if isinstance(place, dict) else {}
        if isinstance(address, dict):
            city = ", ".join(p for p in [address.get("addressLocality"), address.get("addressCountry")]
                             if isinstance(p, str) and p)
            if city:
                cities.append(city)
    return "; ".join(cities)


def from_web_page(url):
    page, final_url = download_page(url)
    data = find_job_posting_data(page)
    if data:
        company = data.get("hiringOrganization") or {}
        company = company.get("name", "") if isinstance(company, dict) else str(company)
        description = html_to_text(data.get("description", ""))
        result = job(data.get("title"), company, posting_location(data), description, url)
    else:
        # No structured data: take the visible text of the page
        page_title = re.search(r"<title[^>]*>(.*?)</title>", page, flags=re.IGNORECASE | re.DOTALL)
        body = re.sub(r"<(head|script|style|noscript|svg|nav|header|footer)\b.*?</\1>", " ", page,
                      flags=re.IGNORECASE | re.DOTALL)
        title = html.unescape(page_title.group(1)).strip() if page_title else ""
        result = job(title, urlparse(final_url).hostname.removeprefix("www."), "", html_to_text(body), url)
    # Structured data is surely a job; plain page text that short is probably a page built with JavaScript
    if not result["description"] or (not data and len(result["description"]) < MIN_TEXT_LENGTH):
        raise JobLinkError("Couldn't find the job description on this page. " + EXTENSION_HINT)
    return result


def fetch_job_from_link(url):
    """Return {title, company, location, description, url} of the job in the link."""
    url = url.strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    for domain, name in BLOCKED_SITES.items():
        if host == domain or host.endswith("." + domain):
            raise JobLinkError(f"{name} doesn't allow reading its jobs automatically. {EXTENSION_HINT}")

    parts = [p for p in parsed.path.split("/") if p]
    try:
        if host in ("jobs.lever.co", "jobs.eu.lever.co") and len(parts) >= 2:
            return from_lever(host, parts, url)
        if host.endswith("greenhouse.io") and len(parts) >= 3 and parts[1] == "jobs":
            return from_greenhouse(parts, url)
        if host == "jobs.smartrecruiters.com" and len(parts) >= 2:
            return from_smartrecruiters(parts, url)
        return from_web_page(url)
    except JobLinkError:
        raise
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        if code == 404:
            raise JobLinkError("This job was not found - maybe it was closed.")
        raise JobLinkError(f"The site answered with an error ({code}). {EXTENSION_HINT}")
    except requests.RequestException:
        raise JobLinkError("Couldn't reach this site. Check the link and your internet connection.")
