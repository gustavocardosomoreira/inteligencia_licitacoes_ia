import React, { useState, useRef, useLayoutEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateCard } from './CandidateCard';
import { Filter, Layers, CheckCircle2, AlertTriangle, ThumbsUp, Trash2 } from 'lucide-react';

export function CandidateQueue() {
  const candidates = useWorkspaceStore((state) => state.candidates);
  const isLoadingCandidates = useWorkspaceStore((state) => state.isLoadingCandidates);
  const [activeFilter, setActiveFilter] = useState('all');
  const [textSearch, setTextSearch] = useState('');

  const listContainerRef = useRef(null);
  const savedScrollTopRef = useRef(0);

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

  const filteredCandidates = candidates.filter((c) => {
    const tier = c.triagem_resultado || c.slm_tier;
    if (activeFilter === 'match' && tier !== 'MATCH' && tier !== 'COMPLETO') return false;
    if (activeFilter === 'parcial' && tier !== 'PARCIAL') return false;
    if (activeFilter === 'applicable' && c.user_flag !== 'applicable') return false;
    if (activeFilter === 'unapplicable' && c.user_flag !== 'unapplicable') return false;

    if (textSearch.trim()) {
      const q = textSearch.toLowerCase();
      const matchTitle = (c.title || '').toLowerCase().includes(q);
      const matchDesc = (c.description || '').toLowerCase().includes(q);
      const matchOrgao = (c.orgao_nome || '').toLowerCase().includes(q);
      const matchPncp = (c.numero_controle_pncp || '').toLowerCase().includes(q);
      const matchUf = (c.uf || '').toLowerCase().includes(q);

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

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0, overflow: 'hidden' }}>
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
          <input
            type="text"
            placeholder="🔍 Filtrar editais..."
            value={textSearch}
            onChange={(e) => setTextSearch(e.target.value)}
            style={{
              padding: '3px 8px',
              fontSize: '11px',
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-sm)',
              width: '160px',
              backgroundColor: 'var(--color-surface)'
            }}
          />
          {textSearch && (
            <button
              onClick={() => setTextSearch('')}
              className="codex-pill-btn codex-pill-btn-secondary"
              style={{ padding: '2px 6px', fontSize: '10px' }}
            >
              ✕
            </button>
          )}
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
            Nenhum edital encontrado neste filtro.
          </div>
        ) : (
          filteredCandidates.map((candidate) => (
            <CandidateCard key={candidate.id} candidate={candidate} />
          ))
        )}
      </div>
    </div>
  );
}
