"""Module for events service."""

import logging
import uuid
import zoneinfo
from typing import Any
from uuid import UUID

from app.adapters import (
    CompetitionFormatsAdapter,
    CompetitionFormatsAdapterError,
    EventFormatAdapter,
    EventsAdapter,
)
from app.models import CompetitionFormatUnion, Event

from .exceptions import (
    CompetitionFormatNotFoundError,
    IllegalValueError,
    InvalidTimezoneError,
)

logger = logging.getLogger(__name__)


def create_id() -> str:  # pragma: no cover
    """Creates an uuid."""
    return str(uuid.uuid4())


class EventNotFoundError(Exception):
    """Class representing custom exception for fetch method."""

    def __init__(self, message: str) -> None:
        """Initialize the error."""
        # Call the base class constructor with the parameters it needs
        super().__init__(message)


class EventFormatNotFoundError(Exception):
    """Class representing custom exception for an event without a format copy."""

    def __init__(self, message: str) -> None:
        """Initialize the error."""
        super().__init__(message)


class EventsService:
    """Class representing a service for events."""

    @classmethod
    async def create_event(cls: Any, event: Event) -> UUID | None:
        """Create event function.

        Args:
            db (Any): the db
            event (Event): a event instanse to be created

        Returns:
            Optional[str]: The id of the created event. None otherwise.

        Raises:
            IllegalValueError: input object has illegal values
        """
        # Chekc if the event with id already exists:
        existing_event = await EventsAdapter.get_event_by_id(event.id)
        if existing_event:
            msg = f"Event with id {event.id} already exists."
            raise IllegalValueError(msg) from None
        # Validate new event:
        await validate_event(event)
        # insert new event
        result = await EventsAdapter.create_event(event)
        logger.debug(f"inserted event with id: {event.id}")
        if not result:
            return None
        return event.id

    @classmethod
    async def update_event(cls: Any, event_id: UUID, event: Event) -> str | None:
        """Get event function."""
        # validate:
        await validate_event(event)
        # get old document
        old_event = await EventsAdapter.get_event_by_id(event_id)
        # update the event if found:
        if not old_event:
            msg = f"Event with id {event_id} not found"
            raise EventNotFoundError(msg) from None
        if event.id != old_event.id:
            msg = f"Cannot change id for event with id {event_id}"
            raise IllegalValueError(msg) from None
        return await EventsAdapter.update_event(event_id, event)

    @classmethod
    async def delete_event(cls: Any, event_id: UUID) -> str | None:
        """Get event function."""
        # get old document
        event = await EventsAdapter.get_event_by_id(event_id)
        # delete the document if found:
        if not event:
            msg = f"Event with id {event_id} not found"
            raise EventNotFoundError(msg) from None
        await EventFormatAdapter.delete_event_format(event_id)
        return await EventsAdapter.delete_event(event_id)

    @classmethod
    async def get_event_format(cls: Any, event_id: UUID) -> CompetitionFormatUnion:
        """Get the event's own copy of its competition format."""
        event = await EventsAdapter.get_event_by_id(event_id)
        if not event:
            msg = f"Event with id {event_id} not found"
            raise EventNotFoundError(msg) from None
        event_format = await EventFormatAdapter.get_event_format(event_id)
        if not event_format:
            msg = f"Event with id {event_id} has no competition format of its own"
            raise EventFormatNotFoundError(msg) from None
        return event_format

    @classmethod
    async def set_event_format(
        cls: Any, event_id: UUID, event_format: CompetitionFormatUnion
    ) -> None:
        """Set or replace the event's own copy of its competition format.

        The event's competition_format (the name) is set to the copy's name,
        so the name shown is always the name of the format the event uses.
        Whether the format may be replaced (not once results exist) is
        checked in event-service-gui.

        based_on names the template the copy came from. A request without
        based_on keeps the one stored, so editing the copy doesn't lose it.
        """
        event = await EventsAdapter.get_event_by_id(event_id)
        if not event:
            msg = f"Event with id {event_id} not found"
            raise EventNotFoundError(msg) from None
        if "based_on" not in event_format.model_fields_set:
            old_event_format = await EventFormatAdapter.get_event_format(event_id)
            if old_event_format:
                event_format.based_on = old_event_format.based_on
        await EventFormatAdapter.set_event_format(event_id, event_format)
        if event.competition_format != event_format.name:
            event.competition_format = event_format.name
            await EventsAdapter.update_event(event_id, event)


#   Validation:
async def validate_event(event: Event) -> None:
    """Validate the event."""
    # Validate timezone:
    if event.timezone and event.timezone not in zoneinfo.available_timezones():
        msg = f"Invalid timezone: {event.timezone}."
        raise InvalidTimezoneError(msg) from None

    # Validate competition_format:get_competition_formats_by_name
    if event.competition_format:
        try:
            competition_formats = (
                await CompetitionFormatsAdapter.get_competition_formats_by_name(
                    event.competition_format
                )
            )
        except CompetitionFormatsAdapterError as e:
            msg = f'Competition format "{event.competition_format!r}" not found.'
            raise CompetitionFormatNotFoundError(msg) from e

        if len(competition_formats) == 1:
            pass
        elif len(competition_formats) == 0:
            # The event's own copy counts, also when the global format is
            # renamed or deleted:
            event_format = await EventFormatAdapter.get_event_format(event.id)
            if event_format and event_format.name == event.competition_format:
                return
            msg = f'Competition_format "{event.competition_format!r}" for event not found.'
            raise CompetitionFormatNotFoundError(msg) from None
        else:
            msg = f'Competition_format "{event.competition_format!r}" for event is ambigous.'
            raise CompetitionFormatNotFoundError(msg) from None
