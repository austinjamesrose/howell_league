from sqlalchemy import Column, Integer, String, Float, Boolean, ForeignKey, Enum, UniqueConstraint, DateTime, JSON
from sqlalchemy.orm import relationship
from app.database.config import Base
import enum

class Squad(Base):
    __tablename__ = "squads"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    owner = Column(String, nullable=False)
    season = Column(Integer, nullable=False)

    quarterbacks = relationship("Quarterback", back_populates="squad")

class Quarterback(Base):
    __tablename__ = "quarterbacks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    nfl_team = Column(String, nullable=False)
    squad_id = Column(Integer, ForeignKey("squads.id"), nullable=True)
    season = Column(Integer, nullable=False)

    squad = relationship("Squad", back_populates="quarterbacks")
    weekly_stats = relationship("WeeklyStat", back_populates="quarterback")
    season_bonuses = relationship("SeasonBonus", back_populates="quarterback")
    playoff_appearances = relationship("PlayoffAppearance", back_populates="quarterback")

class WeeklyStat(Base):
    __tablename__ = "weekly_stats"

    id = Column(Integer, primary_key=True, index=True)
    qb_id = Column(Integer, ForeignKey("quarterbacks.id"), nullable=False)
    week = Column(Integer, nullable=False)
    season = Column(Integer, nullable=False)
    passing_yards = Column(Integer, default=0)
    rushing_yards = Column(Integer, default=0)
    passing_tds = Column(Integer, default=0)
    rushing_tds = Column(Integer, default=0)
    receiving_tds = Column(Integer, default=0)
    interceptions = Column(Integer, default=0)
    fumbles = Column(Integer, default=0)
    game_won = Column(Boolean, default=False)
    prime_time_win = Column(Boolean, default=False)
    points = Column(Float, default=0.0)

    quarterback = relationship("Quarterback", back_populates="weekly_stats")

class BonusType(str, enum.Enum):
    MVP = "MVP"
    MVP_RUNNER_UP = "MVP_RUNNER_UP"
    MVP_3RD = "MVP_3RD"
    MVP_4TH = "MVP_4TH"
    MVP_5TH = "MVP_5TH"
    ROOKIE_OF_YEAR = "ROOKIE_OF_YEAR"
    CONF_POW = "CONF_POW"
    CONF_POM = "CONF_POM"

class SeasonBonus(Base):
    __tablename__ = "season_bonuses"

    id = Column(Integer, primary_key=True, index=True)
    qb_id = Column(Integer, ForeignKey("quarterbacks.id"), nullable=False)
    season = Column(Integer, nullable=False)
    bonus_type = Column(Enum(BonusType), nullable=False)
    points = Column(Float, nullable=False)

    quarterback = relationship("Quarterback", back_populates="season_bonuses")

class AwardWinner(Base):
    """
    One AFC/NFC Offensive Player of the Week or Month won by a rostered QB.

    This is the record of which week or month each CONF_POW/CONF_POM bonus is
    for, which season_bonuses can't say. The award sync uses it so the same
    award is never counted twice, whether it was entered by hand (the seeded
    lists) or found on NFL.com.
    """
    __tablename__ = "award_winners"
    __table_args__ = (
        UniqueConstraint("season", "award", "period", "qb_name", name="uq_award_winner"),
    )

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, nullable=False, index=True)
    award = Column(String, nullable=False)       # "CONF_POW" or "CONF_POM"
    period = Column(String, nullable=False)      # week number ("14") or month ("November")
    qb_name = Column(String, nullable=False)     # rostered QB's name, as on the roster
    conference = Column(String, nullable=True)   # "AFC" / "NFC"
    source = Column(String, nullable=False)      # "manual" or the NFL.com article URL

class AwardAnnouncement(Base):
    """
    An AFC/NFC Offensive Player of the Week or Month the NFL has announced,
    whoever won it. award_winners holds only rostered QBs, so on its own it
    can't tell "not announced yet" from "a running back won".
    """
    __tablename__ = "award_announcements"
    __table_args__ = (
        UniqueConstraint("season", "award", "period", "conference", name="uq_award_announcement"),
    )

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, nullable=False, index=True)
    award = Column(String, nullable=False)       # "CONF_POW" or "CONF_POM"
    period = Column(String, nullable=False)      # week number ("14") or month ("November")
    conference = Column(String, nullable=False)  # "AFC" / "NFC"
    player_name = Column(String, nullable=False)

class PlayoffRound(str, enum.Enum):
    WILD_CARD = "WILD_CARD"
    DIVISIONAL = "DIVISIONAL"
    CONF_CHAMPIONSHIP = "CONF_CHAMPIONSHIP"
    SUPER_BOWL = "SUPER_BOWL"

class PlayoffAppearance(Base):
    __tablename__ = "playoff_appearances"

    id = Column(Integer, primary_key=True, index=True)
    qb_id = Column(Integer, ForeignKey("quarterbacks.id"), nullable=False)
    season = Column(Integer, nullable=False)
    round = Column(Enum(PlayoffRound), nullable=False)
    won_super_bowl = Column(Boolean, default=False)
    points = Column(Float, nullable=False)

    quarterback = relationship("Quarterback", back_populates="playoff_appearances")

class DraftPick(Base):
    """
    One pick in a league draft. Squads are rebuilt each season, so the pick
    records the team by name; QBs are matched to their Quarterback rows (one
    per season) by name.
    """
    __tablename__ = "draft_picks"
    __table_args__ = (UniqueConstraint("season", "pick", name="uq_draft_pick_season_pick"),)

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, nullable=False, index=True)  # draft year
    pick = Column(Integer, nullable=False)  # overall pick number in that draft
    round = Column(String, nullable=False)
    team = Column(String, nullable=False)
    qb_name = Column(String, nullable=False)
    note = Column(String, nullable=True)

class ProjectionSnapshot(Base):
    """
    Projected end-of-season totals and standings as they stood after one NFL
    week. Each week keeps its latest run, so the season's projections can be
    followed week by week. `data` is built by app/services/projections.py.
    """
    __tablename__ = "projection_snapshots"
    __table_args__ = (UniqueConstraint("season", "week", name="uq_projection_season_week"),)

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, nullable=False, index=True)
    week = Column(Integer, nullable=False)  # last completed week; 0 before the season, 19-22 playoffs
    generated_at = Column(DateTime(timezone=True), nullable=False)
    data = Column(JSON, nullable=False)
