import { describe, expect, it } from 'vitest';
import { computeVisibleEditalStatistics } from './workspaceStatistics';

describe('computeVisibleEditalStatistics', () => {
  it('uses homologated value first and falls back to estimated value', () => {
    const result = computeVisibleEditalStatistics([
      { valor_homologado: 100, valor_estimado: 140, sigiloso: false },
      { valor_homologado: null, valor_estimado: 300, sigiloso: false },
      { valor_homologado: 500, valor_estimado: 510, sigiloso: false },
    ]);

    expect(result).toMatchObject({
      n: 3,
      homologatedCount: 2,
      estimatedCount: 1,
      mean: 300,
      median: 300,
      min: 100,
      max: 500,
    });
  });

  it('excludes secret, null and non-numeric values from the sample', () => {
    const result = computeVisibleEditalStatistics([
      { valor_homologado: 900, valor_estimado: 800, sigiloso: true },
      { valor_homologado: null, valor_estimado: null, sigiloso: false },
      { valor_homologado: undefined, valor_estimado: undefined, sigiloso: false },
      { valor_homologado: '1200', valor_estimado: null, sigiloso: false },
      { valor_homologado: null, valor_estimado: 200, sigiloso: false },
    ]);

    expect(result).toMatchObject({
      n: 1,
      homologatedCount: 0,
      estimatedCount: 1,
      secretCount: 1,
      missingCount: 3,
      mean: 200,
      median: 200,
      min: 200,
      max: 200,
    });
  });

  it('returns an honest empty sample when no usable values exist', () => {
    expect(computeVisibleEditalStatistics([
      { valor_homologado: 10, valor_estimado: 20, sigiloso: true },
      { valor_homologado: null, valor_estimado: null, sigiloso: false },
    ])).toEqual({
      n: 0,
      homologatedCount: 0,
      estimatedCount: 0,
      secretCount: 1,
      missingCount: 1,
      mean: null,
      median: null,
      min: null,
      max: null,
    });
  });
});
