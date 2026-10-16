// @vitest-environment jsdom
import React, { useState } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { WorkspaceRail } from './WorkspaceRail';

function RailHarness() {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  return (
    <WorkspaceRail
      title="Itens e consultas"
      open={open}
      pinned={pinned}
      onOpenChange={setOpen}
      onPinnedChange={setPinned}
    >
      <p>Conteúdo real do trilho</p>
    </WorkspaceRail>
  );
}

describe('WorkspaceRail', () => {
  afterEach(cleanup);

  it('peeks on keyboard focus without committing the open state', () => {
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });

    fireEvent.focus(spine);
    expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
    expect(spine.getAttribute('aria-expanded')).toBe('false');

    fireEvent.blur(spine, { relatedTarget: document.body });
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
  });

  it('keeps a pinned rail open on outside click and closes it after unpinning', () => {
    render(<RailHarness />);
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Itens e consultas' }));
    const pin = screen.getByRole('button', { name: 'Fixar painel Itens e consultas' });
    fireEvent.click(pin);
    expect(screen.getByRole('button', { name: 'Desafixar painel Itens e consultas' }).getAttribute('aria-pressed')).toBe('true');

    fireEvent.click(screen.getByRole('button', { name: 'Fechar painel Itens e consultas ao clicar fora' }));
    expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: 'Desafixar painel Itens e consultas' }));
    fireEvent.click(screen.getByRole('button', { name: 'Fechar painel Itens e consultas ao clicar fora' }));
    expect(screen.getByRole('button', { name: 'Abrir painel Itens e consultas' }).getAttribute('aria-expanded')).toBe('false');
  });
});
