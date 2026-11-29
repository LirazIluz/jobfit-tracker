# JobFit Tracker

![Tests](https://github.com/LirazIluz/jobfit-tracker/actions/workflows/tests.yml/badge.svg)

![JobFit Tracker screenshot](docs/screenshot.png)

A web app and REST API for tracking job applications and analyzing job postings.

I built this project while searching for a student position: every day I received
several job postings and had to check the location, whether it's a student role,
which skills it requires, and whether I had already applied. JobFit Tracker
automates this.

## Features

### Find jobs
- **Today** – the first thing you see: how many new jobs arrived, upcoming interviews and other next steps, applications waiting 14+ days for an answer (time for a follow-up email) and saved jobs you haven't applied to yet
- **Automatic job feed** – follow companies that publish their jobs on Greenhouse, Lever, SmartRecruiters or Comeet (for example Mobileye on Lever). "Find new jobs" fetches their open positions through the public job-board APIs and keeps only student/intern roles in tech (marketing, PR, HR and finance student jobs are skipped). Jobs that the company stopped publishing are marked as closed and removed. Can also run as a command: `python manage.py fetch_jobs`
- **Job alert emails** – LinkedIn and Workday sites (NVIDIA, Intel) don't allow reading their jobs, but they send job alerts by email. JobFit reads those emails (read-only, only from known alert senders) and adds the student jobs to the feed
- **Entry requirements check** – finds requirements like "graduation by 2027 – a must", "at least 3 semesters left", "GPA 85+", "3rd–5th semester", "3 days a week" or "B.Sc. in Electrical Engineering" in the posting and compares them with your profile: ✓ when you meet them, ⚠️ when you don't (for example "graduation by 2027 required (yours: 2028)")
- **Clear job cards** – fit score in color (green / orange / grey; jobs from alert emails get a guess from the title, like "~70%", until you analyze them), the requirements check, the skills you have and the ones you're missing, when the job was found, sort by best match (skills fit, requirements you don't meet, your city) or newest, a city filter, an "Only tech" filter and "NEW" marks
- **Job from a link** – paste a link instead of the text: Lever, Greenhouse and SmartRecruiters links are read through their APIs, other career pages through the JobPosting data they publish for Google. Sites that don't allow it (LinkedIn, Workday) get a message to use the extension
- **Browser extension** – on any job page (LinkedIn, NVIDIA, Intel, company sites), one click analyzes the page and saves the job

### Decide
- **CV upload** – upload your CV (PDF) and an LLM extracts your skills into a profile, which all the analyses use. You can fix the skills by hand. The PDF itself is not stored
- **One "Analyze" button** – an LLM (Google Gemini) reads the posting, understands alternatives ("Java, C++, or C#") and nice-to-have skills, and writes a short fit summary. When the AI is not available it falls back to a regex analysis, so there is always an answer
- **Fit score** – how many of the required skills you already have, calculated in code (not by the AI) so it is consistent. Other names of a skill count too ("k8s" = Kubernetes, "version control" = Git)
- **No duplicates** – the same job from two sources (a company's feed and a LinkedIn alert, or two alerts) is shown once, preferring the copy that has the description

### Apply
- **🚀 Apply** – one button on every job: a tailored CV (PDF when Microsoft Word is installed, otherwise Word), the job saved as "Applied" with the date, and a link straight to the application form
- **Tailored CV for every job** – the AI rewrites only the title and the profile with the job's wording and reorders the skills. You review and edit the changes. The code blocks any skill that is not in your original CV. An **ATS keywords** line shows which of the posting's skill words are in the CV: ✓ same words, ⚠️ you have it under another name ("Git" vs. "version control"), ✗ not in your CV (and not added)
- **Fill application forms** – save your details once and the extension fills the empty fields it recognizes (name, email, phone, LinkedIn, GitHub, university, GPA...). It never submits - you check the form and click Submit
- **Saved answers** – answers to questions that repeat in forms ("family member working here?", "visa sponsorship?", "how did you hear about us?"). When a question contains your saved words, the extension chooses your answer in a dropdown, Yes/No buttons or a text field

### Track
- **My applications** – filter by status, a link to each job, notes (contact person, questions they asked) and the date of the next step (interview, home assignment), highlighted when it is close
- **Follow-up reminders** – applications with no answer for 14 days are marked, with a counter on the tab
- **Duplicate detection** – the same job can't be saved twice (case-insensitive)

### Under the hood
- **REST API** – full CRUD for applications, plus endpoints for the feed, analysis, profile and CV tailoring
- **Reliable AI calls** – when Gemini is busy, JobFit waits longer before each new attempt (exponential backoff) and then switches to a second model
- **Security** – XSS protection in the interface (`textContent` only), SSRF protection when reading links, API keys and personal details only in local files
- **Works on a phone** – the layout adapts to small screens, and keyboard users see where the focus is
- **Automated tests** – 121 tests with pytest (analyzer, API, CV upload, AI fallback and retries, job feed, closed jobs, job links, application details, CV tailoring and the apply flow), run on every push with GitHub Actions

## Tech Stack

Python · Django · Django REST Framework · SQLite · Google Gemini API · pypdf · python-docx · pytest · Git · Docker · GitHub Actions · HTML · CSS · JavaScript

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET, POST | `/api/jobs/` | List all saved jobs / add a new job |
| GET, PUT, PATCH, DELETE | `/api/jobs/<id>/` | View, update or delete a job |
| POST | `/api/analyze/` | Analyze a job posting (keyword + regex) |
| POST | `/api/analyze-ai/` | Analyze a job posting with AI (Gemini) |
| POST | `/api/analyze-smart/` | AI analysis with automatic fallback to regex (used by the web interface) |
| POST | `/api/fetch-job/` | Read a job posting from its link (`{"url": "..."}`) |
| GET, POST, DELETE | `/api/companies/` | Companies whose job boards are checked automatically |
| GET | `/api/found-jobs/` | Student positions found by the feed, sorted by fit |
| POST | `/api/found-jobs/refresh/` | Check all watched companies for new positions |
| POST | `/api/found-jobs/<id>/save/` | Move a found job to my applications |
| PATCH | `/api/found-jobs/<id>/` | Hide a found job (`{"hidden": true}`) |
| POST | `/api/profile/upload-template/` | Upload my CV as a Word file, used as the template for tailored CVs |
| POST | `/api/tailor-cv/` | Propose a tailored title, profile and skills order for a job posting |
| POST | `/api/tailor-cv/download/` | Build the tailored Word file from the approved changes |
| POST | `/api/profile/upload-cv/` | Upload a CV (PDF, multipart field `cv`) and extract skills with AI |
| GET, PUT, PATCH | `/api/profile/` | View or edit my skills and background |

## Example

`POST /api/analyze/`

```json
{"text": "Software Engineering Student - Yokneam, Part time. Linux, C++, Python, Git and Verilog."}
```

Response:

```json
{
  "location": "Yokneam",
  "job_type": "STUDENT",
  "skills_found": ["python", "c++", "linux", "git", "verilog"],
  "skills_missing": ["verilog"],
  "fit_score": 80
}
```

## Getting Started

```bash
git clone https://github.com/LirazIluz/jobfit-tracker.git
cd jobfit-tracker
python -m venv venv
venv\Scripts\activate        # on Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

To use the AI analysis, create a `.env` file in the project folder with your Gemini API key
(free at https://aistudio.google.com):

```
GEMINI_API_KEY=your_key_here
```

Then open http://127.0.0.1:8000/

### On Windows: start with a double-click

After the first setup, double-click **`start.bat`** in the project folder: it starts the
server and opens the browser. Tip: right-click `start.bat` → *Send to* → *Desktop (create shortcut)*.

### Check for new jobs every morning

`fetch_jobs.bat` fetches new student positions from the companies you follow.
To run it every day at 08:30, open the Command Prompt and run (once):

```
schtasks /create /tn "JobFit fetch jobs" /tr "C:\path\to\jobfit-tracker\fetch_jobs.bat" /sc daily /st 08:30
```

The new jobs are waiting (marked "NEW") the next time you open the app.

## Run with Docker

```bash
docker build -t jobfit-tracker .
docker run -p 8000:8000 jobfit-tracker
```

## Browser Extension

1. Run the server (`python manage.py runserver`).
2. In Chrome, open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**
   and choose the `extension` folder of this project.
3. Open any job posting, click the JobFit icon and then **🔍 Analyze this job**. For a cleaner
   analysis, select the job description on the page first.
4. On an application form, click **✍️ Fill application form**. It fills the details from
   *My profile → Details for application forms*. Check them, upload your CV and submit yourself.

After updating the extension's files, click the reload button (↻) of JobFit in `chrome://extensions`.

The extension reads only the page you are on when you click it (`activeTab`) and talks
only to the local server (`http://127.0.0.1:8000`). It can also fill forms inside
Greenhouse and Lever frames, which many company career pages embed.

## Job Alert Emails

To get jobs from LinkedIn and from Workday sites (NVIDIA, Intel, Marvell) into the feed:

1. Create job alerts on those sites (for example "Student" + "Israel" on LinkedIn, or a saved
   search on a company's Workday careers site), sent to your Gmail.
2. In your Google account, turn on 2-Step Verification and create an **app password**
   (Google Account → Security → App passwords). It is a separate password that only lets
   JobFit read mail, and you can delete it at any time.
3. Add to `.env` (never commit this file):

```
EMAIL_ADDRESS=you@gmail.com
EMAIL_APP_PASSWORD=your_app_password
```

"Find new jobs" then also reads alert emails from the last 14 days. Jobs from emails have only
a title, so their fit shows "?" - open the job and analyze it with the browser extension.

JobFit opens the mailbox read-only (emails stay unread), opens only emails from known alert
senders (`jobalerts-noreply@linkedin.com`, `myworkday.com`, `amazon.jobs` - change them with
`ALERT_SENDERS` in `.env`) and stores only the title, company, location and link of each job.

## Running Tests

```bash
pytest -v
```

## Interesting Problems

### Skill matching with regex

Simple substring matching (`"git" in text`) produced false positives –
"git" was found inside "digital" and "rest" inside "interested".
I fixed it using regular expressions with lookarounds:

```python
pattern = r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9+#])"
```

I used lookarounds instead of `\b` because `\b` doesn't work for skills
that end with non-word characters, such as `c++` and `c#`.

Adding "c" as a skill revealed another bug: it was matched inside "c++".
The tests caught it, and I fixed it by also excluding "+" and "#" after a match.

Later, testing on a real job posting revealed the same bug in location detection:
"Omer" was found inside "customers". I applied the same regex fix to
location and job-type detection and added tests for it.

### Keyword matching vs. AI

Keyword matching can't understand context: for "Java, C++, or C#" it marked C# as
missing, and it treated "Kubernetes – advantage" as a requirement.
I added an AI analysis with Gemini. At first the model also marked C# as missing,
so I improved the prompt: alternatives are returned as one item ("java / c++ / c#"),
with an explicit example, and related skills are treated as the same
(git = version control).

### From hardcoded skills to a CV-based profile

At first, my skills were a list written in the code, so the tool only worked for me.
After feedback on a presentation of the project, I added a CV upload: the text is
extracted from the PDF (pypdf) and Gemini returns the skills as JSON. Because the AI
can make mistakes, the user sees the extracted skills and can fix them. For privacy,
emails and phone numbers are removed before the text is sent to the AI, and
only the skills and a short summary are saved, not the CV file. The CV text is placed
between markers in the prompt and the model is told to treat it as data, to reduce
prompt injection. The tests mock the PDF reader and the AI call, so they run without
a real PDF or an API key.

### One button instead of two

The interface had two buttons ("Analyze" and "Analyze with AI"), which was confusing.
One suggestion was to run both and keep the higher score, but that would make the
results look better than they are. Instead, the server uses the AI first and falls back
to the regex analysis only when the AI fails (no API key, server busy, timeout) –
a "graceful degradation" pattern. The result says which analysis was used, and the
score that is saved in the table is the one the user actually saw.

### Removing the copy-paste

After the presentation, the feedback was that copying every posting into the app is
too much manual work. Scraping job sites isn't a good solution: LinkedIn blocks it and
doesn't allow it, and many career sites build the page with JavaScript. Instead:

- **Job feed** – many companies publish their positions through the public APIs of
  Greenhouse, Lever and SmartRecruiters, which are meant to be read by other sites.
  SmartRecruiters doesn't send the description in the search results, so it is
  loaded only for jobs that are new - not for every job on every refresh. The feed uses only
  the free regex analysis for every new job, and the AI analysis runs only when I open
  a specific job – to keep the AI costs low.
- **Browser extension** – for everything else, the extension reads the page I'm
  already looking at (after I logged in), so it works on any site.

I also tried Workday (NVIDIA, Intel, Marvell, KLA), whose career pages load their
data from an internal JSON address. It worked in the tests with mocked responses,
but the real servers answered every request with `429 Too Many Requests` - even the
first one. Workday blocks requests that don't come from a browser. Making the
requests look like a browser would mean bypassing a protection the site added on
purpose, and it would break again with their next update, so I removed it: a Workday
link now gets a message that points to the extension, and for those companies I use
Workday's own saved-search email alerts.

I chose not to apply automatically: application forms ask legal questions (export
control, conflicts of interest) that shouldn't be answered without a person checking,
and a tailored CV works better than mass applications.

### Tailored CVs without invented skills

The biggest risk in letting an AI rewrite a CV is that it adds skills I don't have.
A prompt rule ("never add skills") is not enough, so the rules are enforced in code:
the AI may only change the title, the profile and the *order* of the skills; any
skill in the new text that doesn't appear in the original CV is flagged and the
download is refused, and a skills line is accepted only if it contains exactly the
same items. I always review and can edit the changes before downloading.

### When the AI is busy

Gemini sometimes answers `503 UNAVAILABLE` ("high demand"). Retrying right away
usually fails again, so `ask_gemini_json` waits 2 seconds and then 4 ("exponential
backoff"), and if the main model is still busy it tries a second model, which has its
own capacity. Only busy errors (429/5xx) are retried - a bad API key fails at once,
because retrying wouldn't help. The interface also disables the download buttons
until the tailored CV has a title and a profile, so an error can't produce an empty CV.

### Knowing which jobs closed

The job boards only list open jobs, so a job that disappears from a company's list
was closed. After each refresh, the company's saved jobs that are not in the new
list are marked as closed - but only if the board answered: when the request fails,
nothing is closed, because "I couldn't check" is not "it's gone". When a job's link
changes (for example after I switched Greenhouse links to the direct job page), the
job is matched by company and title, but only if its old link is gone - a company
can have two "Software Student" jobs in different cities.

### Reading a job from a link safely (SSRF)

When the server downloads a link the user pasted, the link could point to the
server's own computer or network - for example `http://127.0.0.1:8000/admin/` or a
router at `192.168.1.1`. This is called SSRF (Server-Side Request Forgery). Before
downloading, the code resolves the site's address and allows only public internet
addresses, and only `http`/`https`. Redirects are followed by hand, and every new
address is checked again, because a public link could redirect to a private one.
Pages are also limited in size, and the request has a timeout.

For the text itself, many career sites add a JobPosting block (JSON-LD) for Google
Jobs, which has the title, company, location and description in a clean format, so
it is used first. Pages that are built with JavaScript arrive almost empty, so
instead of analyzing an empty page the user is told to use the extension.

### Filling application forms - but not submitting them

The extension finds each empty text field's name, id, placeholder and label (in English
and Hebrew) and matches them against rules in a fixed order - "first name" is checked
before "name", and "email address" before "address". Two things were less obvious:

- Many forms are built with React, which keeps its own copy of each field's value, so
  `field.value = "..."` shows the text but the form sends an empty field. The extension
  sets the value through the browser's own setter and sends an `input` event, like typing.
- Fields that already have a value, dropdowns with search, file uploads and hidden fields
  are skipped, and the extension never clicks Submit: the user checks every field and
  answers the legal questions herself.

The personal details are saved only in the local database, not in the code or on GitHub.

### Jobs from sites that don't allow reading them

LinkedIn and Workday block automatic requests, and I decided not to work around that. But
both send job alerts by email - a channel meant for the user. So JobFit reads the alert emails
with IMAP: read-only, only from known senders (the sender is checked again after the search,
because IMAP's FROM search matches anywhere in the header), and it keeps only the job's title,
company, location and link. LinkedIn links carry tracking parameters that change in every email,
so the job id is used to build one clean link - otherwise the same job would be added again
from every alert. The app password lives only in `.env`, and the tests remove the email
settings so they never connect to a real mailbox.

Comeet (used by many Israeli companies) has a careers API, but it is meant for each company's
own website and needs the company's token. Instead, JobFit reads the company's public Comeet
careers page, which holds the open positions as JSON (`COMPANY_POSITIONS_DATA`).
`json.JSONDecoder().raw_decode` reads exactly that one value from the middle of the script.

### Checking entry requirements, not only skills

A job can be a perfect skills match and still rule me out: "graduation date September '27 -
a must" when I graduate in 2028. `eligibility.py` finds these requirements with regular
expressions (GPA, graduation year, semesters left, year of study, days a week, degree) and
compares them with the profile. A few details were less obvious:

- "Semesters left" and "current semester" are calculated from the graduation date and the
  year of study, because they change over time - a fixed number in the profile would be wrong
  half a year later.
- "graduation by 2027" and "graduation 2027 or later" mean opposite things, so the words
  around the year decide the direction of the check.
- A requirement that is not in the posting, or a detail missing from the profile, gives no
  result at all. Saying nothing is better than a wrong ✓.

"Best match" sorting uses this too: each requirement I don't meet lowers the job a lot (I
probably can't apply), and a job in my city gets a small bonus.

### Skill synonyms and duplicates

The AI decided by itself that "version control" means git - and once marked "git / gitlab"
as missing although I know git. Now a fixed list in the code maps other names to one main
name (`SKILL_SYNONYMS`), and both the regex analysis and the re-check of the AI's answer use
it, so the result doesn't depend on the AI. Splitting alternatives by "/" also had a trap:
"ci/cd" and "tcp/ip" are one skill, so the whole item is checked before its parts.

With more sources, the same job arrived twice - "Chip Design Student - Yokneam" from a
LinkedIn alert and "Chip Design Student" from the company. `job_key` builds a key from the
company and the title without the place, "(Hybrid)" and words like "Ltd" or "Israel"; the
copy from the company's feed wins because it has the description and the score.

### A score before there is a description

Jobs from alert emails come with a title only, so they had "?" instead of a score and sat
in the middle of "Best match". Now `title_estimate` guesses from the title: the skills named
in it and the skills that kind of job usually asks for (`TITLE_AREAS` - "DevOps" means Linux,
Docker, CI/CD...). It is shown as "~70%" in grey italics, and the real score replaces it once
the job is analyzed. A title that says nothing ("Student Position") stays "?".

### Matching the posting's words for ATS

Many companies filter CVs with an ATS that searches for the posting's exact words. My CV
says "Git", a posting says "version control" - a person sees the same skill, an ATS may not.
The code finds such pairs with the synonyms list and tells the AI to use the posting's word
in the profile, and the truthfulness check accepts it because the skill is in the CV. Skills
that are not in the CV are shown as ✗ and never added.

### Preventing XSS in the interface

Results were inserted into the page with `innerHTML`, so text from a job posting,
the AI or a company name like `<b>Test</b>` would run as HTML. I rebuilt the result
view and the table with `createElement` and `textContent`, so this text is always
shown as plain text.

## Roadmap

- [x] Web interface (HTML/CSS/JavaScript)
- [x] Docker and GitHub Actions CI
- [x] AI-based posting analysis (LLM)
- [x] CV upload and skills extraction
- [x] Automatic job feed (Greenhouse, Lever, SmartRecruiters, Comeet, job alert emails) and a browser extension
- [x] One-click "ready to apply", follow-up reminders and a simpler tabbed interface
- [ ] Send a daily summary of new jobs by email
- [ ] Deploy to the cloud