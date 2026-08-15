import { useState, useEffect, useRef, useCallback } from 'react';
import { useExternalStoreRuntime } from '@assistant-ui/react';

const API_BASE = import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api';

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  status: { type: 'complete' },
  content: [
    {
      type: 'text',
      text: 'Olá! Sou o **Agente Maestro**. Posso executar tarefas de pesquisa de mercado, varredura de editais PNCP e análise profunda de orçamentos (Art. 23). Como posso ajudar?'
    }
  ],
  metadata: {
    unstable_state: null,
    unstable_annotations: [],
    unstable_data: [],
    custom: {},
    steps: []
  }
};

/**
 * Helper to normalize string content or AppendMessage content into plain text string.
 */
export function extractUserText(userContent) {
  if (typeof userContent === 'string') return userContent.trim();
  if (!userContent) return '';

  if (Array.isArray(userContent)) {
    return userContent
      .filter((part) => part.type === 'text')
      .map((part) => part.text)
      .join('\n')
      .trim();
  }

  if (Array.isArray(userContent?.content)) {
    return userContent.content
      .filter((part) => part.type === 'text')
      .map((part) => part.text)
      .join('\n')
      .trim();
  }

  if (userContent.text) return String(userContent.text).trim();
  return String(userContent).trim();
}

/**
 * Helper to determine if a message prompt requests deep document scanning vs conversational Q&A.
 */
export function isDeepAnalysisIntent(userText) {
  if (!userText || typeof userText !== 'string') return false;
  const textLower = userText.toLowerCase();

  const scanKeywords = [
    'varredura',
    'varrer',
    'analisar documentos',
    'analisar documento',
    'analisar edital',
    'analisar editais',
    'analisar pdf',
    'analisar pdfs',
    'análise profunda',
    'analise profunda',
    'executar varredura',
    'iniciar varredura',
    'iniciar análise',
    'iniciar analise',
    'scan',
    'pesquisa completa'
  ];

  return scanKeywords.some((keyword) => textLower.includes(keyword));
}

/**
 * Helper to emit client tool call DOM events for local UI interactions.
 */
function emitClientToolCall(toolName, args, workspaceId) {
  if (typeof window === 'undefined') return;

  const detail = { toolName, args, workspaceId, timestamp: Date.now() };

  window.dispatchEvent(new CustomEvent('maestro:client_tool_call', { detail }));

  if (toolName === 'destacar_candidato') {
    window.dispatchEvent(new CustomEvent('maestro:destacar_candidato', { detail: args }));
  } else if (toolName === 'salvar_analise') {
    window.dispatchEvent(new CustomEvent('maestro:candidato_analisado', { detail: args }));
  } else if (toolName === 'filtrar_lista') {
    window.dispatchEvent(new CustomEvent('maestro:filtrar_lista', { detail: args }));
  } else if (toolName === 'rolar_para_card') {
    window.dispatchEvent(new CustomEvent('maestro:rolar_para_card', { detail: args }));
  } else {
    window.dispatchEvent(new CustomEvent(`maestro:${toolName}`, { detail: args }));
  }
}

/**
 * Custom hook managing Maestro agent thread state & SSE stream connection.
 * Integrates directly with @assistant-ui/react via useExternalStoreRuntime.
 */
export function useMaestroRuntimeAdapter({ workspaceId, apiBase = API_BASE }) {
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [thoughts, setThoughts] = useState([]);
  const [activeCheckpoint, setActiveCheckpoint] = useState(null);
  const [sdkConversationId, setSdkConversationId] = useState(null);
  const [isRunning, setIsRunning] = useState(false);
  const eventSourceRef = useRef(null);

  const stopStream = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setIsRunning(false);

    // Ensure running assistant messages are marked complete
    setMessages((prev) =>
      prev.map((msg) =>
        msg.status?.type === 'in_progress' ? { ...msg, status: { type: 'complete' } } : msg
      )
    );
  }, []);

  useEffect(() => {
    return () => {
      stopStream();
    };
  }, [workspaceId, stopStream]);

  const saveChatHistory = useCallback(
    async (msgsToSave) => {
      if (!workspaceId || !msgsToSave || msgsToSave.length === 0) return;

      const formattedMessages = msgsToSave.map((msg) => ({
        role: msg.role,
        content: extractUserText(msg.content)
      }));

      try {
        await fetch(`${apiBase}/workspace/${workspaceId}/chat`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            messages: formattedMessages,
            sdk_conversation_id: sdkConversationId
          })
        });
      } catch (err) {
        console.warn('Aviso ao salvar histórico de chat:', err);
      }
    },
    [workspaceId, apiBase, sdkConversationId]
  );

  useEffect(() => {
    if (!workspaceId) return;

    let isMounted = true;
    setThoughts([]);
    setActiveCheckpoint(null);

    fetch(`${apiBase}/workspace/${workspaceId}/chat`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
        return res.json();
      })
      .then((data) => {
        if (!isMounted) return;
        if (data.sdk_conversation_id) {
          setSdkConversationId(data.sdk_conversation_id);
        }
        if (data.messages && Array.isArray(data.messages) && data.messages.length > 0) {
          const hydrated = data.messages.map((item, idx) => ({
            id: String(item.id || `msg-${idx}-${Date.now()}`),
            role: item.role,
            status: { type: 'complete' },
            content: typeof item.content === 'string'
              ? [{ type: 'text', text: item.content }]
              : (Array.isArray(item.content) ? item.content : [{ type: 'text', text: String(item.content || '') }]),
            metadata: item.role === 'user'
              ? { custom: {} }
              : {
                  unstable_state: null,
                  unstable_annotations: [],
                  unstable_data: [],
                  custom: {},
                  steps: []
                }
          }));
          setMessages(hydrated);
        } else {
          setMessages([WELCOME_MESSAGE]);
        }
      })
      .catch((err) => {
        console.warn('Aviso ao carregar histórico de chat do workspace:', err);
      });

    return () => {
      isMounted = false;
    };
  }, [workspaceId, apiBase]);

  const connectStream = useCallback(
    (streamUrlOverride = null) => {
      if (!workspaceId) return;

      stopStream();
      setIsRunning(true);
      setActiveCheckpoint(null);

      const streamUrl = streamUrlOverride || `${apiBase}/workspace/${workspaceId}/deep_analysis/stream`;
      const assistantMsgId = `assistant-${Date.now()}`;

      setMessages((prev) => [
        ...prev,
        {
          id: assistantMsgId,
          role: 'assistant',
          status: { type: 'in_progress' },
          content: [
            {
              type: 'text',
              text: 'Iniciando análise com o Agente Maestro...'
            }
          ],
          metadata: {
            unstable_state: null,
            unstable_annotations: [],
            unstable_data: [],
            custom: {},
            steps: []
          }
        }
      ]);

      const es = new EventSource(streamUrl);
      eventSourceRef.current = es;

      let accumulatedText = 'Iniciando análise com o Agente Maestro...\n\n';
      let currentThoughts = [];

      const updateAssistantMessage = (newText, newThoughts = currentThoughts, isComplete = false) => {
        setMessages((prev) => {
          return prev.map((msg) => {
            if (msg.id !== assistantMsgId) return msg;

            const parts = [];
            if (newThoughts.length > 0) {
              parts.push({
                type: 'reasoning',
                reasoning: newThoughts.join('\n')
              });
            }
            parts.push({
              type: 'text',
              text: newText
            });

            return {
              ...msg,
              status: { type: isComplete ? 'complete' : 'in_progress' },
              content: parts,
              metadata: {
                unstable_state: null,
                unstable_annotations: [],
                unstable_data: [],
                custom: {},
                steps: [],
                ...(msg.metadata || {})
              }
            };
          });
        });
      };

      const handleThought = (event) => {
        try {
          const data = JSON.parse(event.data);
          const thoughtStep = data.thoughts || data.raciocinio || data.message || (typeof data === 'string' ? data : JSON.stringify(data));

          currentThoughts = [...currentThoughts, thoughtStep];
          setThoughts((prev) => [...prev, thoughtStep]);

          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE thought:', err);
        }
      };
      es.addEventListener('thought', handleThought);
      es.addEventListener('raciocinio', handleThought);

      es.addEventListener('tool_call', (event) => {
        try {
          const data = JSON.parse(event.data);
          const toolName = data.tool_name || data.name || data.tool;
          const args = data.arguments || data.args || {};

          emitClientToolCall(toolName, args, workspaceId);

          accumulatedText += `\n\n🛠️ **Ferramenta Executada**: \`${toolName}\`\n\`\`\`json\n${JSON.stringify(args, null, 2)}\n\`\`\`\n`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE tool_call:', err);
        }
      });

      es.addEventListener('tool_result', (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.candidate_id) {
            emitClientToolCall('salvar_analise', data, workspaceId);
          }
        } catch (err) {
          console.error('Erro ao processar evento SSE tool_result:', err);
        }
      });

      const handleCheckpoint = (event) => {
        try {
          const data = JSON.parse(event.data);
          setActiveCheckpoint(data);

          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:checkpoint', { detail: data }));
          }

          accumulatedText += `\n\n⏸️ **Checkpoint HITL Solicitado**\n${data.pergunta || data.mensagem || 'Aguardando orientação do usuário...'}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
          setIsRunning(false);
        } catch (err) {
          console.error('Erro ao processar evento SSE checkpoint:', err);
        }
      };
      es.addEventListener('checkpoint', handleCheckpoint);

      es.addEventListener('message', (event) => {
        try {
          const data = JSON.parse(event.data);
          const msgText = typeof data === 'string' ? data : (data.content || data.mensagem || JSON.stringify(data));
          accumulatedText += `\n\n${msgText}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE message:', err);
        }
      });

      es.addEventListener('artifact', (event) => {
        try {
          const data = JSON.parse(event.data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:artifact', { detail: data }));
          }
          accumulatedText += `\n\n📊 **Relatório Gerado**:\n\`\`\`json\n${JSON.stringify(data, null, 2)}\n\`\`\`\n`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE artifact:', err);
        }
      });

      es.addEventListener('pipeline_step', (event) => {
        try {
          const data = JSON.parse(event.data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:pipeline_step', { detail: data }));
          }
          // Show pipeline progress in the message
          const stepLabel = data.step === 'preparing_context' ? '📋 Preparando contexto...' :
                            data.step === 'llm_inference' ? '🤖 Gerando resposta...' :
                            data.step === 'quick_discard' ? '⚡ Filtro rápido de candidatos...' :
                            data.step === 'searching_pncp' ? '🔍 Buscando no PNCP...' :
                            data.step === 'evaluating' ? '📊 Avaliando candidatos...' :
                            `⚙️ ${data.step}...`;
          const stepStatus = data.status === 'complete' ? '✅' : '⏳';
          accumulatedText += `\n\n${stepStatus} ${stepLabel}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE pipeline_step:', err);
        }
      });

      es.addEventListener('candidato_analisado', (event) => {
        try {
          const data = JSON.parse(event.data);
          emitClientToolCall('salvar_analise', data, workspaceId);
        } catch (err) {
          console.error('Erro ao processar candidato_analisado:', err);
        }
      });

      es.addEventListener('concluido', (event) => {
        try {
          const data = JSON.parse(event.data);
          accumulatedText += `\n\n✅ **Análise Concluída!**\n${data.mensagem || ''}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
        } catch (err) {
          console.error('Erro ao processar evento SSE concluido:', err);
        } finally {
          stopStream();
        }
      });

      es.addEventListener('erro', (event) => {
        try {
          const data = JSON.parse(event.data);
          accumulatedText += `\n\n❌ **Erro**: ${data.mensagem || data.erro || 'Falha na execução.'}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
        } catch (err) {
          console.error('Erro ao processar evento SSE erro:', err);
        } finally {
          stopStream();
        }
      });

      es.onerror = (err) => {
        console.warn('Conexão SSE encerrada:', err);
        stopStream();
      };
    },
    [workspaceId, apiBase, stopStream]
  );

  const resumeCheckpoint = useCallback(
    async (checkpointId, userChoice) => {
      if (!workspaceId) return;

      try {
        setIsRunning(true);
        setActiveCheckpoint(null);

        const res = await fetch(`${apiBase}/workspace/${workspaceId}/deep_analysis/resume`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            checkpoint_id: checkpointId,
            resposta: typeof userChoice === 'string' ? userChoice : JSON.stringify(userChoice)
          })
        });

        if (!res.ok) {
          throw new Error(`Erro ao retomar agent: HTTP ${res.status}`);
        }

        connectStream(`${apiBase}/workspace/${workspaceId}/deep_analysis/stream`);
      } catch (err) {
        console.error('Erro ao retomar checkpoint:', err);
        setIsRunning(false);
      }
    },
    [workspaceId, apiBase, connectStream]
  );

  const onNewMessage = useCallback(
    async (userContent) => {
      const text = extractUserText(userContent);
      if (!text || !workspaceId) return;

      const userMsg = {
        id: `user-${Date.now()}`,
        role: 'user',
        status: { type: 'complete' },
        content: [{ type: 'text', text }],
        metadata: { custom: {} }
      };

      const updatedWithUser = [...messages, userMsg];
      setMessages(updatedWithUser);

      if (isDeepAnalysisIntent(text)) {
        try {
          await fetch(`${apiBase}/workspace/${workspaceId}/deep_analysis/iniciar`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompt_adicional: text })
          });
        } catch (err) {
          console.warn('Aviso: endpoint /iniciar:', err);
        }

        connectStream();
      } else {
        setIsRunning(true);
        const assistantMsgId = `assistant-${Date.now()}`;

        // Add placeholder assistant message
        setMessages((prev) => [
          ...prev,
          {
            id: assistantMsgId,
            role: 'assistant',
            status: { type: 'in_progress' },
            content: [{ type: 'text', text: '' }],
            metadata: {
              unstable_state: null,
              unstable_annotations: [],
              unstable_data: [],
              custom: {},
              steps: []
            }
          }
        ]);

        let accumulatedText = '';

        // Use streaming endpoint with ReadableStream
        try {
          const response = await fetch(`${apiBase}/workspace/${workspaceId}/chat/stream`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Accept': 'text/event-stream',
            },
            body: JSON.stringify({ message: text }),
          });

          if (!response.ok) {
            throw new Error(`Chat stream error HTTP ${response.status}`);
          }

          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            let eventType = 'message';
            let eventData = '';

            for (const line of lines) {
              if (line.startsWith('event:')) {
                eventType = line.slice(6).trim();
              } else if (line.startsWith('data:')) {
                eventData = line.slice(5).trim();
              } else if (line === '' && eventData) {
                try {
                  const data = JSON.parse(eventData);

                  if (eventType === 'message' && data.delta) {
                    accumulatedText += data.content;
                    setMessages((prev) =>
                      prev.map((msg) =>
                        msg.id === assistantMsgId
                          ? { ...msg, content: [{ type: 'text', text: accumulatedText }] }
                          : msg
                      )
                    );
                  } else if (eventType === 'message' && data.complete) {
                    // Final complete message
                    setMessages((prev) =>
                      prev.map((msg) =>
                        msg.id === assistantMsgId
                          ? { ...msg, content: [{ type: 'text', text: accumulatedText }], status: { type: 'complete' } }
                          : msg
                      )
                    );
                  } else if (eventType === 'pipeline_step') {
                    // Update annotation with pipeline step info
                    setMessages((prev) =>
                      prev.map((msg) => {
                        if (msg.id !== assistantMsgId) return msg;
                        return {
                          ...msg,
                          metadata: {
                            ...(msg.metadata || {}),
                            unstable_annotations: [
                              ...((msg.metadata || {}).unstable_annotations || []),
                              { type: 'pipeline_step', step: data.step, status: data.status }
                            ]
                          }
                        };
                      })
                    );
                  } else if (eventType === 'error') {
                    accumulatedText += `\n\nErro: ${data.mensagem || 'Falha na execução.'}`;
                    setMessages((prev) =>
                      prev.map((msg) =>
                        msg.id === assistantMsgId
                          ? { ...msg, content: [{ type: 'text', text: accumulatedText }], status: { type: 'complete' } }
                          : msg
                      )
                    );
                  }
                } catch (parseErr) {
                  console.debug('SSE parse skip:', parseErr);
                }
                eventType = 'message';
                eventData = '';
              }
            }
          }
        } catch (err) {
          console.error('Erro no chat stream:', err);
          // Fallback: show error message
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, content: [{ type: 'text', text: `Erro: ${err.message}` }], status: { type: 'complete' } }
                : msg
            )
          );
        } finally {
          setIsRunning(false);
          // Save chat history after stream completes
          const finalMessages = messages.concat([
            userMsg,
            { id: assistantMsgId, role: 'assistant', content: [{ type: 'text', text: accumulatedText || 'Resposta processada.' }] }
          ]);
          saveChatHistory(finalMessages);
        }
      }
    },
    [workspaceId, messages, apiBase, connectStream, saveChatHistory]
  );

  const runtime = useExternalStoreRuntime({
    messages,
    isRunning,
    onNew: onNewMessage
  });

  return {
    runtime,
    messages,
    thoughts,
    activeCheckpoint,
    sdkConversationId,
    isRunning,
    onNewMessage,
    connectStream,
    resumeCheckpoint,
    stopStream
  };
}
