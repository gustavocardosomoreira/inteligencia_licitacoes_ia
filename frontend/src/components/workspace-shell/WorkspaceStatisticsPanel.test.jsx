// @vitest-environment jsdom
import React from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { WorkspaceStatisticsPanel } from './WorkspaceStatisticsPanel';

describe('WorkspaceStatisticsPanel', () => {
  afterEach(() => cleanup());

  it('renders a simple distribution map from the same visible Editais sample', () => {
    render(<WorkspaceStatisticsPanel
      view="editais"
      rows={[
        { candidate_id: 1, valor_homologado: 100, valor_estimado: 120, sigiloso: false },
        { candidate_id: 2, valor_homologado: null, valor_estimado: 200, sigiloso: false },
        { candidate_id: 3, valor_homologado: 300, valor_estimado: 320, sigiloso: false },
      ]}
    />);

    expect(screen.getByRole('img', { name: 'Distribuição dos valores da lista visível' })).toBeDefined();
    expect(screen.getAllByLabelText(/^Valor da amostra:/)).toHaveLength(3);
    expect(screen.getByLabelText(/^Mediana da amostra: R\$.*200,00$/)).toBeDefined();
  });
});
