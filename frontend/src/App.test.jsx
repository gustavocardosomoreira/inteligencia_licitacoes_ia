// @vitest-environment jsdom
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import App from './App';
import { useWorkspaceStore } from './store/workspaceStore';

vi.mock('./pages/HomePage', () => ({ HomePage: () => <div>Home mock</div> }));
vi.mock('./pages/WorkspacePage', () => ({ WorkspacePage: () => <div>Workspace mock</div> }));
vi.mock('./pages/ConfigPage', () => ({ ConfigPage: () => <div>Config mock</div> }));
vi.mock('./components/LLMStatusBar', () => ({ LLMStatusBar: () => <div /> }));

afterEach(() => {
  cleanup();
  useWorkspaceStore.setState({ activeTab: 'home', currentWorkspace: null });
});

describe('App status notice integration', () => {
  it('unmounts the previous workspace and its panels throughout the next load', () => {
    useWorkspaceStore.setState({ activeTab: 'workspace', currentWorkspace: { id: 1 }, isLoadingWorkspace: false });
    render(<App />);
    expect(screen.getByText('Workspace mock')).toBeDefined();
    act(() => useWorkspaceStore.setState({ isLoadingWorkspace: true }));
    expect(screen.queryByText('Workspace mock')).toBeNull();
    expect(screen.getByRole('status').textContent).toBe('Carregando Workspace…');
    act(() => useWorkspaceStore.setState({ currentWorkspace: { id: 2 }, isLoadingWorkspace: false }));
    expect(screen.getByText('Workspace mock')).toBeDefined();
  });
  it('keeps the prototype brand and current-page navigation when moving between Home and Configuration', () => {
    render(<App />);
    expect(screen.getByText('LICITA.IA')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Início' }).getAttribute('aria-current')).toBe('page');

    fireEvent.click(screen.getByRole('button', { name: 'Configurações' }));
    expect(screen.getByRole('button', { name: 'Configurações' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByRole('button', { name: 'Início' }).getAttribute('aria-current')).toBeNull();
    expect(screen.getByText('LICITA.IA')).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: 'Ir para o início' }));
    expect(screen.getByText('Home mock')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Início' }).getAttribute('aria-current')).toBe('page');
  });

  it('shows the active Workspace identity in the shared header and removes it when leaving', () => {
    useWorkspaceStore.setState({
      activeTab: 'workspace',
      currentWorkspace: { id: 4, nome: 'Renovação de notebooks' },
      workspaceBrowserAppearance: 'clean',
    });
    render(<App />);
    const heading = screen.getByRole('heading', { name: 'Renovação de notebooks' });
    expect(heading.closest('header')).not.toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Configurações' }));
    expect(screen.queryByRole('heading', { name: 'Renovação de notebooks' })).toBeNull();
    expect(screen.getByText('Config mock')).toBeDefined();
  });

  it('mounts the notice in the app shell and shows only real published messages', () => {
    render(<App />);
    expect(screen.queryByRole('alert')).toBeNull();

    act(() => {
      window.dispatchEvent(new CustomEvent('app:status-notice', {
        detail: { tone: 'error', message: 'Não foi possível abrir a contratação.' },
      }));
    });

    expect(screen.getByRole('alert').textContent).toBe('Não foi possível abrir a contratação.');
  });

  it('keeps a notice mounted while navigating between app screens', () => {
    useWorkspaceStore.setState({ currentWorkspace: { id: 4 } });
    render(<App />);
    act(() => {
      window.dispatchEvent(new CustomEvent('app:status-notice', {
        detail: { tone: 'warning', message: 'A contratação ainda está carregando.' },
      }));
    });

    fireEvent.click(screen.getByRole('button', { name: 'Configurações' }));

    expect(screen.getByText('Config mock')).toBeDefined();
    expect(screen.getByRole('status').textContent).toBe('A contratação ainda está carregando.');
  });
});
