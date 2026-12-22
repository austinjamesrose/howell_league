# Weekly score sync

Railway cron service `score-sync` (root directory `/cron`) runs
`python sync_scores.py`. Railway cron runs in UTC, so each run is scheduled at
both possible UTC hours and the script only does the work when the time in New
York matches. It skips March through August.

- **Tuesday 8 AM Eastern, full sync:** calls `/api/admin/sync-stats/`,
  `/api/admin/sync-wins/`, `/api/admin/sync-teams/`, `/api/admin/sync-playoffs/`,
  `/api/admin/sync-awards/` and `/api/admin/sync-projections/` for the current
  season.
  Wins and playoff appearances go to the listed starter only if he has a stat
  line for the game; otherwise the teammate with the most pass attempts gets
  them. Credits that turn out to be wrong are removed and logged as `removed`.
- **Wednesday and Thursday 6 PM Eastern, awards and projections:** calls
  `/api/admin/sync-awards/`, which adds the AFC/NFC Offensive Player of the
  Week and Month points for rostered QBs from NFL.com's announcements, then
  `/api/admin/sync-projections/`, so the projections reflect them.

Projections simulate the rest of the season 10,000 times. They read weekly QB
stat projections from Sleeper and ESPN (scored by league rules) and DraftKings'
Super Bowl, MVP and Rookie of the Year odds from ESPN. A team's last starter
keeps the job unless every site projects someone else. A team that has clinched
its playoff seed rests its QB, who is back for the playoffs. One fantasy site can be
down. If both are, or the odds are, or a sync step fails, the site keeps its
last projections until the next good run. These feeds are undocumented, so look
in `backend/app/services/forecasts.py` first if projections stop updating. The
simulation is in `backend/app/services/season_simulator.py`.

Schedule for both: `0 12,13,22,23 * * 2,3,4`. With the older Tuesday-only
schedule (`0 12,13 * * 2`) the awards are still picked up, on the following
Tuesday.

Every endpoint is safe to repeat. If NFL.com hasn't posted an announcement yet,
or can't be read, the award step logs the problem and changes nothing, and the
rest of the sync carries on. Set `FORCE_SYNC=1` to run the full sync outside its
window, and `API_URL` to point it at another backend.

To test the award step without saving anything, set `AWARDS_TEST=1` and run the
cron (Railway's "Run now"). It reads the whole season from NFL.com and logs each
QB winner it found and any it would add. Set it back to `0` afterwards, or every
scheduled run will only test.

The admin endpoints require the admin password, so the service needs an
`ADMIN_PASSWORD` variable equal to the backend's. Set it as a Railway reference
variable, `${{howell_league.ADMIN_PASSWORD}}`, so the two never drift apart.
