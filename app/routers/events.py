"""Resource module for events resources."""

import logging
import os
from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.adapters import EventsAdapter
from app.authorization import Role, require_roles
from app.models import CompetitionFormatUnion, Event
from app.services import (
    CompetitionFormatNotFoundError,
    EventFormatNotFoundError,
    EventNotFoundError,
    EventsService,
    IllegalValueError,
    InvalidTimezoneError,
)

HOST_SERVER = os.getenv("HOST_SERVER", "localhost")
HOST_PORT = os.getenv("HOST_PORT", "8080")
BASE_URL = f"http://{HOST_SERVER}:{HOST_PORT}"


router = APIRouter(tags=["events"])

logger = logging.getLogger(__name__)


@router.get("/events")
async def get_all_events() -> list[Event]:
    """Get all events."""
    events = await EventsAdapter.get_all_events()
    return sorted(
        events,
        key=lambda k: (
            k.date_of_event is not None,
            k.date_of_event,
            k.time_of_event is not None,
            k.time_of_event,
        ),
        reverse=True,
    )


@router.post(
    "/events",
    dependencies=[require_roles(Role.ADMIN, Role.EVENT_ADMIN)],
)
async def create_event(event: Event) -> Response:
    """Create an event."""
    try:
        event_id = await EventsService.create_event(event)
    except (IllegalValueError, InvalidTimezoneError) as e:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e
    except CompetitionFormatNotFoundError as e:
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=str(e)) from e
    if event_id:
        logger.debug(f"inserted document with event_id {event_id}")
        headers = {"Location": f"{BASE_URL}/events/{event_id}"}

        return Response(status_code=HTTPStatus.CREATED, headers=headers)
    raise HTTPException(status_code=HTTPStatus.INTERNAL_SERVER_ERROR) from None


@router.get("/events/{event_id}")
async def get_event_by_id(event_id: UUID) -> Event:
    """Get an event by id."""
    event = await EventsAdapter.get_event_by_id(event_id)
    if event:
        return event
    msg = f"Event with id {event_id} not found"
    raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail=msg) from None


@router.put(
    "/events/{event_id}",
    dependencies=[require_roles(Role.ADMIN, Role.EVENT_ADMIN)],
)
async def update_event(event_id: UUID, event: Event) -> Response:
    """Update an event by id."""
    try:
        await EventsService.update_event(event_id, event)
    except IllegalValueError as e:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e
    except EventNotFoundError as e:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail=str(e)) from e
    except CompetitionFormatNotFoundError as e:
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=str(e)) from e
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.delete(
    "/events/{event_id}",
    dependencies=[require_roles(Role.ADMIN, Role.EVENT_ADMIN)],
)
async def delete_event(event_id: UUID) -> Response:
    """Delete an event."""
    try:
        await EventsService.delete_event(event_id)
    except EventNotFoundError as e:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail=str(e)) from e
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.get("/events/{event_id}/format")
async def get_event_format(event_id: UUID) -> CompetitionFormatUnion:
    """Get the event's own copy of its competition format.

    404 if the event has no copy: use the global format with the event's
    competition_format name instead.
    """
    try:
        return await EventsService.get_event_format(event_id)
    except (EventNotFoundError, EventFormatNotFoundError) as e:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail=str(e)) from e


@router.put(
    "/events/{event_id}/format",
    dependencies=[require_roles(Role.ADMIN, Role.EVENT_ADMIN)],
)
async def set_event_format(
    event_id: UUID, event_format: CompetitionFormatUnion
) -> Response:
    """Set, replace or edit the event's own copy of its competition format.

    The event's competition_format is set to the name of the copy.
    based_on is the name of the template the copy came from; without it, the
    stored based_on is kept, so an edited copy still shows where it came from.
    """
    try:
        await EventsService.set_event_format(event_id, event_format)
    except EventNotFoundError as e:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail=str(e)) from e
    return Response(status_code=HTTPStatus.NO_CONTENT)
