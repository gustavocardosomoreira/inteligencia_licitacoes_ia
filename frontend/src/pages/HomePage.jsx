import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  ArrowRight, Check, ChevronDown, CircleHelp, FileSpreadsheet, FileText, Folder, LoaderCircle, Plus, Trash2, WandSparkles,
} from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { homePreparation } from '../services/homePreparation';
import { ItemReviewGrid } from './ItemReviewGrid';
import { parseItemQuantity } from './itemQuantity';
import './HomePage.css';

const priceMode = 'pesquisa_precos';
const benchmarkMode = 'benchmarking';
const emptyItem = { descricao: '', unidade: '', quantidade: '' };

function formatDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toLocaleDateString('pt-BR');
}

function StatusMessage({ state }) {
  if (!state.error) return null;
  return <div className="home-inline-error" role="alert">
    <strong>Não foi possível concluir esta etapa.</strong>
    <span>{state.error}</span>
    {state.fieldErrors?.length > 0 && <ul>{state.fieldErrors.map((error, index) => (
      <li key={`${error.field || 'field'}-${index}`}>{error.field ? `${error.field}: ` : ''}{error.message}</li>
    ))}</ul>}
  </div>;
}

function Activity({ label }) {
  return <span className="home-activity" role="status" aria-live="polite">
    <LoaderCircle size={16} aria-hidden="true" />{label}
  </span>;
}

function sourceStatus(file) {
  if (file.state === 'queued') return 'Anexado · envio ainda não iniciado';
  if (file.state === 'uploading') return 'Lendo arquivo…';
  if (file.state === 'failed') return file.error || 'Não foi possível ler este arquivo.';
  if (file.warning) return file.warning;
  return 'Pronto para interpretação';
}

function PreparationFiles({ state, preparation, isBusy, allowAdd = false }) {
  const [dropActive, setDropActive] = useState(false);
  state = { ...state, files: state.files.filter(file => file.role !== 'items') };
  const failed = state.files.filter(file => file.state === 'failed');
  if (!allowAdd && state.files.length === 0) return null;
  const handleDragEnter = event => {
    if (!allowAdd || isBusy) return;
    event.preventDefault();
    setDropActive(true);
  };
  const handleDragOver = event => {
    if (!allowAdd || isBusy) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    setDropActive(true);
  };
  const handleDragLeave = event => {
    if (!allowAdd || isBusy) return;
    if (event.currentTarget.contains(event.relatedTarget)) return;
    setDropActive(false);
  };
  const handleDrop = event => {
    if (!allowAdd || isBusy) return;
    event.preventDefault();
    setDropActive(false);
    preparation.addFiles(event.dataTransfer?.files);
  };
  return <section
    className={`home-attachments ${allowAdd ? 'is-drop-target' : 'home-review-files'} ${dropActive ? 'is-drop-active' : ''}`}
    aria-label={allowAdd ? 'Documentos da entrada' : 'Arquivos considerados'}
    onDragEnter={handleDragEnter}
    onDragOver={handleDragOver}
    onDragLeave={handleDragLeave}
    onDrop={handleDrop}
  >
    {!allowAdd && <div className="home-files-heading"><strong>Arquivos considerados</strong><span>{state.files.length}</span></div>}
    {state.files.length > 0 && <div className="home-file-list" aria-label="Arquivos adicionados">
      {state.files.map(file => <div className={`home-file-row is-${file.state} ${file.warning ? 'has-warning' : ''}`} key={file.client_id}>
        <FileText size={15} aria-hidden="true" />
        <span className="home-file-copy"><strong>{file.name}</strong><small>{sourceStatus(file)}</small></span>
        {file.state === 'uploading' && <LoaderCircle className="home-file-spinner" size={15} aria-label="Lendo arquivo" />}
        {file.state === 'ready' && !file.warning && <Check size={15} aria-label="Arquivo carregado" />}
        {file.state === 'failed' && (file.source_id || file.retryable !== false) && <button type="button" className="home-file-retry" disabled={isBusy} aria-label={`Tentar novamente ${file.name}`} onClick={() => preparation.retryFile(file.client_id)}>Tentar novamente</button>}
        {file.state !== 'uploading' && <button type="button" className="home-file-remove" disabled={isBusy} aria-label={`Remover ${file.name}`} onClick={() => preparation.removeFile(file.client_id)}><Trash2 size={14} aria-hidden="true" /></button>}
      </div>)}
    </div>}
    {failed.length > 0 && <div className="home-file-warning" role="status"><strong>Falha parcial.</strong><span>{failed.length === 1 ? 'Um arquivo não pôde ser lido; as outras entradas foram preservadas.' : `${failed.length} arquivos não puderam ser lidos; as outras entradas foram preservadas.`}</span></div>}
    {allowAdd && <>
      <label className={`home-attach-action ${isBusy ? 'is-disabled' : ''}`}>
        <input type="file" multiple aria-label="Adicionar arquivos" accept=".pdf,.zip,.rar,.7z,application/pdf,application/zip" disabled={isBusy} onChange={event => { preparation.addFiles(event.target.files); event.target.value = ''; }} />
        <Plus size={15} aria-hidden="true" /> Anexar
      </label>
      <span className="home-attachment-limits">Anexe ou arraste PDF/ZIP/RAR/7z com PDFs · até 20 arquivos, 25 MiB por arquivo e 100 MiB no total</span>
    </>}
  </section>;
}

function EconomicityControl({ selected, onChange, disabled }) {
  return <button type="button" className={`home-economicity-control ${selected ? 'is-selected' : ''}`}
    aria-label={selected ? 'Economicidade de ata selecionada' : 'Avaliar economicidade'}
    aria-pressed={selected} disabled={disabled} onClick={onChange} title="Pesquisar somente atas similares">
    {selected && <Check size={15} aria-hidden="true" />} Economicidade de ata
  </button>;
}

function SearchTerms({ state, preparation, disabled }) {
  const region = useRef(null);
  useEffect(() => {
    if (state.termsAttention) {
      region.current?.scrollIntoView?.({ block: 'nearest', behavior: 'auto' });
      region.current?.querySelector('summary')?.focus();
    }
  }, [state.termsAttention]);
  const terms = state.draft.termos_busca || [];
  return <section className="home-search-terms-section" ref={region} aria-label="Termos de busca">
    <div className="home-search-terms-heading">
      <details className="home-search-terms" open={state.termsOpen} onToggle={event => {
        if (event.currentTarget.open !== state.termsOpen) preparation.update({ termsOpen: event.currentTarget.open });
      }}>
        <summary><span>Termos de busca</span>{state.termsNeedReview && <small className="home-terms-pending">Revisar</small>}<ChevronDown size={15} aria-hidden="true" /></summary>
        <div className="home-search-terms-body">
          {state.termsAttention && <p role="status">Atualize os termos ou confirme que os revisou antes de continuar.</p>}
          <div className="home-terms-list">
            {terms.map((term, index) => <div className="home-term-row" key={index}>
              <input aria-label={`Termo ${index + 1}`} value={term} disabled={disabled} onChange={event => preparation.updateDraft(next => { next.termos_busca[index] = event.target.value; return next; })} />
              {terms.length > 1 && <button type="button" className="home-icon-action" disabled={disabled} aria-label={`Remover termo ${index + 1}`} onClick={() => preparation.updateDraft(next => { next.termos_busca.splice(index, 1); return next; })}><Trash2 size={14} /></button>}
            </div>)}
          </div>
          {terms.length < 4 && <button type="button" className="home-text-action" disabled={disabled} onClick={() => preparation.updateDraft(next => { next.termos_busca.push(''); return next; })}><Plus size={14} /> Adicionar termo</button>}
          {state.termsNeedReview && <label className="home-terms-reviewed"><input type="checkbox" checked={state.termsReviewed} disabled={disabled} onChange={event => preparation.setTermsReviewed(event.target.checked)} />Revisei os termos para este objeto</label>}
        </div>
      </details>
      <button type="button" className="home-text-action home-refresh-terms" disabled={disabled} onClick={() => preparation.refreshSearchTerms()}>
        {state.phase === 'updating_terms' ? <><LoaderCircle size={14} /> Atualizando…</> : 'Atualizar termos'}
      </button>
    </div>
  </section>;
}

function ReviewGaps({ gaps = [] }) {
  if (!gaps.length) return null;
  return <section className="home-review-gaps" aria-labelledby="home-review-gaps-title">
    <h2 id="home-review-gaps-title">Pontos para conferir</h2>
    <ul>{gaps.map((gap, index) => <li key={index}>{gap}</li>)}</ul>
  </section>;
}

function ItemTableField({ state, preparation, isBusy }) {
  const table = state.files.find(file => file.role === 'items');
  const [showFormat, setShowFormat] = useState(false);
  const [dropActive, setDropActive] = useState(false);
  const fieldRef = useRef(null);
  useEffect(() => {
    if (state.tableRequired) fieldRef.current?.focus();
  }, [state.tableRequired]);
  return <section className={`home-item-table ${state.tableRequired ? 'is-required' : ''} ${dropActive && !isBusy ? 'is-drop-active' : ''}`}
    aria-label="Tabela de itens" aria-busy={Boolean(state.tableUploadingName)}>
    <div className="home-item-table-row">
      <div className="home-item-table-drop" role="group" aria-label="Área para soltar tabela de itens"
        onDragEnter={event => { event.preventDefault(); if (!isBusy) setDropActive(true); }}
        onDragOver={event => { event.preventDefault(); if (!isBusy) { event.dataTransfer.dropEffect = 'copy'; setDropActive(true); } }}
        onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget)) setDropActive(false); }}
        onDrop={event => {
          event.preventDefault();
          setDropActive(false);
          if (!isBusy) preparation.setItemTable(event.dataTransfer?.files);
        }}>
        <label className={`home-attach-action home-item-table-action ${isBusy ? 'is-disabled' : ''}`}>
          <input ref={fieldRef} id="home-item-table" type="file" accept=".xlsx,.csv" disabled={isBusy}
            aria-label={table ? `Trocar ${table.name}` : 'Anexar tabela de itens'}
            aria-describedby={`${table ? 'home-item-table-selection ' : ''}${state.tableRequired && !state.tableError ? 'home-item-table-required ' : ''}${state.tableError ? 'home-item-table-error' : ''}`.trim() || undefined} aria-invalid={Boolean(state.tableError)}
            onChange={event => { preparation.setItemTable(event.target.files); event.target.value = ''; }} />
          <FileSpreadsheet size={15} aria-hidden="true" />
          {dropActive ? 'Solte CSV ou XLSX aqui' : table ? <span id="home-item-table-selection" className={`home-item-table-file is-${table.state}`}>{table.name}</span> : 'Anexar tabela de itens'}
        </label>
        {table && <button type="button" className="home-item-table-remove" disabled={isBusy}
          aria-label={`Remover ${table.name}`} onClick={() => preparation.removeFile(table.client_id)}><Trash2 size={14} aria-hidden="true" /></button>}
        <div className={`home-item-table-format ${showFormat ? 'is-open' : ''}`}
          onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setShowFormat(false); }}
          onKeyDown={event => { if (event.key === 'Escape') setShowFormat(false); }}>
          <button type="button" className="home-item-table-format-trigger" aria-label="Ver formato da tabela de itens"
            aria-describedby="home-item-table-help"
            onClick={() => setShowFormat(!showFormat)}><CircleHelp size={16} aria-hidden="true" /></button>
          <p id="home-item-table-help" role="tooltip" className="home-item-table-help">Anexe uma planilha com as colunas <strong>Item</strong> | <strong>Descrição</strong> | <strong>Unidade</strong> | <strong>Quantidade</strong>. Por padrão, todos os itens serão pesquisados. Caso não deseje pesquisar algum item, adicione a coluna <strong>Pesquisar</strong> e informe Sim ou Não. No Excel, os dados devem estar na primeira aba.</p>
        </div>
      </div>
    </div>
  </section>;
}

function ItemTableFeedback({ state }) {
  const table = state.files.find(file => file.role === 'items');
  if (!state.tableUploadingName && !state.tableRequired && !state.tableError) return null;
  return <div className="home-item-table-feedback">
    {state.tableUploadingName && <span className="home-item-table-progress" role="status">
      <LoaderCircle className="home-file-spinner" size={15} aria-hidden="true" /> Validando {state.tableUploadingName}…
    </span>}
    {state.tableRequired && !state.tableError && <p id="home-item-table-required" className="home-item-table-required" role="status">Foram identificados mais de 15 itens. {state.mode === benchmarkMode ? 'Reinterprete sem tabela ou importe os itens, se desejar.' : 'Importe a tabela para continuar.'}</p>}
    {state.tableError && <div id="home-item-table-error" role="alert" className="home-field-error">
      <p>{state.tableError}</p>
      {table?.state === 'ready' && <p>A tabela anterior foi mantida.</p>}
      <ul>{(state.tableFieldErrors || []).map((error, index) =>
        <li key={index}>{error.field}: {error.message}</li>)}</ul>
    </div>}
  </div>;
}

function ItemsReview({ state, preparation, onEditingChange, disabled, commitRef }) {
  const requireUnit = state.mode === priceMode;
  const [newItem, setNewItem] = useState(null);
  const [newItemQuantityError, setNewItemQuantityError] = useState(null);
  const [pendingOfficialItem, setPendingOfficialItem] = useState(null);
  const [isOfficialDialogClosing, setIsOfficialDialogClosing] = useState(false);
  const officialTriggerRef = useRef(null);
  const draft = state.draft;
  const items = draft.itens || [];
  const updateItem = (index, patch) => preparation.updateDraft(next => {
    next.itens[index] = { ...next.itens[index], ...patch };
    return next;
  });
  const parseQuantity = value => {
    try { return { value: parseItemQuantity(value) }; }
    catch (error) { return { error: error.message }; }
  };
  const addItem = event => {
    event.preventDefault();
    const description = newItem.descricao.trim();
    if (!description || (requireUnit && !newItem.unidade.trim())) return;
    const quantityResult = parseQuantity(newItem.quantidade);
    if (quantityResult.error) {
      setNewItemQuantityError(quantityResult.error);
      return;
    }
    preparation.updateDraft(next => {
      next.itens.push({
        item_key: `manual-${crypto.randomUUID()}`,
        numero: String(Math.max(0, ...next.itens.map(item => Number.parseInt(item.numero, 10) || 0)) + 1),
        descricao: description,
        unidade: newItem.unidade.trim(),
        quantidade: quantityResult.value,
        source_refs: [],
        base_oficial: null,
        incluir_na_pesquisa: true,
        confirmacao_excepcional: false,
      });
      return next;
    });
    setNewItemQuantityError(null);
    setNewItem(null);
  };
  useEffect(() => {
    if (!pendingOfficialItem) officialTriggerRef.current?.focus();
  }, [pendingOfficialItem]);
  useEffect(() => {
    if (!isOfficialDialogClosing) return undefined;
    const fallback = window.setTimeout(() => {
      setPendingOfficialItem(null);
      setIsOfficialDialogClosing(false);
    }, 250);
    return () => window.clearTimeout(fallback);
  }, [isOfficialDialogClosing]);
  const closeOfficialDialog = useCallback(() => {
    if (!pendingOfficialItem || isOfficialDialogClosing) return;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setPendingOfficialItem(null);
      return;
    }
    setIsOfficialDialogClosing(true);
  }, [isOfficialDialogClosing, pendingOfficialItem]);
  useEffect(() => {
    if (!pendingOfficialItem) return undefined;
    const closeOnEscape = event => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      closeOfficialDialog();
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [closeOfficialDialog, pendingOfficialItem]);
  const requestOfficialInclusion = item => {
    officialTriggerRef.current = document.activeElement;
    setIsOfficialDialogClosing(false);
    setPendingOfficialItem({
      itemKey: item.item_key,
      basisKey: JSON.stringify(item.base_oficial),
    });
  };
  const confirmOfficialInclusion = () => {
    const itemIndex = items.findIndex(item => item.item_key === pendingOfficialItem?.itemKey);
    const item = items[itemIndex];
    if (item && JSON.stringify(item.base_oficial) === pendingOfficialItem.basisKey) {
      updateItem(itemIndex, { incluir_na_pesquisa: true, confirmacao_excepcional: true });
    }
    closeOfficialDialog();
  };

  return <>
    <section className="home-items-section" aria-labelledby="home-price-items-title">
      <div className="home-section-heading"><h2 id="home-price-items-title">Itens da pesquisa</h2><span>{items.filter(item => item.incluir_na_pesquisa).length} incluído(s)</span></div>
      <ItemReviewGrid items={items} disabled={disabled} onEditingChange={onEditingChange} commitRef={commitRef}
        onUpdate={row => preparation.updateDraft(next => { const index = next.itens.findIndex(item => item.item_key === row.item_key); if (index >= 0) next.itens[index] = row; return next; })}
        onRemove={key => preparation.updateDraft(next => { next.itens = next.itens.filter(item => item.item_key !== key); return next; })}
        onToggle={item => {
          if (!item.incluir_na_pesquisa && item.base_oficial) requestOfficialInclusion(item);
          else updateItem(items.findIndex(row => row.item_key === item.item_key), { incluir_na_pesquisa: !item.incluir_na_pesquisa, confirmacao_excepcional: false });
        }} />
      <div className="home-add-item-area">
        {newItem ? <form className="home-add-item-form" onSubmit={addItem}>
          <label>Descrição<input autoFocus value={newItem.descricao} onChange={event => setNewItem({ ...newItem, descricao: event.target.value })} required /></label>
          <label>Unidade{!requireUnit && ' (opcional)'}<input value={newItem.unidade} onChange={event => setNewItem({ ...newItem, unidade: event.target.value })} required={requireUnit} /></label>
          <label>Quantidade (opcional)<input inputMode="decimal" value={newItem.quantidade} aria-invalid={newItemQuantityError ? 'true' : undefined} aria-describedby={newItemQuantityError ? 'home-new-item-quantity-error' : undefined} onChange={event => { setNewItem({ ...newItem, quantidade: event.target.value }); setNewItemQuantityError(null); }} /></label>
          {newItemQuantityError && <p id="home-new-item-quantity-error" role="alert" className="home-field-error">{newItemQuantityError}</p>}
          <div className="home-add-item-actions"><button className="home-secondary-button" type="button" onClick={() => { setNewItemQuantityError(null); setNewItem(null); }}>Cancelar</button><button className="home-primary-button" type="submit" disabled={!newItem.descricao.trim() || (requireUnit && !newItem.unidade.trim())}>Adicionar à tabela</button></div>
        </form> : <button type="button" className="home-text-action home-add-item-trigger" onClick={() => { setNewItemQuantityError(null); setNewItem({ ...emptyItem }); }}><Plus size={14} /> Adicionar item</button>}
      </div>
    </section>

    {pendingOfficialItem && <div className={`home-confirmation-backdrop${isOfficialDialogClosing ? ' is-closing' : ''}`} onMouseDown={event => {
      if (event.target === event.currentTarget) closeOfficialDialog();
    }}>
      <section
        className={`home-confirmation-dialog${isOfficialDialogClosing ? ' is-closing' : ''}`}
        data-phase={isOfficialDialogClosing ? 'exiting' : 'open'}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="home-official-confirmation-title"
        aria-describedby="home-official-confirmation-copy"
        tabIndex={-1}
        onAnimationEnd={event => {
          if (event.target !== event.currentTarget || !isOfficialDialogClosing) return;
          setPendingOfficialItem(null);
          setIsOfficialDialogClosing(false);
        }}
        onKeyDown={event => {
          if (isOfficialDialogClosing) {
            event.preventDefault();
            return;
          }
          if (event.key !== 'Tab') return;
          const controls = event.currentTarget.querySelectorAll('button:not(:disabled)');
          const first = controls[0];
          const last = controls[controls.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
      >
        <h2 id="home-official-confirmation-title">Incluir item fora da pesquisa?</h2>
        <p id="home-official-confirmation-copy">
          Este item possui um preço em sistema oficial de custos. Em respeito ao art. 23, § 2º da Lei nº 14.133/2021, este deve ser o valor adotado como referência. Por isso, ele foi excluído da cesta ampla de preços. Deseja incluí-lo na cesta ampla mesmo assim?
        </p>
        <div className="home-confirmation-actions">
          <button type="button" className="home-secondary-button" onClick={closeOfficialDialog} disabled={isOfficialDialogClosing} autoFocus>
            Manter fora da cesta
          </button>
          <button type="button" className="home-confirmation-include" onClick={confirmOfficialInclusion} disabled={isOfficialDialogClosing}>
            Incluir na cesta
          </button>
        </div>
      </section>
    </div>}
  </>;
}

function BenchmarkReview({ state, preparation }) {
  const draft = state.draft;
  const [focusEditor, setFocusEditor] = useState(false);
  const [intentDraft, setIntentDraft] = useState('');
  const intent = draft.intencao_inicial || '';
  const beginIntentEdit = () => {
    setIntentDraft(intent);
    setFocusEditor(true);
  };
  const cancelIntentEdit = () => {
    setIntentDraft(intent);
    setFocusEditor(false);
  };
  const saveIntentEdit = () => {
    preparation.updateDraft(next => {
      next.intencao_inicial = intentDraft || null;
      return next;
    });
    setFocusEditor(false);
  };
  const removeIntent = () => {
    preparation.updateDraft(next => {
      next.intencao_inicial = null;
      return next;
    });
    setIntentDraft('');
    setFocusEditor(false);
  };
  return <>
    <section className="home-benchmark-question" aria-labelledby="home-benchmark-question-title">
      <h2 id="home-benchmark-question-title">O que você quer descobrir?</h2>
      {focusEditor ? <div className={intent ? 'home-benchmark-intent' : 'home-optional-intent'}>
        <label className="home-visually-hidden" htmlFor="home-intent-input">{intent ? 'Pergunta ou objetivo' : 'O que você quer descobrir?'}</label>
        <textarea id="home-intent-input" autoFocus rows={3} placeholder="O que você quer descobrir? (opcional)" value={intentDraft} onChange={event => setIntentDraft(event.target.value)} />
        <div className="home-intent-editor-actions">
          <button type="button" className="home-text-action" onClick={saveIntentEdit}>Salvar pergunta ou objetivo</button>
          <button type="button" className="home-text-action" onClick={cancelIntentEdit}>Cancelar</button>
          {intent && <button type="button" className="home-text-action" onClick={removeIntent}>Remover pergunta ou objetivo</button>}
        </div>
      </div> : intent ? <div className="home-benchmark-intent">
        <>
          <p>{intent}</p>
          <button type="button" className="home-text-action" onClick={beginIntentEdit}>Editar pergunta ou objetivo</button>
          <button type="button" className="home-text-action" onClick={removeIntent}>Remover</button>
        </>
      </div> : <div className="home-optional-intent">
        <p>Nenhuma pergunta específica foi identificada. Você pode começar com uma visão geral do objeto e conversar com o Maestro depois.</p>
        <button type="button" className="home-add-question" aria-expanded="false" onClick={beginIntentEdit}><span className="home-add-question-icon"><Plus size={18} /></span><span><strong>Adicionar pergunta ou objetivo (opcional)</strong><small>Se já souber o que quer investigar, escreva aqui. Você também pode começar apenas pelo objeto e conversar com o Maestro depois.</small></span></button>
      </div>}
      <p className="home-question-help">A pergunta pode orientar a investigação e a comparação posterior.</p>
    </section>
  </>;
}

export function HomePage({ preparation = homePreparation }) {
  const state = useSyncExternalStore(preparation.subscribe, preparation.getSnapshot);
  const loadWorkspace = useWorkspaceStore(store => store.loadWorkspace);
  const workspaces = useWorkspaceStore(store => store.workspacesHistory || []);
  const fetchWorkspacesHistory = useWorkspaceStore(store => store.fetchWorkspacesHistory);
  const fetchWorkspaceTrash = useWorkspaceStore(store => store.fetchWorkspaceTrash);
  const workspaceTrash = useWorkspaceStore(store => store.workspaceTrash);
  const trashError = useWorkspaceStore(store => store.workspaceTrashError);
  const loadingTrash = useWorkspaceStore(store => store.isLoadingWorkspaceTrash);
  const moveWorkspaceToTrash = useWorkspaceStore(store => store.moveWorkspaceToTrash);
  const restoreWorkspace = useWorkspaceStore(store => store.restoreWorkspace);
  const currentWorkspace = useWorkspaceStore(store => store.currentWorkspace);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [openingWorkspace, setOpeningWorkspace] = useState(false);
  const [adjustmentOpen, setAdjustmentOpen] = useState(false);
  const [editingCell, setEditingCell] = useState(false);
  const [trashTarget, setTrashTarget] = useState(null);
  const [trashOpen, setTrashOpen] = useState(false);
  const [trashAction, setTrashAction] = useState({ busy: false, error: null, notice: null });
  const trashDialog = useRef(null);
  const trashModal = useRef(null);
  const trashTrigger = useRef(null);
  const trashLinkTrigger = useRef(null);
  const gridCommit = useRef(null);
  const opened = useRef(null);

  useEffect(() => {
    let active = true;
    Promise.resolve(fetchWorkspacesHistory()).finally(() => { if (active) setHistoryLoaded(true); });
    fetchWorkspaceTrash();
    return () => { active = false; };
  }, [fetchWorkspacesHistory, fetchWorkspaceTrash]);

  useEffect(() => {
    if (trashTarget) trashDialog.current?.showModal();
    else if (trashTrigger.current) {
      trashTrigger.current.focus();
      trashTrigger.current = null;
    }
  }, [trashTarget]);

  useEffect(() => {
    if (trashOpen) trashModal.current?.showModal();
    else if (trashLinkTrigger.current) {
      trashLinkTrigger.current.focus();
      trashLinkTrigger.current = null;
    }
  }, [trashOpen]);

  const confirmTrash = async () => {
    if (!trashTarget || trashAction.busy) return;
    setTrashAction({ busy: true, error: null, notice: null });
    try {
      await moveWorkspaceToTrash(trashTarget.id);
      trashTrigger.current = null;
      setTrashTarget(null);
      setTrashAction({ busy: false, error: null, notice: 'Workspace movido para a lixeira.' });
    } catch (error) {
      setTrashAction({ busy: false, error: error.message, notice: null });
    }
  };

  const restoreFromTrash = async id => {
    if (trashAction.busy) return;
    setTrashAction({ busy: true, error: null, notice: null });
    try {
      await restoreWorkspace(id);
      setTrashAction({ busy: false, error: null, notice: 'Workspace restaurado.' });
    } catch (error) {
      setTrashAction({ busy: false, error: error.message, notice: null });
    }
  };

  const openConfirmedWorkspace = useCallback(async () => {
    const id = state.confirmed?.workspace_id;
    if (!id || openingWorkspace) return;
    setOpeningWorkspace(true);
    opened.current = id;
    try {
      await loadWorkspace(id);
      const loaded = useWorkspaceStore.getState().currentWorkspace;
      if (String(loaded?.id) !== String(id)) {
        throw new Error('O Workspace foi criado, mas não foi possível abri-lo agora. Você pode tentar novamente.');
      }
      preparation.reset();
    } catch (error) {
      preparation.setError(error.message);
    } finally {
      setOpeningWorkspace(false);
    }
  }, [loadWorkspace, openingWorkspace, preparation, state.confirmed?.workspace_id]);

  useEffect(() => {
    if (!state.confirmed || opened.current === state.confirmed.workspace_id) return;
    if (String(currentWorkspace?.id) === String(state.confirmed.workspace_id)) return;
    openConfirmedWorkspace();
  }, [state.confirmed, currentWorkspace?.id, openConfirmedWorkspace]);

  const isBusy = state.fileBusy || ['interpreting', 'iterating', 'updating_terms', 'saving', 'creating', 'switching_mode'].includes(state.phase);
  const isReview = Boolean(state.draft && !state.inputDirty && state.draft.modo_operacao === state.mode);
  const hasEntryInput = Boolean(state.text.trim()) || state.files.some(file => file.state !== 'failed');

  return <div className="home-page">
    {state.phase === 'confirmed' ? <section className="home-confirmed-state" aria-labelledby="home-confirmed-title">
      <div className="home-confirmed-icon"><Check size={22} /></div>
      <h1 id="home-confirmed-title">Workspace criado</h1>
      <p>A descoberta no PNCP continuará no Workspace. Sua preparação foi confirmada.</p>
      <StatusMessage state={state} />
      <button className="home-primary-button" type="button" disabled={openingWorkspace} onClick={openConfirmedWorkspace}>
        {openingWorkspace ? <><LoaderCircle size={16} /> Abrindo Workspace…</> : <>Abrir Workspace <ArrowRight size={16} /></>}
      </button>
    </section> : <>
      <StatusMessage state={state} />
      <section className={`home-entry-screen ${isReview ? 'is-review' : ''}`} aria-labelledby="home-entry-title">
        <header className="home-entry-intro">
          <div><h1 id="home-entry-title">{isReview ? state.mode === benchmarkMode ? 'Confirme o objeto do Benchmarking' : 'Confirme a pesquisa de preços' : 'Comece uma nova pesquisa'}</h1>
            <p>{isReview ? 'Revise o que será pesquisado antes de abrir o Workspace.' : 'Descreva sua necessidade ou adicione documentos para começar.'}</p></div>
        </header>
        <div className="home-entry-panel">
          <div className="home-object-heading">
            <label htmlFor="home-text">{isReview ? 'Objeto' : 'Objeto ou necessidade da contratação'}</label>
            {isReview && <button className="home-icon-action home-ai-trigger" type="button" disabled={isBusy || editingCell}
              aria-label="Pedir ajuste à IA" title="Pedir ajuste à IA" aria-expanded={adjustmentOpen}
              aria-controls="home-ai-adjustment" onClick={() => setAdjustmentOpen(!adjustmentOpen)}><WandSparkles size={17} /></button>}
          </div>
          <div className="home-entry-text-control has-item-table">
            <textarea id="home-text" rows={isReview ? 3 : 5} value={isReview ? state.draft.objeto : state.entryObject ?? state.text}
              onChange={event => isReview ? preparation.updateDraft(next => { next.objeto = event.target.value; return next; }) : preparation.update({ text: event.target.value, entryObject: event.target.value })}
              placeholder="Descreva o que precisa pesquisar ou cole aqui o conteúdo relevante…" disabled={isBusy} />
            <ItemTableField state={state} preparation={preparation} isBusy={isBusy || editingCell} />
          </div>
          <ItemTableFeedback state={state} />
          {isReview && adjustmentOpen && <div className="home-ai-adjustment" id="home-ai-adjustment">
            <label htmlFor="home-iteration-message">O que você deseja ajustar?</label>
            <textarea autoFocus id="home-iteration-message" rows={2} value={state.iterationMessage} disabled={isBusy}
              onChange={event => preparation.update({ iterationMessage: event.target.value })} placeholder="Escreva suas instruções para a IA…" />
            <div><button className="home-text-action" type="button" disabled={isBusy} onClick={() => setAdjustmentOpen(false)}>Cancelar</button>
              <button className="home-secondary-button" type="button" disabled={isBusy || !state.iterationMessage.trim()} onClick={async () => {
                await preparation.iterate(state.iterationMessage);
                if (!preparation.getSnapshot().iterationMessage) setAdjustmentOpen(false);
              }}>Aplicar ajuste</button></div>
          </div>}
          <PreparationFiles state={state} preparation={preparation} isBusy={isBusy || editingCell} allowAdd />
          {isReview && <div className="home-review-expansion"><div className="home-review-expansion-content">
            {state.mode === benchmarkMode && <BenchmarkReview state={state} preparation={preparation} />}
            <ReviewGaps gaps={state.draft.lacunas} />
            <ItemsReview key={state.session?.version} state={state} preparation={preparation} disabled={isBusy} onEditingChange={setEditingCell} commitRef={gridCommit} />
            <SearchTerms state={state} preparation={preparation} disabled={isBusy || editingCell} />
          </div></div>}
          <div className="home-entry-actions">
            <fieldset className="home-mode-fieldset" disabled={isBusy || editingCell}>
              <legend>O que você quer fazer?</legend>
              <label><input type="radio" name="home-mode" value={priceMode} checked={state.mode === priceMode} onChange={() => preparation.setMode(priceMode)} /><span>Pesquisa de Preços</span></label>
              <label><input type="radio" name="home-mode" value={benchmarkMode} checked={state.mode === benchmarkMode} onChange={() => preparation.setMode(benchmarkMode)} /><span>Benchmarking</span></label>
            </fieldset>
            {isReview && state.mode === priceMode && <EconomicityControl disabled={isBusy || editingCell} selected={state.scope === 'economicidade_atas'} onChange={() => preparation.setScope(state.scope === 'economicidade_atas' ? 'ampla' : 'economicidade_atas')} />}
            <button className="home-primary-button home-workspace-action" type="button"
              disabled={isBusy || (isReview ? state.files.some(file => file.state !== 'ready') || (state.mode === priceMode && !state.draft.itens.some(item => item.incluir_na_pesquisa)) : !hasEntryInput || !state.mode)}
              onClick={async () => {
                if (isReview) {
                  if (!editingCell || (await gridCommit.current?.commit()) !== false) await preparation.confirm();
                } else if (state.session && state.draft && !state.inputDirty) preparation.update({ phase: 'review' });
                else await preparation.interpret();
              }}>
              {state.phase === 'creating' || state.phase === 'saving' ? <><LoaderCircle size={16} /> Confirmando…</>
                : state.phase === 'interpreting' ? <><LoaderCircle size={16} /> Interpretando…</>
                  : isReview ? state.mode === benchmarkMode ? 'Confirmar e abrir Workspace' : state.scope === 'economicidade_atas' ? 'Confirmar e avaliar ata' : 'Confirmar pesquisa ampla'
                    : state.hasInterpreted ? 'Atualizar pesquisa'
                      : state.interpretationAttempted ? 'Tentar interpretar novamente' : <>Criar Workspace <ArrowRight size={16} /></>}
            </button>
          </div>
          {!isBusy && state.files.some(file => file.state === 'queued') && <p className="home-attachment-next-step" role="status">
            {state.interpretationAttempted ? 'Atualize a pesquisa para considerar os novos documentos.' : `${state.mode ? 'Clique' : 'Escolha o tipo de pesquisa e clique'} em “Criar Workspace” para enviar e interpretar os arquivos.`}
          </p>}
          {['interpreting', 'iterating'].includes(state.phase) && <Activity label={state.phase === 'iterating' ? 'Aplicando suas instruções…' : 'Interpretando sua entrada…'} />}
        </div>
      </section>
      <section className="home-recent" aria-labelledby="home-recent-title">
        <div className="home-recent-heading"><h2 id="home-recent-title"><Folder size={16} aria-hidden="true" /> Workspaces recentes</h2><span>Retome um trabalho anterior</span></div>
        {!historyLoaded ? <div className="home-recent-empty" role="status">Carregando seus Workspaces…</div>
          : workspaces.length === 0 ? <div className="home-recent-empty">Seus Workspaces aparecerão aqui depois da primeira pesquisa.</div>
            : <div className="home-recent-grid">{workspaces.map(workspace => {
              const title = workspace.display_title || workspace.titulo_workspace || workspace.descricao_necessidade || 'Workspace';
              const total = Number(workspace.total_candidates);
              const mode = workspace.modo_operacao === benchmarkMode ? 'BENCHMARKING' : 'PESQUISA DE PREÇOS';
              return <div className="home-workspace-card" key={workspace.id}><button className="home-recent-card" type="button" onClick={() => loadWorkspace(workspace.id)} aria-label={`Abrir Workspace: ${title}`}>
                <span className="home-workspace-meta"><strong>{Number.isFinite(total) ? `${total} contratações` : 'Workspace'}</strong><span>{mode}</span></span>
                <span className="home-workspace-title">{title}</span>
                <span className="home-workspace-footer"><span>{formatDate(workspace.created_at) || 'Data indisponível'}</span><span>Abrir <ArrowRight size={14} /></span></span>
              </button><button className="home-card-trash-btn" type="button" disabled={trashAction.busy}
                aria-label={`Mover para a lixeira: ${title}`} aria-haspopup="dialog" onClick={event => {
                  event.stopPropagation();
                  trashTrigger.current = event.currentTarget;
                  setTrashAction({ busy: false, error: null, notice: null });
                  setTrashTarget({ id: workspace.id, title });
                }}><Trash2 size={13} aria-hidden="true" /></button></div>;
            })}</div>}
        <div className="home-trash-footer">
          {trashAction.notice && !trashOpen && <span role="status">{trashAction.notice}</span>}
          {trashAction.error && !trashTarget && !trashOpen && <span role="alert">{trashAction.error}</span>}
          <button type="button" className="home-trash-trigger" aria-haspopup="dialog" onClick={event => {
            trashLinkTrigger.current = event.currentTarget;
            setTrashAction({ busy: false, error: null, notice: null });
            setTrashOpen(true);
          }}><Trash2 size={12} aria-hidden="true" /> Lixeira{workspaceTrash.length > 0 && <span>({workspaceTrash.length})</span>}</button>
        </div>
      </section>
      {trashOpen && <dialog ref={trashModal} className="home-trash-modal" aria-labelledby="home-trash-modal-title"
        aria-describedby="home-trash-modal-description" onCancel={event => {
          event.preventDefault();
          if (!trashAction.busy) setTrashOpen(false);
        }}>
        <div className="home-trash-modal-heading">
          <div>
            <h2 id="home-trash-modal-title">Lixeira</h2>
            <p id="home-trash-modal-description">Itens disponíveis para restauração por até 30 dias</p>
          </div>
          <button type="button" className="home-trash-modal-close" disabled={trashAction.busy}
            onClick={() => setTrashOpen(false)}>Fechar</button>
        </div>
        {loadingTrash ? <p className="home-recent-empty" role="status">Carregando lixeira…</p>
          : trashError ? <div role="alert">{trashError} <button type="button" className="home-text-action" onClick={fetchWorkspaceTrash}>Tentar novamente</button></div>
            : workspaceTrash.length === 0 ? <p className="home-trash-modal-empty">A lixeira está vazia.</p>
              : <div className="home-trash-modal-list">{workspaceTrash.map(workspace => {
                const title = workspace.display_title || workspace.descricao_necessidade || 'Workspace';
                return <div className="home-trash-modal-row" key={workspace.id}>
                  <div><strong>{title}</strong><span>Exclusão definitiva em {formatDate(workspace.expires_at) || 'data indisponível'}</span></div>
                  <button type="button" className="home-trash-restore" disabled={trashAction.busy}
                    aria-label={`Restaurar Workspace: ${title}`} onClick={() => restoreFromTrash(workspace.id)}>Restaurar</button>
                </div>;
              })}</div>}
        {trashAction.notice && <p className="home-trash-modal-notice" role="status">{trashAction.notice}</p>}
        {trashAction.error && <p className="home-trash-modal-error" role="alert">{trashAction.error}</p>}
      </dialog>}
      {trashTarget && <dialog ref={trashDialog} className="home-trash-dialog" aria-labelledby="home-trash-dialog-title"
        aria-describedby="home-trash-dialog-description" onCancel={event => {
          event.preventDefault();
          if (!trashAction.busy) { setTrashTarget(null); setTrashAction({ busy: false, error: null, notice: null }); }
        }}>
        <h2 id="home-trash-dialog-title">Mover para a lixeira?</h2>
        <p id="home-trash-dialog-description">“{trashTarget.title}” ficará na lixeira por até 30 dias. Você poderá restaurá-lo nesse período.</p>
        {trashAction.error && <p role="alert">{trashAction.error}</p>}
        <div className="home-trash-dialog-actions">
          <button type="button" autoFocus disabled={trashAction.busy} onClick={() => { setTrashTarget(null); setTrashAction({ busy: false, error: null, notice: null }); }}>Cancelar</button>
          <button type="button" disabled={trashAction.busy} onClick={confirmTrash}>{trashAction.busy ? 'Movendo…' : 'Confirmar movimento'}</button>
        </div>
      </dialog>}
    </>}
  </div>;
}
