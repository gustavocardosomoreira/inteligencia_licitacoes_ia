import React, { useState, useRef, useLayoutEffect, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateCard } from './CandidateCard';
import { PrototypeSwitcher } from './PrototypeSwitcher';
import { Layers, Archive, Loader2 } from 'lucide-react';

export function CandidateQueue() {
  const candidates = useWorkspaceStore((state) => state.candidates);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidatePageOffset = useWorkspaceStore((state) => state.candidatePageOffset);
  const candidatePageSize = useWorkspaceStore((state) => state.candidatePageSize);
  const loadCandidates = useWorkspaceStore((state) => state.loadCandidates);
  const isLoadingCandidates = useWorkspaceStore((state) => state.isLoadingCandidates);
  const downloadAllFilesZip = useWorkspaceStore((state) => state.downloadAllFilesZip);
  const isDownloadingZip = useWorkspaceStore((state) => state.isDownloadingZip);
  const [textSearch, setTextSearch] = useState('');
  const [highlightedCandidateId, setHighlightedCandidateId] = useState(null);
  const [recentlyAddedCandidateIds, setRecentlyAddedCandidateIds] = useState([]);
  const [recentlyAddedOnly, setRecentlyAddedOnly] = useState(false);
  const [prototypeVariant, setPrototypeVariant] = useState('A');

  const totalCandidates = Number(currentWorkspace?.total_candidates ?? candidates.length);
  const currentPage = Math.floor(candidatePageOffset / candidatePageSize) + 1;
  const totalPages = Math.max(1, Math.ceil(totalCandidates / candidatePageSize));
  const hasPreviousPage = candidatePageOffset > 0;
  const hasNextPage = candidatePageOffset + candidates.length < totalCandidates;

  const listContainerRef = useRef(null);
  const savedScrollTopRef = useRef(0);
  const highlightTimerRef = useRef(null);

  const handleScroll = (e) => {
    savedScrollTopRef.current = e.currentTarget.scrollTop;
  };

  const filteredCandidates = candidates.filter((c) => {
    if (recentlyAddedOnly && !recentlyAddedCandidateIds.some((id) => String(id) === String(c.id))) {
      return false;
    }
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

  const cardPositionsRef = useRef(new Map());
  const prevCandidateIdsRef = useRef('');

  useLayoutEffect(() => {
    if (!listContainerRef.current) return;
    
    // Always strictly lock & restore viewport scroll position during candidate data hydration
    listContainerRef.current.scrollTop = savedScrollTopRef.current;

    // Check if the candidate array sequence actually changed (e.g. filter/reorder vs background in-place data population)
    const currentIdsStr = filteredCandidates.map((c) => c.id).join(',');
    const isSameOrder = prevCandidateIdsRef.current === currentIdsStr;
    prevCandidateIdsRef.current = currentIdsStr;

    // If the sequence of candidate IDs is identical (in-place data population), skip FLIP animation to prevent layout jumps
    if (isSameOrder) return;

    // FLIP Animation (First, Last, Invert, Play) only for true candidate sequence changes
    const container = listContainerRef.current;
    const cardElements = container.querySelectorAll('[data-candidate-id]');
    const newPositions = new Map();

    cardElements.forEach((el) => {
      const id = el.getAttribute('data-candidate-id');
      const rect = el.getBoundingClientRect();
      newPositions.set(id, rect.top);

      const prevTop = cardPositionsRef.current.get(id);
      if (prevTop !== undefined && Math.abs(prevTop - rect.top) > 1) {
        const deltaY = prevTop - rect.top;
        // Invert: position element back at its previous visual location instantly
        el.style.transform = `translateY(${deltaY}px)`;
        el.style.transition = 'none';

        // Play: animate smoothly to new location
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            el.style.transform = '';
            el.style.transition = 'transform 0.45s cubic-bezier(0.2, 0, 0, 1)';
          });
        });
      }
    });

    cardPositionsRef.current = newPositions;
  }, [filteredCandidates]);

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

    const handleRecentlyAddedCandidates = (e) => {
      const ids = Array.isArray(e.detail?.candidate_ids) ? e.detail.candidate_ids : [];
      const uniqueIds = [...new Set(ids.map((id) => String(id)))];
      setRecentlyAddedCandidateIds(uniqueIds);
      setRecentlyAddedOnly(false);
    };

    window.addEventListener('maestro:filtrar_lista', handleFiltrarLista);
    window.addEventListener('maestro:destacar_candidato', handleDestacarOuRolarCard);
    window.addEventListener('maestro:rolar_para_card', handleDestacarOuRolarCard);
    window.addEventListener('maestro:recently_added_candidates', handleRecentlyAddedCandidates);

    return () => {
      window.removeEventListener('maestro:filtrar_lista', handleFiltrarLista);
      window.removeEventListener('maestro:destacar_candidato', handleDestacarOuRolarCard);
      window.removeEventListener('maestro:rolar_para_card', handleDestacarOuRolarCard);
      window.removeEventListener('maestro:recently_added_candidates', handleRecentlyAddedCandidates);
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    };
  }, []);
  const prototypeVariants = [
    { key: 'A', name: 'Authentic PNCP 5-Line Stack + Right-Side Button Column (Raleway font, bold labels, NO emojis)' },
    { key: 'B', name: 'Authentic PNCP 5-Line Stack + Right-Side Card Panel (Valor Estimado box + Stacked buttons)' }
  ];

  return (
    <div className="candidate-queue">
      {/* Single Header Bar: Todos Results Counter + Baixar Anexos ZIP + Live Search */}
      <div className="candidate-queue-toolbar">
        {/* Left: Todos (N) Results Counter Badge */}
        <span
          style={{
            padding: '3px 10px',
            fontSize: '11px',
            fontWeight: '700',
            fontFamily: "'Raleway', sans-serif",
            backgroundColor: '#f1f5f9',
            color: '#003366',
            borderRadius: '4px',
            border: '1px solid #cbd5e1',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px'
          }}
          title="Total de contratações PNCP encontradas"
        >
          <Layers size={12} /> Todos ({totalCandidates})
        </span>

        {totalCandidates > candidatePageSize && (
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <button
              type="button"
              className="codex-pill-btn codex-pill-btn-secondary"
              disabled={!hasPreviousPage || isLoadingCandidates}
              onClick={() => loadCandidates(
                currentWorkspace.id,
                Math.max(0, candidatePageOffset - candidatePageSize),
              )}
              aria-label="Página anterior de candidatos"
            >
              Anterior
            </button>
            <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
              Página {currentPage} de {totalPages}
            </span>
            <button
              type="button"
              className="codex-pill-btn codex-pill-btn-secondary"
              disabled={!hasNextPage || isLoadingCandidates}
              onClick={() => loadCandidates(
                currentWorkspace.id,
                candidatePageOffset + candidatePageSize,
              )}
              aria-label="Próxima página de candidatos"
            >
              Próxima
            </button>
          </div>
        )}

        {recentlyAddedCandidateIds.length > 0 && (
          <button
            type="button"
            onClick={() => setRecentlyAddedOnly((current) => !current)}
            aria-pressed={recentlyAddedOnly}
            aria-label={`Recém-adicionados (${recentlyAddedCandidateIds.length})`}
            className="codex-pill-btn codex-pill-btn-secondary interactive-btn"
            style={{ minHeight: '44px', padding: '4px 10px', fontSize: '11px', fontWeight: '700' }}
          >
            Recém-adicionados ({recentlyAddedCandidateIds.length})
          </button>
        )}

        {/* Right: Baixar Anexos ZIP + Live Search Input */}
        <div className="candidate-queue-actions">
          <button
            onClick={downloadAllFilesZip}
            disabled={isDownloadingZip}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 10px', fontSize: '11px', display: 'inline-flex', alignItems: 'center', gap: '4px', fontFamily: "'Raleway', sans-serif", fontWeight: '700' }}
            title="Baixar e compactar em formato ZIP todos os anexos e editais"
          >
            {isDownloadingZip ? (
              <>
                <Loader2 size={11} className="animate-spin" /> Baixando...
              </>
            ) : (
              <>
                <Archive size={11} /> Baixar Anexos ZIP
              </>
            )}
          </button>

          <div className="candidate-search-wrap">
            <input
              type="text"
              aria-label="Buscar candidatos por título, órgão, PNCP ou UF"
              placeholder="🔍 Busca instantânea (Título, Órgão, PNCP, UF)..."
              value={textSearch}
              onChange={(e) => setTextSearch(e.target.value)}
              style={{
                padding: '3px 22px 3px 8px',
                fontSize: '11px',
                fontFamily: "'Raleway', sans-serif",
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
                aria-label="Limpar busca de candidatos"
                className="candidate-search-clear"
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
        className="candidate-list"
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
            <div
              key={candidate.id}
              data-candidate-id={candidate.id}
              style={{
                transition: 'transform 0.45s cubic-bezier(0.2, 0, 0, 1), opacity 0.35s ease',
                willChange: 'transform'
              }}
            >
              <CandidateCard
                candidate={candidate}
                isHighlighted={
                  String(candidate.id) === String(highlightedCandidateId)
                  || recentlyAddedCandidateIds.some((id) => String(id) === String(candidate.id))
                }
                variant="B"
              />
            </div>
          ))
        )}
      </div>
    </div>
  );
}
