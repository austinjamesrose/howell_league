"""
Play out the rest of an NFL season many times and score every QB in each run.

Pure numpy/pandas: no database and no network, so it can be tested and
backtested on past seasons. app/services/projections.py feeds it.

Each run:
1. Plays the remaining regular season games. A game's expected margin is its
   betting line, or, for games without one yet, the gap between two team
   ratings fitted to the lines so far. Ratings drift the further out a game is.
2. Starts the QB the fantasy sites project for that game. Without a projection,
   whoever started the team's previous game plays on.
3. Draws each starter's points around his projection for that game or, without
   one, around his own scoring rate. He scores more in runs where his team beats
   expectations.
4. Hands out Player of the Week and Month, MVP votes and Rookie of the Year by
   odds that depend on how the QBs did in that run. Where there are betting odds
   for an award, each QB's average chance to win it matches them.
5. Seeds and plays the playoffs. Where there are Super Bowl odds, team strength
   is adjusted until each team wins the title as often as they say.

Games already played keep their real results in every run. The constants below
were measured on the 2021-2025 seasons; backend/tools/fit_projections.py
re-estimates the scoring and award ones.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from app.models.models import BonusType, PlayoffRound, WeeklyStat
from app.services.scoring import ScoringEngine

# --- Measured constants ------------------------------------------------------

MARGIN_SD = 12.6             # final margin vs. the betting line
RATING_DECAY = 0.8           # weight of a line, per week of age
RATING_RIDGE = 0.1
OFFSEASON_WEEKS = 22         # last season's lines count as this much older
RATING_VAR_START = 3.0       # variance of a team's rating error right now...
RATING_VAR_PER_WEEK = 1.0    # ...and how much it grows per week ahead

PRIOR_POINTS = 15.0          # points per start of a QB we know nothing about
PRIOR_STARTS = 6.0           # how many starts that assumption is worth
LAST_SEASON_WEIGHT = 0.5     # a start last season counts as half a start
START_SD = 8.4               # spread of a QB's points in one start
PROJECTED_START_SD = 9.0     # the same around the fantasy sites' projection (985 starts, 2025-26)
RATE_SD = 9.0                # spread behind the uncertainty in a QB's own rate
POINTS_PER_MARGIN = 0.267    # extra QB points per point of margin over the line

# Award odds: utility = constant + features * weights, against a constant
# "goes to a non-QB" option worth 0 (conditional logit).
POW_WEIGHTS = (-6.166, 2.244, 4.603)   # 1, (points - 30) / 10, won
POM_WEIGHTS = (-2.236, 1.226, 0.320)   # 1, (points - 100) / 25, wins - 3
MVP_WEIGHTS = (-4.774, 1.797, 0.649)   # 1, (points - 300) / 50, wins - 10
ROY_WEIGHTS = (-8.031, 2.820)          # 1, points / 100
POM_MIN_STARTS = 2

# Matching the Super Bowl odds: rounds of adjustment, points of team strength per
# unit of log-odds still missing, and the most a team may be moved.
TITLE_ROUNDS = 25
TITLE_STEP = 3.0
TITLE_MAX_EDGE = 12.0

# --- League structure --------------------------------------------------------

DIVISIONS = [
    ("AFC", ("BUF", "MIA", "NE", "NYJ")), ("AFC", ("BAL", "CIN", "CLE", "PIT")),
    ("AFC", ("HOU", "IND", "JAX", "TEN")), ("AFC", ("DEN", "KC", "LAC", "LV")),
    ("NFC", ("DAL", "NYG", "PHI", "WAS")), ("NFC", ("CHI", "DET", "GB", "MIN")),
    ("NFC", ("ATL", "CAR", "NO", "TB")), ("NFC", ("ARI", "LA", "SEA", "SF")),
]
TEAMS = [t for _, teams in DIVISIONS for t in teams]
TEAM_INDEX = {t: i for i, t in enumerate(TEAMS)}
DIVISION = np.repeat(np.arange(8), 4)
CONFERENCE = DIVISION // 4
CONFERENCE_NAMES = ("AFC", "NFC")
SAME_DIVISION = DIVISION[:, None] == DIVISION[None, :]
SAME_CONFERENCE = CONFERENCE[:, None] == CONFERENCE[None, :]

PLAYOFF_ROUNDS = {
    "WC": PlayoffRound.WILD_CARD, "DIV": PlayoffRound.DIVISIONAL,
    "CON": PlayoffRound.CONF_CHAMPIONSHIP, "SB": PlayoffRound.SUPER_BOWL,
}
MVP_PLACES = [BonusType.MVP, BonusType.MVP_RUNNER_UP, BonusType.MVP_3RD,
              BonusType.MVP_4TH, BonusType.MVP_5TH]
# Games in January count toward December's Player of the Month.
AWARD_MONTHS = {9: "September", 10: "October", 11: "November", 12: "December", 1: "December"}

COMPONENTS = ("stats", "wins", "weekly_monthly_awards", "season_awards", "playoffs")


@dataclass
class SeasonInputs:
    """
    Everything known about a season at one moment.

    games: one row per game: week, game_type, month, prime_time, neutral,
        home_team, away_team, line (home team's expected margin, NaN if none),
        played, home_score, away_score, home_qb, away_qb (player ids of the
        starters, or the listed starters for unplayed games).
    lines: this and last season's betting lines: age (weeks), home_team,
        away_team, neutral, line.
    stat_points: player id -> points from stat lines in games already played.
    game_points: (player id, week) -> points from that game's stat line.
    starts: player id -> (weighted starts, weighted points) behind his rate.
    projected: (team, week) -> (player id, points): who the fantasy sites have
        starting an unplayed game, and the points they expect from him.
    title_odds: team -> chance to win the Super Bowl.
    mvp_odds, roy_odds: player id -> chance to win, QBs only. Whatever is left
        belongs to other positions. None where there is no market.
    """
    games: pd.DataFrame
    lines: pd.DataFrame
    stat_points: Dict[str, float]
    game_points: Dict[Tuple[str, int], float]
    starts: Dict[str, Tuple[float, float]]
    rookies: Set[str] = field(default_factory=set)
    announced: Set[Tuple[str, str, str]] = field(default_factory=set)  # (POW|POM, period, conf)
    mvp_decided: bool = False
    roy_decided: bool = False
    projected: Dict[Tuple[str, int], Tuple[str, float]] = field(default_factory=dict)
    title_odds: Optional[Dict[str, float]] = None
    mvp_odds: Optional[Dict[str, float]] = None
    roy_odds: Optional[Dict[str, float]] = None


@dataclass
class SimulationResult:
    players: Dict[str, int]                 # player id -> column
    components: Dict[str, np.ndarray]       # name -> [run, player] points

    def points(self, player_id: str) -> np.ndarray:
        column = self.players[player_id]
        return sum(part[:, column] for part in self.components.values())

    def mean_components(self, player_id: str) -> Dict[str, float]:
        column = self.players[player_id]
        return {name: float(part[:, column].mean()) for name, part in self.components.items()}


def fit_ratings(lines: pd.DataFrame) -> Tuple[np.ndarray, float]:
    """Team ratings and home edge that best explain the betting lines, newest first."""
    n = len(lines)
    if n == 0:
        return np.zeros(len(TEAMS)), 1.3
    x = np.zeros((n, len(TEAMS) + 1))
    row = np.arange(n)
    x[row, lines["home_team"].map(TEAM_INDEX)] = 1
    x[row, lines["away_team"].map(TEAM_INDEX)] = -1
    x[:, -1] = ~lines["neutral"].to_numpy(dtype=bool)
    weight = RATING_DECAY ** lines["age"].to_numpy(dtype=float)
    ridge = np.diag([RATING_RIDGE] * len(TEAMS) + [1e-6])
    fit = np.linalg.solve((x * weight[:, None]).T @ x + ridge,
                          (x * weight[:, None]).T @ lines["line"].to_numpy(dtype=float))
    return fit[:-1], float(fit[-1])


def _choose(utility: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """
    Per run, the winning column of [run, candidate] utilities, or -1 when the
    award goes to someone else (utility 0). -inf marks ineligible candidates.
    """
    noisy = utility + rng.gumbel(size=utility.shape)
    winner = noisy.argmax(axis=1)
    beaten = rng.gumbel(size=len(utility)) >= noisy[np.arange(len(utility)), winner]
    return np.where(beaten, -1, winner)


def _match_odds(utility: np.ndarray, target: np.ndarray) -> np.ndarray:
    """
    What to add to each candidate's utility so that his chance to be chosen,
    averaged over the runs, equals `target`. The rest goes to "someone else".
    """
    target = np.maximum(target, 1e-6)
    target = target * min(1.0, 0.999 / target.sum())
    shift = np.zeros(len(target))
    for _ in range(200):
        total = np.column_stack([utility + shift, np.zeros(len(utility))])
        chance = np.exp(total - total.max(axis=1, keepdims=True))
        chance = (chance / chance.sum(axis=1, keepdims=True)).mean(axis=0)
        # Both sides of the ratio: the candidates and the "someone else" option.
        step = np.log(target / chance[:-1]) - np.log((1 - target.sum()) / chance[-1])
        shift += step
        if np.abs(step).max() < 1e-4:
            break
    return shift


class _Season:
    def __init__(self, inputs: SeasonInputs, players: List[str], runs: int, rng: np.random.Generator):
        self.inp, self.runs, self.rng = inputs, runs, rng
        self.run = np.arange(runs)
        games = inputs.games

        listed = set(games["home_qb"].dropna()) | set(games["away_qb"].dropna())
        projected = {qb for qb, _ in inputs.projected.values()}
        ids = sorted(listed | projected | set(players) | set(inputs.stat_points))
        self.players = {p: i for i, p in enumerate(ids)}
        self.unknown = len(ids)              # column for a team with no known starter
        self.size = len(ids) + 1

        self.components = {c: np.zeros((runs, self.size)) for c in COMPONENTS}
        for player, points in inputs.stat_points.items():
            self.components["stats"][:, self.players[player]] = points
        self.regular_points = self.components["stats"].copy()   # what MVP voters see
        self.win_count = np.zeros((runs, self.size))
        self.team_wins = np.zeros((runs, 32))
        self.beat = np.zeros((runs, 32, 32), dtype=np.float32)
        self.meetings = np.zeros((32, 32))

        self.rate = self._scoring_rates()
        self.starter = self._starters()

        self.ratings, self.home_edge = fit_ratings(inputs.lines)
        unplayed = games[~games["played"]]
        self.drift = rng.normal(0, np.sqrt(RATING_VAR_START), (runs, 32))
        # Week the drift has reached. Between rounds nothing unplayed is scheduled yet.
        self.drift_week = int(unplayed["week"].min()) if len(unplayed) else int(games["week"].max()) + 1
        self.playoff_edge = np.zeros(32)     # set by matching the Super Bowl odds

    # --- Setup ---------------------------------------------------------------

    def _scoring_rates(self) -> np.ndarray:
        """[run, player] points per start, wins aside. Each run draws its own."""
        mean = np.full(self.size, PRIOR_POINTS)
        weight = np.full(self.size, PRIOR_STARTS)
        for player, column in self.players.items():
            starts, points = self.inp.starts.get(player, (0.0, 0.0))
            weight[column] = PRIOR_STARTS + starts
            mean[column] = (PRIOR_STARTS * PRIOR_POINTS + points) / weight[column]
        return self.rng.normal(mean, RATE_SD / np.sqrt(weight), (self.runs, self.size))

    def _starters(self) -> np.ndarray:
        """
        Player column of each team's starter: whoever started its last game or,
        before the season, the starter listed for its first one.
        """
        starter = {}
        for g in self.inp.games.sort_values("week").itertuples():
            for team, qb in ((g.home_team, g.home_qb), (g.away_team, g.away_qb)):
                if isinstance(qb, str) and (g.played or team not in starter):
                    starter[team] = qb
        return np.array([self.players.get(starter.get(team), self.unknown) for team in TEAMS])

    # --- Games ---------------------------------------------------------------

    def _margin(self, home: np.ndarray, away: np.ndarray, week: int, line: float, neutral: bool, edge=0.0):
        """
        (expected, actual) home margin in each run. Ties are played off. `edge`
        is added to the home team's rating advantage; a betting line needs none.
        """
        if np.isnan(line):
            if week > self.drift_week:
                step = np.sqrt(RATING_VAR_PER_WEEK * (week - self.drift_week))
                self.drift += self.rng.normal(0, step, self.drift.shape)
                self.drift_week = week
            strength = self.ratings + self.drift
            expected = strength[self.run, home] - strength[self.run, away] + (0 if neutral else self.home_edge) + edge
        else:
            expected = np.full(self.runs, line)
        return expected, expected + self.rng.normal(0, MARGIN_SD, self.runs)

    def _start(self, team: int, week: int, over_expected: np.ndarray) -> Tuple[int, np.ndarray]:
        """The player column starting for `team` and his points in each run."""
        projection = self.inp.projected.get((TEAMS[team], week))
        if projection:
            player, mean = projection
            self.starter[team], spread = self.players[player], PROJECTED_START_SD
        else:
            mean, spread = self.rate[:, self.starter[team]], START_SD
        points = mean + POINTS_PER_MARGIN * over_expected + self.rng.normal(0, spread, self.runs)
        return self.starter[team], points

    def play_regular_season(self):
        regular = self.inp.games[self.inp.games["game_type"] == "REG"]
        months = {}   # month -> [points, wins, starts], each [run, player]
        for week, slate in regular.groupby("week"):
            starters = np.full((self.runs, 32), self.unknown)
            points = np.zeros((self.runs, 32))
            won = np.zeros((self.runs, 32), dtype=bool)
            playing = np.zeros(32, dtype=bool)

            for g in slate.itertuples():
                h, a = TEAM_INDEX[g.home_team], TEAM_INDEX[g.away_team]
                playing[[h, a]] = True
                self.meetings[h, a] += 1
                self.meetings[a, h] += 1
                if g.played:
                    margin = np.full(self.runs, float(g.home_score - g.away_score))
                    for i, qb in ((h, g.home_qb), (a, g.away_qb)):
                        if isinstance(qb, str):
                            starters[:, i] = self.players[qb]
                            points[:, i] = self.inp.game_points.get((qb, week), 0.0)
                else:
                    home, away = np.full(self.runs, h), np.full(self.runs, a)
                    expected, margin = self._margin(home, away, week, g.line, g.neutral)
                    for i, sign in ((h, 1), (a, -1)):
                        starters[:, i], points[:, i] = self._start(i, int(week), sign * (margin - expected))
                        self.components["stats"][self.run, starters[:, i]] += points[:, i]
                        self.regular_points[self.run, starters[:, i]] += points[:, i]

                won[:, h], won[:, a] = margin > 0, margin < 0
                tie = 0.5 * (margin == 0)
                self.team_wins[:, h] += won[:, h] + tie
                self.team_wins[:, a] += won[:, a] + tie
                self.beat[:, h, a] += won[:, h] + tie
                self.beat[:, a, h] += won[:, a] + tie
                win = ScoringEngine.calculate_weekly_points(
                    WeeklyStat(game_won=True, prime_time_win=bool(g.prime_time)))
                for i in (h, a):
                    self.components["wins"][self.run, starters[:, i]] += win * won[:, i]
                    self.win_count[self.run, starters[:, i]] += won[:, i]
                if any(("POM", g.month, c) not in self.inp.announced for c in CONFERENCE_NAMES):
                    if g.month not in months:
                        months[g.month] = [np.zeros((self.runs, self.size), dtype=np.float32) for _ in range(3)]
                    for i in (h, a):
                        for total, value in zip(months[g.month], (points[:, i], won[:, i], 1)):
                            total[self.run, starters[:, i]] += value

            self._player_of_week(int(week), starters, points, won, playing)
        for month, totals in months.items():
            self._player_of_month(month, *totals)
        self._season_awards()

    # --- Awards --------------------------------------------------------------

    def _pays(self, component: str, winner: np.ndarray, bonus: BonusType):
        """Give `bonus` to the winning player column in each run (-1: nobody here)."""
        hit = winner >= 0
        self.components[component][self.run[hit], winner[hit]] += ScoringEngine.get_bonus_points(bonus)

    def _player_of_week(self, week, starters, points, won, playing):
        constant, per_ten, for_win = POW_WEIGHTS
        for c, conference in enumerate(CONFERENCE_NAMES):
            if ("POW", str(week), conference) in self.inp.announced:
                continue
            teams = np.flatnonzero((CONFERENCE == c) & playing)
            if not len(teams):
                continue
            utility = constant + per_ten * (points[:, teams] - 30) / 10 + for_win * won[:, teams]
            pick = _choose(utility, self.rng)
            winner = np.where(pick < 0, -1, starters[self.run, teams[pick]])
            winner = np.where(winner == self.unknown, -1, winner)
            self._pays("weekly_monthly_awards", winner, BonusType.CONF_POW)

    def _player_conference(self) -> np.ndarray:
        """Conference each player's column belongs to, from the teams they start for."""
        conference = np.full(self.size, -1)
        for (team, _), (qb, _) in self.inp.projected.items():
            conference[self.players[qb]] = CONFERENCE[TEAM_INDEX[team]]
        for g in self.inp.games.itertuples():
            for team, qb in ((g.home_team, g.home_qb), (g.away_team, g.away_qb)):
                if isinstance(qb, str):
                    conference[self.players[qb]] = CONFERENCE[TEAM_INDEX[team]]
        return conference

    def _player_of_month(self, month, points, wins, starts):
        constant, per_25, per_win = POM_WEIGHTS
        conferences = self._player_conference()
        for c, conference in enumerate(CONFERENCE_NAMES):
            if ("POM", month, conference) in self.inp.announced:
                continue
            columns = np.flatnonzero(conferences == c)
            if not len(columns):
                continue
            utility = constant + per_25 * (points[:, columns] - 100) / 25 + per_win * (wins[:, columns] - 3)
            utility[starts[:, columns] < POM_MIN_STARTS] = -np.inf
            pick = _choose(utility, self.rng)
            self._pays("weekly_monthly_awards", np.where(pick < 0, -1, columns[pick]), BonusType.CONF_POM)

    def _chances(self, odds: Dict[str, float]) -> np.ndarray:
        """[player] chance to win; 0 for anyone without odds."""
        chance = np.zeros(self.size)
        for player, value in odds.items():
            if player in self.players:
                chance[self.players[player]] = value
        return chance

    def _season_awards(self):
        if not self.inp.mvp_decided:
            constant, per_50, per_win = MVP_WEIGHTS
            utility = constant + per_50 * (self.regular_points - 300) / 50 + per_win * (self.win_count - 10)
            utility[:, self.unknown] = -np.inf
            contenders = np.ones(self.size, dtype=bool)
            if self.inp.mvp_odds is not None:
                chance = self._chances(self.inp.mvp_odds)
                contenders = chance > 0
                utility[:, contenders] += _match_odds(utility[:, contenders], chance[contenders])
            for place in MVP_PLACES:
                # A QB with no odds can't win it, but he can still get votes.
                first = place == BonusType.MVP
                winner = _choose(np.where(contenders, utility, -np.inf) if first else utility, self.rng)
                self._pays("season_awards", winner, place)
                hit = winner >= 0
                utility[self.run[hit], winner[hit]] = -np.inf
        rookies = np.array([self.players[p] for p in self.inp.rookies if p in self.players], dtype=int)
        if not self.inp.roy_decided and len(rookies):
            constant, per_100 = ROY_WEIGHTS
            utility = constant + per_100 * self.regular_points[:, rookies] / 100
            if self.inp.roy_odds is not None:
                utility += _match_odds(utility, self._chances(self.inp.roy_odds)[rookies])
            pick = _choose(utility, self.rng)
            self._pays("season_awards", np.where(pick < 0, -1, rookies[pick]), BonusType.ROOKIE_OF_YEAR)

    # --- Playoffs ------------------------------------------------------------

    def _seeds(self) -> np.ndarray:
        """
        [run, conference, seed] team indexes. Ties break on head-to-head, then
        division record, then conference record, then a coin flip; the NFL's
        later tiebreakers (common games, strength of victory) are left out.
        """
        wins = self.team_wins
        tied = wins[:, :, None] == wins[:, None, :]
        division_wins = (self.beat * SAME_DIVISION).sum(2)
        conference_wins = (self.beat * SAME_CONFERENCE).sum(2)

        def head_to_head(group):
            against = tied & group
            played = (against * self.meetings).sum(2)
            return np.divide((against * self.beat).sum(2), played, out=np.full(wins.shape, 0.5), where=played > 0)

        coin = self.rng.random(wins.shape)
        in_division = (wins * 1e8 + head_to_head(SAME_DIVISION) * 1e6 + division_wins * 1e3
                       + conference_wins * 10 + coin)
        champions = np.zeros(wins.shape, dtype=bool)
        for d in range(8):
            teams = np.arange(d * 4, d * 4 + 4)
            champions[self.run, teams[in_division[:, teams].argmax(1)]] = True

        # Across divisions head-to-head only settles two-team ties.
        same_kind = champions[:, :, None] == champions[:, None, :]
        pair = (tied & SAME_CONFERENCE & same_kind).sum(2) == 2
        h2h = np.where(pair, head_to_head(SAME_CONFERENCE & same_kind), 0.5)
        overall = champions * 1e10 + wins * 1e8 + h2h * 1e6 + conference_wins * 1e3 + coin

        seeds = np.zeros((self.runs, 2, 7), dtype=int)
        for c in range(2):
            teams = np.flatnonzero(CONFERENCE == c)
            order = np.argsort(-overall[:, teams], axis=1)
            seeds[:, c] = teams[order[:, :7]]
            seeds[:, c] = self._actual_seeds(c, teams[order[0]], seeds[:, c])
        return seeds

    def _actual_seeds(self, conference: int, ranked: np.ndarray, simulated: np.ndarray) -> np.ndarray:
        """Once the wild card games are on the schedule, use the real bracket."""
        games = self.inp.games[self.inp.games["game_type"] == "WC"]
        pairs = {TEAM_INDEX[g.home_team]: TEAM_INDEX[g.away_team] for g in games.itertuples()
                 if CONFERENCE[TEAM_INDEX[g.home_team]] == conference}
        if len(pairs) != 3:
            return simulated
        rank = {team: i for i, team in enumerate(ranked)}
        hosts = sorted(pairs, key=rank.get)
        bye = next(t for t in ranked if t not in pairs and t not in pairs.values())
        return np.tile([bye, *hosts, *(pairs[h] for h in reversed(hosts))], (self.runs, 1))

    def play_playoffs(self):
        games = self.inp.games
        week = int(games.loc[games["game_type"] == "REG", "week"].max())
        # One entry per scheduled playoff game: (type, home, away) -> row.
        scheduled = {(g.game_type, frozenset((TEAM_INDEX[g.home_team], TEAM_INDEX[g.away_team]))): g
                     for g in games[games["game_type"] != "REG"].itertuples()}
        rank = np.empty((self.runs, 32), dtype=int)   # seed of each team
        seeds = self._seeds()
        for c in range(2):
            for s in range(7):
                rank[self.run, seeds[:, c, s]] = s

        if self.inp.title_odds:
            self._match_title_odds(lambda: self._bracket(seeds, rank, week, scheduled, credit=False))
        self._bracket(seeds, rank, week, scheduled)

    def _match_title_odds(self, play: Callable[[], np.ndarray]):
        """
        Adjust each team's playoff strength until it wins the Super Bowl as often
        as the odds say. Every round replays the same random numbers, so only the
        adjustment changes the outcome.
        """
        target = np.zeros(32)
        for team, chance in self.inp.title_odds.items():
            target[TEAM_INDEX[team]] = chance
        listed = target > 0
        log_odds = lambda p: np.log(p / (1 - p))
        floor = 0.5 / self.runs
        state, drift, drift_week = self.rng.bit_generator.state, self.drift.copy(), self.drift_week
        for _ in range(TITLE_ROUNDS):
            won = np.bincount(play(), minlength=32) / self.runs
            self.rng.bit_generator.state = state
            self.drift, self.drift_week = drift.copy(), drift_week
            missing = log_odds(np.clip(target, floor, 1 - floor)) - log_odds(np.clip(won, floor, 1 - floor))
            # A team that never gets in, or already has the title, can't be moved.
            movable = listed & (won > 0) & (won < 1)
            self.playoff_edge[movable] += TITLE_STEP * missing[movable]
            np.clip(self.playoff_edge, -TITLE_MAX_EDGE, TITLE_MAX_EDGE, out=self.playoff_edge)

    def _bracket(self, seeds: np.ndarray, rank: np.ndarray, week: int, scheduled, credit: bool = True) -> np.ndarray:
        """Play every round and return each run's champion."""
        def game(kind, home, away, week):
            return self._playoff_game(kind, home, away, week, scheduled, credit)

        champions = []
        alive = []
        for c in range(2):
            s = seeds[:, c]
            winners = [game("WC", s[:, hi], s[:, lo], week + 1)
                       for hi, lo in ((1, 6), (2, 5), (3, 4))]
            alive.append(np.column_stack([s[:, 0], *winners]))
        for c in range(2):
            order = np.argsort(np.take_along_axis(rank, alive[c], 1), axis=1)
            left = np.take_along_axis(alive[c], order, 1)
            alive[c] = np.column_stack([
                game("DIV", left[:, 0], left[:, 3], week + 2),
                game("DIV", left[:, 1], left[:, 2], week + 2)])
        for c in range(2):
            order = np.argsort(np.take_along_axis(rank, alive[c], 1), axis=1)
            left = np.take_along_axis(alive[c], order, 1)
            champions.append(game("CON", left[:, 0], left[:, 1], week + 3))
        return game("SB", champions[0], champions[1], week + 4)

    def _playoff_game(self, kind: str, home: np.ndarray, away: np.ndarray, week: int, scheduled,
                      credit: bool) -> np.ndarray:
        """Play one bracket slot in every run and return the winners. `credit` scores both starters."""
        game = None
        if (home == home[0]).all() and (away == away[0]).all():
            game = scheduled.get((kind, frozenset((home[0], away[0]))))

        neutral = kind == "SB"
        if game is not None and game.played:
            home_won = np.full(self.runs, (game.home_score > game.away_score) == (TEAM_INDEX[game.home_team] == home[0]))
            by_team = {TEAM_INDEX[game.home_team]: game.home_qb, TEAM_INDEX[game.away_team]: game.away_qb}
            starters = [np.full(self.runs, self.players.get(by_team[t[0]], self.unknown)) for t in (home, away)]
        else:
            line = np.nan
            if game is not None:
                line = game.line if TEAM_INDEX[game.home_team] == home[0] else -game.line
            edge = self.playoff_edge[home] - self.playoff_edge[away]
            _, margin = self._margin(home, away, week, line, neutral, edge)
            home_won = margin > 0
            starters = [self.starter[home], self.starter[away]]

        for qb, won in ((starters[0], home_won), (starters[1], ~home_won)) if credit else ():
            lost = ScoringEngine.get_playoff_points(PLAYOFF_ROUNDS[kind], False)
            title = ScoringEngine.get_playoff_points(PLAYOFF_ROUNDS[kind], kind == "SB")
            self.components["playoffs"][self.run, qb] += np.where(won, title, lost)
        return np.where(home_won, home, away)


def simulate(inputs: SeasonInputs, players: List[str], runs: int = 10_000,
             seed: Optional[int] = 0) -> SimulationResult:
    """
    Simulate the season `runs` times. Points include everything already earned
    from games; add award bonuses already handed out separately.
    """
    season = _Season(inputs, players, runs, np.random.default_rng(seed))
    season.play_regular_season()
    season.play_playoffs()
    return SimulationResult(season.players, season.components)
