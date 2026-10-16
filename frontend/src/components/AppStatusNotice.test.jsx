// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { APP_STATUS_NOTICE_EVENT, AppStatusNotice } from './AppStatusNotice';

const publish = detail => act(() => window.dispatchEvent(new CustomEvent(APP_STATUS_NOTICE_EVENT, { detail })));
const advance = duration => act(() => vi.advanceTimersByTime(duration));

describe('AppStatusNotice', () => {
  let preference;
  beforeEach(() => {
    vi.useFakeTimers();
    preference = Object.assign(new EventTarget(), { matches: false });
    vi.stubGlobal('matchMedia', vi.fn(() => preference));
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('renders nothing before an actual message and ignores malformed events', () => {
    const { container } = render(<AppStatusNotice />);
    for (const detail of [null, {}, { message: '  ' }, { message: 12 }]) publish(detail);
    expect(container.childElementCount).toBe(0);
    expect(vi.getTimerCount()).toBe(0);
  });

  it.each(['info', 'success', 'warning', 'error'])('announces %s with appropriate live semantics without stealing focus', tone => {
    render(<><input aria-label="Origem" /><AppStatusNotice /></>);
    const origin = screen.getByRole('textbox');
    origin.focus();
    publish({ tone, message: 'Mensagem real da operação' });
    const announcement = screen.getByRole(tone === 'error' ? 'alert' : 'status');
    expect(announcement.textContent).toBe('Mensagem real da operação');
    expect(announcement.getAttribute('aria-live')).toBe(tone === 'error' ? 'assertive' : 'polite');
    expect(announcement.getAttribute('aria-atomic')).toBe('true');
    expect(document.activeElement).toBe(origin);
  });

  it('expires through an exit phase, then removes the notice', () => {
    render(<AppStatusNotice />);
    publish({ message: 'Concluído', duration: 2000 });
    advance(1999);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('visible');
    advance(1);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('exiting');
    advance(180);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('replaces bursts with the latest message and clears previous expiry/exit timers', () => {
    render(<AppStatusNotice />);
    publish({ message: 'Anterior', duration: 2000 });
    advance(2000);
    publish({ message: 'Atual', duration: 3000 });
    advance(180);
    expect(screen.queryByText('Anterior')).toBeNull();
    expect(screen.getAllByRole('status')).toHaveLength(1);
    expect(screen.getByRole('status').textContent).toBe('Atual');
    advance(2000);
    publish({ message: 'Atual', duration: 3000 });
    advance(1000);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('visible');
  });

  it('dismisses by native button activation and local Escape', () => {
    render(<AppStatusNotice />);
    publish({ message: 'Primeiro' });
    fireEvent.click(screen.getByRole('button', { name: 'Dispensar aviso' }));
    advance(180);
    expect(screen.queryByRole('status')).toBeNull();
    publish({ message: 'Segundo' });
    const button = screen.getByRole('button', { name: 'Dispensar aviso' });
    act(() => button.focus());
    expect(document.activeElement).toBe(button);
    fireEvent.keyDown(button, { key: 'Escape' });
    advance(180);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('pauses expiry during hover or keyboard focus and resumes with reading time', () => {
    render(<AppStatusNotice />);
    publish({ message: 'Leia o aviso', duration: 2000 });
    const card = screen.getByRole('status').parentElement;
    fireEvent.mouseEnter(card);
    advance(5000);
    expect(card.dataset.phase).toBe('visible');
    fireEvent.mouseLeave(card);
    act(() => screen.getByRole('button').focus());
    fireEvent.mouseEnter(card);
    fireEvent.mouseLeave(card);
    advance(5000);
    expect(card.dataset.phase).toBe('visible');
    act(() => screen.getByRole('button').blur());
    advance(2000);
    expect(card.dataset.phase).toBe('exiting');
  });

  it('uses reduced motion initially and responds to preference changes without delaying removal', () => {
    preference.matches = true;
    render(<AppStatusNotice />);
    publish({ message: 'Sem movimento', duration: 2000 });
    expect(screen.getByRole('status').parentElement.dataset.reducedMotion).toBe('true');
    advance(2000);
    expect(screen.queryByRole('status')).toBeNull();
    act(() => { preference.matches = false; preference.dispatchEvent(new Event('change')); });
    publish({ message: 'Outro aviso' });
    expect(screen.getByRole('status').parentElement.dataset.reducedMotion).toBe('false');
    act(() => { preference.matches = true; preference.dispatchEvent(new Event('change')); });
    fireEvent.click(screen.getByRole('button'));
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('defaults unknown tone and invalid duration, clamps short durations, and renders plain text', () => {
    render(<AppStatusNotice />);
    publish({ tone: 'unknown', message: '<b>Texto</b>', duration: Infinity });
    expect(screen.getByRole('status').textContent).toBe('<b>Texto</b>');
    advance(5999);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('visible');
    advance(1);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('exiting');
    publish({ message: 'Curto', duration: -1 });
    advance(1999);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('visible');
    advance(1);
    expect(screen.getByRole('status').parentElement.dataset.phase).toBe('exiting');
  });

  it('removes event/preference listeners and timers on unmount', () => {
    const removeWindowListener = vi.spyOn(window, 'removeEventListener');
    const removePreferenceListener = vi.spyOn(preference, 'removeEventListener');
    const { unmount, container } = render(<AppStatusNotice />);
    publish({ message: 'Pendente' });
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    expect(removeWindowListener).toHaveBeenCalledWith(APP_STATUS_NOTICE_EVENT, expect.any(Function));
    expect(removePreferenceListener).toHaveBeenCalledWith('change', expect.any(Function));
    publish({ message: 'Depois' });
    expect(container.childElementCount).toBe(0);
    removeWindowListener.mockRestore();
    removePreferenceListener.mockRestore();
  });
});
