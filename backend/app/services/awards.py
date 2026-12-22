"""
Player of the Week / Month awards (CONF_POW = 10 pts, CONF_POM = 20 pts).

award_winners records each award with its week or month. season_bonuses
holds the points. Two ways in:

- seed_manual(): the hand-entered lists in app/data/awards.py. Used by the
  admin "Seed POW/POM Awards" button, which also rebuilds the season's
  POW/POM points from award_winners.
- sync_from_nfl(): reads NFL.com for new winners (rostered QBs only), records
  any it hasn't seen, then tops up season_bonuses so each QB has at least one
  bonus per recorded award. It never deletes points, so a bonus added by hand
  on the admin page isn't lost, and an award already counted is never counted
  again.

If NFL.com is late, down or changes its pages, the sync records nothing new,
reports the problem, and leaves the points as they are.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import date
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.data.awards import PLAYERS_OF_MONTH, PLAYERS_OF_WEEK
from app.models.models import AwardAnnouncement, AwardWinner, BonusType, Quarterback, SeasonBonus
from app.services import nfl_awards_source as source
from app.services.scoring import ScoringEngine

log = logging.getLogger(__name__)

AWARD_TYPES = {"POW": BonusType.CONF_POW, "POM": BonusType.CONF_POM}


class AwardsService:

    @staticmethod
    def _roster_by_normalized_name(db: Session, season: int) -> Dict[str, Quarterback]:
        qbs = db.query(Quarterback).filter(Quarterback.season == season).all()
        return {source.normalize_name(qb.name): qb for qb in qbs}

    @staticmethod
    def _recorded_keys(db: Session, season: int) -> set:
        return {
            (w.award, w.period, w.qb_name)
            for w in db.query(AwardWinner).filter(AwardWinner.season == season).all()
        }

    @staticmethod
    def seed_manual(db: Session, season: int, commit: bool = True) -> Dict:
        """Record the hand-entered lists for the season. Safe to repeat."""
        roster = AwardsService._roster_by_normalized_name(db, season)
        recorded = AwardsService._recorded_keys(db, season)
        entries = [(BonusType.CONF_POW, str(w), n, c) for w, n, c in PLAYERS_OF_WEEK.get(season, [])]
        entries += [(BonusType.CONF_POM, m, n, c) for m, n, c in PLAYERS_OF_MONTH.get(season, [])]

        added, missing = 0, []
        for award, period, name, conference in entries:
            qb = roster.get(source.normalize_name(name))
            if not qb:
                missing.append(name)
                continue
            key = (award.value, period, qb.name)
            if key in recorded:
                continue
            db.add(AwardWinner(season=season, award=award.value, period=period,
                               qb_name=qb.name, conference=conference, source="manual"))
            recorded.add(key)
            added += 1
        if commit:
            db.commit()
        else:
            db.flush()
        return {"recorded": added, "not_on_roster": missing}

    @staticmethod
    def _record_announcements(db: Session, season: int, announcements) -> None:
        """Remember which awards are out, including those no rostered QB won."""
        known = {
            (a.award, a.period, a.conference)
            for a in db.query(AwardAnnouncement).filter(AwardAnnouncement.season == season)
        }
        for a in announcements:
            key = (AWARD_TYPES[a.award].value, a.period, a.conference)
            if key in known:
                continue
            known.add(key)
            db.add(AwardAnnouncement(season=season, award=key[0], period=a.period,
                                     conference=a.conference, player_name=a.player_name))

    @staticmethod
    def _desired_counts(db: Session, season: int, roster: Dict[str, Quarterback]) -> Counter:
        """(qb_id, BonusType) -> number of recorded awards."""
        by_name = {qb.name: qb for qb in roster.values()}
        counts: Counter = Counter()
        for w in db.query(AwardWinner).filter(AwardWinner.season == season).all():
            qb = by_name.get(w.qb_name)
            if qb:
                counts[(qb.id, BonusType(w.award))] += 1
        return counts

    @staticmethod
    def rebuild_bonuses(db: Session, season: int) -> Dict:
        """Replace the season's POW/POM points with exactly what award_winners records."""
        roster = AwardsService._roster_by_normalized_name(db, season)
        db.query(SeasonBonus).filter(
            SeasonBonus.season == season,
            SeasonBonus.bonus_type.in_([BonusType.CONF_POW, BonusType.CONF_POM]),
        ).delete(synchronize_session=False)
        added = AwardsService._add_bonuses(db, season, AwardsService._desired_counts(db, season, roster), Counter())
        db.commit()
        return added

    @staticmethod
    def top_up_bonuses(db: Session, season: int) -> Dict:
        """Add points for recorded awards that don't have them yet. Never removes any."""
        roster = AwardsService._roster_by_normalized_name(db, season)
        existing: Counter = Counter(
            (b.qb_id, b.bonus_type)
            for b in db.query(SeasonBonus).filter(
                SeasonBonus.season == season,
                SeasonBonus.bonus_type.in_([BonusType.CONF_POW, BonusType.CONF_POM]),
            ).all()
        )
        added = AwardsService._add_bonuses(db, season, AwardsService._desired_counts(db, season, roster), existing)
        db.commit()
        return added

    @staticmethod
    def _add_bonuses(db: Session, season: int, desired: Counter, existing: Counter) -> Dict:
        summary = {"pow_awards": 0, "pom_awards": 0, "points": 0.0, "points_by_qb": {}}
        names = {qb.id: qb.name for qb in db.query(Quarterback).filter(Quarterback.season == season)}
        for (qb_id, bonus_type), want in desired.items():
            for _ in range(max(0, want - existing[(qb_id, bonus_type)])):
                points = ScoringEngine.get_bonus_points(bonus_type)
                db.add(SeasonBonus(qb_id=qb_id, season=season, bonus_type=bonus_type, points=points))
                summary["pow_awards" if bonus_type == BonusType.CONF_POW else "pom_awards"] += 1
                summary["points"] += points
                name = names.get(qb_id, str(qb_id))
                summary["points_by_qb"][name] = summary["points_by_qb"].get(name, 0) + points
        return summary

    @staticmethod
    def sync_from_nfl(
        db: Session,
        season: int,
        today: Optional[date] = None,
        full: bool = False,
        dry_run: bool = False,
        fetch: source.Fetcher = source.http_get,
    ) -> Dict:
        """
        Record new QB winners from NFL.com and add their points.

        full=True reads every month of the season instead of only the current
        and previous month. dry_run=True reports what would be recorded and
        changes nothing.
        """
        today = today or date.today()
        roster = AwardsService._roster_by_normalized_name(db, season)

        # Make sure the hand-entered awards are recorded first, so an award
        # that was seeded by hand is recognised when NFL.com reports it too.
        # (In a dry run they're only flushed and rolled back at the end.)
        manual = AwardsService.seed_manual(db, season, commit=not dry_run)
        recorded = AwardsService._recorded_keys(db, season)

        announcements, problems = source.fetch_announcements(season, today, full=full, fetch=fetch)
        AwardsService._record_announcements(db, season, announcements)
        found: List[Dict] = []
        new: List[Dict] = []
        unrostered: List[str] = []
        for a in source.iter_qb_winners(announcements):
            qb = roster.get(source.normalize_name(a.player_name))
            label = f"{a.conference} {a.award} {a.period}: {a.player_name}"
            if not qb:
                unrostered.append(label)
                continue
            award = AWARD_TYPES[a.award].value
            key = (award, a.period, qb.name)
            item = {"award": award, "period": a.period, "qb": qb.name,
                    "conference": a.conference, "source": a.source_url}
            found.append(item)
            if key in recorded:
                continue
            recorded.add(key)
            new.append(item)
            if not dry_run:
                db.add(AwardWinner(season=season, award=award, period=a.period, qb_name=qb.name,
                                   conference=a.conference, source=a.source_url))

        for p in problems:
            log.warning("award sync: %s", p)

        if dry_run:
            db.rollback()
            points = {"pow_awards": 0, "pom_awards": 0, "points": 0.0, "points_by_qb": {}}
        else:
            db.commit()
            points = AwardsService.top_up_bonuses(db, season)

        return {
            "dry_run": dry_run,
            "articles_read": len({a.source_url for a in announcements}),
            "qb_winners_found": found,
            "new_awards": new,
            "winners_not_on_a_roster": unrostered,
            "manual_awards_recorded": manual["recorded"],
            "points_added": points,
            "problems": problems,
        }
