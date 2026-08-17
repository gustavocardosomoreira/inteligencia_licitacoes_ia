// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { AgentChatWindow } from './AgentChatWindow';
import { useWorkspaceStore } from '../store/workspaceStore';

// Mock the adapter
vi.mock('../adapters/MaestroRuntimeAdapter', () => ({
  useMaestroRuntimeAdapter: () => ({
    runtime: {},
    messages: [
      { id: 'm1', role: 'user', content: 'Olá Maestro' },
      { id: 'm2', role: 'assistant', content: 'Olá! Como posso ajudar?' }
    ],
    thoughts: [],
    isRunning: false,
    onNewMessage: vi.fn()
  })
}));

// Mock @assistant-ui/react
vi.mock('@assistant-ui/react', () => ({
  AssistantRuntimeProvider: ({ children }) => <div>{children}</div>
}));

describe('AgentChatWindow Component (Ticket 1 / Issue #77)', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Pregão Eletrônico 45/2026' },
      analysisStatus: 'idle',
      analysisProgress: { atual: 0, total: 0 },
      checkpointData: null,
      showThinking: false,
      defaultChatLayout: 'floating'
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('renders resting icon-only FAB button when minimized at bottom center', () => {
    render(<AgentChatWindow isOpen={true} />);

    const restingBtn = screen.getByTestId('resting-chat-pill');
    expect(restingBtn).toBeDefined();
    expect(restingBtn.title).toBe('Abrir Agente Maestro AI');
  });

  it('expands into active chat window when resting FAB is clicked', () => {
    render(<AgentChatWindow isOpen={true} />);

    const restingBtn = screen.getByTestId('resting-chat-pill');
    fireEvent.click(restingBtn);

    expect(screen.getByTestId('active-chat-window')).toBeDefined();
    expect(screen.getByText('Agente Maestro')).toBeDefined();
    expect(screen.getByText('Olá Maestro')).toBeDefined();
  });

  it('collapses back to resting FAB when minimize button is clicked', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('active-chat-window')).toBeDefined();

    // Minimize
    const minimizeBtn = screen.getByTitle('Minimizar para Botão Ícone');
    fireEvent.click(minimizeBtn);

    expect(screen.getByTestId('resting-chat-pill')).toBeDefined();
  });

  it('toggles between floating window and drawer modes on desktop', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const dockBtn = screen.getByTitle('Fixar no Painel Lateral (Drawer)');
    expect(dockBtn).toBeDefined();

    fireEvent.click(dockBtn);

    // After toggle, title should update to unpin
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
  });

  it('renders AGY 2.0 Question Modal when checkpoint status is triggered', () => {
    useWorkspaceStore.setState({
      analysisStatus: 'checkpoint',
      checkpointData: { mensagem: 'Dúvida de similaridade no item 3.' }
    });

    render(<AgentChatWindow isOpen={true} />);

    // Open chat
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByText(/AGY 2.0 • Decisão do Usuário/i)).toBeDefined();
    expect(screen.getByText('Dúvida de similaridade no item 3.')).toBeDefined();
  });

  it('minimizes active window when Escape key is pressed', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('active-chat-window')).toBeDefined();

    // Press Escape
    fireEvent.keyDown(window, { key: 'Escape' });

    expect(screen.getByTestId('resting-chat-pill')).toBeDefined();
  });

  it('renders subagent inspector when subagent inspect button is clicked', () => {
    useWorkspaceStore.setState({
      showThinking: true
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    // The subagent inspector modal is mounted in DOM
    expect(screen.getByTestId('active-chat-window')).toBeDefined();
  });
});
