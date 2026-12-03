import React, { useEffect, useRef, useState } from 'react';
import {
  ThreadListItemPrimitive,
  ThreadListPrimitive,
  useAui,
  useAuiState,
} from '@assistant-ui/react';
import { Check, Pencil, Trash2 } from 'lucide-react';

function MaestroThreadListItem() {
  const aui = useAui();
  const threadId = useAuiState((state) => state.threadListItem.id);
  const title = useAuiState((state) => state.threadListItem.title) || 'Nova Conversa';
  const [editing, setEditing] = useState(false);
  const [draftTitle, setDraftTitle] = useState('');
  const [titleError, setTitleError] = useState('');
  const [saving, setSaving] = useState(false);

  const beginRename = () => {
    setDraftTitle(title);
    setTitleError('');
    setEditing(true);
  };

  const commitRename = async () => {
    if (saving) return;
    const normalized = draftTitle.trim().replace(/\s+/g, ' ');
    if (!normalized) {
      setTitleError('Digite um título para a conversa.');
      return;
    }
    if (normalized.length > 120) {
      setTitleError('O título deve ter no máximo 120 caracteres.');
      return;
    }
    setSaving(true);
    setTitleError('');
    try {
      await aui.threadListItem.rename(normalized);
      setEditing(false);
    } catch (error) {
      setTitleError(error?.message || 'Não foi possível renomear a conversa.');
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = (event) => {
    if (typeof window !== 'undefined' && typeof window.confirm === 'function'
      && !window.confirm(`Excluir a conversa "${title}"? As mensagens e a atividade serão removidas.`)) {
      event.preventDefault();
    }
  };

  const closeList = (event) => {
    event.currentTarget.closest('details')?.removeAttribute('open');
  };

  return (
    <ThreadListItemPrimitive.Root className="maestro-thread-item" data-thread-id={threadId}>
      {editing ? (
        <div className="maestro-thread-rename">
          <input
            autoFocus
            aria-label="Título da conversa"
            value={draftTitle}
            maxLength={120}
            disabled={saving}
            onChange={(event) => {
              setDraftTitle(event.target.value);
              setTitleError('');
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                commitRename();
              } else if (event.key === 'Escape') {
                event.preventDefault();
                setEditing(false);
                setTitleError('');
              }
            }}
          />
          {titleError && <span role="alert">{titleError}</span>}
        </div>
      ) : (
        <ThreadListItemPrimitive.Trigger className="maestro-thread-item-trigger" onClick={closeList}>
          <ThreadListItemPrimitive.Title fallback="Nova Conversa" />
        </ThreadListItemPrimitive.Trigger>
      )}

      {editing ? (
        <button
          type="button"
          aria-label="Salvar título"
          className="maestro-thread-action interactive-btn"
          disabled={saving}
          onClick={commitRename}
        >
          <Check size={13} />
        </button>
      ) : (
        <button
          type="button"
          aria-label={`Renomear ${title}`}
          className="maestro-thread-action interactive-btn"
          onClick={beginRename}
        >
          <Pencil size={12} />
        </button>
      )}

      <ThreadListItemPrimitive.Delete
        aria-label={`Excluir ${title}`}
        className="maestro-thread-action interactive-btn"
        onClick={confirmDelete}
      >
        <Trash2 size={12} />
      </ThreadListItemPrimitive.Delete>
    </ThreadListItemPrimitive.Root>
  );
}

const THREAD_LIST_COMPONENTS = { ThreadListItem: MaestroThreadListItem };

export function MaestroThreadSwitcher({ onNewThreadIntent }) {
  const activeTitle = useAuiState((state) => state.threadListItem.title);
  const detailsRef = useRef(null);

  useEffect(() => {
    const dismissOutside = (event) => {
      const details = detailsRef.current;
      if (!details?.open || details.contains(event.target)) return;
      details.open = false;
    };
    document.addEventListener('pointerdown', dismissOutside);
    return () => document.removeEventListener('pointerdown', dismissOutside);
  }, []);

  return (
    <details
      ref={detailsRef}
      className="maestro-thread-switcher"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && event.currentTarget.open) {
          event.preventDefault();
          event.currentTarget.open = false;
          event.currentTarget.querySelector('summary')?.focus();
        }
      }}
    >
      <summary className="maestro-thread-trigger interactive-btn" aria-label="Selecionar ou criar conversa">
        <span>{activeTitle || 'Agente Maestro'}</span>
        <span className="maestro-thread-caret" aria-hidden="true">▼</span>
      </summary>
      <ThreadListPrimitive.Root className="maestro-thread-listbox" aria-label="Lista de conversas do workspace">
        <ThreadListPrimitive.Items components={THREAD_LIST_COMPONENTS} />
        <div className="maestro-thread-separator" aria-hidden="true" />
        <ThreadListPrimitive.New
          className="maestro-thread-new interactive-btn"
          onClick={(event) => {
            onNewThreadIntent?.(event);
            event.currentTarget.closest('details')?.removeAttribute('open');
          }}
        >
          <span aria-hidden="true">+</span> Nova Conversa
        </ThreadListPrimitive.New>
      </ThreadListPrimitive.Root>
    </details>
  );
}
