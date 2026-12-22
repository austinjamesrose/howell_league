"""
Measure the constants in app/services/season_simulator.py from past seasons.

    cd backend && python -m tools.fit_projections

Prints each constant next to a fresh estimate. Nothing is written: update the
simulator by hand after a season or two of new data. Needs a network connection
(nflverse); reads award winners from app/data.
"""
import nflreadpy as nfl
import numpy as np
import pandas as pd

from app.data.awards import PLAYERS_OF_MONTH, PLAYERS_OF_WEEK
from app.data.history import HISTORICAL_AWARDS
from app.services import season_simulator as sim
from app.services.nfl_awards_source import normalize_name
from app.services.nfl_stats import NFLStatsService
from app.services.projections import STAT_FIELDS

SEASONS = range(2021, 2026)     # finished seasons with complete award lists
# AP MVP votes and QB winners of AP Offensive Rookie of the Year that app/data lacks.
MVP_VOTES = {2025: {1: "Matthew Stafford", 2: "Drake Maye", 3: "Josh Allen", 5: "Trevor Lawrence"}}
MVP_PLACES = {2021: 3}          # only three players got votes in 2021
QB_ROOKIES_OF_YEAR = {
    2010: "Sam Bradford", 2011: "Cam Newton", 2012: "Robert Griffin III", 2016: "Dak Prescott",
    2019: "Kyler Murray", 2020: "Justin Herbert", 2023: "C.J. Stroud", 2024: "Jayden Daniels",
}


def points(rows: pd.DataFrame) -> np.ndarray:
    lines = pd.DataFrame([NFLStatsService.stat_line(r) for r in rows.to_dict("records")], columns=STAT_FIELDS)
    touchdowns = lines.passing_tds + lines.rushing_tds + lines.receiving_tds
    return (lines.passing_yards / 25 + lines.rushing_yards / 10 + 6 * touchdowns
            - 3 * (lines.interceptions + lines.fumbles)).to_numpy()


def load_starts() -> pd.DataFrame:
    """One row per QB start in the regular season."""
    games = nfl.load_schedules(seasons=list(SEASONS)).to_pandas()
    games = games[(games.game_type == "REG") & games.home_score.notna()]
    sides = []
    for side, sign in (("home", 1), ("away", -1)):
        sides.append(pd.DataFrame({
            "season": games.season, "week": games.week, "month": pd.to_datetime(games.gameday).dt.month,
            "team": games[f"{side}_team"], "player_id": games[f"{side}_qb_id"],
            "margin": sign * games.result, "over_line": sign * (games.result - games.spread_line)}))
    stats = nfl.load_player_stats(seasons=list(SEASONS), summary_level="week").to_pandas()
    stats = stats[stats.position == "QB"]
    stats = stats.assign(points=points(stats))[["season", "week", "player_id", "player_display_name", "points"]]
    starts = pd.concat(sides).merge(stats, on=["season", "week", "player_id"])
    return starts.assign(
        won=(starts.margin > 0).astype(float), name=starts.player_display_name.map(normalize_name),
        month=starts.month.map(sim.AWARD_MONTHS),
        conference=starts.team.map(lambda t: sim.CONFERENCE_NAMES[sim.CONFERENCE[sim.TEAM_INDEX[t]]]))


def fit_choice(ballots, ridge=1e-3):
    """
    Conditional logit by Newton's method. Each ballot is (features of each
    candidate, index of the winner or None when somebody else won).
    """
    size = ballots[0][0].shape[1]

    def evaluate(b):
        value, gradient, curvature = -ridge * b @ b / 2, -ridge * b, ridge * np.eye(size)
        for x, winner in ballots:
            utility = np.append(x @ b, 0)
            log_total = utility.max() + np.log(np.exp(utility - utility.max()).sum())
            odds = np.exp(utility[:-1] - log_total)
            mean = odds @ x
            value += (0 if winner is None else utility[winner]) - log_total
            gradient = gradient + (0 if winner is None else x[winner]) - mean
            curvature = curvature + (x * odds[:, None]).T @ x - np.outer(mean, mean)
        return value, gradient, curvature

    b = np.zeros(size)
    value, gradient, curvature = evaluate(b)
    for _ in range(100):
        step, scale = np.linalg.solve(curvature, gradient), 1.0
        while scale > 1e-6 and evaluate(b + scale * step)[0] < value:
            scale /= 2
        b = b + scale * step
        previous, (value, gradient, curvature) = value, evaluate(b)
        if abs(value - previous) < 1e-9:
            break
    return b


def ballot(candidates: pd.DataFrame, features, winners) -> tuple:
    hits = np.flatnonzero(candidates.name.isin({normalize_name(w) for w in winners}))
    return np.column_stack([np.ones(len(candidates)), *features]), (hits[0] if len(hits) else None)


def award_winners(kind: str, season: int, period) -> list:
    if season in HISTORICAL_AWARDS:
        return [name for name, when in HISTORICAL_AWARDS[season][kind] if str(when).split("/")[0] == str(period)]
    lists = PLAYERS_OF_WEEK if kind == "player_of_week" else PLAYERS_OF_MONTH
    return [name for when, name, _ in lists[season] if when == period]


def report(name, current, estimate):
    print(f"{name:20} now {np.round(current, 3)}   estimate {np.round(estimate, 3)}")


def main():
    starts = load_starts()

    report("MARGIN_SD", sim.MARGIN_SD, starts.over_line.std())
    regulars = starts[starts.groupby(["season", "player_id"]).week.transform("size") >= 8]
    around_mean = regulars.points - regulars.groupby(["season", "player_id"]).points.transform("mean")
    slope = (around_mean * regulars.over_line).sum() / (regulars.over_line ** 2).sum()
    report("POINTS_PER_MARGIN", sim.POINTS_PER_MARGIN, slope)
    report("START_SD", sim.START_SD, (around_mean - slope * regulars.over_line).std())

    week = [ballot(q, ((q.points - 30) / 10, q.won), award_winners("player_of_week", season, number))
            for (season, number, _), q in starts.groupby(["season", "week", "conference"])]
    report("POW_WEIGHTS", sim.POW_WEIGHTS, fit_choice(week))

    monthly = starts.groupby(["season", "month", "conference", "name"]).agg(
        points=("points", "sum"), won=("won", "sum"), starts=("won", "size")).reset_index()
    monthly = monthly[monthly.starts >= sim.POM_MIN_STARTS]
    month = [ballot(q, ((q.points - 100) / 25, q.won - 3), award_winners("player_of_month", season, name))
             for (season, name, _), q in monthly.groupby(["season", "month", "conference"])]
    report("POM_WEIGHTS", sim.POM_WEIGHTS, fit_choice(month))

    votes = {s: {place: name for name, place in a["mvp"]} for s, a in HISTORICAL_AWARDS.items()} | MVP_VOTES
    mvp = []
    for season, places in votes.items():
        q = starts[starts.season == season].groupby("name").agg(points=("points", "sum"), won=("won", "sum")).reset_index()
        for place in range(1, MVP_PLACES.get(season, 5) + 1):
            entry = ballot(q, ((q.points - 300) / 50, q.won - 10), [places[place]] if place in places else [])
            mvp.append(entry)
            if entry[1] is not None:
                q = q.drop(q.index[entry[1]])
    report("MVP_WEIGHTS", sim.MVP_WEIGHTS, fit_choice(mvp, ridge=0.05))

    seasons = list(range(2010, SEASONS[-1] + 1))
    totals = nfl.load_player_stats(seasons=seasons, summary_level="reg").to_pandas()
    totals = totals[totals.position == "QB"].merge(
        nfl.load_players().to_pandas()[["gsis_id", "rookie_season"]], left_on="player_id", right_on="gsis_id")
    rookies = totals[totals.season == totals.rookie_season]
    rookies = rookies.assign(points=points(rookies), name=rookies.player_display_name.map(normalize_name))
    rookie = [ballot(q, (q.points / 100,), [QB_ROOKIES_OF_YEAR[s]] if s in QB_ROOKIES_OF_YEAR else [])
              for s, q in rookies.groupby("season")]
    report("ROY_WEIGHTS", sim.ROY_WEIGHTS, fit_choice(rookie, ridge=0.05))


if __name__ == "__main__":
    main()
