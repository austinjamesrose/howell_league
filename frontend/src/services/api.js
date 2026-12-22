const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

// Helper to handle API responses with proper error checking
const handleResponse = async (response) => {
  if (!response.ok) {
    const error = await response.text();
    throw new Error(`API Error ${response.status}: ${error || response.statusText}`);
  }
  return response.json();
};

// The admin page stores the admin password here after a successful login.
export const ADMIN_PASSWORD_KEY = 'adminPassword';

// Admin endpoints require the admin password as a bearer token.
const adminPost = async (path, body) => {
  const headers = {
    Authorization: `Bearer ${sessionStorage.getItem(ADMIN_PASSWORD_KEY) || ''}`,
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) {
    // Stale or wrong password: force a fresh login on the next visit.
    sessionStorage.removeItem(ADMIN_PASSWORD_KEY);
  }
  return handleResponse(response);
};

export const api = {
  // Standings
  getStandings: async (season = 2026) => {
    const response = await fetch(`${API_BASE_URL}/api/standings/?season=${season}`);
    return handleResponse(response);
  },

  getWorstQB: async (season = 2026) => {
    const response = await fetch(`${API_BASE_URL}/api/standings/worst-qb/?season=${season}`);
    return handleResponse(response);
  },

  // Simulated end-of-season totals and standings
  getProjections: async (season = 2026) => {
    const response = await fetch(`${API_BASE_URL}/api/projections/?season=${season}`);
    return handleResponse(response);
  },

  // Squads
  getSquads: async (season = 2026) => {
    const response = await fetch(`${API_BASE_URL}/api/squads/?season=${season}`);
    return handleResponse(response);
  },

  getSquadRoster: async (squadId) => {
    const response = await fetch(`${API_BASE_URL}/api/squads/${squadId}/roster/`);
    return handleResponse(response);
  },

  // League history
  getDraftHistory: async () => {
    const response = await fetch(`${API_BASE_URL}/api/history/drafts/`);
    return handleResponse(response);
  },

  // Quarterbacks
  getQuarterbacks: async (season = 2026) => {
    const response = await fetch(`${API_BASE_URL}/api/quarterbacks/?season=${season}`);
    return handleResponse(response);
  },

  getQuarterbackDetails: async (qbId) => {
    const response = await fetch(`${API_BASE_URL}/api/quarterbacks/${qbId}/`);
    return handleResponse(response);
  },

  // Admin
  addWeeklyStat: (statData) => adminPost('/api/admin/weekly-stats/', statData),

  addBonus: (bonusData) => adminPost('/api/admin/bonuses/', bonusData),

  addPlayoffAppearance: (playoffData) => adminPost('/api/admin/playoffs/', playoffData),

  syncNFLStats: (season = 2026) => adminPost(`/api/admin/sync-stats/?season=${season}`),

  syncQBWins: (season = 2026) => adminPost(`/api/admin/sync-wins/?season=${season}`),

  syncPlayoffs: (season = 2026) => adminPost(`/api/admin/sync-playoffs/?season=${season}`),

  syncProjections: (season = 2026) => adminPost(`/api/admin/sync-projections/?season=${season}`),

  seedAwards: (season = 2026) => adminPost(`/api/admin/seed-awards/?season=${season}`),
};
