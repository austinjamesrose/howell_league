"""
Projected end-of-season totals for every rostered QB, and the league standings
they lead to.

update() downloads the latest NFL data, the fantasy sites' weekly projections
and the betting odds (app/services/forecasts.py), simulates the rest of the season
(app/services/season_simulator.py) and stores the result as the snapshot for
the last completed NFL week. The score-sync cron runs it after every sync.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Set, Tuple

import nflreadpy as nfl
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models.models import (
    AwardAnnouncement, AwardWinner, BonusType, ProjectionSnapshot, Quarterback, SeasonBonus, Squad, WeeklyStat,
)
from app.services.forecasts import Forecasts, fetch_forecasts
from app.services.nfl_awards_source import normalize_name
from app.services.nfl_stats import NFLStatsService
from app.services.scoring import ScoringEngine
from app.services.season_simulator import (
    AWARD_MONTHS, COMPONENTS, CONFERENCE_NAMES, LAST_SEASON_WEIGHT, OFFSEASON_WEEKS, SeasonInputs, simulate,
)

logger = logging.getLogger(__name__)

RUNS = 10_000
COUNTED_QBS = 5
PRIME_TIME_HOUR = 17
HONORS = {BonusType.MVP, BonusType.MVP_RUNNER_UP, BonusType.MVP_3RD, BonusType.MVP_4TH,
          BonusType.MVP_5TH, BonusType.ROOKIE_OF_YEAR}
STAT_FIELDS = ["passing_yards", "rushing_yards", "passing_tds", "rushing_tds",
               "receiving_tds", "interceptions", "fumbles"]


class NFLData:
    """The nflverse tables a projection reads, as pandas frames."""

    def __init__(self, season: int):
        self.season = season
        self.schedules = nfl.load_schedules(seasons=[season - 1, season]).to_pandas()
        self.stats = {}
        for year in (season - 1, season):
            try:
                self.stats[year] = NFLStatsService.load_weekly_player_stats(year)
            except ConnectionError:
                # nflverse publishes a season's file after its first games.
                if year == season and self.schedules.query("season == @season")["home_score"].notna().any():
                    raise
                self.stats[year] = self.stats[season - 1].iloc[0:0]
        self.players = nfl.load_players().to_pandas()


def _score_lines(stats: pd.DataFrame) -> pd.DataFrame:
    """player_id, week and the scored stats of every QB stat line."""
    qbs = stats[stats["position"] == "QB"]
    lines = [{"player_id": row["player_id"], "week": int(row["week"]), "team": row["team"],
              "season_type": row["season_type"], **NFLStatsService.stat_line(row)}
             for row in qbs.to_dict("records")]
    return pd.DataFrame(lines, columns=["player_id", "week", "team", "season_type", *STAT_FIELDS])


def _points(fields) -> float:
    return ScoringEngine.calculate_weekly_points(WeeklyStat(**{f: int(fields[f]) for f in STAT_FIELDS}))


def _expected_points(fields: Dict[str, float]) -> float:
    """League points for a projected stat line, whose stats are fractions."""
    return sum(fields[f] * _points({**dict.fromkeys(STAT_FIELDS, 0), f: 100}) / 100 for f in STAT_FIELDS)


def _games(schedule: pd.DataFrame, stats: pd.DataFrame, through_week: Optional[int]) -> pd.DataFrame:
    """
    The schedule in the simulator's format. A game counts as played once its
    score and both teams' player stats are published. `through_week` hides
    everything later, to see a past week as it looked then.
    """
    with_stats = set(zip(stats["week"], stats["team"]))
    rows = []
    for g in schedule.to_dict("records"):
        week = int(g["week"])
        hidden = through_week is not None and week > through_week
        played = (not hidden and pd.notna(g["home_score"])
                  and (week, g["home_team"]) in with_stats and (week, g["away_team"]) in with_stats)
        if hidden and g["game_type"] != "REG":
            continue
        if played:
            home_qb, away_qb = (NFLStatsService.starting_qb(g, side, stats)[0] for side in ("home", "away"))
        elif hidden:
            home_qb = away_qb = None
        else:
            home_qb, away_qb = (g[f"{side}_qb_id"] if isinstance(g[f"{side}_qb_id"], str) else None
                                for side in ("home", "away"))
        # Lines come out about a week ahead.
        line = g["spread_line"] if through_week is None or week <= through_week + 1 else np.nan
        hour = str(g["gametime"] or "").split(":")[0]
        rows.append({
            "week": week, "game_type": g["game_type"],
            "month": AWARD_MONTHS.get(pd.Timestamp(g["gameday"]).month),
            "prime_time": hour.isdigit() and int(hour) >= PRIME_TIME_HOUR,
            "neutral": g["location"] == "Neutral",
            "home_team": g["home_team"], "away_team": g["away_team"],
            "line": float(line) if pd.notna(line) else np.nan, "played": bool(played),
            "home_score": g["home_score"] if played else np.nan,
            "away_score": g["away_score"] if played else np.nan,
            "home_qb": home_qb, "away_qb": away_qb,
        })
    return pd.DataFrame(rows)


def last_completed_week(games: pd.DataFrame) -> int:
    """Last week before the first unplayed game; 0 before the season starts."""
    unplayed = games.loc[~games["played"], "week"]
    return int(unplayed.min()) - 1 if len(unplayed) else int(games["week"].max())


def _lines(data: NFLData, games: pd.DataFrame, now: int) -> pd.DataFrame:
    """Every betting line known now, with its age in weeks."""
    last = data.schedules[(data.schedules["season"] == data.season - 1) & (data.schedules["game_type"] == "REG")]
    last = pd.DataFrame({
        "age": now + OFFSEASON_WEEKS - last["week"], "home_team": last["home_team"], "away_team": last["away_team"],
        "neutral": last["location"] == "Neutral", "line": last["spread_line"]})
    current = games[games["game_type"] == "REG"].assign(age=lambda g: (now + 1 - g["week"]).clip(lower=0))
    return pd.concat([last, current[last.columns]]).dropna(subset=["line"])


def _start_rates(data: NFLData, games: pd.DataFrame, game_points: Dict[Tuple[str, int], float]) -> Dict:
    """player id -> (weighted starts, weighted points) from this season and last."""
    totals: Dict[str, List[float]] = {}

    def add(qb, points, weight):
        if isinstance(qb, str) and points is not None:
            entry = totals.setdefault(qb, [0.0, 0.0])
            entry[0] += weight
            entry[1] += weight * points

    for g in games[games["played"]].itertuples():
        for qb in (g.home_qb, g.away_qb):
            add(qb, game_points.get((qb, g.week)), 1.0)

    previous = data.stats[data.season - 1]
    lines = _score_lines(previous)
    points = {(row["player_id"], row["week"]): _points(row) for row in lines.to_dict("records")}
    schedule = data.schedules[data.schedules["season"] == data.season - 1]
    for g in schedule[schedule["home_score"].notna()].to_dict("records"):
        for side in ("home", "away"):
            qb, _ = NFLStatsService.starting_qb(g, side, previous)
            add(qb, points.get((qb, int(g["week"]))), LAST_SEASON_WEIGHT)
    return {qb: (starts, total) for qb, (starts, total) in totals.items()}


def build_inputs(data: NFLData, announced: Set[Tuple[str, str, str]], honors_decided: bool = False,
                 through_week: Optional[int] = None) -> Tuple[SeasonInputs, int]:
    """Simulator inputs, and the last completed week they reflect."""
    stats = data.stats[data.season]
    schedule = data.schedules[data.schedules["season"] == data.season]
    games = _games(schedule, stats, through_week)
    week = last_completed_week(games)

    # Stat lines from played games only, so points and results always agree.
    played = set()
    for g in games[games["played"]].itertuples():
        played |= {(g.week, g.home_team), (g.week, g.away_team)}
    lines = _score_lines(stats)
    lines = lines[[key in played for key in zip(lines["week"], lines["team"])]]
    game_points = {(row["player_id"], row["week"]): _points(row) for row in lines.to_dict("records")}
    # The league scores regular season stats only.
    totals = lines[lines["season_type"] == "REG"].groupby("player_id")[STAT_FIELDS].sum()
    stat_points = {player: _points(row) for player, row in totals.iterrows()}

    # An award from before the latest completed week is settled either way. A
    # rebuilt week also has its own awards, announced before the next games.
    regular = games[games["game_type"] == "REG"]
    settled = set(announced)
    settled_before = week if through_week is None else week + 1
    for conference in CONFERENCE_NAMES:
        settled |= {("POW", str(w), conference) for w in regular["week"].unique() if w < settled_before}
        settled |= {("POM", month, conference)
                    for month, last in regular.groupby("month")["week"].max().items() if last < settled_before}

    rookies = data.players[data.players["rookie_season"] == data.season]
    season_over = bool(games["played"].all()) and (games["game_type"] == "SB").any()
    return SeasonInputs(
        games=games, lines=_lines(data, games, week), stat_points=stat_points, game_points=game_points,
        starts=_start_rates(data, games, game_points),
        rookies=set(rookies.loc[rookies["position"] == "QB", "gsis_id"].dropna()),
        announced=settled,
        mvp_decided=honors_decided or season_over, roy_decided=honors_decided or season_over,
    ), week


def _ids_by_name(data: NFLData) -> Dict[str, str]:
    """
    Normalized name -> player id for everyone in the player list. The most
    recent player with a name wins, and a QB wins over other positions (a few
    starters, like Taysom Hill, are listed at another one).
    """
    everyone = data.players.assign(is_qb=data.players["position"] == "QB").sort_values(
        ["is_qb", "last_season"], na_position="first")
    return {normalize_name(row.display_name): row.gsis_id for row in everyone.itertuples()
            if isinstance(row.gsis_id, str)}


def add_forecasts(inputs: SeasonInputs, data: NFLData, forecasts: Forecasts) -> None:
    """
    Put the fantasy sites' projections and the betting odds into the inputs.

    The QB who started a team's previous game starts the next one, unless every
    site that covers the game has someone else. Then it's the QB with the best
    average projection. His points are the average of the sites that project him.
    """
    by_name = _ids_by_name(data)
    listed = data.players.dropna(subset=["espn_id", "gsis_id"])
    by_espn = {str(int(e)): g for e, g in zip(listed["espn_id"], listed["gsis_id"])}

    # (team, week) -> player -> one projection per site
    options: Dict[Tuple[str, int], Dict[str, List[float]]] = {}
    for weeks in forecasts.weekly.values():
        for week, players in weeks.items():
            for p in players:
                player = by_espn.get(p.espn_id) or by_name.get(normalize_name(p.name))
                if player is None:
                    logger.warning("Projected QB not in the player list: %s (%s)", p.name, p.team)
                    continue
                options.setdefault((p.team, week), {}).setdefault(player, []).append(_expected_points(p.stats))

    starter = {}
    for g in inputs.games[inputs.games["game_type"] == "REG"].sort_values("week").itertuples():
        for team, qb in ((g.home_team, g.home_qb), (g.away_team, g.away_qb)):
            if g.played:
                starter[team] = qb
                continue
            choices = options.get((team, g.week))
            if not choices:
                continue
            if starter.get(team) not in choices:
                starter[team] = max(choices, key=lambda player: sum(choices[player]) / len(choices[player]))
            projections = choices[starter[team]]
            inputs.projected[team, g.week] = (starter[team], sum(projections) / len(projections))

    quarterbacks = set(data.players.loc[data.players["position"] == "QB", "gsis_id"].dropna())

    def of_quarterbacks(odds):
        if odds is None:
            return None
        for unknown in odds.keys() - by_espn.keys():
            logger.warning("Award odds for a player not in the player list: ESPN id %s", unknown)
        return {by_espn[e]: chance for e, chance in odds.items() if by_espn.get(e) in quarterbacks}
    inputs.title_odds = forecasts.super_bowl
    inputs.mvp_odds = of_quarterbacks(forecasts.mvp)
    inputs.roy_odds = of_quarterbacks(forecasts.rookie)


def player_ids(data: NFLData, names: List[str]) -> Dict[str, str]:
    """
    Roster name -> nflverse player id. Names match the stats feed the way the
    stats sync matches them; a QB who hasn't played is looked up in the full
    player list.
    """
    ids = {}
    by_name = _ids_by_name(data)
    for name in names:
        if normalize_name(name) in by_name:
            ids[name] = by_name[normalize_name(name)]
    for year in (data.season - 1, data.season):
        stats = data.stats[year]
        qbs = stats[stats["position"] == "QB"]
        in_stats = dict(zip(qbs["player_display_name"], qbs["player_id"]))
        ids.update({name: in_stats[name] for name in names if name in in_stats})
    return ids


def summarize(points: Dict[str, np.ndarray], squads: Dict[str, List[str]]) -> Dict[str, Dict]:
    """
    Standings odds from [run] totals per QB: each run counts a squad's best
    five QBs and ranks the squads.
    """
    names = list(squads)
    totals = np.column_stack([
        np.sort(np.column_stack([points[qb] for qb in squads[name]]), axis=1)[:, -COUNTED_QBS:].sum(axis=1)
        for name in names])
    ranks = (-totals).argsort(axis=1).argsort(axis=1) + 1
    return {name: {
        "projected_points": round(float(totals[:, i].mean()), 2),
        "first_place_odds": round(float((ranks[:, i] == 1).mean()), 4),
        "last_place_odds": round(float((ranks[:, i] == len(names)).mean()), 4),
    } for i, name in enumerate(names)}


def _month(period: str) -> str:
    """The season's last monthly award covers December and January."""
    return period.split("/")[0].replace("January", "December")


class ProjectionsService:

    @staticmethod
    def _announced(db: Session, season: int) -> Set[Tuple[str, str, str]]:
        kinds = {BonusType.CONF_POW.value: "POW", BonusType.CONF_POM.value: "POM"}
        rows = [*db.query(AwardAnnouncement).filter(AwardAnnouncement.season == season),
                *db.query(AwardWinner).filter(AwardWinner.season == season, AwardWinner.conference.isnot(None))]
        return {(kinds[r.award], _month(r.period), r.conference) for r in rows}

    @staticmethod
    def _bonuses(db: Session, season: int, through_week: Optional[int], games: pd.DataFrame) -> Dict[int, float]:
        """qb id -> award points already handed out (by the end of `through_week`, if given)."""
        bonuses: Dict[int, float] = {}
        if through_week is None:
            for b in db.query(SeasonBonus).filter(SeasonBonus.season == season):
                bonuses[b.qb_id] = bonuses.get(b.qb_id, 0.0) + b.points
            return bonuses
        month_ends = games[games["game_type"] == "REG"].groupby("month")["week"].max()
        qbs = {q.name: q.id for q in db.query(Quarterback).filter(Quarterback.season == season)}
        for w in db.query(AwardWinner).filter(AwardWinner.season == season):
            week = int(w.period) if w.award == BonusType.CONF_POW.value else month_ends[_month(w.period)]
            if week <= through_week and w.qb_name in qbs:
                qb_id = qbs[w.qb_name]
                bonuses[qb_id] = bonuses.get(qb_id, 0.0) + ScoringEngine.get_bonus_points(BonusType(w.award))
        return bonuses

    @staticmethod
    def update(db: Session, season: int, data: Optional[NFLData] = None, runs: int = RUNS,
               fetch: Callable[[int, List[int]], Forecasts] = fetch_forecasts) -> Dict:
        """
        Project the season from the latest NFL data and forecasts, and store it
        as the current week's snapshot. Earlier weeks with no snapshot are
        rebuilt from what was known then, so the week-by-week history has no
        gaps. We don't have the forecasts from back then, so a rebuilt week goes
        by each QB's own scoring and the betting lines.
        """
        data = data or NFLData(season)
        latest = ProjectionsService._store(db, season, data, runs, fetch=fetch)
        stored = {w for (w,) in db.query(ProjectionSnapshot.week).filter(ProjectionSnapshot.season == season)}
        rebuilt = [week for week in range(1, latest.week) if week not in stored]
        for week in rebuilt:
            ProjectionsService._store(db, season, data, runs, through_week=week)
        db.commit()
        return {"season": season, "week": latest.week, "runs": runs, "rebuilt_weeks": rebuilt}

    @staticmethod
    def _store(db: Session, season: int, data: NFLData, runs: int,
               through_week: Optional[int] = None,
               fetch: Optional[Callable[[int, List[int]], Forecasts]] = None) -> ProjectionSnapshot:
        """Simulate from now, or from the end of `through_week`, and save the snapshot."""
        qbs = db.query(Quarterback).filter(Quarterback.season == season).all()
        honors = db.query(SeasonBonus).filter(
            SeasonBonus.season == season, SeasonBonus.bonus_type.in_(HONORS)).count() > 0
        announced = ProjectionsService._announced(db, season) if through_week is None else set()
        inputs, week = build_inputs(data, announced, honors and through_week is None, through_week)
        sources = []
        season_over = bool(inputs.games["played"].all()) and (inputs.games["game_type"] == "SB").any()
        if fetch and not season_over:
            regular = inputs.games[inputs.games["game_type"] == "REG"]
            forecasts = fetch(season, sorted(int(w) for w in regular.loc[~regular["played"], "week"].unique()))
            add_forecasts(inputs, data, forecasts)
            sources = [*forecasts.weekly, *(["DraftKings"] if forecasts.super_bowl else [])]
        bonuses = ProjectionsService._bonuses(db, season, through_week, inputs.games)

        ids = player_ids(data, [qb.name for qb in qbs])
        result = simulate(inputs, sorted(set(ids.values())), runs=runs, seed=season * 100 + week)

        totals, players = {}, {}
        for qb in qbs:
            banked = bonuses.get(qb.id, 0.0)
            player = ids.get(qb.name)
            points = result.points(player) if player else np.zeros(runs)
            parts = result.mean_components(player) if player else dict.fromkeys(COMPONENTS, 0.0)
            totals[qb.name] = points + banked
            players[str(qb.id)] = {
                "projected_points": round(float(totals[qb.name].mean()), 2),
                "awards_so_far": banked,
                "breakdown": {name: round(value, 2) for name, value in parts.items()},
            }
        squads = db.query(Squad).filter(Squad.season == season).all()
        standings = summarize(totals, {s.name: [q.name for q in s.quarterbacks] for s in squads})

        snapshot = db.query(ProjectionSnapshot).filter(
            ProjectionSnapshot.season == season, ProjectionSnapshot.week == week).first()
        if snapshot is None:
            snapshot = ProjectionSnapshot(season=season, week=week)
            db.add(snapshot)
        snapshot.generated_at = datetime.now(timezone.utc)
        snapshot.data = {"runs": runs, "sources": sources, "quarterbacks": players,
                         "squads": {str(s.id): standings[s.name] for s in squads}}
        return snapshot

    @staticmethod
    def get(db: Session, season: int) -> Dict:
        """Latest projections, with each squad's projection after every stored week."""
        snapshots = db.query(ProjectionSnapshot).filter(
            ProjectionSnapshot.season == season).order_by(ProjectionSnapshot.week).all()
        if not snapshots:
            return {"season": season, "week": None, "generated_at": None, "quarterbacks": {}, "squads": [],
                    "history": []}
        latest = snapshots[-1]
        squads = {str(s.id): s for s in db.query(Squad).filter(Squad.season == season)}
        rows = [{"squad_id": int(i), "squad_name": squads[i].name, "owner": squads[i].owner, **values}
                for i, values in latest.data["squads"].items() if i in squads]
        rows.sort(key=lambda r: r["projected_points"], reverse=True)
        for rank, row in enumerate(rows, start=1):
            row["projected_rank"] = rank
        return {
            "season": season, "week": latest.week, "runs": latest.data["runs"],
            "sources": latest.data["sources"],
            "generated_at": latest.generated_at.isoformat(),
            "quarterbacks": latest.data["quarterbacks"], "squads": rows,
            "history": [{"week": s.week, "squads": {
                i: {"projected_points": v["projected_points"], "first_place_odds": v["first_place_odds"]}
                for i, v in s.data["squads"].items()}} for s in snapshots],
        }
