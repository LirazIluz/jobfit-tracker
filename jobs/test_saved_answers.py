"""Saved answers to questions that repeat in application forms."""
import pytest
from rest_framework.test import APIClient

from jobs.models import Profile

pytestmark = pytest.mark.django_db


def test_save_answers():
    response = APIClient().patch("/api/profile/", {"saved_answers": [
        {"question": " family member ", "answer": "No"},
        {"question": "", "answer": ""},                      # empty row - ignored
        {"question": "eligible to work in Israel", "answer": "Yes"},
    ]}, format="json")
    assert response.status_code == 200
    assert Profile.get_current().saved_answers == [
        {"question": "family member", "answer": "No"},
        {"question": "eligible to work in Israel", "answer": "Yes"},
    ]


def test_answer_needs_a_question_and_an_answer():
    client = APIClient()
    assert client.patch("/api/profile/", {"saved_answers": [{"question": "visa", "answer": ""}]},
                        format="json").status_code == 400
    assert client.patch("/api/profile/", {"saved_answers": [{"question": "ok", "answer": "No"}]},
                        format="json").status_code == 400  # too short - would match too many questions
    assert client.patch("/api/profile/", {"saved_answers": [{"question": "visa", "answer": "No", "x": 1}]},
                        format="json").status_code == 400
