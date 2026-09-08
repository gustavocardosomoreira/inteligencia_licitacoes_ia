import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Settings, Plus, Trash2, ArrowUp, ArrowDown, Edit2, CheckCircle2, XCircle, ShieldAlert, Cpu, ExternalLink, Activity, Power, DollarSign, Layers, GripVertical, Sparkles, Eye, EyeOff, PanelRight } from 'lucide-react';
import { API_BASE } from '../config/api';
import { readJson, responseErrorMessage } from '../services/httpResponse';

export function ConfigPage() {
  const showThinking = useWorkspaceStore((state) => state.showThinking);
  const setShowThinking = useWorkspaceStore((state) => state.setShowThinking);
  const defaultChatLayout = useWorkspaceStore((state) => state.defaultChatLayout);
  const setDefaultChatLayout = useWorkspaceStore((state) => state.setDefaultChatLayout);

  const [providers, setProviders] = useState([]);
  const [statusData, setStatusData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [period, setPeriod] = useState('today'); // 'today' | 'week' | 'month'
  const [routerTest, setRouterTest] = useState({ status: 'idle', message: '', modelUsed: null });

  // Drag-and-Drop state
  const [draggedIndex, setDraggedIndex] = useState(null);
  const [dragOverIndex, setDragOverIndex] = useState(null);

  // Form State
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [formData, setFormData] = useState({
    name: '',
    model: '',
    api_key: '',
    api_base: '',
    input_token_limit: 128000,
    output_token_limit: 4096,
    monthly_cost_limit: 100.0,
    timeout: 30,
    retries: 1,
    max_retries: 3,
    base_backoff_seconds: 1.0,
    tier: 'any',
    enabled: true,
    priority: 1
  });

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [provRes, statusRes] = await Promise.all([
        fetch(`${API_BASE}/config/llm`),
        fetch(`${API_BASE}/llm/status`)
      ]);

      if (provRes.ok) {
        const data = await readJson(provRes, 'Lista de provedores');
        setProviders(data);
      } else {
        throw new Error(await responseErrorMessage(
          provRes,
          'Falha ao carregar provedores de LLM',
        ));
      }

      if (statusRes.ok) {
        const sData = await readJson(statusRes, 'Status dos provedores');
        setStatusData(sData.providers || []);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 15000);
    return () => clearInterval(interval);
  }, []);

  const handleOpenNew = () => {
    setEditingId(null);
    setFormData({
      name: '',
      model: 'openai/gpt-4o',
      api_key: '',
      api_base: '',
      input_token_limit: 128000,
      output_token_limit: 4096,
      monthly_cost_limit: 100.0,
      timeout: 30,
      retries: 1,
      max_retries: 3,
      base_backoff_seconds: 1.0,
      tier: 'any',
      enabled: true,
      priority: providers.length + 1
    });
    setShowForm(true);
  };

  const handleTestRouter = async () => {
    setRouterTest({ status: 'loading', message: '', modelUsed: null });
    try {
      const res = await fetch(`${API_BASE}/llm/test`, { method: 'POST' });
      if (!res.ok) {
        throw new Error(await responseErrorMessage(res, 'Falha ao testar o RouterLLM'));
      }

      const data = await readJson(res, 'Teste do RouterLLM');
      setRouterTest({
        status: 'success',
        message: data.response || '(resposta vazia)',
        modelUsed: data.model_used || null
      });
      fetchData();
    } catch (err) {
      setRouterTest({ status: 'error', message: err.message, modelUsed: null });
    }
  };

  const handleEdit = (provider) => {
    setEditingId(provider.id);
    setFormData({
      name: provider.name || '',
      model: provider.model || '',
      api_key: provider.api_key || '',
      api_base: provider.api_base || '',
      input_token_limit: provider.input_token_limit || 128000,
      output_token_limit: provider.output_token_limit || 4096,
      monthly_cost_limit: provider.monthly_cost_limit || 100.0,
      timeout: provider.timeout || 30,
      retries: provider.retries || 1,
      max_retries: provider.max_retries !== undefined ? provider.max_retries : 3,
      base_backoff_seconds: provider.base_backoff_seconds !== undefined ? provider.base_backoff_seconds : 1.0,
      tier: provider.tier || 'any',
      enabled: provider.enabled !== undefined ? provider.enabled : true,
      priority: provider.priority || 1
    });
    setShowForm(true);
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Tem certeza que deseja remover este provedor de LLM?')) return;
    try {
      const res = await fetch(`${API_BASE}/config/llm/${id}`, { method: 'DELETE' });
      if (res.ok) {
        fetchData();
      } else {
        alert('Erro ao excluir provedor.');
      }
    } catch (err) {
      alert(`Erro: ${err.message}`);
    }
  };

  const handleToggle = async (id, currentEnabled) => {
    const nextState = !currentEnabled;
    try {
      const res = await fetch(`${API_BASE}/config/llm/${id}/toggle`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: nextState })
      });
      if (res.ok) {
        fetchData();
      }
    } catch (err) {
      console.error('Erro ao alternar status:', err);
    }
  };

  const handleTierChange = async (provider, newTier) => {
    try {
      const updated = { ...provider, tier: newTier };
      const res = await fetch(`${API_BASE}/config/llm/${provider.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updated)
      });
      if (res.ok) {
        fetchData();
      }
    } catch (err) {
      console.error('Erro ao atualizar tier:', err);
    }
  };


  const handleSubmit = async (e) => {
    e.preventDefault();
    try {
      const url = editingId ? `${API_BASE}/config/llm/${editingId}` : `${API_BASE}/config/llm`;
      const method = editingId ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(formData)
      });

      if (res.ok) {
        setShowForm(false);
        fetchData();
      } else {
        const message = await responseErrorMessage(
          res,
          'Falha ao salvar o provedor de LLM',
        );
        alert(`Erro ao salvar: ${message}`);
      }
    } catch (err) {
      alert(`Erro: ${err.message}`);
    }
  };

  const handleReorder = async (fromIndex, toIndex) => {
    if (fromIndex === null || toIndex === null || fromIndex === toIndex) return;
    if (fromIndex < 0 || fromIndex >= providers.length) return;
    if (toIndex < 0 || toIndex >= providers.length) return;

    const newProviders = [...providers];
    const [movedItem] = newProviders.splice(fromIndex, 1);
    newProviders.splice(toIndex, 0, movedItem);

    setProviders(newProviders);

    const orderedIds = newProviders.map((p) => p.id);

    try {
      const res = await fetch(`${API_BASE}/config/llm/order`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: orderedIds })
      });
      if (res.ok) {
        fetchData();
      } else {
        fetchData();
      }
    } catch (err) {
      console.error('Error updating order:', err);
      fetchData();
    }
  };

  const handleMovePriority = (index, direction) => {
    if (direction === 'up' && index === 0) return;
    if (direction === 'down' && index === providers.length - 1) return;
    const targetIndex = direction === 'up' ? index - 1 : index + 1;
    handleReorder(index, targetIndex);
  };

  const getStatusObj = (id) => statusData.find((s) => s.id === id);

  return (
    <div style={{ padding: '24px 32px', maxWidth: '1150px', margin: '0 auto', height: '100%', overflowY: 'auto', boxSizing: 'border-box' }}>
      {/* Page Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
        <div>
          <h1 style={{ fontSize: '22px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-primary)', display: 'flex', alignItems: 'center', gap: '10px', letterSpacing: '-0.3px' }}>
            <Cpu size={22} color="var(--color-primary)" /> Router LLM — Resiliência & Telemetria
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--color-text-secondary)', marginTop: '4px', fontFamily: 'var(--font-sans)' }}>
            Monitoramento em tempo real de Circuit Breaker, Exponential Backoff, Contador de Tokens e Estimador de Custo.
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          {/* Period Selector */}
          <div style={{ display: 'flex', backgroundColor: 'var(--color-surface)', borderRadius: 'var(--radius-card)', border: '1px solid var(--color-border)', padding: '2px' }}>
            {['today', 'week', 'month'].map((p) => (
              <button
                key={p}
                onClick={() => setPeriod(p)}
                style={{
                  padding: '4px 12px',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: '11px',
                  fontWeight: '700',
                  fontFamily: 'var(--font-sans)',
                  border: 'none',
                  backgroundColor: period === p ? 'var(--color-primary)' : 'transparent',
                  color: period === p ? '#ffffff' : 'var(--color-text-muted)',
                  cursor: 'pointer',
                  transition: 'all 0.15s ease'
                }}
              >
                {p === 'today' ? 'Hoje' : p === 'week' ? '7 Dias' : '30 Dias'}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={handleTestRouter}
            disabled={routerTest.status === 'loading'}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '6px 14px', fontSize: '12px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}
          >
            <Activity size={14} /> {routerTest.status === 'loading' ? 'Testando...' : 'Testar Router'}
          </button>

          <button onClick={handleOpenNew} className="codex-pill-btn" style={{ padding: '6px 14px', fontSize: '12px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}>
            <Plus size={14} /> Adicionar Provedor
          </button>
        </div>
      </div>

      {routerTest.status !== 'idle' && routerTest.status !== 'loading' && (
        <div
          style={{
            padding: '12px 16px',
            backgroundColor: routerTest.status === 'success' ? 'rgba(34, 197, 94, 0.1)' : 'var(--color-danger-bg)',
            border: `1px solid ${routerTest.status === 'success' ? 'rgba(34, 197, 94, 0.35)' : 'var(--color-danger-border)'}`,
            borderRadius: 'var(--radius-card)',
            color: routerTest.status === 'success' ? '#22c55e' : 'var(--color-danger)',
            marginBottom: '20px',
            fontSize: '12px',
            fontFamily: 'var(--font-sans)'
          }}
        >
          <strong>{routerTest.status === 'success' ? 'Router OK' : 'Falha no Router'}</strong>
          {routerTest.modelUsed && <span> · {routerTest.modelUsed}</span>}
          <div style={{ marginTop: '4px', fontFamily: 'var(--font-mono)', color: 'var(--color-text-secondary)', whiteSpace: 'pre-wrap' }}>
            {routerTest.message}
          </div>
        </div>
      )}

      {error && (
        <div style={{ padding: '12px 16px', backgroundColor: 'var(--color-danger-bg)', border: '1px solid var(--color-danger-border)', borderRadius: 'var(--radius-card)', color: 'var(--color-danger)', marginBottom: '20px', fontSize: '13px', fontFamily: 'var(--font-sans)' }}>
          <ShieldAlert size={16} style={{ display: 'inline', marginRight: '8px' }} /> {error}
        </div>
      )}

      {/* Form Modal / Panel */}
      {showForm && (
        <div className="codex-card" style={{ marginBottom: '28px', padding: '20px', borderLeft: '4px solid var(--color-primary)', backgroundColor: 'var(--color-surface)' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '700', fontFamily: 'var(--font-display)', marginBottom: '16px', color: 'var(--color-primary)' }}>
            {editingId ? 'Editar Provedor LLM' : 'Novo Provedor LLM'}
          </h3>

          <form onSubmit={handleSubmit} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Nome do Provedor</label>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: Gemini 1.5 Flash ou Groq Llama 3"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Modelo (LiteLLM Format)</label>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: gemini/gemini-1.5-flash, openai/gpt-4o, groq/llama-3.3-70b-versatile"
                value={formData.model}
                onChange={(e) => setFormData({ ...formData, model: e.target.value })}
                required
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>API Key</label>
              <input
                type="password"
                className="codex-input"
                placeholder="sk-... / AIza..."
                value={formData.api_key}
                onChange={(e) => setFormData({ ...formData, api_key: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>API Base URL (Opcional)</label>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: http://localhost:11434"
                value={formData.api_base}
                onChange={(e) => setFormData({ ...formData, api_base: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Max Retries (Intra-Provedor Backoff)</label>
              <input
                type="number"
                className="codex-input"
                value={formData.max_retries}
                onChange={(e) => setFormData({ ...formData, max_retries: parseInt(e.target.value) || 3 })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Base Backoff (segundos)</label>
              <input
                type="number"
                step="0.5"
                className="codex-input"
                value={formData.base_backoff_seconds}
                onChange={(e) => setFormData({ ...formData, base_backoff_seconds: parseFloat(e.target.value) || 1.0 })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Tier do Provedor (Papel Agêntico)</label>
              <select
                className="codex-input"
                value={formData.tier}
                onChange={(e) => setFormData({ ...formData, tier: e.target.value })}
              >
                <option value="any">Qualquer / Fallback Geral (any)</option>
                <option value="maestro">Maestro / Orquestrador Pro (maestro)</option>
                <option value="worker">Worker / Micro-Skill Flash (worker)</option>
              </select>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginTop: '20px' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontSize: '13px', fontWeight: '500' }}>
                <input
                  type="checkbox"
                  checked={formData.enabled}
                  onChange={(e) => setFormData({ ...formData, enabled: e.target.checked })}
                />
                Habilitar no Router
              </label>
            </div>


            <div style={{ gridColumn: 'span 2', display: 'flex', justifyContent: 'flex-end', gap: '12px', marginTop: '16px' }}>
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="codex-pill-btn codex-pill-btn-secondary"
                style={{ padding: '8px 16px', fontSize: '13px' }}
              >
                Cancelar
              </button>
              <button type="submit" className="codex-pill-btn" style={{ padding: '8px 16px', fontSize: '13px' }}>
                {editingId ? 'Salvar Alterações' : 'Cadastrar Provedor'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Preferências do Agente Maestro & Chat */}
      <div className="codex-card" style={{ marginBottom: '24px', padding: '20px 24px', backgroundColor: 'var(--color-surface)', borderLeft: '4px solid #0284c7' }}>
        <h3 style={{ fontSize: '15px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
          <Sparkles size={16} color="#0284c7" /> Preferências do Agente Maestro & Chat
        </h3>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px' }}>
          {/* Verbosity / Thinking Control */}
          <div style={{ padding: '14px', backgroundColor: 'var(--color-surface-subtle)', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
            <div style={{ fontSize: '12px', fontWeight: '700', color: 'var(--color-text)', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              {showThinking ? <Eye size={13} color="#0284c7" /> : <EyeOff size={13} color="#64748b" />}
              Exibição de Raciocínio (Chain-of-Thought)
            </div>
            <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginBottom: '10px' }}>
              Controla se as etapas internas e raciocínios dos subagentes são exibidos no chat.
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                onClick={() => setShowThinking(false)}
                className={`codex-pill-btn ${!showThinking ? '' : 'codex-pill-btn-secondary'}`}
                style={{
                  padding: '4px 12px',
                  fontSize: '11px',
                  backgroundColor: !showThinking ? '#0284c7' : 'transparent',
                  color: !showThinking ? '#ffffff' : 'var(--color-text-secondary)',
                  border: !showThinking ? '1px solid #0284c7' : '1px solid var(--color-border)'
                }}
              >
                Modo Conciso (Padrão)
              </button>
              <button
                type="button"
                onClick={() => setShowThinking(true)}
                className={`codex-pill-btn ${showThinking ? '' : 'codex-pill-btn-secondary'}`}
                style={{
                  padding: '4px 12px',
                  fontSize: '11px',
                  backgroundColor: showThinking ? '#0284c7' : 'transparent',
                  color: showThinking ? '#ffffff' : 'var(--color-text-secondary)',
                  border: showThinking ? '1px solid #0284c7' : '1px solid var(--color-border)'
                }}
              >
                Modo Detalhado (CoT Ativo)
              </button>
            </div>
          </div>

          {/* Default Window Layout */}
          <div style={{ padding: '14px', backgroundColor: 'var(--color-surface-subtle)', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
            <div style={{ fontSize: '12px', fontWeight: '700', color: 'var(--color-text)', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <PanelRight size={13} color="#0284c7" />
              Comportamento de Abertura do Chat (Desktop)
            </div>
            <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginBottom: '10px' }}>
              Define se ao clicar no botão ícone o assistente abre como janela flutuante inferior ou painel lateral.
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                onClick={() => setDefaultChatLayout('floating')}
                className={`codex-pill-btn ${defaultChatLayout === 'floating' ? '' : 'codex-pill-btn-secondary'}`}
                style={{
                  padding: '4px 12px',
                  fontSize: '11px',
                  backgroundColor: defaultChatLayout === 'floating' ? '#0284c7' : 'transparent',
                  color: defaultChatLayout === 'floating' ? '#ffffff' : 'var(--color-text-secondary)',
                  border: defaultChatLayout === 'floating' ? '1px solid #0284c7' : '1px solid var(--color-border)'
                }}
              >
                Janela Central Inferior
              </button>
              <button
                type="button"
                onClick={() => setDefaultChatLayout('drawer')}
                className={`codex-pill-btn ${defaultChatLayout === 'drawer' ? '' : 'codex-pill-btn-secondary'}`}
                style={{
                  padding: '4px 12px',
                  fontSize: '11px',
                  backgroundColor: defaultChatLayout === 'drawer' ? '#0284c7' : 'transparent',
                  color: defaultChatLayout === 'drawer' ? '#ffffff' : 'var(--color-text-secondary)',
                  border: defaultChatLayout === 'drawer' ? '1px solid #0284c7' : '1px solid var(--color-border)'
                }}
              >
                Painel Lateral (Drawer)
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Providers Detailed List */}
      {loading && providers.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '40px', color: 'var(--color-text-muted)' }}>Carregando dados de telemetria...</div>
      ) : providers.length === 0 ? (
        <div className="codex-card" style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
          Nenhum provedor de LLM cadastrado. Clique em <strong>"Adicionar Provedor"</strong> para cadastrar.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {providers.map((p, idx) => {
            const st = getStatusObj(p.id);
            const rawUsage = st?.usage?.[period];
            const usageObj = {
              total_tokens: rawUsage?.total_tokens || 0,
              prompt_tokens: rawUsage?.prompt_tokens || 0,
              completion_tokens: rawUsage?.completion_tokens || 0,
              estimated_cost: rawUsage?.estimated_cost || 0.0,
              call_count: rawUsage?.call_count || 0
            };
            const cbState = st?.circuit_state || 'closed';
            const isRateLimited = st?.rate_limited || false;

            return (
              <div
                key={p.id}
                draggable
                onDragStart={(e) => {
                  setDraggedIndex(idx);
                  e.dataTransfer.effectAllowed = 'move';
                  e.dataTransfer.setData('text/plain', idx.toString());
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.dataTransfer.dropEffect = 'move';
                  if (dragOverIndex !== idx) {
                    setDragOverIndex(idx);
                  }
                }}
                onDragLeave={() => {
                  if (dragOverIndex === idx) {
                    setDragOverIndex(null);
                  }
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (draggedIndex !== null && draggedIndex !== idx) {
                    handleReorder(draggedIndex, idx);
                  }
                  setDraggedIndex(null);
                  setDragOverIndex(null);
                }}
                onDragEnd={() => {
                  setDraggedIndex(null);
                  setDragOverIndex(null);
                }}
                className="codex-card"
                style={{
                  padding: '20px 24px',
                  borderLeft: `4px solid ${
                    !p.enabled ? '#6b7280' : cbState === 'open' ? '#ef4444' : cbState === 'half_open' || isRateLimited ? '#eab308' : '#22c55e'
                  }`,
                  opacity: draggedIndex === idx ? 0.4 : p.enabled ? 1 : 0.65,
                  borderTop: dragOverIndex === idx && draggedIndex !== idx ? '2px dashed var(--color-primary)' : undefined,
                  borderRight: dragOverIndex === idx && draggedIndex !== idx ? '2px dashed var(--color-primary)' : undefined,
                  borderBottom: dragOverIndex === idx && draggedIndex !== idx ? '2px dashed var(--color-primary)' : undefined,
                  boxShadow: dragOverIndex === idx && draggedIndex !== idx ? '0 0 12px rgba(59, 130, 246, 0.4)' : undefined,
                  transition: 'all 0.15s ease'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  {/* Left Column: Priority & Identity */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                    <div
                      style={{ cursor: 'grab', color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center' }}
                      title="Arrastar para reordenar prioridade"
                    >
                      <GripVertical size={20} />
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                      <button
                        disabled={idx === 0}
                        onClick={() => handleMovePriority(idx, 'up')}
                        className="codex-pill-btn codex-pill-btn-secondary"
                        style={{ padding: '2px 6px', opacity: idx === 0 ? 0.3 : 1 }}
                        title="Aumentar prioridade"
                      >
                        <ArrowUp size={12} />
                      </button>
                      <button
                        disabled={idx === providers.length - 1}
                        onClick={() => handleMovePriority(idx, 'down')}
                        className="codex-pill-btn codex-pill-btn-secondary"
                        style={{ padding: '2px 6px', opacity: idx === providers.length - 1 ? 0.3 : 1 }}
                        title="Diminuir prioridade"
                      >
                        <ArrowDown size={12} />
                      </button>
                    </div>

                    <div style={{ minWidth: '32px', textAlign: 'center', fontWeight: '700', fontFamily: 'var(--font-mono)', color: 'var(--color-primary)', fontSize: '18px', marginTop: '2px' }}>
                      #{idx + 1}
                    </div>

                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <h4 style={{ fontSize: '16px', fontWeight: '700', color: 'var(--color-text)' }}>{p.name}</h4>

                        {/* Toggle Button */}
                        <button
                          onClick={() => handleToggle(p.id, p.enabled)}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '4px',
                            padding: '3px 8px',
                            borderRadius: 'var(--radius-pill)',
                            fontSize: '11px',
                            fontWeight: '600',
                            border: 'none',
                            backgroundColor: p.enabled ? 'rgba(34, 197, 94, 0.15)' : 'rgba(107, 114, 128, 0.15)',
                            color: p.enabled ? '#22c55e' : '#9ca3af',
                            cursor: 'pointer'
                          }}
                        >
                          <Power size={11} /> {p.enabled ? 'ATIVO' : 'DESATIVADO'}
                        </button>

                        {/* Circuit State Badge */}
                        <span
                          style={{
                            fontSize: '10px',
                            padding: '2px 8px',
                            borderRadius: 'var(--radius-pill)',
                            fontFamily: 'var(--font-mono)',
                            fontWeight: '600',
                            backgroundColor:
                              cbState === 'open' ? 'rgba(239, 68, 68, 0.2)' : cbState === 'half_open' ? 'rgba(234, 179, 8, 0.2)' : 'rgba(34, 197, 94, 0.15)',
                            color: cbState === 'open' ? '#ef4444' : cbState === 'half_open' ? '#eab308' : '#22c55e'
                          }}
                        >
                          CIRCUIT: {cbState.toUpperCase()}
                        </span>

                        {/* Tier Selector Badge */}
                        <select
                          value={p.tier || 'any'}
                          onChange={(e) => handleTierChange(p, e.target.value)}
                          style={{
                            fontSize: '11px',
                            fontWeight: '600',
                            padding: '2px 8px',
                            borderRadius: 'var(--radius-pill)',
                            border: '1px solid var(--color-border)',
                            backgroundColor:
                              p.tier === 'maestro' ? 'rgba(239, 68, 68, 0.15)' : p.tier === 'worker' ? 'rgba(59, 130, 246, 0.15)' : 'rgba(107, 114, 128, 0.15)',
                            color: p.tier === 'maestro' ? '#ef4444' : p.tier === 'worker' ? '#3b82f6' : '#9ca3af',
                            cursor: 'pointer'
                          }}
                        >
                          <option value="any">TIER: ANY</option>
                          <option value="maestro">TIER: MAESTRO (PRO)</option>
                          <option value="worker">TIER: WORKER (FLASH)</option>
                        </select>

                        {isRateLimited && (
                          <span style={{ fontSize: '10px', padding: '2px 8px', borderRadius: 'var(--radius-pill)', backgroundColor: 'rgba(234, 179, 8, 0.2)', color: '#eab308', fontWeight: '600' }}>
                            ⚡ RATE LIMITED
                          </span>
                        )}

                      </div>

                      <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', marginTop: '4px' }}>
                        Modelo: <span style={{ color: 'var(--color-text-secondary)' }}>{p.model}</span>
                        <span> | Retries: {p.max_retries || 3}x</span>
                        <span> | Base Backoff: {p.base_backoff_seconds || 1.0}s</span>
                        <span> | Timeout: {p.timeout || 30}s</span>
                      </div>
                    </div>
                  </div>

                  {/* Actions & Links */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    {st?.dashboard_url && (
                      <a
                        href={st.dashboard_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="codex-pill-btn codex-pill-btn-secondary"
                        style={{ padding: '5px 10px', fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px', textDecoration: 'none' }}
                        title="Verificar limites e consumo no site do provedor"
                      >
                        <ExternalLink size={12} /> Provider Dashboard
                      </a>
                    )}

                    <button
                      onClick={() => handleEdit(p)}
                      className="codex-pill-btn codex-pill-btn-secondary"
                      style={{ padding: '5px 10px', fontSize: '11px' }}
                    >
                      <Edit2 size={12} /> Editar
                    </button>

                    <button
                      onClick={() => handleDelete(p.id)}
                      className="codex-pill-btn codex-pill-btn-secondary"
                      style={{ padding: '5px 10px', fontSize: '11px', color: '#ef4444' }}
                    >
                      <Trash2 size={12} /> Excluir
                    </button>
                  </div>
                </div>

                {/* Telemetry Metrics Row */}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px', marginTop: '16px', paddingTop: '16px', borderTop: '1px solid var(--color-border)' }}>
                  {/* Tokens */}
                  <div style={{ backgroundColor: 'var(--color-surface)', padding: '10px 14px', borderRadius: 'var(--radius-md)' }}>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                      <Layers size={12} color="var(--color-primary)" /> Tokens Consumidos
                    </div>
                    <div style={{ fontSize: '16px', fontWeight: '700', fontFamily: 'var(--font-mono)', marginTop: '2px', color: 'var(--color-text)' }}>
                      {usageObj.total_tokens.toLocaleString('pt-BR')}
                    </div>
                    <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                      P: {usageObj.prompt_tokens.toLocaleString()} | C: {usageObj.completion_tokens.toLocaleString()}
                    </div>
                  </div>

                  {/* Estimated Cost */}
                  <div style={{ backgroundColor: 'var(--color-surface)', padding: '10px 14px', borderRadius: 'var(--radius-md)' }}>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                      <DollarSign size={12} color="#22c55e" /> Custo Estimado
                    </div>
                    <div style={{ fontSize: '16px', fontWeight: '700', fontFamily: 'var(--font-mono)', marginTop: '2px', color: '#22c55e' }}>
                      ${usageObj.estimated_cost.toFixed(4)} USD
                    </div>
                    <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                      {usageObj.call_count} chamadas realizadas
                    </div>
                  </div>

                  {/* Last Call Latency */}
                  <div style={{ backgroundColor: 'var(--color-surface)', padding: '10px 14px', borderRadius: 'var(--radius-md)' }}>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                      <Activity size={12} color="#3b82f6" /> Útima Latência
                    </div>
                    <div style={{ fontSize: '16px', fontWeight: '700', fontFamily: 'var(--font-mono)', marginTop: '2px', color: 'var(--color-text)' }}>
                      {st?.last_call?.latency ? `${st.last_call.latency}s` : 'N/A'}
                    </div>
                    <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                      Status: {st?.last_call?.status || 'Sem chamadas'}
                    </div>
                  </div>

                  {/* Health / Circuit Status */}
                  <div style={{ backgroundColor: 'var(--color-surface)', padding: '10px 14px', borderRadius: 'var(--radius-md)' }}>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Status de Recuperação</div>
                    <div style={{ fontSize: '14px', fontWeight: '700', marginTop: '4px', color: cbState === 'open' ? '#ef4444' : '#22c55e' }}>
                      {cbState === 'open' ? `Cooldown: ${st?.circuit_cooldown_remaining || 0}s` : 'OK'}
                    </div>
                    <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                      Falhas na janela: {st?.circuit_failure_count || 0}/3
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
