// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest';
import { useMaestroRuntimeAdapter, isDeepAnalysisIntent, extractUserText } from './MaestroRuntimeAdapter';
import { renderHook, act } from '@testing-library/react';

describe('extractUserText - content serialization (regression: [object Object] bug)', () => {
  it('should extract text from a bare array of content parts', () => {
    const content = [{ type: 'text', text: 'Quantos editais?' }];
    expect(extractUserText(content)).toBe('Quantos editais?');
  });

  it('should extract text from multiple bare array parts', () => {
    const content = [
      { type: 'text', text: 'Olá!' },
      { type: 'text', text: 'Resumo aqui.' }
    ];
    expect(extractUserText(content)).toBe('Olá!\nResumo aqui.');
  });

  it('should extract text from a wrapped AppendMessage object', () => {
    const content = { content: [{ type: 'text', text: 'Teste' }] };
    expect(extractUserText(content)).toBe('Teste');
  });

  it('should handle plain strings', () => {
    expect(extractUserText('mensagem simples')).toBe('mensagem simples');
  });

  it('should handle null/undefined', () => {
    expect(extractUserText(null)).toBe('');
    expect(extractUserText(undefined)).toBe('');
  });
});

describe('MaestroRuntimeAdapter - Assistant Message Metadata (TDD)', () => {
  it('should ensure initial assistant message has a valid metadata object with unstable_state', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));

    const { messages } = result.current;
    const welcomeMsg = messages.find((m) => m.role === 'assistant');

    expect(welcomeMsg).toBeDefined();
    expect(welcomeMsg.metadata).toBeDefined();
    expect(welcomeMsg.metadata).toHaveProperty('unstable_state');
  });

  it('should ensure convertMessage converts raw assistant messages lacking metadata safely', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));

    const rawMsg = {
      id: 'test-msg',
      role: 'assistant',
      content: [{ type: 'text', text: 'Resumo da análise' }]
    };

    const { convertMessage } = result.current;
    expect(convertMessage).toBeDefined();
    
    const converted = convertMessage(rawMsg, 0);
    expect(converted.metadata).toBeDefined();
    expect(converted.metadata).toHaveProperty('unstable_state');
  });

  it('should ensure convertMessage strips steps and assistant-only metadata from user messages', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));
    const { convertMessage } = result.current;

    const rawUserMsg = {
      id: 'user-msg',
      role: 'user',
      content: [{ type: 'text', text: 'Quantos editais?' }],
      metadata: { steps: [], unstable_state: null, custom: { test: true } }
    };

    const converted = convertMessage(rawUserMsg, 0);
    expect(converted.metadata).toBeDefined();
    expect(converted.metadata).not.toHaveProperty('steps');
    expect(converted.metadata).not.toHaveProperty('unstable_state');
    expect(converted.metadata.custom).toEqual({ test: true });
  });
});

describe('MaestroRuntimeAdapter - Intent Routing (isDeepAnalysisIntent)', () => {
  it('should return false for metadata and conversational questions', () => {
    expect(isDeepAnalysisIntent('Quantos editais você achou?')).toBe(false);
    expect(isDeepAnalysisIntent('Qual o valor estimado total?')).toBe(false);
    expect(isDeepAnalysisIntent('Resuma os critérios do workspace')).toBe(false);
    expect(isDeepAnalysisIntent('Quais são as licitações ativas?')).toBe(false);
  });

  it('should return true for deep scan / document analysis requests', () => {
    expect(isDeepAnalysisIntent('Iniciar varredura')).toBe(true);
    expect(isDeepAnalysisIntent('Por favor executar varredura nos documentos')).toBe(true);
    expect(isDeepAnalysisIntent('Analisar pdfs dos editais')).toBe(true);
    expect(isDeepAnalysisIntent('Executar análise profunda')).toBe(true);
    expect(isDeepAnalysisIntent('iniciar analise')).toBe(true);
  });
});

