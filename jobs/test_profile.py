import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from jobs import views
from jobs.cv_parser import normalize_skills, redact_contact_info
from jobs.models import Profile


def fake_pdf(name="cv.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 fake content", content_type="application/pdf")


@pytest.fixture
def no_real_ai(monkeypatch):
    """Replace the PDF reader and the AI call, so tests don't need a real PDF or Gemini."""
    monkeypatch.setattr(views, "extract_text_from_pdf", lambda f: "Python, C++ and Docker")
    monkeypatch.setattr(
        views,
        "extract_profile_with_ai",
        lambda text: {"skills": ["python", "c++", "docker"], "background": "CS student."},
    )


def test_normalize_skills():
    assert normalize_skills([" Python ", "python", "Docker", "", 5]) == ["python", "docker"]


def test_redact_contact_info():
    text = "Liraz | Phone: 055-6644417 | Email: liraz@example.com | C++ 17, Python 3"
    clean = redact_contact_info(text)
    assert "6644417" not in clean
    assert "liraz@example.com" not in clean
    assert "C++ 17, Python 3" in clean
    assert "2024 - 2028" in redact_contact_info("B.Sc. 2024 - 2028")


@pytest.mark.django_db
def test_upload_cv_saves_skills(no_real_ai):
    client = APIClient()
    response = client.post("/api/profile/upload-cv/", {"cv": fake_pdf()}, format="multipart")
    assert response.status_code == 200
    assert response.data["skills"] == ["python", "c++", "docker"]
    assert Profile.get_current().background == "CS student."


@pytest.mark.django_db
def test_upload_cv_without_file():
    client = APIClient()
    response = client.post("/api/profile/upload-cv/", {}, format="multipart")
    assert response.status_code == 400


@pytest.mark.django_db
def test_upload_cv_rejects_non_pdf(no_real_ai):
    client = APIClient()
    txt = SimpleUploadedFile("cv.txt", b"hello", content_type="text/plain")
    response = client.post("/api/profile/upload-cv/", {"cv": txt}, format="multipart")
    assert response.status_code == 400


@pytest.mark.django_db
def test_upload_cv_with_no_text(monkeypatch):
    monkeypatch.setattr(views, "extract_text_from_pdf", lambda f: "")
    client = APIClient()
    response = client.post("/api/profile/upload-cv/", {"cv": fake_pdf()}, format="multipart")
    assert response.status_code == 400


@pytest.mark.django_db
def test_edit_skills_by_hand():
    client = APIClient()
    response = client.patch(
        "/api/profile/", {"skills": [" React ", "react", "Verilog"]}, format="json"
    )
    assert response.status_code == 200
    assert response.data["skills"] == ["react", "verilog"]


@pytest.mark.django_db
def test_analyze_uses_profile_skills():
    client = APIClient()
    text = "Student in Haifa. Verilog and React."

    # Without a CV, the default skills are used: no Verilog, no React
    response = client.post("/api/analyze/", {"text": text}, format="json")
    assert response.data["fit_score"] == 0

    # After the profile has these skills, the same posting is a full match
    profile = Profile.get_current()
    profile.skills = ["verilog", "react"]
    profile.save()
    response = client.post("/api/analyze/", {"text": text}, format="json")
    assert response.data["fit_score"] == 100
