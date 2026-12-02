"""Integration test cases for the event's own copy of its competition format.

An event gets its own copy of the chosen format, so editing a global format
does not change existing events (langrenn-sprint/event-service#193).
"""

import json
import os
import uuid
from http import HTTPStatus
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from pytest_mock import MockFixture

from app import api
from app.models import CompetitionFormatUnion, Event

FILES = Path("tests/files")
ADAPTERS = "app.adapters"


@pytest.fixture
def client() -> TestClient:
    """A test client for the app."""
    return TestClient(api)


@pytest.fixture
def token() -> str:
    """A token with role admin."""
    payload = {"username": "tester", "exp": 9999999999, "role": "admin"}
    return jwt.encode(payload, os.environ["JWT_SECRET"], "HS256")


@pytest.fixture
def event() -> Event:
    """An event using the global format "Individual Sprint"."""
    return Event.model_validate(
        {
            "id": str(uuid.uuid4()),
            "name": "Oslo Skagen sprint",
            "competition_format": "Individual Sprint",
            "date_of_event": "2021-08-31",
        }
    )


def format_body(file: str, name: str) -> dict:
    """A format as the GUI copies it from the template with this name."""
    body = json.loads((FILES / file).read_text())
    body["id"] = str(uuid.uuid4())
    body["name"] = name
    body["based_on"] = name
    return body


@pytest.fixture
def sprint_format() -> dict:
    """An individual sprint format named "Sprint kompakt"."""
    return format_body("competition_format_individual_sprint.json", "Sprint kompakt")


def as_model(body: dict) -> CompetitionFormatUnion:
    """Return the format as the adapter returns it."""
    return TypeAdapter(CompetitionFormatUnion).validate_python(body)


def auth(token: str) -> dict:
    """Return the authorization header."""
    return {"Authorization": f"Bearer {token}"}


# --- GET ------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    ("file", "name"),
    [
        ("competition_format_individual_sprint.json", "Sprint kompakt"),
        ("competition_format_interval_start.json", "Intervallstart kort"),
    ],
)
async def test_get_event_format(
    client: TestClient, mocker: MockFixture, event: Event, file: str, name: str
) -> None:
    """Should return the copy, with times as HH:MM:SS as race-service reads them."""
    body = format_body(file, name)
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.get_event_format",
        return_value=as_model(body),
    )

    resp = client.get(f"/events/{event.id}/format")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == body


@pytest.mark.integration
async def test_get_event_format_no_copy(
    client: TestClient, mocker: MockFixture, event: Event
) -> None:
    """Should return 404: the caller falls back to the global format by name."""
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.get_event_format",
        return_value=None,
    )

    resp = client.get(f"/events/{event.id}/format")
    assert resp.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.integration
async def test_get_event_format_no_event(
    client: TestClient, mocker: MockFixture, event: Event
) -> None:
    """Should return 404 when the event does not exist."""
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=None
    )

    resp = client.get(f"/events/{event.id}/format")
    assert resp.status_code == HTTPStatus.NOT_FOUND


# --- PUT ------------------------------------------------------------------------


@pytest.mark.integration
async def test_set_event_format(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
) -> None:
    """Should store the copy and set the event's format name to the copy's."""
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    set_format = mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.set_event_format"
    )
    update_event = mocker.patch(f"{ADAPTERS}.events_adapter.EventsAdapter.update_event")

    resp = client.put(
        f"/events/{event.id}/format", headers=auth(token), json=sprint_format
    )
    assert resp.status_code == HTTPStatus.NO_CONTENT
    set_format.assert_called_once()
    event_id, stored = set_format.call_args.args
    assert event_id == event.id
    assert stored.model_dump(mode="json") == sprint_format
    update_event.assert_called_once()
    assert update_event.call_args.args[1].competition_format == "Sprint kompakt"


@pytest.mark.integration
async def test_set_event_format_same_name(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
) -> None:
    """Should not update the event when its format name is already the copy's."""
    sprint_format["name"] = event.competition_format
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.set_event_format")
    update_event = mocker.patch(f"{ADAPTERS}.events_adapter.EventsAdapter.update_event")

    resp = client.put(
        f"/events/{event.id}/format", headers=auth(token), json=sprint_format
    )
    assert resp.status_code == HTTPStatus.NO_CONTENT
    update_event.assert_not_called()


@pytest.mark.integration
async def test_set_event_format_no_event(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
) -> None:
    """Should return 404 and store nothing when the event does not exist."""
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=None
    )
    set_format = mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.set_event_format"
    )

    resp = client.put(
        f"/events/{event.id}/format", headers=auth(token), json=sprint_format
    )
    assert resp.status_code == HTTPStatus.NOT_FOUND
    set_format.assert_not_called()


@pytest.mark.integration
@pytest.mark.parametrize(
    "change",
    [
        {"datatype": None},  # missing
        {"datatype": "relay"},  # unknown
        {"race_config_ranked": None},  # missing race configs
        {"time_between_heats": "not a time"},
    ],
)
async def test_set_event_format_invalid(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
    change: dict,
) -> None:
    """Should return 422 and store nothing."""
    for key, value in change.items():
        if value is None:
            sprint_format.pop(key)
        else:
            sprint_format[key] = value
    set_format = mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.set_event_format"
    )

    resp = client.put(
        f"/events/{event.id}/format", headers=auth(token), json=sprint_format
    )
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    set_format.assert_not_called()


# --- based_on ---------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    ("stored_based_on", "body_based_on", "expected"),
    [
        # Editing the copy (no based_on in the body) keeps where it came from:
        ("Individual Sprint", "omitted", "Individual Sprint"),
        # A copy from another template says so:
        ("Individual Sprint", "Sprint kompakt", "Sprint kompakt"),
        # It can be cleared on purpose:
        ("Individual Sprint", None, None),
        # A copy from before based_on was stored has none:
        (None, "omitted", None),
        # No copy yet:
        ("no copy", "omitted", None),
    ],
)
async def test_set_event_format_based_on(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
    stored_based_on: str | None,
    body_based_on: str | None,
    expected: str | None,
) -> None:
    """Should keep the stored based_on unless the body has one."""
    stored = None
    if stored_based_on != "no copy":
        stored = as_model({**sprint_format, "based_on": stored_based_on})
    body = dict(sprint_format)
    if body_based_on == "omitted":
        body.pop("based_on")
    else:
        body["based_on"] = body_based_on
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.get_event_format",
        return_value=stored,
    )
    set_format = mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.set_event_format"
    )
    mocker.patch(f"{ADAPTERS}.events_adapter.EventsAdapter.update_event")

    resp = client.put(f"/events/{event.id}/format", headers=auth(token), json=body)
    assert resp.status_code == HTTPStatus.NO_CONTENT
    assert set_format.call_args.args[1].based_on == expected


@pytest.mark.integration
async def test_get_event_format_without_based_on(
    client: TestClient, mocker: MockFixture, event: Event, sprint_format: dict
) -> None:
    """A copy stored before based_on existed has based_on null."""
    sprint_format.pop("based_on")
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.get_event_format",
        return_value=as_model(sprint_format),
    )

    resp = client.get(f"/events/{event.id}/format")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json()["based_on"] is None


# --- The event's format name ------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    ("copy_name", "expected"),
    [
        ("Sprint kompakt", HTTPStatus.NO_CONTENT),
        ("Annet format", HTTPStatus.BAD_REQUEST),
    ],
)
async def test_update_event_with_name_of_own_copy(
    client: TestClient,
    mocker: MockFixture,
    token: str,
    event: Event,
    sprint_format: dict,
    copy_name: str,
    expected: HTTPStatus,
) -> None:
    """The event's own copy counts when its format is not (or no longer) global."""
    event.competition_format = "Sprint kompakt"
    sprint_format["name"] = copy_name
    mocker.patch(
        f"{ADAPTERS}.events_adapter.EventsAdapter.get_event_by_id", return_value=event
    )
    mocker.patch(f"{ADAPTERS}.events_adapter.EventsAdapter.update_event")
    mocker.patch(
        f"{ADAPTERS}.competition_formats_adapter.CompetitionFormatsAdapter.get_competition_formats_by_name",
        return_value=[],
    )
    mocker.patch(
        f"{ADAPTERS}.event_format_adapter.EventFormatAdapter.get_event_format",
        return_value=as_model(sprint_format),
    )

    resp = client.put(
        f"/events/{event.id}",
        headers=auth(token),
        json=event.model_dump(mode="json"),
    )
    assert resp.status_code == expected
