import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { FileText, FileSpreadsheet, ChevronLeft, ChevronRight, ChevronDown, Brain } from 'lucide-react';
import { useMediaQuery } from '@mui/material';
import { DataGrid, GridFooterContainer, gridPaginationModelSelector, gridPaginationRowCountSelector, useGridApiContext, useGridSelector } from '@mui/x-data-grid';
import { API_BASE } from '../../config/api';
import { DiffToggle, InlineDiff, ItemDescriptionDiff, ItemDiff } from './ReferentialDiffView.jsx';
import { useConfirmedReferentialDiff } from './useConfirmedReferentialDiff';
import { itemText } from './referentialDiff.js';
import { AnalysisCriteriaList, WorkspaceAnalysisCriteria } from './WorkspaceAnalysisCriteria';
import './WorkspaceResearchPanel.css';

function legacyTerms(workspace) {
  try {
    const criteria = typeof workspace.criterios_json === 'string'
      ? JSON.parse(workspace.criterios_json) : workspace.criterios_json;
    return Array.isArray(criteria?.sinonimos_tecnicos) ? criteria.sinonimos_tecnicos : [];
  } catch {
    return [];
  }
}

const getItemId = item => item.item_key;
const autoRowHeight = () => 'auto';

function ReferentialGridFooter({ revision }) {
  const apiRef = useGridApiContext();
  const { page, pageSize } = useGridSelector(apiRef, gridPaginationModelSelector);
  const count = useGridSelector(apiRef, gridPaginationRowCountSelector);
  const first = count ? page * pageSize + 1 : 0;
  const last = Math.min((page + 1) * pageSize, count);
  return (
    <GridFooterContainer className="workspace-reference-grid-footer">
      <span>Referencial {revision}</span>
      <span className="workspace-reference-grid-range">
        {first}–{last} de {count}
        {count > pageSize && <>
          <button type="button" aria-label="Página anterior do referencial" disabled={page === 0} onClick={() => apiRef.current.setPage(page - 1)}><ChevronLeft size={14} aria-hidden="true" /></button>
          <button type="button" aria-label="Próxima página do referencial" disabled={last >= count} onClick={() => apiRef.current.setPage(page + 1)}><ChevronRight size={14} aria-hidden="true" /></button>
        </>}
      </span>
    </GridFooterContainer>
  );
}

function MissingValue({ label }) {
  return <span title={label} aria-label={label}>—</span>;
}

function ReferentialGrid({ items, sources, sourceHref, revision, comparison }) {
  const narrow = useMediaQuery('(max-width: 560px)');
  const columns = [
    { field: 'numero', headerName: '#', width: narrow ? 32 : 48, minWidth: 26, renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="numero" /> : row.numero ?? '—' },
    { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 80, renderCell: ({ row, tabIndex }) => comparison ? (
      <div className="workspace-reference-grid-description">
        <ItemDescriptionDiff row={row} />
        {narrow && <div className="workspace-reference-mobile-meta">
          <span>Unid.: <ItemDiff row={row} field="unidade" /></span>
          <span>Qtd.: <ItemDiff row={row} field="quantidade" /></span>
        </div>}
        {row.before && row.after && itemText(row.before, 'incluir_na_pesquisa') !== itemText(row.after, 'incluir_na_pesquisa')
          ? <small><InlineDiff before={row.before.incluir_na_pesquisa === false ? 'Fora da pesquisa' : 'Incluído na pesquisa'} after={row.after.incluir_na_pesquisa === false ? 'Fora da pesquisa' : 'Incluído na pesquisa'} /></small>
          : (row.after || row.before).incluir_na_pesquisa === false && <small className="workspace-research-excluded">Fora da pesquisa</small>}
        {sources.filter(source => (row.after || row.before).source_refs?.includes(source.source_id)).map(source =>
          <small key={source.source_id}><a tabIndex={tabIndex} href={sourceHref(source.source_id)} download>{source.name}</a></small>)}
      </div>
    ) : (
      <div className="workspace-reference-grid-description">
        <div>{row.descricao}</div>
        {narrow && <div className="workspace-reference-mobile-meta">
          <span>{row.unidade ? `Unid.: ${row.unidade}` : <>Unid.: <MissingValue label="Unidade não informada" /></>}</span>
          <span>{row.quantidade == null ? <>Qtd.: <MissingValue label="Quantidade não informada" /></> : `Qtd.: ${row.quantidade.toLocaleString('pt-BR', { maximumFractionDigits: 20 })}`}</span>
        </div>}
        {row.especificacao && <small>{row.especificacao}</small>}
        {row.base_oficial?.sistema && <small>Base oficial: {row.base_oficial.sistema} · {row.base_oficial.codigo}</small>}
        {row.incluir_na_pesquisa === false && <small className="workspace-research-excluded">Fora da pesquisa</small>}
        {row.confirmacao_excepcional && <small>Inclusão excepcional confirmada</small>}
        {sources.filter(source => row.source_refs?.includes(source.source_id)).map(source =>
          <small key={source.source_id}><a tabIndex={tabIndex} href={sourceHref(source.source_id)} download>{source.name}</a></small>
        )}
      </div>
    ) },
    ...(!narrow ? [{ field: 'unidade', headerName: 'Unid.', width: 88, minWidth: 44, renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="unidade" /> : row.unidade || <MissingValue label="Unidade não informada" /> },
    { field: 'quantidade', headerName: 'Qtd.', width: 88, minWidth: 46, align: 'right', headerAlign: 'right', renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="quantidade" /> : row.quantidade == null ? <MissingValue label="Quantidade não informada" /> : row.quantidade.toLocaleString('pt-BR', { maximumFractionDigits: 20 }) }] : []),
  ];
  return (
    <div className="workspace-reference-grid-wrap" role="region" aria-label="Tabela de itens do referencial">
      <DataGrid
        aria-label="Itens do referencial"
        className="workspace-reference-grid"
        rows={comparison?.rows ?? items}
        columns={columns}
        getRowId={getItemId}
        getRowHeight={autoRowHeight}
        autoHeight
        disableColumnMenu
        disableColumnSorting
        disableColumnFilter
        disableColumnResize
        disableRowSelectionOnClick
        rowSelection={false}
        showCellVerticalBorder
        showColumnVerticalBorder
        columnHeaderHeight={36}
        pageSizeOptions={[25]}
        initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
        slots={{ footer: ReferentialGridFooter }}
        slotProps={{ footer: { revision } }}
      />
    </div>
  );
}

function ReferentialSection({ title, icon, initiallyOpen = false, focusOnOpen = false, criteria = false, children }) {
  const summary = useRef(null);
  useEffect(() => {
    if (focusOnOpen) summary.current?.focus();
  }, [focusOnOpen]);
  return (
    <details className="workspace-reference-section" open={initiallyOpen}>
      <summary ref={summary} data-criteria-focus={criteria ? '' : undefined}>
        <h3>{icon}{title}</h3>
        <ChevronDown className="workspace-reference-chevron" size={16} aria-hidden="true" />
      </summary>
      <div className="workspace-reference-section-body">{children}</div>
    </details>
  );
}

export function WorkspaceResearchPanel({
  workspace, browserQuery, titleAlreadyVisible = false, analysisCriteriaText, analysisCriteria, targetSection,
}) {
  const [result, setResult] = useState({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const panel = useRef(null);
  const wasEditingCriteria = useRef(false);
  const editingCriteria = Boolean(analysisCriteria?.draft);
  useLayoutEffect(() => {
    // Adding or clearing criteria switches between the accordion and the standalone action.
    if (wasEditingCriteria.current && !editingCriteria && document.activeElement === document.body) {
      panel.current?.querySelector('[data-criteria-focus]')?.focus();
    }
    wasEditingCriteria.current = editingCriteria;
  }, [editingCriteria]);
  const workspaceId = workspace.id;
  const revision = workspace.active_referential_revision;
  const isBenchmark = workspace.modo_operacao === 'benchmarking';
  const loadError = isBenchmark ? 'Não foi possível carregar a base do Benchmarking.' : 'Não foi possível carregar os itens da pesquisa.';

  useEffect(() => {
    const controller = new AbortController();
    setResult({ status: 'loading' });
    const read = async () => {
      try {
        const response = await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/entry-reference`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (response.status === 404) {
          setResult({ status: 'legacy' });
          return;
        }
        if (!response.ok) throw new Error(loadError);
        const data = await response.json();
        if (!Array.isArray(data.entry_reference?.itens)
          || String(data.workspace_id) !== String(workspaceId)
          || (revision && data.referential_revision !== revision)) {
          throw new Error('A base recebida não corresponde ao referencial ativo.');
        }
        if (!controller.signal.aborted) setResult({ status: 'ready', data });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ status: 'error', message: error instanceof TypeError
          ? `${loadError} Verifique a conexão e tente novamente.` : error.message });
      }
    };
    void read();
    return () => controller.abort();
  }, [workspaceId, revision, attempt, loadError]);

  const { comparison, toggle } = useConfirmedReferentialDiff(workspaceId, result.status === 'ready' ? result.data : null);
  const showing = comparison?.status === 'ready' && comparison.shown && comparison.count > 0;
  const items = result.data?.entry_reference.itens || [];
  const initialQuestion = result.data?.entry_reference.intencao_inicial?.trim();
  // The caller must supply the persisted text via #189 when that contract is integrated.
  // No inference from legacy search terms or from the referential projection.
  const criteriaText = analysisCriteria?.current?.text ?? analysisCriteriaText;
  const hasCriteria = typeof criteriaText === 'string' && Boolean(criteriaText.trim());
  const focusCriteria = targetSection === 'criteria';
  const criteriaEditor = analysisCriteria && <WorkspaceAnalysisCriteria
    criteria={analysisCriteria} activeRevision={revision} focusOnOpen={focusCriteria && !hasCriteria} />;
  const sources = result.data?.sources || [];
  const terms = result.status === 'legacy' ? legacyTerms(workspace) : result.data?.sinonimos_tecnicos || [];
  const sourceHref = (sourceId) => `${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/entry-sources/${encodeURIComponent(sourceId)}`;
  return (
    <section ref={panel} className="workspace-research" aria-label={isBenchmark ? 'Base do Benchmarking' : 'Itens da pesquisa'}>
      {result.status === 'loading' && <p role="status">{isBenchmark ? 'Carregando base do Benchmarking…' : 'Carregando itens da pesquisa…'}</p>}
      {result.status === 'error' && <div role="alert">
        <p>{result.message}</p>
        <button type="button" className="workspace-rail-action" onClick={() => setAttempt(value => value + 1)}>{isBenchmark ? 'Tentar carregar base novamente' : 'Tentar carregar itens novamente'}</button>
      </div>}
      {result.status === 'legacy' && <p className="workspace-rail-empty">{isBenchmark ? 'Este Workspace não possui uma base de entrada confirmada disponível.' : 'Este Workspace não possui uma base de entrada com itens estruturados.'}</p>}
      {result.status === 'ready' && <>
        {showing && comparison.before !== comparison.after ? <p className="workspace-research-object"><InlineDiff before={comparison.before} after={comparison.after} words /></p>
          : result.data.objeto && (!titleAlreadyVisible || result.data.objeto !== (workspace.nome || workspace.descricao_necessidade)) && <p className="workspace-research-object">{result.data.objeto}</p>}
        {comparison?.status === 'ready' && comparison.count > 0 ? <div className="referential-diff-controls">
          <small>Comparação com {comparison.previousRevision}</small><DiffToggle count={comparison.count} shown={showing} onToggle={toggle} />
        </div> : comparison?.status === 'empty' ? <small>Nenhuma revisão anterior para comparar.</small>
          : comparison?.status === 'ready' ? <small>Nenhuma alteração nos campos exibidos.</small>
            : <div className="referential-diff-controls">
              {comparison?.status === 'error' && <span role="alert">Não foi possível consultar as alterações da revisão.</span>}
              <button type="button" className="referential-diff-toggle" disabled={comparison?.status === 'loading'} onClick={toggle}>
                {comparison?.status === 'loading' ? 'Consultando alterações…' : comparison?.status === 'error' ? 'Tentar consultar alterações novamente' : 'Mostrar alterações da revisão'}
              </button>
            </div>}
        {comparison?.status === 'ready' && (comparison.shown || !comparison.count) && comparison.sourcesUnavailable && <small>Não foi possível comparar as fontes desta revisão.</small>}
        {showing && comparison.sources?.count > 0 ? <section className="workspace-research-files" aria-label="Alterações das fontes referenciais">
          <h3 className="workspace-reference-label">Arquivos referenciais</h3>
          <ul className="referential-diff-sources">{comparison.sources.rows.map(source => <li key={source.source_id}>
            <a href={`${sourceHref(source.source_id)}?referential_revision=${encodeURIComponent(source.after ? result.data.referential_revision : comparison.previousRevision)}`} download>
              <InlineDiff before={source.before ? source.name : ''} after={source.after ? source.name : ''} />
            </a>{source.before !== source.after && <small> · {source.after ? 'Fonte incluída' : 'Fonte retirada'}</small>}
          </li>)}</ul>
        </section> : sources.length > 0 && <section className="workspace-research-files">
          <h3 className="workspace-reference-label">Arquivos referenciais</h3>
          <ul className="workspace-research-sources">
            {sources.map(source => <li key={source.source_id}>
              <a href={sourceHref(source.source_id)} download>
                {/\.(xlsx?|csv|ods)$/i.test(source.name) ? <FileSpreadsheet size={14} color="#166534" aria-hidden="true" /> : <FileText size={14} color={/\.pdf$/i.test(source.name) ? '#b91c1c' : undefined} aria-hidden="true" />} {source.name}
              </a>
              {source.warning && <small>{source.warning}</small>}
            </li>)}
          </ul>
        </section>}
        {items.length > 0 || (showing && comparison.items.rows.length > 0) ? <ReferentialSection title={`Itens do referencial (${items.length})`} initiallyOpen focusOnOpen={targetSection === 'items'}>
          {showing && comparison.items.orderChanged && <small>Ordem dos itens alterada</small>}
          <ReferentialGrid items={items} sources={sources} sourceHref={sourceHref} revision={result.data.referential_revision} comparison={showing ? comparison.items : null} />
        </ReferentialSection> : <small className="workspace-reference-revision">Referencial {result.data.referential_revision}</small>}
        {hasCriteria ? <ReferentialSection title="Critérios de análise" criteria
          initiallyOpen={focusCriteria || Boolean(analysisCriteria?.draft)} focusOnOpen={focusCriteria}
          icon={<Brain size={16} color="var(--color-secondary)" aria-hidden="true" />}>
          {criteriaEditor || <section className="workspace-analysis-criteria" aria-label="Critérios de análise">
            <AnalysisCriteriaList text={criteriaText} />
          </section>}
        </ReferentialSection> : criteriaEditor}
        {initialQuestion && <ReferentialSection title="Perguntas de investigação" initiallyOpen>
          <small className="workspace-research-note">Pergunta ou objetivo inicial confirmado</small>
          <ul className="workspace-research-questions"><li>{initialQuestion}</li></ul>
        </ReferentialSection>}
        {!initialQuestion && isBenchmark && <p className="workspace-research-note">Nenhuma pergunta ou objetivo foi definido na Início.</p>}
        {!items.length && !initialQuestion && !sources.length && <p className="workspace-research-note">Nenhum item estruturado neste referencial.</p>}
      </>}
      {result.status === 'legacy' && criteriaEditor}
      {terms.length > 0 && <div className="workspace-research-terms">
        <h3>Termos de apoio</h3>
        <ul>{terms.map((term, index) => <li key={`${index}:${term}`}>{term}</li>)}</ul>
      </div>}
      {browserQuery && <div className="workspace-rail-query">
        <span>Filtro atual da fila</span><strong>{browserQuery}</strong>
      </div>}
    </section>
  );
}
