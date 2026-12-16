"""Integration tests: personal data is only given to logged-in users (GDPR).

The contestant and result GET operations, and the contestant search, are open.
Without a valid token, birth date, email and Minidrett-ID are left out.
"""

import os
import uuid
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from pytest_mock import MockFixture

from app import api
from app.models import Contestant, Result
from tests.role_model import REMOVED_ROLES, ROLES

EVENT_ID = uuid.uuid4()
PRIVATE_FIELDS = ("birth_date", "email", "minidrett_id")
ADAPTER = "app.adapters.contestants_adapter.ContestantsAdapter"
RESULTS_ADAPTER = "app.adapters.results_adapter.ResultsAdapter"


@pytest.fixture
def client() -> TestClient:
    """Fixture to create a test client for the FastAPI application."""
    return TestClient(api)


def _token(role: str, secret: str | None = None, exp: int = 9999999999) -> str:
    payload = {"username": "someone", "exp": exp, "role": role}
    return jwt.encode(payload, secret or os.environ["JWT_SECRET"], "HS256")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# Requests that must not get personal data:
NOT_LOGGED_IN = {
    "no header": {},
    "empty bearer": {"Authorization": "Bearer "},
    "not bearer": {"Authorization": "Basic dXNlcjpwYXNz"},
    "garbage token": _headers("not-a-token"),
    "wrong secret": _headers(_token("admin", secret="not_the_right_secret_" * 2)),
    "expired": _headers(_token("admin", exp=1)),
    **{f"removed role {r}": _headers(_token(r)) for r in REMOVED_ROLES},
}


@pytest.fixture
def contestant() -> Contestant:
    """A contestant with all personal fields set (fake data)."""
    return Contestant.model_validate(
        {
            "first_name": "Kari",
            "last_name": "Testesen",
            "birth_date": "2014-01-01",
            "gender": "K",
            "ageclass": "J 12 år",
            "region": "Testkrets",
            "club": "Test IL",
            "email": "kari@example.com",
            "minidrett_id": "123456",
            "event_id": EVENT_ID,
            "registration_date_time": "2026-01-01T12:00:00",
            "bib": 7,
        }
    )


@pytest.fixture
def result() -> Result:
    """A result with a Minidrett-ID in the ranking (fake data)."""
    return Result.model_validate(
        {
            "event_id": EVENT_ID,
            "raceclass_name": "J12",
            "timing_point": "Finish",
            "no_of_contestants": 1,
            "ranking_sequence": [
                {"bib": 7, "name": "Kari Testesen", "minidrett_id": "123456"}
            ],
            "status": 1,
        }
    )


@pytest.fixture
def mock_adapters(mocker: MockFixture, contestant: Contestant, result: Result) -> None:
    """Let every adapter used by the open operations return the fake data."""
    mocker.patch(f"{ADAPTER}.get_all_contestants", return_value=[contestant])
    mocker.patch(f"{ADAPTER}.get_contestant_by_id", return_value=contestant)
    mocker.patch(f"{ADAPTER}.get_contestant_by_bib", return_value=contestant)
    mocker.patch(
        f"{ADAPTER}.search_contestants_in_event_by_name", return_value=[contestant]
    )
    mocker.patch(
        "app.services.contestants_service.ContestantsService.get_contestants_by_ageclass",
        return_value=[contestant],
    )
    mocker.patch(
        "app.services.contestants_service.ContestantsService.get_contestants_by_raceclass",
        return_value=[contestant],
    )
    mocker.patch(f"{RESULTS_ADAPTER}.get_all_results", return_value=[result])
    mocker.patch(f"{RESULTS_ADAPTER}.get_result_by_raceclass_name", return_value=result)


def _contestants(client: TestClient, headers: dict[str, str]) -> list[dict[str, Any]]:
    """Call every open contestant operation and return all contestants."""
    base = f"/events/{EVENT_ID}/contestants"
    responses = [
        client.get(base, headers=headers),
        client.get(f"{base}?raceclass-name=J12", headers=headers),
        client.get(f"{base}?ageclass-name=J%2012%20%C3%A5r", headers=headers),
        client.get(f"{base}?bib=7", headers=headers),
        client.get(f"{base}/{uuid.uuid4()}", headers=headers),
        client.post(f"{base}/search", json={"name": "Kari"}, headers=headers),
    ]
    contestants = []
    for resp in responses:
        assert resp.status_code == 200, resp.text
        body = resp.json()
        contestants += body if isinstance(body, list) else [body]
    assert len(contestants) == len(responses)
    return contestants


def _ranking(client: TestClient, headers: dict[str, str]) -> list[dict[str, Any]]:
    """Call every open result operation and return all ranked racers."""
    base = f"/events/{EVENT_ID}/results"
    all_results = client.get(base, headers=headers)
    one_result = client.get(f"{base}/J12", headers=headers)
    assert all_results.status_code == 200, all_results.text
    assert one_result.status_code == 200, one_result.text
    results = [*all_results.json(), one_result.json()]
    return [racer for r in results for racer in r["ranking_sequence"]]


@pytest.mark.integration
@pytest.mark.usefixtures("mock_adapters")
@pytest.mark.parametrize("headers", NOT_LOGGED_IN.values(), ids=NOT_LOGGED_IN.keys())
async def test_not_logged_in_gets_no_personal_data(
    client: TestClient, headers: dict[str, str]
) -> None:
    """Should leave out birth date, email and Minidrett-ID, but keep the rest."""
    for c in _contestants(client, headers):
        for field in PRIVATE_FIELDS:
            assert c[field] is None, field
        assert (c["first_name"], c["club"], c["bib"]) == ("Kari", "Test IL", 7)
    for racer in _ranking(client, headers):
        assert "minidrett_id" not in racer
        assert racer["bib"] == 7


@pytest.mark.integration
@pytest.mark.usefixtures("mock_adapters")
@pytest.mark.parametrize("role", ROLES)
async def test_logged_in_gets_personal_data(client: TestClient, role: str) -> None:
    """Should give all fields to every role."""
    headers = _headers(_token(role))
    for c in _contestants(client, headers):
        assert c["birth_date"] == "2014-01-01"
        assert c["email"] == "kari@example.com"
        assert c["minidrett_id"] == "123456"
    for racer in _ranking(client, headers):
        assert racer["minidrett_id"] == "123456"
