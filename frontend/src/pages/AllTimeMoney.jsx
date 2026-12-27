import { Link } from 'react-router-dom';
import { moneyData, moneyYears as years } from '../data/leagueHistory';

export default function AllTimeMoney() {
  const formatMoney = (amount) => {
    if (amount > 0) return `+$${amount}`;
    if (amount < 0) return `-$${Math.abs(amount)}`;
    return '$0';
  };

  const getMoneyColor = (amount) => {
    if (amount > 0) return 'text-success';
    if (amount < 0) return 'text-danger';
    return 'text-text-secondary';
  };

  return (
    <div className="space-y-8">
      {/* Page Header */}
      <div className="text-center">
        <h1 className="font-display text-3xl sm:text-4xl md:text-5xl font-bold text-white tracking-wide uppercase mb-2">
          All-Time Money
        </h1>
        <p className="text-text-secondary font-mono text-sm">
          Historical payouts since 2021
        </p>
      </div>

      {/* Money Table */}
      <div className="bg-dark-surface rounded-lg border border-border-subtle overflow-hidden">
        {/* Header */}
        <div className="bg-success/10 border-b border-success/20 px-3 sm:px-6 py-4">
          <h2 className="font-display text-2xl font-bold text-success uppercase tracking-wide">
            Lifetime Earnings
          </h2>
          <p className="text-text-muted text-sm">Sorted by all-time winnings</p>
        </div>

        {/* Mobile: stacked cards — surfaces per-year values that the table hides */}
        <div className="sm:hidden divide-y divide-border-subtle">
          {moneyData.map((row, idx) => {
            const isFirst = idx === 0;
            const isLast = idx === moneyData.length - 1;

            return (
              <div
                key={row.team}
                className={`px-3 py-3 ${isFirst ? 'bg-success/5' : ''} ${isLast ? 'bg-danger/5' : ''}`}
              >
                <div className="flex items-center gap-3">
                  <span className={`font-display text-base font-bold shrink-0 ${isFirst ? 'text-gold' : isLast ? 'text-danger' : 'text-text-secondary'}`}>
                    {isFirst && '🏆 '}
                    {isLast && '💸 '}
                    #{idx + 1}
                  </span>
                  <span className={`font-display font-semibold uppercase tracking-wide truncate flex-1 min-w-0 ${isFirst ? 'text-gold' : 'text-white'}`}>
                    {row.team}
                  </span>
                  <span className={`font-mono text-lg font-bold shrink-0 ${getMoneyColor(row.allTime)}`}>
                    {formatMoney(row.allTime)}
                  </span>
                </div>
                <div className="flex flex-wrap gap-x-3 gap-y-1 mt-2 text-xs font-mono">
                  {years.map((year) => (
                    <span key={year} className="text-text-muted">
                      {year}{' '}
                      <span className={getMoneyColor(row[year])}>{formatMoney(row[year])}</span>
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </div>

        <div className="hidden sm:block overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-border-subtle bg-dark-elevated">
                <th className="px-2 md:px-3 lg:px-6 py-3 text-left text-xs font-display font-medium text-text-muted uppercase tracking-wider">
                  Rank
                </th>
                <th className="px-2 md:px-3 lg:px-6 py-3 text-left text-xs font-display font-medium text-text-muted uppercase tracking-wider">
                  Team
                </th>
                {years.map((year) => (
                  <th
                    key={year}
                    className="px-2 md:px-3 lg:px-6 py-3 text-right text-xs font-display font-medium text-text-muted uppercase tracking-wider"
                  >
                    {year}
                  </th>
                ))}
                <th className="px-2 md:px-3 lg:px-6 py-3 text-right text-xs font-display font-medium text-text-muted uppercase tracking-wider">
                  All Time
                </th>
              </tr>
            </thead>
            <tbody>
              {moneyData.map((row, idx) => {
                const isFirst = idx === 0;
                const isLast = idx === moneyData.length - 1;

                return (
                  <tr
                    key={row.team}
                    className={`
                      table-row-hover border-b border-border-subtle last:border-b-0
                      ${isFirst ? 'bg-success/5 border-glow-gold' : ''}
                      ${isLast ? 'bg-danger/5' : ''}
                    `}
                  >
                    <td className="px-2 md:px-3 lg:px-6 py-4 whitespace-nowrap">
                      <span className={`font-display text-lg font-bold ${isFirst ? 'text-gold' : isLast ? 'text-danger' : 'text-text-secondary'}`}>
                        {isFirst && '🏆 '}
                        {isLast && '💸 '}
                        #{idx + 1}
                      </span>
                    </td>
                    <td className="px-2 md:px-3 lg:px-6 py-4 whitespace-nowrap">
                      <span className={`font-display font-semibold uppercase tracking-wide ${isFirst ? 'text-gold' : 'text-white'}`}>
                        {row.team}
                      </span>
                    </td>
                    {years.map((year) => (
                      <td
                        key={year}
                        className="px-2 md:px-3 lg:px-6 py-4 whitespace-nowrap text-right"
                      >
                        <span className={`font-mono text-sm font-medium ${getMoneyColor(row[year])}`}>
                          {formatMoney(row[year])}
                        </span>
                      </td>
                    ))}
                    <td className="px-2 md:px-3 lg:px-6 py-4 whitespace-nowrap text-right">
                      <span className={`font-mono text-xl font-bold ${getMoneyColor(row.allTime)}`}>
                        {formatMoney(row.allTime)}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Footer */}
        <div className="bg-dark-elevated px-3 sm:px-6 py-3 border-t border-border-subtle">
          <p className="text-text-muted text-sm font-mono">
            Net winnings across all seasons • Updated after Super Bowl
          </p>
        </div>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap justify-center gap-6 text-sm">
        <div className="flex items-center gap-2">
          <span className="w-3 h-3 rounded-full bg-success"></span>
          <span className="text-text-secondary">Won money</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-3 h-3 rounded-full bg-danger"></span>
          <span className="text-text-secondary">Lost money</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-3 h-3 rounded-full bg-text-muted"></span>
          <span className="text-text-secondary">Break even</span>
        </div>
      </div>

      {/* Pointer to the History page */}
      <Link
        to="/history"
        className="card-hover block bg-dark-surface rounded-lg border border-border-subtle px-3 sm:px-6 py-4 hover:border-gold/40"
      >
        <div className="font-display text-xl font-bold text-white uppercase tracking-wide">
          League History <span className="text-gold">→</span>
        </div>
        <p className="text-text-muted text-sm">
          Every league name, the quarterbacks who earned them, and who paid triple
        </p>
      </Link>
    </div>
  );
}
