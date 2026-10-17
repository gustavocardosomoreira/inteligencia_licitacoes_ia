import React from 'react';
import { computeVisibleEditalStatistics, visibleEditalValues } from './workspaceStatistics';

const currencyFormatter = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'BRL',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatCurrency(value) {
  return currencyFormatter.format(value);
}

function countLabel(count, singular, plural) {
  return `${count} ${count === 1 ? singular : plural}`;
}

function valuePosition(value, min, max) {
  if (min === max) return 50;
  return ((value - min) / (max - min)) * 100;
}

export function WorkspaceStatisticsPanel({ view, rows, loading = false }) {
  if (loading) {
    return (
      <section className="workspace-stats" aria-label="Estatísticas da lista visível">
        <span className="workspace-stats-eyebrow">LISTA VISÍVEL</span>
        <p className="workspace-stats-description" role="status">
          Atualizando a lista visível…
        </p>
      </section>
    );
  }

  if (view === 'atas') {
    return (
      <section className="workspace-stats" aria-label="Estatísticas da lista visível">
        <span className="workspace-stats-eyebrow">LISTA VISÍVEL</span>
        <p className="workspace-stats-description">
          Heurística simples sobre a lista. Sem LLM e sem afirmar comparabilidade.
        </p>
        <div className="workspace-stats-empty" role="status">
          <strong>Sem estatística de valor para Atas.</strong>
          <span>
            A linha de Ata não traz uma base de preço própria confiável para este resumo. O valor da contratação vinculada não é misturado aqui.
          </span>
        </div>
      </section>
    );
  }

  const stats = computeVisibleEditalStatistics(rows);
  const values = visibleEditalValues(rows);
  const excluded = [
    stats.secretCount > 0
      ? countLabel(stats.secretCount, 'linha sigilosa excluída', 'linhas sigilosas excluídas')
      : null,
    stats.missingCount > 0
      ? countLabel(stats.missingCount, 'linha sem valor', 'linhas sem valor')
      : null,
  ].filter(Boolean).join(' · ');

  return (
    <section className="workspace-stats" aria-label="Estatísticas da lista visível">
      <span className="workspace-stats-eyebrow">LISTA VISÍVEL</span>
      <p className="workspace-stats-description">
        Heurística simples sobre a lista. Sem LLM e sem afirmar comparabilidade.
      </p>

      <div className="workspace-stats-sample">
        <strong>Amostra n = {stats.n}</strong>
        <span>
          {countLabel(stats.homologatedCount, 'valor homologado', 'valores homologados')}
          {' · '}
          {countLabel(stats.estimatedCount, 'valor estimado', 'valores estimados')}
        </span>
        {excluded && <small>{excluded}</small>}
      </div>

      {stats.n === 0 ? (
        <div className="workspace-stats-empty" role="status">
          <strong>Sem valores disponíveis nesta lista visível.</strong>
          <span>Linhas sigilosas e registros sem valor ficam fora da amostra.</span>
        </div>
      ) : (
        <>
          <dl className="workspace-stats-grid">
            <div><dt>Média</dt><dd>{formatCurrency(stats.mean)}</dd></div>
            <div><dt>Mediana</dt><dd>{formatCurrency(stats.median)}</dd></div>
            <div><dt>Menor</dt><dd>{formatCurrency(stats.min)}</dd></div>
            <div><dt>Maior</dt><dd>{formatCurrency(stats.max)}</dd></div>
          </dl>
          <div
            className="workspace-stats-distribution"
            role="img"
            aria-label="Distribuição dos valores da lista visível"
          >
            <div className="workspace-stats-axis" aria-hidden="true" />
            {values.map((value, index) => (
              <span
                key={`${value}-${index}`}
                className="workspace-stats-point"
                style={{ left: `${valuePosition(value, stats.min, stats.max)}%` }}
                aria-label={`Valor da amostra: ${formatCurrency(value)}`}
              />
            ))}
            <span
              className="workspace-stats-median"
              style={{ left: `${valuePosition(stats.median, stats.min, stats.max)}%` }}
              aria-label={`Mediana da amostra: ${formatCurrency(stats.median)}`}
            />
            <span className="workspace-stats-min" aria-hidden="true">{formatCurrency(stats.min)}</span>
            <span className="workspace-stats-max" aria-hidden="true">{formatCurrency(stats.max)}</span>
          </div>
          <div className="workspace-stats-note">
            <strong>Resumo da lista, não similaridade.</strong>
            <span>Cada Edital contribui com o valor homologado quando disponível; na ausência dele, usa-se o estimado.</span>
          </div>
        </>
      )}
    </section>
  );
}
