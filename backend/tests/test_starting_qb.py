"""Win and playoff credit goes to the QB who started (in-memory database, no network)."""
import pandas as pd
import polars as pl
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.config import Base
from app.models.models import PlayoffAppearance, PlayoffRound, Quarterback, WeeklyStat
from app.services import nfl_stats
from app.services.nfl_stats import NFLStatsService

SEASON = 2026
IDS = {"Trevor Lawrence": "TL", "Quinn Ewers": "QE", "Sam Darnold": "SD", "Drew Lock": "DL", "C.J. Stroud": "CJ"}


def game(home_qb, away_qb, home_score, away_score, week=15, game_type="REG", gametime="13:00"):
    return {
        "week": week, "game_type": game_type, "gametime": gametime,
        "home_team": "JAX", "home_score": home_score, "home_qb_name": home_qb, "home_qb_id": IDS[home_qb],
        "away_team": "HOU", "away_score": away_score, "away_qb_name": away_qb, "away_qb_id": IDS[away_qb],
    }


def line(name, attempts, team="JAX", week=15):
    return {"player_id": IDS[name], "player_display_name": name, "team": team, "week": week, "attempts": attempts}


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add_all(Quarterback(name=name, nfl_team="X", season=SEASON) for name in IDS)
    session.commit()
    yield session
    session.close()


@pytest.fixture
def nflverse(monkeypatch):
    def load(games, lines):
        columns = ["player_id", "player_display_name", "team", "week", "attempts"]
        stats = pl.from_pandas(pd.DataFrame(lines, columns=columns).astype({"week": "int64", "attempts": "int64"}))
        monkeypatch.setattr(nfl_stats.nfl, "load_schedules", lambda seasons: pl.DataFrame(games))
        monkeypatch.setattr(nfl_stats.nfl, "load_player_stats", lambda seasons, summary_level: stats)
    return load


def wins(db):
    return {(s.quarterback.name, s.week, s.points) for s in db.query(WeeklyStat).filter(WeeklyStat.game_won)}


def credit_win(db, name, week=15, **stats):
    qb = db.query(Quarterback).filter(Quarterback.name == name).one()
    db.add(WeeklyStat(qb_id=qb.id, week=week, season=SEASON, game_won=True, points=3.0, **stats))
    db.commit()


def test_listed_starter_who_played_gets_the_win(db, nflverse):
    nflverse([game("Trevor Lawrence", "C.J. Stroud", 16, 10)], [line("Trevor Lawrence", 30)])
    NFLStatsService.sync_qb_wins(db, SEASON)
    assert wins(db) == {("Trevor Lawrence", 15, 3.0)}


def test_starter_who_left_early_keeps_the_win(db, nflverse):
    nflverse([game("Sam Darnold", "C.J. Stroud", 16, 10)], [line("Sam Darnold", 2), line("Drew Lock", 22)])
    NFLStatsService.sync_qb_wins(db, SEASON)
    assert wins(db) == {("Sam Darnold", 15, 3.0)}


def test_win_moves_from_the_qb_who_sat_out_to_the_one_who_played(db, nflverse):
    credit_win(db, "Trevor Lawrence")
    nflverse([game("Trevor Lawrence", "C.J. Stroud", 16, 10, gametime="20:15")], [line("Quinn Ewers", 23)])
    result = NFLStatsService.sync_qb_wins(db, SEASON)
    assert wins(db) == {("Quinn Ewers", 15, 4.0)}
    assert result["removed"] == [{"name": "Trevor Lawrence", "week": 15}]
    assert NFLStatsService.sync_qb_wins(db, SEASON)["removed"] == []


def test_removing_a_win_keeps_the_rest_of_the_stat_line(db, nflverse):
    credit_win(db, "Trevor Lawrence", passing_yards=250)
    nflverse([game("Trevor Lawrence", "C.J. Stroud", 16, 10)], [line("Quinn Ewers", 23)])
    NFLStatsService.sync_qb_wins(db, SEASON)
    stat = db.query(WeeklyStat).join(Quarterback).filter(Quarterback.name == "Trevor Lawrence").one()
    assert (stat.game_won, stat.passing_yards, stat.points) == (False, 250, 10.0)


def test_schedule_is_used_until_player_stats_are_published(db, nflverse):
    nflverse([game("Trevor Lawrence", "C.J. Stroud", 16, 10)], [])
    NFLStatsService.sync_qb_wins(db, SEASON)
    assert wins(db) == {("Trevor Lawrence", 15, 3.0)}


def test_weeks_without_a_completed_game_are_left_alone(db, nflverse):
    credit_win(db, "Sam Darnold", week=16)
    nflverse([game("Trevor Lawrence", "C.J. Stroud", 16, 10)], [line("Trevor Lawrence", 30)])
    NFLStatsService.sync_qb_wins(db, SEASON)
    assert ("Sam Darnold", 16, 3.0) in wins(db)


def test_playoff_appearance_goes_to_the_qb_who_played(db, nflverse):
    qb = db.query(Quarterback).filter(Quarterback.name == "Trevor Lawrence").one()
    db.add(PlayoffAppearance(qb_id=qb.id, season=SEASON, round=PlayoffRound.WILD_CARD, points=3))
    db.commit()
    nflverse(
        [game("Trevor Lawrence", "C.J. Stroud", 16, 10, week=19, game_type="WC")],
        [line("Quinn Ewers", 23, week=19), line("C.J. Stroud", 40, team="HOU", week=19)],
    )
    result = NFLStatsService.sync_playoff_appearances(db, SEASON)
    assert {a.quarterback.name for a in db.query(PlayoffAppearance)} == {"Quinn Ewers", "C.J. Stroud"}
    assert result["removed"] == [{"name": "Trevor Lawrence", "round": "WILD_CARD"}]
