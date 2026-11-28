from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.config import get_db
from app.services.history import HistoryService

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/drafts/")
def get_drafts(db: Session = Depends(get_db)):
    """
    Every league draft. Each pick carries its lifetime points, points for the
    drafting team, points above replacement (above the last starting slot
    league-wide) while with that team, that figure per completed season, and
    a letter grade against the other picks in its draft slot.
    """
    return {"drafts": HistoryService.get_draft_board(db)}
