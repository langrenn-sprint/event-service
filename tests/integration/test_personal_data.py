"""Integration tests: personal data is only given to logged-in users (GDPR).

The contestant and result GET operations, and the contestant search, are open.
Without a valid token, Minidrett-ID is left out. Birth date and email are
not stored at all (data minimisation).
"""

import os
import uuid
from typing import Any

import aiofiles
import jwt
import pytest
from fastapi.testclient import TestClient
from pytest_mock import MockFixture

from app import api
from app.models import Contestant, Event, Result
from tests.role_model import REMOVED_ROLES, ROLES

EVENT_ID = uuid.uuid4()
PRIVATE_FIELDS = ("minidrett_id",)
NOT_STORED_FIELDS = ("birth_date", "email")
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
    """A contestant with Minidrett-ID set (fake data)."""
    return Contestant.model_validate(
        {
            "first_name": "Kari",
            "last_name": "Testesen",
            "gender": "K",
            "ageclass": "J 12 år",
            "region": "Testkrets",
            "club": "Test IL",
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
    """Should leave out Minidrett-ID, but keep the rest."""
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
        assert c["minidrett_id"] == "123456"
        for field in NOT_STORED_FIELDS:
            assert field not in c, field
    for racer in _ranking(client, headers):
        assert racer["minidrett_id"] == "123456"


def _mock_create(mocker: MockFixture) -> Any:
    """Mock what creating a contestant needs; return the create mock."""
    event = Event.model_validate(
        {"id": EVENT_ID, "name": "Test", "date_of_event": "2026-01-01"}
    )
    mocker.patch(
        "app.adapters.events_adapter.EventsAdapter.get_event_by_id",
        return_value=event,
    )
    mocker.patch(f"{ADAPTER}.get_contestant_by_name", return_value=None)
    mocker.patch(f"{ADAPTER}.get_contestant_by_minidrett_id", return_value=None)
    mocker.patch(f"{ADAPTER}.get_contestant_by_bib", return_value=None)
    mocker.patch(
        "app.adapters.raceclasses_adapter.RaceclassesAdapter.get_all_raceclasses",
        return_value=[],
    )
    return mocker.patch(f"{ADAPTER}.create_contestant", return_value=uuid.uuid4())


def _stored(create: Any) -> list[dict[str, Any]]:
    """Return what was given to the database for each created contestant."""
    return [call.args[1].model_dump() for call in create.call_args_list]


@pytest.mark.integration
async def test_birth_date_and_email_are_not_stored(
    client: TestClient, mocker: MockFixture, contestant: Contestant
) -> None:
    """Should ignore birth date and email when a contestant is created."""
    create = _mock_create(mocker)
    body = contestant.model_dump(mode="json")
    body.update(birth_date="2014-01-01", email="kari@example.com")

    resp = client.post(
        f"/events/{EVENT_ID}/contestants", json=body, headers=_headers(_token("admin"))
    )

    assert resp.status_code == 201, resp.text
    (stored,) = _stored(create)
    assert stored["minidrett_id"] == "123456"
    for field in NOT_STORED_FIELDS:
        assert field not in stored, field


@pytest.mark.integration
@pytest.mark.parametrize(
    "file", ["contestants_G11.csv", "contestants_G11_Sportsadmin.csv"]
)
async def test_birth_date_and_email_are_not_imported(
    client: TestClient, mocker: MockFixture, file: str
) -> None:
    """Should ignore the birth date and email columns in an import file."""
    create = _mock_create(mocker)
    async with aiofiles.open(f"tests/files/{file}", "rb") as f:
        content = await f.read()

    resp = client.post(
        f"/events/{EVENT_ID}/contestants/file",
        files={"file": (file, content)},
        headers=_headers(_token("admin")),
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["created"] == 3, resp.text
    stored = _stored(create)
    assert len(stored) == 3
    for contestant in stored:
        assert contestant["minidrett_id"]
        for field in NOT_STORED_FIELDS:
            assert field not in contestant, field


def test_contestant_model_has_no_birth_date_or_email() -> None:
    """Should not have fields for birth date or email at all."""
    for field in NOT_STORED_FIELDS:
        assert field not in Contestant.model_fields, field
