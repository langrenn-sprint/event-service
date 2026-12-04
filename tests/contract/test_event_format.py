"""Contract test cases for the event's own copy of its competition format."""

import json
import logging
import os
import uuid
from collections.abc import AsyncGenerator
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from pymongo import AsyncMongoClient

from app.utils import db_utils

DB_NAME = os.getenv("DB_NAME", "events_test")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
FILES = Path("tests/files")

logger = logging.getLogger(__name__)


@pytest.fixture(scope="module")
async def token(users_url: str) -> str:
    """Log in as admin."""
    async with AsyncClient() as client:
        response = await client.post(
            f"{users_url}/login",
            json={
                "username": os.getenv("ADMIN_USERNAME"),
                "password": os.getenv("ADMIN_PASSWORD"),
            },
        )
    assert response.status_code == HTTPStatus.OK, response.text
    return response.json()["token"]


@pytest.fixture(scope="module", autouse=True)
async def clear_db(db_address: dict[str, Any]) -> AsyncGenerator:
    """Start and end with an empty database."""
    mongo = AsyncMongoClient(**db_address, username=DB_USER, password=DB_PASSWORD)
    await db_utils.drop_db_and_recreate_indexes(mongo, DB_NAME)
    yield
    await db_utils.drop_db(mongo, DB_NAME)
    await mongo.close()


def format_body(file: str, name: str) -> dict:
    """A format as the GUI copies it from competition-format-service."""
    body = json.loads((FILES / file).read_text())
    body["id"] = str(uuid.uuid4())
    body["name"] = name
    body["based_on"] = name
    body["description"] = f"Kopi av {name}, til testing."
    return body


@pytest.mark.contract
async def test_event_format_copy(
    http_service: str, competition_format_url: str, token: str
) -> None:
    """The event keeps its own copy until it is replaced or the event is deleted."""
    headers = {"Authorization": f"Bearer {token}"}
    async with AsyncClient() as client:
        # A global format, which the new event refers to by name:
        global_format = json.loads(
            (FILES / "competition_format_individual_sprint.json").read_text()
        )
        response = await client.post(
            f"{competition_format_url}/competition-formats",
            headers=headers,
            json=global_format,
        )
        # Another test module may have created it already:
        assert response.status_code in {HTTPStatus.CREATED, HTTPStatus.BAD_REQUEST}

        event = {
            "name": "Oslo Skagen sprint",
            "competition_format": global_format["name"],
            "date_of_event": "2021-08-31",
        }
        response = await client.post(
            f"{http_service}/events", headers=headers, json=event
        )
        assert response.status_code == HTTPStatus.CREATED, response.text
        event_url = (
            f"{http_service}/events/" + response.headers["Location"].split("/")[-1]
        )

        # No copy yet: the caller falls back to the global format by name.
        response = await client.get(f"{event_url}/format")
        assert response.status_code == HTTPStatus.NOT_FOUND

        # Give the event its own copy, under another name:
        sprint = format_body(
            "competition_format_individual_sprint.json", "Sprint kompakt"
        )
        response = await client.put(f"{event_url}/format", headers=headers, json=sprint)
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text

        response = await client.get(f"{event_url}/format")
        assert response.status_code == HTTPStatus.OK
        assert response.json() == sprint  # times as HH:MM:SS, as race-service reads

        response = await client.get(event_url)
        event = response.json()
        assert event["competition_format"] == "Sprint kompakt"

        # Edit the copy; without based_on, the stored one is kept:
        edited = {k: v for k, v in sprint.items() if k != "based_on"}
        edited["time_between_heats"] = "00:03:00"
        response = await client.put(f"{event_url}/format", headers=headers, json=edited)
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text
        response = await client.get(f"{event_url}/format")
        assert response.json() == {**edited, "based_on": "Sprint kompakt"}

        # The name exists only in the event's copy, and the event can still be
        # updated:
        event["information"] = "Oppdatert"
        response = await client.put(event_url, headers=headers, json=event)
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text

        # Replace the copy with one of another datatype:
        interval = format_body(
            "competition_format_interval_start.json", "Intervallstart kort"
        )
        response = await client.put(
            f"{event_url}/format", headers=headers, json=interval
        )
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text
        response = await client.get(f"{event_url}/format")
        assert response.json() == interval

        # Clear based_on on purpose, and edit again without it:
        response = await client.put(
            f"{event_url}/format", headers=headers, json={**interval, "based_on": None}
        )
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text
        edited = {k: v for k, v in interval.items() if k != "based_on"}
        response = await client.put(f"{event_url}/format", headers=headers, json=edited)
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text
        response = await client.get(f"{event_url}/format")
        assert response.json()["based_on"] is None

        # Deleting the event deletes its copy:
        response = await client.delete(event_url, headers=headers)
        assert response.status_code == HTTPStatus.NO_CONTENT
        response = await client.get(f"{event_url}/format")
        assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.contract
async def test_event_format_kept_based_on_is_literal(
    http_service: str, competition_format_url: str, token: str
) -> None:
    """Store a PUT without based_on, and no stored copy, with based_on null.

    Values are stored as they are, also when they look like field paths ("$...").
    """
    headers = {"Authorization": f"Bearer {token}"}
    async with AsyncClient() as client:
        global_format = json.loads(
            (FILES / "competition_format_interval_start.json").read_text()
        )
        response = await client.post(
            f"{competition_format_url}/competition-formats",
            headers=headers,
            json=global_format,
        )
        assert response.status_code in {HTTPStatus.CREATED, HTTPStatus.BAD_REQUEST}
        event = {
            "name": "Dollar",
            "competition_format": global_format["name"],
            "date_of_event": "2021-08-31",
        }
        response = await client.post(
            f"{http_service}/events", headers=headers, json=event
        )
        assert response.status_code == HTTPStatus.CREATED, response.text
        event_url = (
            f"{http_service}/events/" + response.headers["Location"].split("/")[-1]
        )

        body = format_body("competition_format_interval_start.json", "$based_on")
        body.pop("based_on")
        response = await client.put(f"{event_url}/format", headers=headers, json=body)
        assert response.status_code == HTTPStatus.NO_CONTENT, response.text
        response = await client.get(f"{event_url}/format")
        assert response.json() == {**body, "based_on": None}

        response = await client.delete(event_url, headers=headers)
        assert response.status_code == HTTPStatus.NO_CONTENT
