"""Notes and the next step date of an application."""
import pytest
from rest_framework.test import APIClient

from jobs.models import JobApplication

pytestmark = pytest.mark.django_db


def test_save_notes_and_next_step():
    job = JobApplication.objects.create(company="NiCE", title="Student", status="INTERVIEW")
    client = APIClient()
    response = client.patch(f"/api/jobs/{job.id}/",
                            {"notes": "HR call with Dana", "next_step_date": "2026-12-01"}, format="json")
    assert response.status_code == 200
    job.refresh_from_db()
    assert job.notes == "HR call with Dana"
    assert str(job.next_step_date) == "2026-12-01"

    # The date can be cleared after the interview
    client.patch(f"/api/jobs/{job.id}/", {"next_step_date": None}, format="json")
    job.refresh_from_db()
    assert job.next_step_date is None


def test_bad_date_is_rejected():
    job = JobApplication.objects.create(company="NiCE", title="Student")
    response = APIClient().patch(f"/api/jobs/{job.id}/", {"next_step_date": "next week"}, format="json")
    assert response.status_code == 400
