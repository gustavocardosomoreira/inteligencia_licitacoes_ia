export const EDITAL_PRICE_RANGES = [
  { id: 'negative', label: 'Negativos', description: 'Abaixo de R$ 0', max: null },
  { id: 'zero', label: 'R$ 0', description: 'R$ 0', max: 0 },
  { id: '10k', label: 'Até R$ 10 mil', description: 'Acima de R$ 0 até R$ 10 mil', max: 10_000 },
  { id: '100k', label: 'R$ 10–100 mil', description: 'Acima de R$ 10 mil até R$ 100 mil', max: 100_000 },
  { id: '1m', label: 'R$ 100 mil–1 mi', description: 'Acima de R$ 100 mil até R$ 1 milhão', max: 1_000_000 },
  { id: 'over-1m', label: 'Acima de R$ 1 mi', description: 'Acima de R$ 1 milhão', max: Infinity },
];

function editalValue(row) {
  if (row?.sigiloso === true) return null;
  if (Number.isFinite(row?.valor_homologado)) return { amount: row.valor_homologado, source: 'homologated' };
  if (Number.isFinite(row?.valor_estimado)) return { amount: row.valor_estimado, source: 'estimated' };
  return null;
}

export function editalPriceRange(row) {
  const value = editalValue(row);
  if (!value) return null;
  if (value.amount < 0) return 'negative';
  return EDITAL_PRICE_RANGES.find(({ max }) => max !== null && value.amount <= max).id;
}

export function countEditalPriceRanges(rows = []) {
  const counts = new Map(EDITAL_PRICE_RANGES.map(({ id }) => [id, 0]));
  for (const row of rows ?? []) {
    const range = editalPriceRange(row);
    if (range !== null) counts.set(range, counts.get(range) + 1);
  }
  return EDITAL_PRICE_RANGES.map(range => ({ ...range, count: counts.get(range.id) }));
}

function collectVisibleEditalStatistics(rows = []) {
  const values = [];
  let homologatedCount = 0;
  let estimatedCount = 0;
  let secretCount = 0;
  let missingCount = 0;

  for (const row of Array.isArray(rows) ? rows : []) {
    if (row?.sigiloso === true) {
      secretCount += 1;
      continue;
    }

    const value = editalValue(row);
    if (!value) {
      missingCount += 1;
      continue;
    }
    values.push(value.amount);
    if (value.source === 'homologated') homologatedCount += 1;
    else estimatedCount += 1;
  }

  return {
    values: values.sort((a, b) => a - b),
    homologatedCount,
    estimatedCount,
    secretCount,
    missingCount,
  };
}

export function computeVisibleEditalStatistics(rows = []) {
  const {
    values: sorted,
    homologatedCount,
    estimatedCount,
    secretCount,
    missingCount,
  } = collectVisibleEditalStatistics(rows);

  const n = sorted.length;
  if (n === 0) {
    return {
      n: 0,
      homologatedCount,
      estimatedCount,
      secretCount,
      missingCount,
      mean: null,
      median: null,
      min: null,
      max: null,
    };
  }

  const middle = Math.floor(n / 2);
  const middleSum = sorted[middle - 1] + sorted[middle];
  const median = n % 2 !== 0 ? sorted[middle] : Number.isFinite(middleSum)
    ? middleSum / 2
    : sorted[middle - 1] / 2 + sorted[middle] / 2;
  const sum = sorted.reduce((total, value) => total + value, 0);
  const scale = Math.max(Math.abs(sorted[0]), Math.abs(sorted[n - 1]));
  const mean = Number.isFinite(sum)
    ? sum / n
    : (sorted.reduce((total, value) => total + value / scale, 0) / n) * scale;

  return {
    n,
    homologatedCount,
    estimatedCount,
    secretCount,
    missingCount,
    mean,
    median,
    min: sorted[0],
    max: sorted[n - 1],
  };
}
