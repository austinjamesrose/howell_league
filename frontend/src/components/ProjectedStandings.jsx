import ProjectionChart from './ProjectionChart';

const formatOdds = (odds) => {
  if (odds === 0 || odds === 1) return `${odds * 100}%`;
  if (odds < 0.01) return '<1%';
  if (odds > 0.99) return '>99%';
  return `${Math.round(odds * 100)}%`;
};

const headerCell = 'px-3 lg:px-6 py-3 text-xs font-display font-medium text-text-muted uppercase tracking-wider';

export default function ProjectedStandings({ projections, standings }) {
  const pointsNow = Object.fromEntries(standings.map((s) => [s.squad_id, s.total_points]));
  const { squads, history, week, runs, sources } = projections;
  const weeklySites = sources.filter((source) => source !== 'DraftKings');

  return (
    <div className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <div className="bg-dark-elevated px-3 sm:px-6 py-4 border-b border-border-subtle">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-display text-lg font-semibold text-white uppercase tracking-wide">
            Projected Final Standings
          </h2>
          <span className="text-text-secondary text-xs font-mono shrink-0">
            {week === 0 ? 'Preseason' : `After week ${week}`}
          </span>
        </div>
      </div>

      {/* Mobile: stacked cards */}
      <div className="sm:hidden divide-y divide-border-subtle">
        {squads.map((squad) => (
          <div key={squad.squad_id} className="flex items-center gap-3 px-3 py-3">
            <span className="font-display text-lg font-bold w-8 shrink-0 text-center text-text-secondary">
              #{squad.projected_rank}
            </span>
            <div className="min-w-0 flex-1">
              <div className="font-display font-semibold uppercase tracking-wide truncate text-white">
                {squad.squad_name}
              </div>
              <div className="text-text-secondary text-xs">
                {formatOdds(squad.first_place_odds)} to win, {formatOdds(squad.last_place_odds)} to finish last
              </div>
            </div>
            <div className="text-right shrink-0">
              <div className="font-mono text-lg font-bold leading-tight text-white">
                {squad.projected_points.toFixed(0)}
              </div>
              <div className="font-mono text-xs text-text-secondary">
                now {pointsNow[squad.squad_id]?.toFixed(0)}
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="hidden sm:block overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="border-b border-border-subtle">
              <th className={`${headerCell} text-left`}>Rank</th>
              <th className={`${headerCell} text-left`}>Team</th>
              <th className={`${headerCell} text-right`}>Now</th>
              <th className={`${headerCell} text-right`}>Projected</th>
              <th className={`${headerCell} text-right`}>Finish 1st</th>
              <th className={`${headerCell} text-right`}>Finish last</th>
            </tr>
          </thead>
          <tbody>
            {squads.map((squad) => (
              <tr key={squad.squad_id} className="table-row-hover border-b border-border-subtle last:border-b-0">
                <td className="px-3 lg:px-6 py-4 font-display text-lg font-bold text-text-secondary">
                  #{squad.projected_rank}
                </td>
                <td className="px-3 lg:px-6 py-4 font-display font-semibold uppercase tracking-wide text-white whitespace-nowrap">
                  {squad.squad_name}
                </td>
                <td className="px-3 lg:px-6 py-4 text-right font-mono text-text-secondary">
                  {pointsNow[squad.squad_id]?.toFixed(0)}
                </td>
                <td className="px-3 lg:px-6 py-4 text-right font-mono text-lg lg:text-xl font-bold text-white">
                  {squad.projected_points.toFixed(0)}
                </td>
                <td className="px-3 lg:px-6 py-4 text-right font-mono text-white">
                  {formatOdds(squad.first_place_odds)}
                </td>
                <td className="px-3 lg:px-6 py-4 text-right font-mono text-white">
                  {formatOdds(squad.last_place_odds)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {history.length > 1 && <ProjectionChart history={history} squads={squads} />}

      <div className="bg-dark-elevated px-3 sm:px-6 py-3 border-t border-border-subtle">
        <p className="text-text-secondary text-xs">
          Average of {runs.toLocaleString()} simulated seasons, counting games, wins, awards and playoffs.
          QBs rest once their team clinches its playoff seed.
          {weeklySites.length > 0 && ` Weekly QB projections come from ${weeklySites.join(' and ')}, scored by league rules.`}
          {sources.includes('DraftKings') && ' DraftKings odds set the chances of winning the Super Bowl, MVP and Rookie of the Year.'}
        </p>
      </div>
    </div>
  );
}
