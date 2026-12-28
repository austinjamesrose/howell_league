import { useEffect, useRef, useState } from 'react';

// One fixed color per team, assigned alphabetically so a team keeps its color
// as the standings change. Checked for color blindness on this dark surface.
const TEAM_COLORS = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23'];
const HEIGHT = 260;
const MARGIN = { top: 12, right: 16, bottom: 28, left: 44 };

const niceStep = (span) => [25, 50, 100, 200, 250, 500, 1000].find((s) => span / s <= 5) ?? 2000;

export default function ProjectionChart({ history, squads }) {
  const box = useRef(null);
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState(null); // index into history

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const byName = [...squads].sort((a, b) => a.squad_name.localeCompare(b.squad_name));
  const series = squads.map((squad) => ({
    id: squad.squad_id,
    name: squad.squad_name.replace('Team ', ''),
    color: TEAM_COLORS[byName.indexOf(squad) % TEAM_COLORS.length],
    values: history.map((h) => h.squads[squad.squad_id]?.projected_points),
  }));

  const all = series.flatMap((s) => s.values).filter((v) => v !== undefined);
  const step = niceStep(Math.max(...all) - Math.min(...all));
  const low = Math.floor(Math.min(...all) / step) * step;
  const high = Math.ceil(Math.max(...all) / step) * step;
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => low + i * step);

  const first = history[0].week;
  const last = history[history.length - 1].week;
  const x = (week) => MARGIN.left + ((week - first) / (last - first)) * (width - MARGIN.left - MARGIN.right);
  const y = (value) => HEIGHT - MARGIN.bottom - ((value - low) / (high - low)) * (HEIGHT - MARGIN.top - MARGIN.bottom);
  const labelEvery = Math.ceil(history.length / (width < 500 ? 6 : 18));

  const pointAt = (event) => {
    const position = event.clientX - box.current.getBoundingClientRect().left;
    let nearest = 0;
    history.forEach((h, i) => {
      if (Math.abs(x(h.week) - position) < Math.abs(x(history[nearest].week) - position)) nearest = i;
    });
    setActive(nearest);
  };

  const onKeyDown = (event) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setActive((i) => Math.min(history.length - 1, Math.max(0, (i ?? history.length - 1) + move)));
  };

  const activeX = active === null ? 0 : x(history[active].week);
  const readout = active === null ? [] : [...series].sort((a, b) => b.values[active] - a.values[active]);

  return (
    <div className="px-3 sm:px-6 py-4 border-t border-border-subtle">
      <h3 className="font-display text-sm font-semibold text-white uppercase tracking-wide">
        Projected final points, week by week
      </h3>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 mt-2 mb-1">
        {series.map((s) => (
          <li key={s.id} className="flex items-center gap-1.5 text-xs text-text-secondary">
            <span className="inline-block w-3.5 h-0.5 rounded" style={{ backgroundColor: s.color }} />
            {s.name}
          </li>
        ))}
      </ul>

      <div ref={box} className="relative" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            role="img"
            aria-label="Line chart of each team's projected final points after every week. Use the arrow keys to read a week."
            tabIndex={0}
            className="block focus:outline-none focus-visible:ring-2 focus-visible:ring-gold rounded touch-pan-y"
            onPointerMove={pointAt}
            onPointerDown={pointAt}
            onPointerLeave={() => setActive(null)}
            onFocus={() => setActive((i) => i ?? history.length - 1)}
            onBlur={() => setActive(null)}
            onKeyDown={onKeyDown}
          >
            {ticks.map((t) => (
              <g key={t}>
                <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(t)} y2={y(t)} className="stroke-border-subtle" />
                <text x={MARGIN.left - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize="11" className="fill-text-secondary">
                  {t.toLocaleString()}
                </text>
              </g>
            ))}
            {history.map((h, i) => (history.length - 1 - i) % labelEvery === 0 && (
              <text key={h.week} x={x(h.week)} y={HEIGHT - 8} textAnchor="middle" fontSize="11" className="fill-text-secondary">
                {h.week}
              </text>
            ))}
            {active !== null && (
              <line x1={activeX} x2={activeX} y1={MARGIN.top} y2={HEIGHT - MARGIN.bottom} className="stroke-text-secondary" />
            )}
            {series.map((s) => (
              <g key={s.id}>
                <polyline
                  points={history.map((h, i) => `${x(h.week)},${y(s.values[i])}`).join(' ')}
                  fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
                />
                <circle
                  cx={x(history[active ?? history.length - 1].week)} cy={y(s.values[active ?? history.length - 1])}
                  r="4" fill={s.color} className="stroke-dark-surface" strokeWidth="2"
                />
              </g>
            ))}
          </svg>
        )}
        {active !== null && (
          <div
            className="absolute top-0 z-10 pointer-events-none bg-dark-elevated border border-border rounded-md px-3 py-2 text-xs shadow-lg"
            style={activeX > width / 2 ? { right: width - activeX + 10 } : { left: activeX + 10 }}
          >
            <div className="text-text-secondary mb-1">After week {history[active].week}</div>
            {readout.map((s) => (
              <div key={s.id} className="flex items-center gap-2 whitespace-nowrap">
                <span className="inline-block w-3 h-0.5 rounded" style={{ backgroundColor: s.color }} />
                <span className="font-mono font-semibold text-white">{s.values[active].toFixed(0)}</span>
                <span className="text-text-secondary">{s.name}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <details className="mt-2 text-xs text-text-secondary">
        <summary className="cursor-pointer hover:text-white">Show as table</summary>
        <div className="overflow-x-auto mt-2">
          <table className="font-mono">
            <thead>
              <tr>
                <th className="pr-4 py-1 text-left font-normal">Week</th>
                {series.map((s) => <th key={s.id} className="px-2 py-1 text-right font-normal whitespace-nowrap">{s.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {history.map((h, i) => (
                <tr key={h.week}>
                  <td className="pr-4 py-1">{h.week}</td>
                  {series.map((s) => <td key={s.id} className="px-2 py-1 text-right text-white">{s.values[i]?.toFixed(0)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
