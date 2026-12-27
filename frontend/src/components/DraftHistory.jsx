import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatPoints, teamColor } from '../lib/draftHistory';
import { leagueNames } from '../data/leagueHistory';

export const STARTUP_SEASON = 2021;

const namesakes = new Set(leagueNames.map((entry) => entry.namesake));

const gradeStyle = {
  'A+': 'text-dark-primary bg-gold border-gold',
  A: 'text-gold bg-gold/10 border-gold/40',
  B: 'text-success bg-success/10 border-success/30',
  C: 'text-text-secondary bg-dark-elevated border-border',
  D: 'text-danger bg-danger/10 border-danger/30',
  F: 'text-dark-primary bg-danger border-danger',
  INC: 'text-text-muted bg-dark-elevated border-border-subtle',
};

const STEAL_GRADES = new Set(['A+', 'A', 'B']);
const BUST_GRADES = new Set(['D', 'F']);

function formatSigned(points) {
  const rounded = Math.round(points);
  if (rounded > 0) return `+${rounded}`;
  if (rounded < 0) return `−${Math.abs(rounded)}`;
  return '0';
}

export function Grade({ grade, size = 'md' }) {
  const sizes = { md: 'w-10 h-8 text-sm', lg: 'w-14 h-12 text-2xl' };
  return (
    <span
      className={`inline-flex items-center justify-center shrink-0 rounded border font-display font-bold ${sizes[size]} ${gradeStyle[grade]}`}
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
      <div className="text-text-muted text-[10px] font-display uppercase tracking-widest">{label}</div>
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
          className={`font-display text-sm uppercase tracking-wide px-3 py-1.5 rounded-md border transition-colors ${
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

export function SectionHeader({ title, subtitle, icon }) {
  return (
    <div className="bg-dark-elevated border-b border-border-subtle px-4 sm:px-6 py-4">
      <h2 className="font-display text-2xl font-bold text-white uppercase tracking-wide">
        {icon && <span className="mr-2">{icon}</span>}
        {title}
      </h2>
      {subtitle && <p className="text-text-muted text-sm">{subtitle}</p>}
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

export function PickLeaderboard({ drafts }) {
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
      <SectionHeader icon="💎" title="Most Valuable Picks" subtitle={board.subtitle} />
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
            <li key={`${p.season}-${p.pick}`}>
              <Link
                to={`/history/${p.season}`}
                className={`flex items-center gap-3 px-4 sm:px-6 py-3 transition-colors hover:bg-dark-elevated ${
                  idx === 0 ? 'bg-gold/5' : ''
                }`}
              >
                <span
                  className={`font-display text-lg font-bold w-6 shrink-0 ${idx === 0 ? 'text-gold' : 'text-text-secondary'}`}
                >
                  {idx + 1}
                </span>
                <Grade grade={p.grade} />
                <div className="flex-1 min-w-0">
                  <div className="font-display font-semibold text-white uppercase tracking-wide">{p.qb_name}</div>
                  <div className="text-xs font-mono">
                    <span className={teamColor[p.team] ?? 'text-text-secondary'}>{p.team}</span>
                    <span className="text-text-muted">
                      {' '}
                      · {p.season} pick {p.pick}
                    </span>
                  </div>
                </div>
                <Stat value={stat.value} label={stat.label} />
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function HighlightPick({ label, icon, pick, tone }) {
  return (
    <div className={`flex-1 min-w-[14rem] rounded-lg border px-4 py-3 ${tone}`}>
      <div className="text-[11px] font-display uppercase tracking-widest text-text-muted">
        {icon} {label}
      </div>
      <div className="flex items-center gap-3 mt-2">
        <Grade grade={pick.grade} />
        <div className="min-w-0">
          <div className="font-display font-semibold text-white uppercase tracking-wide truncate">{pick.qb_name}</div>
          <div className="text-xs font-mono">
            <span className={teamColor[pick.team] ?? 'text-text-secondary'}>{pick.team}</span>
            <span className="text-text-muted"> · pick {pick.pick}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

// One draft: the steal and the bust up top, then every pick.
export function DraftBoard({ draft }) {
  const graded = draft.picks.filter((p) => p.grade !== 'INC');
  const steal = graded.reduce((best, p) => (!best || p.surplus_per_season > best.surplus_per_season ? p : best), null);
  const bust = graded.reduce((worst, p) => (!worst || p.surplus_per_season < worst.surplus_per_season ? p : worst), null);

  return (
    <section className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
      <SectionHeader
        icon="📋"
        title={draft.season === STARTUP_SEASON ? 'The Startup Draft' : 'The Draft'}
        subtitle={`${draft.picks.length} picks, graded against the typical pick in each slot`}
      />

      {(steal && STEAL_GRADES.has(steal.grade)) || (bust && BUST_GRADES.has(bust.grade)) ? (
        <div className="flex flex-wrap gap-3 px-4 sm:px-6 py-4 border-b border-border-subtle">
          {steal && STEAL_GRADES.has(steal.grade) && (
            <HighlightPick label="Steal of the draft" icon="🕵️" pick={steal} tone="border-gold/30 bg-gold/5" />
          )}
          {bust && BUST_GRADES.has(bust.grade) && (
            <HighlightPick label="Bust of the draft" icon="💥" pick={bust} tone="border-danger/30 bg-danger/5" />
          )}
        </div>
      ) : (
        graded.length === 0 && (
          <p className="px-4 sm:px-6 py-3 border-b border-border-subtle text-text-muted text-sm">
            ⏳ Grades arrive after the Super Bowl, once these picks have a finished season.
          </p>
        )
      )}

      <ol className="divide-y divide-border-subtle">
        {draft.picks.map((p) => (
          <li key={p.pick} className="flex items-start gap-3 px-4 sm:px-6 py-3">
            <span className="font-mono text-sm text-text-muted w-6 shrink-0 pt-1.5 text-right">{p.pick}</span>
            <Grade grade={p.grade} />
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="font-display font-semibold text-white uppercase tracking-wide">{p.qb_name}</span>
                {namesakes.has(p.qb_name) && (
                  <span className="text-[10px] font-display uppercase tracking-widest rounded px-1.5 py-0.5 text-danger bg-danger/10">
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

      <div className="bg-dark-elevated px-4 sm:px-6 py-3 border-t border-border-subtle text-text-muted text-xs font-mono">
        Grades compare points above the league's last starting spot, per finished season, with the median pick in the
        same slot. A+ is 100 or more above the slot, C within 15, F 50 or more below. INC until a season is finished.
      </div>
    </section>
  );
}
