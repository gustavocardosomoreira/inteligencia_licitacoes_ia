// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { ReportModal } from './ReportModal';
import { useWorkspaceStore } from '../store/workspaceStore';

describe('ReportModal candidate decision semantics', () => {
  const fetchReportPreview = vi.fn();

  afterEach(() => cleanup());

  beforeEach(() => {
    fetchReportPreview.mockReset();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      isReportModalOpen: true,
      candidates: [
        { id: 1, title: 'Priorizado', user_disposition: 'prioritized', semantic_triage: 'MATCH' },
        { id: 2, title: 'Excluído', user_disposition: 'excluded', semantic_triage: 'MATCH' },
        { id: 3, title: 'Revisão automática', user_disposition: 'neutral', semantic_triage: 'DISCARD' },
      ],
      fetchReportPreview,
      reportPreviewData: null,
      reportPreviewError: null,
      isFetchingReportPreview: false,
      exportReport: vi.fn(),
      setReportModalOpen: vi.fn(),
    });
  });

  it('omits only reversible user exclusions from the default report sample', async () => {
    render(<ReportModal />);

    await waitFor(() => {
      expect(fetchReportPreview).toHaveBeenCalledWith([1, 3], 'mediana', '', null);
    });
  });

  it('sends the research quantity separately from collected observation quantities', async () => {
    const { getByLabelText } = render(<ReportModal />);

    fireEvent.change(getByLabelText('Quantidade requerida da pesquisa'), {
      target: { value: '25' },
    });

    await waitFor(() => {
      expect(fetchReportPreview).toHaveBeenLastCalledWith([1, 3], 'mediana', '', 25);
    });
  });

  it('shows an unavailable state instead of zero statistics when there is no price research', async () => {
    useWorkspaceStore.setState({
      reportPreviewData: null,
      reportPreviewError: 'Nenhuma observação de preço admitida para a revisão ativa.',
    });

    const { getByText, queryByText, getByRole } = render(<ReportModal />);

    expect(getByText('Relatório Art. 23 indisponível')).toBeTruthy();
    expect(getByText('Nenhuma observação de preço admitida para a revisão ativa.')).toBeTruthy();
    expect(queryByText('Amostras Válidas')).toBeNull();

    await waitFor(() => {
      expect(getByRole('button', { name: /JSON/i }).disabled).toBe(true);
      expect(getByRole('button', { name: /PDF/i }).disabled).toBe(true);
      expect(getByRole('button', { name: /Baixar Excel/i }).disabled).toBe(true);
    });
  });

  it('renders real statistics and enables export when admitted price evidence exists', async () => {
    useWorkspaceStore.setState({
      reportPreviewData: {
        estatisticas: {
          quantidade_amostras: 5,
          media: 669.1,
          mediana: 628,
          percentil_25: 582.5,
          percentil_75: 720,
          desvio_padrao: 198,
          referencia_recomendada: 628,
        },
        price_evidence: { collection: { direct_observations: 5 } },
        sintese_executiva: 'Síntese baseada em evidências revisionadas.',
        parecer_tecnico_auditavel: 'Parecer baseado em evidências revisionadas.',
      },
      reportPreviewError: null,
    });

    const { getByText, getByRole } = render(<ReportModal />);

    expect(getByText('Amostras Válidas')).toBeTruthy();
    expect(getByText('5')).toBeTruthy();
    expect(getByText('R$ 628,00')).toBeTruthy();

    await waitFor(() => {
      expect(getByRole('button', { name: /JSON/i }).disabled).toBe(false);
      expect(getByRole('button', { name: /PDF/i }).disabled).toBe(false);
      expect(getByRole('button', { name: /Baixar Excel/i }).disabled).toBe(false);
    });
  });
});
