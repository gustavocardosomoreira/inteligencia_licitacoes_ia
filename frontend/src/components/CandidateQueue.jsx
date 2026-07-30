import React, { useState, useRef, useLayoutEffect, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateCard } from './CandidateCard';
import { PrototypeSwitcher } from './PrototypeSwitcher';
import { Layers, CheckCircle2, AlertTriangle, ThumbsUp } from 'lucide-react';

export function CandidateQueue() {
  const candidates = useWorkspaceStore((state) => state.candidates);
  const isLoadingCandidates = useWorkspaceStore((state) => state.isLoadingCandidates);
  const [activeFilter, setActiveFilter] = useState('all');
  const [textSearch, setTextSearch] = useState('');
  const [highlightedCandidateId, setHighlightedCandidateId] = useState(null);
  const [prototypeVariant, setPrototypeVariant] = useState('A');

  const listContainerRef = useRef(null);
  const savedScrollTopRef = useRef(0);
  const highlightTimerRef = useRef(null);

  const handleFilterChange = (newFilter) => {
    savedScrollTopRef.current = 0;
    if (listContainerRef.current) {
      listContainerRef.current.scrollTop = 0;
    }
    setActiveFilter(newFilter);
  };

  const handleScroll = (e) => {
    savedScrollTopRef.current = e.currentTarget.scrollTop;
  };

  useLayoutEffect(() => {
    if (listContainerRef.current) {
      listContainerRef.current.scrollTop = savedScrollTopRef.current;
    }
  }, [candidates]);

  // Decoupled DOM Event Listeners for Maestro agent interactions
  useEffect(() => {
    const handleFiltrarLista = (e) => {
      const detail = e.detail;
      let query = '';
      if (typeof detail === 'string') {
        query = detail;
      } else if (detail && typeof detail === 'object') {
        query = detail.termo || detail.query || detail.busca || detail.search || detail.text || '';
      }
      setTextSearch(query);
    };

    const handleDestacarOuRolarCard = (e) => {
      const detail = e.detail;
      let targetId = '';
      if (typeof detail === 'number' || typeof detail === 'string') {
        targetId = String(detail);
      } else if (detail && typeof detail === 'object') {
        targetId = String(detail.candidate_id || detail.candidateId || detail.id || detail.id_licitacao || detail.target_id || '');
      }

      if (targetId) {
        setHighlightedCandidateId(targetId);

        // Smooth scroll to target candidate card element
        setTimeout(() => {
          const cardEl = document.getElementById(`candidate-card-${targetId}`) ||
                         listContainerRef.current?.querySelector(`[data-candidate-id="${targetId}"]`);
          if (cardEl) {
            cardEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        }, 50);

        if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
        highlightTimerRef.current = setTimeout(() => {
          setHighlightedCandidateId(null);
        }, 3500);
      }
    };

    window.addEventListener('maestro:filtrar_lista', handleFiltrarLista);
    window.addEventListener('maestro:destacar_candidato', handleDestacarOuRolarCard);
    window.addEventListener('maestro:rolar_para_card', handleDestacarOuRolarCard);

    return () => {
      window.removeEventListener('maestro:filtrar_lista', handleFiltrarLista);
      window.removeEventListener('maestro:destacar_candidato', handleDestacarOuRolarCard);
      window.removeEventListener('maestro:rolar_para_card', handleDestacarOuRolarCard);
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    };
  }, []);

  const filteredCandidates = candidates.filter((c) => {
    const tier = c.triagem_resultado || c.slm_tier;
    if (activeFilter === 'match' && tier !== 'MATCH' && tier !== 'COMPLETO') return false;
    if (activeFilter === 'parcial' && tier !== 'PARCIAL') return false;
    if (activeFilter === 'applicable' && c.user_flag !== 'applicable') return false;
    if (activeFilter === 'unapplicable' && c.user_flag !== 'unapplicable') return false;

    if (textSearch.trim()) {
      const q = textSearch.trim().toLowerCase();
      const matchTitle = (c.title || c.objeto || '').toLowerCase().includes(q);
      const matchDesc = (c.description || c.descricao || c.resumo || '').toLowerCase().includes(q);
      const matchOrgao = (c.orgao_nome || c.orgao || c.nome_orgao || '').toLowerCase().includes(q);
      const matchPncp = String(c.numero_controle_pncp || c.pncp_id || c.numero_controle || c.id || '').toLowerCase().includes(q);
      const matchUf = (c.uf || c.uf_sigla || c.estado || '').toLowerCase().includes(q);

      if (!matchTitle && !matchDesc && !matchOrgao && !matchPncp && !matchUf) {
        return false;
      }
    }
    return true;
  });

  const countMatch = candidates.filter((c) => {
    const tier = c.triagem_resultado || c.slm_tier;
    return tier === 'MATCH' || tier === 'COMPLETO';
  }).length;
  const countParcial = candidates.filter((c) => (c.triagem_resultado || c.slm_tier) === 'PARCIAL').length;
  const countApplicable = candidates.filter((c) => c.user_flag === 'applicable').length;

  const prototypeVariants = [
    { key: 'A', name: 'Authentic PNCP 5-Line Stack + Right-Side Button Column (Raleway font, bold labels, NO emojis)' },
    { key: 'B', name: 'Authentic PNCP 5-Line Stack + Right-Side Card Panel (Valor Estimado box + Stacked buttons)' }
  ];

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', height: '100%', maxHeight: '100%', minHeight: 0, overflow: 'hidden' }}>
      {/* Filter Tabs & Live Search Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid var(--color-border)', paddingBottom: '6px', marginBottom: '6px', flexShrink: 0, flexWrap: 'wrap', gap: '6px' }}>
        <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap', alignItems: 'center' }}>
          <button
            onClick={() => handleFilterChange('all')}
            className={`codex-pill-btn ${activeFilter === 'all' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px' }}
          >
            <Layers size={12} /> Todos ({candidates.length})
          </button>

          <button
            onClick={() => handleFilterChange('match')}
            className={`codex-pill-btn ${activeFilter === 'match' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px' }}
          >
            <CheckCircle2 size={12} color="#16a34a" /> MATCH ({countMatch})
          </button>

          <button
            onClick={() => handleFilterChange('parcial')}
            className={`codex-pill-btn ${activeFilter === 'parcial' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px' }}
          >
            <AlertTriangle size={12} color="#d97706" /> PARCIAL ({countParcial})
          </button>

          <button
            onClick={() => handleFilterChange('applicable')}
            className={`codex-pill-btn ${activeFilter === 'applicable' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px' }}
          >
            <ThumbsUp size={12} /> Relevantes ({countApplicable})
          </button>
        </div>

        {/* Live Search Input */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <div style={{ position: 'relative', display: 'inline-flex', alignItems: 'center' }}>
            <input
              type="text"
              placeholder="🔍 Busca instantânea (Título, Órgão, PNCP, UF)..."
              value={textSearch}
              onChange={(e) => setTextSearch(e.target.value)}
              style={{
                padding: '3px 22px 3px 8px',
                fontSize: '11px',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--radius-sm)',
                width: '210px',
                backgroundColor: 'var(--color-surface)',
                outline: 'none'
              }}
            />
            {textSearch && (
              <button
                onClick={() => setTextSearch('')}
                style={{
                  position: 'absolute',
                  right: '4px',
                  background: 'none',
                  border: 'none',
                  cursor: 'pointer',
                  fontSize: '11px',
                  color: 'var(--color-text-muted)',
                  padding: '2px'
                }}
                title="Limpar busca"
              >
                ✕
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Candidate List Scrollable Container */}
      <div
        ref={listContainerRef}
        onScroll={handleScroll}
        style={{ flex: 1, minHeight: 0, overflowY: 'auto', paddingRight: '2px' }}
      >
        {isLoadingCandidates ? (
          <div style={{ padding: '30px', textAlign: 'center', color: 'var(--color-text-muted)', fontSize: '12px' }}>
            Carregando lista de editais PNCP...
          </div>
        ) : filteredCandidates.length === 0 ? (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)', border: '1px dashed var(--color-border)', borderRadius: 'var(--radius-card)', fontSize: '12px' }}>
            {textSearch ? `Nenhum edital encontrado para "${textSearch}".` : 'Nenhum edital encontrado neste filtro.'}
          </div>
        ) : (
          filteredCandidates.map((candidate) => (
            <CandidateCard
              key={candidate.id}
              candidate={candidate}
              isHighlighted={String(candidate.id) === String(highlightedCandidateId)}
              variant="B"
            />
          ))
        )}
      </div>
    </div>
  );
}
