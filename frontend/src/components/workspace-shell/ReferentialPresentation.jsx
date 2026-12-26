import React, { useId, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown, ChevronLeft, ChevronRight, Eye, EyeOff, FileSpreadsheet, FileText } from 'lucide-react';
import { IconButton } from '@mui/material';
import { DataGrid, GridFooterContainer, gridPaginationModelSelector, gridPaginationRowCountSelector, useGridApiContext, useGridSelector } from '@mui/x-data-grid';
import { ptBR } from '@mui/x-data-grid/locales';

const itemId = row => row.item_key;
const autoRowHeight = () => 'auto';

export function InactiveItemsToggle({ shown, onToggle, buttonRef }) {
  const label = shown ? 'Ocultar itens desativados' : 'Mostrar itens desativados';
  const Icon = shown ? EyeOff : Eye;
  return <IconButton ref={buttonRef} type="button" size="small" className="workspace-reference-icon"
    aria-label={label} title={label} aria-pressed={shown} onClick={onToggle}>
    <Icon size={16} aria-hidden="true" />
  </IconButton>;
}

export function ReferentialTitle({ target, children }) {
  return target ? createPortal(children, target) : null;
}

export function ReferentialFileChip({ name, href, children, onRemove, disabled }) {
  const icon = /\.(xlsx?|csv|ods)$/i.test(name)
    ? <FileSpreadsheet size={14} color="#166534" aria-hidden="true" />
    : <FileText size={14} color={/\.pdf$/i.test(name) ? '#b91c1c' : undefined} aria-hidden="true" />;
  const content = <>{icon}<span className="workspace-reference-file-name">{children ?? name}</span></>;
  return href ? <a className="workspace-reference-file-chip" href={href} download>{content}</a>
    : <span className="workspace-reference-file-chip">{content}{onRemove && <button type="button" className="workspace-reference-file-remove" aria-label={`Retirar ${name} do referencial`} disabled={disabled} onClick={onRemove}>×</button>}</span>;
}

export function ReferentialItemsSection({ title, actions, children, focusOnOpen = false, forceOpen = false }) {
  const [open, setOpen] = useState(true);
  const id = useId();
  const expanded = forceOpen || open;
  return <section className="workspace-reference-section workspace-reference-items-section" aria-label="Seção de itens do referencial">
    <div className="workspace-reference-section-toolbar">
      <h3><button type="button" className="workspace-reference-section-trigger" aria-expanded={expanded} aria-controls={id} autoFocus={focusOnOpen} disabled={forceOpen} onClick={() => setOpen(value => !value)}>{title}<ChevronDown size={16} className="workspace-reference-chevron" aria-hidden="true" /></button></h3>
      {actions && <div className="workspace-reference-toolbar-actions">{actions}</div>}
    </div>
    <div id={id} className="workspace-reference-section-body" hidden={!expanded}>{children}</div>
  </section>;
}

function ReferentialGridFooter() {
  const apiRef = useGridApiContext();
  const { page, pageSize } = useGridSelector(apiRef, gridPaginationModelSelector);
  const count = useGridSelector(apiRef, gridPaginationRowCountSelector);
  const first = count ? page * pageSize + 1 : 0;
  const last = Math.min((page + 1) * pageSize, count);
  return <GridFooterContainer className="workspace-reference-grid-footer">
    <span className="workspace-reference-grid-range">{first}–{last} de {count}
      {count > pageSize && <>
        <button type="button" aria-label="Página anterior do referencial" disabled={page === 0} onClick={() => apiRef.current.setPage(page - 1)}><ChevronLeft size={14} aria-hidden="true" /></button>
        <button type="button" aria-label="Próxima página do referencial" disabled={last >= count} onClick={() => apiRef.current.setPage(page + 1)}><ChevronRight size={14} aria-hidden="true" /></button>
      </>}
    </span>
  </GridFooterContainer>;
}

// Keep the visual density, pagination and grid interactions identical in all states.
export function ReferentialDataGrid({ rows, columns, editing = false, editableLabel = false, hiddenItems = false }) {
  const noRowsLabel = hiddenItems ? 'Nenhum item ativo. Mostre os itens desativados.'
    : editing ? 'Nenhum item. Adicione os itens do referencial.' : 'Nenhum item.';
  return <DataGrid aria-label={editableLabel ? 'Itens editáveis do referencial' : 'Itens do referencial'}
    className={`workspace-reference-grid${editing ? ' workspace-reference-grid-is-editing' : ''}`}
    localeText={{ ...ptBR.components.MuiDataGrid.defaultProps.localeText, noRowsLabel }}
    rows={rows} columns={columns} getRowId={itemId} getRowHeight={autoRowHeight} autoHeight
    disableColumnMenu disableColumnSorting disableColumnFilter disableColumnResize disableRowSelectionOnClick rowSelection={false}
    showCellVerticalBorder showColumnVerticalBorder columnHeaderHeight={36}
    pageSizeOptions={[25]} initialState={{ pagination: { paginationModel: { pageSize: 25 } } }} slots={{ footer: ReferentialGridFooter }} />;
}
