import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Sliders, Save, Plus, X } from 'lucide-react';

export function CriteriaPanel() {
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
      } catch (err) {
        setObjeto(currentWorkspace.descricao_necessidade || '');
      }
    }
  }, [currentWorkspace]);

  const handleSave = () => {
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

  return (
    <div className="codex-card" style={{ width: '300px', alignSelf: 'flex-start', flexShrink: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
        <h3 style={{ fontSize: '14px', fontWeight: '700', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Sliders size={16} /> Critérios do Workspace
        </h3>
        {!isEditing ? (
          <button onClick={() => setIsEditing(true)} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '2px 8px', fontSize: '11px' }}>
            Editar
          </button>
        ) : (
          <button onClick={handleSave} className="codex-pill-btn" style={{ padding: '2px 8px', fontSize: '11px' }}>
            <Save size={12} /> Salvar
          </button>
        )}
      </div>

      {/* Objeto de Busca */}
      <div style={{ marginBottom: '12px' }}>
        <label style={{ fontSize: '11px', fontWeight: '600', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)' }}>
          Objeto Principal
        </label>
        {!isEditing ? (
          <p style={{ fontSize: '13px', fontWeight: '600', color: 'var(--color-text)', marginTop: '2px' }}>
            {objeto || 'Sem objeto definido'}
          </p>
        ) : (
          <input
            type="text"
            value={objeto}
            onChange={(e) => setObjeto(e.target.value)}
            style={{ width: '100%', padding: '6px 10px', fontSize: '13px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', marginTop: '4px' }}
          />
        )}
      </div>

      {/* Sinônimos Técnicos */}
      <div>
        <label style={{ fontSize: '11px', fontWeight: '600', textTransform: 'uppercase', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)' }}>
          Sinônimos Técnicos ({sinonimos.length})
        </label>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '6px' }}>
          {sinonimos.map((sin, idx) => (
            <span key={idx} className="codex-badge codex-badge-neutral" style={{ fontSize: '11px' }}>
              {sin}
              {isEditing && (
                <X size={10} style={{ cursor: 'pointer', marginLeft: '4px' }} onClick={() => handleRemoveSinonimo(idx)} />
              )}
            </span>
          ))}
        </div>

        {isEditing && (
          <div style={{ display: 'flex', gap: '4px', marginTop: '8px' }}>
            <input
              type="text"
              placeholder="Novo sinônimo..."
              value={novoSinonimo}
              onChange={(e) => setNovoSinonimo(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleAddSinonimo()}
              style={{ flex: 1, padding: '4px 8px', fontSize: '12px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)' }}
            />
            <button onClick={handleAddSinonimo} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '4px 8px' }}>
              <Plus size={12} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
