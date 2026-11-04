import { test, expect } from '@playwright/test';

// Exercise the real AtaCard → store → CandidateQueue/PreviewPanel path.
// All HTTP calls are intercepted; no shared backend or provider is contacted.
for (const appearance of ['normal', 'clean']) {
  for (const [placement, width] of [['below', 1440], ['side', 1440], ['below', 390]]) {
    test(`${appearance} ${placement} ${width}px: linked procurement opens its detail`, async ({ page }) => {
      const candidate = {
        id: 7, title: 'Edital original 7', description: 'Aquisição de notebooks',
        orgao_nome: 'Município de Teste', local: 'Imbé/RS',
        numero_controle_pncp: '00394411000109-1-000007/2026',
      };
      const detail = { candidate, metadata: {}, arquivos: [], atas: [], contratos: [],
        items: [{ numeroItem: 1, descricao: 'Notebook original', quantidade: 2, unidadeMedida: 'UN' }] };
      await page.setViewportSize({ width, height: 950 });
      await page.route('**/api/**', route => {
        const url = new URL(route.request().url());
        if (url.pathname.endsWith('/browser')) return route.fulfill({ json: {
          rows: [{ kind: 'edital', candidate_id: 7, title: candidate.title,
            objeto: candidate.description, numero_controle_pncp: candidate.numero_controle_pncp }],
          offset: 50, total: 1, total_candidates: 60, total_atas: 1,
          target: { found: true, hidden_by_filter: false },
        } });
        if (url.pathname.endsWith('/candidate/7')) return route.fulfill({ json: detail });
        return route.fulfill({ json: [] });
      });
      await page.goto('/');
      await page.locator('.codex-header').waitFor();
      await page.evaluate(async ({ appearance, placement, candidate }) => {
        const url = performance.getEntriesByType('resource').map(entry => entry.name)
          .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
        const { useWorkspaceStore } = await import(url);
        useWorkspaceStore.setState({
          activeTab: 'workspace', currentWorkspace: { id: 'parent-detail-178', nome: 'Notebook', modo_operacao: 'pesquisa_precos' },
          candidates: [], browserView: 'atas', browserQuery: '',
          browserRows: [{ kind: 'ata', candidate_id: 7, ata_pncp_id: '00394411000109-1-000007/2026-000001',
            numero_controle_pncp: candidate.numero_controle_pncp, titulo: 'Ata 1',
            parent_summary: { candidate_id: 7, title: candidate.title, base_state: 'fresh' } }],
          browserTotals: { editais: 60, atas: 1, filtered: 1 },
          expandedAtaPncpId: '00394411000109-1-000007/2026-000001',
          ataFilesByKey: {}, candidateSelectionByWorkspace: {},
          hydrationLifecycle: 'idle_complete', isLoadingWorkspace: false, isLoadingBrowser: false,
          workspaceBrowserAppearance: appearance, workspaceDetailPlacement: placement,
          isPreviewOpen: false, selectedCandidateDetail: null,
        });
      }, { appearance, placement, candidate });

      await page.getByRole('button', { name: /Contratação vinculada:/ }).click();
      const panel = page.getByTestId('candidate-preview-panel');
      await expect(panel).toBeVisible();
      await expect(panel).toHaveAttribute('data-detail-placement', placement);
      await expect(panel.getByRole('cell', { name: 'Notebook original', exact: true })).toBeVisible();
      const card = page.locator('#candidate-card-7');
      await expect(card.locator('[data-candidate-title-control]')).toHaveAttribute('aria-expanded', 'true');
      await expect(card).toBeInViewport();
      await expect(page.getByTestId('items-section')).toHaveCount(0);
    });
  }
}

for (const [appearance, placement, width] of [
  ['normal', 'below', 1440], ['clean', 'below', 1440],
  ['normal', 'side', 1440], ['normal', 'below', 390],
]) {
  test(`${appearance} ${placement} ${width}px: sequential Atas keep each linked procurement visible`, async ({ page }) => {
    const targetIds = [15, 29, 47, 56, 57];
    const atas = targetIds.map(id => ({
      kind: 'ata', candidate_id: id, ata_pncp_id: `ata-${id}`,
      numero_ata: `Ata nº ${id}/2026`,
      parent_summary: { candidate_id: id, title: `Edital alvo ${id}`, base_state: 'fresh' },
    }));
    const makeCandidate = (id) => ({
      id,
      title: `Edital alvo ${id}`,
      description: `Objeto ${id}`,
      numero_controle_pncp: `00000000000000-1-${String(id).padStart(6, '0')}/2026`,
    });
    const browserRow = id => ({ ...makeCandidate(id), kind: 'edital', candidate_id: id });
    const firstPage = Array.from({ length: 50 }, (_, index) => browserRow(index + 1));
    const secondPage = Array.from({ length: 50 }, (_, index) => browserRow(index + 51));

    await page.setViewportSize({ width, height: 950 });
    await page.route('**/api/**', route => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/browser')) {
        if (url.searchParams.get('view') === 'atas') {
          return route.fulfill({ json: {
            rows: atas,
            offset: 0,
            total: atas.length,
            total_candidates: 100,
            total_atas: atas.length,
          } });
        }
        const targetId = Number(url.searchParams.get('target_candidate_id'));
        const rows = targetId > 50 ? secondPage : firstPage;
        const offset = targetId > 50 ? 50 : 0;
        return route.fulfill({ json: {
          rows,
          offset,
          total: 100,
          total_candidates: 100,
          total_atas: atas.length,
          target: {
            found: true,
            hidden_by_filter: false,
            position: targetId,
            page_offset: offset,
          },
        } });
      }
      const match = url.pathname.match(/\/candidate\/(\d+)$/);
      if (match) {
        const id = Number(match[1]);
        const candidate = makeCandidate(id);
        return route.fulfill({ json: {
          candidate,
          metadata: {},
          arquivos: [],
          atas: [],
          contratos: [],
          items: [{ numeroItem: 1, descricao: `Item ${id}`, quantidade: 1, unidadeMedida: 'UN' }],
        } });
      }
      return route.fulfill({ json: [] });
    });

    await page.goto('/');
    await page.locator('.codex-header').waitFor();
    await page.evaluate(async ({ atas, appearance, placement }) => {
      const url = performance.getEntriesByType('resource').map(entry => entry.name)
        .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(url);
      useWorkspaceStore.setState({
        activeTab: 'workspace',
        currentWorkspace: { id: 'parent-detail-sequence', nome: 'Água', modo_operacao: 'pesquisa_precos' },
        candidates: [],
        browserView: 'atas',
        browserQuery: '',
        browserOffset: 0,
        browserPageSize: 50,
        browserRows: atas,
        browserTotals: { editais: 100, atas: atas.length, filtered: atas.length },
        expandedAtaPncpId: null,
        ataFilesByKey: {},
        candidateSelectionByWorkspace: {},
        hydrationLifecycle: 'idle_complete',
        isLoadingWorkspace: false,
        isLoadingBrowser: false,
        workspaceBrowserAppearance: appearance,
        workspaceDetailPlacement: placement,
        isPreviewOpen: false,
        selectedCandidateDetail: null,
      });
    }, { atas, appearance, placement });

    const assertTargetInList = async (id) => {
      const target = page.locator(`#candidate-card-${id}`);
      await expect(target).toBeVisible();
      await expect.poll(() => target.evaluate((element) => {
        const list = element.closest('.workspace-browser-list');
        const targetRect = element.getBoundingClientRect();
        const listRect = list.getBoundingClientRect();
        return targetRect.top >= listRect.top && targetRect.bottom <= listRect.bottom;
      })).toBe(true);
    };

    const openAta = async (ataId, candidateId) => {
      const card = page.locator(`.ata-card[data-ata-pncp-id="${ataId}"]`);
      await card.locator('.workspace-browser-title-button').click();
      await card.getByRole('button', { name: /Contratação vinculada:/ }).click();
      await expect(page.getByTestId('candidate-preview-panel')).toBeVisible();
      await expect(page.getByText(`Item ${candidateId}`, { exact: true })).toBeVisible();
      await assertTargetInList(candidateId);
    };

    for (const [index, id] of targetIds.entries()) {
      if (index > 0) {
        await page.locator('.workspace-browser-tabs').getByRole('tab', { name: /Atas/ }).click();
      }
      await expect(page.locator(`.ata-card[data-ata-pncp-id="ata-${id}"]`)).toBeVisible();
      await openAta(`ata-${id}`, id);
      await expect(page.locator('.candidate-queue-toolbar')).toHaveAttribute('data-scroll-hidden', 'false');
    }
  });
}
