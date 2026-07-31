// @vitest-environment jsdom
import { describe, it, expect } from 'vitest';

describe('Viewport Stability & In-Place Candidate Hydration (TDD)', () => {
  it('should detect when candidate update is in-place (same IDs order) vs list reorder', () => {
    const prevIds = '101,102,103';

    // In-place property update (metadata_json populated, same candidate sequence)
    const inPlaceUpdatedCandidates = [
      { id: 101, metadata_json: '{"itens":[]}' },
      { id: 102, metadata_json: null },
      { id: 103, metadata_json: '{"itens":[]}' }
    ];
    const newInPlaceIds = inPlaceUpdatedCandidates.map(c => c.id).join(',');
    const isInPlaceUpdate = prevIds === newInPlaceIds;

    expect(isInPlaceUpdate).toBe(true);

    // List reorder / filter change
    const reorderedCandidates = [
      { id: 102, metadata_json: null },
      { id: 101, metadata_json: '{"itens":[]}' }
    ];
    const newReorderedIds = reorderedCandidates.map(c => c.id).join(',');
    const isReorderedUpdate = prevIds === newReorderedIds;

    expect(isReorderedUpdate).toBe(false);
  });
});
