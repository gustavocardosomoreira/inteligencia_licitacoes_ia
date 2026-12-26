export const baseItems = base => base?.criterios?.entry_reference?.itens;
export const itemParticipates = row => Boolean(row.incluir_na_pesquisa === undefined
  ? row.pesquisar ?? true : row.incluir_na_pesquisa);
export const completeDescription = row => row.especificacao
  ? `${row.descricao || ''}\n\n${row.especificacao}` : row.descricao || '';

export function editItem(row, field, value) {
  const fields = { ...row };
  delete fields.especificacao;
  return { ...fields, numero: String(row.numero ?? ''), descricao: completeDescription(row), [field]: value };
}

// Keep untouched historical rows byte-equivalent, including split descriptions.
export function prepareMaestroItems(originalRows, proposed, newKey) {
  if (!Array.isArray(originalRows) || originalRows.some(row => typeof row.item_key !== 'string' || !row.item_key.trim())) {
    throw new Error('A revisão-base não possui identidades editáveis de itens.');
  }
  const original = new Map(originalRows.map(row => [row.item_key, row]));
  if (original.size !== originalRows.length) throw new Error('Identidades de itens duplicadas na revisão-base.');
  const used = new Set();
  const rows = proposed.map(item => {
    const { numero, descricao, unidade, quantidade } = item;
    const editable = { numero, descricao, unidade, quantidade };
    if (item.item_key === null) return { ...editable, item_key: newKey(), incluir_na_pesquisa: true, source_refs: [], base_oficial: null, confirmacao_excepcional: false };
    const prior = original.get(item.item_key);
    if (!prior || used.has(item.item_key)) throw new Error('Identidade de item inexistente ou duplicada na revisão-base.');
    if (!itemParticipates(prior)) throw new Error('A proposta só pode alterar itens ativos da revisão-base.');
    used.add(item.item_key);
    const fields = {
      numero: String(prior.numero ?? ''), descricao: completeDescription(prior), unidade: prior.unidade ?? null,
      quantidade: prior.quantidade ?? null,
    };
    // The complete editable projection may include rows the user never asked to change.
    // Retain those exact rows, including legacy split descriptions and provenance.
    if (Object.keys(fields).every(field => fields[field] === item[field])) return prior;
    return { ...editItem(prior, 'descricao', item.descricao), ...editable };
  });
  let activeIndex = 0;
  const completeRows = originalRows.flatMap(row => {
    if (!itemParticipates(row)) return [row];
    return activeIndex < rows.length ? [rows[activeIndex++]] : [];
  });
  completeRows.push(...rows.slice(activeIndex));
  const normalized = proposalItems(completeRows, originalRows);
  if (normalized.some(row => row !== original.get(row.item_key) && row.base_oficial != null && itemParticipates(row) && !row.confirmacao_excepcional)) {
    throw new Error('A inclusão de item com base oficial exige confirmação excepcional prévia.');
  }
  return normalized.every((row, index) => row === originalRows[index]) && normalized.length === originalRows.length ? undefined : normalized;
}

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
    if (!/^[0-9]+(?:\.[0-9]+)*$/.test(numero) || !descricao || (itemParticipates(row) && !unidade)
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
