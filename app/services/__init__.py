"""Package for all services."""

from .contestants_service import (
    ContestantAllreadyExistError,
    ContestantNotFoundError,
    ContestantsService,
)
from .events_service import EventFormatNotFoundError, EventNotFoundError, EventsService
from .exceptions import (
    BibAlreadyInUseError,
    CompetitionFormatNotFoundError,
    IllegalValueError,
    InvalidTimezoneError,
    RaceclassNotFoundError,
)
from .raceclasses_service import (
    RaceclassCreateError,
    RaceclassesService,
    RaceclassNotUniqueNameError,
    RaceclassUpdateError,
)
from .results_service import ResultNotFoundError, ResultsService

__all__ = [
    "BibAlreadyInUseError",
    "CompetitionFormatNotFoundError",
    "ContestantAllreadyExistError",
    "ContestantNotFoundError",
    "ContestantsService",
    "EventFormatNotFoundError",
    "EventNotFoundError",
    "EventsService",
    "IllegalValueError",
    "InvalidTimezoneError",
    "RaceclassCreateError",
    "RaceclassNotFoundError",
    "RaceclassNotUniqueNameError",
    "RaceclassUpdateError",
    "RaceclassesService",
    "ResultNotFoundError",
    "ResultsService",
]
