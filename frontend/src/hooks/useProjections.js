import { useEffect, useState } from 'react';
import { api } from '../services/api';

// Projections for a season, or null while loading, if the season has none, or
// if they can't be loaded. Pass no season to wait. The actual scores never wait on them.
export function useProjections(season) {
  const [loaded, setLoaded] = useState({ season: null, data: null });

  useEffect(() => {
    if (!season) return undefined;
    let current = true;
    api.getProjections(season)
      .then((data) => current && setLoaded({ season, data: data.week === null ? null : data }))
      .catch((err) => console.error('Failed to load projections:', err));
    return () => { current = false; };
  }, [season]);

  return loaded.season === season ? loaded.data : null;
}
