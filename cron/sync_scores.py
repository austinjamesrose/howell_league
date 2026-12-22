"""
Weekly score sync, run by the Railway cron service "score-sync".

Tuesday 8 AM Eastern: the full sync. Calls the backend's sync endpoints in
order: season stats, QB wins, each rostered QB's current NFL team, playoff
appearances, Player of the Week/Month awards from NFL.com, then the season
projections.

Wednesday and Thursday 6 PM Eastern: awards and projections only. The NFL announces the
Players of the Week on Wednesday and the Players of the Month early in the
following month (usually a Thursday), so these runs add the points the same
day. Thursday's run also catches a Wednesday announcement that came late.

Railway cron runs in UTC, so the service is scheduled at both hours of each
pair (12 and 13 UTC, 22 and 23 UTC) and this script only proceeds when the
time in New York matches. That keeps the runs on Eastern time through
daylight saving changes; the other runs exit straight away.

AWARDS_TEST=1 (a variable on the cron service) turns every run into a test of
the award step that saves nothing: it reads the whole season from NFL.com and
prints which QB winners it found and which it would add. Remove the variable
(or set it to 0) afterwards to go back to the normal schedule.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

API_URL = os.getenv("API_URL", "https://howellleague-production.up.railway.app").rstrip("/")
EASTERN = ZoneInfo("America/New_York")
# (weekday, hour) in New York -> what to run. Monday is 0.
FULL_SYNC = (1, 8)                  # Tuesday 8 AM
AWARDS_ONLY = {(2, 18), (3, 18)}    # Wednesday and Thursday 6 PM


def current_season(now):
    """NFL season year: Jan/Feb games belong to the previous year's season."""
    return now.year if now.month >= 3 else now.year - 1


def post(path, season, password, **params):
    query = "".join(f"&{k}={v}" for k, v in params.items())
    url = f"{API_URL}{path}?season={season}{query}"
    req = urllib.request.Request(
        url,
        method="POST",
        data=b"",
        headers={"Authorization": f"Bearer {password}"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())


def sync_awards(season, password):
    """
    Award step. Never raises: NFL.com being late or unreadable is reported in
    the response's "problems" and logged here, and the rest of the sync goes on.
    Returns False only if the backend call itself failed.
    """
    try:
        result = post("/api/admin/sync-awards/", season, password)
    except Exception as e:
        print(f"awards sync failed: {e}", file=sys.stderr)
        return False
    new = result.get("new_awards", [])
    print(f"awards: {len(new)} new", [f"{a['qb']} {a['award']} {a['period']}" for a in new])
    for problem in result.get("problems", []):
        print(f"awards problem: {problem}", file=sys.stderr)
    return True


def sync_projections(season, password):
    """Projection step, last because it builds on the scores and awards. Never raises."""
    try:
        result = post("/api/admin/sync-projections/", season, password)
    except Exception as e:
        print(f"projections failed: {e}", file=sys.stderr)
        return False
    print("projections:", result)
    return True


def test_awards(season, password):
    """Award step over the whole season with dry_run=true: changes nothing."""
    try:
        result = post("/api/admin/sync-awards/", season, password, full="true", dry_run="true")
    except Exception as e:
        print(f"awards test failed: {e}", file=sys.stderr)
        return 1
    print(f"awards test (saves nothing): {result.get('articles_read', 0)} NFL.com articles read")
    for a in result.get("qb_winners_found", []):
        print(f"  found: {a['award']} {a['period']} {a['conference']} {a['qb']}")
    for a in result.get("new_awards", []):
        print(f"  would add: {a['award']} {a['period']} {a['qb']}")
    for label in result.get("winners_not_on_a_roster", []):
        print(f"  not on a roster: {label}")
    for problem in result.get("problems", []):
        print(f"  problem: {problem}")
    return 0


def main():
    now = datetime.now(EASTERN)
    force = os.getenv("FORCE_SYNC") == "1"
    test = os.getenv("AWARDS_TEST") == "1"
    slot = (now.weekday(), now.hour)

    if test:
        password = os.getenv("ADMIN_PASSWORD")
        if not password:
            print("ADMIN_PASSWORD is not set; the admin API requires it", file=sys.stderr)
            return 1
        return test_awards(current_season(now), password)

    if force or slot == FULL_SYNC:
        mode = "full"
    elif slot in AWARDS_ONLY:
        mode = "awards"
    else:
        print(f"{now:%a %Y-%m-%d %H:%M %Z}: not a sync time, skipping")
        return 0
    if not force and 3 <= now.month <= 8:
        print(f"{now:%Y-%m-%d %H:%M %Z}: off-season, skipping")
        return 0

    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        print("ADMIN_PASSWORD is not set; the admin API requires it", file=sys.stderr)
        return 1

    season = current_season(now)
    print(f"{now:%Y-%m-%d %H:%M %Z}: {mode} sync for {season} season")
    if mode == "awards":
        awards_ok = sync_awards(season, password)
        return 0 if sync_projections(season, password) and awards_ok else 1

    try:
        print("stats:", post("/api/admin/sync-stats/", season, password))
        print("wins:", post("/api/admin/sync-wins/", season, password))
        print("teams:", post("/api/admin/sync-teams/", season, password))
        # No completed playoff games until January, so this is a no-op before then.
        print("playoffs:", post("/api/admin/sync-playoffs/", season, password))
    except Exception as e:
        print(f"sync failed: {e}", file=sys.stderr)
        # Still try the awards; they don't depend on the stats.
        sync_awards(season, password)
        return 1
    awards_ok = sync_awards(season, password)
    return 0 if sync_projections(season, password) and awards_ok else 1


if __name__ == "__main__":
    sys.exit(main())
