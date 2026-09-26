import { describe, expect, it } from 'vitest';
import { readJson, responseErrorMessage } from './httpResponse';

describe('HTTP response parsing', () => {
  it('reports a non-JSON gateway response without exposing JSON.parse', async () => {
    const response = new Response('<html>Bad Gateway</html>', {
      status: 502,
      headers: { 'Content-Type': 'text/html' },
    });

    const message = await responseErrorMessage(
      response,
      'Falha ao salvar o provedor de LLM',
    );

    expect(message).toContain('Falha ao salvar o provedor de LLM');
    expect(message).toContain('HTTP 502');
    expect(message).toContain('resposta não-JSON');
    expect(message).not.toContain('JSON.parse');
  });

  it('rejects a successful HTML fallback as an invalid API response', async () => {
    const response = new Response('<!doctype html><title>Frontend</title>', {
      status: 200,
      headers: { 'Content-Type': 'text/html' },
    });

    await expect(readJson(response, 'Lista de provedores')).rejects.toThrow(
      'Lista de provedores: resposta não-JSON (HTTP 200)',
    );
  });

  it('uses a JSON API detail when one is available', async () => {
    const response = new Response(JSON.stringify({ detail: 'Modelo inválido' }), {
      status: 422,
      headers: { 'Content-Type': 'application/json' },
    });

    await expect(responseErrorMessage(response, 'Falha ao salvar')).resolves.toBe(
      'Modelo inválido',
    );
  });
});
