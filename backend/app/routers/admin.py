from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.database.config import get_db
from app.models.models import (
    WeeklyStat, SeasonBonus, PlayoffAppearance, Quarterback,
    BonusType, PlayoffRound
)
from app.services.scoring import ScoringEngine
from app.services.nfl_stats import NFLStatsService
import os
import secrets

bearer = HTTPBearer(auto_error=False)


def password_matches(candidate: str) -> bool:
    """Compare against ADMIN_PASSWORD in constant time."""
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    if not admin_password:
        raise HTTPException(status_code=500, detail="Admin password not configured")
    return secrets.compare_digest(candidate.encode(), admin_password.encode())


def require_admin(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    """Reject requests that lack `Authorization: Bearer <ADMIN_PASSWORD>`."""
    if credentials is None or not password_matches(credentials.credentials):
        raise HTTPException(
            status_code=401,
            detail="Admin password required",
            headers={"WWW-Authenticate": "Bearer"},
        )


# Login check for the admin page. Everything else lives on `router`, which
# requires the admin password on every request.
public_router = APIRouter(prefix="/api/admin", tags=["admin"])
router = APIRouter(
    prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)]
)

class PasswordVerify(BaseModel):
    password: str

@public_router.post("/verify-password/")
def verify_admin_password(data: PasswordVerify):
    """
    Verify admin password for access to admin panel.
    Returns success if password matches environment variable.
    """
    if password_matches(data.password):
        return {
            "success": True,
            "message": "Authentication successful"
        }
    raise HTTPException(status_code=401, detail="Invalid password")

class WeeklyStatCreate(BaseModel):
    qb_id: int
    week: int
    season: int
    passing_yards: int = 0
    rushing_yards: int = 0
    passing_tds: int = 0
    rushing_tds: int = 0
    receiving_tds: int = 0
    interceptions: int = 0
    fumbles: int = 0
    game_won: bool = False
    prime_time_win: bool = False

class SeasonBonusCreate(BaseModel):
    qb_id: int
    season: int
    bonus_type: str

class PlayoffAppearanceCreate(BaseModel):
    qb_id: int
    season: int
    round: str
    won_super_bowl: bool = False

@router.post("/weekly-stats/")
def add_weekly_stat(stat_data: WeeklyStatCreate, db: Session = Depends(get_db)):
    """
    Add or update weekly stats for a QB.
    Points are automatically calculated based on league rules.
    """
    # Check if QB exists
    qb = db.query(Quarterback).filter(Quarterback.id == stat_data.qb_id).first()
    if not qb:
        raise HTTPException(status_code=404, detail="Quarterback not found")

    # Check if stat already exists for this week
    existing_stat = db.query(WeeklyStat).filter(
        WeeklyStat.qb_id == stat_data.qb_id,
        WeeklyStat.week == stat_data.week,
        WeeklyStat.season == stat_data.season
    ).first()

    if existing_stat:
        # Update existing stat
        for key, value in stat_data.model_dump().items():
            if key not in ["qb_id", "week", "season"]:
                setattr(existing_stat, key, value)
        stat = existing_stat
    else:
        # Create new stat
        stat = WeeklyStat(**stat_data.model_dump())
        db.add(stat)

    # Calculate points
    stat.points = ScoringEngine.calculate_weekly_points(stat)

    db.commit()
    db.refresh(stat)

    return {
        "message": "Weekly stats saved successfully",
        "week": stat.week,
        "qb_name": qb.name,
        "points": stat.points
    }

@router.post("/bonuses/")
def add_season_bonus(bonus_data: SeasonBonusCreate, db: Session = Depends(get_db)):
    """
    Add a season bonus (MVP, Rookie of Year, etc.) for a QB.
    """
    # Check if QB exists
    qb = db.query(Quarterback).filter(Quarterback.id == bonus_data.qb_id).first()
    if not qb:
        raise HTTPException(status_code=404, detail="Quarterback not found")

    # Validate bonus type
    try:
        bonus_type = BonusType[bonus_data.bonus_type]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Invalid bonus type: {bonus_data.bonus_type}")

    # Calculate points for this bonus
    points = ScoringEngine.get_bonus_points(bonus_type)

    # Check if bonus already exists
    existing_bonus = db.query(SeasonBonus).filter(
        SeasonBonus.qb_id == bonus_data.qb_id,
        SeasonBonus.season == bonus_data.season,
        SeasonBonus.bonus_type == bonus_type
    ).first()

    # Player of the Week/Month can be won many times in a season; the
    # MVP finishes and Rookie of the Year can only be won once.
    repeatable = {BonusType.CONF_POW, BonusType.CONF_POM}
    if existing_bonus and bonus_type not in repeatable:
        raise HTTPException(status_code=400, detail="This bonus already exists for this QB")

    # Create bonus
    bonus = SeasonBonus(
        qb_id=bonus_data.qb_id,
        season=bonus_data.season,
        bonus_type=bonus_type,
        points=points
    )
    db.add(bonus)
    db.commit()
    db.refresh(bonus)

    return {
        "message": "Bonus added successfully",
        "qb_name": qb.name,
        "bonus_type": bonus_type.value,
        "points": points
    }

@router.post("/playoffs/")
def add_playoff_appearance(playoff_data: PlayoffAppearanceCreate, db: Session = Depends(get_db)):
    """
    Add a playoff appearance for a QB.
    """
    # Check if QB exists
    qb = db.query(Quarterback).filter(Quarterback.id == playoff_data.qb_id).first()
    if not qb:
        raise HTTPException(status_code=404, detail="Quarterback not found")

    # Validate playoff round
    try:
        playoff_round = PlayoffRound[playoff_data.round]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Invalid playoff round: {playoff_data.round}")

    # Calculate points for this playoff appearance
    points = ScoringEngine.get_playoff_points(playoff_round, playoff_data.won_super_bowl)

    # Check if playoff appearance already exists
    existing_playoff = db.query(PlayoffAppearance).filter(
        PlayoffAppearance.qb_id == playoff_data.qb_id,
        PlayoffAppearance.season == playoff_data.season,
        PlayoffAppearance.round == playoff_round
    ).first()

    if existing_playoff:
        raise HTTPException(status_code=400, detail="This playoff appearance already exists for this QB")

    # Create playoff appearance
    playoff = PlayoffAppearance(
        qb_id=playoff_data.qb_id,
        season=playoff_data.season,
        round=playoff_round,
        won_super_bowl=playoff_data.won_super_bowl,
        points=points
    )
    db.add(playoff)
    db.commit()
    db.refresh(playoff)

    return {
        "message": "Playoff appearance added successfully",
        "qb_name": qb.name,
        "round": playoff_round.value,
        "points": points
    }

@router.post("/sync-stats/")
def sync_nfl_stats(season: int = 2026, db: Session = Depends(get_db)):
    """
    Sync NFL season aggregate stats from nflreadpy.
    This will fetch season totals for all rostered QBs and update the database.
    """
    try:
        result = NFLStatsService.sync_qb_season_stats(db, season)
        return {
            "message": f"Successfully synced season stats for {season}",
            **result
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to sync stats: {str(e)}")

@router.post("/sync-wins/")
def sync_qb_wins(season: int = 2026, db: Session = Depends(get_db)):
    """
    Sync QB wins from NFL game results.
    Only credits wins to the starting QB for each game.

    Awards:
    - 3 points for regular season win
    - 4 points for prime time win (games starting at 5 PM or later)
    """
    try:
        result = NFLStatsService.sync_qb_wins(db, season)
        return {
            "message": f"Successfully synced QB wins for {season}",
            **result
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to sync wins: {str(e)}")

@router.post("/sync-teams/")
def sync_nfl_teams(season: int = 2026, db: Session = Depends(get_db)):
    """
    Update each rostered QB's NFL team from the latest weekly NFL rosters.
    Safe to run repeatedly.
    """
    try:
        return {"message": f"Synced NFL teams for {season}", **NFLStatsService.sync_nfl_teams(db, season)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to sync NFL teams: {str(e)}")

@router.post("/sync-playoffs/")
def sync_playoff_wins(season: int = 2026, db: Session = Depends(get_db)):
    """
    Sync playoff appearances from NFL game results.
    Credits the starting QB on BOTH teams in each playoff round (rule 6.4).

    Points per appearance (cumulative):
    - Wild Card: 3 points
    - Divisional: 6 points
    - Conference Championship: 10 points
    - Super Bowl: 15 points (+25 for the winner)
    """
    try:
        result = NFLStatsService.sync_playoff_appearances(db, season)
        return {
            "message": f"Successfully synced playoff appearances for {season}",
            **result
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to sync playoffs: {str(e)}")

@router.post("/seed-awards/")
def seed_awards(season: int = 2026, db: Session = Depends(get_db)):
    """
    Seed Player of the Week and Player of the Month awards for the season.

    Records the hand-entered lists in app/data/awards.py, then rebuilds the
    season's POW/POM points from every recorded award, including the ones
    the award sync found on NFL.com. Safe to run multiple times.

    New winners don't need adding by hand: the award sync (/sync-awards/,
    run by the score-sync cron) picks them up from NFL.com.
    """
    from app.data.awards import PLAYERS_OF_MONTH, PLAYERS_OF_WEEK
    from app.models.models import AwardWinner
    from app.services.awards import AwardsService

    # Rebuilding a season with no recorded awards would wipe its POW/POM
    # points (e.g. history seasons, whose awards come from /seed-history/).
    has_awards = (season in PLAYERS_OF_WEEK or season in PLAYERS_OF_MONTH
                  or db.query(AwardWinner).filter(AwardWinner.season == season).count())
    if not has_awards:
        raise HTTPException(status_code=400, detail=f"No POW/POM award list for {season}")

    manual = AwardsService.seed_manual(db, season)
    points = AwardsService.rebuild_bonuses(db, season)
    return {
        "message": f"Awards seeded successfully for {season}",
        "pow_awards": points["pow_awards"],
        "pom_awards": points["pom_awards"],
        "total_awards": points["pow_awards"] + points["pom_awards"],
        "total_points": points["points"],
        "points_by_qb": points["points_by_qb"],
        "new_manual_awards_recorded": manual["recorded"],
        "manual_names_not_on_roster": manual["not_on_roster"],
    }

@router.post("/sync-awards/")
def sync_awards(season: int = 2026, full: bool = False, dry_run: bool = False,
                db: Session = Depends(get_db)):
    """
    Pick up new AFC/NFC Offensive Players of the Week and Month from NFL.com.

    Only rostered QBs score. Each award is recorded once with its week or
    month, so repeating this never double counts, and awards already seeded
    by hand are recognised. Reads the current and previous month's NFL.com
    articles; full=true reads the whole season. dry_run=true shows what it
    would add without changing anything.

    If NFL.com can't be read, nothing changes and the problems are listed in
    the response; the call itself still succeeds so the score sync carries on.
    """
    from app.services.awards import AwardsService

    try:
        return AwardsService.sync_from_nfl(db, season, full=full, dry_run=dry_run)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to sync awards: {str(e)}")


@router.post("/sync-projections/")
def sync_projections(season: int = 2026, db: Session = Depends(get_db)):
    """
    Simulate the rest of the season and store each QB's projected total and the
    projected standings for the current week. Safe to run repeatedly.
    """
    from app.services.projections import ProjectionsService

    try:
        return {"message": f"Projected the {season} season", **ProjectionsService.update(db, season)}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update projections: {str(e)}")


@router.get("/debug-nfl-columns/")
def debug_nfl_columns(season: int = 2024):
    """
    Debug endpoint to see what columns are available in NFL data.
    """
    try:
        import nflreadpy as nfl
        stats = nfl.load_player_stats(seasons=[season], summary_level="reg")
        data = stats.to_pandas()
        qb_data = data[data['position'] == 'QB']
        return {
            "columns": list(data.columns),
            "total_players": len(data),
            "total_qbs": len(qb_data),
            "sample_qb": qb_data.head(1).to_dict('records')[0] if len(qb_data) > 0 else {}
        }
    except Exception as e:
        return {"error": str(e)}

@router.post("/seed-history/")
def seed_history(db: Session = Depends(get_db)):
    """
    Load league history: 2021-2024 rosters, their NFL stats, wins, playoffs
    and awards, plus every draft pick (2021-2026). Safe to run repeatedly.
    Data lives in app/data/history.py.
    """
    from app.services.history import HistoryService

    try:
        return {"message": "League history seeded", **HistoryService.seed_history(db)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to seed history: {str(e)}")

@router.post("/seed-database/")
def seed_database(season: int = 2026, db: Session = Depends(get_db)):
    """
    ONE-TIME SETUP per season: Seeds the database with teams and QBs.

    Season-scoped: refuses to run if the target season is already seeded, so
    prior seasons are always preserved. To re-seed a season, delete its squads
    first.
    """
    from app.models.models import Squad

    # Check if already seeded
    existing_squads = db.query(Squad).filter(Squad.season == season).count()
    if existing_squads > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Database already has {existing_squads} squads for {season}. Delete them first if you want to re-seed."
        )

    # Roster data (2026 season). nfl_team is display-only; NFL sync matches by
    # name. "TBD" marks 2026 rookies whose NFL team still needs confirmation.
    rosters = {
        "Team AP": {
            "owner": "Austin Poncelet",
            "qbs": [
                {"name": "Justin Herbert", "nfl_team": "LAC"},
                {"name": "Baker Mayfield", "nfl_team": "TB"},
                {"name": "Tua Tagovailoa", "nfl_team": "ATL"},
                {"name": "C.J. Stroud", "nfl_team": "HOU"},
                {"name": "Joe Flacco", "nfl_team": "CIN"},
                {"name": "Bo Nix", "nfl_team": "DEN"},
                {"name": "Malik Willis", "nfl_team": "MIA"},
                {"name": "Mason Rudolph", "nfl_team": "PIT"},
            ]
        },
        "Team Jar-Jar": {
            "owner": "Brad Foster",
            "qbs": [
                {"name": "Patrick Mahomes", "nfl_team": "KC"},
                {"name": "Jalen Hurts", "nfl_team": "PHI"},
                {"name": "Trevor Lawrence", "nfl_team": "JAX"},
                {"name": "Brock Purdy", "nfl_team": "SF"},
                {"name": "Michael Penix Jr.", "nfl_team": "ATL"},
                {"name": "Jaxson Dart", "nfl_team": "NYG"},
                {"name": "Mac Jones", "nfl_team": "SF"},
                {"name": "Justin Fields", "nfl_team": "KC"},
            ]
        },
        "Team Mojo": {
            "owner": "Marc Orlando",
            "qbs": [
                {"name": "Josh Allen", "nfl_team": "BUF"},
                {"name": "Geno Smith", "nfl_team": "NYJ"},
                {"name": "Cam Ward", "nfl_team": "TEN"},
                {"name": "Drake Maye", "nfl_team": "NE"},
                {"name": "Shedeur Sanders", "nfl_team": "CLE"},
                {"name": "Deshaun Watson", "nfl_team": "CLE"},
                {"name": "Carson Beck", "nfl_team": "ARI"},
                {"name": "Jacoby Brissett", "nfl_team": "ARI"},
            ]
        },
        "Team BMOC": {
            "owner": "Sean McLaughlin",
            "qbs": [
                {"name": "Bryce Young", "nfl_team": "CAR"},
                {"name": "Matthew Stafford", "nfl_team": "LAR"},
                {"name": "Aaron Rodgers", "nfl_team": "PIT"},
                {"name": "Sam Darnold", "nfl_team": "SEA"},
                {"name": "Tyler Shough", "nfl_team": "NO"},
                {"name": "Caleb Williams", "nfl_team": "CHI"},
                {"name": "Drew Allar", "nfl_team": "PIT"},
                {"name": "Spencer Rattler", "nfl_team": "NO"},
            ]
        },
        "Team TK": {
            "owner": "Tyler Krieger",
            "qbs": [
                {"name": "Joe Burrow", "nfl_team": "CIN"},
                {"name": "Lamar Jackson", "nfl_team": "BAL"},
                {"name": "Jared Goff", "nfl_team": "DET"},
                {"name": "Daniel Jones", "nfl_team": "IND"},
                {"name": "Dillon Gabriel", "nfl_team": "CLE"},
                {"name": "J.J. McCarthy", "nfl_team": "MIN"},
                {"name": "Ty Simpson", "nfl_team": "LAR"},
                {"name": "Cade Klubnik", "nfl_team": "NYJ"},
            ]
        },
        "Team Rose": {
            "owner": "Austin Rose",
            "qbs": [
                {"name": "Dak Prescott", "nfl_team": "DAL"},
                {"name": "Kyler Murray", "nfl_team": "MIN"},
                {"name": "Jordan Love", "nfl_team": "GB"},
                {"name": "Jayden Daniels", "nfl_team": "WAS"},
                {"name": "Will Howard", "nfl_team": "PIT"},
                {"name": "Fernando Mendoza", "nfl_team": "LV"},
                {"name": "Kirk Cousins", "nfl_team": "LV"},
                {"name": "Davis Mills", "nfl_team": "HOU"},
            ]
        },
    }

    # Create squads and QBs
    total_qbs = 0
    for squad_name, squad_data in rosters.items():
        squad = Squad(
            name=squad_name,
            owner=squad_data["owner"],
            season=season
        )
        db.add(squad)
        db.flush()  # Get the squad ID

        for qb_data in squad_data["qbs"]:
            qb = Quarterback(
                name=qb_data["name"],
                nfl_team=qb_data["nfl_team"],
                squad_id=squad.id,
                season=season
            )
            db.add(qb)
            total_qbs += 1

    db.commit()

    return {
        "message": f"Database seeded successfully for {season} season!",
        "squads_created": len(rosters),
        "qbs_created": total_qbs,
        "next_steps": [
            "Visit /api/admin/sync-stats/ to sync NFL stats",
            "Visit /api/admin/sync-wins/ to sync QB wins"
        ]
    }
