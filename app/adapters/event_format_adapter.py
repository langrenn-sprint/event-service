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
        cls: Any,
        event_id: UUID,
        event_format: CompetitionFormatUnion,
        *,
        keep_based_on: bool = False,
    ) -> str | None:  # pragma: no cover
        """Set or replace the event's copy of its format.

        With keep_based_on, the stored based_on is kept, in the same atomic
        update, so a concurrent change of it is not overwritten.
        """
        document = event_format.model_dump()
        document["event_id"] = event_id
        if not keep_based_on:
            return await cls.database.event_formats_collection.replace_one(
                {"event_id": event_id}, document, upsert=True
            )
        document.pop("based_on")
        # Replace the whole document, taking _id and based_on from the stored
        # one (left out when there is none). $literal keeps values such as
        # names starting with "$" from being read as field paths:
        return await cls.database.event_formats_collection.update_one(
            {"event_id": event_id},
            [
                {
                    "$replaceWith": {
                        "$mergeObjects": [
                            {"_id": "$_id"},
                            {"$literal": document},
                            {"based_on": "$based_on"},
                        ]
                    }
                }
            ],
            upsert=True,
        )

    @classmethod
    async def delete_event_format(
        cls: Any, event_id: UUID
    ) -> str | None:  # pragma: no cover
        """Delete the event's copy of its format."""
        return await cls.database.event_formats_collection.delete_one(
            {"event_id": event_id}
        )
