"""
League history: seeds seasons from before the app existed and values every
draft pick by the points its QB went on to score.
"""
from collections import Counter, defaultdict
from datetime import date
from statistics import median
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.data.history import DRAFTS, HISTORICAL_AWARDS, HISTORICAL_ROSTERS, OWNERS
from app.models.models import BonusType, DraftPick, Quarterback, SeasonBonus, Squad
from app.services.nfl_stats import NFLStatsService
from app.services.scoring import ScoringEngine
from app.services.standings import StandingsService

STARTUP_DRAFT_SEASON = 2021

# Only each team's top 5 QBs count toward the standings.
STARTERS_PER_TEAM = 5

# Month and day by which a season's Super Bowl has been played.
SEASON_COMPLETE_MONTH_DAY = (2, 15)

# Surplus starter points per season over the slot expectation -> grade.
GRADE_SCALE = [
    (100, "A+"),
    (50, "A"),
    (15, "B"),
    (-15, "C"),
    (-50, "D"),
    (float("-inf"), "F"),
]

MVP_PLACES = {
    1: BonusType.MVP,
    2: BonusType.MVP_RUNNER_UP,
    3: BonusType.MVP_3RD,
    4: BonusType.MVP_4TH,
    5: BonusType.MVP_5TH,
}


class HistoryService:

    @staticmethod
    def seed_history(db: Session) -> Dict:
        """
        Load historical seasons, their stats and awards, and every draft pick.

        Safe to run repeatedly:
        - Rosters are created only for seasons that have no squads yet.
        - Stat, win and playoff syncs skip or update rows they already wrote.
        - Awards and draft picks are cleared and rewritten from app.data.history.
        Seasons not in HISTORICAL_ROSTERS (2025 on) are never touched, except
        that the draft board is rewritten in full.
        """
        summary = {"seasons": {}, "draft_picks": 0}

        for season, teams in HISTORICAL_ROSTERS.items():
            created = HistoryService._seed_rosters(db, season, teams)
            stats = NFLStatsService.sync_qb_season_stats(db, season)
            wins = NFLStatsService.sync_qb_wins(db, season)
            playoffs = NFLStatsService.sync_playoff_appearances(db, season)
            awards = HistoryService._seed_awards(db, season, HISTORICAL_AWARDS.get(season, {}))
            summary["seasons"][season] = {
                "rosters_created": created,
                "stats": stats,
                "wins": wins,
                "playoffs": playoffs,
                "awards": awards,
            }

        db.query(DraftPick).delete(synchronize_session=False)
        for season, picks in DRAFTS.items():
            for number, (round_name, team, qb_name, note) in enumerate(picks, start=1):
                db.add(DraftPick(season=season, pick=number, round=round_name,
                                 team=team, qb_name=qb_name, note=note))
                summary["draft_picks"] += 1
        db.commit()

        return summary

    @staticmethod
    def _seed_rosters(db: Session, season: int, teams: Dict[str, List[str]]) -> bool:
        if db.query(Squad).filter(Squad.season == season).count() > 0:
            return False
        for team, qb_names in teams.items():
            squad = Squad(name=team, owner=OWNERS[team], season=season)
            db.add(squad)
            db.flush()
            for name in qb_names:
                # nfl_team is display-only and not tracked for past seasons.
                db.add(Quarterback(name=name, nfl_team="", squad_id=squad.id, season=season))
        db.commit()
        return True

    @staticmethod
    def _seed_awards(db: Session, season: int, awards: Dict) -> Dict:
        """Replace a historical season's award bonuses with the recorded list."""
        qbs = {qb.name: qb for qb in db.query(Quarterback).filter(Quarterback.season == season)}
        db.query(SeasonBonus).filter(SeasonBonus.season == season).delete(synchronize_session=False)

        entries = []
        for name, place in awards.get("mvp", []):
            entries.append((name, MVP_PLACES[place]))
        for name in awards.get("rookie_of_year", []):
            entries.append((name, BonusType.ROOKIE_OF_YEAR))
        for name, _week in awards.get("player_of_week", []):
            entries.append((name, BonusType.CONF_POW))
        for name, _month in awards.get("player_of_month", []):
            entries.append((name, BonusType.CONF_POM))

        missing = []
        for name, bonus_type in entries:
            qb = qbs.get(name)
            if qb is None:
                missing.append(name)
                continue
            db.add(SeasonBonus(qb_id=qb.id, season=season, bonus_type=bonus_type,
                               points=ScoringEngine.get_bonus_points(bonus_type)))
        if missing:
            db.rollback()
            raise ValueError(f"{season} awards name QBs not on a roster: {sorted(set(missing))}")
        db.commit()
        return {"bonuses": len(entries)}

    @staticmethod
    def season_complete(season: int, today: Optional[date] = None) -> bool:
        """A season is complete once its Super Bowl is played (mid-February)."""
        today = today or date.today()
        return today >= date(season + 1, *SEASON_COMPLETE_MONTH_DAY)

    @staticmethod
    def get_draft_board(db: Session, today: Optional[date] = None) -> List[Dict]:
        """
        Every draft, newest first, with each pick valued and graded.

        Per pick:
        - lifetime_points: everything the QB has scored on any league roster.
        - points_for_team: what he scored for the team that drafted him, over
          his unbroken stint there starting with the draft season.
        - points_above_replacement (PAR): over that stint, how far he finished
          above replacement level each season, floored at zero. Replacement
          level is the score of the last starting slot league-wide (5 per
          team), so PAR rates the QB, not the depth of the team around him.
        - par_per_season: PAR per completed season with the team.
        - expected_par_per_season: the median par_per_season of the other
          graded picks in the same slot bucket.
        - surplus_per_season and grade: par_per_season against that
          expectation. Picks with no completed season are graded INC.
        """
        points: Dict[str, Dict[int, float]] = defaultdict(dict)
        teams_by_qb: Dict[str, Dict[int, str]] = defaultdict(dict)
        season_scores: Dict[int, List[float]] = defaultdict(list)
        for qb in db.query(Quarterback).all():
            total = StandingsService.get_qb_total_points(qb)
            points[qb.name][qb.season] = total
            teams_by_qb[qb.name][qb.season] = qb.squad.name if qb.squad else None
            season_scores[qb.season].append(total)

        squads_per_season = Counter(season for (season,) in db.query(Squad.season).all())
        replacement = {
            season: _replacement_level(scores, squads_per_season[season] * STARTERS_PER_TEAM)
            for season, scores in season_scores.items()
        }

        picks = db.query(DraftPick).order_by(DraftPick.season.desc(), DraftPick.pick).all()
        redrafted = defaultdict(list)
        for p in picks:
            redrafted[p.qb_name].append(p.season)

        rows = []
        for p in picks:
            seasons = teams_by_qb.get(p.qb_name, {})
            qb_points = points.get(p.qb_name, {})

            # The stint ends when he leaves the team or gets drafted again.
            next_draft = min((s for s in redrafted[p.qb_name] if s > p.season), default=None)
            for_team = par = completed_par = 0.0
            stint = completed = 0
            season = p.season
            while seasons.get(season) == p.team and season != next_draft:
                above = max(0.0, qb_points[season] - replacement[season])
                for_team += qb_points[season]
                par += above
                stint += 1
                if HistoryService.season_complete(season, today):
                    completed_par += above
                    completed += 1
                season += 1

            rows.append({
                "season": p.season,
                "pick": p.pick,
                "round": p.round,
                "team": p.team,
                "qb_name": p.qb_name,
                "note": p.note,
                "lifetime_points": round(sum(qb_points.values()), 2),
                "points_for_team": round(for_team, 2),
                "seasons_with_team": stint,
                "points_above_replacement": round(par, 2),
                "completed_seasons": completed,
                "par_per_season": round(completed_par / completed, 2) if completed else None,
            })

        HistoryService._grade(rows)

        drafts: Dict[int, List[Dict]] = defaultdict(list)
        for row in rows:
            drafts[row.pop("season")].append(row)
        return [{"season": s, "picks": drafts[s]} for s in sorted(drafts, reverse=True)]

    @staticmethod
    def _grade(rows: List[Dict]) -> None:
        """Grade each pick against the other picks in its slot bucket."""
        buckets: Dict[str, List[Dict]] = defaultdict(list)
        for row in rows:
            row["slot_bucket"] = _slot_bucket(row["season"], row["pick"], row["round"])
            if row["par_per_season"] is not None:
                buckets[row["slot_bucket"]].append(row)

        for row in rows:
            # Median, not mean: most late picks never clear replacement, and
            # one hit would otherwise drag every typical outcome down a grade.
            peers = [r["par_per_season"] for r in buckets[row["slot_bucket"]] if r is not row]
            expected = median(peers) if peers else None
            row["expected_par_per_season"] = round(expected, 2) if expected is not None else None
            if row["par_per_season"] is None or expected is None:
                row["surplus_per_season"] = None
                row["grade"] = "INC"
                continue
            surplus = row["par_per_season"] - expected
            row["surplus_per_season"] = round(surplus, 2)
            row["grade"] = next(grade for floor, grade in GRADE_SCALE if surplus >= floor)


def _replacement_level(scores: List[float], starting_slots: int) -> float:
    """Score of the last league-wide starting slot; 0 if slots outnumber QBs."""
    ranked = sorted(scores, reverse=True)
    return ranked[starting_slots - 1] if 0 < starting_slots <= len(ranked) else 0.0


def _slot_bucket(season: int, pick: int, round_name: str) -> str:
    """Startup picks group by round; rookie/FA picks by draft position."""
    if season == STARTUP_DRAFT_SEASON:
        return f"startup {round_name}"
    if pick <= 3:
        return "picks 1-3"
    if pick <= 6:
        return "picks 4-6"
    if pick <= 12:
        return "picks 7-12"
    return "picks 13+"
