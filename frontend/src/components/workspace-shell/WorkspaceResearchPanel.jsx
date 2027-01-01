import { itemParticipates } from '../../store/referentialEditItems';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ChevronDown, Brain } from 'lucide-react';
import { useMediaQuery } from '@mui/material';
import { InactiveItemsToggle, ReferentialDataGrid, ReferentialFileChip, ReferentialItemsSection, ReferentialTitle } from './ReferentialPresentation';
import { API_BASE } from '../../config/api';
import { DiffToggle, InlineDiff, ItemDescriptionDiff, ItemDiff } from './ReferentialDiffView.jsx';
import { useConfirmedReferentialDiff } from './useConfirmedReferentialDiff';
import { itemText, visibleComparisonRows } from './referentialDiff.js';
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

function MissingValue({ label }) {
  return <span title={label} aria-label={label}>—</span>;
}

function ReferentialGrid({ items, sources, sourceHref, comparison, showInactive }) {
  const narrow = useMediaQuery('(max-width: 560px)');
  const columns = [
    { field: 'numero', headerName: '#', width: narrow ? 32 : 60, minWidth: 26, renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="numero" /> : row.numero ?? '—' },
    { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 80, renderCell: ({ row, tabIndex }) => comparison ? (
      <div className="workspace-reference-grid-description">
        <ItemDescriptionDiff row={row} />
        {narrow && <div className="workspace-reference-mobile-meta">
          <span>Unid.: <ItemDiff row={row} field="unidade" /></span>
          <span>Qtd.: <ItemDiff row={row} field="quantidade" /></span>
        </div>}
        {row.before && row.after && itemText(row.before, 'incluir_na_pesquisa') !== itemText(row.after, 'incluir_na_pesquisa')
          ? <small><InlineDiff before={itemText(row.before, 'incluir_na_pesquisa')} after={itemText(row.after, 'incluir_na_pesquisa')} /></small>
          : !itemParticipates(row.after || row.before) && <small className="workspace-research-excluded">Desativado</small>}
        {row.before && row.after && itemText(row.before, 'confirmacao_excepcional') !== itemText(row.after, 'confirmacao_excepcional')
          && <small>Autorização excepcional: <InlineDiff before={itemText(row.before, 'confirmacao_excepcional')} after={itemText(row.after, 'confirmacao_excepcional')} /></small>}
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
        {!itemParticipates(row) && <small className="workspace-research-excluded">Desativado</small>}
        {row.confirmacao_excepcional && <small>Inclusão excepcional confirmada</small>}
        {sources.filter(source => row.source_refs?.includes(source.source_id)).map(source =>
          <small key={source.source_id}><a tabIndex={tabIndex} href={sourceHref(source.source_id)} download>{source.name}</a></small>
        )}
      </div>
    ) },
    ...(!narrow ? [{ field: 'unidade', headerName: 'Unid.', width: 82, minWidth: 44, renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="unidade" /> : row.unidade || <MissingValue label="Unidade não informada" /> },
    { field: 'quantidade', headerName: 'Qtd.', width: 96, minWidth: 46, align: 'right', headerAlign: 'right', renderCell: ({ row }) => comparison ? <ItemDiff row={row} field="quantidade" /> : row.quantidade == null ? <MissingValue label="Quantidade não informada" /> : row.quantidade.toLocaleString('pt-BR', { maximumFractionDigits: 20 }) }] : []),
  ];
  const rows = comparison ? visibleComparisonRows(comparison.rows, showInactive) : showInactive ? items : items.filter(itemParticipates);
  const hiddenItems = !showInactive && rows.length === 0 && (comparison ? comparison.rows.length > 0 : items.length > 0);
  return (
    <div className="workspace-reference-grid-wrap" role="region" aria-label="Tabela de itens do referencial">
      <ReferentialDataGrid rows={rows} columns={columns} hiddenItems={hiddenItems} />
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
  workspace, browserQuery, titleAlreadyVisible = false, analysisCriteriaText, analysisCriteria, targetSection, referentialRevision = null, titleTarget, auxiliaryOnly = false, editBase, onEditTitle, confirmedVisibilityReset = 0,
}) {
  const [result, setResult] = useState({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [investigationAttempt, setInvestigationAttempt] = useState(0);
  const [investigations, setInvestigations] = useState(null);
  const [showInactive, setShowInactive] = useState(false);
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
  const revision = referentialRevision || workspace.active_referential_revision;
  useEffect(() => { setShowInactive(false); }, [workspaceId, revision, confirmedVisibilityReset]);
  const capability = workspace.modo_operacao || 'pesquisa_precos';
  const isBenchmark = capability === 'benchmarking';
  const loadError = isBenchmark ? 'Não foi possível carregar a base do Benchmarking.' : 'Não foi possível carregar os itens da pesquisa.';

  useEffect(() => {
    const controller = new AbortController();
    setResult({ status: 'loading' });
    const read = async () => {
      try {
        const prefix = `${API_BASE}/workspace/${encodeURIComponent(workspaceId)}`;
        const suffix = referentialRevision ? `?referential_revision=${encodeURIComponent(referentialRevision)}` : '';
        const response = await fetch(`${prefix}/entry-reference${suffix}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (response.status === 404) {
          if (referentialRevision) {
            // A confirmed legacy revision may have no structured entry base.
            // Read its actual object from the authorized history, never the active projection.
            const historyResponse = await fetch(`${prefix}/referential-revisions`, { signal: controller.signal, cache: 'no-store' });
            if (!historyResponse.ok) throw new Error(loadError);
            const records = await historyResponse.json();
            const record = Array.isArray(records) && records.find(row => row.revision_id === referentialRevision);
            if (!record || typeof record.descricao_necessidade !== 'string') throw new Error('Revisão não encontrada.');
            if (!controller.signal.aborted) setResult({ status: 'historical-unstructured', object: record.descricao_necessidade || record.criterios?.objeto });
          } else setResult({ status: 'legacy' });
          return;
        }
        if (!response.ok) throw new Error(loadError);
        const data = await response.json();
        if (!Array.isArray(data.entry_reference?.itens)
          || String(data.workspace_id) !== String(workspaceId)
          || (revision && data.referential_revision !== revision)) {
          throw new Error('A base recebida não corresponde ao referencial solicitado.');
        }
        if (!controller.signal.aborted) setResult({ status: 'ready', data });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ status: 'error', message: error instanceof TypeError
          ? `${loadError} Verifique a conexão e tente novamente.` : error.message });
      }
    };
    void read();
    return () => controller.abort();
  }, [workspaceId, revision, referentialRevision, attempt, loadError]);

  const canReadQuestions = !referentialRevision;
  const questionKey = JSON.stringify([workspaceId, capability]);
  useEffect(() => {
    if (!canReadQuestions) return;
    const controller = new AbortController();
    setInvestigations({ key: questionKey, status: 'loading' });
    async function load() {
      try {
        const response = await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/investigations`, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error();
        const records = await response.json();
        if (!Array.isArray(records) || records.some(record => typeof record?.id !== 'string' || typeof record.primary_capability !== 'string' || typeof record.question !== 'string')) throw new Error();
        if (!controller.signal.aborted) setInvestigations({ key: questionKey, status: 'ready', records: records.filter(record => record.primary_capability === capability) });
      } catch {
        if (!controller.signal.aborted) setInvestigations({ key: questionKey, status: 'error' });
      }
    }
    void load();
    return () => controller.abort();
  }, [canReadQuestions, questionKey, workspaceId, capability, investigationAttempt]);
  const { comparison, toggle } = useConfirmedReferentialDiff(workspaceId, result.status === 'ready' ? result.data : null, referentialRevision);
  const showing = comparison?.status === 'ready' && comparison.shown && comparison.count > 0;
  const items = result.data?.entry_reference.itens || [];
  const initialQuestion = (auxiliaryOnly ? editBase?.criterios.entry_reference?.intencao_inicial : result.data?.entry_reference.intencao_inicial)?.trim();
  const questionState = canReadQuestions && investigations?.key === questionKey ? investigations : null;
  const normalizeQuestion = value => value.trim().replace(/\s+/g, ' ').toLocaleLowerCase('pt-BR');
  const seenQuestions = new Set(initialQuestion ? [normalizeQuestion(initialQuestion)] : []);
  const laterQuestions = (questionState?.records || []).filter(record => {
    const normalized = normalizeQuestion(record.question);
    if (!normalized || seenQuestions.has(normalized)) return false;
    seenQuestions.add(normalized);
    return true;
  });
  // The caller must supply the persisted text via #189 when that contract is integrated.
  // No inference from legacy search terms or from the referential projection.
  const criteriaText = analysisCriteria?.current?.text ?? analysisCriteriaText;
  const hasCriteria = typeof criteriaText === 'string' && Boolean(criteriaText.trim());
  const focusCriteria = targetSection === 'criteria';
  const criteriaEditor = analysisCriteria && <WorkspaceAnalysisCriteria
    criteria={analysisCriteria} activeRevision={revision} focusOnOpen={focusCriteria && !hasCriteria} />;
  const sources = result.data?.sources || [];
  const terms = auxiliaryOnly ? editBase?.criterios.sinonimos_tecnicos || [] : result.status === 'legacy' ? legacyTerms(workspace) : result.data?.sinonimos_tecnicos || [];
  const sourceHref = (sourceId, requested = referentialRevision) => `${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/entry-sources/${encodeURIComponent(sourceId)}${requested ? `?referential_revision=${encodeURIComponent(requested)}` : ''}`;
  const object = result.status === 'historical-unstructured' ? result.object
    : result.status === 'ready' ? result.data.descricao_necessidade || (!referentialRevision ? workspace.descricao_necessidade : '') || result.data.objeto
      : !referentialRevision ? workspace.descricao_necessidade : '';
  const titleText = object || (referentialRevision ? 'Referencial histórico' : 'Referencial do Workspace');
  const titleContent = showing && comparison.before !== comparison.after
    ? <InlineDiff before={comparison.before} after={comparison.after} words /> : titleText;
  const title = <h2 className="workspace-reference-heading-text">{onEditTitle
    ? <button type="button" className="workspace-reference-title-edit" onClick={onEditTitle} title="Editar necessidade">{titleContent}</button> : titleContent}</h2>;
  const hasItems = items.length > 0 || (showing && comparison.items.rows.length > 0);
  const hasInactive = items.some(row => !itemParticipates(row))
    || (showing && comparison.items.rows.some(row => !itemParticipates(row.after || row.before)));
  const diffActions = comparison?.status === 'ready' && comparison.count > 0
    ? <DiffToggle count={comparison.count} shown={showing} onToggle={toggle} />
    : comparison?.status === 'empty' ? <small>Nenhuma revisão anterior para comparar.</small>
      : comparison?.status === 'ready' ? <small>Nenhuma alteração nos campos exibidos.</small>
        : <button type="button" className="referential-diff-toggle" disabled={comparison?.status === 'loading'} onClick={toggle}>
          {comparison?.status === 'loading' ? 'Consultando…' : comparison?.status === 'error' ? 'Tentar novamente' : 'Comparar revisão'}
        </button>;
  if (auxiliaryOnly && !hasCriteria && !criteriaEditor && result.status !== 'loading' && !initialQuestion && !laterQuestions.length
    && questionState?.status === 'ready' && !terms.length && !browserQuery) return null;
  return (
    <section ref={panel} className="workspace-research" aria-label={isBenchmark ? 'Base do Benchmarking' : 'Itens da pesquisa'}>
      {!auxiliaryOnly && titleAlreadyVisible && <ReferentialTitle target={titleTarget}>{title}</ReferentialTitle>}
      {!auxiliaryOnly && result.status === 'loading' && <p role="status">{isBenchmark ? 'Carregando base do Benchmarking…' : 'Carregando itens da pesquisa…'}</p>}
      {!auxiliaryOnly && result.status === 'error' && <div role="alert">
        <p>{result.message}</p>
        <button type="button" className="workspace-rail-action" onClick={() => setAttempt(value => value + 1)}>{isBenchmark ? 'Tentar carregar base novamente' : 'Tentar carregar itens novamente'}</button>
      </div>}
      {!auxiliaryOnly && result.status === 'legacy' && <p className="workspace-rail-empty">{isBenchmark ? 'Este Workspace não possui uma base de entrada confirmada disponível.' : 'Este Workspace não possui uma base de entrada com itens estruturados.'}</p>}
      {!auxiliaryOnly && result.status === 'historical-unstructured' && <>
        {!titleAlreadyVisible && <p className="workspace-research-object">{result.object}</p>}
        <p className="workspace-rail-empty">Esta revisão não possui uma base de entrada estruturada disponível.</p>
      </>}
      {!auxiliaryOnly && result.status === 'ready' && <>
        {!titleAlreadyVisible && (object || showing) && <p className="workspace-research-object">{titleContent}</p>}
        {comparison?.status === 'error' && <small role="alert">Não foi possível consultar as alterações da revisão.</small>}
        {result.data.sources_unavailable && <small role="status">Vínculo histórico das fontes indisponível. Nenhum arquivo foi atribuído sem verificação.</small>}
        {comparison?.status === 'ready' && (comparison.shown || !comparison.count) && comparison.sourcesUnavailable && <small>Não foi possível comparar as fontes desta revisão.</small>}
        {showing && comparison.sources?.count > 0 ? <section className="workspace-research-files" aria-label="Alterações das fontes referenciais">
          <h3 className="workspace-reference-label">Arquivos</h3>
          <ul className="workspace-research-sources">{comparison.sources.rows.map(source => <li key={source.source_id}>
            <ReferentialFileChip name={source.name} href={sourceHref(source.source_id, source.after ? result.data.referential_revision : comparison.previousRevision)}>
              <InlineDiff before={source.before ? source.name : ''} after={source.after ? source.name : ''} />
            </ReferentialFileChip>{source.before !== source.after && <small className="workspace-reference-sr-only">{source.after ? 'Fonte incluída' : 'Fonte retirada'}</small>}
          </li>)}</ul>
        </section> : sources.length > 0 && <section className="workspace-research-files">
          <h3 className="workspace-reference-label">Arquivos</h3>
          <ul className="workspace-research-sources">
            {sources.map(source => <li key={source.source_id}>
              <ReferentialFileChip name={source.name} href={sourceHref(source.source_id)} />
              {source.warning && <small>{source.warning}</small>}
            </li>)}
          </ul>
        </section>}
        {hasItems ? <ReferentialItemsSection title={`Itens do referencial (${items.length})`} actions={<>{hasInactive && <InactiveItemsToggle shown={showInactive} onToggle={() => setShowInactive(value => !value)} />}{diffActions}</>} focusOnOpen={targetSection === 'items'}>
          {showing && comparison.items.orderChanged && <small>Ordem dos itens alterada</small>}
          <ReferentialGrid items={items} sources={sources} sourceHref={sourceHref} comparison={showing ? comparison.items : null} showInactive={showInactive} />
        </ReferentialItemsSection> : <div className="workspace-reference-toolbar-actions workspace-reference-toolbar-standalone">{diffActions}</div>}
        {!items.length && !initialQuestion && !sources.length && <p className="workspace-research-note">Nenhum item estruturado neste referencial.</p>}
      </>}
      {(result.status === 'ready' || auxiliaryOnly) && <>
        {hasCriteria ? <ReferentialSection title="Critérios de análise" criteria
          initiallyOpen={focusCriteria || Boolean(analysisCriteria?.draft)} focusOnOpen={focusCriteria}
          icon={<Brain size={16} color="var(--color-secondary)" aria-hidden="true" />}>
          {criteriaEditor || <section className="workspace-analysis-criteria" aria-label="Critérios de análise">
            <AnalysisCriteriaList text={criteriaText} />
          </section>}
        </ReferentialSection> : criteriaEditor}
      </>}
      {result.status === 'legacy' && !auxiliaryOnly && criteriaEditor}
      {(initialQuestion || laterQuestions.length > 0) && <ReferentialSection title="Perguntas de investigação" initiallyOpen>
        {initialQuestion && <><small className="workspace-research-note">Pergunta ou objetivo inicial confirmado</small>
          <ul className="workspace-research-questions"><li>{initialQuestion}</li></ul></>}
        {laterQuestions.length > 0 && <><small className="workspace-research-note">Investigações registradas</small>
          <ul className="workspace-research-questions">{laterQuestions.map(record => <li key={record.id}>{record.question.trim()}</li>)}</ul></>}
      </ReferentialSection>}
      {!auxiliaryOnly && result.status === 'ready' && !initialQuestion && isBenchmark && <p className="workspace-research-note">Nenhuma pergunta ou objetivo foi definido na Início.</p>}
      {canReadQuestions && (!questionState || questionState.status === 'loading') && <small role="status">Consultando perguntas de investigação…</small>}
      {questionState?.status === 'error' && <div role="alert"><small>Não foi possível consultar as perguntas de investigação.</small> <button type="button" className="workspace-rail-action" onClick={() => setInvestigationAttempt(value => value + 1)}>Tentar consultar perguntas novamente</button></div>}
      {terms.length > 0 && <ReferentialSection title="Termos de apoio">
        <div className="workspace-research-terms">
          <ul>{terms.map((term, index) => <li key={`${index}:${term}`}>{term}</li>)}</ul>
        </div>
      </ReferentialSection>}
      {browserQuery && <div className="workspace-rail-query">
        <span>Filtro atual da fila</span><strong>{browserQuery}</strong>
      </div>}
    </section>
  );
}
