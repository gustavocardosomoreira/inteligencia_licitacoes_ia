import React, { useMemo } from 'react';
import { Button, IconButton } from '@mui/material';
import { ArrowUp, ArrowDown, Trash2 } from 'lucide-react';
import { DataGrid } from '@mui/x-data-grid';
import { ptBR } from '@mui/x-data-grid/locales';
import { ItemDescriptionDiff, ItemDiff } from './ReferentialDiffView.jsx';
import { itemText } from './referentialDiff.js';
import { completeDescription } from '../../store/referentialEditItems';
import { useReferentialEditStore } from '../../store/referentialEditStore';

const itemId = row => row.item_key;
const autoRowHeight = () => 'auto';
const stopCellKey = event => {
  if (event.key !== 'Tab' && event.key !== 'Escape') event.stopPropagation();
  if (event.key === 'Enter' && event.target.tagName !== 'TEXTAREA') event.preventDefault();
};

export function ReferentialItemsEditor({ workspaceId, rows, baseRows, disabled, comparison }) {
  const setItemField = useReferentialEditStore(state => state.setItemField);
  const addItem = useReferentialEditStore(state => state.addItem);
  const removeItem = useReferentialEditStore(state => state.removeItem);
  const moveItem = useReferentialEditStore(state => state.moveItem);
  const comparing = Boolean(comparison);
  const baseById = useMemo(() => new Map((baseRows || []).map(row => [row.item_key, row])), [baseRows]);
  const columns = useMemo(() => {
    const input = (field, label, row, tabIndex, value, multiline = false) => {
      const prior = baseById.get(row.item_key);
      const changed = !prior || itemText(prior, field) !== itemText(row, field);
      const props = { className: changed ? 'referential-edit-changed' : undefined, 'aria-label': `${label} do item ${row.numero}`, value, tabIndex, disabled,
        onChange: event => setItemField(workspaceId, row.item_key, field, event.target.value), onKeyDown: stopCellKey };
      return multiline ? <textarea {...props} rows={3} /> : <input {...props} inputMode={field === 'quantidade' ? 'decimal' : undefined} />;
    };
    if (comparing) return [
      { field: 'numero', headerName: '#', width: 74, renderCell: ({ row }) => <ItemDiff row={row} field="numero" /> },
      { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 160, renderCell: ({ row }) => <ItemDescriptionDiff row={row} /> },
      { field: 'unidade', headerName: 'Unid.', width: 80, renderCell: ({ row }) => <ItemDiff row={row} field="unidade" /> },
      { field: 'quantidade', headerName: 'Qtd.', width: 80, renderCell: ({ row }) => <ItemDiff row={row} field="quantidade" /> },
      { field: 'incluir_na_pesquisa', headerName: 'Pesquisar', width: 100, renderCell: ({ row }) => <ItemDiff row={row} field="incluir_na_pesquisa" /> },
    ];
    return [
      { field: 'numero', headerName: '#', width: 74, renderCell: ({ row, tabIndex }) => input('numero', 'Número', row, tabIndex, row.numero ?? '') },
      { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 160, renderCell: ({ row, tabIndex }) => (
        <div className="workspace-reference-grid-description">
          {input('descricao', 'Descrição', row, tabIndex, completeDescription(row), true)}
          {row.base_oficial && <small>Base oficial: {row.base_oficial.sistema} · {row.base_oficial.codigo}</small>}
          {row.confirmacao_excepcional && <small>Inclusão excepcional confirmada</small>}
        </div>
      ) },
      { field: 'unidade', headerName: 'Unid.', width: 80, renderCell: ({ row, tabIndex }) => input('unidade', 'Unidade', row, tabIndex, row.unidade ?? '') },
      { field: 'quantidade', headerName: 'Qtd.', width: 80, renderCell: ({ row, tabIndex }) => input('quantidade', 'Quantidade', row, tabIndex, row.quantidade ?? '') },
      { field: 'incluir_na_pesquisa', headerName: 'Pesquisar', width: 100, renderCell: ({ row, tabIndex }) => (
        <input type="checkbox" aria-label={`Incluir item ${row.numero} na pesquisa`} checked={row.incluir_na_pesquisa !== false}
          disabled={disabled} tabIndex={tabIndex} onKeyDown={stopCellKey}
          onChange={event => setItemField(workspaceId, row.item_key, 'incluir_na_pesquisa', event.target.checked)} />
      ) },
      { field: 'actions', headerName: 'Ações', width: 112, renderCell: ({ row, tabIndex, api }) => {
        const ids = api.getAllRowIds();
        const index = ids.indexOf(row.item_key);
        return <div className="workspace-reference-item-actions">
          <IconButton type="button" size="small" tabIndex={tabIndex} aria-label={`Mover item ${row.numero} para cima`} disabled={disabled || index <= 0}
            onClick={() => moveItem(workspaceId, row.item_key, -1)}><ArrowUp size={15} /></IconButton>
          <IconButton type="button" size="small" tabIndex={tabIndex} aria-label={`Mover item ${row.numero} para baixo`} disabled={disabled || index >= ids.length - 1}
            onClick={() => moveItem(workspaceId, row.item_key, 1)}><ArrowDown size={15} /></IconButton>
          <IconButton type="button" size="small" tabIndex={tabIndex} aria-label={`Remover item ${row.numero}`} disabled={disabled}
            onClick={() => removeItem(workspaceId, row.item_key)}><Trash2 size={15} /></IconButton>
        </div>;
      } },
    ];
  }, [workspaceId, disabled, setItemField, moveItem, removeItem, comparing, baseById]);
  return <section aria-label="Editar itens do referencial" className="workspace-reference-grid-wrap workspace-reference-grid-edit">
    <h3>Itens do referencial</h3>
    {comparison?.orderChanged && <small>Ordem dos itens alterada</small>}
    {!comparing && <Button type="button" size="small" disabled={disabled} onClick={() => addItem(workspaceId)}>Adicionar item</Button>}
    <DataGrid aria-label="Itens editáveis do referencial" className="workspace-reference-grid"
      localeText={{ ...ptBR.components.MuiDataGrid.defaultProps.localeText, noRowsLabel: 'Nenhum item. Adicione os itens do referencial.' }}
      rows={comparison?.rows ?? rows} columns={columns} getRowId={itemId} getRowHeight={autoRowHeight} autoHeight
      disableColumnMenu disableColumnSorting disableColumnFilter disableColumnResize disableRowSelectionOnClick rowSelection={false}
      showCellVerticalBorder showColumnVerticalBorder columnHeaderHeight={36}
      pageSizeOptions={[25]} initialState={{ pagination: { paginationModel: { pageSize: 25 } } }} />
  </section>;
}
