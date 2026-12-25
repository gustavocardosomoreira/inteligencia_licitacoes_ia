export const baseItems = base => base?.criterios?.entry_reference?.itens;
export const completeDescription = row => row.especificacao
  ? `${row.descricao || ''}\n\n${row.especificacao}` : row.descricao || '';

export function editItem(row, field, value) {
  const fields = { ...row };
  delete fields.especificacao;
  return { ...fields, numero: String(row.numero ?? ''), descricao: completeDescription(row), [field]: value };
}

// Keep untouched historical rows byte-equivalent, including split descriptions.
export function proposalItems(rows, originalRows) {
  const original = new Map(originalRows.map(row => [row.item_key, row]));
  return rows.map(row => {
    const prior = original.get(row.item_key);
    if (row === prior) return prior;
    const numero = String(row.numero ?? '').trim();
    const descricao = completeDescription(row).trim();
    const unidade = row.unidade?.trim() || null;
    const raw = String(row.quantidade ?? '').trim();
    const quantidade = raw === '' ? null : Number(raw.replace(',', '.'));
    if (!/^[0-9]+(?:\.[0-9]+)*$/.test(numero) || !descricao || (row.incluir_na_pesquisa !== false && !unidade)
      || (raw && (!/^[0-9]+(?:[.,][0-9]+)?$/.test(raw) || !Number.isFinite(quantidade) || quantidade <= 0))) {
      throw new Error(`Revise a numeração, descrição, unidade e quantidade do item ${numero || 'sem número'}.`);
    }
    const fields = { ...row };
    delete fields.especificacao;
    return { ...fields, numero, descricao, unidade, quantidade };
  });
}

// Conservative section-level comparison. Overlapping changes require an explicit
// resolution; disjoint edits can be rebased without changing protected values.
export function structuredConflicts(session) {
  if (!session.latest) return { items: false, sources: false };
  const previous = session.base.criterios.entry_reference;
  const latest = session.latest.criterios.entry_reference;
  const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  return {
    items: Boolean(session.items && !equal(previous?.itens, latest?.itens)),
    sources: session.selectedSources !== undefined && (!equal(previous?.selected_source_ids, latest?.selected_source_ids)
      || !equal(previous?.source_hashes, latest?.source_hashes) || !equal(previous?.fonte_ids, latest?.fonte_ids)),
  };
}

export function rebaseItems(items, previous, latest) {
  if (!items) return undefined;
  const old = new Map(previous.map(row => [row.item_key, row]));
  const current = new Map(latest.map(row => [row.item_key, row]));
  return items.map(row => row === old.get(row.item_key) ? current.get(row.item_key) : row);
}
