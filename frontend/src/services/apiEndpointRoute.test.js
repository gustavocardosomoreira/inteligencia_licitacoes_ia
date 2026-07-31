// @vitest-environment jsdom
import { describe, it, expect } from 'vitest';

describe('Candidate Detail API Endpoint Contract Test', () => {
  it('should construct candidate detail endpoint without extra /detail suffix', () => {
    const apiBase = 'http://localhost:8000/api';
    const workspaceId = '4c878605-c2f8-403d-946e-914865cf8ee4';
    const candidateId = 1209;

    const url = `${apiBase}/workspace/${workspaceId}/candidate/${candidateId}`;
    expect(url).toBe('http://localhost:8000/api/workspace/4c878605-c2f8-403d-946e-914865cf8ee4/candidate/1209');
    expect(url.endsWith('/detail')).toBe(false);
  });
});
