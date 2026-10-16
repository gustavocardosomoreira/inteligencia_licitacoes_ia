// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WorkspacePage } from './WorkspacePage';
import { useWorkspaceStore } from '../store/workspaceStore';

vi.mock('../components/CriteriaPanel', () => ({ CriteriaPanel: () => null }));
vi.mock('../components/BatchControls', () => ({ BatchControls: () => null }));
vi.mock('../components/CandidateQueue', () => ({ CandidateQueue: () => null }));
vi.mock('../components/ReportModal', () => ({ ReportModal: () => null }));
vi.mock('@assistant-ui/react', () => ({
  AssistantRuntimeProvider: ({ children }) => <>{children}</>,
}));
vi.mock('../adapters/MaestroRuntimeAdapter', () => ({
  useMaestroRuntimeAdapter: () => ({
    runtime: {}, messages: [], activity: [], thoughts: [], turns: [],
    isRunning: false, onNewMessage: vi.fn(),
  }),
}));

function openChat() {
  fireEvent.click(screen.getByTestId('resting-chat-pill'));
  return screen.getByTestId('active-chat-window');
}

describe('Workspace chat layout preference', () => {
  beforeEach(() => {
    window.innerWidth = 1280;
    localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-1', descricao_necessidade: 'Pesquisa', total_candidates: 0 },
      defaultChatLayout: 'floating', chatLayoutOverride: null,
      threads: [], activeThreadId: 'default', analysisStatus: 'idle',
      analysisProgress: { atual: 0, total: 0 }, checkpointData: null,
      pendingMaestroIntent: null,
    });
  });
  afterEach(cleanup);

  it.each([
    ['drawer', 'Desafixar para Janela Central'],
    ['floating', 'Fixar no Painel Lateral (Drawer)'],
  ])('opens the actual chat using the saved %s default', (layout, toggleTitle) => {
    useWorkspaceStore.getState().setDefaultChatLayout(layout);
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle(toggleTitle)).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe(layout);
  });

  it('keeps toolbar and chat choices through rerenders and navigation without replacing the saved default', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    const view = render(<WorkspacePage />);
    openChat();
    fireEvent.click(screen.getByTitle('Desafixar para Janela Central'));
    view.rerender(<WorkspacePage />);
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    expect(screen.getByText('Floating Bar').className).not.toContain('secondary');

    view.unmount();
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    fireEvent.click(screen.getByText('Overlay Drawer'));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('drawer');
  });

  it('uses a newly selected Settings default when returning to the Workspace', () => {
    const view = render(<WorkspacePage />);
    fireEvent.click(screen.getByText('Overlay Drawer'));
    view.unmount();
    act(() => useWorkspaceStore.getState().setDefaultChatLayout('floating'));
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
  });

  it('opens the actual chat using the saved floating default', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('floating');
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('floating');
  });

  it('keeps the chosen layout when the active Workspace changes without unmounting', () => {
    render(<WorkspacePage />);
    openChat();
    fireEvent.click(screen.getByRole('button', { name: 'Overlay Drawer' }));
    act(() => useWorkspaceStore.setState({ currentWorkspace: { id: 'ws-2' } }));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
  });

  it('keeps the mobile sheet and restores the desktop drawer after resizing', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    window.innerWidth = 390;
    render(<WorkspacePage />);
    expect(openChat().style.width).toBe('100%');
    window.innerWidth = 1280;
    fireEvent(window, new Event('resize'));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
    expect(screen.getByTestId('active-chat-window').style.width).not.toBe('100%');
  });
});
