"""Season simulation and stored projections (synthetic season, no network)."""
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.config import Base
from app.models.models import AwardAnnouncement, BonusType, ProjectionSnapshot, Quarterback, SeasonBonus, Squad
from app.services import nfl_awards_source as source
from app.services.awards import AwardsService
from app.services.projections import NFLData, ProjectionsService, build_inputs, summarize
from app.services.season_simulator import CONFERENCE_NAMES, TEAMS, simulate

SEASON = 2026
WEEKS = 18
RUNS = 400
STATS = ["passing_yards", "rushing_yards", "passing_tds", "rushing_tds", "receiving_tds",
         "passing_interceptions", "sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost"]


def qb(team, number=1):
    return f"{team}{number}"


def schedule_row(season, week, home, away, game_type="REG", score=None, starters=None):
    home_qb, away_qb = starters or (qb(home), qb(away))
    return {
        "season": season, "week": week, "game_type": game_type,
        "gameday": str((pd.Timestamp(f"{season}-09-10") + pd.Timedelta(weeks=week - 1)).date()),
        "gametime": "13:00", "location": "Home", "spread_line": 3.0,
        "home_team": home, "away_team": away,
        "home_score": score[0] if score else np.nan, "away_score": score[1] if score else np.nan,
        "home_qb_id": home_qb, "home_qb_name": home_qb, "away_qb_id": away_qb, "away_qb_name": away_qb,
    }


def stat_row(player, team, week, season_type="REG"):
    """250 yards and 2 TDs: 22 points."""
    return {"player_id": player, "player_display_name": player, "position": "QB", "team": team, "week": week,
            "season_type": season_type, "attempts": 30, **dict.fromkeys(STATS, 0),
            "passing_yards": 250, "passing_tds": 2}


def nfl_data(played_weeks, starters=lambda team, week: qb(team), playoffs=()):
    """A round robin where the home team wins every played game 24-17."""
    games, stats = [], []
    order = list(range(32))
    for week in range(1, WEEKS + 1):
        for i in range(16):
            home, away = TEAMS[order[i]], TEAMS[order[31 - i]]
            played = week <= played_weeks
            pair = (starters(home, week), starters(away, week))
            games.append(schedule_row(SEASON, week, home, away, score=(24, 17) if played else None, starters=pair))
            if played:
                stats += [stat_row(pair[0], home, week), stat_row(pair[1], away, week)]
        order = [order[0], order[-1], *order[1:-1]]
    for week, game_type, home, away in playoffs:
        games.append(schedule_row(SEASON, week, home, away, game_type, score=(24, 17)))
        stats += [stat_row(qb(home), home, week, "POST"), stat_row(qb(away), away, week, "POST")]

    data = NFLData.__new__(NFLData)
    data.season = SEASON
    data.schedules = pd.DataFrame([schedule_row(SEASON - 1, 1, TEAMS[0], TEAMS[1], score=(24, 17)), *games])
    columns = list(stat_row("x", "x", 1))
    last_season = [stat_row(qb(t), t, 1) for t in TEAMS[:2]]
    data.stats = {SEASON - 1: pd.DataFrame(last_season, columns=columns), SEASON: pd.DataFrame(stats, columns=columns)}
    data.players = pd.DataFrame(
        [{"display_name": qb(t, n), "gsis_id": qb(t, n), "position": "QB", "rookie_season": 2020, "last_season": SEASON}
         for t in TEAMS for n in (1, 2)])
    return data


def run(data, players, announced=frozenset(), **kwargs):
    inputs, week = build_inputs(data, set(announced), **kwargs)
    return simulate(inputs, players, runs=RUNS), week


def test_last_weeks_starter_plays_every_remaining_game():
    data = nfl_data(10, starters=lambda team, week: qb(team, 2 if team == "BUF" and week == 10 else 1))
    result, week = run(data, ["BUF1", "BUF2", "KC1"])

    assert week == 10
    stats = result.components["stats"]
    assert (stats[:, result.players["BUF1"]] == 9 * 22).all()    # what he had when he lost the job
    backup = stats[:, result.players["BUF2"]]
    assert backup.std() > 0
    assert 22 + 8 * 10 < backup.mean() < 22 + 8 * 25             # one start so far, eight to go
    assert result.components["playoffs"][:, result.players["BUF1"]].sum() == 0


def test_regular_season_over_and_playoffs_not_scheduled_yet():
    result, week = run(nfl_data(WEEKS), [qb(t) for t in TEAMS])

    assert week == WEEKS
    playoffs = sum(result.components["playoffs"][:, result.players[qb(t)]] for t in TEAMS)
    # 12 wild card, 8 divisional, 4 conference and 2 Super Bowl starters, plus the win.
    assert (playoffs == 12 * 3 + 8 * 6 + 4 * 10 + 2 * 15 + 25).all()


def test_played_playoff_games_keep_their_results():
    # Both wild card rounds, using the matchups the standings produce.
    data = nfl_data(WEEKS)
    inputs, _ = build_inputs(data, set())
    from app.services.season_simulator import _Season
    season = _Season(inputs, [], 1, np.random.default_rng(0))
    season.play_regular_season()
    seeds = season._seeds()[0]
    pairs = [(TEAMS[s[h]], TEAMS[s[a]]) for s in seeds for h, a in ((1, 6), (2, 5), (3, 4))]

    data = nfl_data(WEEKS, playoffs=[(19, "WC", home, away) for home, away in pairs])
    result, week = run(data, [qb(t) for t in TEAMS])

    assert week == 19
    for home, away in pairs:
        assert (result.components["playoffs"][:, result.players[qb(away)]] == 3).all()
        assert (result.components["playoffs"][:, result.players[qb(home)]] >= 3 + 6).all()


def test_announced_awards_are_not_handed_out_again():
    everything = {("POW", str(w), c) for w in range(1, WEEKS + 1) for c in CONFERENCE_NAMES}
    everything |= {("POM", m, c) for m in ("September", "October", "November", "December") for c in CONFERENCE_NAMES}
    done, _ = run(nfl_data(WEEKS), ["BUF1"], announced=everything)
    waiting, _ = run(nfl_data(WEEKS), ["BUF1"], announced=everything - {("POW", "18", "AFC")})

    assert done.components["weekly_monthly_awards"].sum() == 0
    per_run = waiting.components["weekly_monthly_awards"].sum(axis=1)
    assert set(per_run) <= {0, 10} and per_run.sum() > 0


def test_standings_count_the_best_five():
    points = {f"a{i}": np.array([10.0, 0.0]) for i in range(6)} | {f"b{i}": np.array([9.0, 9.0]) for i in range(6)}
    result = summarize(points, {"A": [f"a{i}" for i in range(6)], "B": [f"b{i}" for i in range(6)]})

    assert result["A"] == {"projected_points": 25.0, "first_place_odds": 0.5, "last_place_odds": 0.5}
    assert result["B"]["projected_points"] == 45.0


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    for name, teams in (("Team A", TEAMS[:8]), ("Team B", TEAMS[8:16])):
        squad = Squad(name=name, owner=name, season=SEASON)
        session.add(squad)
        session.flush()
        session.add_all(Quarterback(name=qb(t), nfl_team=t, season=SEASON, squad_id=squad.id) for t in teams)
    session.commit()
    yield session
    session.close()


def test_update_stores_the_week_and_fills_in_earlier_ones(db):
    buf = db.query(Quarterback).filter(Quarterback.name == "BUF1").one()
    db.add(SeasonBonus(qb_id=buf.id, season=SEASON, bonus_type=BonusType.CONF_POW, points=10.0))
    db.commit()

    first = ProjectionsService.update(db, SEASON, data=nfl_data(3), runs=50)
    again = ProjectionsService.update(db, SEASON, data=nfl_data(3), runs=50)
    later = ProjectionsService.update(db, SEASON, data=nfl_data(4), runs=50)

    assert (first["week"], first["rebuilt_weeks"]) == (3, [1, 2])
    assert again["rebuilt_weeks"] == later["rebuilt_weeks"] == []
    assert db.query(ProjectionSnapshot).count() == 4

    response = ProjectionsService.get(db, SEASON)
    assert response["week"] == 4
    assert [h["week"] for h in response["history"]] == [1, 2, 3, 4]
    assert [s["projected_rank"] for s in response["squads"]] == [1, 2]
    player = response["quarterbacks"][str(buf.id)]
    assert player["awards_so_far"] == 10.0
    assert player["projected_points"] == pytest.approx(10 + sum(player["breakdown"].values()), abs=0.05)


def test_season_without_projections(db):
    assert ProjectionsService.get(db, 2025)["week"] is None


def test_award_sync_remembers_winners_nobody_rosters(db, monkeypatch):
    back = source.AwardAnnouncement("POW", "15", "NFC", "Jahmyr Gibbs", "DET", "RB", "https://example.com")
    monkeypatch.setattr(source, "fetch_announcements", lambda *args, **kwargs: ([back], []))

    AwardsService.sync_from_nfl(db, SEASON, dry_run=True)
    assert db.query(AwardAnnouncement).count() == 0
    AwardsService.sync_from_nfl(db, SEASON)
    AwardsService.sync_from_nfl(db, SEASON)

    assert db.query(AwardAnnouncement).count() == 1
    assert ("POW", "15", "NFC") in ProjectionsService._announced(db, SEASON)
