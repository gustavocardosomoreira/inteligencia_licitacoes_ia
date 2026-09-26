/**
 * Generates the official PNCP portal URL for a given procurement/edital.
 * Expected portal URL format: https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}
 * 
 * Example:
 *  Input: "91553966000101-1-000052/2026"
 *  Output: "https://pncp.gov.br/app/editais/91553966000101/2026/52"
 */
export function getPncpEditalUrl(cand) {
  if (!cand) return null;

  // Direct link override if available from API
  const directLink = typeof cand === 'object' ? (cand.link_sistema_origem || cand.linkSistemaOrigem) : null;
  if (directLink && typeof directLink === 'string' && directLink.startsWith('http')) {
    return directLink;
  }

  const pncpId = (typeof cand === 'string' ? cand : (cand.numero_controle_pncp || cand.pncp_id || '')) || '';
  const trimmed = pncpId.trim();
  if (!trimmed) return null;

  // Standard PNCP ID pattern: CNPJ(14 digits) - TIPO(digit) - SEQUENCIAL(digits) / ANO(4 digits)
  // e.g., "91553966000101-1-000052/2026" -> cnpj: "91553966000101", sequencial: 52, ano: "2026"
  const match = trimmed.match(/^(\d{14})-\d+-0*(\d+)\/(\d{4})$/);
  if (match) {
    const cnpj = match[1];
    const sequencial = parseInt(match[2], 10);
    const ano = match[3];
    return `https://pncp.gov.br/app/editais/${cnpj}/${ano}/${sequencial}`;
  }

  // Fallback splitting logic if dash count or format varies slightly
  if (trimmed.includes('/')) {
    const parts = trimmed.split('/');
    if (parts.length === 2 && parts[1].length === 4) {
      const ano = parts[1];
      const prefixParts = parts[0].split('-');
      if (prefixParts.length >= 3 && prefixParts[0].length === 14) {
        const cnpj = prefixParts[0];
        const sequencial = parseInt(prefixParts[prefixParts.length - 1], 10);
        if (!isNaN(sequencial)) {
          return `https://pncp.gov.br/app/editais/${cnpj}/${ano}/${sequencial}`;
        }
      }
    }
  }

  // Generic fallback if not matched by standard patterns
  return `https://pncp.gov.br/app/editais/${trimmed}`;
}
