// @vitest-environment jsdom
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { AssistantRuntimeProvider, useExternalStoreRuntime } from '@assistant-ui/react';

import { toAssistantUIMessage } from '../test/maestroRuntimeTestUtils';
import { MaestroConversation } from './MaestroConversation';

const messages = [{
  id: 'root-response',
  role: 'assistant',
  status: { type: 'complete', reason: 'unknown' },
  metadata: { custom: {} },
  content: [{
    type: 'tool-call',
    toolCallId: 'invoke-child',
    toolName: 'invoke_subagent',
    args: {},
    argsText: '{}',
    result: 'Subagente concluído.',
    messages: [{
      id: 'native-child-run-1',
      role: 'assistant',
      status: { type: 'complete', reason: 'unknown' },
      metadata: {
        custom: {
          agui: {
            name: 'Analista documental',
            description: 'Confere requisitos do edital',
            result: { ok: true },
          },
        },
      },
      content: [
        { type: 'reasoning', id: 'child-reasoning', text: 'Comparei os requisitos técnicos.' },
        {
          type: 'tool-call',
          toolCallId: 'child-tool',
          toolName: 'ler_documento',
          args: {},
          argsText: '{}',
          result: 'Documento conferido.',
        },
        { type: 'text', text: 'A exigência principal foi confirmada.' },
      ],
    }],
  }],
}];

function Harness() {
  const runtime = useExternalStoreRuntime({
    messages,
    convertMessage: toAssistantUIMessage,
    isRunning: false,
    onNew: vi.fn(),
  });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <MaestroConversation />
    </AssistantRuntimeProvider>
  );
}

afterEach(cleanup);

describe('MaestroConversation native AG-UI subagents', () => {
  it('presents and inspects nested assistant-ui subagent messages without legacy activity projection', () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole('button', { name: 'Atividade da execução' }));

    const child = screen.getByTestId('native-subagent');
    expect(child.dataset.subagentId).toBe('native-child-run-1');
    expect(within(child).getByText('Analista documental')).toBeTruthy();
    expect(within(child).getByText('Concluído')).toBeTruthy();

    fireEvent.click(within(child).getByRole('button', { name: 'Inspecionar Analista documental' }));

    expect(within(child).queryByText('Comparei os requisitos técnicos.')).toBeNull();
    expect(within(child).getByText('Lendo documento')).toBeTruthy();
    expect(within(child).queryByText('ler_documento')).toBeNull();
    expect(within(child).queryByText('Documento conferido.')).toBeNull();
    expect(within(child).getByText('Concluída')).toBeTruthy();
    expect(within(child).getByText('A exigência principal foi confirmada.')).toBeTruthy();
  });
});
