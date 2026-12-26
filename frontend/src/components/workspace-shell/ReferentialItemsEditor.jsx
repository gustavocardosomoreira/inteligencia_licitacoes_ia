import React, { useMemo, useRef, useState } from 'react';
import { IconButton, Menu, MenuItem, TextareaAutosize, useMediaQuery } from '@mui/material';
import { ArrowUp, ArrowDown, Ellipsis, Plus, Search, SearchX, Trash2 } from 'lucide-react';
import { InactiveItemsToggle, ReferentialDataGrid, ReferentialItemsSection } from './ReferentialPresentation';
import { InlineDiff, ItemDescriptionDiff, ItemDiff } from './ReferentialDiffView.jsx';
import { itemText, visibleComparisonRows } from './referentialDiff.js';
import { completeDescription, itemParticipates } from '../../store/referentialEditItems';
import { useReferentialEditStore } from '../../store/referentialEditStore';

const stopCellKey = event => {
  if (event.key !== 'Tab' && event.key !== 'Escape') event.stopPropagation();
  if (event.key === 'Enter' && event.target.tagName !== 'TEXTAREA') event.preventDefault();
};

export function ReferentialItemsEditor({ workspaceId, rows, baseRows, disabled, comparison, actions }) {
  const setItemField = useReferentialEditStore(state => state.setItemField);
  const addItem = useReferentialEditStore(state => state.addItem);
  const removeItem = useReferentialEditStore(state => state.removeItem);
  const moveItem = useReferentialEditStore(state => state.moveItem);
  const setItemParticipation = useReferentialEditStore(state => state.setItemParticipation);
  const comparing = Boolean(comparison);
  const narrow = useMediaQuery('(max-width: 560px)');
  const [menu, setMenu] = useState(null);
  const [showInactive, setShowInactive] = useState(false);
  const visibilityButton = useRef(null);
  const visibleRows = showInactive ? rows : rows.filter(itemParticipates);
  const selectedRow = menu && rows.find(row => row.item_key === menu.key);
  const selectedIndex = selectedRow ? visibleRows.indexOf(selectedRow) : -1;
  const closeMenu = () => setMenu(null);
  const rowAction = action => { closeMenu(); action(); };
  const baseById = useMemo(() => new Map((baseRows || []).map(row => [row.item_key, row])), [baseRows]);
  const columns = useMemo(() => {
    const input = (field, label, row, tabIndex, value, multiline = false) => {
      const prior = baseById.get(row.item_key);
      const changed = !prior || itemText(prior, field) !== itemText(row, field);
      const props = { className: changed ? 'referential-edit-changed' : undefined, 'aria-label': `${label} do item ${row.numero}`, value, tabIndex, disabled,
        onChange: event => setItemField(workspaceId, row.item_key, field, event.target.value), onKeyDown: stopCellKey };
      return multiline ? <TextareaAutosize {...props} minRows={1} /> : <input {...props} inputMode={field === 'quantidade' ? 'decimal' : undefined} />;
    };
    if (comparing) return [
      { field: 'numero', headerName: '#', width: narrow ? 32 : 60, renderCell: ({ row }) => <ItemDiff row={row} field="numero" /> },
      { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 80, renderCell: ({ row }) => <div className="workspace-reference-grid-description">
        <ItemDescriptionDiff row={row} proposed />
        {narrow && <div className="workspace-reference-mobile-meta"><span>Unid.: <ItemDiff row={row} field="unidade" /></span><span>Qtd.: <ItemDiff row={row} field="quantidade" /></span></div>}
        {row.before && row.after && itemText(row.before, 'incluir_na_pesquisa') !== itemText(row.after, 'incluir_na_pesquisa')
          ? <small><InlineDiff before={itemText(row.before, 'incluir_na_pesquisa')} after={itemText(row.after, 'incluir_na_pesquisa')} /></small>
          : !itemParticipates(row.after || row.before) && <small>Desativado</small>}
        {row.before && row.after && itemText(row.before, 'confirmacao_excepcional') !== itemText(row.after, 'confirmacao_excepcional')
          && <small>Autorização excepcional: <InlineDiff before={itemText(row.before, 'confirmacao_excepcional')} after={itemText(row.after, 'confirmacao_excepcional')} /></small>}
      </div> },
      ...(!narrow ? [{ field: 'unidade', headerName: 'Unid.', width: 82, renderCell: ({ row }) => <ItemDiff row={row} field="unidade" /> },
      { field: 'quantidade', headerName: 'Qtd.', width: 96, align: 'right', headerAlign: 'right', renderCell: ({ row }) => <ItemDiff row={row} field="quantidade" /> }] : []),
    ];
    return [
      { field: 'numero', headerName: '#', width: narrow ? 42 : 60, renderCell: ({ row, tabIndex }) => input('numero', 'Número', row, tabIndex, row.numero ?? '') },
      { field: 'descricao', headerName: 'Descrição', flex: 1, minWidth: 100, renderCell: ({ row, tabIndex }) => (
        <div className="workspace-reference-grid-description">
          {input('descricao', 'Descrição', row, tabIndex, completeDescription(row), true)}
          {narrow && <div className="workspace-reference-mobile-edit-meta"><label>Unid. {input('unidade', 'Unidade', row, tabIndex, row.unidade ?? '')}</label><label>Qtd. {input('quantidade', 'Quantidade', row, tabIndex, row.quantidade ?? '')}</label></div>}
          {!itemParticipates(row) && <small className="workspace-research-excluded">Desativado</small>}
          {row.base_oficial && <small>Base oficial: {row.base_oficial.sistema} · {row.base_oficial.codigo}</small>}
          {row.confirmacao_excepcional && <small>{baseById.get(row.item_key)?.confirmacao_excepcional ? 'Inclusão excepcional confirmada' : 'Autorização excepcional proposta'}</small>}
        </div>
      ) },
      ...(!narrow ? [{ field: 'unidade', headerName: 'Unid.', width: 82, renderCell: ({ row, tabIndex }) => input('unidade', 'Unidade', row, tabIndex, row.unidade ?? '') },
      { field: 'quantidade', headerName: 'Qtd.', width: 96, align: 'right', headerAlign: 'right', renderCell: ({ row, tabIndex }) => input('quantidade', 'Quantidade', row, tabIndex, row.quantidade ?? '') }] : []),
      { field: 'actions', headerName: '', width: 38, minWidth: 38, renderCell: ({ row, tabIndex }) =>
        <IconButton className="workspace-reference-icon" type="button" size="small" tabIndex={tabIndex} aria-label={`Ações do item ${row.numero}`} aria-haspopup="menu" disabled={disabled}
          onClick={event => setMenu({ key: row.item_key, anchor: event.currentTarget })}><Ellipsis size={16} aria-hidden="true" /></IconButton> },
    ];
  }, [workspaceId, disabled, setItemField, comparing, baseById, narrow]);
  const add = !comparing && <button type="button" className="workspace-reference-button workspace-reference-add-item" aria-label="Adicionar item" title="Adicionar item" disabled={disabled} onClick={() => addItem(workspaceId)}><Plus size={14} aria-hidden="true" /></button>;
  const hasInactive = rows.some(row => !itemParticipates(row))
    || comparison?.rows.some(row => !itemParticipates(row.after || row.before));
  const gridRows = comparing ? visibleComparisonRows(comparison.rows, showInactive) : visibleRows;
  const hiddenItems = !showInactive && gridRows.length === 0 && (comparing ? comparison.rows.length > 0 : rows.length > 0);
  const visibility = hasInactive && <InactiveItemsToggle shown={showInactive} buttonRef={visibilityButton} onToggle={() => setShowInactive(value => !value)} />;
  return <ReferentialItemsSection title={`Itens do referencial (${rows.length})`} actions={<>{visibility}{add}{actions}</>} forceOpen={comparing}>
    <section aria-label="Editar itens do referencial" className="workspace-reference-grid-wrap workspace-reference-grid-edit">
      {comparison?.orderChanged && <small>Ordem dos itens alterada</small>}
      <ReferentialDataGrid rows={gridRows} columns={columns} editing={!comparing} editableLabel hiddenItems={hiddenItems} />
      <Menu open={Boolean(selectedRow && !comparing)} anchorEl={menu?.anchor || null} onClose={closeMenu} slotProps={{ paper: { className: 'workspace-reference-action-menu' } }}>
        {selectedRow && [
          <MenuItem key="up" disabled={disabled || selectedIndex <= 0} aria-label={`Mover item ${selectedRow.numero} para cima`} onClick={() => rowAction(() => moveItem(workspaceId, selectedRow.item_key, -1, { visibleOnly: !showInactive }))}><ArrowUp size={14} /> Mover para cima</MenuItem>,
          <MenuItem key="down" disabled={disabled || selectedIndex >= visibleRows.length - 1} aria-label={`Mover item ${selectedRow.numero} para baixo`} onClick={() => rowAction(() => moveItem(workspaceId, selectedRow.item_key, 1, { visibleOnly: !showInactive }))}><ArrowDown size={14} /> Mover para baixo</MenuItem>,
          <MenuItem key="participation" disabled={disabled}
            title={!itemParticipates(selectedRow) && selectedRow.base_oficial ? 'Autorizar a inclusão na pesquisa, apesar da vinculação a uma base oficial de custos.' : undefined}
            onClick={() => rowAction(() => {
              const included = !itemParticipates(selectedRow);
              setItemParticipation(workspaceId, selectedRow.item_key, included);
              if (!included && !showInactive) setTimeout(() => visibilityButton.current?.focus(), 250);
            })}>{!itemParticipates(selectedRow) ? <Search size={14} /> : <SearchX size={14} />}{!itemParticipates(selectedRow) ? 'Ativar' : 'Desativar'}</MenuItem>,
          <MenuItem key="remove" disabled={disabled} aria-label={`Remover item ${selectedRow.numero}`} onClick={() => rowAction(() => removeItem(workspaceId, selectedRow.item_key))}><Trash2 size={14} /> Remover item</MenuItem>,
        ]}
      </Menu>
    </section>
  </ReferentialItemsSection>;
}
