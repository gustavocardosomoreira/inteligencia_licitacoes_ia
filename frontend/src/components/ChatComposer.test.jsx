// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatComposer from './ChatComposer';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalSearchBrowserReferences = useWorkspaceStore.getState().searchBrowserReferences;

afterEach(() => {
  cleanup();
  useWorkspaceStore.setState({
    currentWorkspace: null,
    candidates: [],
    searchBrowserReferences: originalSearchBrowserReferences,
  });
});

describe('ChatComposer draft seam', () => {
  it('keeps a local draft and submits it without a parent-controlled value', () => {
    const onSubmit = vi.fn();

    render(
      <ChatComposer
        handleSendMessage={onSubmit}
        isRunning={false}
        analysisStatus="idle"
      />
    );

    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    fireEvent.change(input, { target: { value: 'buscar atas de registro de preço' } });
    fireEvent.submit(input.closest('form'));

    expect(onSubmit).toHaveBeenCalledWith('buscar atas de registro de preço');
    expect(input.value).toBe('');
  });

  it('restores a draft retained by the shell when the composer remounts', () => {
    const draftRef = { current: 'continuar pesquisa' };

    render(
      <ChatComposer
        handleSendMessage={vi.fn()}
        isRunning={false}
        analysisStatus="idle"
        draftRef={draftRef}
      />
    );

    expect(screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)').value)
      .toBe('continuar pesquisa');
  });

  it('does not rerender the shell when the user types', () => {
    let shellRenderCount = 0;

    function ShellHarness() {
      shellRenderCount += 1;

      return (
        <ChatComposer
          handleSendMessage={vi.fn()}
          isRunning={false}
          analysisStatus="idle"
        />
      );
    }

    render(<ShellHarness />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    fireEvent.change(input, { target: { value: 'digitar sem travar' } });

    expect(shellRenderCount).toBe(1);
  });

  it('remains editable and sendable while a Maestro turn is running', () => {
    const onSubmit = vi.fn();
    render(
      <ChatComposer
        handleSendMessage={onSubmit}
        isRunning
      />
    );

    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    expect(input.disabled).toBe(false);
    fireEvent.change(input, { target: { value: 'priorize prazo de entrega' } });
    fireEvent.submit(input.closest('form'));

    expect(onSubmit).toHaveBeenCalledWith('priorize prazo de entrega');
    expect(input.value).toBe('');
  });

  it('selects an ata alias as one removable canonical candidate reference', async () => {
    const onSubmit = vi.fn();
    const ataId = '00394411000109-1-000061/2026-000007';
    const searchReferences = vi.fn().mockResolvedValue([
      {
        candidate_id: 61,
        title: 'Edital 61/2026',
        numero_controle_pncp: '00394411000109-1-000061/2026',
        reference: '@candidate-61',
        ata_pncp_id: ataId,
        ata_numero: 'ARP 61/2026',
      },
    ]);
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-composer-ata' },
      candidates: [],
      searchBrowserReferences: searchReferences,
    });

    render(<ChatComposer handleSendMessage={onSubmit} isRunning={false} />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');

    fireEvent.change(input, { target: { value: '@ata' } });
    await waitFor(() => expect(searchReferences).toHaveBeenCalledWith('ata'));
    fireEvent.click(await screen.findByRole('option', { name: /ARP 61\/2026/i }));

    expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(1);
    fireEvent.change(input, { target: { value: '@ata' } });
    fireEvent.click(await screen.findByRole('option', { name: /ARP 61\/2026/i }));
    expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: /Remover referência/i }));
    expect(screen.queryByRole('button', { name: /Remover referência/i })).toBeNull();

    fireEvent.change(input, { target: { value: '@ata' } });
    fireEvent.click(await screen.findByRole('option', { name: /ARP 61\/2026/i }));
    fireEvent.change(input, { target: { value: 'compare os documentos relevantes' } });
    fireEvent.submit(input.closest('form'));

    expect(onSubmit).toHaveBeenCalledWith({
      text: `@candidate-61 [Ata ARP 61/2026 · ${ataId}] compare os documentos relevantes`,
      candidateIds: [61],
    });
    expect(screen.queryByRole('button', { name: /Remover referência/i })).toBeNull();
  });
});
