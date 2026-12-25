import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Search, SlidersHorizontal } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateCard } from './CandidateCard';
import { AtaCard } from './AtaCard';
import { CandidateSelectionPanel } from './CandidateSelectionPanel';
import { PreviewPanel } from './PreviewPanel';
import { useActivePolling, useTabActivity } from '../hooks/useActivePolling';
import { runAsResourcePollingLeader } from '../services/crossTabPolling';

function eventCandidateId(detail) {
  if (typeof detail === 'number' || typeof detail === 'string') return String(detail);
  if (!detail || typeof detail !== 'object') return '';
  const value = (
    detail.candidate_id
    || detail.candidateId
    || detail.id
    || detail.id_licitacao
    || detail.target_id
  );
  return value === null || value === undefined ? '' : String(value);
}

export function CandidateQueue({
  toolbarActions,
  filtersOpen = false,
  onToggleFilters,
  onVisibleCandidateIdsChange,
  priceRangeFilter,
} = {}) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidates = useWorkspaceStore((state) => state.candidates);
  const browserView = useWorkspaceStore((state) => state.browserView);
  const browserRows = useWorkspaceStore((state) => state.browserRows);
  const browserQuery = useWorkspaceStore((state) => state.browserQuery);
  const browserOffset = useWorkspaceStore((state) => state.browserOffset);
  const browserPageSize = useWorkspaceStore((state) => state.browserPageSize);
  const browserTotals = useWorkspaceStore((state) => state.browserTotals);
  const browserRevealLens = useWorkspaceStore((state) => state.browserRevealLens);
  const browserContractFilter = useWorkspaceStore((state) => state.browserContractFilter);
  const browserNavigationRequestId = useWorkspaceStore((state) => state.browserNavigationRequestId);
  const browserScrollTarget = useWorkspaceStore((state) => state.browserScrollTarget);
  const browserScrollPositions = useWorkspaceStore((state) => state.browserScrollPositions);
  const isLoadingBrowser = useWorkspaceStore((state) => state.isLoadingBrowser);
  const hydrationLifecycle = useWorkspaceStore((state) => state.hydrationLifecycle);
  const isPreviewOpen = useWorkspaceStore((state) => state.isPreviewOpen);
  const selectedCandidateDetail = useWorkspaceStore((state) => state.selectedCandidateDetail);
  const workspaceBrowserAppearance = useWorkspaceStore((state) => state.workspaceBrowserAppearance);
  const workspaceDetailPlacement = useWorkspaceStore((state) => state.workspaceDetailPlacement);
  const candidateSelectionByWorkspace = useWorkspaceStore((state) => state.candidateSelectionByWorkspace);

  const loadBrowserPage = useWorkspaceStore((state) => state.loadBrowserPage);
  const switchBrowserView = useWorkspaceStore((state) => state.switchBrowserView);
  const searchBrowser = useWorkspaceStore((state) => state.searchBrowser);
  const revealCandidate = useWorkspaceStore((state) => state.revealCandidate);
  const restoreBrowserFilter = useWorkspaceStore((state) => state.restoreBrowserFilter);
  const refreshHydrationLifecycle = useWorkspaceStore((state) => state.refreshHydrationLifecycle);
  const setBrowserScrollPosition = useWorkspaceStore((state) => state.setBrowserScrollPosition);
  const consumeBrowserScrollTarget = useWorkspaceStore((state) => state.consumeBrowserScrollTarget);

  const [textSearch, setTextSearch] = useState(browserQuery || '');
  const [highlightedCandidateId, setHighlightedCandidateId] = useState(null);
  const [recentlyAddedCandidateIds, setRecentlyAddedCandidateIds] = useState([]);
  const [recentlyAddedOnly, setRecentlyAddedOnly] = useState(false);
  const [isToolbarHidden, setIsToolbarHidden] = useState(false);
  const [isBrowserViewEntering, setIsBrowserViewEntering] = useState(false);
  const tabIsActive = useTabActivity();
  const listContainerRef = useRef(null);
  const searchInputRef = useRef(null);
  const toolbarRef = useRef(null);
  const highlightTimerRef = useRef(null);
  const lastScrollTopRef = useRef(browserScrollPositions?.[browserView] || 0);
  const previousBrowserViewRef = useRef(browserView);
  const workspaceId = currentWorkspace?.id;
  const selectedCandidates = workspaceId === null || workspaceId === undefined
    ? []
    : (candidateSelectionByWorkspace?.[String(workspaceId)] || []);

  const editalRows = useMemo(() => (
    recentlyAddedOnly
      ? candidates.filter((candidate) => (
        recentlyAddedCandidateIds.some((id) => String(id) === String(candidate.id))
      ))
      : candidates
  ), [candidates, recentlyAddedCandidateIds, recentlyAddedOnly]);
  const rows = browserView === 'atas' ? (browserRows || []) : priceRangeFilter
    ? editalRows.filter(candidate => priceRangeFilter.candidateIds.has(String(candidate.id)))
    : editalRows;
  const totalForView = browserView === 'atas'
    ? Number(browserTotals?.atas || 0)
    : Number(browserTotals?.editais || currentWorkspace?.total_candidates || candidates.length || 0);
  const filteredTotal = Number(browserTotals?.filtered ?? totalForView);
  const currentPage = Math.floor((Number(browserOffset) || 0) / (browserPageSize || 50)) + 1;
  const totalPages = Math.max(1, Math.ceil(filteredTotal / (browserPageSize || 50)));
  const hasPreviousPage = browserOffset > 0;
  const hasNextPage = currentPage < totalPages;
  const detailIndex = browserView === 'editais'
    ? rows.findIndex((candidate) => String(candidate.id) === String(selectedCandidateDetail?.candidate?.id))
    : -1;
  const hasCandidateDetail = browserView === 'editais' && isPreviewOpen;

  useEffect(() => {
    if (browserView !== 'editais' || !onVisibleCandidateIdsChange) return;
    const visibleIds = editalRows.map((candidate) => String(candidate.id));
    onVisibleCandidateIdsChange(visibleIds);
  }, [
    browserView,
    editalRows,
    onVisibleCandidateIdsChange,
  ]);

  useEffect(() => {
    setTextSearch(browserQuery || '');
  }, [browserQuery, browserNavigationRequestId]);

  useLayoutEffect(() => {
    setRecentlyAddedOnly(false);
    setHighlightedCandidateId(null);
  }, [browserNavigationRequestId, workspaceId]);

  useEffect(() => {
    if (isLoadingBrowser || previousBrowserViewRef.current === browserView) return undefined;
    previousBrowserViewRef.current = browserView;
    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (reducedMotion?.matches) {
      setIsBrowserViewEntering(false);
      return undefined;
    }

    setIsBrowserViewEntering(true);
    const timeout = window.setTimeout(() => setIsBrowserViewEntering(false), 160);
    const handleMotionPreference = () => {
      if (!reducedMotion?.matches) return;
      window.clearTimeout(timeout);
      setIsBrowserViewEntering(false);
    };
    reducedMotion?.addEventListener?.('change', handleMotionPreference);
    return () => {
      window.clearTimeout(timeout);
      reducedMotion?.removeEventListener?.('change', handleMotionPreference);
    };
  }, [browserView, isLoadingBrowser]);

  useLayoutEffect(() => {
    lastScrollTopRef.current = useWorkspaceStore.getState().browserScrollPositions?.[browserView] || 0;
    setIsToolbarHidden(false);
  }, [browserView]);

  useLayoutEffect(() => {
    if (!listContainerRef.current) return;
    listContainerRef.current.scrollTop = browserScrollPositions?.[browserView] || 0;
  }, [browserView, browserScrollPositions]);

  useLayoutEffect(() => {
    if (browserScrollTarget === null || browserScrollTarget === undefined
      || browserView !== 'editais' || !listContainerRef.current) return;
    if (isLoadingBrowser) return;
    const target = Array.from(
      listContainerRef.current.querySelectorAll('[data-candidate-id]'),
    ).find((element) => (
      element.getAttribute('data-candidate-id') === String(browserScrollTarget)
    ));
    if (!target) return;
    const list = listContainerRef.current;
    const listRect = list.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const centeredScrollTop = (
      list.scrollTop
      + (targetRect.top - listRect.top)
      - ((list.clientHeight - targetRect.height) / 2)
    );
    // Keep programmatic navigation from hiding the tabs as if the user scrolled.
    lastScrollTopRef.current = Math.max(0, centeredScrollTop);
    list.scrollTop = lastScrollTopRef.current;
    setIsToolbarHidden(false);
    setHighlightedCandidateId(String(browserScrollTarget));
    if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    highlightTimerRef.current = setTimeout(() => setHighlightedCandidateId(null), 3500);
    consumeBrowserScrollTarget();
  }, [
    browserScrollTarget,
    browserView,
    candidates,
    consumeBrowserScrollTarget,
    isPreviewOpen,
    isLoadingBrowser,
    selectedCandidateDetail?.candidate?.id,
  ]);

  useEffect(() => {
    const handleFilter = (event) => {
      const detail = event.detail;
      const query = typeof detail === 'string'
        ? detail
        : (detail?.termo || detail?.query || detail?.busca || detail?.search || detail?.text || '');
      setTextSearch(query);
      searchBrowser(query);
    };
    const handleReveal = (event) => {
      const targetId = eventCandidateId(event.detail);
      if (!targetId) return;
      setHighlightedCandidateId(targetId);
      revealCandidate(targetId);
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
      highlightTimerRef.current = setTimeout(() => setHighlightedCandidateId(null), 3500);
    };
    const handleRecentlyAdded = (event) => {
      const ids = Array.isArray(event.detail?.candidate_ids) ? event.detail.candidate_ids : [];
      const uniqueIds = [...new Set(ids.map((id) => String(id)))];
      setRecentlyAddedCandidateIds(uniqueIds);
      setRecentlyAddedOnly(false);
    };

    window.addEventListener('maestro:filtrar_lista', handleFilter);
    window.addEventListener('maestro:destacar_candidato', handleReveal);
    window.addEventListener('maestro:rolar_para_card', handleReveal);
    window.addEventListener('maestro:recently_added_candidates', handleRecentlyAdded);
    return () => {
      window.removeEventListener('maestro:filtrar_lista', handleFilter);
      window.removeEventListener('maestro:destacar_candidato', handleReveal);
      window.removeEventListener('maestro:rolar_para_card', handleReveal);
      window.removeEventListener('maestro:recently_added_candidates', handleRecentlyAdded);
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    };
  }, [revealCandidate, searchBrowser]);

  useEffect(() => {
    if (!workspaceId || !tabIsActive || document.hidden || hydrationLifecycle) return;
    void runAsResourcePollingLeader(
      `hydration-status:${workspaceId}`,
      () => refreshHydrationLifecycle({ visible: true, refreshPage: false }),
      { minIntervalMs: 8000 },
    );
  }, [workspaceId, hydrationLifecycle, refreshHydrationLifecycle, tabIsActive]);

  useActivePolling({
    resourceKey: workspaceId ? `hydration-drain:${workspaceId}` : '',
    enabled: Boolean(workspaceId && hydrationLifecycle === 'draining'),
    intervalMs: 10000,
    active: tabIsActive,
    poll: () => refreshHydrationLifecycle({ visible: true, refreshPage: true }),
  });

  const loadPage = (offset) => {
    if (!workspaceId) return;
    loadBrowserPage(workspaceId, {
      view: browserView,
      query: browserRevealLens ? '' : browserQuery,
      offset,
    });
  };

  const submitSearch = () => searchBrowser(textSearch);
  const handleListScroll = (event) => {
    const scrollTop = event.currentTarget.scrollTop;
    const delta = scrollTop - lastScrollTopRef.current;
    setBrowserScrollPosition(browserView, scrollTop);

    const toolbarHasFocus = toolbarRef.current?.contains(document.activeElement);
    if (scrollTop <= 24 || delta < -8 || toolbarHasFocus) {
      setIsToolbarHidden(false);
    } else if (delta > 8) {
      setIsToolbarHidden(true);
    }
    lastScrollTopRef.current = scrollTop;
  };

  return (
    <section
      className="candidate-queue workspace-browser"
      data-testid="workspace-browser"
      data-maestro-browser-workspace={workspaceId}
      data-maestro-browser-request={browserNavigationRequestId}
      data-maestro-browser-loading={String(isLoadingBrowser)}
      data-maestro-browser-view={browserView}
      data-maestro-open-candidate={hasCandidateDetail ? selectedCandidateDetail?.candidate?.id : undefined}
      data-appearance={workspaceBrowserAppearance}
      data-detail-placement={workspaceDetailPlacement}
      data-toolbar-hidden={String(isToolbarHidden)}
    >
      <div
        ref={toolbarRef}
        className={`candidate-queue-toolbar workspace-browser-scroll-toolbar ${isToolbarHidden ? 'is-scroll-hidden' : ''}`}
        data-scroll-hidden={String(isToolbarHidden)}
        onFocusCapture={() => setIsToolbarHidden(false)}
      >
      <div className="workspace-browser-tabs" role="tablist" aria-label="Projeção do Workspace">
        <button
          type="button"
          role="tab"
          aria-selected={browserView === 'editais'}
          className={browserView === 'editais' ? 'is-active' : ''}
          onClick={() => switchBrowserView('editais')}
        >
          Editais <b>{Number(browserTotals?.editais ?? currentWorkspace?.total_candidates ?? candidates.length ?? 0)}</b>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={browserView === 'atas'}
          className={browserView === 'atas' ? 'is-active' : ''}
          onClick={() => switchBrowserView('atas')}
        >
          Atas <b>{Number(browserTotals?.atas ?? 0)}</b>
        </button>
      </div>
        <div className="candidate-queue-actions">
          <div className="candidate-search-wrap">
            <Search size={13} aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="search"
              role="searchbox"
              aria-label="Buscar no Workspace"
              placeholder="Busca instantânea (Título, Órgão, PNCP, UF)…"
              value={textSearch}
              onChange={(event) => setTextSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  submitSearch();
                }
              }}
            />
            {textSearch && (
              <button type="button" className="candidate-search-clear" aria-label="Limpar busca do Workspace" onClick={() => {
                setTextSearch('');
                searchBrowser('');
              }}>×</button>
            )}
            {onToggleFilters && (
              <button type="button" className="workspace-search-filter" aria-label="Abrir filtros" aria-expanded={filtersOpen} onClick={onToggleFilters}>
                <SlidersHorizontal size={13} aria-hidden="true" /><span>Filtros</span>
              </button>
            )}
          </div>
          {toolbarActions}
        </div>
      </div>
      {(selectedCandidates.length > 0 || filteredTotal > browserPageSize || recentlyAddedCandidateIds.length > 0 || hydrationLifecycle === 'draining') && (
        <div className="workspace-browser-toolbar-left">
          <span className="workspace-browser-lifecycle" role="status">
            {hydrationLifecycle === 'draining' ? 'Atualizando dados…' : `${totalForView} registros`}
          </span>
          {selectedCandidates.length > 0 && (
            <span className="workspace-selection-count" role="status" aria-live="polite">
              {selectedCandidates.length} {selectedCandidates.length === 1 ? 'selecionada' : 'selecionadas'}
            </span>
          )}

          {filteredTotal > browserPageSize && (
            <div className="workspace-browser-pagination" aria-label="Paginação do Workspace">
              <button
                type="button"
                className="codex-pill-btn codex-pill-btn-secondary"
                disabled={!hasPreviousPage || isLoadingBrowser}
                onClick={() => loadPage(Math.max(0, browserOffset - browserPageSize))}
              >
                Anterior
              </button>
              <span>Página {currentPage} de {totalPages}</span>
              <button
                type="button"
                className="codex-pill-btn codex-pill-btn-secondary"
                disabled={!hasNextPage || isLoadingBrowser}
                onClick={() => loadPage(browserOffset + browserPageSize)}
              >
                Próxima
              </button>
            </div>
          )}

          {browserView === 'editais' && recentlyAddedCandidateIds.length > 0 && (
            <button
              type="button"
              onClick={() => setRecentlyAddedOnly((value) => !value)}
              aria-pressed={recentlyAddedOnly}
              aria-label={`Recém-adicionados (${recentlyAddedCandidateIds.length})`}
              className="codex-pill-btn codex-pill-btn-secondary interactive-btn"
            >
              Recém-adicionados ({recentlyAddedCandidateIds.length})
            </button>
          )}
        </div>

      )}

      {browserContractFilter && (
        <div className="workspace-browser-reveal" role="status">
          <span>Filtro de contratações do Maestro ({filteredTotal} de {browserContractFilter.length}).</span>
          <button type="button" onClick={() => searchBrowser('')}>Restaurar acervo</button>
        </div>
      )}
      {browserRevealLens && (
        <div className="workspace-browser-reveal" role="status">
          <span>Contratação revelada temporariamente fora do filtro “{browserRevealLens.query}”.</span>
          <button type="button" onClick={restoreBrowserFilter}>Restaurar filtro</button>
        </div>
      )}

      {browserView === 'editais' && priceRangeFilter && (
        <div className="workspace-browser-reveal workspace-browser-price-range" role="status">
          <span>{priceRangeFilter.label} · {rows.length} {rows.length === 1 ? 'edital' : 'editais'} nesta página</span>
          <button type="button" onClick={() => {
            searchInputRef.current?.focus({ preventScroll: true });
            priceRangeFilter.onClear();
          }}>Limpar faixa de valor</button>
        </div>
      )}

      <div className={`workspace-browser-body detail-preference-${workspaceDetailPlacement} ${hasCandidateDetail ? 'has-detail' : ''}`}>
        <div
          ref={listContainerRef}
          className="candidate-list workspace-browser-list"
          data-view-transition={String(isBrowserViewEntering)}
          onScroll={handleListScroll}
        >
          {isLoadingBrowser ? (
            <div className="workspace-browser-empty" role="status">
              Carregando {browserView === 'atas' ? 'atas' : 'editais'}…
            </div>
          ) : rows.length === 0 ? (
            <div className="workspace-browser-empty">
              {browserQuery
                ? `Nenhum resultado encontrado para “${browserQuery}”.`
                : `Nenhum ${browserView === 'atas' ? 'registro de ata' : 'edital'} nesta projeção.`}
            </div>
          ) : browserView === 'atas' ? (
            rows.map((ata) => (
              <AtaCard
                key={ata.ata_pncp_id}
                ata={ata}
                appearance={workspaceBrowserAppearance}
                detailPlacement={workspaceDetailPlacement}
              />
            ))
          ) : (
            rows.flatMap((candidate, index) => [
              <div key={candidate.id} data-candidate-id={candidate.id}
                data-maestro-highlighted={String(String(candidate.id) === String(highlightedCandidateId))}
                data-detail-attached={index === detailIndex && isPreviewOpen ? 'true' : undefined}>
                <CandidateCard
                  candidate={candidate}
                  appearance={workspaceBrowserAppearance}
                  isHighlighted={
                    String(candidate.id) === String(highlightedCandidateId)
                    || recentlyAddedCandidateIds.some((id) => String(id) === String(candidate.id))
                  }
                  variant="B"
                />
              </div>,
              ...(index === detailIndex ? [
                <div className="workspace-inline-preview" key="candidate-preview"><PreviewPanel embedded /></div>,
              ] : []),
            ])
          )}
          {browserView === 'editais' && (detailIndex < 0 || isLoadingBrowser) && (
            <div className="workspace-inline-preview" key="candidate-preview"><PreviewPanel embedded /></div>
          )}
        </div>
      </div>
      <CandidateSelectionPanel workspaceId={workspaceId} entries={selectedCandidates} />
    </section>
  );
}
