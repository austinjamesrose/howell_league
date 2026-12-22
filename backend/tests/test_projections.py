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
from app.services.forecasts import ForecastError, Forecasts, PlayerForecast, fair_odds, fetch_forecasts
from app.services.projections import NFLData, ProjectionsService, add_forecasts, build_inputs, summarize
from app.services.season_simulator import CONFERENCE_NAMES, TEAM_INDEX, TEAMS, _Season, simulate

SEASON = 2026
WEEKS = 18
RUNS = 400
STATS = ["passing_yards", "rushing_yards", "passing_tds", "rushing_tds", "receiving_tds",
         "passing_interceptions", "sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost"]
NO_STATS = dict.fromkeys(["passing_yards", "rushing_yards", "passing_tds", "rushing_tds", "receiving_tds",
                          "interceptions", "fumbles"], 0.0)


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


def espn_id(player):
    return 100 * int(player[-1]) + TEAMS.index(player[:-1])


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
        [{"display_name": qb(t, n), "gsis_id": qb(t, n), "position": "QB", "rookie_season": 2020, "last_season": SEASON,
          "espn_id": espn_id(qb(t, n))}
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


def forecast(player, points=20.0):
    """A projection worth `points`, all of it from passing yards."""
    return PlayerForecast(player, player[:-1], {**NO_STATS, "passing_yards": 25 * points},
                          espn_id=str(espn_id(player)))


def with_forecasts(data, **forecasts):
    inputs, _ = build_inputs(data, set())
    add_forecasts(inputs, data, Forecasts(**forecasts))
    return inputs


def test_projected_stats_are_scored_by_league_rules():
    line = {"passing_yards": 250, "rushing_yards": 20, "passing_tds": 1.5, "rushing_tds": 0.5, "receiving_tds": 0,
            "interceptions": 0.5, "fumbles": 0.5}
    inputs = with_forecasts(nfl_data(10), weekly={"ESPN": {11: [PlayerForecast("BUF1", "BUF", line, espn_id=str(espn_id("BUF1")))]}})

    # 10 + 2 for yards, 2 TDs at 6, one turnover at -3
    assert inputs.projected == {("BUF", 11): ("BUF1", pytest.approx(21))}


def test_last_weeks_starter_plays_unless_every_site_benches_him():
    inputs = with_forecasts(nfl_data(10), weekly={
        "Sleeper": {11: [forecast("BUF2", 30), forecast("KC2", 10), forecast("NE1", 10)], 12: [forecast("KC1", 10)]},
        "ESPN": {11: [forecast("BUF1", 12), forecast("KC2", 20), forecast("NE1", 20)]}})

    assert inputs.projected["BUF", 11] == ("BUF1", pytest.approx(12))   # the sites disagree
    assert inputs.projected["KC", 11] == ("KC2", pytest.approx(15))     # they agree on someone new
    assert inputs.projected["KC", 12] == ("KC1", pytest.approx(10))     # and he's back a week later
    assert inputs.projected["NE", 11] == ("NE1", pytest.approx(15))


def test_projected_points_and_starter_carry_through_the_season():
    weeks = {week: [forecast("BUF2", 30)] for week in range(11, 18)}
    result = simulate(with_forecasts(nfl_data(10), weekly={"ESPN": weeks}), ["BUF1", "BUF2"], runs=2000)

    stats = result.components["stats"]
    assert (stats[:, result.players["BUF1"]] == 10 * 22).all()
    # Seven projected games, then Week 18 at the rate of a QB we know nothing about.
    assert stats[:, result.players["BUF2"]].mean() == pytest.approx(7 * 30 + 15, abs=2)
    assert result.components["playoffs"][:, result.players["BUF1"]].sum() == 0


def rest(monkeypatch, team, week):
    """Make `team` have its seed clinched going into `week`."""
    def clinched(self, remaining):
        result = np.zeros((self.runs, 32), dtype=bool)
        result[:, TEAM_INDEX[team]] = remaining["week"].min() == week
        return result
    monkeypatch.setattr(_Season, "_clinched", clinched)


def test_clinched_team_rests_its_starter_until_the_playoffs(monkeypatch):
    rest(monkeypatch, "BUF", 18)
    sites = {17: [forecast("BUF1", 30)], 18: [forecast("BUF1", 30)]}
    result = simulate(with_forecasts(nfl_data(16), weekly={"ESPN": sites}), ["BUF1", "BUF2"], runs=2000)

    assert result.components["stats"][:, result.players["BUF1"]].mean() == pytest.approx(16 * 22 + 30, abs=1)
    assert result.components["stats"][:, result.players["BUF2"]].sum() == 0    # no site says who fills in
    assert result.components["playoffs"][:, result.players["BUF1"]].sum() > 0


def test_backup_gets_the_rest_week_but_not_the_playoffs(monkeypatch):
    rest(monkeypatch, "BUF", 18)
    # Projected by the sites before the game...
    result = simulate(with_forecasts(nfl_data(17), weekly={"ESPN": {18: [forecast("BUF2", 12)]}}), [], runs=2000)
    assert result.components["stats"][:, result.players["BUF2"]].mean() == pytest.approx(12, abs=1)
    assert result.components["playoffs"][:, result.players["BUF2"]].sum() == 0
    assert result.components["playoffs"][:, result.players["BUF1"]].sum() > 0

    # ...and in the box score after it.
    played = nfl_data(18, starters=lambda team, week: qb(team, 2 if team == "BUF" and week == 18 else 1))
    result, _ = run(played, [])
    assert (result.components["stats"][:, result.players["BUF2"]] == 22).all()
    assert result.components["playoffs"][:, result.players["BUF2"]].sum() == 0
    assert result.components["playoffs"][:, result.players["BUF1"]].sum() > 0


def test_a_seed_is_clinched_only_when_no_result_can_change_it():
    inputs, _ = build_inputs(nfl_data(17), set())
    season = _Season(inputs, [], 200, np.random.default_rng(0))
    # Wins going into the last game: Buffalo two clear of the AFC, then Kansas
    # City and Baltimore level, a game ahead of Jacksonville.
    afc = {**dict.fromkeys(TEAMS[:16], 3), "BUF": 15, "KC": 13, "BAL": 13, "JAX": 12}
    for team, wins in afc.items():
        season.team_wins[:, TEAM_INDEX[team]] = wins
    clinched = season._clinched(inputs.games[inputs.games["week"] == 18]).mean(axis=0)

    assert clinched[TEAM_INDEX["BUF"]] == 1
    assert clinched[TEAM_INDEX["KC"]] == clinched[TEAM_INDEX["BAL"]] == clinched[TEAM_INDEX["JAX"]] == 0
    assert clinched[TEAM_INDEX["NYJ"]] == 0      # out of it, so nothing to rest for


def test_titles_and_awards_match_the_betting_odds():
    data = nfl_data(16)
    data.players.loc[data.players["gsis_id"] == "KC2", "rookie_season"] = SEASON

    def titles(result):
        # Worth 56 or 59 points, depending on a first-round bye.
        won = {t: (result.components["playoffs"][:, result.players[qb(t)]] >= 56).mean() for t in TEAMS}
        return {t: chance for t, chance in won.items() if chance > 0}

    odds = titles(simulate(with_forecasts(data), [], runs=4000))
    favorite, second = sorted(odds, key=odds.get)[-2:][::-1]
    odds |= {favorite: 0.03, second: 0.30}
    total = sum(odds.values())
    odds = {t: chance / total for t, chance in odds.items()}
    mvp = {str(espn_id("BUF1")): 0.7, str(espn_id("KC1")): 0.1}
    result = simulate(with_forecasts(data, super_bowl=odds, mvp=mvp, rookie={str(espn_id("KC2")): 0.25}),
                      ["KC2"], runs=4000)

    assert titles(result) == pytest.approx(odds, abs=0.02)
    awards = result.components["season_awards"]
    assert (awards[:, result.players["BUF1"]] == 50).mean() == pytest.approx(0.7, abs=0.03)
    assert (awards[:, result.players["KC1"]] == 50).mean() == pytest.approx(0.1, abs=0.03)
    assert (awards == 50).sum() / 4000 == pytest.approx(0.8, abs=0.03)       # the rest goes to another position
    assert (awards[:, result.players["KC2"]] >= 30).mean() == pytest.approx(0.25, abs=0.04)


def test_fair_odds_take_the_bookmakers_cut_out():
    fair = fair_odds({"favorite": "-150", "second": "+200", "longshot": "+2000"})   # 60%, 33%, 5% (98%)
    assert fair["favorite"] == pytest.approx(0.6)                                    # nothing to take out
    fair = fair_odds({"favorite": "-300", "second": "+200", "longshot": "+2000"})   # adds up to 113%
    assert sum(fair.values()) == pytest.approx(1)
    assert fair["longshot"] / (1 / 21) < fair["favorite"] / 0.75 < 1


def fake_sites(sleeper=True, espn=True, futures=True):
    def fetch(url, headers):
        if "sleeper" in url and sleeper:
            return [{"team": "LAR", "stats": {"pass_yd": 250, "pass_td": 2, "fum_lost": 0.5},
                     "player": {"first_name": "Matthew", "last_name": "Stafford"}},
                    {"team": "LAR", "stats": {}, "player": {"first_name": "Bench", "last_name": "Warmer"}}]
        if "fantasy.espn" in url and espn:
            row = {"seasonId": SEASON, "scoringPeriodId": 16, "statSplitTypeId": 1}
            return {"players": [{"player": {"id": 12483, "fullName": "Matthew Stafford", "proTeamId": 14, "stats": [
                {**row, "statSourceId": 0, "stats": {"3": 999}},
                {**row, "statSourceId": 1, "stats": {"3": 240, "4": 1.5, "20": 1}},
                {**row, "statSourceId": 1, "statSplitTypeId": 0, "stats": {"3": 4000}}]}}]}
        if "futures" in url and futures:
            team = {"team": {"$ref": "http://x/teams/25?lang=en"}, "value": "+100"}
            athlete = {"athlete": {"$ref": "http://x/athletes/4361741?lang=en"}, "value": "-400"}
            return {"items": [{"id": "1561", "futures": [{"books": [team]}]},
                              {"id": "1208", "futures": [{"books": [athlete]}]}, {"id": "9", "futures": []}]}
        raise OSError("down")
    return fetch


def test_reading_the_sites_and_the_odds():
    result = fetch_forecasts(SEASON, [16], fetch=fake_sites())

    sleeper, espn = result.weekly["Sleeper"][16], result.weekly["ESPN"][16]
    assert [(p.name, p.team) for p in sleeper + espn] == [("Matthew Stafford", "LA")] * 2
    assert sleeper[0].stats == {**NO_STATS, "passing_yards": 250, "passing_tds": 2, "fumbles": 0.5}
    assert espn[0].stats == {**NO_STATS, "passing_yards": 240, "passing_tds": 1.5, "interceptions": 1}
    assert (result.super_bowl, result.mvp, result.rookie) == ({"SF": 0.5}, {"4361741": 0.8}, None)


def test_one_fantasy_site_is_enough_but_no_sites_or_no_odds_is_an_error():
    assert list(fetch_forecasts(SEASON, [16], fetch=fake_sites(sleeper=False)).weekly) == ["ESPN"]
    with pytest.raises(ForecastError):
        fetch_forecasts(SEASON, [16], fetch=fake_sites(sleeper=False, espn=False))
    with pytest.raises(ForecastError):
        fetch_forecasts(SEASON, [16], fetch=fake_sites(futures=False))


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

    asked = []

    def fetch(season, weeks):
        asked.append(weeks)
        return Forecasts(weekly={"ESPN": {weeks[0]: [forecast("BUF1")]}}, super_bowl={"BUF": 1.0})

    def update(weeks):
        return ProjectionsService.update(db, SEASON, data=nfl_data(weeks), runs=50, fetch=fetch)

    first, again, later = update(3), update(3), update(4)

    assert (first["week"], first["rebuilt_weeks"]) == (3, [1, 2])
    assert again["rebuilt_weeks"] == later["rebuilt_weeks"] == []
    assert db.query(ProjectionSnapshot).count() == 4
    # Only the current week uses forecasts, for the games left to play.
    assert asked == [list(range(4, 19)), list(range(4, 19)), list(range(5, 19))]
    sources = {s.week: s.data["sources"] for s in db.query(ProjectionSnapshot)}
    assert sources == {1: [], 2: [], 3: ["ESPN", "DraftKings"], 4: ["ESPN", "DraftKings"]}

    response = ProjectionsService.get(db, SEASON)
    assert (response["week"], response["sources"]) == (4, ["ESPN", "DraftKings"])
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
