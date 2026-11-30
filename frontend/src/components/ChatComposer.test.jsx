// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AssistantRuntimeProvider, useExternalStoreRuntime } from '@assistant-ui/react';
import { extractUserText, toAssistantUIMessage } from '../adapters/MaestroRuntimeAdapter';
import ChatComposer from './ChatComposer';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalSearchBrowserReferences = useWorkspaceStore.getState().searchBrowserReferences;
const messages = [];

function RuntimeComposer(props) {
  const runtime = useExternalStoreRuntime({
    messages,
    convertMessage: toAssistantUIMessage,
    isRunning: props.isRunning,
    onNew: (message) => props.handleSendMessage(extractUserText(message)),
  });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      {props.visible !== false && <ChatComposer {...props} />}
    </AssistantRuntimeProvider>
  );
}

afterEach(() => {
  cleanup();
  useWorkspaceStore.setState({
    currentWorkspace: null,
    candidates: [],
    searchBrowserReferences: originalSearchBrowserReferences,
  });
});

describe('ChatComposer draft seam', () => {
  it('keeps a runtime draft and submits it without a parent-controlled value', async () => {
    const onSubmit = vi.fn();

    render(
      <RuntimeComposer
        handleSendMessage={onSubmit}
        isRunning={false}
        analysisStatus="idle"
      />
    );

    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await act(async () => fireEvent.change(input, { target: { value: 'buscar atas de registro de preço' } }));
    await act(async () => fireEvent.submit(input.closest('form')));

    expect(onSubmit).toHaveBeenCalledWith('buscar atas de registro de preço');
    expect(input.value).toBe('');
  });

  it('restores the native composer draft after the composer remounts', async () => {
    const props = { handleSendMessage: vi.fn(), isRunning: false };
    const view = render(<RuntimeComposer {...props} />);
    const input = screen.getByTestId('chat-composer-input');
    await act(async () => fireEvent.change(input, { target: { value: 'continuar pesquisa' } }));
    view.rerender(<RuntimeComposer {...props} visible={false} />);
    view.rerender(<RuntimeComposer {...props} />);
    await waitFor(() => expect(screen.getByTestId('chat-composer-input').value).toBe('continuar pesquisa'));
  });

  it('does not rerender the shell when the user types', async () => {
    let shellRenderCount = 0;

    function ShellHarness() {
      shellRenderCount += 1;

      return (
        <RuntimeComposer
          handleSendMessage={vi.fn()}
          isRunning={false}
          analysisStatus="idle"
        />
      );
    }

    render(<ShellHarness />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await act(async () => fireEvent.change(input, { target: { value: 'digitar sem travar' } }));

    expect(shellRenderCount).toBe(1);
  });

  it('remains editable and sendable while a Maestro turn is running', async () => {
    const onSubmit = vi.fn();
    render(
      <RuntimeComposer
        handleSendMessage={onSubmit}
        isRunning
      />
    );

    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    expect(input.disabled).toBe(false);
    await act(async () => fireEvent.change(input, { target: { value: 'priorize prazo de entrega' } }));
    await act(async () => fireEvent.submit(input.closest('form')));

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

    render(<RuntimeComposer handleSendMessage={onSubmit} isRunning={false} />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');

    await act(async () => fireEvent.change(input, { target: { value: '@ata' } }));
    await waitFor(() => expect(searchReferences).toHaveBeenCalledWith('ata'));
    await act(async () => fireEvent.click(screen.getByRole('option', { name: /ARP 61\/2026/i })));

    expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(1);
    await act(async () => fireEvent.change(input, { target: { value: '@ata' } }));
    await act(async () => fireEvent.click(screen.getByRole('option', { name: /ARP 61\/2026/i })));
    expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: /Remover referência/i }));
    expect(screen.queryByRole('button', { name: /Remover referência/i })).toBeNull();

    await act(async () => fireEvent.change(input, { target: { value: '@ata' } }));
    await act(async () => fireEvent.click(screen.getByRole('option', { name: /ARP 61\/2026/i })));
    await act(async () => fireEvent.change(input, { target: { value: 'compare os documentos relevantes' } }));
    await act(async () => fireEvent.submit(input.closest('form')));

    expect(onSubmit).toHaveBeenCalledWith({
      text: `@candidate-61 [Ata ARP 61/2026 · ${ataId}] compare os documentos relevantes`,
      candidateIds: [61],
    });
    expect(screen.queryByRole('button', { name: /Remover referência/i })).toBeNull();
  });

  it('supports multiple workspace references and preserves candidateIds in selection order', async () => {
    const onSubmit = vi.fn();
    const searchReferences = vi.fn().mockResolvedValue([
      {
        candidate_id: 61,
        title: 'Edital 61/2026',
        reference: '@candidate-61',
        numero_controle_pncp: 'controle-61',
      },
      {
        candidate_id: 72,
        title: 'Edital 72/2026',
        reference: '@candidate-72',
        numero_controle_pncp: 'controle-72',
      },
    ]);
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-composer-multiple' },
      candidates: [],
      searchBrowserReferences: searchReferences,
    });

    render(<RuntimeComposer handleSendMessage={onSubmit} isRunning={false} />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');

    await act(async () => fireEvent.change(input, { target: { value: '@edit' } }));
    await act(async () => fireEvent.click(await screen.findByRole('option', { name: /Edital 61\/2026/i })));
    await act(async () => fireEvent.change(input, { target: { value: '@edit' } }));
    await act(async () => fireEvent.click(await screen.findByRole('option', { name: /Edital 72\/2026/i })));

    expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(2);
    await act(async () => fireEvent.change(input, { target: { value: 'compare as duas' } }));
    await act(async () => fireEvent.submit(input.closest('form')));

    expect(onSubmit).toHaveBeenCalledWith({
      text: '@candidate-61 @candidate-72 compare as duas',
      candidateIds: [61, 72],
    });
  });

  it('uses assistant-ui keyboard navigation for mention and slash trigger popovers', async () => {
    const onSubmit = vi.fn();
    const searchReferences = vi.fn().mockResolvedValue([{
      candidate_id: 61,
      title: 'Edital 61/2026',
      reference: '@candidate-61',
      numero_controle_pncp: 'controle-61',
    }]);
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-composer-keyboard' },
      candidates: [],
      searchBrowserReferences: searchReferences,
    });

    render(<RuntimeComposer handleSendMessage={onSubmit} isRunning={false} />);
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');

    await act(async () => fireEvent.change(input, { target: { value: '@edi' } }));
    await screen.findByRole('option', { name: /Edital 61\/2026/i });
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(screen.getAllByRole('button', { name: /Remover referência/i })).toHaveLength(1));

    fireEvent.click(screen.getByRole('button', { name: /Remover referência/i }));
    await act(async () => fireEvent.change(input, { target: { value: '/gri' } }));
    await screen.findByRole('option', { name: /\/grill-me/i });
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(input.value).toContain('/grill-me'));

    await act(async () => fireEvent.submit(input.closest('form')));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith('/grill-me'));
  });
});
