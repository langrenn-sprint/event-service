"""Integration tests: no personal data in the logs (event-service#198).

Importing contestants, updating a contestant and creating a result log at most
ids, row numbers, counts and reasons, at any level. The import result shown to
the user has the row number, the name and the reason, nothing else.
"""

import logging
import os
import uuid
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from pytest_mock import MockFixture

from app import api
from app.models import Contestant, Event

EVENT_ID = uuid.uuid4()
ADAPTER = "app.adapters.contestants_adapter.ContestantsAdapter"

# Sportsadmin format: two lines before the header. Every value is fake, and
# easy to find in the log.
HEADER = (
    "Klasse;Øvelse;Etternavn;Fornavn;Kjønn;Fødselsdato;Idrettsnr;E-post;"
    "Org.tilhørighet;Krets/region;Team;Betalt/påmeldt dato"
)
ROWS = [
    # 1: valid
    (
        "J 12 år;Sprint;Testesen;Kari;K;01.01.2014;MI-ROW-1;kari@example.com;"
        "Test IL;Testkrets;Testlag;01.12.2026 12:00:00"
    ),
    # 2: invalid registration time (IllegalValueError)
    (
        "J 12 år;Sprint;Prøvesen;Ola;M;02.02.2014;MI-ROW-2;ola@example.com;"
        "Prøve IL;Prøvekrets;Prøvelag;not a time"
    ),
    # 3: no class (ValidationError, whose text would include the input)
    (
        ";Sprint;Eksempelsen;Per;M;03.03.2014;MI-ROW-3;per@example.com;"
        "Eksempel IL;Eksempelkrets;Eksempellag;01.12.2026 12:00:00"
    ),
]
CSV = "Påmeldinger til Testrenn;;\n;;\n" + HEADER + "\n" + "\n".join(ROWS) + "\n"
# Personal data and other values from the rows that must not be logged:
ROW_VALUES = [
    *("Testesen", "Kari", "Prøvesen", "Ola", "Eksempelsen", "Per"),
    *("MI-ROW-1", "MI-ROW-2", "MI-ROW-3"),
    *("01.01.2014", "kari@example.com", "Test IL", "Prøve IL", "Eksempel IL"),
    *("Testkrets", "Testlag", "not a time"),
]


@pytest.fixture
def client() -> TestClient:
    """Fixture to create a test client for the FastAPI application."""
    return TestClient(api)


@pytest.fixture
def headers() -> dict[str, str]:
    """Headers with a valid admin token."""
    payload = {"username": "admin", "exp": 9999999999, "role": "admin"}
    token = jwt.encode(payload, os.environ["JWT_SECRET"], "HS256")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def log(caplog: pytest.LogCaptureFixture) -> Iterator[pytest.LogCaptureFixture]:
    """Capture everything the app logs, at every level."""
    # The "app" logger does not propagate to the root logger, so attach caplog to it:
    app_logger = logging.getLogger("app")
    level = app_logger.level
    app_logger.addHandler(caplog.handler)
    app_logger.setLevel(logging.DEBUG)
    caplog.handler.setLevel(logging.DEBUG)
    yield caplog
    app_logger.removeHandler(caplog.handler)
    app_logger.setLevel(level)


def _logged(log: pytest.LogCaptureFixture) -> str:
    """All logged text: messages and any tracebacks."""
    return "\n".join(log.handler.format(r) for r in log.records)


def _row_values_in(text: str) -> list[str]:
    return [value for value in ROW_VALUES if value in text]


@pytest.fixture
def backend(mocker: MockFixture) -> Any:
    """Mock the database; no contestant exists. Return the existence check."""
    event = Event.model_validate(
        {"id": EVENT_ID, "name": "Test", "date_of_event": "2026-01-01"}
    )
    mocker.patch(
        "app.adapters.events_adapter.EventsAdapter.get_event_by_id",
        return_value=event,
    )
    mocker.patch(f"{ADAPTER}.get_contestant_by_name", return_value=None)
    mocker.patch(f"{ADAPTER}.get_contestant_by_bib", return_value=None)
    mocker.patch(
        "app.adapters.raceclasses_adapter.RaceclassesAdapter.get_all_raceclasses",
        return_value=[],
    )
    mocker.patch(f"{ADAPTER}.create_contestant", return_value=uuid.uuid4())
    mocker.patch(f"{ADAPTER}.update_contestant", return_value=True)
    return mocker.patch(f"{ADAPTER}.get_contestant_by_minidrett_id", return_value=None)


def _import(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    resp = client.post(
        f"/events/{EVENT_ID}/contestants/file",
        files={"file": ("contestants.csv", CSV, "text/csv")},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.integration
@pytest.mark.usefixtures("backend")
async def test_import_with_invalid_rows_logs_no_personal_data(
    client: TestClient, headers: dict[str, str], log: pytest.LogCaptureFixture
) -> None:
    """Should log the row number and reason, nothing from the row."""
    result = _import(client, headers)

    assert (result["total"], result["created"]) == (3, 1)
    assert log.records, "expected something to be logged"
    text = _logged(log)
    assert _row_values_in(text) == []
    assert "row 2: Failed to parse registration_date_time" in text
    assert "row 3: ageclass:" in text
    assert all(r.exc_info is None for r in log.records)


@pytest.mark.integration
@pytest.mark.usefixtures("backend")
async def test_import_failures_give_row_name_and_reason(
    client: TestClient, headers: dict[str, str]
) -> None:
    """Should tell the user which row failed and why, without other values."""
    failures = _import(client, headers)["failures"]

    assert failures == [
        (
            "row 2, Ola Prøvesen: Failed to parse registration_date_time. "
            "Expected format: DD.MM.YYYY HH:MM:SS."
        ),
        "row 3, Per Eksempelsen: ageclass: Input should be a valid string",
    ]


@pytest.mark.integration
async def test_import_of_existing_contestants_logs_no_personal_data(
    client: TestClient,
    headers: dict[str, str],
    log: pytest.LogCaptureFixture,
    backend: Any,
) -> None:
    """Should list updated contestants by row and name only, and log neither."""
    backend.return_value = Contestant.model_validate(
        {
            "first_name": "Old",
            "last_name": "Name",
            "ageclass": "J 12 år",
            "club": "Old IL",
            "event_id": EVENT_ID,
            "registration_date_time": "2026-01-01T12:00:00",
        }
    )

    result = _import(client, headers)

    assert result["updated"] == ["row 1, Kari Testesen"]
    assert _row_values_in(_logged(log)) == []


@pytest.mark.integration
async def test_update_contestant_logs_no_personal_data(
    client: TestClient,
    headers: dict[str, str],
    log: pytest.LogCaptureFixture,
    mocker: MockFixture,
) -> None:
    """Should log the contestant's id, not the request body."""
    contestant = Contestant.model_validate(
        {
            "first_name": "Kari",
            "last_name": "Testesen",
            "ageclass": "J 12 år",
            "club": "Test IL",
            "minidrett_id": "MI-ROW-1",
            "event_id": EVENT_ID,
            "registration_date_time": "2026-01-01T12:00:00",
        }
    )
    mocker.patch(f"{ADAPTER}.get_contestant_by_id", return_value=contestant)
    mocker.patch(f"{ADAPTER}.get_contestant_by_bib", return_value=None)
    mocker.patch(f"{ADAPTER}.update_contestant", return_value=True)

    resp = client.put(
        f"/events/{EVENT_ID}/contestants/{contestant.id}",
        json=contestant.model_dump(mode="json"),
        headers=headers,
    )

    assert resp.status_code == 204, resp.text
    text = _logged(log)
    assert str(contestant.id) in text
    assert _row_values_in(text) == []


@pytest.mark.integration
async def test_create_result_logs_no_personal_data(
    client: TestClient,
    headers: dict[str, str],
    log: pytest.LogCaptureFixture,
    mocker: MockFixture,
) -> None:
    """Should log the race class, not the ranking with names and Minidrett-IDs."""
    mocker.patch(
        "app.services.results_service.ResultsService.create_result",
        return_value=uuid.uuid4(),
    )
    result = {
        "event_id": str(EVENT_ID),
        "raceclass_name": "J12",
        "timing_point": "Finish",
        "no_of_contestants": 1,
        "ranking_sequence": [
            {"bib": 7, "name": "Kari Testesen", "minidrett_id": "MI-ROW-1"}
        ],
        "status": 1,
    }

    resp = client.post(f"/events/{EVENT_ID}/results", json=result, headers=headers)

    assert resp.status_code == 201, resp.text
    text = _logged(log)
    assert "J12" in text
    assert _row_values_in(text) == []
