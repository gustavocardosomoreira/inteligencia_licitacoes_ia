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
    <div style={{ maxWidth: '840px', margin: '20px auto', padding: '0 16px', overflowY: 'auto', maxHeight: 'calc(100vh - 50px)' }}>
      {/* Hero Section */}
      <div style={{ textAlign: 'center', marginBottom: '24px' }}>
        <h1 style={{ fontSize: '24px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-primary)', letterSpacing: '-0.5px', marginBottom: '6px' }}>
          Levantamento de Mercado PNCP
        </h1>
        <p style={{ fontSize: '13px', color: 'var(--color-text-secondary)', maxWidth: '560px', margin: '0 auto' }}>
          Pesquise editais no PNCP com enriquecimento via SLM, Aprendizado Ativo e Análise Profunda em Lote.
        </p>
      </div>

      {/* Input Card */}
      <div className="codex-card" style={{ padding: '16px', marginBottom: '24px', backgroundColor: 'var(--color-surface)' }}>
        <form onSubmit={handleSubmit}>
          <label style={{ display: 'block', fontSize: '11px', fontWeight: '700', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)', marginBottom: '6px' }}>
            Descreva o objeto ou necessidade da contratação
          </label>

          <textarea
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ex: Contratação de empresa especializada para prestação de serviços de limpeza predial e conservação para 50 postos de trabalho..."
            style={{ width: '100%', padding: '10px', fontSize: '13px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-card)', resize: 'vertical', fontFamily: 'var(--font-sans)', marginBottom: '12px', backgroundColor: 'var(--color-surface-subtle)' }}
          />

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
            {/* Scope Pill Buttons */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--color-text-muted)', marginRight: '4px' }}>Âmbito:</span>
              <button
                type="button"
                onClick={() => setTipoBusca('editais')}
                className={`codex-pill-btn ${tipoBusca === 'editais' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '3px 10px', fontSize: '11px' }}
              >
                📄 Editais Vivos
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('atas')}
                className={`codex-pill-btn ${tipoBusca === 'atas' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '3px 10px', fontSize: '11px' }}
              >
                📜 Atas de RP
              </button>
              <button
                type="button"
                onClick={() => setTipoBusca('ambos')}
                className={`codex-pill-btn ${tipoBusca === 'ambos' ? '' : 'codex-pill-btn-secondary'}`}
                style={{ padding: '3px 10px', fontSize: '11px' }}
              >
                🔀 Ambos
              </button>
            </div>

            <button
              type="submit"
              disabled={isLoadingWorkspace || !prompt.trim()}
              className="codex-pill-btn"
              style={{ padding: '6px 18px', fontSize: '12px' }}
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
        <h3 style={{ fontSize: '14px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-text)', marginBottom: '12px', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Folder size={16} color="var(--color-primary)" /> Workspaces Recentes
        </h3>

        {workspacesHistory.length === 0 ? (
          <p style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Nenhum workspace anterior encontrado.</p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: '10px' }}>
            {workspacesHistory.map((ws) => (
              <div
                key={ws.id}
                onClick={() => loadWorkspace(ws.id)}
                className="codex-card"
                style={{ cursor: 'pointer', display: 'flex', flexDirection: 'column', justifyContent: 'space-between', padding: '10px 12px' }}
              >
                <div>
                  <span className="codex-badge codex-badge-neutral" style={{ fontSize: '10px' }}>
                    {ws.total_candidates} editais
                  </span>
                  <h4 style={{ fontSize: '13px', fontWeight: '600', color: 'var(--color-text)', marginTop: '4px', marginBottom: '6px', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                    {ws.descricao_necessidade}
                  </h4>
                </div>
                <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', borderTop: '1px solid var(--color-border)', paddingTop: '6px', marginTop: '8px' }}>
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
