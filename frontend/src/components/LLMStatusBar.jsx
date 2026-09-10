import React, { useState, useEffect } from 'react';
import { Activity, Power, ShieldAlert, Cpu } from 'lucide-react';
import { API_BASE } from '../config/api';

export function LLMStatusBar() {
  const [providers, setProviders] = useState([]);
  const [loading, setLoading] = useState(true);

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

  const handleToggle = async (providerId, currentEnabled, e) => {
    e.stopPropagation();
    const nextState = !currentEnabled;

    // Optimistic UI update
    setProviders((prev) =>
      prev.map((p) => (p.id === providerId ? { ...p, enabled: nextState } : p))
    );

    try {
      const res = await fetch(`${API_BASE}/config/llm/${providerId}/toggle`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: nextState })
      });
      if (!res.ok) {
        // Rollback on failure
        fetchStatus();
      }
    } catch (err) {
      console.error('Erro ao alterar status do LLM:', err);
      fetchStatus();
    }
  };

  if (loading && providers.length === 0) {
    return null;
  }

  // Display top 3 providers by priority
  const topProviders = providers.slice(0, 3);

  const getStatusColor = (p) => {
    if (!p.enabled) return '#6b7280'; // Gray
    if (p.circuit_state === 'open') return '#ef4444'; // Red
    if (p.circuit_state === 'half_open' || p.rate_limited) return '#eab308'; // Yellow
    return '#22c55e'; // Green
  };

  const getStatusLabel = (p) => {
    if (!p.enabled) return 'Inativo';
    if (p.circuit_state === 'open') return `Circuit Open (${p.circuit_cooldown_remaining || 0}s)`;
    if (p.circuit_state === 'half_open') return 'Sonda Half-Open';
    if (p.rate_limited) return `Rate Limited (${p.rate_limit_remaining_seconds || 0}s)`;
    return 'Saudável';
  };

  const formatModelName = (fullModel) => {
    const parts = fullModel.split('/');
    const name = parts[parts.length - 1];
    return name.length > 18 ? name.substring(0, 16) + '…' : name;
  };

  return (
    <div className="llm-status-bar" style={{ display: 'flex', alignItems: 'center', gap: '8px', marginLeft: '16px', marginRight: 'auto' }}>
      <div className="llm-status-label" style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--color-text-muted)', fontWeight: '600', marginRight: '4px' }}>
        <Activity size={13} color="var(--color-primary)" />
        <span>ROUTER LLM:</span>
      </div>

      {topProviders.map((p) => {
        const dotColor = getStatusColor(p);
        const statusText = getStatusLabel(p);

        return (
          <div
            key={p.id}
            className="llm-status-provider"
            onClick={(e) => handleToggle(p.id, p.enabled, e)}
            title={`Provedor: ${p.name}\nModelo: ${p.model}\nStatus: ${statusText}\nLatência: ${p.last_call?.latency ? p.last_call.latency + 's' : 'N/A'}\nTokens Hoje: ${p.usage?.today?.total_tokens || 0}\nClique para ${p.enabled ? 'desativar' : 'ativar'}`}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '3px 9px',
              backgroundColor: p.enabled ? 'var(--color-surface-hover)' : '#1f2937',
              border: `1px solid ${p.enabled ? 'var(--color-border)' : '#374151'}`,
              borderRadius: 'var(--radius-pill)',
              cursor: 'pointer',
              fontSize: '11px',
              fontFamily: 'var(--font-mono)',
              color: p.enabled ? 'var(--color-text)' : '#9ca3af',
              transition: 'all 0.15s ease',
              userSelect: 'none'
            }}
          >
            <span
              style={{
                width: '7px',
                height: '7px',
                borderRadius: '50%',
                backgroundColor: dotColor,
                boxShadow: p.enabled && dotColor !== '#6b7280' ? `0 0 6px ${dotColor}` : 'none',
                display: 'inline-block'
              }}
            />
            <span style={{ fontWeight: '600' }}>#{p.priority ?? (topProviders.indexOf(p) + 1)}</span>
            <span>{formatModelName(p.model)}</span>
            <Power
              size={11}
              style={{
                marginLeft: '2px',
                color: p.enabled ? 'var(--color-primary)' : '#6b7280',
                opacity: 0.7
              }}
            />
          </div>
        );
      })}
    </div>
  );
}
