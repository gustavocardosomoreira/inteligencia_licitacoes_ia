// @vitest-environment jsdom
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WorkspaceAnalysisCriteria } from './WorkspaceAnalysisCriteria';
import { useWorkspaceAnalysisCriteria } from '../../hooks/useWorkspaceAnalysisCriteria';

const url = '/api/workspace/ws-1/analysis-criteria';
const response = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });
const current = { version: 2, text: 'Aceitar até cinco paradas.' };
const button = name => screen.getByRole('button', { name });
const field = () => screen.getByRole('textbox', { name: 'Texto dos critérios' });
function Editor({ refreshKey }) {
  const criteria = useWorkspaceAnalysisCriteria('ws-1', { refreshKey });
  return <WorkspaceAnalysisCriteria criteria={criteria} />;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('reads and edits the current criteria using the displayed version', async () => {
  const next = { version: 3, text: 'Aceitar até seis paradas.' };
  const fetch = vi.fn().mockResolvedValueOnce(response(current)).mockResolvedValueOnce(response(next));
  vi.stubGlobal('fetch', fetch);
  render(<Editor />);
  await screen.findByText(current.text);
  expect(fetch.mock.calls[0][0]).toBe(url);
  fireEvent.click(button('Editar critérios'));
  expect(field().value).toBe(current.text);
  fireEvent.change(field(), { target: { value: next.text } });
  fireEvent.click(button('Salvar critérios'));
  expect(await screen.findByText(next.text)).toBeDefined();
  expect(fetch.mock.calls[1][0]).toBe(url);
  expect(fetch.mock.calls[1][1].method).toBe('PUT');
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ text: next.text, expected_version: 2 });
});

it('clears the criteria when the empty draft is saved', async () => {
  const fetch = vi.fn().mockResolvedValueOnce(response(current))
    .mockResolvedValueOnce(response({ version: 3, text: '' }));
  vi.stubGlobal('fetch', fetch);
  render(<Editor />);
  await screen.findByText(current.text);
  fireEvent.click(button('Editar critérios'));
  fireEvent.click(button('Limpar texto'));
  expect(field().value).toBe('');
  expect(fetch).toHaveBeenCalledTimes(1);
  fireEvent.click(button('Salvar critérios'));
  expect(await screen.findByRole('button', { name: 'Adicionar critérios de análise' })).toBeDefined();
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ text: '', expected_version: 2 });
});

it('keeps the draft and lets the user review the current version before retrying a conflict', async () => {
  const changed = { version: 3, text: 'Comparar somente contratos anuais.' };
  const draft = 'Aceitar até seis paradas.';
  const fetch = vi.fn().mockResolvedValueOnce(response(current))
    .mockResolvedValueOnce(response({ detail: { current: changed } }, 409))
    .mockResolvedValueOnce(response({ version: 4, text: draft }));
  vi.stubGlobal('fetch', fetch);
  render(<Editor />);
  await screen.findByText(current.text);
  fireEvent.click(button('Editar critérios'));
  fireEvent.change(field(), { target: { value: draft } });
  fireEvent.click(button('Salvar critérios'));
  expect(await screen.findByText(changed.text)).toBeDefined();
  expect(screen.getByRole('alert').textContent).toContain('Os critérios mudaram');
  expect(field().value).toBe(draft);
  expect(button('Salvar critérios').disabled).toBe(true);

  fireEvent.click(button('Usar versão vigente como base'));
  expect(field().value).toBe(draft);
  expect(fetch).toHaveBeenCalledTimes(2);
  fireEvent.click(button('Salvar critérios'));
  expect(await screen.findByText(draft)).toBeDefined();
  expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({ text: draft, expected_version: 3 });
});

it('re-reads the canonical criteria and recovers from a failed read', async () => {
  const changed = { version: 3, text: 'Critério salvo pelo Maestro.' };
  const fetch = vi.fn().mockResolvedValueOnce(response(current))
    .mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValueOnce(response(changed));
  vi.stubGlobal('fetch', fetch);
  const { rerender } = render(<Editor refreshKey="conversation-1" />);
  await screen.findByText(current.text);
  rerender(<Editor refreshKey="conversation-2" />);
  expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar');
  fireEvent.click(button('Recarregar critérios'));
  expect(await screen.findByText(changed.text)).toBeDefined();
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([url, url, url]);
});

it('keeps the draft available when the save response is lost', async () => {
  const next = { version: 3, text: 'Aceitar até seis paradas.' };
  const fetch = vi.fn().mockResolvedValueOnce(response(current))
    .mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValueOnce(response(next));
  vi.stubGlobal('fetch', fetch);
  render(<Editor />);
  await screen.findByText(current.text);
  fireEvent.click(button('Editar critérios'));
  fireEvent.change(field(), { target: { value: next.text } });
  fireEvent.click(button('Salvar critérios'));
  expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível confirmar o salvamento');
  expect(field().value).toBe(next.text);
  fireEvent.click(button('Salvar critérios'));
  expect(await screen.findByText(next.text)).toBeDefined();
  expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);
});

it('preserves the draft on refresh and requires acknowledging a newer version before saving', async () => {
  const changed = { version: 3, text: 'Novo critério da outra conversa.' };
  const fetch = vi.fn().mockResolvedValueOnce(response(current)).mockResolvedValueOnce(response(changed));
  vi.stubGlobal('fetch', fetch);
  const { rerender } = render(<Editor refreshKey="conversation-1" />);
  await screen.findByText(current.text);
  fireEvent.click(button('Editar critérios'));
  fireEvent.change(field(), { target: { value: 'Rascunho local' } });

  rerender(<Editor refreshKey="conversation-2" />);
  await screen.findByText(changed.text);
  expect(field().value).toBe('Rascunho local');
  expect(button('Salvar critérios').disabled).toBe(true);
  expect(fetch).toHaveBeenCalledTimes(2);

  fireEvent.click(button('Cancelar'));
  expect(screen.queryByRole('textbox')).toBeNull();
  expect(screen.getByText(changed.text)).toBeDefined();
});
