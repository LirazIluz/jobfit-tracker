import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document
from rest_framework.test import APIClient

from jobs import cv_tailor
from jobs.cv_tailor import build_cv, read_template, split_items
from jobs.models import Profile

PROFILE = "CS student with Python and C++ on Linux. Available 2-3 days per week."
SKILLS = [
    {"label": "Languages", "items": ["Python", "C++", "Java"]},
    {"label": "Tools", "items": ["Git", "Docker (CI/CD, tests)"]},
]


def make_template():
    """A small CV in the same structure as my real CV."""
    doc = Document()
    doc.add_paragraph().add_run("Liraz Iluz").bold = True
    doc.add_paragraph().add_run("Computer Science Student | Software Developer").bold = True
    doc.add_paragraph("Phone: 050-0000000 | Email: me@example.com")
    doc.add_heading("PROFESSIONAL PROFILE", level=1)
    doc.add_paragraph(PROFILE)
    doc.add_heading("TECHNICAL SKILLS", level=1)
    for line in SKILLS:
        p = doc.add_paragraph()
        p.add_run(line["label"] + ":").bold = True
        p.add_run(" " + ", ".join(line["items"]))
    doc.add_heading("EDUCATION", level=1)
    doc.add_paragraph("Ben-Gurion University | B.Sc. in Computer Science")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_split_items_keeps_parentheses_together():
    assert split_items("Git, Docker (CI/CD, tests), Linux") == ["Git", "Docker (CI/CD, tests)", "Linux"]


def test_read_template():
    template = read_template(make_template())
    assert template["title"] == "Software Developer"
    assert template["profile"] == PROFILE
    assert template["skills"] == SKILLS


def test_tailor_flags_skills_that_are_not_in_the_cv(monkeypatch):
    def fake_ai(prompt):
        return {
            "title": "Backend Developer - Python",
            "profile": "Student with Python and Kubernetes. Available 2-3 days per week.",
            "skills": {"Languages": ["Java", "Python", "C++"], "Tools": ["Git", "Terraform"]},
        }

    monkeypatch.setattr(cv_tailor, "ask_gemini_json", fake_ai)
    proposal = cv_tailor.tailor_cv(make_template(), "Backend job: Java, Python")
    assert proposal["unsupported_skills"] == ["kubernetes"]
    assert proposal["skills"][0]["items"] == ["Java", "Python", "C++"]  # reordered - accepted
    assert proposal["skills"][1]["items"] == ["Git", "Docker (CI/CD, tests)"]  # changed - ignored


def test_build_cv_writes_the_new_text():
    skills = [{"label": "Languages", "items": ["Java", "Python", "C++"]}, SKILLS[1]]
    data = build_cv(make_template(), "Backend Developer - Java & Python",
                    "Student with Java and Python. Available 2-3 days per week.", skills)
    template = read_template(data)
    assert template["title"] == "Backend Developer - Java & Python"
    assert template["skills"][0]["items"] == ["Java", "Python", "C++"]
    assert "Ben-Gurion University" in template["full_text"]  # the rest is unchanged


def test_build_cv_refuses_invented_skills():
    with pytest.raises(ValueError):
        build_cv(make_template(), "DevOps", "I know Kubernetes. Available 2-3 days per week.", SKILLS)


def test_build_cv_refuses_changed_skills_lines():
    changed = [{"label": "Languages", "items": ["Python", "C++", "Java", "Go"]}, SKILLS[1]]
    with pytest.raises(ValueError):
        build_cv(make_template(), "Developer", PROFILE, changed)


@pytest.mark.django_db
def test_upload_template_and_download_tailored_cv():
    client = APIClient()
    upload = SimpleUploadedFile("cv.docx", make_template())
    response = client.post("/api/profile/upload-template/", {"cv": upload}, format="multipart")
    assert response.status_code == 200
    assert Profile.get_current().cv_template_name == "cv.docx"

    response = client.post(
        "/api/tailor-cv/download/",
        {"title": "Python Developer", "profile": PROFILE, "skills": SKILLS},
        format="json",
    )
    assert response.status_code == 200
    assert read_template(response.content)["title"] == "Python Developer"


@pytest.mark.django_db
def test_tailor_without_template():
    response = APIClient().post("/api/tailor-cv/", {"text": "A job"}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_upload_template_rejects_pdf():
    upload = SimpleUploadedFile("cv.pdf", b"%PDF-1.4")
    response = APIClient().post("/api/profile/upload-template/", {"cv": upload}, format="multipart")
    assert response.status_code == 400


def test_ats_keywords():
    report = cv_tailor.ats_keywords("We use Python, version control and Kubernetes", "Python, Git, Linux")
    by_skill = {k["skill"]: k for k in report}
    assert by_skill["python"]["status"] == "same"
    assert by_skill["git"] == {"skill": "git", "term": "version control", "status": "other_name", "cv_term": "git"}
    assert by_skill["kubernetes"]["status"] == "missing"


def test_tailor_tells_the_ai_the_postings_words(monkeypatch):
    prompts = []

    def fake_ai(prompt):
        prompts.append(prompt)
        return {"title": "Developer", "profile": "Student with Python and version control. Available 2-3 days per week."}

    monkeypatch.setattr(cv_tailor, "ask_gemini_json", fake_ai)
    proposal = cv_tailor.tailor_cv(make_template(), "Python and version control")
    assert 'The CV\'s "git" is what the posting calls "version control"' in prompts[0]
    assert proposal["unsupported_skills"] == []  # git is in the CV under another name
    statuses = {k["skill"]: k["status"] for k in proposal["ats_keywords"]}
    assert statuses == {"python": "same", "git": "same"}  # the new profile uses the posting's words
