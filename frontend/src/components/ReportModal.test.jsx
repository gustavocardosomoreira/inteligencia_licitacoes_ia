// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { ReportModal } from './ReportModal';
import { useWorkspaceStore } from '../store/workspaceStore';

const initialState = useWorkspaceStore.getState();
const targets = [
  { key: 'rev-1:item:1', description: 'Manutenção dos elevadores', unit: 'MÊS/CONJUNTO', quantity: 30, included: true },
  { key: 'rev-1:item:2', description: 'Limpeza predial', unit: 'm²', quantity: null, included: true },
  { key: 'rev-1:item:3', description: 'Item excluído', unit: 'UN', quantity: 1, included: false },
];
const jsonResponse = data => ({ ok: true, json: async () => data });
const preview = (target, price) => ({
  workspace_id: 'workspace-1', reference_target_key: target.key, reference_target: target,
  estatisticas: { quantidade_amostras: 1, media: price, mediana: price },
  collection: { below_minimum: true, direct_observations: 1, minimum_direct_observations: 3, target_direct_observations: 5 },
  limitation: 'Amostra insuficiente: 1 observação, mínimo de 3.',
  research_quantity: target.quantity, estimated_total: target.quantity ? 96000 : null,
  sintese_executiva: `Síntese: ${target.description}`, parecer_tecnico_auditavel: 'Pesquisa em andamento.',
});

describe('ReportModal confirmed research targets', () => {
  let requests;
  let respondPreview;

  beforeEach(() => {
    requests = [];
    respondPreview = body => Promise.resolve(jsonResponse(preview(
      body.reference_target_key === targets[1].key ? targets[1] : targets[0],
      body.reference_target_key === targets[1].key ? 12 : 3200,
    )));
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      if (url.endsWith('/price-evidence/targets')) {
        return jsonResponse({ status: 'sucesso', referential_revision: 'rev-1', targets });
      }
      const body = JSON.parse(options.body);
      requests.push({ url, body });
      if (url.endsWith('/relatorio/export')) return { ok: true, blob: async () => new Blob(['{}']) };
      if (url.endsWith('/relatorio/preview')) return respondPreview(body);
      throw new Error(`Unexpected request: ${url}`);
    }));
    vi.stubGlobal('alert', vi.fn());
    window.URL.createObjectURL = vi.fn(() => 'blob:report');
    window.URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    useWorkspaceStore.setState({
      ...initialState, currentWorkspace: { id: 'workspace-1' }, isReportModalOpen: true,
      candidates: [
        { id: 1, title: 'Priorizado', user_disposition: 'prioritized', semantic_triage: 'MATCH' },
        { id: 2, title: 'Excluído', user_disposition: 'excluded', semantic_triage: 'MATCH' },
        { id: 3, title: 'Revisão automática', user_disposition: 'neutral', semantic_triage: 'DISCARD' },
      ],
    });
  });

  afterEach(() => {
    cleanup();
    useWorkspaceStore.getState().setReportModalOpen(false);
    useWorkspaceStore.setState(initialState);
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('defaults to a confirmed target, switches without stale prices and exports that target', async () => {
    const view = render(<ReportModal />);
    const select = await view.findByLabelText('Alvo da pesquisa');
    await waitFor(() => expect(view.getAllByText('R$ 3.200,00')).toHaveLength(2));
    expect(select.value).toBe(targets[0].key);
    expect(view.getByText('Quantidade confirmada no Referencial')).toBeTruthy();
    expect(view.getByText('30')).toBeTruthy();
    expect(view.getByText(/Unidade do alvo: MÊS\/CONJUNTO/)).toBeTruthy();
    expect(view.getByText(/Amostra insuficiente: 1 observação/)).toBeTruthy();
    expect(requests.at(-1).body).toMatchObject({ candidate_ids: [1, 3], reference_target_key: targets[0].key });
    expect(requests.at(-1).body).not.toHaveProperty('research_quantity');

    let resolveSecond;
    respondPreview = () => new Promise(resolve => { resolveSecond = resolve; });
    fireEvent.change(select, { target: { value: targets[1].key } });
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(true);
    await waitFor(() => expect(resolveSecond).toBeTypeOf('function'));
    await act(async () => resolveSecond(jsonResponse(preview(targets[1], 12))));
    await waitFor(() => expect(view.getAllByText('R$ 12,00')).toHaveLength(2));
    expect(view.getByText('não informada')).toBeTruthy();
    await waitFor(() => expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(false));
    fireEvent.click(view.getByRole('button', { name: /JSON/ }));
    await waitFor(() => expect(requests.at(-1).url).toMatch(/relatorio\/export$/));
    expect(requests.at(-1).body).toMatchObject({
      reference_target_key: targets[1].key, candidate_ids: [1, 3], format: 'json',
    });
    expect(requests.at(-1).body).not.toHaveProperty('research_quantity');
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
  });

  it('waits for the default candidate selection before issuing the first preview', async () => {
    render(<ReportModal />);

    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(requests[0].body.candidate_ids).toEqual([1, 3]);
    expect(requests.some(request => request.body.candidate_ids?.length === 0)).toBe(false);
  });

  it('preserves manual sample exclusions when the workspace refreshes its candidate list', async () => {
    useWorkspaceStore.setState({ candidates: Array.from({ length: 5 }, (_, i) => ({
      id: i + 1, title: `Fonte ${i + 1}`, user_disposition: 'neutral',
    })) });
    const view = render(<ReportModal />);
    await waitFor(() => expect(view.getByRole('button', { name: /PDF/ }).disabled).toBe(false));
    fireEvent.click(view.getAllByRole('checkbox')[4]);
    await waitFor(() => expect(requests.at(-1).body.candidate_ids).toEqual([1, 2, 3, 4]));
    await act(async () => useWorkspaceStore.setState({
      candidates: useWorkspaceStore.getState().candidates.map(candidate => ({ ...candidate })),
    }));
    expect(view.getAllByRole('checkbox')[4].checked).toBe(false);
    await waitFor(() => expect(view.getByRole('button', { name: /PDF/ }).disabled).toBe(false));
    fireEvent.click(view.getByRole('button', { name: /PDF/ }));
    await waitFor(() => expect(requests.at(-1).url).toMatch(/relatorio\/export$/));
    expect(requests.at(-1).body.candidate_ids).toEqual([1, 2, 3, 4]);
  });

  it('shows an unavailable state instead of zero-valued statistics when there is no admitted price evidence', async () => {
    respondPreview = async body => jsonResponse({
      ...preview(targets[0], 0),
      reference_target_key: body.reference_target_key,
      estatisticas: {
        quantidade_amostras: 0,
        media: 0,
        mediana: 0,
        percentil_25: 0,
        percentil_75: 0,
      },
      collection: {
        below_minimum: true,
        direct_observations: 0,
        minimum_direct_observations: 3,
        target_direct_observations: 5,
      },
    });

    const view = render(<ReportModal />);

    await view.findByText('Relatório Art. 23 indisponível');
    expect(view.queryByText('Amostras Válidas')).toBeNull();
    expect(view.queryByText('Síntese: Manutenção dos elevadores')).toBeNull();
    expect(view.queryByText('Amostra insuficiente')).toBeNull();
    expect(view.queryByText('Preço de Referência Escolhido:')).toBeNull();
    expect(view.queryByText(/Observações \/ Notas Adicionais/)).toBeNull();
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(true);
    expect(view.getByRole('button', { name: /PDF/ }).disabled).toBe(true);
    expect(view.getByRole('button', { name: /Baixar Excel/ }).disabled).toBe(true);
  });

  it('keeps the newest target visible when an older preview resolves later', async () => {
    const pending = new Map();
    respondPreview = body => new Promise(resolve => pending.set(body.reference_target_key, resolve));
    const view = render(<ReportModal />);
    await waitFor(() => expect(pending.has(targets[0].key)).toBe(true));
    fireEvent.change(view.getByLabelText('Alvo da pesquisa'), { target: { value: targets[1].key } });
    await waitFor(() => expect(pending.has(targets[1].key)).toBe(true));
    await act(async () => pending.get(targets[1].key)(jsonResponse(preview(targets[1], 12))));
    await waitFor(() => expect(view.getAllByText('R$ 12,00')).toHaveLength(2));
    await act(async () => pending.get(targets[0].key)(jsonResponse(preview(targets[0], 3200))));
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(false);
  });

  it('shows the recorded qualitative selection and blockers without substituting a candidate sample', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], null),
      estatisticas: { quantidade_amostras: 0, media: null, mediana: null },
      price_evidence: {
        qualitative: true,
        primary_blockers: [{ reason: 'acceptance_pending' }],
        observations: [{
          id: 'observation-1', description: 'Manutenção mensal documentada',
          comparable_value: 1500, source_unit: 'ANO', comparable_unit: 'MÊS',
          assessment: { qualitative: {
            grau: 'Alta', uso: 'principal', justificativa: 'Mesmo equipamento.',
            justificativa_uso: 'Preço documentado.',
          } },
          transformation: { source_value: 18000, formula: '18000 / 12', statistical_admission_state: 'pending' },
          primary_sample: false,
        }],
      },
    });
    const view = render(<ReportModal />);
    await view.findByText('Seleção registrada por alvo');
    expect(view.getByText(/Alta · principal/)).toBeTruthy();
    expect(view.getByText('Mesmo equipamento.')).toBeTruthy();
    expect(view.getByText('Preço documentado.')).toBeTruthy();
    expect(view.getByText(/Aceite pendente/)).toBeTruthy();
    expect(view.getByText(/Cálculo bloqueado: acceptance_pending/)).toBeTruthy();
    expect(view.getByText('Fora do cálculo atual')).toBeTruthy();
    expect(view.queryByText(/Candidatos para a Amostragem/)).toBeNull();
  });

  it('renders canonical qualitative empty evidence without legacy samples or fabricated prices', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], null),
      estimated_total: null,
      estatisticas: { quantidade_amostras: 0, media: null, mediana: null },
      price_evidence: { qualitative: true, observations: [], primary_blockers: [] },
    });
    const view = render(<ReportModal />);
    await view.findByText('Nenhuma observação de preço registrada para este alvo.');
    expect(view.queryByText(/Candidatos para a Amostragem/)).toBeNull();
    expect(view.queryByText('R$ 0,00')).toBeNull();
    expect(view.queryByText(/Total estimado:/)).toBeNull();
  });

  it('shows a preview error and keeps export disabled until the selected target can be retried', async () => {
    const view = render(<ReportModal />);
    await waitFor(() => expect(view.getAllByText('R$ 3.200,00')).toHaveLength(2));
    respondPreview = async () => ({ ok: false, json: async () => ({ detail: 'Falha ao carregar o alvo' }) });
    fireEvent.change(view.getByLabelText('Alvo da pesquisa'), { target: { value: targets[1].key } });
    await view.findByText('Falha ao carregar o alvo');
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(true);
    respondPreview = async () => jsonResponse(preview(targets[1], 12));
    fireEvent.click(view.getByRole('button', { name: 'Tentar novamente' }));
    await waitFor(() => expect(view.getAllByText('R$ 12,00')).toHaveLength(2));
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(false);
  });

  it('shows a target loading error without issuing an unfiltered preview', async () => {
    fetch.mockRejectedValueOnce(new Error('Falha ao carregar alvos'));
    const view = render(<ReportModal />);
    await view.findByText('Falha ao carregar alvos');
    expect(requests).toEqual([]);
    expect(view.getByRole('button', { name: /JSON/ }).disabled).toBe(true);
    fireEvent.click(view.getByRole('button', { name: 'Tentar novamente' }));
    await waitFor(() => expect(view.getAllByText('R$ 3.200,00')).toHaveLength(2));
  });

  it('shows minimum-with-limitation and export errors from the server', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], 3200),
      collection: { below_minimum: false, minimum_met: true, target_met: false, limitation_required: true,
        direct_observations: 3, minimum_direct_observations: 3, target_direct_observations: 5 },
      limitation: 'A amostra contém três fontes e não atingiu a meta de cinco.',
    });
    const view = render(<ReportModal />);
    await view.findByText('Mínimo atingido com limitação');
    await view.findByText('A amostra contém três fontes e não atingiu a meta de cinco.');
    fetch.mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Serviço de exportação indisponível' }) });
    fireEvent.click(view.getByRole('button', { name: /JSON/ }));
    await view.findByText(/Falha ao exportar relatório: Serviço de exportação indisponível/);
  });

  it('ignores a preview from the former workspace even if its target key is identical', async () => {
    let resolveOld;
    respondPreview = () => new Promise(resolve => { resolveOld = resolve; });
    const view = render(<ReportModal />);
    await waitFor(() => expect(resolveOld).toBeTypeOf('function'));
    respondPreview = async () => jsonResponse({ ...preview(targets[0], 6400), workspace_id: 'workspace-2' });
    act(() => useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-2' } }));
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    await waitFor(() => expect(view.getAllByText('R$ 6.400,00')).toHaveLength(2));
    await act(async () => resolveOld(jsonResponse(preview(targets[0], 3200))));
    expect(view.getAllByText('R$ 6.400,00')).toHaveLength(2);
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    fireEvent.click(view.getByRole('button', { name: /JSON/ }));
    await waitFor(() => expect(requests.at(-1).url).toMatch(/workspace-2\/relatorio\/export$/));
  });

  it('discards pending previews when closed and reopened', async () => {
    let resolveOld;
    respondPreview = () => new Promise(resolve => { resolveOld = resolve; });
    const view = render(<ReportModal />);
    await waitFor(() => expect(resolveOld).toBeTypeOf('function'));
    act(() => useWorkspaceStore.getState().setReportModalOpen(false));
    respondPreview = async () => jsonResponse(preview(targets[0], 6400));
    act(() => useWorkspaceStore.getState().setReportModalOpen(true));
    await waitFor(() => expect(view.getAllByText('R$ 6.400,00')).toHaveLength(2));
    await act(async () => resolveOld(jsonResponse(preview(targets[0], 3200))));
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
    expect(view.getAllByText('R$ 6.400,00')).toHaveLength(2);
  });

  it('keeps the report dialog present for its closing transition before releasing the modal state', () => {
    vi.useFakeTimers();
    render(<ReportModal />);

    const dialog = document.querySelector('.report-modal');
    fireEvent.click(document.querySelector('.report-modal-close'));

    expect(dialog.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(180));
    expect(document.querySelector('[role="dialog"]')).toBeNull();
  });

  it('closes immediately when reduced motion is enabled', () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn(() => ({ matches: true }));

    try {
      render(<ReportModal />);
      fireEvent.click(document.querySelector('.report-modal-close'));

      expect(useWorkspaceStore.getState().isReportModalOpen).toBe(false);
      expect(document.querySelector('[role="dialog"]')).toBeNull();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });
});
