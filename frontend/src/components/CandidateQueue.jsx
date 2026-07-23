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
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Filter Tabs Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid var(--color-border)', paddingBottom: '12px', marginBottom: '16px' }}>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button
            onClick={() => handleFilterChange('all')}
            className={`codex-pill-btn ${activeFilter === 'all' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <Layers size={14} /> Todos ({candidates.length})
          </button>

          <button
            onClick={() => handleFilterChange('match')}
            className={`codex-pill-btn ${activeFilter === 'match' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <CheckCircle2 size={14} color="#16a34a" /> MATCH ({countMatch})
          </button>

          <button
            onClick={() => handleFilterChange('parcial')}
            className={`codex-pill-btn ${activeFilter === 'parcial' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <AlertTriangle size={14} color="#d97706" /> PARCIAL ({countParcial})
          </button>

          <button
            onClick={() => handleFilterChange('applicable')}
            className={`codex-pill-btn ${activeFilter === 'applicable' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <ThumbsUp size={14} /> Selecionados ({countApplicable})
          </button>
        </div>

        <span style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
          Ordenado por Blended Rank (ES + Similaridade Semântica + Aprendizado Ativo)
        </span>
      </div>

      {/* Candidate List Container */}
      <div
        ref={listContainerRef}
        onScroll={handleScroll}
        style={{ flex: 1, overflowY: 'auto', paddingRight: '4px' }}
      >
        {isLoadingCandidates ? (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
            Carregando fila de candidatos...
          </div>
        ) : filteredCandidates.length === 0 ? (
          <div style={{ padding: '60px', textAlign: 'center', color: 'var(--color-text-muted)', border: '1px dashed var(--color-border)', borderRadius: 'var(--radius-card)' }}>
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
