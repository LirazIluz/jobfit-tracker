"""Details for application forms (filled by the browser extension)."""
import pytest
from rest_framework.test import APIClient

from jobs.models import Profile

pytestmark = pytest.mark.django_db


def test_save_application_info():
    client = APIClient()
    response = client.patch("/api/profile/", {"application_info": {
        "first_name": "  Dana ", "email": "dana@example.com", "phone": "",
    }}, format="json")
    assert response.status_code == 200
    # Spaces are removed and empty fields are not saved
    assert Profile.get_current().application_info == {"first_name": "Dana", "email": "dana@example.com"}
    assert client.get("/api/profile/").data["application_info"]["first_name"] == "Dana"


def test_unknown_field_is_rejected():
    response = APIClient().patch("/api/profile/", {"application_info": {"password": "1234"}}, format="json")
    assert response.status_code == 400
    assert Profile.get_current().application_info == {}


def test_only_text_is_accepted():
    client = APIClient()
    assert client.patch("/api/profile/", {"application_info": {"gpa": 85}}, format="json").status_code == 400
    assert client.patch("/api/profile/", {"application_info": {"city": "x" * 301}}, format="json").status_code == 400
