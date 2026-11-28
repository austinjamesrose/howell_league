import { useEffect, useState } from 'react';
import { api } from '../services/api';

// Text color for each league team.
export const teamColor = {
  'Team AP': 'text-sky-300',
  'Team Jar-Jar': 'text-emerald-300',
  'Team Mojo': 'text-violet-300',
  'Team BMOC': 'text-orange-300',
  'Team TK': 'text-rose-300',
  'Team Rose': 'text-gold',
};

export function formatPoints(points) {
  const rounded = Math.round(points * 10) / 10;
  return rounded < 0 ? `−${Math.abs(rounded).toFixed(1)}` : rounded.toFixed(1);
}

// Loads every draft once; the History page shares the result across views.
export function useDraftHistory() {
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

  return { drafts, error };
}
