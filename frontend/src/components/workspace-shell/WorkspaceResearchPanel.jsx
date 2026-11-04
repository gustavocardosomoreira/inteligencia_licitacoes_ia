import React, { useEffect, useState } from 'react';
import { API_BASE } from '../../config/api';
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

export function WorkspaceResearchPanel({ workspace, browserQuery }) {
  const [result, setResult] = useState({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const workspaceId = workspace.id;
  const revision = workspace.active_referential_revision;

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
        if (!response.ok) throw new Error('Não foi possível carregar os itens da pesquisa.');
        const data = await response.json();
        if (!Array.isArray(data.entry_reference?.itens)
          || String(data.workspace_id) !== String(workspaceId)
          || (revision && data.referential_revision !== revision)) {
          throw new Error('A base dos itens recebida não corresponde ao referencial ativo.');
        }
        if (!controller.signal.aborted) setResult({ status: 'ready', data });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ status: 'error', message: error instanceof TypeError
          ? 'Não foi possível carregar os itens da pesquisa. Verifique a conexão e tente novamente.' : error.message });
      }
    };
    void read();
    return () => controller.abort();
  }, [workspaceId, revision, attempt]);

  const items = result.data?.entry_reference.itens || [];
  const terms = result.status === 'legacy' ? legacyTerms(workspace) : result.data?.sinonimos_tecnicos || [];
  return (
    <section className="workspace-research" aria-label="Itens da pesquisa">
      {result.status === 'loading' && <p role="status">Carregando itens da pesquisa…</p>}
      {result.status === 'error' && <div role="alert">
        <p>{result.message}</p>
        <button type="button" className="workspace-rail-action" onClick={() => setAttempt(value => value + 1)}>Tentar carregar itens novamente</button>
      </div>}
      {result.status === 'legacy' && <p className="workspace-rail-empty">Este Workspace não possui uma base de entrada com itens estruturados.</p>}
      {result.status === 'ready' && <>
        <div className="workspace-research-heading">
          <strong>Itens da pesquisa <span>{items.length}</span></strong>
          <small>Referencial {result.data.referential_revision}</small>
        </div>
        <p className="workspace-research-note">Inspecionar um item não altera a lista de contratações.</p>
        {items.length === 0 && <p className="workspace-rail-empty">Nenhum item estruturado neste referencial.</p>}
        <ul className="workspace-research-list">
          {items.map(item => <li key={item.item_key}>
            <details className="workspace-research-item">
              <summary>
                <span className="workspace-research-item-copy">
                  <strong>{item.descricao}</strong>
                  <small>{item.unidade || 'Unidade não informada'} · {item.quantidade == null ? 'Quantidade não informada' : `Qtd. ${item.quantidade.toLocaleString('pt-BR')}`}</small>
                  {item.incluir_na_pesquisa === false && <small className="workspace-research-excluded">Fora da pesquisa</small>}
                </span>
              </summary>
              <div className="workspace-research-item-details">
                <p>{item.especificacao || 'Sem especificação adicional.'}</p>
                {item.base_oficial?.sistema && <p>Base oficial: {item.base_oficial.sistema} · {item.base_oficial.codigo}</p>}
              </div>
            </details>
          </li>)}
        </ul>
      </>}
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
