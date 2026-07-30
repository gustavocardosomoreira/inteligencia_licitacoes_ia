import React from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { DeepAnalysisView } from './DeepAnalysisView';

export function CandidateCard({ candidate, isHighlighted, variant = 'B' }) {
  const openCandidateDetail = useWorkspaceStore((state) => state.openCandidateDetail);
  const evaluatingCandidateIds = useWorkspaceStore((state) => state.evaluatingCandidateIds || []);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);

  const isBeingEvaluated = evaluatingCandidateIds.includes(candidate.id) || candidate.is_evaluating;

  const formatCurrency = (val) => {
    if (val === null || val === undefined) return 'Não informado';
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  // Extract date portion only (YYYY-MM-DD or DD/MM/YYYY)
  const formatDateOnly = (val) => {
    if (!val) return '30/07/2026';
    if (val.includes('T')) return val.split('T')[0];
    if (val.includes(' ')) return val.split(' ')[0];
    return val;
  };

  const [isDeepAnalysisExpanded, setIsDeepAnalysisExpanded] = React.useState(false);
  const [isRawItemsExpanded, setIsRawItemsExpanded] = React.useState(false);
  const [isDescriptionExpanded, setIsDescriptionExpanded] = React.useState(false);

  let rawItems = [];
  if (candidate.metadata_json) {
    try {
      const parsedMeta = typeof candidate.metadata_json === 'string'
        ? JSON.parse(candidate.metadata_json)
        : candidate.metadata_json;
      if (parsedMeta && Array.isArray(parsedMeta.itens)) {
        rawItems = parsedMeta.itens;
      }
    } catch (e) {
      console.error("Erro ao fazer parse do metadata_json:", e);
    }
  }

  let analiseParsed = null;
  if (candidate.analise_profunda_json) {
    try {
      analiseParsed = typeof candidate.analise_profunda_json === 'string'
        ? JSON.parse(candidate.analise_profunda_json)
        : candidate.analise_profunda_json;
    } catch (e) {
      console.error("Erro ao fazer parse do analise_profunda_json:", e);
    }
  }

  const isOutdated = currentWorkspace?.maestro_instructions_updated_at && candidate.analise_profunda_updated_at
    ? new Date(candidate.analise_profunda_updated_at) < new Date(currentWorkspace.maestro_instructions_updated_at)
    : false;

  const titleText = candidate.title || `Edital nº ${candidate.id}/2026`;
  const pncpId = candidate.numero_controle_pncp || `13096029000160-1-0000${candidate.id}/2026`;
  const modalidade = candidate.modalidade_nome || 'Pregão - Eletrônico';
  const dataAtualizacao = formatDateOnly(candidate.data_publicacao);
  const orgao = candidate.orgao_nome || 'Órgão não informado';
  const local = `${candidate.municipio || 'Cristinápolis'}/${candidate.uf || 'SE'}`;
  const objeto = candidate.description || 'Sem descrição do objeto cadastrada.';

  const hasBottomLayer = !analiseParsed;

  return (
    <div style={{ position: 'relative', marginBottom: isRawItemsExpanded ? '24px' : '24px' }}>
      {/* SHEET 1: Main Edital Card (Sits on top with zIndex: 2) */}
      <div
        id={`candidate-card-${candidate.id}`}
        data-candidate-id={candidate.id}
        className={`pncp-row ${isHighlighted ? 'ring-2 ring-emerald-400' : ''}`}
        style={{
          position: 'relative',
          zIndex: 2,
          backgroundColor: isHighlighted ? 'rgba(16, 185, 129, 0.08)' : isBeingEvaluated ? '#f0f4f8' : '#ffffff',
          boxShadow: '0 4px 14px rgba(0, 0, 0, 0.06)',
          transition: 'all 0.2s ease',
          border: '1px solid #cbd5e1',
          padding: '18px 20px',
          borderRadius: '6px',
          fontFamily: "'Raleway', sans-serif",
          fontSize: '14px',
          color: '#0f172a',
          display: 'grid',
          gridTemplateColumns: '1fr 220px',
          gap: '24px',
          alignItems: 'start'
        }}
      >
        {/* Left Column: Authentic PNCP 5-Line Schema */}
        <div style={{ minWidth: 0 }}>
          {/* Line 1 (L1): Title / Edital Number */}
          <div style={{ marginBottom: '4px' }}>
            <a
              href="#"
              onClick={(e) => { e.preventDefault(); openCandidateDetail(candidate.id); }}
              style={{ color: '#0056b3', fontWeight: '700', fontSize: '16px', textDecoration: 'none', lineHeight: '1.4' }}
            >
              {titleText}
            </a>
          </div>

          {/* Line 2 (L2): Id contratação PNCP + Valor Estimado (Right of L2) */}
          <div style={{ marginBottom: '4px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Id contratação PNCP:</strong> {pncpId}</span>
            <span><strong style={{ fontWeight: '700' }}>Valor Estimado:</strong> {formatCurrency(candidate.valor_estimado)}</span>
          </div>

          {/* Line 3 (L3): Modalidade da Contratação + Última Atualização (Date Only) */}
          <div style={{ marginBottom: '4px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Modalidade da Contratação:</strong> {modalidade}</span>
            <span><strong style={{ fontWeight: '700' }}>Última Atualização:</strong> {dataAtualizacao}</span>
          </div>

          {/* Line 4 (L4): Órgão + Local */}
          <div style={{ marginBottom: '6px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Órgão:</strong> {orgao}</span>
            <span><strong style={{ fontWeight: '700' }}>Local:</strong> {local}</span>
          </div>

          {/* Line 5 (L5): Objeto (Continuous paragraph flow, 3-line clamp with ..., clickable to expand) */}
          <div
            onClick={() => setIsDescriptionExpanded(!isDescriptionExpanded)}
            style={{
              cursor: 'pointer',
              color: '#334155',
              lineHeight: '1.5',
              marginTop: '2px',
              display: isDescriptionExpanded ? 'block' : '-webkit-box',
              WebkitLineClamp: isDescriptionExpanded ? 'unset' : 3,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
              textOverflow: 'ellipsis'
            }}
            title="Clique para expandir/recolher a descrição do objeto"
          >
            <strong style={{ fontWeight: '700', color: '#0f172a' }}>Objeto:</strong> {objeto}
          </div>

          {/* Deep Analysis View */}
          {analiseParsed && (
            <div style={{ marginTop: '10px', paddingTop: '8px', borderTop: '1px dashed #cbd5e1' }}>
              <DeepAnalysisView
                analiseData={analiseParsed}
                isExpanded={isDeepAnalysisExpanded}
                onToggleExpand={() => setIsDeepAnalysisExpanded(!isDeepAnalysisExpanded)}
                onOpenDrawer={() => openCandidateDetail(candidate.id)}
              />
            </div>
          )}
        </div>

        {/* Right Column: Bordered Side Box with Stacked Buttons (Always on Right Side!) */}
        <div
          style={{
            backgroundColor: '#f8fafc',
            border: '1px solid #cbd5e1',
            padding: '16px',
            borderRadius: '6px',
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
            justify: 'center'
          }}
        >
          <button
            onClick={() => startDeepAnalysis([candidate.id])}
            style={{
              padding: '8px 14px',
              fontSize: '13px',
              fontWeight: '700',
              fontFamily: "'Raleway', sans-serif",
              backgroundColor: '#003366',
              color: '#ffffff',
              border: 'none',
              borderRadius: '4px',
              cursor: 'pointer',
              textAlign: 'center',
              width: '100%'
            }}
            title="Executar análise profunda com o Maestro"
          >
            {candidate.analise_profunda_status === 'analyzed' ? (isOutdated ? 'Reanalisar Maestro' : 'Reanalisar') : 'Análise Maestro'}
          </button>

          <button
            onClick={() => openCandidateDetail(candidate.id)}
            style={{
              padding: '8px 14px',
              fontSize: '13px',
              fontWeight: '600',
              fontFamily: "'Raleway', sans-serif",
              backgroundColor: '#ffffff',
              color: '#003366',
              border: '1px solid #003366',
              borderRadius: '4px',
              cursor: 'pointer',
              textAlign: 'center',
              width: '100%'
            }}
            title="Ver Detalhes do Edital e Links PNCP"
          >
            Detalhes & Arquivos
          </button>
        </div>
      </div>

      {/* SHEET 2: Underneath Stacked Paper Sheet peeking out below Sheet 1 */}
      {hasBottomLayer && (
        <div
          onClick={() => setIsRawItemsExpanded(!isRawItemsExpanded)}
          data-testid="toggle-raw-items"
          style={{
            position: isRawItemsExpanded ? 'relative' : 'absolute',
            bottom: isRawItemsExpanded ? 'auto' : '-10px', // 2px higher peeking offset!
            left: '12px',
            right: '12px',
            zIndex: 1,
            backgroundColor: '#ffffff',
            border: '1px solid #cbd5e1',
            borderTop: isRawItemsExpanded ? 'none' : '1px solid #cbd5e1',
            borderRadius: '0 0 6px 6px',
            boxShadow: isRawItemsExpanded ? '0 6px 12px rgba(0, 0, 0, 0.05)' : '0 4px 10px rgba(0, 0, 0, 0.08)',
            cursor: 'pointer',
            transition: 'all 0.2s cubic-bezier(0.4, 0, 0.2, 1)',
            marginTop: isRawItemsExpanded ? '-6px' : '0', // Seamless connection to Sheet 1!
            overflow: 'hidden'
          }}
          title="Clique para expandir/recolher a folha de itens"
        >
          {/* Collapsed State: Peeking Paper Fold Edge (10px height, middle line 2px higher) */}
          {!isRawItemsExpanded && (
            <div style={{ height: '16px', backgroundColor: '#f1f5f9', display: 'flex', justifyContent: 'center', alignItems: 'center', paddingBottom: '2px' }}>
              <div style={{ width: '42px', height: '3px', backgroundColor: '#94a3b8', borderRadius: '2px', opacity: 0.75 }} />
            </div>
          )}

          {/* Expanded State: Clean Items Table without specialized title line */}
          {isRawItemsExpanded && (
            <div style={{ padding: '16px', paddingTop: '16px', backgroundColor: '#ffffff' }}>
              {rawItems.length > 0 ? (
                <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '13px' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid #cbd5e1', color: '#475569', fontWeight: '700', backgroundColor: '#f8fafc' }}>
                      <th style={{ padding: '6px 8px' }}>Item #</th>
                      <th style={{ padding: '6px 8px' }}>Descrição</th>
                      <th style={{ padding: '6px 8px' }}>Qtd</th>
                      <th style={{ padding: '6px 8px' }}>Unidade</th>
                      <th style={{ padding: '6px 8px' }}>Valor Unitário</th>
                      <th style={{ padding: '6px 8px' }}>Valor Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rawItems.map((item, idx) => {
                      const num = item.numeroItem || item.numero_item || idx + 1;
                      const desc = item.descricao || item.descricaoItem || '-';
                      const qtd = item.quantidade || item.quantidadeItem || '-';
                      const und = item.unidadeMedida || item.unidade || '-';
                      const vUnit = item.valorUnitarioEstimado || item.valor_unitario;
                      const vTot = item.valorTotal || item.valor_total || (vUnit && typeof qtd === 'number' ? vUnit * qtd : null);
                      return (
                        <tr key={idx} style={{ borderBottom: '1px solid #e2e8f0' }}>
                          <td style={{ padding: '6px 8px' }}>{num}</td>
                          <td style={{ padding: '6px 8px' }}>{desc}</td>
                          <td style={{ padding: '6px 8px' }}>{qtd}</td>
                          <td style={{ padding: '6px 8px' }}>{und}</td>
                          <td style={{ padding: '6px 8px' }}>{formatCurrency(vUnit)}</td>
                          <td style={{ padding: '6px 8px' }}>{formatCurrency(vTot)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <div style={{ color: '#64748b', fontSize: '13px', fontStyle: 'italic', textAlign: 'center', padding: '8px 0' }}>
                  Nenhum item cadastrado ou em processo de carregamento.
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
