from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database.config import get_db
from app.services.projections import ProjectionsService

router = APIRouter(prefix="/api/projections", tags=["projections"])

@router.get("/")
def get_projections(season: int = 2026, db: Session = Depends(get_db)):
    """
    Projected end-of-season totals and standings from the latest simulation,
    plus each squad's projection after every week so far. `week` is null for a
    season that has no projections.
    """
    return ProjectionsService.get(db, season)
