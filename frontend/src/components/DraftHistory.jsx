import { useEffect, useMemo, useState } from 'react';
import { api } from '../services/api';
import { leagueNames } from '../data/leagueHistory';

const STARTUP_SEASON = 2021;

const namesakes = new Set(leagueNames.map((entry) => entry.namesake));

const teamColor = {
  'Team AP': 'text-sky-300',
  'Team Jar-Jar': 'text-emerald-300',
  'Team Mojo': 'text-violet-300',
  'Team BMOC': 'text-orange-300',
  'Team TK': 'text-rose-300',
  'Team Rose': 'text-gold',
};

const gradeStyle = {
  'A+': 'text-dark-primary bg-gold border-gold',
  A: 'text-gold bg-gold/10 border-gold/40',
  B: 'text-success bg-success/10 border-success/30',
  C: 'text-text-secondary bg-dark-elevated border-border',
  D: 'text-danger bg-danger/10 border-danger/30',
  F: 'text-dark-primary bg-danger border-danger',
  INC: 'text-text-muted bg-dark-elevated border-border-subtle',
};

function formatPoints(points) {
  const rounded = Math.round(points * 10) / 10;
  return rounded < 0 ? `−${Math.abs(rounded).toFixed(1)}` : rounded.toFixed(1);
}

function formatSigned(points) {
  const rounded = Math.round(points);
  if (rounded > 0) return `+${rounded}`;
  if (rounded < 0) return `−${Math.abs(rounded)}`;
  return '0';
}

function Grade({ grade }) {
  return (
    <span
      className={`inline-flex items-center justify-center w-10 h-8 shrink-0 rounded border font-oswald font-bold text-sm ${gradeStyle[grade]}`}
      title={grade === 'INC' ? 'Incomplete: no finished season yet' : `Grade ${grade}`}
    >
      {grade}
    </span>
  );
}

function Stat({ value, label, tone = 'text-white' }) {
  return (
    <div className="text-right shrink-0">
      <div className={`font-mono text-sm font-semibold ${tone}`}>{value}</div>
      <div className="text-text-muted text-[10px] font-oswald uppercase tracking-widest">{label}</div>
    </div>
  );
}

function Toggle({ options, value, onChange }) {
  return (
    <div className="flex gap-2">
      {options.map(([optionValue, label]) => (
        <button
          key={label}
          onClick={() => onChange(optionValue)}
          aria-pressed={value === optionValue}
          className={`font-oswald text-sm uppercase tracking-wide px-3 py-1.5 rounded-md border transition-colors ${
            value === optionValue
              ? 'bg-gold/10 border-gold/40 text-gold'
              : 'border-border-subtle text-text-secondary hover:text-white'
          }`}
        >
          {label}
        </button>
      ))}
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

const LEADERBOARDS = {
  value: {
    subtitle: 'Points above replacement per season, against the typical pick in the same slot',
    eligible: (p) => p.grade !== 'INC',
    score: (p) => p.surplus_per_season,
    stat: (p) => ({ value: `${formatSigned(p.surplus_per_season)}/szn`, label: 'vs slot' }),
  },
  haul: {
    subtitle: 'Total points above replacement while with the team that drafted him',
    eligible: () => true,
    score: (p) => p.points_above_replacement,
    stat: (p) => ({ value: formatPoints(p.points_above_replacement), label: 'above repl.' }),
  },
};

function PickLeaderboard({ drafts }) {
  const [mode, setMode] = useState('value');
  const [includeStartup, setIncludeStartup] = useState(false);
  const board = LEADERBOARDS[mode];

  const ranked = useMemo(
    () =>
      drafts
        .filter((d) => includeStartup || d.season !== STARTUP_SEASON)
        .flatMap((d) => d.picks.map((p) => ({ ...p, season: d.season })))
        .filter(board.eligible)
        .sort((a, b) => board.score(b) - board.score(a))
        .slice(0, 10),
    [drafts, includeStartup, board]
  );

  return (
    <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <SectionHeader title="Most Valuable Picks" subtitle={board.subtitle} />
      <div className="flex flex-wrap gap-x-4 gap-y-2 px-4 sm:px-6 py-3 border-b border-border-subtle">
        <Toggle
          options={[
            ['value', 'Best value'],
            ['haul', 'Biggest haul'],
          ]}
          value={mode}
          onChange={setMode}
        />
        <Toggle
          options={[
            [false, 'Rookie/FA'],
            [true, 'All drafts'],
          ]}
          value={includeStartup}
          onChange={setIncludeStartup}
        />
      </div>
      <ol className="divide-y divide-border-subtle">
        {ranked.map((p, idx) => {
          const stat = board.stat(p);
          return (
            <li
              key={`${p.season}-${p.pick}`}
              className={`flex items-center gap-3 px-4 sm:px-6 py-3 ${idx === 0 ? 'bg-gold/5' : ''}`}
            >
              <span
                className={`font-oswald text-lg font-bold w-6 shrink-0 ${idx === 0 ? 'text-gold' : 'text-text-secondary'}`}
              >
                {idx + 1}
              </span>
              <Grade grade={p.grade} />
              <div className="flex-1 min-w-0">
                <div className="font-oswald font-semibold text-white uppercase tracking-wide">{p.qb_name}</div>
                <div className="text-xs font-mono">
                  <span className={teamColor[p.team] ?? 'text-text-secondary'}>{p.team}</span>
                  <span className="text-text-muted">
                    {' '}
                    · {p.season} pick {p.pick}
                  </span>
                </div>
              </div>
              <Stat value={stat.value} label={stat.label} />
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function DraftResults({ drafts }) {
  const [season, setSeason] = useState(drafts[0].season);
  const draft = drafts.find((d) => d.season === season);
  const leagueName = leagueNames.find((entry) => entry.season === season)?.name;

  return (
    <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <SectionHeader title="Draft Results" subtitle="Every pick, graded against the typical pick in its slot" />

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
          {season} {leagueName} {season === STARTUP_SEASON ? 'Startup Draft' : 'Draft'}
        </div>
        <div className="text-text-muted text-xs font-mono">{draft.picks.length} picks</div>
      </div>

      <ol className="divide-y divide-border-subtle">
        {draft.picks.map((p) => (
          <li key={p.pick} className="flex items-start gap-3 px-4 sm:px-6 py-3">
            <span className="font-mono text-sm text-text-muted w-6 shrink-0 pt-1.5 text-right">{p.pick}</span>
            <Grade grade={p.grade} />
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="font-oswald font-semibold text-white uppercase tracking-wide">{p.qb_name}</span>
                {namesakes.has(p.qb_name) && (
                  <span className="text-[10px] font-oswald uppercase tracking-widest rounded px-1.5 py-0.5 text-danger bg-danger/10">
                    League namesake
                  </span>
                )}
              </div>
              <div className="text-xs font-mono mt-0.5">
                <span className={teamColor[p.team] ?? 'text-text-secondary'}>{p.team}</span>
                <span className="text-text-muted"> · {p.round}</span>
              </div>
              {p.note && <div className="text-text-muted text-xs mt-1">{p.note}</div>}
            </div>
            <Stat
              value={p.par_per_season === null ? '—' : formatPoints(p.par_per_season)}
              label="above repl./szn"
            />
            <div className="hidden sm:block w-20">
              <Stat
                value={formatPoints(p.lifetime_points)}
                label="lifetime"
                tone={p.lifetime_points <= 0 ? 'text-danger' : 'text-text-secondary'}
              />
            </div>
          </li>
        ))}
      </ol>

      <div className="bg-dark-elevated px-4 sm:px-6 py-3 border-t border-border-subtle text-text-muted text-xs font-mono space-y-1">
        <p>
          Above replacement: points over the last starting spot in the league (the 30th-best rostered QB) each season
          with the drafting team. A backup who never reaches that level adds zero.
        </p>
        <p>
          Grade: that figure per finished season against the median pick in the same slot. A+ is 100 or more above the
          slot, C within 15, F 50 or more below. INC until a season is finished.
        </p>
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
      <PickLeaderboard drafts={drafts} />
      <DraftResults drafts={drafts} />
    </>
  );
}
