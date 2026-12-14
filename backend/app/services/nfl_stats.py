"""
NFL Stats service using nflreadpy to fetch season aggregate QB stats.
"""
import nflreadpy as nfl
from sqlalchemy.orm import Session
from app.models.models import Quarterback, WeeklyStat, PlayoffAppearance, PlayoffRound
from app.services.scoring import ScoringEngine
from typing import Dict
from datetime import datetime

# nflverse abbreviations that differ from the ones this app displays.
NFL_TEAM_ALIASES = {"LA": "LAR"}


class NFLStatsService:
    """
    Service to fetch and sync NFL stats from nflreadpy.
    """

    @staticmethod
    def _get_qb_name_map(db: Session, season: int) -> Dict[str, Quarterback]:
        """
        Load rostered QBs and return a name->QB mapping.

        Args:
            db: Database session
            season: Season year

        Returns:
            Dictionary mapping QB names to Quarterback objects
        """
        rostered_qbs = db.query(Quarterback).filter(Quarterback.season == season).all()
        return {qb.name: qb for qb in rostered_qbs}

    @staticmethod
    def fetch_season_stats(season: int):
        """
        Fetch season aggregate stats for all QBs from NFL data.

        Args:
            season: NFL season year

        Returns:
            DataFrame with QB season totals (pandas)
        """
        # Load player stats with regular season summary
        # summary_level="reg" gives us season totals for regular season
        player_stats = nfl.load_player_stats(seasons=[season], summary_level="reg")

        # Convert from Polars to pandas for compatibility
        return player_stats.to_pandas()

    @staticmethod
    def sync_qb_season_stats(db: Session, season: int) -> Dict:
        """
        Sync season aggregate stats to our database.
        Stores as week=0 to represent season totals.

        Args:
            db: Database session
            season: Season year

        Returns:
            Summary of synced stats
        """
        # Fetch NFL season aggregate data
        season_data = NFLStatsService.fetch_season_stats(season)

        # Filter to only QBs
        season_data = season_data[season_data['position'] == 'QB']

        # Get rostered QB name mapping
        qb_map = NFLStatsService._get_qb_name_map(db, season)

        stats_synced = 0
        stats_updated = 0
        stats_created = 0

        for _, row in season_data.iterrows():
            # Get player name from the stats data
            player_name = row.get('player_name')
            player_display_name = row.get('player_display_name')

            # Try to match by name (try both formats)
            qb = None
            if player_name in qb_map:
                qb = qb_map[player_name]
            elif player_display_name in qb_map:
                qb = qb_map[player_display_name]

            # Only sync if this QB is rostered in our league
            if not qb:
                continue

            # Check if season stat already exists (week=0 represents season total)
            existing_stat = db.query(WeeklyStat).filter(
                WeeklyStat.qb_id == qb.id,
                WeeklyStat.week == 0,
                WeeklyStat.season == season
            ).first()

            # Extract stats from NFL data (season aggregates)
            passing_yards = int(row.get('passing_yards', 0) or 0)
            rushing_yards = int(row.get('rushing_yards', 0) or 0)
            passing_tds = int(row.get('passing_tds', 0) or 0)
            rushing_tds = int(row.get('rushing_tds', 0) or 0)
            # The rules count passing, rushing and receiving TDs (trick plays)
            receiving_tds = int(row.get('receiving_tds', 0) or 0)
            interceptions = int(row.get('passing_interceptions', 0) or 0)
            # Count every lost fumble (sacks, runs and the rare reception)
            fumbles_lost = sum(
                int(row.get(col, 0) or 0)
                for col in ('sack_fumbles_lost', 'rushing_fumbles_lost', 'receiving_fumbles_lost')
            )

            # Games won - will need manual entry or additional lookup
            games_won = 0  # TODO: Implement game results lookup

            if existing_stat:
                # Update existing season stat
                existing_stat.passing_yards = passing_yards
                existing_stat.rushing_yards = rushing_yards
                existing_stat.passing_tds = passing_tds
                existing_stat.rushing_tds = rushing_tds
                existing_stat.receiving_tds = receiving_tds
                existing_stat.interceptions = interceptions
                existing_stat.fumbles = fumbles_lost
                # Note: game_won field is per-game, so we'll use manual entry for wins
                existing_stat.points = ScoringEngine.calculate_weekly_points(existing_stat)
                stats_updated += 1
            else:
                # Create new season stat entry
                new_stat = WeeklyStat(
                    qb_id=qb.id,
                    week=0,  # Week 0 = season aggregate
                    season=season,
                    passing_yards=passing_yards,
                    rushing_yards=rushing_yards,
                    passing_tds=passing_tds,
                    rushing_tds=rushing_tds,
                    receiving_tds=receiving_tds,
                    interceptions=interceptions,
                    fumbles=fumbles_lost,
                    game_won=False  # Will be updated manually for win totals
                )
                new_stat.points = ScoringEngine.calculate_weekly_points(new_stat)
                db.add(new_stat)
                stats_created += 1

            stats_synced += 1

        db.commit()

        return {
            "season": season,
            "total_synced": stats_synced,
            "created": stats_created,
            "updated": stats_updated
        }

    @staticmethod
    def sync_qb_wins(db: Session, season: int) -> Dict:
        """
        Sync QB wins from NFL schedule/game results.
        Only credits wins to the starting QB for each game.

        Awards:
        - 3 points for regular season win
        - 4 points for prime time win (games starting at 5 PM or later)

        Args:
            db: Database session
            season: Season year

        Returns:
            Summary of synced wins
        """
        # Load schedule data for the season
        schedules = nfl.load_schedules(seasons=[season])
        schedules_df = schedules.to_pandas()

        # Filter to completed games only (regular season)
        completed_games = schedules_df[
            (schedules_df['home_score'].notna()) &
            (schedules_df['game_type'] == 'REG')
        ]

        # Get rostered QB name mapping
        qb_map = NFLStatsService._get_qb_name_map(db, season)

        wins_synced = 0
        wins_created = 0
        wins_updated = 0

        for _, game in completed_games.iterrows():
            week = int(game['week'])

            # Determine winner and starting QB
            home_score = game['home_score']
            away_score = game['away_score']

            if home_score > away_score:
                winning_qb_name = game['home_qb_name']
                winning_team = game['home_team']
            elif away_score > home_score:
                winning_qb_name = game['away_qb_name']
                winning_team = game['away_team']
            else:
                # Tie game, no winner
                continue

            # Check if winning QB is on our roster
            if not winning_qb_name or winning_qb_name not in qb_map:
                continue

            qb = qb_map[winning_qb_name]

            # Determine if prime time (games starting at 5 PM or later)
            is_prime_time = False
            if game['gametime']:
                try:
                    hour = int(str(game['gametime']).split(':')[0])
                    is_prime_time = hour >= 17  # 5 PM or later
                except (ValueError, TypeError, AttributeError):
                    pass  # Invalid time format, default to non-prime time

            # Check if we already have a stat for this week
            existing_stat = db.query(WeeklyStat).filter(
                WeeklyStat.qb_id == qb.id,
                WeeklyStat.week == week,
                WeeklyStat.season == season
            ).first()

            if existing_stat:
                # Update existing stat with win
                if not existing_stat.game_won:
                    existing_stat.game_won = True
                    existing_stat.prime_time_win = is_prime_time
                    existing_stat.points = ScoringEngine.calculate_weekly_points(existing_stat)
                    wins_updated += 1
                    wins_synced += 1
            else:
                # Create new stat entry for this win
                new_stat = WeeklyStat(
                    qb_id=qb.id,
                    week=week,
                    season=season,
                    passing_yards=0,
                    rushing_yards=0,
                    passing_tds=0,
                    rushing_tds=0,
                    interceptions=0,
                    fumbles=0,
                    game_won=True,
                    prime_time_win=is_prime_time
                )
                new_stat.points = ScoringEngine.calculate_weekly_points(new_stat)
                db.add(new_stat)
                wins_created += 1
                wins_synced += 1

        db.commit()

        return {
            "season": season,
            "total_wins_synced": wins_synced,
            "created": wins_created,
            "updated": wins_updated,
            "games_checked": len(completed_games)
        }

    @staticmethod
    def sync_nfl_teams(db: Session, season: int) -> Dict:
        """
        Set each rostered QB's NFL team from nflverse's latest weekly NFL
        rosters for the season, so trades and signings show up without
        manual edits.

        QBs missing from the latest week (retired, unsigned) keep their
        current team and are reported.
        """
        weekly = nfl.load_rosters_weekly(seasons=[season]).to_pandas()
        if weekly.empty:
            return {"season": season, "week": None, "updated": [], "not_on_nfl_roster": []}

        latest_week = int(weekly["week"].max())
        latest = weekly[weekly["week"] == latest_week]
        # A name can appear twice (e.g. a QB and a same-named non-QB); prefer the QB row.
        latest = latest.sort_values("position", key=lambda col: col != "QB")
        current_team = {}
        for _, row in latest.iterrows():
            current_team.setdefault(row["full_name"], NFL_TEAM_ALIASES.get(row["team"], row["team"]))

        updated, not_found = [], []
        for qb in db.query(Quarterback).filter(Quarterback.season == season):
            team = current_team.get(qb.name)
            if team is None:
                not_found.append(qb.name)
            elif team != qb.nfl_team:
                updated.append({"name": qb.name, "from": qb.nfl_team, "to": team})
                qb.nfl_team = team
        db.commit()

        return {"season": season, "week": latest_week, "updated": updated, "not_on_nfl_roster": not_found}

    @staticmethod
    def sync_playoff_appearances(db: Session, season: int) -> Dict:
        """
        Sync playoff WINS from NFL schedule/game results.
        Creates PlayoffAppearance entries for QBs who WON in each round.

        Points per playoff WIN:
        - Wild Card: 3 points
        - Divisional: 6 points
        - Conference Championship: 10 points
        - Super Bowl: 15 points (+25 bonus for winning)

        Args:
            db: Database session
            season: Season year

        Returns:
            Summary of synced playoff wins
        """
        # Load schedule data for the season
        schedules = nfl.load_schedules(seasons=[season])
        schedules_df = schedules.to_pandas()

        # Map NFL game_type to our PlayoffRound enum
        game_type_map = {
            'WC': PlayoffRound.WILD_CARD,
            'DIV': PlayoffRound.DIVISIONAL,
            'CON': PlayoffRound.CONF_CHAMPIONSHIP,
            'SB': PlayoffRound.SUPER_BOWL,
        }

        # Filter to completed playoff games only
        playoff_games = schedules_df[
            (schedules_df['home_score'].notna()) &
            (schedules_df['game_type'].isin(['WC', 'DIV', 'CON', 'SB']))
        ]

        # Get rostered QB name mapping
        qb_map = NFLStatsService._get_qb_name_map(db, season)

        wins_synced = 0
        wins_created = 0
        wins_skipped = 0

        for _, game in playoff_games.iterrows():
            game_type = game['game_type']
            playoff_round = game_type_map.get(game_type)

            if not playoff_round:
                continue

            home_score = game['home_score']
            away_score = game['away_score']

            # Determine the winning QB only
            if home_score > away_score:
                winning_qb_name = game['home_qb_name']
            elif away_score > home_score:
                winning_qb_name = game['away_qb_name']
            else:
                # Tie (shouldn't happen in playoffs)
                continue

            # Check if winning QB is on our roster
            if not winning_qb_name or winning_qb_name not in qb_map:
                continue

            qb = qb_map[winning_qb_name]

            # Super Bowl win gets the extra 25 point bonus
            won_super_bowl = (playoff_round == PlayoffRound.SUPER_BOWL)

            # Check if playoff win already exists
            existing = db.query(PlayoffAppearance).filter(
                PlayoffAppearance.qb_id == qb.id,
                PlayoffAppearance.season == season,
                PlayoffAppearance.round == playoff_round
            ).first()

            if existing:
                wins_skipped += 1
                continue

            # Create new playoff win entry
            points = ScoringEngine.get_playoff_points(playoff_round, won_super_bowl)
            appearance = PlayoffAppearance(
                qb_id=qb.id,
                season=season,
                round=playoff_round,
                won_super_bowl=won_super_bowl,
                points=points
            )
            db.add(appearance)
            wins_created += 1
            wins_synced += 1

        db.commit()

        return {
            "season": season,
            "total_wins_synced": wins_synced,
            "created": wins_created,
            "skipped_existing": wins_skipped,
            "playoff_games_checked": len(playoff_games)
        }
