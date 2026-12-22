"""
Outside forecasts the season projection leans on:

- Weekly QB projections from Sleeper (Rotowire's numbers) and ESPN fantasy.
- DraftKings futures, published by ESPN: Super Bowl, MVP and Offensive Rookie
  of the Year.

None of these endpoints is documented, so any of them can change without
notice. A forecast that can't be read raises ForecastError. One missing fantasy
site is fine, since the other covers for it.

This module only reads and parses. It uses the standard library alone.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

SLEEPER_URL = ("https://api.sleeper.com/projections/nfl/{season}/{week}"
               "?season_type=regular&position%5B%5D=QB")
ESPN_URL = ("https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/{season}"
            "/segments/0/leaguedefaults/3?scoringPeriodId={week}&view=kona_player_info")
FUTURES_URL = ("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
               "/seasons/{season}/futures?limit=100")
TIMEOUT_SECONDS = 30

# ESPN's team ids, as nflverse abbreviations.
ESPN_TEAMS = {
    1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET", 9: "GB", 10: "TEN", 11: "IND",
    12: "KC", 13: "LV", 14: "LA", 15: "MIA", 16: "MIN", 17: "NE", 18: "NO", 19: "NYG", 20: "NYJ", 21: "PHI",
    22: "ARI", 23: "PIT", 24: "LAC", 25: "SF", 26: "SEA", 27: "TB", 28: "WAS", 29: "CAR", 30: "JAX", 33: "BAL",
    34: "HOU",
}
SLEEPER_TEAMS = {"LAR": "LA"}

# Stat names each site uses for the stats the league scores.
SLEEPER_STATS = {"passing_yards": ("pass_yd",), "rushing_yards": ("rush_yd",), "passing_tds": ("pass_td",),
                 "rushing_tds": ("rush_td",), "receiving_tds": ("rec_td",), "interceptions": ("pass_int",),
                 "fumbles": ("fum_lost",)}
ESPN_STATS = {"passing_yards": ("3",), "rushing_yards": ("24",), "passing_tds": ("4",), "rushing_tds": ("25",),
              "receiving_tds": ("43",), "interceptions": ("20",), "fumbles": ("72",)}
ESPN_PROJECTED = 1      # statSourceId: 0 is what happened, 1 is the projection
ESPN_ONE_WEEK = 1       # statSplitTypeId

SUPER_BOWL, MVP, OFFENSIVE_ROOKIE = 1561, 1208, 1211

Fetcher = Callable[[str, Dict[str, str]], object]


class ForecastError(RuntimeError):
    """A forecast is unreachable or no longer looks the way we read it."""


@dataclass
class PlayerForecast:
    """One site's projected stat line for a QB in one week."""
    name: str
    team: str
    stats: Dict[str, float]
    espn_id: Optional[str] = None


@dataclass
class Forecasts:
    """
    weekly: site -> week -> its projected starters.
    super_bowl: team -> chance to win it. mvp, rookie: ESPN player id -> chance.
        None when there is no such market. Players at every position are listed.
    """
    weekly: Dict[str, Dict[int, List[PlayerForecast]]] = field(default_factory=dict)
    super_bowl: Optional[Dict[str, float]] = None
    mvp: Optional[Dict[str, float]] = None
    rookie: Optional[Dict[str, float]] = None


def fetch_json(url: str, headers: Dict[str, str]) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **headers})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def _stat_line(stats: Dict, names: Dict[str, tuple]) -> Dict[str, float]:
    return {ours: sum(float(stats.get(theirs) or 0) for theirs in keys) for ours, keys in names.items()}


def _sleeper(season: int, week: int, fetch: Fetcher) -> List[PlayerForecast]:
    found = []
    for row in fetch(SLEEPER_URL.format(season=season, week=week), {}):
        line = _stat_line(row.get("stats") or {}, SLEEPER_STATS)
        if line["passing_yards"] > 0 and row.get("team"):
            player = row["player"]
            found.append(PlayerForecast(f"{player['first_name']} {player['last_name']}",
                                        SLEEPER_TEAMS.get(row["team"], row["team"]), line))
    return found


def _espn(season: int, week: int, fetch: Fetcher) -> List[PlayerForecast]:
    quarterbacks = {"players": {
        "filterSlotIds": {"value": [0]}, "limit": 150,
        "sortPercOwned": {"sortPriority": 1, "sortAsc": False},
        "filterStatsForCurrentSeasonScoringPeriodId": {"value": [week]}}}
    page = fetch(ESPN_URL.format(season=season, week=week), {"X-Fantasy-Filter": json.dumps(quarterbacks)})
    found = []
    for entry in page["players"]:
        player = entry["player"]
        for stats in player.get("stats", []):
            if (stats["statSourceId"], stats["statSplitTypeId"], stats["seasonId"], stats["scoringPeriodId"]) != (
                    ESPN_PROJECTED, ESPN_ONE_WEEK, season, week):
                continue
            line = _stat_line(stats["stats"], ESPN_STATS)
            if line["passing_yards"] > 0 and player.get("proTeamId") in ESPN_TEAMS:
                found.append(PlayerForecast(player["fullName"], ESPN_TEAMS[player["proTeamId"]], line,
                                            espn_id=str(player["id"])))
    return found


SITES = {"Sleeper": _sleeper, "ESPN": _espn}


def fair_odds(american: Dict[str, str]) -> Dict[str, float]:
    """
    Chances behind American odds. Implied chances add up to more than 1, which
    is the bookmaker's cut. Raising them all to one power takes it out, mostly
    from the longshots, where bookmakers charge the most. A list that adds up to
    less than 1 has candidates missing and is left alone.
    """
    implied = {}
    for who, price in american.items():
        value = float(price)
        implied[who] = 100 / (100 + value) if value > 0 else -value / (100 - value)
    if sum(implied.values()) <= 1 or max(implied.values(), default=0) >= 1:
        return implied
    low, high = 1.0, 50.0
    for _ in range(60):
        power = (low + high) / 2
        if sum(p ** power for p in implied.values()) > 1:
            low = power
        else:
            high = power
    return {who: p ** high for who, p in implied.items()}


def _futures(season: int, fetch: Fetcher) -> Dict[int, Dict[str, float]]:
    """market id -> ESPN team or athlete id -> chance."""
    markets = {}
    for item in fetch(FUTURES_URL.format(season=season), {})["items"]:
        if int(item["id"]) not in (SUPER_BOWL, MVP, OFFENSIVE_ROOKIE) or not item.get("futures"):
            continue
        prices = {}
        for book in item["futures"][0]["books"]:
            link = (book.get("team") or book["athlete"])["$ref"]
            prices[re.search(r"/(?:teams|athletes)/(\d+)", link).group(1)] = book["value"]
        if prices:
            markets[int(item["id"])] = fair_odds(prices)
    return markets


def fetch_forecasts(season: int, weeks: List[int], fetch: Fetcher = fetch_json) -> Forecasts:
    """Projections for each of `weeks` (regular season) and the current futures odds."""
    result = Forecasts()
    if weeks:
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = {site: {week: pool.submit(read, season, week, fetch) for week in weeks}
                    for site, read in SITES.items()}
        for site, by_week in jobs.items():
            try:
                projections = {week: job.result() for week, job in by_week.items()}
                if not projections[min(weeks)]:
                    raise ValueError(f"no quarterbacks projected for week {min(weeks)}")
                result.weekly[site] = projections
            except Exception as error:
                logger.warning("No %s projections: %s", site, error)
        if not result.weekly:
            raise ForecastError("No fantasy site returned weekly projections")
    try:
        markets = _futures(season, fetch)
        if SUPER_BOWL in markets:
            result.super_bowl = {ESPN_TEAMS[int(team)]: chance for team, chance in markets[SUPER_BOWL].items()}
    except Exception as error:
        raise ForecastError(f"Could not read the futures odds: {error}") from error
    result.mvp, result.rookie = markets.get(MVP), markets.get(OFFENSIVE_ROOKIE)
    return result
