export function resolveApiBase({
  isProduction = import.meta.env?.PROD,
  configuredUrl = import.meta.env?.VITE_API_URL,
} = {}) {
  // Production is served by Nginx, which owns the /api reverse proxy. Keeping
  // this relative prevents a stale build-time URL from bypassing that proxy.
  if (isProduction) {
    return '/api';
  }

  return configuredUrl || '/api';
}

export const API_BASE = resolveApiBase();
