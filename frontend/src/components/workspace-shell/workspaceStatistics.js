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

    const homologated = Number.isFinite(row?.valor_homologado)
      ? row.valor_homologado
      : null;
    const estimated = Number.isFinite(row?.valor_estimado)
      ? row.valor_estimado
      : null;

    if (homologated !== null) {
      values.push(homologated);
      homologatedCount += 1;
    } else if (estimated !== null) {
      values.push(estimated);
      estimatedCount += 1;
    } else {
      missingCount += 1;
    }
  }

  return {
    values: values.sort((a, b) => a - b),
    homologatedCount,
    estimatedCount,
    secretCount,
    missingCount,
  };
}

export function visibleEditalValues(rows = []) {
  return collectVisibleEditalStatistics(rows).values;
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
  const median = n % 2 === 0
    ? (sorted[middle - 1] + sorted[middle]) / 2
    : sorted[middle];

  return {
    n,
    homologatedCount,
    estimatedCount,
    secretCount,
    missingCount,
    mean: sorted.reduce((sum, value) => sum + value, 0) / n,
    median,
    min: sorted[0],
    max: sorted[n - 1],
  };
}
