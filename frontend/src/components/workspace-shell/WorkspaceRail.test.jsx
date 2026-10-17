// @vitest-environment jsdom
import React, { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { WorkspaceRail } from './WorkspaceRail';

function RailHarness({ onAction = () => {} } = {}) {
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
      <button type="button" onClick={onAction}>Ação do trilho</button>
    </WorkspaceRail>
  );
}

function TwoRailHarness() {
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  return (
    <>
      <WorkspaceRail
        side="left"
        title="Itens"
        open={leftOpen}
        pinned={false}
        onOpenChange={setLeftOpen}
        onPinnedChange={() => {}}
      >
        <button type="button">Ação esquerda</button>
      </WorkspaceRail>
      <WorkspaceRail
        side="right"
        title="Maestro"
        open={rightOpen}
        pinned={false}
        onOpenChange={setRightOpen}
        onPinnedChange={() => {}}
      >
        <button type="button">Ação direita</button>
      </WorkspaceRail>
    </>
  );
}

describe('WorkspaceRail', () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('does not open on hover and opens only after activation', () => {
    render(<RailHarness />);
    const rail = document.querySelector('.workspace-rail');
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });

    fireEvent.mouseEnter(rail);
    expect(spine.getAttribute('aria-expanded')).toBe('false');
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();

    fireEvent.click(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
  });

  it('peeks on keyboard focus without committing the open state', () => {
    vi.useFakeTimers();
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });

    fireEvent.focus(spine);
    expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
    expect(spine.getAttribute('aria-expanded')).toBe('true');

    fireEvent.blur(spine, { relatedTarget: document.body });
    const panel = document.querySelector('.workspace-rail-panel');
    expect(panel?.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(140));
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
  });

  it('waits for activation on mobile so focus cannot hide the drawer trigger before its click', () => {
    const previousWidth = window.innerWidth;
    window.innerWidth = 390;
    try {
      render(<RailHarness />);
      const trigger = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
      fireEvent.focus(trigger);
      expect(trigger.getAttribute('aria-expanded')).toBe('false');
      expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
      fireEvent.click(trigger);
      expect(trigger.getAttribute('aria-expanded')).toBe('true');
      expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
    } finally {
      window.innerWidth = previousWidth;
    }
  });

  it('scopes Escape to the rail that contains focus when both rails are open', () => {
    vi.useFakeTimers();
    render(<TwoRailHarness />);
    const leftSpine = document.querySelector('.workspace-rail-left .workspace-rail-spine');
    const rightSpine = document.querySelector('.workspace-rail-right .workspace-rail-spine');
    const rightAction = screen.getByRole('button', { name: 'Ação direita' });
    rightAction.focus();

    fireEvent.keyDown(rightAction, { key: 'Escape' });

    expect(leftSpine.getAttribute('aria-expanded')).toBe('true');
    expect(rightSpine.getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(rightSpine);
  });

  it('dismisses a focus peek with the close control without committing the rail open', () => {
    vi.useFakeTimers();
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
    fireEvent.focus(spine);
    const panel = document.querySelector('.workspace-rail-panel');
    const closeButton = within(panel).getByRole('button', { name: 'Fechar painel Itens e consultas' });

    fireEvent.click(closeButton);

    expect(document.activeElement).toBe(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('false');
    expect(document.querySelector('.workspace-rail-panel')?.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(140));
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
  });

  it('keeps focus peek content available while focus stays inside and dismisses it with Escape', () => {
    vi.useFakeTimers();
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
    fireEvent.focus(spine);
    const action = screen.getByRole('button', { name: 'Ação do trilho' });
    fireEvent.blur(spine, { relatedTarget: action });
    action.focus();

    expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
    fireEvent.keyDown(window, { key: 'Escape' });

    expect(document.activeElement).toBe(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('false');
    expect(document.querySelector('.workspace-rail-panel')?.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(140));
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

  it('closes an open rail with Escape and returns focus to the persistent spine before unmounting the panel', () => {
    vi.useFakeTimers();
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
    fireEvent.click(spine);
    const panel = document.querySelector('.workspace-rail-panel');
    const closeButton = within(panel).getByRole('button', { name: 'Fechar painel Itens e consultas' });
    closeButton.focus();

    fireEvent.keyDown(window, { key: 'Escape' });

    expect(document.activeElement).toBe(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('false');
    expect(document.querySelector('.workspace-rail-panel')?.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(140));
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
  });

  it('returns focus to the persistent spine when the close button starts the exit transition', () => {
    vi.useFakeTimers();
    render(<RailHarness />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
    fireEvent.click(spine);
    const panel = document.querySelector('.workspace-rail-panel');
    const closeButton = within(panel).getByRole('button', { name: 'Fechar painel Itens e consultas' });
    closeButton.focus();

    fireEvent.click(closeButton);

    expect(document.activeElement).toBe(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('false');
    expect(document.querySelector('.workspace-rail-panel')?.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(140));
    expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
  });

  it('closes a rail immediately when reduced motion is enabled', () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = () => ({ matches: true });
    try {
      render(<RailHarness />);
      const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
      fireEvent.click(spine);
      expect(screen.getByText('Conteúdo real do trilho')).toBeDefined();
      const panel = document.querySelector('.workspace-rail-panel');
      const closeButton = panel.querySelector('button[aria-label="Fechar painel Itens e consultas"]');
      closeButton.focus();
      fireEvent.click(closeButton);

      expect(document.activeElement).toBe(spine);
      expect(screen.queryByText('Conteúdo real do trilho')).toBeNull();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it('closes with an outward touch swipe without consuming vertical gestures or rail controls', () => {
    const onAction = vi.fn();
    render(<RailHarness onAction={onAction} />);
    const spine = screen.getByRole('button', { name: 'Abrir painel Itens e consultas' });
    fireEvent.click(spine);
    const content = screen.getByText('Conteúdo real do trilho');
    const action = screen.getByRole('button', { name: 'Ação do trilho' });

    fireEvent.pointerDown(content, { pointerId: 1, pointerType: 'touch', clientX: 220, clientY: 80 });
    fireEvent.pointerMove(content, { pointerId: 1, pointerType: 'touch', clientX: 210, clientY: 160 });
    fireEvent.pointerUp(content, { pointerId: 1, pointerType: 'touch', clientX: 208, clientY: 170 });
    expect(spine.getAttribute('aria-expanded')).toBe('true');

    fireEvent.pointerDown(action, { pointerId: 2, pointerType: 'touch', clientX: 220, clientY: 80 });
    fireEvent.pointerMove(action, { pointerId: 2, pointerType: 'touch', clientX: 120, clientY: 84 });
    fireEvent.pointerUp(action, { pointerId: 2, pointerType: 'touch', clientX: 110, clientY: 85 });
    fireEvent.click(action);
    expect(onAction).toHaveBeenCalledTimes(1);
    expect(spine.getAttribute('aria-expanded')).toBe('true');

    fireEvent.pointerDown(content, { pointerId: 3, pointerType: 'touch', clientX: 220, clientY: 80 });
    fireEvent.pointerMove(content, { pointerId: 3, pointerType: 'touch', clientX: 130, clientY: 84 });
    fireEvent.pointerUp(content, { pointerId: 3, pointerType: 'touch', clientX: 110, clientY: 85 });
    expect(spine.getAttribute('aria-expanded')).toBe('false');

    fireEvent.pointerDown(spine, { pointerId: 4, pointerType: 'touch', clientX: 10, clientY: 80 });
    fireEvent.pointerUp(spine, { pointerId: 4, pointerType: 'touch', clientX: 10, clientY: 80 });
    fireEvent.click(spine);
    expect(spine.getAttribute('aria-expanded')).toBe('true');
  });
});
