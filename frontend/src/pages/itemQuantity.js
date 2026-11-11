export function parseItemQuantity(raw) {
  const text = String(raw ?? '').trim();
  if (!text) return null;
  const value = Number(text.replace(',', '.'));
  if (!/^\d+(?:[,.]\d+)?$/.test(text) || !Number.isFinite(value) || value <= 0) {
    throw new Error('Informe uma quantidade válida maior que zero.');
  }
  return value;
}
