import React, { useEffect, useRef, useState } from 'react';
import { Power } from 'lucide-react';
import { API_BASE } from '../config/api';

export function LLMStatusBar() {
  const [providers, setProviders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [popoverMode, setPopoverMode] = useState(null);
  const barRef = useRef(null);
  const triggerRef = useRef(null);
  const suppressFocusOpenRef = useRef(false);

  const isPopoverOpen = popoverMode !== null;

  const fetchStatus = async () => {
    try {
      const res = await fetch(`${API_BASE}/llm/status`);
      if (res.ok) {
        const data = await res.json();
        setProviders(data.providers || []);
      }
    } catch (err) {
      console.error('Erro ao buscar status dos LLMs:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchStatus();
    const interval = setInterval(fetchStatus, 12000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (!isPopoverOpen) return undefined;

    const handlePointerDown = (event) => {
      if (!barRef.current?.contains(event.target)) {
        setPopoverMode(null);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key !== 'Escape') return;
      suppressFocusOpenRef.current = true;
      setPopoverMode(null);
      triggerRef.current?.focus();
      requestAnimationFrame(() => {
        suppressFocusOpenRef.current = false;
      });
    };

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isPopoverOpen]);

  const handleMouseEnter = () => {
    setPopoverMode((current) => current ?? 'hover');
  };

  const handleMouseLeave = () => {
    setPopoverMode((current) => (current === 'hover' ? null : current));
  };

  const handleFocusCapture = () => {
    if (suppressFocusOpenRef.current) return;
    setPopoverMode((current) => current ?? 'focus');
  };

  const handleBlurCapture = (event) => {
    if (event.currentTarget.contains(event.relatedTarget)) return;
    setPopoverMode((current) => (current === 'focus' ? null : current));
  };

  const handleToggle = async (providerId, currentEnabled, event) => {
    event.stopPropagation();
    const nextState = !currentEnabled;

    setProviders((prev) =>
      prev.map((provider) => (
        provider.id === providerId ? { ...provider, enabled: nextState } : provider
      ))
    );

    try {
      const res = await fetch(`${API_BASE}/config/llm/${providerId}/toggle`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: nextState }),
      });
      if (!res.ok) fetchStatus();
    } catch (err) {
      console.error('Erro ao alterar status do LLM:', err);
      fetchStatus();
    }
  };

  if (loading && providers.length === 0) {
    return null;
  }

  const getStatusColor = (provider) => {
    if (!provider.enabled) return '#6b7280';
    if (provider.circuit_state === 'open') return '#ef4444';
    if (provider.circuit_state === 'half_open' || provider.rate_limited) return '#eab308';
    return '#22c55e';
  };

  const getStatusLabel = (provider) => {
    if (!provider.enabled) return 'Inativo';
    if (provider.circuit_state === 'open') {
      return `Circuit Open (${provider.circuit_cooldown_remaining || 0}s)`;
    }
    if (provider.circuit_state === 'half_open') return 'Sonda Half-Open';
    if (provider.rate_limited) {
      return `Rate Limited (${provider.rate_limit_remaining_seconds || 0}s)`;
    }
    return 'Saudável';
  };

  const getStatusKind = (provider) => {
    if (!provider.enabled) return 'disabled';
    if (provider.circuit_state === 'open') return 'error';
    if (provider.circuit_state === 'half_open' || provider.rate_limited) return 'warning';
    return 'healthy';
  };

  const formatModelName = (fullModel = '') => {
    const parts = fullModel.split('/');
    return parts[parts.length - 1] || fullModel;
  };

  const visibleProviders = [...providers]
    .sort((left, right) => {
      if (left.enabled !== right.enabled) return left.enabled ? -1 : 1;
      return (left.priority ?? Number.MAX_SAFE_INTEGER) - (right.priority ?? Number.MAX_SAFE_INTEGER);
    });

  if (visibleProviders.length === 0) return null;

  const enabledProviders = providers.filter((provider) => provider.enabled);
  const overallStatusKind = enabledProviders.length === 0
    ? 'disabled'
    : enabledProviders.some((provider) => getStatusKind(provider) === 'error')
      ? 'error'
      : enabledProviders.some((provider) => getStatusKind(provider) === 'warning')
        ? 'warning'
        : 'healthy';
  const overallStatusColor = {
    disabled: '#6b7280',
    error: '#ef4444',
    warning: '#eab308',
    healthy: '#22c55e',
  }[overallStatusKind];
  const overallStatusLabel = {
    disabled: 'Nenhum provider ativo',
    error: 'Provider com falha',
    warning: 'Provider com atenção',
    healthy: 'Providers saudáveis',
  }[overallStatusKind];

  return (
    <div
      ref={barRef}
      className="llm-status-bar"
      data-testid="llm-status-bar"
      aria-label="Status dos provedores LLM"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      onFocusCapture={handleFocusCapture}
      onBlurCapture={handleBlurCapture}
    >
      <button
        ref={triggerRef}
        type="button"
        className="llm-status-dot-trigger"
        data-status={overallStatusKind}
        data-testid="llm-status-trigger"
        aria-label={`${overallStatusLabel}. ${enabledProviders.length} provider${enabledProviders.length === 1 ? '' : 's'} ativo${enabledProviders.length === 1 ? '' : 's'}. Abrir lista.`}
        aria-expanded={isPopoverOpen}
        aria-controls="llm-status-popover"
        onClick={() => setPopoverMode((current) => (current === 'pinned' ? null : 'pinned'))}
      >
        <span className="llm-status-trigger-visual" aria-hidden="true">
          <span
            className="llm-status-dot"
            style={{ backgroundColor: overallStatusColor }}
          />
        </span>
      </button>

      <div
        id="llm-status-popover"
        className="llm-status-popover"
        data-open={isPopoverOpen ? 'true' : 'false'}
        data-testid="llm-status-popover"
        role="group"
        aria-label="Providers LLM"
      >
        <div className="llm-status-popover-heading">
          <strong>Providers LLM</strong>
          <span>{enabledProviders.length} ativos</span>
        </div>

        <div className="llm-status-provider-list">
          {visibleProviders.map((provider) => {
            const statusText = getStatusLabel(provider);
            const statusKind = getStatusKind(provider);

            return (
              <div key={provider.id} className="llm-status-provider-row">
                <span
                  className="llm-status-provider-dot"
                  data-status={statusKind}
                  style={{ backgroundColor: getStatusColor(provider) }}
                  aria-hidden="true"
                />
                <div className="llm-status-provider-copy">
                  <strong>{provider.name}</strong>
                  <span>{formatModelName(provider.model)} · {statusText}</span>
                </div>
                <button
                  type="button"
                  className="llm-status-toggle"
                  aria-label={`${provider.enabled ? 'Desativar' : 'Ativar'} ${provider.name}`}
                  onClick={(event) => handleToggle(provider.id, provider.enabled, event)}
                >
                  <Power size={13} aria-hidden="true" />
                  <span>{provider.enabled ? 'Desativar' : 'Ativar'}</span>
                </button>
              </div>
            );
          })}
        </div>

      </div>
    </div>
  );
}
