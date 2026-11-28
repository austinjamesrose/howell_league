import { useEffect, useMemo, useState } from 'react';
import { api } from '../services/api';
import { leagueNames } from '../data/leagueHistory';

const namesakes = new Set(leagueNames.map((entry) => entry.namesake));

const teamColor = {
  'Team AP': 'text-sky-300',
  'Team Jar-Jar': 'text-emerald-300',
  'Team Mojo': 'text-violet-300',
  'Team BMOC': 'text-orange-300',
  'Team TK': 'text-rose-300',
  'Team Rose': 'text-gold',
};

function formatPoints(points) {
  const rounded = Math.round(points * 10) / 10;
  return rounded < 0 ? `−${Math.abs(rounded).toFixed(1)}` : rounded.toFixed(1);
}

function Badge({ tone, children }) {
  const tones = {
    gold: 'text-gold bg-gold/10',
    danger: 'text-danger bg-danger/10',
  };
  return (
    <span className={`text-[10px] font-oswald uppercase tracking-widest rounded px-1.5 py-0.5 ${tones[tone]}`}>
      {children}
    </span>
  );
}

function Points({ value, label }) {
  return (
    <div className="text-right shrink-0">
      <div className={`font-mono text-sm font-semibold ${value <= 0 ? 'text-danger' : 'text-white'}`}>
        {formatPoints(value)}
      </div>
      <div className="text-text-muted text-[10px] font-oswald uppercase tracking-widest">{label}</div>
    </div>
  );
}

function SectionHeader({ title, subtitle }) {
  return (
    <div className="bg-dark-elevated border-b border-border-subtle px-4 sm:px-6 py-4">
      <h2 className="font-oswald text-2xl font-bold text-white uppercase tracking-wide">{title}</h2>
      <p className="text-text-muted text-sm">{subtitle}</p>
    </div>
  );
}

function MostValuablePicks({ drafts }) {
  const [includeStartup, setIncludeStartup] = useState(false);

  const ranked = useMemo(() => {
    const picks = drafts
      .filter((d) => includeStartup || d.season !== 2021)
      .flatMap((d) => d.picks.map((p) => ({ ...p, season: d.season })));
    return picks.sort((a, b) => b.points_for_team - a.points_for_team).slice(0, 10);
  }, [drafts, includeStartup]);

  return (
    <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <SectionHeader
        title="Most Valuable Picks"
        subtitle="Ranked by points scored for the team that made the pick"
      />
      <div className="flex gap-2 px-4 sm:px-6 py-3 border-b border-border-subtle">
        {[
          [false, 'Rookie/FA drafts'],
          [true, 'All drafts'],
        ].map(([value, label]) => (
          <button
            key={label}
            onClick={() => setIncludeStartup(value)}
            aria-pressed={includeStartup === value}
            className={`font-oswald text-sm uppercase tracking-wide px-3 py-1.5 rounded-md border transition-colors ${
              includeStartup === value
                ? 'bg-gold/10 border-gold/40 text-gold'
                : 'border-border-subtle text-text-secondary hover:text-white'
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      <ol className="divide-y divide-border-subtle">
        {ranked.map((p, idx) => (
          <li
            key={`${p.season}-${p.pick}`}
            className={`flex items-center gap-3 px-4 sm:px-6 py-3 ${idx === 0 ? 'bg-gold/5' : ''}`}
          >
            <span
              className={`font-oswald text-lg font-bold w-8 shrink-0 ${idx === 0 ? 'text-gold' : 'text-text-secondary'}`}
            >
              {idx + 1}
            </span>
            <div className="flex-1 min-w-0">
              <div className="font-oswald font-semibold text-white uppercase tracking-wide">{p.qb_name}</div>
              <div className="text-xs font-mono">
                <span className={teamColor[p.team] ?? 'text-text-secondary'}>{p.team}</span>
                <span className="text-text-muted">
                  {' '}
                  · {p.season} pick {p.pick} · {p.seasons_with_team} {p.seasons_with_team === 1 ? 'season' : 'seasons'}
                </span>
              </div>
            </div>
            <Points value={p.points_for_team} label="for team" />
          </li>
        ))}
      </ol>
    </section>
  );
}

function DraftResults({ drafts }) {
  const [season, setSeason] = useState(drafts[0].season);
  const draft = drafts.find((d) => d.season === season);
  const leagueName = leagueNames.find((entry) => entry.season === season)?.name;

  const bestPick = useMemo(
    () => draft.picks.reduce((best, p) => (p.points_for_team > best.points_for_team ? p : best)),
    [draft]
  );

  return (
    <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <SectionHeader title="Draft Results" subtitle="Every pick, with the points each QB has scored in the league since" />

      <div className="flex flex-wrap gap-2 px-4 sm:px-6 py-3 border-b border-border-subtle" role="tablist">
        {drafts.map((d) => (
          <button
            key={d.season}
            role="tab"
            aria-selected={d.season === season}
            onClick={() => setSeason(d.season)}
            className={`font-oswald text-sm uppercase tracking-wide px-3 py-1.5 rounded-md border transition-colors ${
              d.season === season
                ? 'bg-gold/10 border-gold/40 text-gold'
                : 'border-border-subtle text-text-secondary hover:text-white'
            }`}
          >
            {d.season}
          </button>
        ))}
      </div>

      <div className="px-4 sm:px-6 py-3 flex flex-wrap items-baseline justify-between gap-2 border-b border-border-subtle">
        <div className="font-oswald text-lg font-semibold text-white uppercase tracking-wide">
          {season} {leagueName} {season === 2021 ? 'Startup Draft' : 'Draft'}
        </div>
        <div className="text-text-muted text-xs font-mono">{draft.picks.length} picks</div>
      </div>

      <ol className="divide-y divide-border-subtle">
        {draft.picks.map((p) => {
          const isBest = p === bestPick && p.points_for_team > 0;
          return (
            <li key={p.pick} className={`flex items-start gap-3 px-4 sm:px-6 py-3 ${isBest ? 'bg-gold/5' : ''}`}>
              <span className="font-mono text-sm text-text-muted w-7 shrink-0 pt-0.5 text-right">{p.pick}</span>
              <div className="flex-1 min-w-0">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-oswald font-semibold text-white uppercase tracking-wide">{p.qb_name}</span>
                  {isBest && <Badge tone="gold">Best pick</Badge>}
                  {namesakes.has(p.qb_name) && <Badge tone="danger">League namesake</Badge>}
                </div>
                <div className="text-xs font-mono mt-0.5">
                  <span className={teamColor[p.team] ?? 'text-text-secondary'}>{p.team}</span>
                  <span className="text-text-muted"> · {p.round}</span>
                </div>
                {p.note && <div className="text-text-muted text-xs mt-1">{p.note}</div>}
              </div>
              <Points value={p.points_for_team} label="for team" />
              <div className="hidden sm:block w-20">
                <Points value={p.lifetime_points} label="lifetime" />
              </div>
            </li>
          );
        })}
      </ol>

      <div className="bg-dark-elevated px-4 sm:px-6 py-3 border-t border-border-subtle text-text-muted text-xs font-mono">
        For team: points the QB scored for the team that drafted him, until he left. Lifetime: everything he has scored
        on any league roster.
      </div>
    </section>
  );
}

export default function DraftHistory() {
  const [drafts, setDrafts] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getDraftHistory()
      .then((data) => {
        if (!cancelled) setDrafts(data.drafts);
      })
      .catch((err) => {
        if (!cancelled) setError(err);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return (
      <div className="bg-dark-surface rounded-lg border border-danger/30 px-4 sm:px-6 py-4 text-danger text-sm">
        Couldn't load the draft history.
      </div>
    );
  }
  if (!drafts) {
    return <div className="text-center text-text-muted font-mono text-sm py-8">Loading drafts…</div>;
  }
  if (drafts.length === 0) return null;

  return (
    <>
      <MostValuablePicks drafts={drafts} />
      <DraftResults drafts={drafts} />
    </>
  );
}
