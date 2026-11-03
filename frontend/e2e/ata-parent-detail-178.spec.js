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
