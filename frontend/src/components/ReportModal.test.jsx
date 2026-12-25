// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { ReportModal } from './ReportModal';
import { AppStatusNotice } from './AppStatusNotice';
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
  price_evidence: { qualitative: true, observations: [], primary_blockers: [] },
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
      if (url.endsWith('/relatorio/pdfs-emitidos')) return jsonResponse([]);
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
    expect(requests.at(-1).body).toMatchObject({ reference_target_key: targets[0].key });
    expect(requests.at(-1).body).not.toHaveProperty('candidate_ids');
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
      reference_target_key: targets[1].key, format: 'json',
    });
    expect(requests.at(-1).body).not.toHaveProperty('candidate_ids');
    expect(requests.at(-1).body).not.toHaveProperty('research_quantity');
    expect(view.queryByText('R$ 3.200,00')).toBeNull();
  });

  it('uses the registered sample by default and preserves manual observation exclusions', async () => {
    const registered = ['obs-1', 'obs-2', 'obs-3'];
    const selectable = [...registered, 'complementary'];
    respondPreview = async body => {
      const selected = body.report_observation_ids ?? registered;
      return jsonResponse({
        ...preview(targets[0], 3200),
        price_evidence: {
          qualitative: true,
          registered_primary_observation_ids: registered,
          report_selectable_observation_ids: selectable,
          preview_eligible: selected,
          primary_blockers: [],
          observations: [...selectable, 'outside'].map(id => ({
            id, description: id, primary_sample: selected.includes(id),
            primary_exclusion_reason: selectable.includes(id)
              ? (selected.includes(id) ? null : 'excluded_from_report_sample') : 'outside_primary_sample',
          })),
        },
      });
    };
    const view = render(<ReportModal />);
    const first = await view.findByRole('checkbox', { name: 'obs-1' });
    expect(first.checked).toBe(true);
    expect(requests[0].body).not.toHaveProperty('report_observation_ids');
    expect(view.getByRole('checkbox', { name: 'complementary' }).disabled).toBe(false);
    expect(view.getByRole('checkbox', { name: 'complementary' }).checked).toBe(false);
    expect(view.getByRole('checkbox', { name: 'outside' }).disabled).toBe(true);
    fireEvent.click(view.getByRole('checkbox', { name: 'obs-3' }));
    await waitFor(() => expect(requests.at(-1).body.report_observation_ids).toEqual(['obs-1', 'obs-2']));
    await waitFor(() => expect(view.getByRole('checkbox', { name: 'obs-3' }).checked).toBe(false));
    await act(async () => useWorkspaceStore.setState({
      candidates: useWorkspaceStore.getState().candidates.map(candidate => ({ ...candidate })),
    }));
    expect(view.getByRole('checkbox', { name: 'obs-3' }).checked).toBe(false);
    fireEvent.click(view.getByRole('checkbox', { name: 'complementary' }));
    await waitFor(() => expect(requests.at(-1).body.report_observation_ids).toEqual(['obs-1', 'obs-2', 'complementary']));
    fireEvent.click(view.getByRole('button', { name: /Baixar Excel/ }));
    await waitFor(() => expect(requests.at(-1).url).toMatch(/relatorio\/export$/));
    expect(requests.at(-1).body.report_observation_ids).toEqual(['obs-1', 'obs-2', 'complementary']);
    fireEvent.click(view.getByRole('button', { name: /PDF$/ }));
    await waitFor(() => expect(requests.at(-1).body.format).toBe('pdf'));
    expect(requests.at(-1).body.report_observation_ids).toEqual(['obs-1', 'obs-2', 'complementary']);
    fireEvent.click(view.getByRole('button', { name: 'Restaurar seleção registrada' }));
    await waitFor(() => expect(view.getByRole('checkbox', { name: 'obs-3' }).checked).toBe(true));
    expect(view.getByRole('checkbox', { name: 'complementary' }).checked).toBe(false);
    expect(requests.at(-1).body).not.toHaveProperty('report_observation_ids');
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
        primary_blockers: [{ reason: 'missing_indispensable_field' }],
        observations: [{
          id: 'observation-1', description: 'Manutenção mensal documentada',
          comparable_value: 1500, source_unit: 'ANO', comparable_unit: 'MÊS',
          assessment: { qualitative: {
            grau: 'Alta', uso: 'principal', justificativa: 'Mesmo equipamento.',
            justificativa_uso: 'Preço documentado.',
          } },
          transformation: { source_value: 18000, formula: '18000 / 12', rationale: 'Mensalização documentada.' },
          primary_sample: false,
        }],
      },
    });
    const view = render(<ReportModal />);
    await view.findByText('Seleção registrada por alvo');
    expect(view.getByText(/Alta · principal/)).toBeTruthy();
    expect(view.getByText('Mesmo equipamento.')).toBeTruthy();
    expect(view.getByText('Preço documentado.')).toBeTruthy();
    expect(view.getByText(/Justificativa: Mensalização documentada/)).toBeTruthy();
    expect(view.getByText(/Cálculo bloqueado: Falta preencher um dado indispensável/)).toBeTruthy();
    expect(view.getByText('Fora do cálculo atual')).toBeTruthy();
    expect(view.queryByText(/Referências aptas na prévia/)).toBeNull();
    expect(view.queryByText('Apta para a prévia')).toBeNull();
    expect(view.queryByText(/Candidatos para a Amostragem/)).toBeNull();
  });

  it('identifies eligible references independently of the blocked final sample', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], null),
      estatisticas: { quantidade_amostras: 0, media: null, mediana: null },
      estimated_total: null,
      price_evidence: {
        qualitative: true,
        preview_eligible: ['ready'],
        primary_blockers: [{ observation_id: 'blocked', reason: 'duplicate_source' }],
        observations: [
          { id: 'ready', description: 'Referência apta', comparable_value: 1500,
            primary_sample: false, primary_exclusion_reason: 'primary_population_blocked' },
          { id: 'blocked', description: 'Referência duplicada', comparable_value: 2000,
            primary_sample: false, primary_exclusion_reason: 'duplicate_source' },
          { id: 'complementary', description: 'Referência complementar',
            primary_sample: false, primary_exclusion_reason: 'outside_primary_sample' },
        ],
      },
    });
    const view = render(<ReportModal />);
    const eligible = await view.findByText('Apta para a prévia');
    expect(eligible.parentElement.textContent).toContain('Referência apta');
    expect(eligible.parentElement.textContent).toContain('Fora do cálculo atual');
    expect(view.getByText(/Referências aptas na prévia/).textContent).toContain('1');
    const blocked = view.getByText(/Aguardando ajuste: Há mais de uma referência da mesma fonte/);
    expect(blocked.parentElement.textContent).toContain('Referência duplicada');
    expect(view.getByText('Fora da seleção principal').parentElement.textContent).toContain('Referência complementar');
    expect(view.queryByText('Incluída no cálculo')).toBeNull();
    expect(view.queryByText('duplicate_source')).toBeNull();
    expect(view.queryByText(/Total estimado:/)).toBeNull();
  });

  it('shows applied criteria and flags a changed phrase without removing the observation from the sample', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], null),
      analysis_criteria: {
        applied: [{ version: 1, phrases: ['Elevadores com até cinco paradas.'], assessment_ids: ['a1'] }],
        review_observation_ids: ['o1'],
        unknown_assessment_ids: ['a2'],
      },
      price_evidence: {
        qualitative: true,
        observations: [{ id: 'o1', description: 'Referência 1', primary_sample: true }],
        primary_blockers: [],
      },
    });
    const view = render(<ReportModal />);
    expect(await view.findByText(/Elevadores com até cinco paradas/)).toBeTruthy();
    expect(view.getByText(/versão de critérios é desconhecida/)).toBeTruthy();
    expect(view.getByText(/Confira o efeito da mudança de critérios/)).toBeTruthy();
    const pending = view.getByText('Critérios a conferir nesta avaliação.');
    expect(pending.parentElement.textContent).toContain('Incluída no cálculo');
    expect(view.queryByText(/Cálculo bloqueado/)).toBeNull();
  });

  it('renders canonical qualitative empty evidence without legacy samples or fabricated prices', async () => {
    respondPreview = async () => jsonResponse({
      ...preview(targets[0], null),
      estimated_total: null,
      estatisticas: { quantidade_amostras: 0, media: null, mediana: null },
      price_evidence: { qualitative: true, observations: [], primary_blockers: [], preview_eligible: [] },
    });
    const view = render(<ReportModal />);
    await view.findByText('Nenhuma observação de preço registrada para este alvo.');
    expect(view.getByText(/Referências aptas na prévia/).textContent).toContain('0');
    expect(view.queryByText(/Candidatos para a Amostragem/)).toBeNull();
    expect(view.queryByText('R$ 0,00')).toBeNull();
    expect(view.queryByText(/Total estimado:/)).toBeNull();
  });

  it('shows a single global download failure after switching workspaces', async () => {
    const regularFetch = fetch.getMockImplementation();
    let resolveDownload;
    fetch.mockImplementation(async (url, options) => {
      if (url.endsWith('/pdfs-emitidos/report-1/download')) {
        return new Promise(resolve => { resolveDownload = resolve; });
      }
      if (url.endsWith('/workspace-1/relatorio/pdfs-emitidos')) {
        return jsonResponse([{ id: 'report-1', filename: 'Pesquisa A.pdf', workspace_id: 'workspace-1' }]);
      }
      return regularFetch(url, options);
    });
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-1', nome: 'Pesquisa A' } });
    const view = render(<><AppStatusNotice /><ReportModal /></>);
    fireEvent.click(await view.findByRole('button', { name: 'Baixar original' }));
    await waitFor(() => expect(resolveDownload).toBeTypeOf('function'));
    act(() => {
      useWorkspaceStore.getState().setReportModalOpen(false);
      useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-2', nome: 'Pesquisa B' } });
    });
    await act(async () => resolveDownload({
      ok: false, json: async () => ({ detail: 'Arquivo indisponível' }),
    }));
    expect(view.getAllByRole('alert')).toHaveLength(1);
    expect(view.getByRole('alert').textContent).toBe('Falha ao baixar “Pesquisa A.pdf” (workspace “Pesquisa A”): Arquivo indisponível');
    expect(useWorkspaceStore.getState().issuedReportHistoryError).toBeNull();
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
