import { describe, it, expect } from 'vitest';
import { getPncpEditalUrl } from './pncpUrl.js';

describe('getPncpEditalUrl', () => {
  it('correctly parses raw numero_controle_pncp to official PNCP URL structure', () => {
    const input = '91553966000101-1-000052/2026';
    const expected = 'https://pncp.gov.br/app/editais/91553966000101/2026/52';
    expect(getPncpEditalUrl(input)).toBe(expected);
  });

  it('correctly handles candidate object with numero_controle_pncp', () => {
    const candidate = {
      numero_controle_pncp: '04629697000115-1-000125/2025',
    };
    const expected = 'https://pncp.gov.br/app/editais/04629697000115/2025/125';
    expect(getPncpEditalUrl(candidate)).toBe(expected);
  });

  it('respects direct link_sistema_origem when provided', () => {
    const candidate = {
      numero_controle_pncp: '91553966000101-1-000052/2026',
      link_sistema_origem: 'https://comprasnet.gov.br/edital/12345'
    };
    expect(getPncpEditalUrl(candidate)).toBe('https://comprasnet.gov.br/edital/12345');
  });

  it('returns null for empty or invalid inputs', () => {
    expect(getPncpEditalUrl(null)).toBeNull();
    expect(getPncpEditalUrl('')).toBeNull();
    expect(getPncpEditalUrl({})).toBeNull();
  });
});
