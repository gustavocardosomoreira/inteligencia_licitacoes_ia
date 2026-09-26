function responseType(response) {
  return response.headers?.get?.('content-type')?.toLowerCase() || '';
}

function nonJsonMessage(response, context) {
  return `${context}: resposta não-JSON (HTTP ${response.status}). `
    + 'Verifique se o backend está ativo e se o proxy da API está configurado.';
}

export async function readJson(response, context = 'API') {
  if (!responseType(response).includes('application/json')) {
    throw new Error(nonJsonMessage(response, context));
  }

  try {
    return await response.json();
  } catch {
    throw new Error(`${context}: resposta JSON inválida (HTTP ${response.status}).`);
  }
}

export async function responseErrorMessage(response, fallback) {
  if (!responseType(response).includes('application/json')) {
    return nonJsonMessage(response, fallback);
  }

  try {
    const payload = await response.json();
    return payload?.detail || fallback;
  } catch {
    return `${fallback} (HTTP ${response.status}; resposta JSON inválida).`;
  }
}
