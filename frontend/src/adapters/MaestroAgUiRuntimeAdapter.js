import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ExportedMessageRepository, useAuiState, useRemoteThreadListRuntime } from '@assistant-ui/react';
import { fromAgUiMessages, useAgUiRuntime } from '@assistant-ui/react-ag-ui';
import { HttpAgent } from '@ag-ui/client';
import { createClientMessageId, createRemoteThreadListAdapter } from './MaestroRuntimeAdapter';
import { useWorkspaceStore } from '../store/workspaceStore';
import { API_BASE } from '../config/api';

const empty = Object.freeze([]);
const noActivityPage = async () => {};

function useConversationRuntime({ apiBase, workspaceId, controls }) {
  const conversationId = useAuiState(s => s.threadListItem.remoteId);
  const showThinking = useWorkspaceStore(s => s.showThinking);
  const [loadedId, setLoadedId] = useState(null);
  const base = `${apiBase}/workspace/${workspaceId}/conversations/${encodeURIComponent(conversationId || '')}/agui`;
  const transport = useMemo(() => {
    let runId;
    let cancellation;
    const agent = new HttpAgent({
      url: `${base}/run`, threadId: conversationId || '',
      fetch: async (url, options) => {
        if (cancellation) await cancellation;
        options.signal?.throwIfAborted();
        runId = JSON.parse(options.body).runId;
        return fetch(url, options);
      },
    });
    return {
      agent,
      cancel() {
        if (!runId) return Promise.resolve();
        if (!cancellation) {
          cancellation = fetch(`${base}/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' })
            .then(response => {
              if (!response.ok) throw new Error(`Cancelamento AG-UI HTTP ${response.status}`);
            }).finally(() => { cancellation = undefined; });
        }
        return cancellation;
      },
    };
  }, [base, conversationId]);
  const history = useMemo(() => conversationId ? {
    async load() {
      const response = await fetch(`${base}/history`);
      if (!response.ok) throw new Error(`History HTTP ${response.status}`);
      const snapshot = await response.json();
      if (snapshot.threadId !== conversationId || !Array.isArray(snapshot.messages) || snapshot.running) {
        throw new Error('Histórico AG-UI indisponível para esta conversa.');
      }
      const repository = ExportedMessageRepository.fromArray(fromAgUiMessages(snapshot.messages));
      setLoadedId(conversationId);
      return repository;
    },
    // AGY is the authoritative durable history owner.
    async append() {},
  } : undefined, [base, conversationId]);

  const runtime = useAgUiRuntime({
    agent: transport.agent,
    adapters: { history },
    showThinking,
    unstable_enableMessageQueue: true,
    isSendDisabled: !conversationId || loadedId !== conversationId,
    onError(error) {
      if (String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)) {
        useWorkspaceStore.setState({ error: error.message });
      }
    },
  });
  useEffect(() => {
    if (!conversationId) return;
    const control = {
      cancel: transport.cancel,
      hasPendingInterrupts: () => runtime.unstable_getPendingInterrupts().length > 0,
      async reconcileHistory() {
        const repository = await history.load();
        // The AG-UI client also retains interrupts for resume validation.
        transport.agent.pendingInterrupts = [];
        runtime.thread.import(repository);
      },
    };
    const registry = controls.current;
    registry.set(conversationId, control);
    return () => {
      if (registry.get(conversationId) === control) registry.delete(conversationId);
    };
  }, [conversationId, controls, history, runtime, transport]);
  return runtime;
}

export function useMaestroAgUiRuntimeAdapter({ apiBase = API_BASE, workspaceId }) {
  const selected = useWorkspaceStore(s => s.activeThreadId);
  const currentWorkspaceId = useWorkspaceStore(s => s.currentWorkspace?.id);
  const lastSelected = useRef(null);
  const controls = useRef(new Map());
  const newThreadInitialization = useRef(null);
  if (String(currentWorkspaceId) === String(workspaceId)) lastSelected.current = selected;
  const catalog = useMemo(() => createRemoteThreadListAdapter({ apiBase, workspaceId }), [apiBase, workspaceId]);
  const onThreadIdChange = useCallback(id => {
    const state = useWorkspaceStore.getState();
    if (String(state.currentWorkspace?.id) !== String(workspaceId)) return;
    // Feeding an optimistic undefined back into the controlled input requests
    // another draft switch in the installed SDK, even during initialization.
    if (!id) return;
    if (state.conversationsLoadedForWorkspace !== workspaceId && !state.threads.some(t => t.id === id)) return;
    if (state.activeThreadId !== id) state.switchThread(id);
  }, [workspaceId]);
  function useThreadRuntime() {
    return useConversationRuntime({ apiBase, workspaceId, controls });
  }
  const runtime = useRemoteThreadListRuntime({
    adapter: catalog, runtimeHook: useThreadRuntime,
    threadId: lastSelected.current || undefined, onThreadIdChange,
  });
  // The catalog supplies the initial conversation; only explicit new-thread
  // intent or a send may initialize a native draft.
  const isRunning = useSyncExternalStore(runtime.thread.subscribe, () => runtime.thread.getState().isRunning);
  const prepareNewThread = event => {
    // The native switch is asynchronous. Share only its initialization promise,
    // not a pending message or a second queue.
    event?.preventDefault();
    const previous = runtime.threads.mainItem.getState();
    const draftId = runtime.threads.getState().newThreadId;
    const task = runtime.threads.switchToNewThread().then(async () => {
      const next = runtime.threads.mainItem.getState();
      if ((previous.remoteId && next.id === previous.id) || (draftId && next.id !== draftId)) {
        throw new Error('Não foi possível selecionar a nova conversa.');
      }
      const item = runtime.threads.getItemById(next.id);
      await item.initialize();
      return item;
    });
    newThreadInitialization.current = task;
    const clear = () => {
      if (newThreadInitialization.current === task) newThreadInitialization.current = null;
    };
    void task.then(clear, error => {
      clear();
      if (String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)) {
        useWorkspaceStore.setState({ error: error.message });
      }
    });
    return task;
  };
  const onNewMessage = async content => {
    const initialItem = runtime.threads.mainItem.getState();
    const selectedId = useWorkspaceStore.getState().activeThreadId;
    const initialization = newThreadInitialization.current;
    const text = (typeof content === 'string' ? content : content?.text || '').trim();
    if (!text || String(useWorkspaceStore.getState().currentWorkspace?.id) !== String(workspaceId)) return;
    const ids = content?.candidateIds ?? content?.candidate_ids ?? [];
    const envelope = {
      workspace_id: workspaceId,
      client_message_id: content?.client_message_id || createClientMessageId(),
      candidate_ids: [...new Set((Array.isArray(ids) ? ids : []).map(Number).filter(id => Number.isInteger(id) && id > 0))],
      ...(content?.candidate_id != null || content?.candidateId != null
        ? { candidate_id: content?.candidate_id ?? content?.candidateId } : {}),
      ...(content?.autonomous_candidate_id != null || content?.autonomousCandidateId != null
        ? { autonomous_candidate_id: content?.autonomous_candidate_id ?? content?.autonomousCandidateId } : {}),
      investigation_id: content?.investigationId ?? content?.investigation_id ?? null,
      show_reasoning: content?.show_reasoning ?? (useWorkspaceStore.getState().showThinking === true),
    };
    // Keep the send bound to the conversation selected at invocation. Await the
    // SDK catalog, item initialization and history; only its composer queues.
    try {
      await runtime.threads.getLoadThreadsPromise();
      const item = initialization ? await initialization
        : initialItem.remoteId ? runtime.threads.getItemById(initialItem.id)
        : selectedId ? runtime.threads.getItemById(selectedId)
          : runtime.threads.getItemById(initialItem.id);
      const { remoteId } = await item.initialize();
      const thread = runtime.threads.getById(item.getState().id);
      // initialize() intentionally resolves with the new remote ID before the
      // hosted main item necessarily reports it. Use the public thread send path
      // with that returned ID; assistant-ui keeps ownership of queuing/runtime state.
      if (initialization || (!initialItem.remoteId && !selectedId)) {
        if (String(useWorkspaceStore.getState().currentWorkspace?.id) !== String(workspaceId)) {
          throw new Error('O workspace mudou antes do envio.');
        }
        thread.append({ role: 'user', content: [{ type: 'text', text }],
          runConfig: { custom: { ...envelope, conversation_id: remoteId } }, steer: false });
        return true;
      }
      await new Promise((resolve, reject) => {
        let unsubscribe = () => {};
        const timer = setTimeout(() => finish(new Error('Não foi possível carregar a conversa para envio.')), 30000);
        function finish(error) {
          clearTimeout(timer);
          unsubscribe();
          if (error) reject(error); else resolve();
        }
        function check() {
          try {
            const state = thread.getState();
            if (!state.isLoading && !state.isSendDisabled) finish();
          } catch (error) { finish(error); }
        }
        unsubscribe = thread.subscribe(check);
        check();
      });
      if (String(useWorkspaceStore.getState().currentWorkspace?.id) !== String(workspaceId)) {
        throw new Error('O workspace mudou antes do envio.');
      }
      thread.composer.setText(text);
      thread.composer.setRunConfig({ custom: { ...envelope, conversation_id: remoteId } });
      thread.composer.send({ steer: false });
    } catch (error) {
      if (String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)) {
        useWorkspaceStore.setState({ error: error.message });
      }
      return false;
    }
    return true;
  };

  return {
    runtime, isRunning, onNewMessage,
    prepareNewThread,
    async cancelTurn() {
      const item = runtime.threads.mainItem.getState();
      const thread = runtime.threads.getById(item.id);
      const control = controls.current.get(item.remoteId);
      const parked = control?.hasPendingInterrupts();
      if (!thread.getState().isRunning && !parked) return;
      // This is the explicit user action, not the SDK's disconnect callback.
      const cancel = control?.cancel();
      thread.cancelRun();
      try {
        await cancel;
        // A parked run has no active stream to settle its interrupt. Import the
        // completed server history into the same native runtime and queue.
        if (parked) await control.reconcileHistory();
      }
      catch (error) {
        if (String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)) {
          useWorkspaceStore.setState({ error: error.message });
        }
      }
    },
    transport: 'agui',
    // Transitional view contract: the native runtime owns messages and activity.
    // The old adapter retains its separate view contract until cutover.
    activity: empty, turns: empty, activityHistoryHasMore: false,
    activityHistoryStatus: 'idle', activityHistoryLoading: false,
    activityHistoryError: null, loadMoreActivity: noActivityPage, sendError: null,
  };
}
