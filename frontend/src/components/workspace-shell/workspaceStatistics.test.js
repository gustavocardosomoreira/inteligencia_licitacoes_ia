import { describe, expect, it } from 'vitest';
import { computeVisibleEditalStatistics, countEditalPriceRanges, editalPriceRange } from './workspaceStatistics';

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

  it('keeps summary values finite for equal extreme values', () => {
    const value = Number.MAX_VALUE;
    expect(computeVisibleEditalStatistics([{ valor_homologado: value }, { valor_homologado: value }]))
      .toMatchObject({ n: 2, mean: value, median: value, min: value, max: value });
  });
});

describe('edital price ranges', () => {
  it.each([
    [-0.01, 'negative'], [0, 'zero'], [0.01, '10k'], [10_000, '10k'], [10_000.01, '100k'],
    [100_000, '100k'], [100_000.01, '1m'], [1_000_000, '1m'], [1_000_000.01, 'over-1m'],
  ])('allocates %s to exactly one range', (amount, expected) => {
    expect(editalPriceRange({ valor_homologado: amount })).toBe(expected);
  });

  it('uses the same admissible value as the statistics for range counts', () => {
    const rows = [
      { valor_homologado: 0, valor_estimado: 200_000 },
      { valor_homologado: Infinity, valor_estimado: 200_000 },
      { valor_homologado: 200_000, sigiloso: true },
      { valor_homologado: null },
    ];
    expect(countEditalPriceRanges(rows).map(range => range.count)).toEqual([0, 1, 0, 0, 1, 0]);
  });
});
