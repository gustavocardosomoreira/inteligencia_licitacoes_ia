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
    <div style={{ maxWidth: '900px', margin: '60px auto', padding: '0 24px' }}>
      {/* Hero Section */}
      <div style={{ textAlign: 'center', marginBottom: '48px' }}>
        <h1 style={{ fontSize: '32px', fontWeight: '800', color: 'var(--color-primary)', letterSpacing: '-1px', marginBottom: '12px' }}>
          Levantamento de Mercado Inteligente
        </h1>
        <p style={{ fontSize: '16px', color: 'var(--color-text-secondary)', maxWidth: '600px', margin: '0 auto' }}>
          Pesquise milhares de editais no PNCP com busca enriquecida via SLM, Aprendizado Ativo e Ranking Combinado.
        </p>
      </div>

      {/* Input Card */}
      <div className="codex-card" style={{ padding: '24px', marginBottom: '48px', boxShadow: '0 4px 20px rgba(0,0,0,0.04)' }}>
        <form onSubmit={handleSubmit}>
          <label style={{ display: 'block', fontSize: '12px', fontWeight: '700', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)', marginBottom: '8px' }}>
            Descreva o objeto ou necessidade da contratação
          </label>

          <textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ex: Contratação de empresa especializada para prestação de serviços de limpeza predial e conservação para 50 postos de trabalho..."
            style={{ width: '100%', padding: '14px', fontSize: '14px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-card)', resize: 'vertical', fontFamily: 'var(--font-sans)', marginBottom: '16px' }}
          />

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
            {/* Scope Pill Buttons */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <span style={{ fontSize: '12px', fontWeight: '600', color: 'var(--color-text-muted)', marginRight: '4px' }}>Âmbito:</span>
              <button
                type="button"
                onClick={() => setTipoBusca('editais')}
                className={`codex-pill-btn ${tipoBusca === 'editais' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '12px' }}
              >
                📄 Editais Vivos
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('atas')}
                className={`codex-pill-btn ${tipoBusca === 'atas' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '12px' }}
              >
                📜 Atas de RP (Vigentes)
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('ambos')}
                className={`codex-pill-btn ${tipoBusca === 'ambos' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '4px 12px', fontSize: '12px' }}
              >
                🔀 Ambos
              </button>
            </div>

            <button
              type="submit"
              disabled={isLoadingWorkspace || !prompt.trim()}
              className="codex-pill-btn"
              style={{ padding: '10px 24px', fontSize: '14px' }}
            >
              {isLoadingWorkspace ? (
                <>
                  <Loader2 size={16} className="animate-spin" /> Criando Workspace...
                </>
              ) : (
                <>
                  <Sparkles size={16} /> Criar Workspace <ArrowRight size={16} />
                </>
              )}
            </button>
          </div>
        </form>
      </div>


      {/* Recent Workspaces Section */}
      <div>
        <h3 style={{ fontSize: '16px', fontWeight: '700', color: 'var(--color-text)', marginBottom: '16px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Folder size={18} /> Workspaces Recentes
        </h3>

        {workspacesHistory.length === 0 ? (
          <p style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>Nenhum workspace anterior encontrado.</p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: '16px' }}>
            {workspacesHistory.map((ws) => (
              <div
                key={ws.id}
                onClick={() => loadWorkspace(ws.id)}
                className="codex-card"
                style={{ cursor: 'pointer', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}
              >
                <div>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-muted)' }}>
                    {ws.total_candidates} candidatos
                  </span>
                  <h4 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--color-text)', marginTop: '4px', marginBottom: '8px', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                    {ws.descricao_necessidade}
                  </h4>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', borderTop: '1px solid var(--color-border)', paddingTop: '8px', marginTop: '12px' }}>
                  {new Date(ws.created_at).toLocaleDateString('pt-BR')}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
