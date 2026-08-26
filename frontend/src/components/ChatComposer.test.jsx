// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import ChatComposer from './ChatComposer';

afterEach(cleanup);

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
});
