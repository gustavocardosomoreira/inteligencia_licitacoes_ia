import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ExternalLink, FileText, FlaskConical, ListOrdered, Search } from 'lucide-react';

import { useWorkspaceStore } from '../store/workspaceStore';


const API_BASE = import.meta.env.VITE_API_URL || '/api';

const panelStyle = {
  flex: 1,
  minHeight: 0,
  overflowY: 'auto',
  padding: '14px',
  backgroundColor: 'rgba(10, 15, 29, 0.98)',
  color: '#e2e8f0',
};

const sectionStyle = {
  padding: '12px',
  border: '1px solid rgba(148, 163, 184, 0.2)',
  borderRadius: '10px',
  backgroundColor: 'rgba(255,255,255,0.035)',
};

const actionStyle = {
  minHeight: '44px',
  padding: '8px 12px',
  borderRadius: '8px',
  border: '1px solid rgba(125, 211, 252, 0.35)',
  backgroundColor: 'rgba(2, 132, 199, 0.16)',
  color: '#bae6fd',
  cursor: 'pointer',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: '6px',
  fontSize: '12px',
};

function useProjection(url) {
  const [state, setState] = useState({ loading: Boolean(url), data: null, error: null });

  useEffect(() => {
    let active = true;
    if (!url) {
      setState({ loading: false, data: null, error: null });
      return () => { active = false; };
    }

    setState({ loading: true, data: null, error: null });
    fetch(url)
      .then(async (response) => {
        if (!response.ok) {
          let detail = `HTTP ${response.status}`;
          try {
            const payload = await response.json();
            detail = payload?.detail || detail;
          } catch {
            // Keep the status fallback when the body is not JSON.
          }
          throw new Error(detail);
        }
        return response.json();
      })
      .then((data) => {
        if (active) setState({ loading: false, data, error: null });
      })
      .catch((error) => {
        if (active) setState({ loading: false, data: null, error });
      });

    return () => { active = false; };
  }, [url]);

  return state;
}

function useInitialPanelFocus() {
  const panelRef = useRef(null);

  useEffect(() => {
    panelRef.current?.focus();
  }, []);

  return panelRef;
}

function SmallList({ items, empty = 'Nenhum registro.' }) {
  const normalized = Array.isArray(items) ? items.filter(Boolean) : [];
  if (normalized.length === 0) {
    return <div style={{ color: '#94a3b8', fontSize: '12px' }}>{empty}</div>;
  }
  return (
    <ul style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '12px', lineHeight: 1.55 }}>
      {normalized.map((item, index) => <li key={`${String(item)}-${index}`}>{String(item)}</li>)}
    </ul>
  );
}

function EvidenceList({ evidence }) {
  const openCandidateDetail = useWorkspaceStore((state) => state.openCandidateDetail);
  const items = Array.isArray(evidence) ? evidence : [];

  if (items.length === 0) {
    return <div style={{ color: '#94a3b8', fontSize: '12px' }}>Nenhuma evidência admitida disponível.</div>;
  }

  const navigateLocator = (item) => {
    if (item.candidate_id != null && typeof openCandidateDetail === 'function') {
      void openCandidateDetail(item.candidate_id);
    }
    window.dispatchEvent(new CustomEvent('maestro:evidence_locator', {
      detail: {
        evidence_id: item.id,
        candidate_id: item.candidate_id,
        locator: item.locator,
      },
    }));
  };

  return (
    <div style={{ display: 'grid', gap: '8px', marginTop: '8px' }}>
      {items.map((item) => {
        const locatorLabel = item.locator || item.source_reference || item.id;
        return (
          <article key={item.id} style={{ padding: '10px', borderRadius: '8px', backgroundColor: 'rgba(15, 23, 42, 0.7)' }}>
            <div style={{ fontSize: '12px', lineHeight: 1.45 }}>{item.quote || 'Evidência verificada'}</div>
            <div style={{ marginTop: '7px', display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center' }}>
              {item.locator && (
                <button
                  type="button"
                  onClick={() => navigateLocator(item)}
                  aria-label={`Abrir evidência ${locatorLabel}`}
                  className="interactive-btn"
                  style={actionStyle}
                >
                  <FileText size={13} /> {locatorLabel}
                </button>
              )}
              {item.source_url && (
                <a
                  href={item.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`Abrir fonte ${item.source_reference || item.id}`}
                  className="interactive-btn"
                  style={actionStyle}
                >
                  <ExternalLink size={13} /> Abrir fonte
                </a>
              )}
              {item.page != null && (
                <span style={{ color: '#94a3b8', fontSize: '11px' }}>Página {item.page}</span>
              )}
              {item.source_reference && (
                <span style={{ color: '#94a3b8', fontSize: '11px' }}>Fonte: {item.source_reference}</span>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

function ConclusionList({ conclusions, evidence, empty = 'Nenhuma conclusão canônica registrada.' }) {
  const items = Array.isArray(conclusions) ? conclusions.filter(Boolean) : [];
  const admittedEvidence = Array.isArray(evidence) ? evidence : [];

  if (items.length === 0) {
    return <div style={{ color: '#94a3b8', fontSize: '12px' }}>{empty}</div>;
  }

  return (
    <ol style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '12px', lineHeight: 1.55 }}>
      {items.map((conclusion, index) => {
        const text = typeof conclusion === 'object' && conclusion !== null
          ? String(conclusion.text || '')
          : String(conclusion);
        const evidenceIds = new Set(
          typeof conclusion === 'object' && conclusion !== null && Array.isArray(conclusion.evidence_ids)
            ? conclusion.evidence_ids.map((id) => String(id))
            : [],
        );
        const supportingEvidence = admittedEvidence.filter((item) => evidenceIds.has(String(item?.id || '')));
        return (
        <li key={`${text}-${index}`}>
          <div>{text}</div>
          {supportingEvidence.length > 0 && (
            <div
              aria-label={`Evidências de suporte da conclusão ${index + 1}`}
              style={{ marginTop: '7px' }}
            >
              <div style={{ color: '#94a3b8', fontSize: '11px' }}>Evidências admitidas que sustentam esta conclusão</div>
              <EvidenceList evidence={supportingEvidence} />
            </div>
          )}
        </li>
        );
      })}
    </ol>
  );
}

function PanelHeader({ icon, title, subtitle, onClose, closeLabel }) {
  return (
    <header style={{ display: 'flex', gap: '10px', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: '12px' }}>
      <div style={{ display: 'flex', gap: '8px', minWidth: 0 }}>
        <div aria-hidden="true" style={{ color: '#38bdf8', paddingTop: '2px' }}>{icon}</div>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ margin: 0, fontSize: '15px', color: '#f8fafc' }}>{title}</h2>
          {subtitle && <div style={{ marginTop: '3px', color: '#94a3b8', fontSize: '11px', overflowWrap: 'anywhere' }}>{subtitle}</div>}
        </div>
      </div>
      <button type="button" onClick={onClose} className="interactive-btn" style={actionStyle} aria-label={closeLabel}>
        <ArrowLeft size={14} /> {closeLabel}
      </button>
    </header>
  );
}

export function TrajectoryInspectorPanel({ workspaceId, subagent, onClose, onOpenArtifact }) {
  const panelRef = useInitialPanelFocus();
  const trajectoryId = subagent?.trajectory_id || subagent?.subagent_id || null;
  const url = workspaceId && trajectoryId
    ? `${API_BASE}/workspace/${workspaceId}/investigation-trajectories/${encodeURIComponent(trajectoryId)}`
    : null;
  const { loading, data, error } = useProjection(url);
  const activity = Array.isArray(data?.activity) ? data.activity : [];
  const status = data?.status || subagent?.status || 'unavailable';
  const scope = data?.scope;

  return (
    <section ref={panelRef} tabIndex={-1} data-testid="subagent-inspector-modal" aria-labelledby="trajectory-inspector-title" style={panelStyle}>
      <PanelHeader
        icon={<ListOrdered size={17} />}
        title="Inspeção read-only da trajetória"
        subtitle={trajectoryId ? `ID da aplicação: ${trajectoryId}` : 'ID indisponível'}
        onClose={onClose}
        closeLabel="Voltar ao Chat Principal"
      />
      <h3 id="trajectory-inspector-title" style={{ margin: '0 0 4px', fontSize: '13px', color: '#7dd3fc' }}>
        {data?.question || subagent?.trajectory_label || subagent?.name || 'Trajetória filha'}
      </h3>
      <div style={{ color: '#94a3b8', fontSize: '11px', marginBottom: '12px' }}>
        Painel somente leitura. O composer abaixo continua endereçado ao Maestro.
      </div>

      {loading && <div role="status" style={{ fontSize: '12px', color: '#94a3b8' }}>Carregando estado canônico…</div>}
      {error && (
        <div role="alert" style={{ ...sectionStyle, borderColor: 'rgba(251, 191, 36, 0.45)', color: '#fde68a', marginBottom: '10px' }}>
          Estado canônico indisponível: {error.message}. A atividade permanecerá oculta até a projeção segura estar disponível.
        </div>
      )}

      <div style={{ display: 'grid', gap: '10px' }}>
        <section style={sectionStyle} aria-label="Escopo e propósito">
          <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Escopo e propósito</strong>
          <div style={{ marginTop: '6px', fontSize: '12px' }}>
            {scope ? `${scope.population_count} ${scope.population_count === 1 ? 'candidato' : 'candidatos'} · scope ${scope.id}` : 'Escopo não projetado.'}
          </div>
          {data?.candidate && <div style={{ marginTop: '4px', fontSize: '12px' }}>Candidato: {data.candidate.title || data.candidate.id}</div>}
          {data?.purpose && <div style={{ marginTop: '4px', fontSize: '12px' }}>Propósito: {data.purpose}</div>}
          <div style={{ marginTop: '4px', fontSize: '12px' }}>Status: {status}</div>
        </section>

        <section style={sectionStyle} aria-label="Continuação e relações">
          <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Continuação e relações</strong>
          <div style={{ marginTop: '6px', fontSize: '12px' }}>Continuação: {data?.continuation?.status || 'não informada'}</div>
          {data?.checkpoint?.id && <div style={{ marginTop: '4px', fontSize: '12px' }}>Checkpoint: {data.checkpoint.id}</div>}
          {data?.trajectory?.root_turn_id && <div style={{ marginTop: '4px', fontSize: '12px' }}>Pai (Maestro): {data.trajectory.root_turn_id}</div>}
          {data?.trajectory?.predecessor_id && <div style={{ marginTop: '4px', fontSize: '12px' }}>Anterior: {data.trajectory.predecessor_id}</div>}
          {data?.trajectory?.successor_id && <div style={{ marginTop: '4px', fontSize: '12px' }}>Sucessora: {data.trajectory.successor_id}</div>}
          <SmallList items={data?.continuation?.next_steps} empty="Sem próximos passos registrados." />
          <SmallList items={data?.continuation?.limitations} empty="Sem limitações registradas nesta continuidade." />
        </section>

        <section style={sectionStyle} aria-label="Atividade segura">
          <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Atividade segura</strong>
          {loading ? (
            <div style={{ marginTop: '6px', color: '#94a3b8', fontSize: '12px' }}>Carregando atividade canônica…</div>
          ) : error ? (
            <div style={{ marginTop: '6px', color: '#94a3b8', fontSize: '12px' }}>Atividade segura indisponível.</div>
          ) : activity.length > 0 ? (
            <ol style={{ margin: '8px 0 0', paddingLeft: '20px', fontSize: '12px', lineHeight: 1.55 }}>
              {activity.map((item) => (
                <li key={item.id}>
                  {item.tool_name && <span style={{ color: '#7dd3fc' }}>{item.tool_name}: </span>}
                  {item.summary || item.text || 'Atividade registrada.'}
                </li>
              ))}
            </ol>
          ) : (
            <div style={{ marginTop: '6px', color: '#94a3b8', fontSize: '12px' }}>Nenhuma atividade segura disponível.</div>
          )}
        </section>

        <section style={sectionStyle} aria-label="Evidência admitida">
          <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Evidência admitida</strong>
          <EvidenceList evidence={data?.admitted_evidence} />
        </section>

        {data?.checkpoint && (
          <section style={sectionStyle} aria-label="Checkpoint">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Questões abertas do checkpoint</strong>
            <SmallList items={data.checkpoint.open_questions} />
          </section>
        )}
      </div>

      {data?.investigation_id && onOpenArtifact && (
        <button
          type="button"
          onClick={() => onOpenArtifact(data.investigation_id)}
          className="interactive-btn"
          style={{ ...actionStyle, width: '100%', marginTop: '12px' }}
          aria-label="Abrir Research Artifact"
        >
          <FlaskConical size={14} /> Abrir Research Artifact
        </button>
      )}
    </section>
  );
}

export function InvestigationIndexPanel({ workspaceId, onClose, onOpenArtifact }) {
  const panelRef = useInitialPanelFocus();
  const url = workspaceId ? `${API_BASE}/workspace/${workspaceId}/investigations` : null;
  const { loading, data, error } = useProjection(url);
  const investigations = Array.isArray(data) ? data : [];

  return (
    <section ref={panelRef} tabIndex={-1} data-testid="investigation-index-panel" aria-labelledby="investigation-index-title" style={panelStyle}>
      <PanelHeader
        icon={<Search size={17} />}
        title="Investigações"
        subtitle="Índice read-only do Workspace"
        onClose={onClose}
        closeLabel="Voltar ao Chat Principal"
      />
      <h3 id="investigation-index-title" style={{ margin: '0 0 10px', fontSize: '13px', color: '#7dd3fc' }}>
        Linhas de pesquisa preservadas
      </h3>
      <div style={{ color: '#94a3b8', fontSize: '11px', marginBottom: '12px' }}>
        Exibe somente estado próprio da aplicação. O Candidate Browser continua sendo a superfície principal do Workspace.
      </div>
      {loading && <div role="status" style={{ fontSize: '12px', color: '#94a3b8' }}>Carregando investigações…</div>}
      {error && <div role="alert" style={{ ...sectionStyle, color: '#fecaca' }}>{error.message}</div>}
      {!loading && !error && investigations.length === 0 && (
        <div style={sectionStyle}>Nenhuma Investigation registrada neste Workspace.</div>
      )}
      <div style={{ display: 'grid', gap: '10px' }}>
        {investigations.map((item) => (
          <article key={item.id} style={sectionStyle}>
            <h4 style={{ margin: 0, fontSize: '13px', color: '#f8fafc' }}>{item.summary || item.question}</h4>
            {item.summary && item.question && (
              <div style={{ marginTop: '4px', fontSize: '12px', lineHeight: 1.45 }}>{item.question}</div>
            )}
            <div style={{ marginTop: '6px', color: '#94a3b8', fontSize: '11px' }}>
              {item.candidate_count} {item.candidate_count === 1 ? 'candidato' : 'candidatos'} · {item.status} · {item.primary_capability}
            </div>
            {item.scope?.id && (
              <div style={{ marginTop: '3px', color: '#94a3b8', fontSize: '11px', overflowWrap: 'anywhere' }}>
                Scope atual: {item.scope.id}
              </div>
            )}
            <button
              type="button"
              onClick={() => onOpenArtifact(item.id)}
              className="interactive-btn"
              style={{ ...actionStyle, marginTop: '10px' }}
              aria-label={`Abrir Research Artifact: ${item.summary || item.question}`}
            >
              <FlaskConical size={14} /> Abrir Research Artifact
            </button>
          </article>
        ))}
      </div>
    </section>
  );
}

function CoverageSummary({ coverage }) {
  if (!coverage) return <span>Cobertura não registrada</span>;
  return (
    <span>
      Cobertura: {coverage.covered_count}/{coverage.population_count}
      {' · '}resolvidos {coverage.resolved?.length || 0}
      {' · '}pendentes {coverage.unresolved?.length || 0}
      {(coverage.contradictory?.length || 0) > 0 ? ` · contraditórios ${coverage.contradictory.length}` : ''}
    </span>
  );
}

export function ResearchArtifactPanel({ workspaceId, investigationId, onClose, scopeSnapshotId = null }) {
  const panelRef = useInitialPanelFocus();
  const query = scopeSnapshotId ? `?scope_snapshot_id=${encodeURIComponent(scopeSnapshotId)}` : '';
  const url = workspaceId && investigationId
    ? `${API_BASE}/workspace/${workspaceId}/investigations/${encodeURIComponent(investigationId)}/artifact${query}`
    : null;
  const { loading, data, error } = useProjection(url);
  const syntheses = Array.isArray(data?.syntheses) ? data.syntheses : [];
  const currentSynthesis = syntheses.find((item) => item.is_current)
    || syntheses[syntheses.length - 1]
    || null;
  const recentlyAdded = currentSynthesis?.recently_added_candidate_ids || [];

  const highlightRecentlyAdded = () => {
    window.dispatchEvent(new CustomEvent('maestro:recently_added_candidates', {
      detail: { candidate_ids: recentlyAdded },
    }));
  };

  return (
    <section ref={panelRef} tabIndex={-1} data-testid="research-artifact-panel" aria-labelledby="research-artifact-title" style={panelStyle}>
      <PanelHeader
        icon={<FlaskConical size={17} />}
        title="Research Artifact"
        subtitle={investigationId ? `Investigation ${investigationId}` : null}
        onClose={onClose}
        closeLabel="Voltar do Research Artifact"
      />
      <h3 id="research-artifact-title" style={{ margin: '0 0 12px', fontSize: '14px', color: '#7dd3fc' }}>
        {data?.question || 'Pesquisa em carregamento'}
      </h3>

      {loading && <div role="status" style={{ color: '#94a3b8', fontSize: '12px' }}>Reconstruindo a partir do estado canônico…</div>}
      {error && <div role="alert" style={{ ...sectionStyle, borderColor: 'rgba(248, 113, 113, 0.45)', color: '#fecaca' }}>{error.message}</div>}

      {data && (
        <div style={{ display: 'grid', gap: '10px' }}>
          {data.benchmarking_notice && (
            <section style={{ ...sectionStyle, borderColor: 'rgba(251, 191, 36, 0.42)', color: '#fde68a' }} aria-label="Aviso de Benchmarking">
              {data.benchmarking_notice}
            </section>
          )}

          <section style={sectionStyle} aria-label="Escopos históricos e cobertura">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Populações imutáveis e cobertura</strong>
            <div style={{ display: 'grid', gap: '8px', marginTop: '8px' }}>
              {syntheses.map((item) => (
                <article key={item.scope.id} style={{ padding: '10px', borderRadius: '8px', backgroundColor: 'rgba(15, 23, 42, 0.72)' }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: item.is_current ? '#86efac' : '#cbd5e1' }}>
                    {item.is_current ? 'Atual' : 'Histórico'} · {item.scope.population_count} {item.scope.population_count === 1 ? 'candidato' : 'candidatos'}
                  </div>
                  <div style={{ marginTop: '3px', fontSize: '11px', color: '#94a3b8', overflowWrap: 'anywhere' }}>
                    Scope {item.scope.id} · IDs {item.scope.candidate_ids?.join(', ') || '—'}
                  </div>
                  <div style={{ marginTop: '5px', fontSize: '12px' }}><CoverageSummary coverage={item.coverage} /></div>
                  <div style={{ marginTop: '7px', fontSize: '11px', color: '#94a3b8' }}>Conclusões desta síntese</div>
                  <ConclusionList
                    conclusions={item.conclusions}
                    evidence={item.admitted_evidence}
                    empty="Nenhuma conclusão canônica registrada para este scope."
                  />
                  {(item.important_source_refs?.length || 0) > 0 && (
                    <div style={{ marginTop: '7px', fontSize: '11px', color: '#94a3b8' }}>
                      Fontes desta síntese: {item.important_source_refs.join(', ')}
                    </div>
                  )}
                </article>
              ))}
            </div>
          </section>

          {recentlyAdded.length > 0 && (
            <button
              type="button"
              onClick={highlightRecentlyAdded}
              className="interactive-btn"
              style={actionStyle}
              aria-label={`Destacar ${recentlyAdded.length} recém-adicionado${recentlyAdded.length === 1 ? '' : 's'}`}
            >
              Destacar {recentlyAdded.length} recém-adicionado{recentlyAdded.length === 1 ? '' : 's'} no Candidate Browser
            </button>
          )}

          <section style={sectionStyle} aria-label="Fontes">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Fontes</strong>
            <SmallList items={data.sources} empty="Nenhuma fonte admitida projetada." />
          </section>

          <section style={sectionStyle} aria-label="Conclusões">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Conclusões selecionadas</strong>
            <ConclusionList conclusions={data.conclusions} evidence={data.admitted_evidence} />
          </section>

          <section style={sectionStyle} aria-label="Evidência admitida">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Evidência admitida</strong>
            <EvidenceList evidence={data.admitted_evidence} />
          </section>

          <section style={sectionStyle} aria-label="Limitações e questões abertas">
            <strong style={{ fontSize: '12px', color: '#f8fafc' }}>Limitações</strong>
            <SmallList items={data.limitations} empty="Nenhuma limitação canônica registrada." />
            <strong style={{ display: 'block', marginTop: '10px', fontSize: '12px', color: '#f8fafc' }}>Questões abertas</strong>
            <SmallList items={data.open_questions} empty="Nenhuma questão aberta registrada." />
          </section>
        </div>
      )}
    </section>
  );
}
