from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.config import get_db
from app.services.history import HistoryService

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/drafts/")
def get_drafts(db: Session = Depends(get_db)):
    """
    Every league draft with each pick's lifetime points and the points it
    returned to the team that made it.
    """
    return {"drafts": HistoryService.get_draft_board(db)}
