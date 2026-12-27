import { useEffect, useRef } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';
import { DraftBoard, PickLeaderboard, SectionHeader } from '../components/DraftHistory';
import { teamColor, useDraftHistory } from '../lib/draftHistory';
import { leagueNames, moneyData, seasonResult } from '../data/leagueHistory';

// Oldest first, so the timeline reads left to right.
const seasons = [...leagueNames].sort((a, b) => a.season - b.season);
const currentSeason = leagueNames[0].season;
// Timeline stops: the all-time overview, then every season.
const stops = [{ key: 'all', path: '/history' }, ...seasons.map((s) => ({ key: s.season, path: `/history/${s.season}` }))];

const formatMoney = (amount) => {
  if (amount > 0) return `+$${amount}`;
  if (amount < 0) return `-$${Math.abs(amount)}`;
  return '$0';
};

const formatEarned = (points) => (points.startsWith('-') ? `−${points.slice(1)}` : points);

// "AR15 League" -> "AR15"
const shortName = (name) => name.replace(/ League$/, '');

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

// Map moneyData's upper-case team names ("Team MOJO") to the display ones ("Team Mojo").
const displayTeam = (team) => Object.keys(teamColor).find((t) => t.toLowerCase() === team.toLowerCase()) ?? team;

function Timeline({ activeKey }) {
  const activeRef = useRef(null);

  useEffect(() => {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    activeRef.current?.scrollIntoView({ block: 'nearest', inline: 'center', behavior: reduceMotion ? 'auto' : 'smooth' });
  }, [activeKey]);

  return (
    <nav
      aria-label="League history timeline"
      className="sticky top-16 z-40 -mx-3 sm:-mx-4 px-3 sm:px-4 py-3 bg-dark-primary/95 backdrop-blur border-b border-border-subtle"
    >
      <ol className="relative flex items-stretch overflow-x-auto scrollbar-none">
        {stops.map((stop, index) => {
          const entry = seasons.find((s) => s.season === stop.key);
          const active = stop.key === activeKey;
          return (
            <li key={stop.key} className="relative flex-1 min-w-[4.5rem]" ref={active ? activeRef : null}>
              {/* This stop's piece of the rail; the ends stop at the first and last dots. */}
              <span
                aria-hidden
                className={`absolute top-[1.15rem] h-px bg-border ${index === 0 ? 'left-1/2' : 'left-0'} ${
                  index === stops.length - 1 ? 'right-1/2' : 'right-0'
                }`}
              />
              <Link
                to={stop.path}
                aria-current={active ? 'page' : undefined}
                aria-label={entry ? `${entry.season}: ${entry.name}` : 'All-time overview'}
                className="group flex flex-col items-center gap-1.5 px-1 py-0.5 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-gold"
              >
                <span
                  className={`relative z-10 flex items-center justify-center rounded-full border-2 transition-all ${
                    active
                      ? 'w-6 h-6 bg-gold border-gold shadow-glow-gold'
                      : 'w-4 h-4 mt-1 mb-1 bg-dark-surface border-border group-hover:border-gold/60'
                  }`}
                >
                  {stop.key === 'all' && <span className="text-[10px] leading-none">★</span>}
                </span>
                <span
                  className={`font-display text-sm font-semibold tracking-wide ${
                    active ? 'text-gold' : 'text-text-secondary group-hover:text-white'
                  }`}
                >
                  {stop.key === 'all' ? 'ALL-TIME' : stop.key}
                </span>
                <span className="text-[10px] font-mono text-text-muted truncate max-w-full">
                  {entry ? shortName(entry.name) : 'Overview'}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function ResultCard({ icon, label, team, amount, tone }) {
  return (
    <div className="flex-1 min-w-[10rem] bg-dark-surface rounded-lg border border-border-subtle px-4 py-3">
      <div className="text-[11px] font-display uppercase tracking-widest text-text-muted">
        {icon} {label}
      </div>
      {team ? (
        <>
          <div className={`font-display text-xl font-bold uppercase tracking-wide mt-1 ${teamColor[team] ?? 'text-white'}`}>
            {team}
          </div>
          <div className={`font-mono text-sm ${tone}`}>{formatMoney(amount)}</div>
        </>
      ) : (
        <>
          <div className="font-display text-xl font-bold text-text-secondary uppercase tracking-wide mt-1">TBD</div>
          <div className="font-mono text-xs text-text-muted">Season in progress</div>
        </>
      )}
    </div>
  );
}

function SeasonView({ entry, draft, draftsLoading }) {
  const result = seasonResult(entry.season);
  const index = seasons.indexOf(entry);
  const prev = seasons[index - 1];
  const next = seasons[index + 1];
  const isCurrent = entry.season === currentSeason;

  return (
    <div className="space-y-5">
      {/* Hero */}
      <section
        className={`relative overflow-hidden rounded-xl border px-5 sm:px-8 py-6 sm:py-8 bg-noise ${
          isCurrent ? 'border-gold/40 bg-gold/5 shadow-glow-gold' : 'border-border-subtle bg-dark-surface'
        }`}
      >
        <span
          aria-hidden
          className="pointer-events-none absolute -right-4 -top-6 font-display font-bold text-[7rem] sm:text-[9rem] leading-none text-white/[0.04] select-none"
        >
          {entry.season}
        </span>
        <div className="relative">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm text-text-muted">{entry.season} season</span>
            {isCurrent && (
              <span className="text-gold text-[11px] font-display uppercase tracking-widest px-2 py-0.5 bg-gold/10 rounded">
                Current
              </span>
            )}
          </div>
          <h2
            className={`font-display text-4xl sm:text-5xl font-bold uppercase tracking-wide mt-1 ${
              isCurrent ? 'text-gold' : 'text-white'
            }`}
          >
            {entry.name}
          </h2>
          {entry.alsoKnownAs && <div className="text-text-muted text-sm font-mono">a.k.a. the {entry.alsoKnownAs}</div>}

          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div>
              <div className="text-[11px] font-display uppercase tracking-widest text-text-muted">Named for</div>
              <div className="font-display text-2xl font-semibold text-white uppercase tracking-wide">{entry.namesake}</div>
            </div>
            {entry.earned?.points !== undefined ? (
              <div className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-1.5 text-center">
                <div className="font-mono text-xl font-bold text-danger">{formatEarned(entry.earned.points)}</div>
                <div className="text-[10px] font-display uppercase tracking-widest text-danger/80">
                  pts in {entry.earned.season}
                </div>
              </div>
            ) : (
              <span className="rounded-lg border border-border px-3 py-1.5 font-mono text-xs text-text-muted">
                the founding name
              </span>
            )}
          </div>
          <div className="mt-3 text-text-muted text-xs font-mono">Renamed {entry.renamed}</div>
        </div>
      </section>

      {/* How the season ended */}
      <div className="flex flex-wrap gap-3">
        <ResultCard
          icon="🏆"
          label="Champion"
          team={result && displayTeam(result.champion.team)}
          amount={result?.champion.amount}
          tone="text-success"
        />
        <ResultCard
          icon="💸"
          label="Paid triple"
          team={result && displayTeam(result.lastPlace.team)}
          amount={result?.lastPlace.amount}
          tone="text-danger"
        />
      </div>

      {/* The story */}
      <section className="bg-dark-surface rounded-lg border border-border-subtle px-5 sm:px-6 py-5">
        <p className="text-text-secondary leading-relaxed">{entry.story}</p>
      </section>

      {/* The draft */}
      {draft ? (
        <DraftBoard draft={draft} />
      ) : (
        draftsLoading && <div className="text-center text-text-muted font-mono text-sm py-6">Loading the draft…</div>
      )}

      {/* Step through the years */}
      <div className="flex gap-3">
        {prev ? (
          <Link
            to={`/history/${prev.season}`}
            className="card-hover flex-1 rounded-lg border border-border-subtle bg-dark-surface px-4 py-3 hover:border-gold/40"
          >
            <div className="text-text-muted text-xs font-mono">← {prev.season}</div>
            <div className="font-display font-semibold text-white uppercase tracking-wide">{prev.name}</div>
          </Link>
        ) : (
          <div className="flex-1" />
        )}
        {next ? (
          <Link
            to={`/history/${next.season}`}
            className="card-hover flex-1 text-right rounded-lg border border-border-subtle bg-dark-surface px-4 py-3 hover:border-gold/40"
          >
            <div className="text-text-muted text-xs font-mono">{next.season} →</div>
            <div className="font-display font-semibold text-white uppercase tracking-wide">{next.name}</div>
          </Link>
        ) : (
          <div className="flex-1" />
        )}
      </div>
    </div>
  );
}

function AllTimeView({ drafts, draftsError }) {
  const finishes = tallyFinishes();

  return (
    <div className="space-y-6">
      {/* The Tradition */}
      <section className="rounded-xl border border-gold/30 bg-gold/5 bg-noise px-5 sm:px-8 py-6">
        <h2 className="font-display text-2xl font-bold text-gold uppercase tracking-wide">The Tradition</h2>
        <p className="text-text-secondary leading-relaxed mt-2">
          Every February the league gives up its name. Rule 1 of the Constitution hands it to the previous season's worst
          rostered quarterback, and the name sticks until the next Super Bowl. Pick a year on the timeline to see who
          earned it, who won, who paid triple, and how the draft went.
        </p>
      </section>

      {/* Hall of Namesakes */}
      <section>
        <h2 className="font-display text-2xl font-bold text-white uppercase tracking-wide mb-3">🪦 Hall of Namesakes</h2>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
          {[...seasons].reverse().map((entry) => (
            <Link
              key={entry.season}
              to={`/history/${entry.season}`}
              className={`card-hover rounded-lg border px-4 py-3 bg-dark-surface hover:border-gold/40 ${
                entry.season === currentSeason ? 'border-gold/40' : 'border-border-subtle'
              }`}
            >
              <div className="font-mono text-xs text-text-muted">{entry.season}</div>
              <div
                className={`font-display text-lg font-bold uppercase tracking-wide leading-tight ${
                  entry.season === currentSeason ? 'text-gold' : 'text-white'
                }`}
              >
                {entry.name}
              </div>
              <div className="text-text-secondary text-xs mt-1 truncate">{entry.namesake}</div>
              <div className="font-mono text-xs mt-1 text-danger">
                {entry.earned?.points !== undefined ? `${formatEarned(entry.earned.points)} pts` : 'founding name'}
              </div>
            </Link>
          ))}
        </div>
      </section>

      {/* Trophy Case */}
      <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
        <SectionHeader icon="🏆" title="Trophy Case" subtitle="Titles and triple-dues finishes, by team" />
        <div className="divide-y divide-border-subtle">
          {finishes.map((row) => (
            <div
              key={row.team}
              className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-4 px-4 sm:px-6 py-3"
            >
              <span className={`font-display font-semibold uppercase tracking-wide sm:flex-1 ${teamColor[displayTeam(row.team)] ?? 'text-white'}`}>
                {displayTeam(row.team)}
              </span>
              <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-sm">
                {[...row.titles].reverse().map((year) => (
                  <Link key={`t${year}`} to={`/history/${year}`} className="text-gold hover:underline">
                    🏆 {year}
                  </Link>
                ))}
                {[...row.lastPlaces].reverse().map((year) => (
                  <Link key={`l${year}`} to={`/history/${year}`} className="text-danger hover:underline">
                    💸 {year}
                  </Link>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Most valuable picks */}
      {drafts ? (
        <PickLeaderboard drafts={drafts} />
      ) : draftsError ? (
        <div className="bg-dark-surface rounded-lg border border-danger/30 px-4 sm:px-6 py-4 text-danger text-sm">
          Couldn't load the draft history.
        </div>
      ) : (
        <div className="text-center text-text-muted font-mono text-sm py-6">Loading drafts…</div>
      )}
    </div>
  );
}

export default function History() {
  const { season: seasonParam } = useParams();
  const navigate = useNavigate();
  const { drafts, error } = useDraftHistory();

  const entry = seasonParam ? seasons.find((s) => String(s.season) === seasonParam) : null;
  const activeKey = entry ? entry.season : 'all';

  // Left and right arrow keys step along the timeline.
  useEffect(() => {
    const onKey = (e) => {
      const typing = e.target instanceof Element && e.target.closest('input, textarea, select, [contenteditable]');
      if (e.altKey || e.ctrlKey || e.metaKey || typing) return;
      const index = stops.findIndex((s) => s.key === activeKey);
      const target = e.key === 'ArrowLeft' ? stops[index - 1] : e.key === 'ArrowRight' ? stops[index + 1] : null;
      if (target) navigate(target.path);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeKey, navigate]);

  if (seasonParam && !entry) return <Navigate to="/history" replace />;

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="text-center">
        <h1 className="font-display text-3xl sm:text-4xl md:text-5xl font-bold text-white tracking-wide uppercase mb-2">
          League History
        </h1>
        <p className="text-text-secondary font-mono text-sm">
          {seasons.length} names, {seasons.length - 1} terrible quarterbacks, est. 2021
        </p>
      </div>

      <Timeline activeKey={activeKey} />

      <div key={activeKey} className="animate-fade-up">
        {entry ? (
          <SeasonView
            entry={entry}
            draft={drafts?.find((d) => d.season === entry.season)}
            draftsLoading={!drafts && !error}
          />
        ) : (
          <AllTimeView drafts={drafts} draftsError={error} />
        )}
      </div>
    </div>
  );
}
