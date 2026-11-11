import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  ArrowRight, Check, ChevronDown, CircleHelp, FileSpreadsheet, FileText, Folder, LoaderCircle, Plus, Trash2,
} from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { homePreparation } from '../services/homePreparation';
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

function EconomicityControl({ selected, onChange }) {
  return <div className={`home-economicity ${selected ? 'is-selected' : ''}`}>
    <div className="home-economicity-folder" aria-hidden="true">
      <span className="home-folder-tab" />
      <span className="home-folder-back" />
      <span className="home-folder-sheet home-folder-sheet-one" />
      <span className="home-folder-sheet home-folder-sheet-two" />
      <span className="home-folder-front" />
    </div>
    <div className="home-economicity-copy">
      <strong>Economicidade de ata</strong>
      <span>Pesquisar somente atas similares</span>
    </div>
    <button type="button" className="home-economicity-action" aria-pressed={selected} onClick={onChange}>
      {selected ? <><Check size={15} aria-hidden="true" /> Selecionada</> : 'Avaliar economicidade'}
    </button>
  </div>;
}

function ReviewIntro({ object, onEdit, editing, onObjectChange, children }) {
  return <>
    <section className="home-reference" aria-label="Referência da pesquisa">
      <div className="home-reference-content">
        <span>Objeto</span>
        {editing
          ? <textarea aria-label="Objeto" value={object} onChange={event => onObjectChange(event.target.value)} rows={3} />
          : <p>{object || 'Objeto não informado'}</p>}
      </div>
      <button type="button" className="home-text-action" onClick={onEdit}>
        {editing ? 'Concluir edição' : 'Editar'}
      </button>
    </section>
    {children}
  </>;
}

function SearchTerms({ terms, onChange, onAdd, onRemove, termsReviewed, onReview }) {
  return <details className="home-search-terms">
    <summary><span>Termos de busca</span><ChevronDown size={15} aria-hidden="true" /></summary>
    <div className="home-search-terms-body">
      <p>Termos derivados do objeto. Você pode ajustá-los antes de confirmar.</p>
      <div className="home-terms-list">
        {terms.map((term, index) => <div className="home-term-row" key={`term-${index}`}>
          <label>
            <span>Termo {index + 1}</span>
            <input value={term} onChange={event => onChange(index, event.target.value)} />
          </label>
          {terms.length > 1 && <button type="button" className="home-icon-action" aria-label={`Remover termo ${index + 1}`} onClick={() => onRemove(index)}><Trash2 size={15} /></button>}
        </div>)}
      </div>
      {terms.length < 4 && <button type="button" className="home-text-action" onClick={onAdd}><Plus size={14} /> Adicionar termo</button>}
      <label className="home-terms-reviewed">
        <input type="checkbox" checked={termsReviewed} onChange={event => onReview(event.target.checked)} />
        <span>Revisei os termos para este objeto</span>
      </label>
    </div>
  </details>;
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
    {state.tableRequired && !state.tableError && <p id="home-item-table-required" className="home-item-table-required" role="status">Foram identificados mais de 15 itens. Importe a tabela para continuar.</p>}
    {state.tableError && <div id="home-item-table-error" role="alert" className="home-field-error">
      <p>{state.tableError}</p>
      {table?.state === 'ready' && <p>A tabela anterior foi mantida.</p>}
      <ul>{(state.tableFieldErrors || []).map((error, index) =>
        <li key={index}>{error.field}: {error.message}</li>)}</ul>
    </div>}
  </div>;
}

function PriceReview({ state, preparation, setObjectEditing }) {
  const [newItem, setNewItem] = useState(null);
  const [newItemQuantityError, setNewItemQuantityError] = useState(null);
  const [editingCell, setEditingCell] = useState(null);
  const [editingItemQuantityError, setEditingItemQuantityError] = useState(null);
  const [pendingOfficialItem, setPendingOfficialItem] = useState(null);
  const [isOfficialDialogClosing, setIsOfficialDialogClosing] = useState(false);
  const officialTriggerRef = useRef(null);
  const draft = state.draft;
  const items = draft.itens || [];
  const updateItem = (index, patch) => preparation.updateDraft(next => {
    next.itens[index] = { ...next.itens[index], ...patch };
    return next;
  });
  const beginCellEdit = (item, field) => {
    setEditingItemQuantityError(null);
    setEditingCell({
      itemKey: item.item_key,
      field,
      value: field === 'quantidade'
        ? (item.quantidade == null ? '' : String(item.quantidade))
        : (item[field] || ''),
    });
  };
  const parseQuantity = rawValue => {
    const quantityText = rawValue.trim();
    if (!quantityText) return { value: null, error: null };
    if (!/^\d+(?:[,.]\d+)?$/.test(quantityText)) {
      return { value: null, error: 'Informe uma quantidade válida maior que zero.' };
    }
    const value = Number(quantityText.replace(',', '.'));
    if (!Number.isFinite(value) || value <= 0) {
      return { value: null, error: 'Informe uma quantidade válida maior que zero.' };
    }
    return { value, error: null };
  };
  const saveCellEdit = () => {
    if (!editingCell) return true;
    const itemIndex = items.findIndex(item => item.item_key === editingCell.itemKey);
    if (itemIndex < 0) {
      setEditingCell(null);
      return true;
    }
    if (editingCell.field === 'quantidade') {
      const quantityResult = parseQuantity(editingCell.value);
      if (quantityResult.error) {
        setEditingItemQuantityError(quantityResult.error);
        return false;
      }
      updateItem(itemIndex, { quantidade: quantityResult.value });
    } else {
      updateItem(itemIndex, { [editingCell.field]: editingCell.value });
    }
    setEditingItemQuantityError(null);
    setEditingCell(null);
    return true;
  };
  useEffect(() => {
    setEditingCell(null);
  }, [state.session?.version]);
  const addItem = event => {
    event.preventDefault();
    const description = newItem.descricao.trim();
    if (!description || !newItem.unidade.trim()) return;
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
    <ReviewIntro
      object={draft.objeto}
      editing={state.objectEditing}
      onEdit={() => setObjectEditing(!state.objectEditing)}
      onObjectChange={value => preparation.updateDraft(next => { next.objeto = value; return next; }, { termsReviewed: false })}
    />
    <ReviewGaps gaps={draft.lacunas} />
    <section className="home-items-section" aria-labelledby="home-price-items-title">
      <div className="home-section-heading"><h2 id="home-price-items-title">Itens da pesquisa</h2><span>{items.filter(item => item.incluir_na_pesquisa).length} incluído(s)</span></div>
      <div className="home-price-table-scroll">
        <table className="home-price-table">
          <thead><tr><th scope="col">Item</th><th scope="col">Descrição</th><th scope="col">Unidade</th><th scope="col">Quantidade</th><th scope="col">Pesquisar no PNCP</th><th scope="col" aria-label="Ações">Ações</th></tr></thead>
          <tbody>
            {items.map((item, index) => {
              const excluded = !item.incluir_na_pesquisa;
              const official = item.base_oficial;
              return <tr key={item.item_key} className={excluded ? 'is-excluded' : ''}>
                <td className="home-item-number">{item.numero}</td>
                <td className="home-editable-cell">
                  {editingCell?.itemKey === item.item_key && editingCell.field === 'descricao' ? <>
                    <label className="home-visually-hidden" htmlFor={`home-item-description-${item.item_key}`}>Descrição do item {item.numero}</label>
                    <textarea autoFocus id={`home-item-description-${item.item_key}`} className="home-table-input home-item-description" rows={2} value={editingCell.value}
                      onChange={event => setEditingCell({ ...editingCell, value: event.target.value })}
                      onBlur={() => saveCellEdit()}
                      onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setEditingCell(null); } }} />
                  </> : <button type="button" className="home-cell-display home-description-display" aria-label={`Editar descrição do item ${item.numero}`} onClick={() => beginCellEdit(item, 'descricao')}>{item.descricao}</button>}
                  {official && <small className="home-official-code">{official.sistema} {official.codigo}</small>}
                </td>
                <td className="home-editable-cell">{editingCell?.itemKey === item.item_key && editingCell.field === 'unidade' ? <><label className="home-visually-hidden" htmlFor={`home-item-unit-${item.item_key}`}>Unidade do item {item.numero}</label><input autoFocus id={`home-item-unit-${item.item_key}`} className="home-table-input" value={editingCell.value} onChange={event => setEditingCell({ ...editingCell, value: event.target.value })} onBlur={() => saveCellEdit()} onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur(); } else if (event.key === 'Escape') { event.preventDefault(); setEditingCell(null); } }} placeholder="Unidade" /></> : <button type="button" className="home-cell-display" aria-label={`Editar unidade do item ${item.numero}`} onClick={() => beginCellEdit(item, 'unidade')}>{item.unidade || '—'}</button>}</td>
                <td className="home-editable-cell">{editingCell?.itemKey === item.item_key && editingCell.field === 'quantidade' ? <><label className="home-visually-hidden" htmlFor={`home-item-quantity-${item.item_key}`}>Quantidade do item {item.numero}</label><input autoFocus id={`home-item-quantity-${item.item_key}`} className="home-table-input home-quantity-input" inputMode="decimal" value={editingCell.value} aria-invalid={editingItemQuantityError ? 'true' : undefined} aria-describedby={editingItemQuantityError ? `home-item-quantity-error-${item.item_key}` : undefined} onChange={event => { setEditingCell({ ...editingCell, value: event.target.value }); setEditingItemQuantityError(null); }} onBlur={() => saveCellEdit()} onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur(); } else if (event.key === 'Escape') { event.preventDefault(); setEditingItemQuantityError(null); setEditingCell(null); } }} placeholder="Não informada" />{editingItemQuantityError && <span id={`home-item-quantity-error-${item.item_key}`} role="alert" className="home-field-error">{editingItemQuantityError}</span>}</> : <button type="button" className="home-cell-display" aria-label={`Editar quantidade do item ${item.numero}`} onClick={() => beginCellEdit(item, 'quantidade')}>{item.quantidade ?? 'Não informada'}</button>}</td>
                <td className="home-item-search-toggle">
                  <label className="home-search-toggle-label">
                    <input type="checkbox" checked={!excluded} onChange={() => {
                      if (excluded && official) requestOfficialInclusion(item);
                      else updateItem(index, { incluir_na_pesquisa: excluded, confirmacao_excepcional: excluded ? item.confirmacao_excepcional : false });
                    }} />
                    <span>{item.confirmacao_excepcional && !excluded ? 'Incluído excepcionalmente' : 'Pesquisar no PNCP'}</span>
                  </label>
                </td>
                <td className="home-item-actions">
                  <button type="button" className="home-icon-action" aria-label={`Remover item ${item.numero}`} onClick={() => preparation.updateDraft(next => { next.itens.splice(index, 1); return next; })}><Trash2 size={15} /></button>
                </td>
              </tr>;
            })}
            {items.length === 0 && <tr><td colSpan="6" className="home-empty-items">Nenhum item foi identificado. Adicione os itens que deseja pesquisar.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="home-add-item-area">
        {newItem ? <form className="home-add-item-form" onSubmit={addItem}>
          <label>Descrição<input autoFocus value={newItem.descricao} onChange={event => setNewItem({ ...newItem, descricao: event.target.value })} required /></label>
          <label>Unidade<input value={newItem.unidade} onChange={event => setNewItem({ ...newItem, unidade: event.target.value })} required /></label>
          <label>Quantidade (opcional)<input inputMode="decimal" value={newItem.quantidade} aria-invalid={newItemQuantityError ? 'true' : undefined} aria-describedby={newItemQuantityError ? 'home-new-item-quantity-error' : undefined} onChange={event => { setNewItem({ ...newItem, quantidade: event.target.value }); setNewItemQuantityError(null); }} /></label>
          {newItemQuantityError && <p id="home-new-item-quantity-error" role="alert" className="home-field-error">{newItemQuantityError}</p>}
          <div className="home-add-item-actions"><button className="home-secondary-button" type="button" onClick={() => { setNewItemQuantityError(null); setNewItem(null); }}>Cancelar</button><button className="home-primary-button" type="submit" disabled={!newItem.descricao.trim() || !newItem.unidade.trim()}>Adicionar à tabela</button></div>
        </form> : <button type="button" className="home-text-action home-add-item-trigger" onClick={() => { setNewItemQuantityError(null); setNewItem({ ...emptyItem }); }}><Plus size={14} /> Adicionar item</button>}
      </div>
    </section>

    <SearchTerms
      terms={draft.termos_busca || []}
      onChange={(index, value) => preparation.updateDraft(next => { next.termos_busca[index] = value; return next; })}
      onAdd={() => preparation.updateDraft(next => { next.termos_busca.push(''); return next; })}
      onRemove={index => preparation.updateDraft(next => { next.termos_busca.splice(index, 1); return next; })}
      termsReviewed={state.termsReviewed}
      onReview={value => preparation.setTermsReviewed(value)}
    />
    <div className="home-review-footer">
      <button type="button" className="home-secondary-button" onClick={() => preparation.update({ phase: 'entry' })}>Editar entrada</button>
      <EconomicityControl selected={state.scope === 'economicidade_atas'} onChange={() => preparation.setScope(state.scope === 'economicidade_atas' ? 'ampla' : 'economicidade_atas')} />
      <div className="home-confirm-block">
        <span>{state.scope === 'economicidade_atas' ? 'A busca inicial considerará somente atas similares.' : 'A busca ampla considera Editais e Atas.'}</span>
        <button className="home-primary-button" type="button" disabled={state.phase === 'creating' || state.phase === 'saving' || state.fileBusy || state.files.some(file => file.state !== 'ready') || items.filter(item => item.incluir_na_pesquisa).length === 0} onClick={() => preparation.confirm()}>
          {state.phase === 'creating' || state.phase === 'saving' ? <><LoaderCircle size={16} /> Confirmando…</> : state.scope === 'economicidade_atas' ? 'Confirmar e avaliar ata' : 'Confirmar pesquisa ampla'}
        </button>
      </div>
    </div>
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

function BenchmarkReview({ state, preparation, setObjectEditing }) {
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
    <ReviewIntro
      object={draft.objeto}
      editing={state.objectEditing}
      onEdit={() => setObjectEditing(!state.objectEditing)}
      onObjectChange={value => preparation.updateDraft(next => { next.objeto = value; return next; }, { termsReviewed: false })}
    />
    <ReviewGaps gaps={draft.lacunas} />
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
      <p className="home-question-help">A pergunta orientará a busca no PNCP e a comparação posterior.</p>
    </section>
    <SearchTerms
      terms={draft.termos_busca || []}
      onChange={(index, value) => preparation.updateDraft(next => { next.termos_busca[index] = value; return next; })}
      onAdd={() => preparation.updateDraft(next => { next.termos_busca.push(''); return next; })}
      onRemove={index => preparation.updateDraft(next => { next.termos_busca.splice(index, 1); return next; })}
      termsReviewed={state.termsReviewed}
      onReview={value => preparation.setTermsReviewed(value)}
    />
    <div className="home-review-footer benchmark-footer">
      <button type="button" className="home-secondary-button" onClick={() => preparation.update({ phase: 'entry' })}>Editar entrada</button>
      <div className="home-confirm-block"><span>A confirmação inicia a descoberta PNCP, não uma análise profunda.</span>
        <button className="home-primary-button" type="button" disabled={state.phase === 'creating' || state.phase === 'saving' || state.fileBusy || state.files.some(file => file.state !== 'ready')} onClick={() => preparation.confirm()}>{state.phase === 'creating' || state.phase === 'saving' ? <><LoaderCircle size={16} /> Confirmando…</> : 'Confirmar e abrir Workspace'}</button>
      </div>
    </div>
  </>;
}

export function HomePage({ preparation = homePreparation }) {
  const state = useSyncExternalStore(preparation.subscribe, preparation.getSnapshot);
  const loadWorkspace = useWorkspaceStore(store => store.loadWorkspace);
  const workspaces = useWorkspaceStore(store => store.workspacesHistory || []);
  const fetchWorkspacesHistory = useWorkspaceStore(store => store.fetchWorkspacesHistory);
  const currentWorkspace = useWorkspaceStore(store => store.currentWorkspace);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [openingWorkspace, setOpeningWorkspace] = useState(false);
  const [objectEditing, setObjectEditing] = useState(false);
  const opened = useRef(null);

  useEffect(() => {
    let active = true;
    Promise.resolve(fetchWorkspacesHistory()).finally(() => { if (active) setHistoryLoaded(true); });
    return () => { active = false; };
  }, [fetchWorkspacesHistory]);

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

  const isBusy = state.fileBusy || ['interpreting', 'iterating', 'saving', 'creating'].includes(state.phase);
  const isReview = state.phase === 'review' || state.phase === 'iterating' || state.phase === 'saving' || state.phase === 'creating';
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
      {isReview && state.draft ? <section className="home-review-screen">
        {state.phase === 'iterating' && <Activity label="Reinterpretando sua entrada…" />}
        <header className="home-review-intro">
          <div>
            <h1>{state.mode === benchmarkMode ? 'Confirme o objeto do Benchmarking' : 'Confirme a pesquisa de preços'}</h1>
            <p>{state.mode === benchmarkMode ? 'Revise o que será pesquisado antes de abrir o Workspace.' : 'Revise os itens, unidades e quantidades antes de abrir o Workspace.'}</p>
          </div>
        </header>
        <div className="home-review-panel">
          <div className="home-review-body">
            <PreparationFiles state={state} preparation={preparation} isBusy={isBusy} />
            {state.mode === benchmarkMode
              ? <BenchmarkReview state={{ ...state, objectEditing }} preparation={preparation} setObjectEditing={setObjectEditing} />
              : <PriceReview state={{ ...state, objectEditing }} preparation={preparation} setObjectEditing={setObjectEditing} />}
            {state.dirty && <div className="home-unsaved-note" role="status">
              <span>Suas alterações serão validadas antes da confirmação. Se alterou o objeto, reinterprete as alterações ou revise os termos de busca.</span>
              <button type="button" className="home-text-action" disabled={isBusy} onClick={() => preparation.iterate(
                state.iterationMessage.trim() || 'Reinterprete a proposta editada e atualize os termos de busca conforme o objeto.',
              )}>Reinterpretar alterações</button>
            </div>}
            <div className="home-iteration">
              <label htmlFor="home-iteration-message">Pedir um ajuste à preparação (opcional)</label>
              <div className="home-iteration-controls">
                <textarea id="home-iteration-message" rows={2} value={state.iterationMessage} onChange={event => preparation.update({ iterationMessage: event.target.value })} placeholder="Explique o que deseja corrigir ou esclarecer…" disabled={isBusy} />
                <button type="button" className="home-secondary-button" disabled={!state.iterationMessage.trim() || isBusy} onClick={() => preparation.iterate(state.iterationMessage)}>
                  {state.phase === 'iterating' ? <><LoaderCircle size={15} /> Reinterpretando…</> : 'Pedir ajuste'}
                </button>
              </div>
            </div>
          </div>
        </div>
      </section> : <section className="home-entry-screen" aria-labelledby="home-entry-title">
        <header className="home-entry-intro">
          <h1 id="home-entry-title">Comece uma nova pesquisa</h1>
          <p>Descreva sua necessidade ou adicione documentos para começar.</p>
        </header>
        <div className="home-entry-panel">
          <label htmlFor="home-text">Objeto ou necessidade da contratação</label>
          <div className={`home-entry-text-control ${state.mode !== benchmarkMode ? 'has-item-table' : ''}`}>
            <textarea id="home-text" rows={5} value={state.text} onChange={event => preparation.update({ text: event.target.value })} placeholder="Descreva o que precisa pesquisar ou cole aqui o conteúdo relevante…" disabled={isBusy} />
            {state.mode !== benchmarkMode && <ItemTableField state={state} preparation={preparation} isBusy={isBusy} />}
          </div>
          {state.mode !== benchmarkMode && <ItemTableFeedback state={state} />}
          <PreparationFiles state={state} preparation={preparation} isBusy={isBusy} allowAdd />
          <div className="home-entry-actions">
            <fieldset className="home-mode-fieldset" disabled={isBusy}>
              <legend>O que você quer fazer?</legend>
              <label><input type="radio" name="home-mode" value={priceMode} checked={state.mode === priceMode} onChange={() => preparation.update({ mode: priceMode })} /><span>Pesquisa de Preços</span></label>
              <label><input type="radio" name="home-mode" value={benchmarkMode} checked={state.mode === benchmarkMode} onChange={() => preparation.update({ mode: benchmarkMode })} /><span>Benchmarking</span></label>
            </fieldset>
            <button className="home-primary-button" type="button" disabled={!hasEntryInput || !state.mode || isBusy} onClick={() => state.session && state.draft && !state.inputDirty ? preparation.update({ phase: 'review' }) : preparation.interpret()}>
              {state.phase === 'interpreting' ? <><LoaderCircle size={16} /> Interpretando…</> : state.draft ? !state.inputDirty ? 'Voltar à revisão' : 'Reinterpretar entrada' : state.interpretationAttempted ? 'Tentar interpretar novamente' : <>Criar Workspace <ArrowRight size={16} /></>}
            </button>
          </div>
          {!isBusy && state.files.some(file => file.state === 'queued') && (
            <p className="home-attachment-next-step" role="status">
              {`${state.mode ? 'Clique' : 'Escolha o tipo de pesquisa e clique'} em “${state.interpretationAttempted ? 'Tentar interpretar novamente' : 'Criar Workspace'}” para enviar e interpretar os arquivos.`}
            </p>
          )}
          {state.phase === 'interpreting' && <Activity label="Interpretando sua entrada…" />}
        </div>
      </section>}
      {!isReview && <section className="home-recent" aria-labelledby="home-recent-title">
        <div className="home-recent-heading"><h2 id="home-recent-title"><Folder size={16} aria-hidden="true" /> Workspaces recentes</h2><span>Retome um trabalho anterior</span></div>
        {!historyLoaded ? <div className="home-recent-empty" role="status">Carregando seus Workspaces…</div>
          : workspaces.length === 0 ? <div className="home-recent-empty">Seus Workspaces aparecerão aqui depois da primeira pesquisa.</div>
            : <div className="home-recent-grid">{workspaces.map(workspace => {
              const title = workspace.display_title || workspace.titulo_workspace || workspace.descricao_necessidade || 'Workspace';
              const total = Number(workspace.total_candidates);
              const mode = workspace.modo_operacao === benchmarkMode ? 'BENCHMARKING' : 'PESQUISA DE PREÇOS';
              return <button className="home-recent-card" type="button" key={workspace.id} onClick={() => loadWorkspace(workspace.id)} aria-label={`Abrir Workspace: ${title}`}>
                <span className="home-workspace-meta"><strong>{Number.isFinite(total) ? `${total} contratações` : 'Workspace'}</strong><span>{mode}</span></span>
                <span className="home-workspace-title">{title}</span>
                <span className="home-workspace-footer"><span>{formatDate(workspace.created_at) || 'Data indisponível'}</span><span>Abrir <ArrowRight size={14} /></span></span>
              </button>;
            })}</div>}
      </section>}
    </>}
  </div>;
}
