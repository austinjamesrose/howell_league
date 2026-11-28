import DraftHistory from '../components/DraftHistory';
import { leagueNames, moneyData, seasonResult } from '../data/leagueHistory';

const formatMoney = (amount) => {
  if (amount > 0) return `+$${amount}`;
  if (amount < 0) return `-$${Math.abs(amount)}`;
  return '$0';
};

const formatPoints = (points) => (points.startsWith('-') ? `−${points.slice(1)}` : points);

// Count how many times each team finished first and last.
function tallyFinishes() {
  const tally = Object.fromEntries(
    moneyData.map((row) => [row.team, { team: row.team, titles: [], lastPlaces: [] }])
  );
  for (const { season } of leagueNames) {
    const result = seasonResult(season);
    if (!result) continue;
    tally[result.champion.team].titles.push(season);
    tally[result.lastPlace.team].lastPlaces.push(season);
  }
  return Object.values(tally).sort(
    (a, b) => b.titles.length - a.titles.length || a.lastPlaces.length - b.lastPlaces.length
  );
}

function SeasonCard({ entry, isCurrent }) {
  const result = seasonResult(entry.season);

  return (
    <article
      className={`relative bg-dark-surface rounded-lg border overflow-hidden ${
        isCurrent ? 'border-gold/40 shadow-glow-gold' : 'border-border-subtle'
      }`}
    >
      {/* Season + name */}
      <div
        className={`px-4 sm:px-6 py-4 border-b ${
          isCurrent ? 'bg-gold/10 border-gold/20' : 'bg-dark-elevated border-border-subtle'
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className={`font-mono text-sm font-semibold ${isCurrent ? 'text-gold' : 'text-text-muted'}`}>
              {entry.season} Season
            </div>
            <h2
              className={`font-oswald text-2xl sm:text-3xl font-bold uppercase tracking-wide ${
                isCurrent ? 'text-gold' : 'text-white'
              }`}
            >
              {entry.name}
            </h2>
            {entry.alsoKnownAs && (
              <div className="text-text-muted text-xs font-mono">a.k.a. the {entry.alsoKnownAs}</div>
            )}
          </div>
          {isCurrent && (
            <span className="shrink-0 text-gold text-xs font-oswald uppercase tracking-widest px-2 py-1 bg-gold/10 rounded animate-pulse-gold">
              Current
            </span>
          )}
        </div>
      </div>

      <div className="px-4 sm:px-6 py-5 space-y-5">
        {/* Namesake */}
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-text-muted text-xs font-oswald uppercase tracking-widest">Named for</span>
          <span className="font-oswald text-lg font-semibold text-white uppercase tracking-wide">
            {entry.namesake}
          </span>
          {entry.earned?.points !== undefined && (
            <span className="font-mono text-xs text-danger bg-danger/10 border border-danger/20 rounded px-2 py-0.5">
              {formatPoints(entry.earned.points)} pts in {entry.earned.season}
            </span>
          )}
          {!entry.earned && (
            <span className="font-mono text-xs text-text-muted bg-dark-elevated border border-border-subtle rounded px-2 py-0.5">
              founding name
            </span>
          )}
        </div>

        <p className="text-text-secondary leading-relaxed">{entry.story}</p>

        {/* From the chat */}
        <figure className="border-l-2 border-gold/60 pl-4">
          <blockquote className="font-mono text-sm text-white">“{entry.quote.text}”</blockquote>
          <figcaption className="text-text-muted text-xs mt-1">From the group chat, {entry.quote.date}</figcaption>
        </figure>

        {/* Season result */}
        <div className="grid grid-cols-2 gap-3">
          <div className="bg-dark-elevated rounded-md border border-border-subtle px-3 py-2">
            <div className="text-text-muted text-[11px] font-oswald uppercase tracking-widest">🏆 Champion</div>
            {result ? (
              <>
                <div className="font-oswald font-semibold text-gold uppercase tracking-wide truncate">
                  {result.champion.team}
                </div>
                <div className="font-mono text-xs text-success">{formatMoney(result.champion.amount)}</div>
              </>
            ) : (
              <div className="font-oswald font-semibold text-text-secondary uppercase tracking-wide">TBD</div>
            )}
          </div>
          <div className="bg-dark-elevated rounded-md border border-border-subtle px-3 py-2">
            <div className="text-text-muted text-[11px] font-oswald uppercase tracking-widest">💸 Paid Triple</div>
            {result ? (
              <>
                <div className="font-oswald font-semibold text-danger uppercase tracking-wide truncate">
                  {result.lastPlace.team}
                </div>
                <div className="font-mono text-xs text-danger">{formatMoney(result.lastPlace.amount)}</div>
              </>
            ) : (
              <div className="font-oswald font-semibold text-text-secondary uppercase tracking-wide">TBD</div>
            )}
          </div>
        </div>

        <div className="text-text-muted text-xs font-mono">Renamed {entry.renamed}</div>
      </div>
    </article>
  );
}

export default function History() {
  const finishes = tallyFinishes();

  return (
    <div className="space-y-8 max-w-3xl mx-auto">
      {/* Page Header */}
      <div className="text-center">
        <h1 className="font-oswald text-3xl sm:text-4xl md:text-5xl font-bold text-white tracking-wide uppercase mb-2">
          League History
        </h1>
        <p className="text-text-secondary font-mono text-sm">
          {leagueNames.length} names, {leagueNames.length - 1} terrible quarterbacks, est. 2021
        </p>
      </div>

      {/* The Tradition */}
      <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
        <div className="bg-gold/10 border-b border-gold/20 px-4 sm:px-6 py-4">
          <h2 className="font-oswald text-2xl font-bold text-gold uppercase tracking-wide">The Tradition</h2>
        </div>
        <div className="px-4 sm:px-6 py-5 space-y-3 text-text-secondary leading-relaxed">
          <p>
            Every February, the league gives up its name. Rule 1 of the Constitution hands it to the
            previous season's worst rostered quarterback, and the new name sticks until the next Super Bowl.
          </p>
          <p className="font-mono text-sm text-text-muted border-l-2 border-border pl-4">
            1.1 The League shall be renamed after the previous season's worst rostered QB following each
            Super Bowl.
          </p>
        </div>
      </section>

      {/* Trophy Case */}
      <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
        <div className="bg-dark-elevated border-b border-border-subtle px-4 sm:px-6 py-4">
          <h2 className="font-oswald text-2xl font-bold text-white uppercase tracking-wide">Trophy Case</h2>
          <p className="text-text-muted text-sm">Titles and triple-dues finishes, by team</p>
        </div>
        <div className="divide-y divide-border-subtle">
          {finishes.map((row) => (
            <div
              key={row.team}
              className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-4 px-4 sm:px-6 py-3"
            >
              <span className="font-oswald font-semibold uppercase tracking-wide text-white sm:flex-1">
                {row.team}
              </span>
              <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-sm">
                {row.titles.length > 0 && (
                  <span className="text-gold">🏆 {[...row.titles].reverse().join(', ')}</span>
                )}
                {row.lastPlaces.length > 0 && (
                  <span className="text-danger">💸 {[...row.lastPlaces].reverse().join(', ')}</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      <DraftHistory />

      {/* Timeline */}
      <section className="space-y-6">
        <h2 className="font-oswald text-2xl font-bold text-white uppercase tracking-wide text-center">
          Through the Years
        </h2>
        {leagueNames.map((entry, idx) => (
          <SeasonCard key={entry.season} entry={entry} isCurrent={idx === 0} />
        ))}
      </section>
    </div>
  );
}
