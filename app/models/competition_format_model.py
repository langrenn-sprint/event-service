"""Competition format model module."""

from abc import ABC
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer


def serialize_timedelta(value: timedelta) -> str:
    """Serialize timedelta as HH:MM:SS, as competition-format-service does."""
    total_seconds = int(value.total_seconds())
    _, remainder = divmod(total_seconds, 86400)  # 24 * 60 * 60
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


TimedeltaField = Annotated[
    timedelta,
    PlainSerializer(serialize_timedelta, return_type=str),
]


class CompetitionFormat(BaseModel, ABC):
    """Abstract model with details about a competition-format."""

    model_config = ConfigDict(
        populate_by_name=True,
    )

    id: UUID
    name: str
    # Free text documenting the format, copied from the template:
    description: str | None = None
    start_procedure: str
    starting_order: str
    max_no_of_contestants_in_raceclass: int
    max_no_of_contestants_in_race: int
    time_between_groups: TimedeltaField
    # For the event's own copy: the name of the template it was copied from.
    # Empty for copies made before this was stored:
    based_on: str | None = None


class IntervalStartFormat(CompetitionFormat):
    """Model with details about a interval start format."""

    datatype: Literal["interval_start"] = "interval_start"

    intervals: TimedeltaField


class RaceConfig(BaseModel):
    """Model with details about the settings of a race."""

    max_no_of_contestants: Annotated[int, Field(gt=0)]
    rounds: list[str]
    no_of_heats: dict[str, dict[str, int]]
    from_to: dict[str, dict[str, dict[str, dict[str, int | str]]]]


class IndividualSprintFormat(CompetitionFormat):
    """Model with details about a individual sprint format."""

    datatype: Literal["individual_sprint"] = "individual_sprint"

    time_between_rounds: TimedeltaField
    time_between_heats: TimedeltaField
    rounds_ranked_classes: list[str]
    rounds_non_ranked_classes: list[str]
    race_config_ranked: list[RaceConfig]
    race_config_non_ranked: list[RaceConfig]


CompetitionFormatUnion = Annotated[
    IntervalStartFormat | IndividualSprintFormat, Field(discriminator="datatype")
]
