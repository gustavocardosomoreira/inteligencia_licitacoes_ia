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

export function getPncpAtaUrl(ata) {
  if (!ata) return null;
  if (typeof ata === 'object' && typeof ata.pncp_url === 'string' && ata.pncp_url.startsWith('http')) {
    return ata.pncp_url;
  }
  const raw = typeof ata === 'string'
    ? ata
    : (ata.ata_pncp_id || ata.numero_controle_pncp_ata || '');
  const match = String(raw || '').trim().match(/^(\d{14})-\d+-0*(\d+)\/(\d{4})-0*(\d+)$/);
  if (!match) return null;
  return `https://pncp.gov.br/atas/${match[1]}/${match[3]}/${parseInt(match[2], 10)}/${parseInt(match[4], 10)}`;
}

export function getSourceSystemUrl(entity) {
  if (!entity || typeof entity !== 'object') return null;
  const value = entity.source_url || entity.link_sistema_origem || entity.linkSistemaOrigem;
  return typeof value === 'string' && value.startsWith('http') ? value : null;
}
