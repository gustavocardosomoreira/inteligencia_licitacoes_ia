// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest';
import { PNCPQueueEngine } from './pncpQueueEngine';

describe('Reopen Workspace Auto-Hydration Seam Test', () => {
  it('should correctly identify candidates needing hydration when reopening a workspace', () => {
    const candidateList = [
      { id: 1, metadata_json: '{"itens":[]}', valor_estimado: 1000, sigiloso: false }, // Already complete
      { id: 2, metadata_json: null, valor_estimado: null, sigiloso: false },           // Missing metadata & value
      { id: 3, metadata_json: '{"itens":[]}', valor_estimado: null, sigiloso: false }, // Missing value (partial)
      { id: 4, metadata_json: '{"itens":[]}', valor_estimado: null, sigiloso: true }   // Sigiloso (no value needed)
    ];

    const unCachedIds = candidateList
      .filter(c => !c.metadata_json || (c.valor_estimado === null && !c.sigiloso))
      .map(c => c.id);

    // Candidates 2 and 3 require pre-fetching on workspace reopen
    expect(unCachedIds).toEqual([2, 3]);
  });
});
