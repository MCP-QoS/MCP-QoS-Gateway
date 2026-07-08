// backend config

export const getApiBaseUrl = () => {
  // Rely on Vite's proxy for /api and /ws
  return '';
};

export const getWsBaseUrl = () => {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}`;
};
