import { useWorkspaceStore } from '../store/workspaceStore';

export function createClientMessageId() {
  const randomId = globalThis.crypto?.randomUUID?.();
  return randomId ? `user-${randomId}` : `user-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function createRemoteThreadListAdapter({ apiBase, workspaceId }) {
  const conversationsUrl = `${apiBase}/workspace/${workspaceId}/conversations`;
  const isCurrentWorkspace = () => (
    workspaceId != null
    && String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)
  );
  const toRemoteThread = (conversation) => ({
    status: 'regular',
    remoteId: conversation.id,
    title: conversation.title || 'Nova Conversa',
    ...(conversation.updated_at || conversation.created_at
      ? { lastMessageAt: new Date(conversation.updated_at || conversation.created_at) }
      : {}),
  });
  const request = async (url, options, fallbackMessage) => {
    let response;
    try {
      response = await fetch(url, options);
    } catch (error) {
      const message = error?.message || fallbackMessage;
      if (isCurrentWorkspace()) useWorkspaceStore.setState({ error: message });
      throw error;
    }
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      const error = new Error(detail.detail || `${fallbackMessage} (HTTP ${response.status}).`);
      error.status = response.status;
      if (isCurrentWorkspace()) useWorkspaceStore.setState({ error: error.message });
      throw error;
    }
    return response.json();
  };
  return {
    storeKey: `maestro-workspace:${apiBase}:${workspaceId || 'unbound'}`,
    list: async () => {
      if (!workspaceId) return { threads: [] };
      const conversations = await request(
        conversationsUrl,
        undefined,
        'Não foi possível carregar as conversas',
      );
      const catalog = Array.isArray(conversations) ? conversations : [];
      if (!isCurrentWorkspace()) return { threads: catalog.map(toRemoteThread) };
      const state = useWorkspaceStore.getState();
      if (state.conversationsLoadedForWorkspace !== workspaceId) {
        const selectedConversation = catalog.find((conversation) => conversation.id === state.activeThreadId)
          || catalog[0]
          || null;
        if (selectedConversation) {
          state.switchThread(selectedConversation.id, selectedConversation);
        } else {
          state.switchThread(null);
        }
        useWorkspaceStore.setState({ conversationsLoadedForWorkspace: workspaceId });
      }
      return { threads: catalog.map(toRemoteThread) };
    },
    fetch: async (threadId) => {
      const conversation = await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        undefined,
        'Não foi possível carregar a conversa',
      );
      if (isCurrentWorkspace()) useWorkspaceStore.getState().ensureConversationRuntime(conversation);
      return toRemoteThread(conversation);
    },
    initialize: async () => {
      const conversation = await request(
        conversationsUrl,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: 'Nova Conversa' }),
        },
        'Não foi possível criar a conversa',
      );
      if (isCurrentWorkspace()) useWorkspaceStore.getState().ensureConversationRuntime(conversation);
      return { remoteId: conversation.id };
    },
    rename: async (threadId, title) => {
      await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        },
        'Não foi possível renomear a conversa',
      );
    },
    delete: async (threadId) => {
      const data = await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        { method: 'DELETE' },
        'Não foi possível excluir a conversa',
      );
      if (!isCurrentWorkspace()) return;
      const store = useWorkspaceStore.getState();
      store.removeConversationRuntime(threadId);
      const replacement = data?.replacement_conversation;
      if (replacement && !useWorkspaceStore.getState().activeThreadId) {
        useWorkspaceStore.getState().switchThread(replacement.id, replacement);
      }
    },
    archive: async () => {
      throw new Error('Arquivamento de conversas não é suportado pelo WorkspaceStore.');
    },
    generateTitle: async () => new ReadableStream({
      start(controller) {
        controller.close();
      },
    }),
  };
}
