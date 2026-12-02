"""Module for the adapter of the events' own copies of their competition format."""

from typing import Any
from uuid import UUID

from pydantic import TypeAdapter

from app.models import CompetitionFormatUnion


class EventFormatAdapter:
    """Class representing an adapter for the event's copy of its format."""

    database: Any

    @classmethod
    async def init(cls, database: Any) -> None:  # pragma: no cover
        """Initialize the class properties."""
        cls.database = database

    @classmethod
    async def get_event_format(
        cls: Any, event_id: UUID
    ) -> CompetitionFormatUnion | None:  # pragma: no cover
        """Get the event's copy of its format, None if it has none."""
        result = await cls.database.event_formats_collection.find_one(
            {"event_id": event_id}
        )
        if result:
            return TypeAdapter(CompetitionFormatUnion).validate_python(result)
        return None

    @classmethod
    async def set_event_format(
        cls: Any, event_id: UUID, event_format: CompetitionFormatUnion
    ) -> str | None:  # pragma: no cover
        """Set or replace the event's copy of its format."""
        document = event_format.model_dump()
        document["event_id"] = event_id
        return await cls.database.event_formats_collection.replace_one(
            {"event_id": event_id}, document, upsert=True
        )

    @classmethod
    async def delete_event_format(
        cls: Any, event_id: UUID
    ) -> str | None:  # pragma: no cover
        """Delete the event's copy of its format."""
        return await cls.database.event_formats_collection.delete_one(
            {"event_id": event_id}
        )
