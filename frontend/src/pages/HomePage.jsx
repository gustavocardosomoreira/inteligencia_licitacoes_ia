import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Search, Folder, ArrowRight, Loader2, Sparkles } from 'lucide-react';

export function HomePage() {
  const [prompt, setPrompt] = useState('');
  const [tipoBusca, setTipoBusca] = useState('editais'); // 'editais', 'atas', 'ambos'
  const createWorkspace = useWorkspaceStore((state) => state.createWorkspace);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const workspacesHistory = useWorkspaceStore((state) => state.workspacesHistory);
  const fetchWorkspacesHistory = useWorkspaceStore((state) => state.fetchWorkspacesHistory);
  const isLoadingWorkspace = useWorkspaceStore((state) => state.isLoadingWorkspace);

  useEffect(() => {
    fetchWorkspacesHistory();
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (prompt.trim()) {
      createWorkspace(prompt.trim(), { objeto: prompt.trim() }, 200, tipoBusca);
    }
  };

  return (
    <div style={{ maxWidth: '880px', margin: '24px auto', padding: '0 20px', overflowY: 'auto', maxHeight: 'calc(100vh - 55px)' }}>
      {/* Hero Section */}
      <div style={{ textAlign: 'center', marginBottom: '28px' }}>
        <h1 style={{ fontSize: '24px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-primary)', letterSpacing: '-0.4px', marginBottom: '6px' }}>
          Levantamento de Mercado PNCP & Atas RP
        </h1>
        <p style={{ fontSize: '13px', color: 'var(--color-text-secondary)', maxWidth: '580px', margin: '0 auto', lineHeight: '1.5' }}>
          Pesquise editais e atas de registro de preços no PNCP com estruturação agêntica, extração automatizada de metadados e relatório estatístico (Art. 23 da Lei 14.133/2021).
        </p>
      </div>

      {/* Input Card */}
      <div className="codex-card" style={{ padding: '20px', marginBottom: '28px', backgroundColor: 'var(--color-surface)', boxShadow: '0 2px 8px rgba(0, 0, 0, 0.03)' }}>
        <form onSubmit={handleSubmit}>
          <label style={{ display: 'block', fontSize: '11px', fontWeight: '700', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)', marginBottom: '8px', letterSpacing: '0.5px' }}>
            Objeto ou Necessidade da Contratação
          </label>

          <textarea
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ex: Contratação de empresa especializada para prestação de serviços de limpeza predial e conservação para 50 postos de trabalho..."
            style={{
              width: '100%',
              padding: '12px 14px',
              fontSize: '13px',
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-card)',
              resize: 'vertical',
              fontFamily: 'var(--font-sans)',
              marginBottom: '14px',
              backgroundColor: 'var(--color-surface-subtle)',
              color: 'var(--color-text)',
              outline: 'none',
              lineHeight: '1.5'
            }}
          />

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
            {/* Scope Pill Buttons */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--color-text-muted)', marginRight: '2px', fontFamily: 'var(--font-sans)' }}>Âmbito:</span>
              <button
                type="button"
                onClick={() => setTipoBusca('editais')}
                className={`codex-pill-btn ${tipoBusca === 'editais' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '11px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}
              >
                📄 Editais Vivos
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('atas')}
                className={`codex-pill-btn ${tipoBusca === 'atas' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '11px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}
              >
                📜 Atas de RP
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('ambos')}
                className={`codex-pill-btn ${tipoBusca === 'ambos' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '11px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}
              >
                🔀 Ambos
              </button>
            </div>

            <button
              type="submit"
              disabled={isLoadingWorkspace || !prompt.trim()}
              className="codex-pill-btn"
              style={{ padding: '6px 20px', fontSize: '12px', fontWeight: '700', fontFamily: 'var(--font-sans)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
            >
              {isLoadingWorkspace ? (
                <>
                  <Loader2 size={14} className="animate-spin" /> Criando...
                </>
              ) : (
                <>
                  <Sparkles size={14} /> Criar Workspace <ArrowRight size={14} />
                </>
              )}
            </button>
          </div>
        </form>
      </div>

      {/* Recent Workspaces Section */}
      <div>
        <h3 style={{ fontSize: '14px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-primary)', marginBottom: '14px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Folder size={16} color="var(--color-primary)" /> Workspaces Recentes
        </h3>

        {workspacesHistory.length === 0 ? (
          <div className="codex-card" style={{ padding: '30px', textAlign: 'center', color: 'var(--color-text-muted)', fontSize: '12px' }}>
            Nenhum workspace anterior encontrado. Crie o seu primeiro workspace acima!
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: '12px' }}>
            {workspacesHistory.map((ws) => (
              <div
                key={ws.id}
                onClick={() => loadWorkspace(ws.id)}
                className="codex-card"
                style={{
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  justify: 'space-between',
                  padding: '14px 16px',
                  backgroundColor: 'var(--color-surface)',
                  transition: 'all 0.2s ease'
                }}
              >
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                    <span className="codex-badge codex-badge-neutral" style={{ fontSize: '10px', fontWeight: '700', fontFamily: 'var(--font-sans)' }}>
                      {ws.total_candidates} editais
                    </span>
                    <span style={{ fontSize: '10px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {ws.tipo_busca ? ws.tipo_busca.toUpperCase() : 'EDITAIS'}
                    </span>
                  </div>
                  <h4 style={{ fontSize: '13px', fontWeight: '600', fontFamily: 'var(--font-display)', color: 'var(--color-text)', marginTop: '2px', marginBottom: '6px', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden', lineHeight: '1.4' }}>
                    {ws.descricao_necessidade}
                  </h4>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', borderTop: '1px solid var(--color-border)', paddingTop: '8px', marginTop: '10px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span>{new Date(ws.created_at).toLocaleDateString('pt-BR')}</span>
                  <span style={{ color: 'var(--color-primary)', fontWeight: '600' }}>Abrir →</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
