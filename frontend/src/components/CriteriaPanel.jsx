import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Sliders, Save, Plus, X } from 'lucide-react';

export function CriteriaPanel({ onOpenReferential } = {}) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const updateCriteria = useWorkspaceStore((state) => state.updateCriteria);

  const [objeto, setObjeto] = useState('');
  const [sinonimos, setSinonimos] = useState([]);
  const [novoSinonimo, setNovoSinonimo] = useState('');
  const [isEditing, setIsEditing] = useState(false);

  useEffect(() => {
    if (currentWorkspace?.criterios_json) {
      try {
        const crit = typeof currentWorkspace.criterios_json === 'string'
          ? JSON.parse(currentWorkspace.criterios_json)
          : currentWorkspace.criterios_json;
        setObjeto(crit.objeto || '');
        setSinonimos(crit.sinonimos_tecnicos || []);
      } catch {
        setObjeto(currentWorkspace.descricao_necessidade || '');
      }
    }
  }, [currentWorkspace]);

  const handleSave = () => {
    if (currentWorkspace?.active_referential_revision) return;
    updateCriteria({
      objeto: objeto,
      sinonimos_tecnicos: sinonimos
    });
    setIsEditing(false);
  };

  const handleAddSinonimo = () => {
    if (novoSinonimo.trim()) {
      setSinonimos([...sinonimos, novoSinonimo.trim()]);
      setNovoSinonimo('');
    }
  };

  const handleRemoveSinonimo = (idx) => {
    setSinonimos(sinonimos.filter((_, i) => i !== idx));
  };

  if (!currentWorkspace) return null;
  const confirmed = Boolean(currentWorkspace.active_referential_revision);
  const editing = isEditing && !confirmed;

  return (
    <div className="codex-card criteria-panel" style={{ width: '240px', alignSelf: 'stretch', flexShrink: 0, padding: '8px 10px', overflowY: 'auto' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px', paddingBottom: '4px', borderBottom: '1px solid var(--color-border)' }}>
        <h3 style={{ fontSize: '12px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '4px' }}>
          <Sliders size={13} /> Critérios
        </h3>
        {confirmed ? (
          <button type="button" onClick={onOpenReferential} disabled={!onOpenReferential} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '2px 6px', fontSize: '10px' }}>
            Abrir referencial
          </button>
        ) : !editing ? (
          <button onClick={() => setIsEditing(true)} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '2px 6px', fontSize: '10px' }}>
            Editar
          </button>
        ) : (
          <button onClick={handleSave} className="codex-pill-btn" style={{ padding: '2px 6px', fontSize: '10px' }}>
            <Save size={11} /> Salvar
          </button>
        )}
      </div>

      {/* Objeto de Busca */}
      <div style={{ marginBottom: '8px' }}>
        <label style={{ fontSize: '10px', fontWeight: '600', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)' }}>
          Objeto Principal
        </label>
        {!editing ? (
          <p style={{ fontSize: '12px', fontWeight: '500', color: 'var(--color-text)', marginTop: '2px', lineHeight: '1.3' }}>
            {objeto || 'Sem objeto definido'}
          </p>
        ) : (
          <input
            type="text"
            value={objeto}
            onChange={(e) => setObjeto(e.target.value)}
            style={{ width: '100%', padding: '4px 6px', fontSize: '12px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', marginTop: '2px' }}
          />
        )}
      </div>

      {/* Sinônimos Técnicos */}
      <div>
        <label style={{ fontSize: '10px', fontWeight: '600', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)' }}>
          Sinônimos ({sinonimos.length})
        </label>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px', marginTop: '4px' }}>
          {sinonimos.map((sin, idx) => (
            <span key={idx} className="codex-badge codex-badge-neutral" style={{ fontSize: '10px', padding: '1px 5px' }}>
              {sin}
              {editing && (
                <button
                  type="button"
                  className="criteria-chip-remove"
                  onClick={() => handleRemoveSinonimo(idx)}
                  aria-label={`Remover sinônimo ${sin}`}
                >
                  <X size={10} />
                </button>
              )}
            </span>
          ))}
        </div>

        {editing && (
          <div style={{ display: 'flex', gap: '4px', marginTop: '6px' }}>
            <input
              type="text"
              placeholder="Novo sinônimo..."
              value={novoSinonimo}
              onChange={(e) => setNovoSinonimo(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleAddSinonimo()}
              style={{ flex: 1, padding: '3px 6px', fontSize: '11px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)' }}
            />
            <button onClick={handleAddSinonimo} aria-label="Adicionar sinônimo" className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '3px 6px' }}>
              <Plus size={11} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
