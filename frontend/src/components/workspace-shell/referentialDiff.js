import { completeDescription, itemParticipates } from '../../store/referentialEditItems';

// Keep exact whitespace and punctuation. Bound the quadratic work for unusually
// long descriptions; the common prefix/suffix still appear only once.
export function wordDiff(before, after) {
  const tokenize = text => text.match(/\s+|[\p{L}\p{M}\p{N}]+|[^\s\p{L}\p{M}\p{N}]/gu) || [];
  const a = tokenize(before), b = tokenize(after), parts = [];
  const push = (kind, text) => {
    if (!text) return;
    if (parts.at(-1)?.kind === kind) parts.at(-1).text += text;
    else parts.push({ kind, text });
  };
  let start = 0, endA = a.length, endB = b.length;
  while (start < endA && start < endB && a[start] === b[start]) push('same', a[start++]);
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
  const m = endA - start, n = endB - start;
  if ((m + 1) * (n + 1) > 1_000_000) {
    push('old', a.slice(start, endA).join(''));
    push('new', b.slice(start, endB).join(''));
  } else {
    const width = n + 1;
    const dp = new Uint32Array((m + 1) * width);
    for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) {
      const k = i * width + j;
      dp[k] = a[start + i] === b[start + j] ? dp[k + width + 1] + 1 : Math.max(dp[k + width], dp[k + 1]);
    }
    let i = 0, j = 0;
    while (i < m || j < n) {
      if (i < m && j < n && a[start + i] === b[start + j]) { push('same', a[start + i++]); j++; }
      else if (i < m && (j === n || dp[(i + 1) * width + j] >= dp[i * width + j + 1])) push('old', a[start + i++]);
      else push('new', b[start + j++]);
    }
  }
  push('same', a.slice(endA).join(''));
  return parts;
}

export const itemFields = ['numero', 'descricao', 'unidade', 'quantidade', 'incluir_na_pesquisa', 'confirmacao_excepcional'];

export function itemText(row, field) {
  if (!row) return '';
  if (field === 'descricao') return completeDescription(row);
  if (field === 'incluir_na_pesquisa') return !itemParticipates(row) ? 'Desativado' : 'Ativo';
  if (field === 'confirmacao_excepcional') return row.confirmacao_excepcional ? 'Sim' : 'Não';
  const raw = String(row[field] ?? '').trim();
  if (field === 'quantidade' && /^[0-9]+(?:[.,][0-9]+)?$/.test(raw)) {
    const value = Number(raw.replace(',', '.'));
    if (Number.isFinite(value)) return value.toLocaleString('pt-BR', { maximumFractionDigits: 20 });
  }
  return raw || '—';
}

export function compareItems(before = [], after = []) {
  const old = new Map(before.map(row => [row.item_key, row]));
  const current = new Map(after.map(row => [row.item_key, row]));
  const rows = after.map(row => ({ item_key: row.item_key, before: old.get(row.item_key), after: row }));
  // Removed rows remain visible in the comparison, near their original neighbours.
  for (let i = before.length - 1; i >= 0; i--) {
    const row = before[i];
    if (current.has(row.item_key)) continue;
    const next = before[i + 1];
    const at = next ? rows.findIndex(entry => entry.item_key === next.item_key) : -1;
    rows.splice(at < 0 ? rows.length : at, 0, { item_key: row.item_key, before: row, after: undefined });
  }
  const oldOrder = before.filter(row => current.has(row.item_key)).map(row => row.item_key);
  const newOrder = after.filter(row => old.has(row.item_key)).map(row => row.item_key);
  const orderChanged = JSON.stringify(oldOrder) !== JSON.stringify(newOrder);
  const compared = rows.map(row => {
    const fields = row.before && row.after ? itemFields.filter(field => itemText(row.before, field) !== itemText(row.after, field)) : [];
    const moved = Boolean(orderChanged && row.before && row.after && oldOrder.indexOf(row.item_key) !== newOrder.indexOf(row.item_key));
    return { ...row, changed: !row.before || !row.after || fields.length > 0 || moved, fieldCount: fields.length };
  });
  const count = compared.reduce((total, row) => total + (!row.before || !row.after ? 1 : row.fieldCount), Number(orderChanged));
  return { rows: compared, count, orderChanged };
}

export const visibleComparisonRows = (rows, shown) => rows.filter(row => shown || row.changed || itemParticipates(row.after || row.before));

// Source membership, not source provenance, is editable. Compare only the
// authorized catalog entries, with original names kept intact.
export function compareSources(catalog, selected) {
  const rows = (catalog || []).map(source => ({ ...source, before: source.selected, after: selected?.includes(source.source_id) ?? source.selected }));
  return { rows: rows.filter(source => source.before || source.after), count: rows.filter(source => source.before !== source.after).length };
}
