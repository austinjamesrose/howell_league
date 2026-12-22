"""
NFL Stats service using nflreadpy to fetch season aggregate QB stats.
"""
import nflreadpy as nfl
from nflreadpy.config import update_config
from sqlalchemy.orm import Session
from app.models.models import Quarterback, WeeklyStat, PlayoffAppearance, PlayoffRound
from app.services.scoring import ScoringEngine
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime

# nflreadpy keeps downloads in memory for 24 hours, and this process outlives
# that. Without this, a sync reuses whatever an earlier one that day downloaded.
update_config(cache_mode="off")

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
    def stat_line(row) -> Dict[str, int]:
        """The stats this league scores, from an nflverse player stats row."""
        def count(column):
            value = row.get(column)
            return 0 if value is None or value != value else int(value)

        return {
            "passing_yards": count("passing_yards"),
            "rushing_yards": count("rushing_yards"),
            "passing_tds": count("passing_tds"),
            "rushing_tds": count("rushing_tds"),
            # The rules count passing, rushing and receiving TDs (trick plays)
            "receiving_tds": count("receiving_tds"),
            "interceptions": count("passing_interceptions"),
            # Count every lost fumble (sacks, runs and the rare reception)
            "fumbles": sum(count(c) for c in (
                "sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost")),
        }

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

            line = NFLStatsService.stat_line(row)

            # Games won - will need manual entry or additional lookup
            games_won = 0  # TODO: Implement game results lookup

            if existing_stat:
                # Update existing season stat
                existing_stat.passing_yards = line["passing_yards"]
                existing_stat.rushing_yards = line["rushing_yards"]
                existing_stat.passing_tds = line["passing_tds"]
                existing_stat.rushing_tds = line["rushing_tds"]
                existing_stat.receiving_tds = line["receiving_tds"]
                existing_stat.interceptions = line["interceptions"]
                existing_stat.fumbles = line["fumbles"]
                # Note: game_won field is per-game, so we'll use manual entry for wins
                existing_stat.points = ScoringEngine.calculate_weekly_points(existing_stat)
                stats_updated += 1
            else:
                # Create new season stat entry
                new_stat = WeeklyStat(
                    qb_id=qb.id,
                    week=0,  # Week 0 = season aggregate
                    season=season,
                    **line,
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
    def load_weekly_player_stats(season: int):
        """Every player's stat line for each game of the season (pandas)."""
        return nfl.load_player_stats(seasons=[season], summary_level="week").to_pandas()

    @staticmethod
    def starting_qb(game, side: str, player_stats) -> Tuple[Optional[str], Optional[str]]:
        """
        (player id, name) of the QB who started a completed game for the "home"
        or "away" team.

        The schedule's listed starter is sometimes a QB who sat out, so he
        counts only if he has a stat line for that game. Otherwise the start
        goes to the teammate who threw the most passes. A listed starter who
        left early keeps the start. Until the game's player stats are
        published, the schedule is all there is to go on.
        """
        listed = tuple(
            value if isinstance(value, str) and value else None
            for value in (game[f"{side}_qb_id"], game[f"{side}_qb_name"])
        )

        played = player_stats[
            (player_stats["week"] == game["week"]) &
            (player_stats["team"] == game[f"{side}_team"])
        ]
        passers = played[played["attempts"] > 0]
        if passers.empty or (played["player_id"] == game[f"{side}_qb_id"]).any():
            return listed
        starter = passers.loc[passers["attempts"].idxmax()]
        return starter["player_id"], starter["player_display_name"]

    @staticmethod
    def _remove_wins(db: Session, season: int, weeks: Set[int], winners: Set[Tuple[int, int]]) -> List[Dict]:
        """
        Take back wins in `weeks` held by QBs who aren't in `winners`, a set of
        (qb_id, week). Upstream data gets corrected after a sync has read it.
        """
        removed = []
        credited = db.query(WeeklyStat).filter(
            WeeklyStat.season == season,
            WeeklyStat.week.in_(weeks),
            WeeklyStat.game_won.is_(True)
        ).all()
        for stat in credited:
            if (stat.qb_id, stat.week) in winners:
                continue
            removed.append({"name": stat.quarterback.name, "week": stat.week})
            stat.game_won = False
            stat.prime_time_win = False
            stat.points = ScoringEngine.calculate_weekly_points(stat)
        return removed

    @staticmethod
    def sync_qb_wins(db: Session, season: int) -> Dict:
        """
        Sync QB wins from NFL schedule/game results.
        Only credits wins to the starting QB for each game, and removes wins
        credited earlier to a QB who turns out not to have started.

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

        player_stats = NFLStatsService.load_weekly_player_stats(season)

        winners = set()  # (qb_id, week) of every win a rostered QB has earned
        wins_synced = 0
        wins_created = 0
        wins_updated = 0

        for _, game in completed_games.iterrows():
            week = int(game['week'])

            # Determine winner and starting QB
            home_score = game['home_score']
            away_score = game['away_score']

            if home_score > away_score:
                winning_side = 'home'
            elif away_score > home_score:
                winning_side = 'away'
            else:
                # Tie game, no winner
                continue

            # Check if winning QB is on our roster
            _, winning_qb_name = NFLStatsService.starting_qb(game, winning_side, player_stats)
            if winning_qb_name not in qb_map:
                continue

            qb = qb_map[winning_qb_name]
            winners.add((qb.id, week))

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

        completed_weeks = {int(week) for week in completed_games['week']}
        wins_removed = NFLStatsService._remove_wins(db, season, completed_weeks, winners)

        db.commit()

        return {
            "season": season,
            "total_wins_synced": wins_synced,
            "created": wins_created,
            "updated": wins_updated,
            "removed": wins_removed,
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
        Sync playoff APPEARANCES from NFL schedule/game results.

        League rules 6.2.15-6.2.19 and 6.4: appearance points go to the QB
        who STARTS in each playoff round, for both teams, win or lose, and
        they are cumulative. The Super Bowl winner's starter also gets the
        25-point Super Bowl Win bonus.

        Points per appearance:
        - Wild Card: 3 points
        - Divisional: 6 points
        - Conference Championship: 10 points
        - Super Bowl: 15 points (+25 for the winner)

        Existing rows are corrected in place, and rows for QBs who didn't start
        are removed, so re-running is safe.
        """
        schedules_df = nfl.load_schedules(seasons=[season]).to_pandas()

        game_type_map = {
            'WC': PlayoffRound.WILD_CARD,
            'DIV': PlayoffRound.DIVISIONAL,
            'CON': PlayoffRound.CONF_CHAMPIONSHIP,
            'SB': PlayoffRound.SUPER_BOWL,
        }

        # Completed playoff games only
        playoff_games = schedules_df[
            (schedules_df['home_score'].notna()) &
            (schedules_df['game_type'].isin(list(game_type_map)))
        ]

        qb_map = NFLStatsService._get_qb_name_map(db, season)
        player_stats = NFLStatsService.load_weekly_player_stats(season)

        starters = set()  # (qb_id, round) of every start by a rostered QB
        created = 0
        updated = 0
        unchanged = 0

        for _, game in playoff_games.iterrows():
            playoff_round = game_type_map[game['game_type']]
            home_won = game['home_score'] > game['away_score']

            for side, won in (('home', home_won), ('away', not home_won)):
                _, qb_name = NFLStatsService.starting_qb(game, side, player_stats)
                if qb_name not in qb_map:
                    continue
                qb = qb_map[qb_name]
                starters.add((qb.id, playoff_round))

                won_super_bowl = playoff_round == PlayoffRound.SUPER_BOWL and bool(won)
                points = ScoringEngine.get_playoff_points(playoff_round, won_super_bowl)

                existing = db.query(PlayoffAppearance).filter(
                    PlayoffAppearance.qb_id == qb.id,
                    PlayoffAppearance.season == season,
                    PlayoffAppearance.round == playoff_round
                ).first()

                if existing:
                    if existing.points == points and existing.won_super_bowl == won_super_bowl:
                        unchanged += 1
                    else:
                        existing.points = points
                        existing.won_super_bowl = won_super_bowl
                        updated += 1
                    continue

                db.add(PlayoffAppearance(
                    qb_id=qb.id,
                    season=season,
                    round=playoff_round,
                    won_super_bowl=won_super_bowl,
                    points=points
                ))
                created += 1

        # Take back appearances credited earlier to a QB who didn't start.
        removed = []
        completed_rounds = {game_type_map[game_type] for game_type in playoff_games['game_type']}
        for appearance in db.query(PlayoffAppearance).filter(
            PlayoffAppearance.season == season,
            PlayoffAppearance.round.in_(completed_rounds)
        ).all():
            if (appearance.qb_id, appearance.round) not in starters:
                removed.append({"name": appearance.quarterback.name, "round": appearance.round.value})
                db.delete(appearance)

        db.commit()

        return {
            "season": season,
            "total_appearances_synced": created + updated,
            "created": created,
            "updated": updated,
            "unchanged": unchanged,
            "removed": removed,
            "playoff_games_checked": len(playoff_games)
        }
