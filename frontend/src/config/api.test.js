import { describe, expect, it } from 'vitest';
import { resolveApiBase } from './api';

describe('API base URL', () => {
  it('always uses the same-origin Nginx proxy in production', () => {
    expect(resolveApiBase({
      isProduction: true,
      configuredUrl: 'https://stale-backend.example/api',
    })).toBe('/api');
  });

  it('allows an API override during local development', () => {
    expect(resolveApiBase({
      isProduction: false,
      configuredUrl: 'http://localhost:8000/api',
    })).toBe('http://localhost:8000/api');
  });
});
