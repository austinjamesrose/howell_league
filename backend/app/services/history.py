"""
League history: seeds seasons from before the app existed and values every
draft pick by the points its QB went on to score.
"""
from collections import defaultdict
from typing import Dict, List

from sqlalchemy.orm import Session

from app.data.history import DRAFTS, HISTORICAL_AWARDS, HISTORICAL_ROSTERS, OWNERS
from app.models.models import BonusType, DraftPick, Quarterback, SeasonBonus, Squad
from app.services.nfl_stats import NFLStatsService
from app.services.scoring import ScoringEngine
from app.services.standings import StandingsService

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
    def get_draft_board(db: Session) -> List[Dict]:
        """
        Every draft, newest first, with each pick valued two ways:
        - lifetime_points: everything the QB has scored on any league roster.
        - points_for_team: what he scored for the team that drafted him, over
          his unbroken stint there starting with the draft season.
        """
        # name -> {season: (team, points)}
        history: Dict[str, Dict[int, tuple]] = defaultdict(dict)
        for qb in db.query(Quarterback).all():
            team = qb.squad.name if qb.squad else None
            history[qb.name][qb.season] = (team, StandingsService.get_qb_total_points(qb))

        picks = db.query(DraftPick).order_by(DraftPick.season.desc(), DraftPick.pick).all()
        redrafted = defaultdict(list)
        for p in picks:
            redrafted[p.qb_name].append(p.season)

        drafts: Dict[int, List[Dict]] = defaultdict(list)
        for p in picks:
            seasons = history.get(p.qb_name, {})
            lifetime = sum(points for _team, points in seasons.values())

            # The stint ends when he leaves the team or gets drafted again.
            next_draft = min((s for s in redrafted[p.qb_name] if s > p.season), default=None)
            for_team, stint = 0.0, 0
            season = p.season
            while season in seasons and seasons[season][0] == p.team and season != next_draft:
                for_team += seasons[season][1]
                stint += 1
                season += 1

            drafts[p.season].append({
                "pick": p.pick,
                "round": p.round,
                "team": p.team,
                "qb_name": p.qb_name,
                "note": p.note,
                "lifetime_points": round(lifetime, 2),
                "points_for_team": round(for_team, 2),
                "seasons_with_team": stint,
            })

        return [{"season": s, "picks": drafts[s]} for s in sorted(drafts, reverse=True)]
