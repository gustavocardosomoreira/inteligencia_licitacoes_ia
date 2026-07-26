import React, { useState, useRef, useLayoutEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateCard } from './CandidateCard';
import { Filter, Layers, CheckCircle2, AlertTriangle, ThumbsUp, Trash2 } from 'lucide-react';

export function CandidateQueue() {
  const candidates = useWorkspaceStore((state) => state.candidates);
  const isLoadingCandidates = useWorkspaceStore((state) => state.isLoadingCandidates);
  const [activeFilter, setActiveFilter] = useState('all');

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
    if (activeFilter === 'match') return tier === 'MATCH' || tier === 'COMPLETO';
    if (activeFilter === 'parcial') return tier === 'PARCIAL';
    if (activeFilter === 'applicable') return c.user_flag === 'applicable';
    if (activeFilter === 'unapplicable') return c.user_flag === 'unapplicable';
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
      {/* Filter Tabs Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid var(--color-border)', paddingBottom: '6px', marginBottom: '6px', flexShrink: 0 }}>
        <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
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

        <span style={{ fontSize: '10px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
          Ranking Combinado (ES + Semântica + Aprendizado)
        </span>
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
