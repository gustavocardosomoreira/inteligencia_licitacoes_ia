import React, { useState, useEffect } from 'react';
import { Settings, Plus, Trash2, ArrowUp, ArrowDown, Edit2, CheckCircle2, XCircle, ShieldAlert, Cpu } from 'lucide-react';

const API_BASE = 'http://localhost:8000/api';

export function ConfigPage() {
  const [providers, setProviders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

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
    enabled: true,
    priority: 1
  });

  const fetchProviders = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/config/llm`);
      if (res.ok) {
        const data = await res.json();
        setProviders(data);
      } else {
        throw new Error('Falha ao carregar provedores de LLM.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProviders();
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
      enabled: true,
      priority: providers.length + 1
    });
    setShowForm(true);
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
        fetchProviders();
      } else {
        alert('Erro ao excluir provedor.');
      }
    } catch (err) {
      alert(`Erro: ${err.message}`);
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
        fetchProviders();
      } else {
        const errData = await res.json();
        alert(`Erro ao salvar: ${errData.detail || 'Falha na requisição'}`);
      }
    } catch (err) {
      alert(`Erro: ${err.message}`);
    }
  };

  const handleMovePriority = async (index, direction) => {
    if (direction === 'up' && index === 0) return;
    if (direction === 'down' && index === providers.length - 1) return;

    const newProviders = [...providers];
    const targetIndex = direction === 'up' ? index - 1 : index + 1;
    const temp = newProviders[index];
    newProviders[index] = newProviders[targetIndex];
    newProviders[targetIndex] = temp;

    const orderedIds = newProviders.map((p) => p.id);

    try {
      const res = await fetch(`${API_BASE}/config/llm/order`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: orderedIds })
      });
      if (res.ok) {
        fetchProviders();
      }
    } catch (err) {
      console.error('Error updating order:', err);
    }
  };

  return (
    <div style={{ padding: '32px 40px', maxWidth: '1100px', margin: '0 auto' }}>
      {/* Page Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '28px' }}>
        <div>
          <h1 style={{ fontSize: '24px', fontWeight: '700', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Cpu size={24} color="var(--color-primary)" /> Configuração do LiteLLM Router
          </h1>
          <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', marginTop: '4px' }}>
            Gerencie os provedores LLM (OpenAI, Anthropic, Gemini, Groq, Ollama, vLLM) com suporte a rotação dinâmica e fallback.
          </p>
        </div>

        <button onClick={handleOpenNew} className="codex-pill-btn" style={{ padding: '8px 16px', fontSize: '13px' }}>
          <Plus size={16} /> Adicionar Provedor
        </button>
      </div>

      {error && (
        <div style={{ padding: '12px 16px', backgroundColor: '#fef2f2', border: '1px solid #fca5a5', borderRadius: 'var(--radius-md)', color: '#991b1b', marginBottom: '20px', fontSize: '14px' }}>
          <ShieldAlert size={16} style={{ display: 'inline', marginRight: '8px' }} /> {error}
        </div>
      )}

      {/* Form Modal / Panel */}
      {showForm && (
        <div className="codex-card" style={{ marginBottom: '28px', padding: '24px', borderLeft: '4px solid var(--color-primary)' }}>
          <h3 style={{ fontSize: '16px', fontWeight: '600', marginBottom: '16px', color: 'var(--color-text)' }}>
            {editingId ? 'Editar Provedor LLM' : 'Novo Provedor LLM'}
          </h3>

          <form onSubmit={handleSubmit} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Nome do Provedor</label>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: OpenAI GPT-4o ou Groq Llama 3"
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
                placeholder="Ex: openai/gpt-4o, groq/llama-3.3-70b-versatile, gemini/gemini-1.5-pro"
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
                placeholder="sk-..."
                value={formData.api_key}
                onChange={(e) => setFormData({ ...formData, api_key: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>API Base URL (Opcional)</label>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: http://localhost:11434 ou https://api.openai.com/v1"
                value={formData.api_base}
                onChange={(e) => setFormData({ ...formData, api_base: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Timeout (segundos)</label>
              <input
                type="number"
                className="codex-input"
                value={formData.timeout}
                onChange={(e) => setFormData({ ...formData, timeout: parseInt(e.target.value) || 30 })}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)' }}>Tentativas de Retry</label>
              <input
                type="number"
                className="codex-input"
                value={formData.retries}
                onChange={(e) => setFormData({ ...formData, retries: parseInt(e.target.value) || 1 })}
              />
            </div>

            <div style={{ gridColumn: 'span 2', display: 'flex', alignItems: 'center', gap: '12px', marginTop: '8px' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontSize: '13px', fontWeight: '500' }}>
                <input
                  type="checkbox"
                  checked={formData.enabled}
                  onChange={(e) => setFormData({ ...formData, enabled: e.target.checked })}
                />
                Habilitar este provedor no Router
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

      {/* Providers Table / List */}
      {loading ? (
        <div style={{ textAlign: 'center', padding: '40px', color: 'var(--color-text-muted)' }}>Carregando provedores...</div>
      ) : providers.length === 0 ? (
        <div className="codex-card" style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
          Nenhum provedor de LLM cadastrado. Clique em <strong>"Adicionar Provedor"</strong> para cadastrar.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {providers.map((p, idx) => (
            <div
              key={p.id}
              className="codex-card"
              style={{
                display: 'flex',
                alignItems: 'center',
                justify: 'space-between',
                padding: '16px 20px',
                opacity: p.enabled ? 1 : 0.6
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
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

                <div style={{ minWidth: '32px', textAlign: 'center', fontWeight: '700', fontFamily: 'var(--font-mono)', color: 'var(--color-primary)' }}>
                  #{idx + 1}
                </div>

                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <h4 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--color-text)' }}>{p.name}</h4>
                    {p.enabled ? (
                      <span className="codex-badge codex-badge-match" style={{ fontSize: '10px' }}>
                        <CheckCircle2 size={10} /> Ativo
                      </span>
                    ) : (
                      <span className="codex-badge codex-badge-discard" style={{ fontSize: '10px' }}>
                        <XCircle size={10} /> Inativo
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', marginTop: '2px' }}>
                    Modelo: <span style={{ color: 'var(--color-text-secondary)' }}>{p.model}</span>
                    {p.api_base && <span> | Base: {p.api_base}</span>}
                    <span> | Timeout: {p.timeout || 30}s</span>
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <button
                  onClick={() => handleEdit(p)}
                  className="codex-pill-btn codex-pill-btn-secondary"
                  style={{ padding: '6px 12px', fontSize: '12px' }}
                >
                  <Edit2 size={13} /> Editar
                </button>

                <button
                  onClick={() => handleDelete(p.id)}
                  className="codex-pill-btn codex-pill-btn-secondary"
                  style={{ padding: '6px 12px', fontSize: '12px', color: '#ef4444' }}
                >
                  <Trash2 size={13} /> Excluir
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
