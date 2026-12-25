// @vitest-environment jsdom
import React from 'react';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { WorkspaceStatisticsPanel } from './WorkspaceStatisticsPanel';

describe('WorkspaceStatisticsPanel', () => {
  afterEach(() => cleanup());

  it('preserves the distribution and calculates metrics for the selected range', () => {
    const rows = [
      { candidate_id: 1, valor_homologado: 100, valor_estimado: 120 },
      { candidate_id: 2, valor_estimado: 200 },
      { candidate_id: 3, valor_homologado: 12_000 },
    ];
    const select = vi.fn();
    const { rerender } = render(<WorkspaceStatisticsPanel view="editais" rows={rows} onPriceRangeChange={select} />);
    const distribution = within(screen.getByRole('region', { name: 'Distribuição dos valores' }));
    const low = distribution.getByRole('button', { name: 'Acima de R$ 0 até R$ 10 mil: 2 editais' });
    fireEvent.click(low);
    expect(select).toHaveBeenLastCalledWith('10k');

    rerender(<WorkspaceStatisticsPanel view="editais" rows={rows} activeRange="10k" onPriceRangeChange={select} />);
    expect(low.getAttribute('aria-pressed')).toBe('true');
    expect(distribution.getByRole('button', { name: 'Acima de R$ 10 mil até R$ 100 mil: 1 edital' })).toBeDefined();
    expect(screen.getByText('Mediana').parentElement.textContent).toMatch(/R\$\s*150,00/);
    fireEvent.click(screen.getByRole('button', { name: 'Limpar faixa' }));
    expect(select).toHaveBeenLastCalledWith(null);
  });

  it('shows exclusions and omits the chart when the page has no values', () => {
    render(<WorkspaceStatisticsPanel view="editais" rows={[{ valor_homologado: 500, sigiloso: true }, {}]} />);
    expect(screen.getByRole('status').textContent).toContain('Sem valores disponíveis');
    expect(screen.getByText('Valor sigiloso').parentElement.textContent).toBe('Valor sigiloso1');
    expect(screen.getByText('Sem valor').parentElement.textContent).toBe('Sem valor1');
    expect(screen.queryByRole('region', { name: 'Distribuição dos valores' })).toBeNull();
  });
});
