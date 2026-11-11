import React, { useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';
import { DataGrid, useGridApiContext, useGridApiRef } from '@mui/x-data-grid';
import { ptBR } from '@mui/x-data-grid/locales';
import { Trash2 } from 'lucide-react';
import { parseItemQuantity } from './itemQuantity';

function CellEditor({ id, field, value, error, hasFocus, row, onCancel }) {
  const api = useGridApiContext();
  const input = useRef(null);
  useLayoutEffect(() => { if (hasFocus) input.current?.focus(); }, [hasFocus]);
  const label = `${field === 'descricao' ? 'Descrição' : field === 'unidade' ? 'Unidade' : 'Quantidade'} do item ${row.numero}`;
  const props = {
    ref: input, value: value ?? '', 'aria-label': label, 'aria-invalid': Boolean(error),
    onChange: event => api.current.setEditCellValue({ id, field, value: event.target.value }),
    className: 'home-grid-editor',
  };
  return <div className="home-grid-editor-wrap" onKeyDown={event => {
    if (event.key === 'Escape') onCancel();
    if (field === 'descricao' && event.key === 'Enter' && !event.ctrlKey && !event.metaKey) event.stopPropagation();
  }}>
    {field === 'descricao' ? <textarea {...props} rows={4} /> : <input {...props} inputMode={field === 'quantidade' ? 'decimal' : undefined} />}
    {error && <span className="home-field-error" role="alert">{typeof error === 'string' ? error : 'Confira o valor informado.'}</span>}
  </div>;
}

export function ItemReviewGrid({ items, disabled, onUpdate, onRemove, onToggle, onEditingChange, commitRef }) {
  const apiRef = useGridApiRef();
  const [error, setError] = useState(null);
  const activeCell = useRef(null);
  const commitListeners = useRef([]);
  const finishCommit = success => {
    commitListeners.current.splice(0).forEach(resolve => resolve(success));
  };
  const startEdit = ({ id, field }) => {
    activeCell.current = { id, field };
    setError(null);
    onEditingChange(true);
  };
  const cancelEdit = () => {
    activeCell.current = null;
    onEditingChange(false);
    finishCommit(false);
  };
  useImperativeHandle(commitRef, () => ({
    async commit() {
      const cell = activeCell.current;
      if (!cell) return true;
      const value = apiRef.current.getRowWithUpdatedValues(cell.id, cell.field)[cell.field];
      const valid = await apiRef.current.setEditCellValue({ ...cell, value });
      if (!valid) return false;
      if (!activeCell.current) return true;
      return new Promise(resolve => {
        commitListeners.current.push(resolve);
        apiRef.current.stopCellEditMode(cell);
      });
    },
  }));
  const columns = [
    { field: 'numero', headerName: 'Item', width: 65 },
    { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 260, editable: true,
      renderCell: ({ row }) => <div className="home-grid-description" title={row.descricao}>
        <span>{row.descricao}</span>
        {row.base_oficial && <small className="home-official-code">{row.base_oficial.sistema} {row.base_oficial.codigo}</small>}
      </div>,
    },
    { field: 'unidade', headerName: 'Unidade', width: 90, editable: true },
    { field: 'quantidade', headerName: 'Quantidade', width: 110, editable: true,
      preProcessEditCellProps: ({ props }) => {
        try { parseItemQuantity(props.value); return { ...props, error: false }; }
        catch (failure) { return { ...props, error: failure.message }; }
      },
      valueFormatter: value => value == null ? 'Não informada' : value,
    },
    { field: 'incluir_na_pesquisa', headerName: 'Pesquisar no PNCP', width: 155, align: 'center', headerAlign: 'center',
      renderCell: ({ row, tabIndex }) => <input type="checkbox" tabIndex={tabIndex} aria-label="Pesquisar no PNCP"
        title={row.confirmacao_excepcional ? 'Incluído excepcionalmente' : undefined}
        checked={row.incluir_na_pesquisa} disabled={disabled} onChange={() => onToggle(row)} />,
    },
    { field: 'actions', headerName: 'Ações', width: 65, align: 'center', headerAlign: 'center',
      renderCell: ({ row, tabIndex }) => <button type="button" className="home-icon-action" tabIndex={tabIndex}
        disabled={disabled} aria-label={`Remover item ${row.numero}`} onClick={() => onRemove(row.item_key)}><Trash2 size={15} /></button>,
    },
  ].map(column => ({ ...column, sortable: false, filterable: false, disableColumnMenu: true,
    ...(column.editable ? { renderEditCell: params => <CellEditor {...params} onCancel={cancelEdit} /> } : {}),
  }));
  return <>
    <div className="home-item-grid">
      <DataGrid aria-label="Itens da pesquisa" apiRef={apiRef} rows={items} columns={columns} getRowId={row => row.item_key}
        localeText={{ ...ptBR.components.MuiDataGrid.defaultProps.localeText, noRowsLabel: 'Nenhum item. Adicione os itens que deseja pesquisar.' }}
        disableRowSelectionOnClick disableColumnSelector disableColumnFilter
        columnHeaderHeight={40} getRowHeight={() => 'auto'} getEstimatedRowHeight={() => 84}
        getRowClassName={({ row }) => row.incluir_na_pesquisa ? '' : 'is-excluded'}
        isCellEditable={() => !disabled} hideFooter={items.length <= 100}
        initialState={{ pagination: { paginationModel: { page: 0, pageSize: 100 } } }} pageSizeOptions={[100]}
        onCellClick={(params) => {
          if (!disabled && params.isEditable && apiRef.current.getCellMode(params.id, params.field) !== 'edit') {
            startEdit(params);
            apiRef.current.startCellEditMode({ id: params.id, field: params.field });
          }
        }}
        onCellEditStart={startEdit}
        onCellEditStop={params => { if (params.reason === 'escapeKeyDown') {
          activeCell.current = null; onEditingChange(false); finishCommit(false);
        } }}
        processRowUpdate={row => {
          const updated = { ...row, quantidade: parseItemQuantity(row.quantidade) };
          onUpdate(updated);
          activeCell.current = null;
          onEditingChange(false);
          finishCommit(true);
          return updated;
        }}
        onProcessRowUpdateError={failure => { setError(failure.message); finishCommit(false); }}
        sx={{ fontFamily: 'inherit', fontSize: '14px', borderColor: '#d9e2eb', color: '#1f2d3d',
          '--DataGrid-containerBackground': '#f4f7fa',
          '& .MuiDataGrid-cell': { borderRight: '1px solid #e7edf3', display: 'flex', alignItems: 'center', py: 1, lineHeight: 1.5 },
          '& .MuiDataGrid-columnHeaderTitle': { fontWeight: 700 },
          '& .MuiDataGrid-columnHeader': { backgroundColor: '#f4f7fa', color: '#334e68' },
          '& .MuiDataGrid-cell--editable': { cursor: 'text' },
          '& .MuiDataGrid-cell--editing': { p: 0.5, boxShadow: 'none' },
          '& .MuiDataGrid-columnSeparator': { color: '#ccd9e4' },
          '& .is-excluded': { backgroundColor: '#f5f7f9', color: '#64748b' },
        }} />
    </div>
    {error && <p role="alert" className="home-field-error">{error}</p>}
  </>;
}
