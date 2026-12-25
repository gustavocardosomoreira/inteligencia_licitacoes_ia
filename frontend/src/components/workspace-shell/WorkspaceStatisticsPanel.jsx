import React, { lazy, Suspense, useRef } from 'react';
import { computeVisibleEditalStatistics, countEditalPriceRanges, editalPriceRange } from './workspaceStatistics';
import './WorkspaceStatisticsPanel.css';

const WorkspacePriceRangeChart = lazy(() => import('./WorkspacePriceRangeChart'));
const currency = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const percent = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
const panelLabel = 'Estatísticas da lista visível';

function Statistic({ label, value, className }) {
  return <div className={className}><dt>{label}</dt><dd>{currency.format(value)}</dd></div>;
}

function PriceDistribution({ ranges, activeRange, onPriceRangeChange, activeButton }) {
  return (
    <section className="workspace-stats-section" aria-label="Distribuição dos valores">
      <h3>Distribuição dos valores</h3>
      <p className="workspace-stats-description">
        {activeRange ? 'Página antes do filtro por faixa.' : 'Selecione uma faixa para filtrar esta página.'}
      </p>
      <div className="workspace-stats-chart" data-rail-interactive>
        <div className="workspace-stats-range-buttons">
          {ranges.map(range => (
            <button
              key={range.id}
              ref={activeRange === range.id ? activeButton : undefined}
              type="button"
              aria-label={`${range.description}: ${range.count} ${range.count === 1 ? 'edital' : 'editais'}`}
              title={range.description}
              aria-pressed={activeRange === range.id}
              disabled={!range.count}
              onClick={() => onPriceRangeChange(range.id)}
            >{range.label}</button>
          ))}
        </div>
        <Suspense fallback={null}>
          <WorkspacePriceRangeChart ranges={ranges} activeRange={activeRange} onPriceRangeChange={onPriceRangeChange} />
        </Suspense>
        <div className="workspace-stats-range-counts" aria-hidden="true">
          {ranges.map(range => <span key={range.id}>{range.count}</span>)}
        </div>
      </div>
    </section>
  );
}

export function WorkspaceStatisticsPanel({ view, rows = [], loading = false, activeRange = null, onPriceRangeChange = () => {} }) {
  const activeButton = useRef(null);
  if (loading || view === 'atas') {
    return (
      <section className="workspace-stats" aria-label={panelLabel}>
        {loading ? <p className="workspace-stats-description" role="status">Atualizando a lista visível…</p> : (
          <div className="workspace-stats-empty" role="status">
            <strong>Sem estatística de valor para Atas.</strong>
            <span>As linhas de Ata não têm uma base de preço própria para este resumo.</span>
          </div>
        )}
      </section>
    );
  }

  const selectedRows = activeRange ? rows.filter(row => editalPriceRange(row) === activeRange) : rows;
  const stats = computeVisibleEditalStatistics(selectedRows);
  const ranges = countEditalPriceRanges(rows).filter(range => range.id !== 'negative' || range.count > 0);
  const homologatedShare = stats.n ? stats.homologatedCount / stats.n : 0;
  const estimatedShare = stats.n ? stats.estimatedCount / stats.n : 0;

  return (
    <section className="workspace-stats" aria-label={panelLabel}>
      <div className="workspace-stats-scope">
        <span aria-live="polite">{activeRange ? 'FAIXA SELECIONADA' : 'LISTA VISÍVEL'}</span>
        {activeRange && <button type="button" className="workspace-stats-clear" onClick={() => {
          activeButton.current?.focus({ preventScroll: true });
          onPriceRangeChange(null);
        }}>Limpar faixa</button>}
      </div>
      {stats.n > 0 ? (
        <dl className="workspace-stats-summary">
          <Statistic label="Mediana" value={stats.median} className="workspace-stats-featured" />
          <Statistic label="Média" value={stats.mean} />
          <Statistic label="Menor valor" value={stats.min} />
          <Statistic label="Maior valor" value={stats.max} />
        </dl>
      ) : (
        <div className="workspace-stats-empty" role="status">
          <strong>Sem valores disponíveis nesta página.</strong>
          <span>Valores sigilosos ou ausentes ficam fora do resumo.</span>
        </div>
      )}
      <p className="workspace-stats-sample"><strong>{stats.n}</strong> {stats.n === 1 ? 'edital com valor' : 'editais com valor'}</p>
      {ranges.some(range => range.count > 0) && (
        <PriceDistribution ranges={ranges} activeRange={activeRange} onPriceRangeChange={onPriceRangeChange} activeButton={activeButton} />
      )}
      {stats.n > 0 && (
        <section className="workspace-stats-section">
          <h3>Origem dos valores</h3>
          <div className="workspace-stats-source-bar" aria-hidden="true">
            <span className="source-homologated" style={{ flexGrow: homologatedShare }} />
            <span className="source-estimated" style={{ flexGrow: estimatedShare }} />
          </div>
          <dl className="workspace-stats-source">
            <div><dt><i className="source-homologated" aria-hidden="true" /> Homologados</dt><dd>{stats.homologatedCount} ({percent.format(homologatedShare)})</dd></div>
            <div><dt><i className="source-estimated" aria-hidden="true" /> Estimados</dt><dd>{stats.estimatedCount} ({percent.format(estimatedShare)})</dd></div>
          </dl>
        </section>
      )}
      {(stats.secretCount > 0 || stats.missingCount > 0) && (
        <section className="workspace-stats-section">
          <h3>Fora do cálculo</h3>
          <dl className="workspace-stats-source">
            <div><dt>Valor sigiloso</dt><dd>{stats.secretCount}</dd></div>
            <div><dt>Sem valor</dt><dd>{stats.missingCount}</dd></div>
          </dl>
        </section>
      )}
      <p className="workspace-stats-note">Resumo da lista. A comparabilidade e o preço de referência são definidos na análise da pesquisa.</p>
    </section>
  );
}
