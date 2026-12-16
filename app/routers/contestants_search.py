"""Resource module for events resources."""

import logging
import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.adapters import ContestantsAdapter
from app.authorization import is_logged_in
from app.models import Contestant

HOST_SERVER = os.getenv("HOST_SERVER", "localhost")
HOST_PORT = os.getenv("HOST_PORT", "8080")
BASE_URL = f"http://{HOST_SERVER}:{HOST_PORT}"

logger = logging.getLogger(__name__)

router = APIRouter(tags=["contestants"])


class ContestantSearchQuery(BaseModel):
    """Model for the query to search for contestants."""

    name: str


@router.post("/events/{event_id}/contestants/search")
async def search_for_contestant(
    event_id: UUID,
    query: ContestantSearchQuery,
    logged_in: Annotated[bool, Depends(is_logged_in)],
) -> list[Contestant]:
    """Search for contestant by first name or last name.

    Without a valid token, birth date, email and Minidrett-ID are left out.
    """
    name = query.name.strip()
    contestants = await ContestantsAdapter.search_contestants_in_event_by_name(
        event_id, name
    )
    if logged_in:
        return contestants
    return [c.without_personal_data() for c in contestants]
