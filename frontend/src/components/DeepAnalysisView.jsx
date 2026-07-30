import React, { useState } from 'react';
import { CheckCircle2, AlertTriangle, XCircle, FileText, ChevronDown, ChevronUp, ExternalLink, DollarSign, ListChecks } from 'lucide-react';

export function PdfCitation({ index, trecho, pagina, arquivoUrl }) {
  const [showTooltip, setShowTooltip] = useState(false);

  const handleClick = (e) => {
    e.stopPropagation();
    if (arquivoUrl) {
      const url = pagina ? `${arquivoUrl}#page=${pagina}` : arquivoUrl;
      window.open(url, '_blank');
    }
  };

  return (
    <span
      style={{ position: 'relative', display: 'inline-block', cursor: 'pointer', marginLeft: '4px' }}
      onMouseEnter={() => setShowTooltip(true)}
      onMouseLeave={() => setShowTooltip(false)}
      onClick={handleClick}
    >
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '10px',
          fontWeight: '700',
          color: 'var(--color-primary, #6366f1)',
          backgroundColor: 'rgba(99, 102, 241, 0.15)',
          padding: '1px 5px',
          borderRadius: '4px',
          border: '1px solid rgba(99, 102, 241, 0.3)'
        }}
      >
        [{index}]
      </span>

      {showTooltip && (
        <div
          style={{
            position: 'absolute',
            bottom: '100%',
            left: '50%',
            transform: 'translateX(-50%)',
            marginBottom: '6px',
            width: '240px',
            padding: '8px 10px',
            backgroundColor: '#0f172a',
            color: '#e2e8f0',
            fontSize: '11px',
            borderRadius: '6px',
            boxShadow: '0 4px 12px rgba(0,0,0,0.5)',
            zIndex: 1000,
            pointerEvents: 'none',
            whiteSpace: 'normal',
            lineHeight: '1.4'
          }}
        >
          <div style={{ fontWeight: '600', color: '#93c5fd', marginBottom: '2px' }}>
            📄 Citação PDF {pagina ? `(pág. ${pagina})` : ''}
          </div>
          <div>"{trecho || 'Trecho extraído do documento'}"</div>
          <div style={{ fontSize: '9px', color: '#64748b', marginTop: '4px' }}>
            Clique para abrir a página exata
          </div>
        </div>
      )}
    </span>
  );
}

export function DeepAnalysisView({ analiseData, isExpanded, onToggleExpand, onOpenDrawer }) {
  if (!analiseData) return null;

  const {
    compatibilidade,
    justificativa_compatibilidade,
    escopo_resumido,
    especificacoes_chave,
    valores_extraidos,
    citacoes
  } = analiseData;

  const isRich = (valores_extraidos && valores_extraidos.length > 3) || (especificacoes_chave && especificacoes_chave.length > 4);

  const getCompatBadge = () => {
    switch (compatibilidade) {
      case 'ALTA':
        return <span className="codex-badge codex-badge-match"><CheckCircle2 size={12} /> Compatibilidade ALTA</span>;
      case 'MÉDIA':
        return <span className="codex-badge codex-badge-parcial"><AlertTriangle size={12} /> Compatibilidade MÉDIA</span>;
      default:
        return <span className="codex-badge codex-badge-discard"><XCircle size={12} /> Compatibilidade BAIXA</span>;
    }
  };

  return (
    <div
      style={{
        marginTop: '10px',
        padding: '10px 14px',
        borderRadius: 'var(--radius-sm, 6px)',
        backgroundColor: 'rgba(255, 255, 255, 0.03)',
        border: '1px solid var(--color-border)',
        fontSize: '12px'
      }}
    >
      <div
        style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
        onClick={onToggleExpand}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <SparklesIcon />
          <strong style={{ color: 'var(--color-text)' }}>🔬 Análise Profunda dos Arquivos</strong>
          {getCompatBadge()}
        </div>

        <button className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '2px 8px', fontSize: '11px' }}>
          {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          {isExpanded ? ' Recolher' : ' Expandir'}
        </button>
      </div>

      {isExpanded && (
        <div style={{ marginTop: '10px', paddingTop: '10px', borderTop: '1px solid var(--color-border)' }}>
          {/* Justificativa de Compatibilidade */}
          {justificativa_compatibilidade && (
            <p style={{ marginBottom: '8px', color: 'var(--color-text-secondary)', lineHeight: '1.4' }}>
              <strong>Justificativa de Compatibilidade:</strong> {justificativa_compatibilidade}
            </p>
          )}

          {/* Escopo */}
          {escopo_resumido && (
            <p style={{ marginBottom: '8px', color: 'var(--color-text-secondary)', lineHeight: '1.4' }}>
              <strong>Perímetro do Escopo:</strong> {escopo_resumido}
            </p>
          )}

          {/* Accordion das Especificações Técnicas e Tabela Completa de Itens */}
          {((especificacoes_chave && especificacoes_chave.length > 0) || (valores_extraidos && valores_extraidos.length > 0)) && (
            <div style={{ marginTop: '10px', padding: '8px 10px', backgroundColor: 'var(--color-surface-subtle)', borderRadius: '6px', border: '1px solid var(--color-border)' }}>
              <div style={{ fontWeight: '600', color: 'var(--color-text)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <ListChecks size={14} color="var(--color-primary)" /> Especificações Técnicas & Itens Precificados ({valores_extraidos?.length || especificacoes_chave?.length || 0})
              </div>

              {/* Especificações Chave */}
              {especificacoes_chave && especificacoes_chave.length > 0 && (
                <div style={{ marginBottom: '8px' }}>
                  <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--color-text-secondary)', marginBottom: '2px' }}>
                    Requisitos e Especificações Extraídas:
                  </div>
                  <ul style={{ margin: '0 0 0 16px', padding: 0, color: 'var(--color-text)', fontSize: '11px', lineHeight: '1.4' }}>
                    {especificacoes_chave.map((spec, i) => (
                      <li key={i} style={{ marginBottom: '2px' }}>{spec}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Tabela de Preços Completa */}
              {valores_extraidos && valores_extraidos.length > 0 && (
                <div style={{ marginTop: '6px' }}>
                  <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--color-text-secondary)', marginBottom: '4px' }}>
                    Tabela de Itens e Valores:
                  </div>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '11px' }}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--color-border)', textAlign: 'left', color: 'var(--color-text-muted)' }}>
                        <th style={{ padding: '4px' }}>Descrição do Item</th>
                        <th style={{ padding: '4px' }}>Qtd</th>
                        <th style={{ padding: '4px' }}>Unidade</th>
                        <th style={{ padding: '4px' }}>V. Unitário</th>
                        <th style={{ padding: '4px' }}>V. Total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {valores_extraidos.map((item, idx) => (
                        <tr key={idx} style={{ borderBottom: '1px dashed rgba(255,255,255,0.08)' }}>
                          <td style={{ padding: '4px', fontWeight: '500' }}>{item.descricao || item.descricao_item || '-'}</td>
                          <td style={{ padding: '4px' }}>{item.quantidade || '-'}</td>
                          <td style={{ padding: '4px' }}>{item.unidade || 'un'}</td>
                          <td style={{ padding: '4px', color: '#10b981', fontWeight: '600' }}>
                            {item.valor_unitario ? `R$ ${Number(item.valor_unitario).toLocaleString('pt-BR', { minimumFractionDigits: 2 })}` : '-'}
                          </td>
                          <td style={{ padding: '4px', color: '#10b981', fontWeight: '700' }}>
                            {item.valor_total ? `R$ ${Number(item.valor_total).toLocaleString('pt-BR', { minimumFractionDigits: 2 })}` : '-'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* Citações */}
          {citacoes && citacoes.length > 0 && (
            <div style={{ marginTop: '8px', fontSize: '11px', color: 'var(--color-text-muted)' }}>
              <strong>Referencias / Citações:</strong>
              {citacoes.map((c, i) => (
                <PdfCitation
                  key={i}
                  index={i + 1}
                  trecho={c.trecho}
                  pagina={c.pagina}
                  arquivoUrl={c.arquivo_url}
                />
              ))}
            </div>
          )}

          {isRich && onOpenDrawer && (
            <div style={{ marginTop: '10px', textAlign: 'right' }}>
              <button
                onClick={(e) => { e.stopPropagation(); onOpenDrawer(); }}
                className="codex-pill-btn"
                style={{ padding: '4px 12px', fontSize: '11px' }}
              >
                <ExternalLink size={12} /> Ver Detalhes Completos no Drawer
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SparklesIcon() {
  return (
    <span style={{ color: 'var(--color-primary, #6366f1)', fontSize: '14px' }}>✨</span>
  );
}

