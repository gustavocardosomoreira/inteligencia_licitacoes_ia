import { useState, useEffect, useRef, useCallback } from 'react';
import { useExternalStoreRuntime } from '@assistant-ui/react';

const API_BASE = import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api';

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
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

  // Handle bare array of content parts: [{type: 'text', text: '...'}]
  if (Array.isArray(userContent)) {
    return userContent
      .filter((part) => part.type === 'text')
      .map((part) => part.text)
      .join('\n')
      .trim();
  }

  // Handle wrapped object with .content array (AppendMessage format)
  if (Array.isArray(userContent.content)) {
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
 * Helper to determine if a message prompt requests deep document scanning (PDF/doc analysis)
 * vs a conversational metadata question (e.g., candidate counts, price stats, general questions).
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
    'scan'
  ];

  return scanKeywords.some((keyword) => textLower.includes(keyword));
}

/**
 * Helper to emit client tool call DOM events for local UI interactions.
 */
function emitClientToolCall(toolName, args, workspaceId) {
  if (typeof window === 'undefined') return;

  const detail = { toolName, args, workspaceId, timestamp: Date.now() };

  // Generic client tool call event
  window.dispatchEvent(new CustomEvent('maestro:client_tool_call', { detail }));

  // Specific tool events (destacar_candidato, filtrar_lista, rolar_para_card)
  if (toolName === 'destacar_candidato') {
    window.dispatchEvent(new CustomEvent('maestro:destacar_candidato', { detail: args }));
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
 *
 * @param {Object} params
 * @param {string} params.workspaceId - ID of the active workspace
 * @param {string} [params.apiBase] - Base API URL override
 */
export function useMaestroRuntimeAdapter({ workspaceId, apiBase = API_BASE }) {
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [thoughts, setThoughts] = useState([]);
  const [sdkConversationId, setSdkConversationId] = useState(null);
  const [isRunning, setIsRunning] = useState(false);
  const eventSourceRef = useRef(null);

  /**
   * Stop active EventSource SSE stream safely.
   */
  const stopStream = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setIsRunning(false);
  }, []);

  // Cleanup SSE connection on unmount or workspace change
  useEffect(() => {
    return () => {
      stopStream();
    };
  }, [workspaceId, stopStream]);

  /**
   * Save workspace chat thread state back via PUT /api/workspace/${workspaceId}/chat
   */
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

  /**
   * Hydrate chat history when active workspaceId changes
   */
  useEffect(() => {
    if (!workspaceId) return;

    let isMounted = true;
    setThoughts([]);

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
          const hydrated = data.messages.map((item, idx) => {
            const isUser = item.role === 'user';
            return {
              id: String(item.id || `msg-${idx}-${Date.now()}`),
              role: item.role,
              content: typeof item.content === 'string'
                ? [{ type: 'text', text: item.content }]
                : (Array.isArray(item.content) ? item.content : [{ type: 'text', text: String(item.content || '') }]),
              metadata: isUser
                ? { custom: {} }
                : {
                    unstable_state: null,
                    unstable_annotations: [],
                    unstable_data: [],
                    custom: {},
                    steps: []
                  }
            };
          });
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

  /**
   * Connect to the SSE stream of /api/workspace/${workspaceId}/deep_analysis/stream
   * and process incoming events: raciocinio, tool_call, candidato_analisado, checkpoint, concluido, erro.
   */
  const connectStream = useCallback(
    (candidateIds = null) => {
      if (!workspaceId) return;

      stopStream();
      setIsRunning(true);

      let streamUrl = `${apiBase}/workspace/${workspaceId}/deep_analysis/stream`;
      if (candidateIds && candidateIds.length > 0) {
        streamUrl += `?candidate_ids=${candidateIds.join(',')}`;
      }

      const assistantMsgId = `assistant-${Date.now()}`;

      // Initialize assistant message placeholder in state
      setMessages((prev) => [
        ...prev,
        {
          id: assistantMsgId,
          role: 'assistant',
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

      // Helper to update assistant message content
      const updateAssistantMessage = (newText, newThoughts = currentThoughts) => {
        setMessages((prev) => {
          const updated = prev.map((msg) => {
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
          return updated;
        });
      };

      // Event: raciocinio
      es.addEventListener('raciocinio', (event) => {
        try {
          const data = JSON.parse(event.data);
          const thoughtStep = data.thoughts || data.raciocinio || data.message || (typeof data === 'string' ? data : JSON.stringify(data));

          currentThoughts = [...currentThoughts, thoughtStep];
          setThoughts((prev) => [...prev, thoughtStep]);

          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE raciocinio:', err);
        }
      });

      // Event: tool_call (client tool calls)
      es.addEventListener('tool_call', (event) => {
        try {
          const data = JSON.parse(event.data);
          const toolName = data.tool_name || data.name || data.tool;
          const args = data.arguments || data.args || {};

          // Emit client tool call for UI interaction (destacar_candidato, filtrar_lista, rolar_para_card)
          emitClientToolCall(toolName, args, workspaceId);

          accumulatedText += `\n\n🛠️ **Ferramenta Executada**: \`${toolName}\`\n\`\`\`json\n${JSON.stringify(args, null, 2)}\n\`\`\`\n`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE tool_call:', err);
        }
      });

      // Event: candidato_analisado
      es.addEventListener('candidato_analisado', (event) => {
        try {
          const data = JSON.parse(event.data);
          const candId = data.candidate_id || data.id || '';
          const titulo = data.titulo || data.title || 'Edital/Candidato';
          const statusStr = data.triagem_resultado || data.status || 'Analisado';

          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:candidato_analisado', { detail: data }));
          }

          accumulatedText += `\n- 🔍 **Candidato #${candId}**: ${titulo} → \`${statusStr}\``;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE candidato_analisado:', err);
        }
      });

      // Event: checkpoint
      es.addEventListener('checkpoint', (event) => {
        try {
          const data = JSON.parse(event.data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:checkpoint', { detail: data }));
          }

          accumulatedText += `\n\n⏸️ **Checkpoint HITL Solicitado**\n${data.mensagem || 'Aguardando ação do usuário...'}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
          setIsRunning(false);
        } catch (err) {
          console.error('Erro ao processar evento SSE checkpoint:', err);
        }
      });

      // Event: concluido
      es.addEventListener('concluido', (event) => {
        try {
          const data = JSON.parse(event.data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:concluido', { detail: data }));
          }

          const resumo = data.resumo || data.mensagem || 'Análise profunda concluída com sucesso.';
          accumulatedText += `\n\n✅ **Análise Profunda Concluída!**\n${resumo}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE concluido:', err);
        } finally {
          stopStream();
        }
      });

      // Event: erro
      es.addEventListener('erro', (event) => {
        try {
          const data = JSON.parse(event.data);
          const errMsg = data.mensagem || data.erro || 'Ocorreu um erro na análise.';
          accumulatedText += `\n\n❌ **Falha na Execução**: ${errMsg}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE erro:', err);
        } finally {
          stopStream();
        }
      });

      // General error handler
      es.onerror = (err) => {
        console.warn('Conexão SSE encerrada ou interrompida:', err);
        stopStream();
      };
    },
    [workspaceId, apiBase, stopStream]
  );

  /**
   * Send a new user message with intent-based prompt routing:
   * - Deep Analysis Intent -> Calls POST /iniciar and connects to EventSource SSE stream
   * - Metadata / Conversational Intent -> Calls POST /api/workspace/${workspaceId}/chat for instant stats response
   */
  const onNewMessage = useCallback(
    async (userContent) => {
      const text = extractUserText(userContent);
      if (!text || !workspaceId) return;

      const userMsg = {
        id: `user-${Date.now()}`,
        role: 'user',
        content: [{ type: 'text', text }],
        metadata: {
          custom: {}
        }
      };

      const updatedWithUser = [...messages, userMsg];
      setMessages(updatedWithUser);

      if (isDeepAnalysisIntent(text)) {
        // Deep document scan requested
        try {
          await fetch(`${apiBase}/workspace/${workspaceId}/deep_analysis/iniciar`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              mensagem_livre: text,
              apenas_potencial: 'ALTO',
              limite: 10
            })
          });
        } catch (err) {
          console.warn('Aviso: endpoint /iniciar respondeu com erro ou não exigido:', err);
        }

        connectStream();
      } else {
        // Metadata / Conversational Chat Q&A
        setIsRunning(true);
        const assistantMsgId = `assistant-${Date.now()}`;

        try {
          const res = await fetch(`${apiBase}/workspace/${workspaceId}/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text })
          });

          if (!res.ok) {
            throw new Error(`Chat error HTTP ${res.status}`);
          }

          const data = await res.json();

          if (data.requires_deep_analysis) {
            setIsRunning(false);
            connectStream();
            return;
          }

          const responseText = data.response || 'Não foi possível obter a resposta do workspace.';
          const assistantMsg = {
            id: assistantMsgId,
            role: 'assistant',
            content: [{ type: 'text', text: responseText }],
            metadata: {
              unstable_state: null,
              unstable_annotations: [],
              unstable_data: [],
              custom: {},
              steps: []
            }
          };

          const updatedWithAssistant = [...updatedWithUser, assistantMsg];
          setMessages(updatedWithAssistant);
          saveChatHistory(updatedWithAssistant);
        } catch (err) {
          console.error('Erro na resposta do chat do workspace:', err);
          const errorMsg = {
            id: assistantMsgId,
            role: 'assistant',
            content: [{ type: 'text', text: `❌ Erro ao consultar workspace: ${err.message}` }],
            metadata: {
              unstable_state: null,
              unstable_annotations: [],
              unstable_data: [],
              custom: {},
              steps: []
            }
          };
          const updatedWithError = [...updatedWithUser, errorMsg];
          setMessages(updatedWithError);
          saveChatHistory(updatedWithError);
        } finally {
          setIsRunning(false);
        }
      }
    },
    [workspaceId, apiBase, messages, connectStream, saveChatHistory]
  );

  /**
   * Helper converter ensuring message objects have compliant metadata fields for @assistant-ui/react.
   */
  const convertMessage = useCallback((msg) => {
    if (!msg) return msg;
    if (msg.role === 'assistant') {
      return {
        ...msg,
        metadata: {
          unstable_state: null,
          unstable_annotations: [],
          unstable_data: [],
          custom: {},
          steps: [],
          ...(msg.metadata || {})
        }
      };
    }
    if (msg.role === 'user') {
      const cleanMeta = { custom: {}, ...(msg.metadata || {}) };
      delete cleanMeta.steps;
      delete cleanMeta.unstable_state;
      delete cleanMeta.unstable_annotations;
      delete cleanMeta.unstable_data;
      return {
        ...msg,
        metadata: cleanMeta
      };
    }
    return msg;
  }, []);

  // External store adapter configuration for @assistant-ui/react
  const storeAdapter = {
    messages,
    setMessages,
    isRunning,
    convertMessage,
    onNew: async (message) => {
      await onNewMessage(message);
    },
    onCancel: async () => {
      stopStream();
    }
  };

  // Instantiate runtime with useExternalStoreRuntime from @assistant-ui/react
  const runtime = useExternalStoreRuntime(storeAdapter);

  return {
    runtime,
    messages,
    thoughts,
    sdkConversationId,
    isRunning,
    convertMessage,
    onNewMessage,
    connectStream,
    stopStream,
    saveChatHistory
  };
}

