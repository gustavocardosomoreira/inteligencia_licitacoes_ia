import { test, expect } from '@playwright/test';

// The approved header omits the redundant active-workspace link while already
// inside it. Keep the navigation action when coming from Home/Configuration.
async function enterWorkspace(page) {
  if (await page.getByTestId('workspace-shell').isVisible()) return;
  await page.getByRole('button', { name: 'Workspace Ativo' }).click();
}

async function updateWorkspaceStore(page, nextState) {
  return page.evaluate(async (patch) => {
    const storeUrl = performance.getEntriesByType('resource')
      .map((entry) => entry.name)
      .find((name) => {
        try {
          return new URL(name).pathname.endsWith('/src/store/workspaceStore.js');
        } catch {
          return false;
        }
      });
    if (!storeUrl) throw new Error('Loaded workspace store module was not found');
    const { useWorkspaceStore } = await import(storeUrl);
    useWorkspaceStore.setState(patch);
    const state = useWorkspaceStore.getState();
    return {
      activeTab: state.activeTab,
      workspaceId: state.currentWorkspace?.id,
      previewOpen: state.isPreviewOpen,
      expandedCandidateId: state.expandedCandidateId,
    };
  }, nextState);
}

function captureAnimationOnAttribute(page, selector, attribute, expectedValue) {
  return page.evaluate(({ selector, attribute, expectedValue }) => new Promise((resolve, reject) => {
    const element = document.querySelector(selector);
    if (!element) {
      reject(new Error(`No element found for animation capture: ${selector}`));
      return;
    }
    const observer = new MutationObserver(() => {
      if (element.getAttribute(attribute) !== expectedValue) return;
      requestAnimationFrame(() => {
        window.clearTimeout(timeout);
        observer.disconnect();
        resolve(element.getAnimations().map(animation => animation.animationName).filter(Boolean));
      });
    });
    const timeout = window.setTimeout(() => {
      observer.disconnect();
      resolve([]);
    }, 1000);
    observer.observe(element, { attributes: true, attributeFilter: [attribute] });
  }), { selector, attribute, expectedValue });
}

function captureAnimationOnMount(page, selector) {
  return page.evaluate(({ selector }) => new Promise((resolve) => {
    let settled = false;
    let observer;
    const finish = (names) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timeout);
      observer?.disconnect();
      resolve(names);
    };
    const inspect = () => {
      const element = document.querySelector(selector);
      if (!element) return;
      requestAnimationFrame(() => finish(
        element.getAnimations().map(animation => animation.animationName).filter(Boolean),
      ));
    };
    const timeout = window.setTimeout(() => finish([]), 1000);
    observer = new MutationObserver(inspect);
    observer.observe(document.body, { childList: true, subtree: true });
    inspect();
  }), { selector });
}

// Metadata and file ownership checked against the public PNCP APIs on 2026-11-02.
// Keep this deterministic: this presentation check must not depend on PNCP uptime.
for (const appearance of ['normal', 'clean']) {
  test(`PNCP entity files stay compact and associated in ${appearance} detail`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.route('**/api/**', route => route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }));
    await page.goto('/');
    const purchaseId = '05288790000176-1-000237/2024';
    const atas = ['0087', '00087', '00088'].map((number, index) => ({
      numeroControlePNCPAta: `${purchaseId}-00000${index + 1}`,
      numeroAtaRegistroPreco: number, anoAta: 2024,
      dataVigenciaInicio: index === 2 ? '2024-08-06' : '2024-08-05',
      dataVigenciaFim: index === 2 ? '2025-08-06' : '2025-08-05',
    }));
    const contratos = [
      ['82951229000176-2-000001/2025', '0009', 'ATHENAS AUTOMACAO LTDA', 281542],
      ['13950733000139-2-000001/2025', '005', 'ATHENAS AUTOMACAO LTDA', 1852250],
      ['05288790000176-2-000505/2024', '130', 'THADS SERVIÇOS LTDA', 214240],
      ['05288790000176-2-000504/2024', '131', 'ATHENAS AUTOMAÇAO LTDA', 1481800],
      ['05288790000176-2-000656/2024', '164', 'ATHENAS AUTOMAÇAO LTDA', 103726],
      ['05288790000176-2-000632/2024', '163', 'ATHENAS AUTOMAÇAO LTDA', 2593150],
    ].map(([numeroControlePNCP, numeroContratoEmpenho, nomeRazaoSocialFornecedor, valorGlobal]) => ({
      numeroControlePNCP, numeroContratoEmpenho, nomeRazaoSocialFornecedor, valorGlobal,
    }));
    const makeFile = (source, entityId, sequence, title) => {
      const [, cnpj, entitySequence, year, ataSequence] = entityId.match(/^(\d+)-\d-(\d+)\/(\d+)(?:-(\d+))?$/);
      const entityPath = source === 'ata'
        ? `compras/${year}/${Number(entitySequence)}/atas/${Number(ataSequence)}`
        : `contratos/${year}/${Number(entitySequence)}`;
      return {
        id: `${source}__${entityId}__${sequence}`, source, source_entity_id: entityId, titulo: title,
        url: `https://pncp.gov.br/pncp-api/v1/orgaos/${cnpj}/${entityPath}/arquivos/${sequence}`,
      };
    };
    const arquivos = [
      { id: 'compra__1', source: 'compra', titulo: '92512505900272024000', url: 'https://pncp.gov.br/pncp-api/v1/orgaos/05288790000176/compras/2024/237/arquivos/1' },
      ...atas.slice(1).map(ata => makeFile('ata', ata.numeroControlePNCPAta, 1, `Ata de Registro de Preços nº ${ata.numeroAtaRegistroPreco}`)),
      ...contratos.map((contract, index) => makeFile('contrato', contract.numeroControlePNCP, index < 2 ? 1 : 2, `Contrato ${contract.numeroContratoEmpenho}.pdf`)),
      makeFile('contrato', contratos[1].numeroControlePNCP, 2, 'NotadeEmpenho.pdf'),
    ];
    await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: { id: 'entity-files-workspace', nome: 'Arquivos por entidade', modo_operacao: 'pesquisa_precos' },
      workspaceBrowserAppearance: appearance, workspaceDetailPlacement: 'side',
      isPreviewOpen: true, isFetchingDetail: false, isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate: { id: 42, numero_controle_pncp: purchaseId, title: 'Edital de referência' },
        items: [], arquivos, atas, contratos,
        sections: { files: { state: 'fresh', total_count: arquivos.length,
          provenance: { file_acquisition: { resources: {
            contratacao_files: 'fresh', [`ata_files:${atas[0].numeroControlePNCPAta}`]: 'empty',
          } } } } },
      },
      candidates: [], browserRows: [],
    });
    const panel = page.getByTestId('candidate-preview-panel');
    await expect(panel).toBeVisible();
    const topTabs = page.locator('.workspace-browser-tabs [role="tab"]');
    const detailTab = panel.getByRole('tab', { name: 'Documentos (1)' });
    expect(await topTabs.first().evaluate(el => getComputedStyle(el).fontSize))
      .toBe(await detailTab.evaluate(el => getComputedStyle(el).fontSize));
    await detailTab.click();
    await expect(panel.getByRole('tabpanel').locator('.candidate-preview-document-row')).toHaveCount(1);
    await panel.getByRole('tab', { name: 'Atas (3)' }).click();
    await expect(panel.getByRole('tabpanel').locator('.candidate-preview-related-row')).toHaveCount(3);
    await expect(panel.getByRole('tabpanel')).toContainText('Vigência: 05/08/2024 a 05/08/2025');
    await expect(panel.getByRole('tabpanel').getByRole('link', { name: 'Abrir arquivo' })).toHaveCount(2);
    await panel.getByRole('tab', { name: 'Contratos (6)' }).click();
    const rows = panel.getByRole('tabpanel').locator('.candidate-preview-related-row');
    await expect(rows).toHaveCount(6);
    await expect(rows.filter({ hasText: 'Contrato 130' })).toContainText('THADS SERVIÇOS LTDA');
    await expect(rows.filter({ hasText: 'Contrato 130' })).toContainText('214.240,00');
    // All cells fit one physical line even in the narrow side panel.
    for (const row of await rows.all()) {
      const bounds = await row.evaluate(el => [...el.children].map(child => {
        const { top, bottom } = child.getBoundingClientRect();
        return { top, bottom };
      }));
      expect(Math.max(...bounds.map(b => b.top))).toBeLessThan(Math.min(...bounds.map(b => b.bottom)));
    }
    await panel.getByRole('button', { name: 'Arquivos (2)' }).click();
    await expect(rows.filter({ hasText: 'Contrato 005' }).getByRole('link')).toHaveCount(2);
    await expect(rows.filter({ hasText: 'Contrato 130' }).getByRole('link')).toHaveCount(1);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(panel).toBeVisible();
    expect(await panel.evaluate(el => el.getBoundingClientRect().width)).toBeLessThanOrEqual(390);
  });
}

test('embedded candidate detail animates its exit before clearing the selection', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  const entryAnimation = captureAnimationOnMount(page, '#candidate-preview-panel');
  await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
        view_preference: 'cleanPNCP',
      },
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate: { id: 42, title: 'Concorrência de teste', description: 'Objeto de teste' },
        metadata: { itens: [] },
        items: [],
        arquivos: [],
        atas: [],
        contratos: [],
      },
      candidates: [],
      browserRows: [],
  });

  const panel = page.getByTestId('candidate-preview-panel');
  await expect(panel).toBeVisible();
  await expect(panel).toHaveAttribute('data-phase', 'open');
  expect(await entryAnimation).toEqual(expect.arrayContaining([expect.stringMatching(/detailReveal/)]));
  const exitAnimation = captureAnimationOnAttribute(page, '#candidate-preview-panel', 'data-phase', 'exiting');
  await page.getByRole('button', { name: 'Fechar' }).click();
  expect(await exitAnimation).toContain('candidate-preview-embedded-out');
  await expect(panel).toBeHidden();
});

test('Workspace actions menu animates out on Escape and returns focus to its trigger', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [],
      browserRows: [],
  });

  const trigger = page.getByRole('button', { name: 'Mais ações do Workspace' });
  await trigger.click();
  const menu = page.locator('.workspace-actions-menu');
  await expect(menu).toBeVisible();
  const exitAnimation = captureAnimationOnAttribute(page, '.workspace-actions-menu', 'data-phase', 'exiting');
  await page.keyboard.press('Escape');
  expect(await exitAnimation).toContain('workspace-menu-out');
  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});

test('Workspace rail retains its content while animating closed', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [],
      browserRows: [],
  });

  const trigger = page.getByRole('button', { name: 'Abrir painel Itens e consultas' });
  await trigger.click();
  const panel = page.locator('.workspace-rail-left .workspace-rail-panel');
  await expect(panel).toBeVisible();
  const exitAnimation = captureAnimationOnAttribute(page, '.workspace-rail-left .workspace-rail-panel', 'data-phase', 'exiting');
  await panel.getByRole('button', { name: 'Fechar painel Itens e consultas' }).click();
  expect(await exitAnimation).toContain('workspace-rail-panel-out');
  await expect(panel).toBeHidden();
});

test('keyboard focus reveals the scroll-collapsed Workspace toolbar', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
    activeTab: 'workspace',
    currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
    candidates: [],
    browserRows: [],
  });
  await enterWorkspace(page);

  const toolbar = page.locator('.candidate-queue-toolbar');
  const list = page.locator('.workspace-browser-list');
  const search = page.getByRole('searchbox', { name: 'Buscar no Workspace' });
  await list.evaluate(element => {
    const spacer = document.createElement('div');
    spacer.style.height = '600px';
    element.append(spacer);
    element.style.height = '120px';
    element.style.overflow = 'auto';
    element.scrollTop = 120;
    element.dispatchEvent(new Event('scroll'));
  });
  await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'true');

  await search.focus();
  await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'false');
  await expect(toolbar).toHaveCSS('opacity', '1');
});

test('side detail reclaims the collapsed Workspace toolbar height in Normal and CleanPNCP', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');

  const candidate = {
    id: 42,
    title: 'Pregão 42/2026',
    description: 'Objeto de teste para o painel lateral',
  };

  for (const appearance of ['normal', 'clean']) {
    await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      workspaceBrowserAppearance: appearance,
      workspaceDetailPlacement: 'side',
      isPreviewOpen: true,
      isFetchingDetail: false,
      selectedCandidateDetail: {
        candidate,
        metadata: { itens: [] },
        items: [],
        arquivos: [],
        atas: [],
        contratos: [],
      },
      candidates: [candidate],
      browserRows: [],
      browserTotals: { editais: 1, atas: 0, filtered: 1 },
    });
    await enterWorkspace(page);

    const toolbar = page.locator('.candidate-queue-toolbar');
    const list = page.locator('.workspace-browser-list');
    const detailHost = page.locator('.workspace-inline-preview:has(.candidate-preview-embedded.placement-side)');
    await expect(detailHost).toBeVisible();

    const before = await page.evaluate(() => {
      const toolbarElement = document.querySelector('.candidate-queue-toolbar');
      const detailElement = document.querySelector('.workspace-inline-preview:has(.candidate-preview-embedded.placement-side)');
      const toolbarRect = toolbarElement.getBoundingClientRect();
      const detailRect = detailElement.getBoundingClientRect();
      return {
        toolbarHeight: toolbarRect.height,
        detailTop: detailRect.top,
        detailBottom: detailRect.bottom,
      };
    });

    await list.evaluate(element => {
      let spacer = element.querySelector('[data-collapse-repro-spacer]');
      if (!spacer) {
        spacer = document.createElement('div');
        spacer.dataset.collapseReproSpacer = 'true';
        spacer.style.height = '1200px';
        element.append(spacer);
      }
      element.style.height = '300px';
      element.style.overflow = 'auto';
      element.scrollTop = 180;
      element.dispatchEvent(new Event('scroll'));
    });
    await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'true');
    await page.waitForTimeout(220);

    const after = await page.evaluate(() => {
      const toolbarElement = document.querySelector('.candidate-queue-toolbar');
      const detailElement = document.querySelector('.workspace-inline-preview:has(.candidate-preview-embedded.placement-side)');
      const toolbarRect = toolbarElement.getBoundingClientRect();
      const detailRect = detailElement.getBoundingClientRect();
      return {
        toolbarHeight: toolbarRect.height,
        detailTop: detailRect.top,
        detailBottom: detailRect.bottom,
      };
    });

    expect(before.toolbarHeight).toBeGreaterThanOrEqual(40);
    expect(after.toolbarHeight).toBeLessThanOrEqual(1);
    expect.soft(after.detailTop, `${appearance}: lateral detail must move up with the collapsed toolbar`)
      .toBeLessThanOrEqual(before.detailTop - 40);
    expect.soft(Math.abs(after.detailBottom - before.detailBottom), `${appearance}: lateral detail keeps its bottom anchor`)
      .toBeLessThanOrEqual(2);

    await list.evaluate(element => {
      element.scrollTop = 0;
      element.dispatchEvent(new Event('scroll'));
    });
    await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'false');
  }
});

test('Ata side detail uses the same collapsed-toolbar offset in Normal and CleanPNCP', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');

  const ata = {
    candidate_id: 42,
    ata_pncp_id: 'ata-42',
    numero_ata: 'Ata RP-42/2026',
    numero_controle_pncp: 'pncp-parent-42',
    orgao_nome: 'Órgão de teste',
    objeto: 'Objeto da ata para teste de layout',
    parent_summary: { title: 'Pregão 42/2026' },
    resource_state: 'fresh',
  };

  for (const appearance of ['normal', 'clean']) {
    await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      workspaceBrowserAppearance: appearance,
      workspaceDetailPlacement: 'side',
      browserView: 'atas',
      browserRows: [ata],
      browserTotals: { editais: 1, atas: 1, filtered: 1 },
      expandedAtaPncpId: ata.ata_pncp_id,
      ataFilesByKey: { '42:ata-42': { state: 'fresh', files: [] } },
      candidates: [],
      isLoadingBrowser: false,
    });
    await enterWorkspace(page);

    const toolbar = page.locator('.candidate-queue-toolbar');
    const list = page.locator('.workspace-browser-list');
    const detail = page.locator('.ata-card .workspace-browser-detail.detail-side');
    await expect(detail).toBeVisible();
    const beforeTop = await detail.evaluate(element => element.getBoundingClientRect().top);

    await list.evaluate(element => {
      let spacer = element.querySelector('[data-collapse-repro-spacer]');
      if (!spacer) {
        spacer = document.createElement('div');
        spacer.dataset.collapseReproSpacer = 'true';
        spacer.style.height = '1200px';
        element.append(spacer);
      }
      element.style.height = '300px';
      element.style.overflow = 'auto';
      element.scrollTop = 180;
      element.dispatchEvent(new Event('scroll'));
    });
    await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'true');
    await page.waitForTimeout(220);
    const afterTop = await detail.evaluate(element => element.getBoundingClientRect().top);
    expect(afterTop).toBeLessThanOrEqual(beforeTop - 40);

    await list.evaluate(element => {
      element.scrollTop = 0;
      element.dispatchEvent(new Event('scroll'));
    });
    await expect(toolbar).toHaveAttribute('data-scroll-hidden', 'false');
  }
});

test('global status notice animates its entrance and dismissal without changing operation state', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent('app:status-notice', {
      detail: { tone: 'error', message: 'Falha real de teste', duration: 6000 },
    }));
  });

  const notice = page.locator('.app-status-notice');
  await expect(notice).toBeVisible();
  await expect(notice).toHaveAttribute('data-phase', 'visible');
  await expect.poll(() => notice.evaluate(element => getComputedStyle(element).animationName))
    .toBe('app-status-notice-in');
  const exitAnimation = captureAnimationOnAttribute(page, '.app-status-notice', 'data-phase', 'exiting');
  await notice.getByRole('button', { name: 'Dispensar aviso' }).click();
  expect(await exitAnimation).toContain('app-status-notice-out');
  await expect(notice).toBeHidden();
});

test('switching Workspace capability animates the shell and preserves the selected detail', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.route('**/api/workspace/motion-workspace/capability', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      id: 'motion-workspace',
      nome: 'Workspace de teste',
      descricao_necessidade: 'Objeto preservado',
      modo_operacao: 'benchmarking',
    }),
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        descricao_necessidade: 'Objeto preservado',
        modo_operacao: 'pesquisa_precos',
      },
      isPreviewOpen: true,
      isFetchingDetail: false,
      selectedCandidateDetail: {
        candidate: { id: 42, title: 'Contratação preservada', description: 'Objeto teste' },
        metadata: { itens: [] },
        items: [],
        arquivos: [],
        atas: [],
        contratos: [],
      },
      candidates: [],
      browserRows: [],
  });

  const detail = page.getByTestId('candidate-preview-panel');
  await expect(detail).toBeVisible();
  const capabilityAnimation = captureAnimationOnAttribute(
    page, '.workspace-main', 'data-capability-transition', 'true',
  );
  await page.getByRole('combobox', { name: 'Capacidade do Workspace' }).selectOption('benchmarking');
  const workspaceMain = page.locator('.workspace-main');
  await expect(workspaceMain).toHaveAttribute('data-capability', 'benchmarking');
  expect(await capabilityAnimation).toContain('workspace-capability-swap');
  await expect(detail).toBeVisible();
  await expect(workspaceMain).toHaveAttribute('data-capability-transition', 'false');
});

test('candidate detail tabs animate the active projection without losing the selected candidate', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeVisible();
  const seeded = await updateWorkspaceStore(page, {
      activeTab: 'workspace',
      currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
      isPreviewOpen: true,
      selectedCandidateDetail: {
        candidate: { id: 42, title: 'Contratação preservada', description: 'Objeto teste' },
        metadata: { itens: [] }, items: [],
        arquivos: [{ id: 'file-1', titulo: 'Documento de teste' }],
        atas: [{ id: 'ata-1', objeto: 'Ata de teste' }],
        contratos: [{ id: 'contract-1', objeto: 'Contrato de teste' }],
      },
      candidates: [], browserRows: [],
  });
  expect(seeded).toMatchObject({ activeTab: 'workspace', workspaceId: 'motion-workspace', previewOpen: true });
  await enterWorkspace(page);

  const detail = page.getByTestId('candidate-preview-panel');
  const documentsTab = detail.getByRole('tab', { name: /Documentos/ });
  await page.evaluate(() => {
    const animate = HTMLElement.prototype.animate;
    window.__candidateProjectionAnimations = [];
    HTMLElement.prototype.animate = function captureProjectionAnimation(keyframes, options) {
      if (this.id === 'candidate-detail-panel-files') {
        window.__candidateProjectionAnimations.push({ keyframes, options });
      }
      return animate.call(this, keyframes, options);
    };
  });
  await documentsTab.click();
  await expect(documentsTab).toHaveAttribute('aria-selected', 'true');
  await expect.poll(() => page.evaluate(() => window.__candidateProjectionAnimations.length)).toBe(1);
  const projectionAnimation = await page.evaluate(() => window.__candidateProjectionAnimations[0]);
  expect(projectionAnimation.options).toMatchObject({ duration: 180, easing: 'ease-out' });
  await expect(detail).toHaveAttribute('data-candidate-id', '42');
  await expect(detail.locator('#candidate-detail-panel-files').getByText('Documento de teste')).toBeVisible();
});

test('Home, Configurações and Workspace navigation use the shared screen transition', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
      currentWorkspace: {
        id: 'motion-workspace', nome: 'Workspace de teste',
        descricao_necessidade: 'Objeto preservado', modo_operacao: 'pesquisa_precos',
      },
  });
  await page.evaluate(() => {
    const startViewTransition = document.startViewTransition?.bind(document);
    window.__appViewTransitions = [];
    if (startViewTransition) {
      document.startViewTransition = callback => {
        const transition = startViewTransition(callback);
        window.__appViewTransitions.push(transition);
        return transition;
      };
    }
  });
  expect(await page.evaluate(() => typeof document.startViewTransition)).toBe('function');

  await page.getByRole('button', { name: 'Configurações' }).click();
  await expect(page.getByRole('heading', { name: 'Configurações' })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.__appViewTransitions.length)).toBe(1);
  const configTransitionAnimations = await page.evaluate(async () => {
    await window.__appViewTransitions[0].ready;
    return document.getAnimations({ subtree: true }).map(animation => animation.animationName);
  });
  expect(configTransitionAnimations).toContain('app-screen-in');

  await updateWorkspaceStore(page, {
      currentWorkspace: {
        id: 'motion-workspace', nome: 'Workspace de teste',
        descricao_necessidade: 'Objeto preservado', modo_operacao: 'pesquisa_precos',
      },
  });
  await enterWorkspace(page);
  await expect(page.getByTestId('workspace-shell')).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.__appViewTransitions.length)).toBe(2);
  const workspaceTransitionAnimations = await page.evaluate(async () => {
    await window.__appViewTransitions[1].ready;
    return document.getAnimations({ subtree: true }).map(animation => animation.animationName);
  });
  expect(workspaceTransitionAnimations).toContain('app-screen-in');

  await page.getByRole('button', { name: 'Início', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.__appViewTransitions.length)).toBe(3);
});

test('Ata parent navigation keeps Atas visible while hydrating and shows a retryable failure', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  let releasePrepare;
  const prepareGate = new Promise(resolve => { releasePrepare = resolve; });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.route('**/api/workspace/motion-workspace/candidate/42/prepare-base', async route => {
    await prepareGate;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        candidate_id: 42, ready: false, base_state: 'failed', candidate_summary: null,
        error: { reason: 'pncp_metadata_failed', retryable: true },
      }),
    });
  });
  await page.route('**/api/workspace/motion-workspace/browser?**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      view: 'atas', rows: [{
        kind: 'ata', candidate_id: 42, ata_pncp_id: 'ata-42', numero_ata: 'RP-42/2026',
        numero_controle_pncp: 'pncp-parent-42', parent_summary: { title: 'Pregão 42/2026', base_state: 'not_available' },
        resource_state: 'fresh',
      }],
      total: 1, total_candidates: 1, total_atas: 1, offset: 0,
    }),
  }));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeVisible();
  await updateWorkspaceStore(page, {
      activeTab: 'workspace', browserView: 'editais',
      currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
      browserRows: [],
      browserTotals: { editais: 1, atas: 1, filtered: 1 },
      candidates: [],
  });

  await enterWorkspace(page);
  await page.getByRole('tab', { name: /Atas/ }).click();
  await page.getByRole('button', { name: 'Detalhes & Arquivos' }).click();
  await page.getByRole('button', { name: /Contratação vinculada/ }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Preparando contratação' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Atas/ })).toHaveAttribute('aria-selected', 'true');
  releasePrepare();
  const notice = page.locator('.app-status-notice');
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('A contratação vinculada não pôde ser carregada');
  await expect(page.getByText(/pncp_metadata_failed/)).toBeVisible();
  await expect(page.getByRole('button', { name: /Tentar novamente/ })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Atas/ })).toHaveAttribute('aria-selected', 'true');
});

test('successful Ata parent hydration switches to Editais and highlights the canonical contract', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.route('**/api/workspace/motion-workspace/candidate/42/prepare-base', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({ candidate_id: 42, ready: true, base_state: 'fresh', error: null }),
  }));
  await page.route('**/api/workspace/motion-workspace/browser?**', async route => {
    const url = new URL(route.request().url());
    const isAtas = url.searchParams.get('view') === 'atas';
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        view: isAtas ? 'atas' : 'editais',
        rows: isAtas ? [{
          kind: 'ata', candidate_id: 42, ata_pncp_id: 'ata-42', numero_ata: 'RP-42/2026',
          numero_controle_pncp: 'pncp-parent-42', parent_summary: { title: 'Pregão 42/2026', base_state: 'not_available' },
          resource_state: 'fresh',
        }] : [{ candidate_id: 42, title: 'Pregão pai 42/2026', numero_controle_pncp: 'pncp-parent-42', base_state: 'fresh' }],
        total: 1, total_candidates: 1, total_atas: 1, offset: 0,
        target: isAtas ? undefined : { found: true, candidate_id: 42, hidden_by_filter: false },
      }),
    });
  });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeVisible();
  await updateWorkspaceStore(page, {
      activeTab: 'workspace', browserView: 'editais',
      currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
      browserRows: [],
      browserTotals: { editais: 1, atas: 1, filtered: 1 },
      candidates: [],
  });

  await enterWorkspace(page);
  await page.getByRole('tab', { name: /Atas/ }).click();
  const browserList = page.locator('.workspace-browser-list');
  await expect.poll(() => browserList.evaluate(element => element.getAnimations().some(
    animation => animation.animationName === 'workspace-browser-view-in',
  )), { intervals: [10, 20, 50] }).toBe(true);
  await page.getByRole('button', { name: 'Detalhes & Arquivos' }).click();
  await page.getByRole('button', { name: /Contratação vinculada/ }).click();
  await expect(page.getByRole('tab', { name: /Editais/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('Pregão pai 42/2026')).toBeVisible();
  await expect.poll(() => browserList.evaluate(element => element.getAnimations().some(
    animation => animation.animationName === 'workspace-browser-view-in',
  )), { intervals: [10, 20, 50] }).toBe(true);
  const state = await updateWorkspaceStore(page, {});
  expect(state.expandedCandidateId).toBe(42);
  await expect(page.locator('.candidate-card[data-highlighted="true"]')).toBeVisible();
});

test('Workspace keeps the selected candidate detail within desktop and mobile viewports', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
    activeTab: 'workspace',
    currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
    isPreviewOpen: true,
    isFetchingDetail: false,
    selectedCandidateDetail: {
      candidate: { id: 42, title: 'Contratação móvel', description: 'Objeto de teste' },
      metadata: { itens: [] }, items: [], arquivos: [], atas: [], contratos: [],
    },
    candidates: [],
    browserRows: [],
  });
  await enterWorkspace(page);

  const detail = page.getByTestId('candidate-preview-panel');
  await expect(detail).toBeVisible();
  await expect(detail).toHaveAttribute('data-candidate-id', '42');
  for (const width of [1920, 1440, 1080, 760, 540, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(detail).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await expect.poll(() => detail.evaluate(element => element.getAnimations().length)).toBe(0);
});

test('favorite control is keyboard-operable and does not open candidate details', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({ status: 200, json: [] }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
    activeTab: 'workspace',
    currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
    candidates: [{ id: 42, title: 'Pregão favorito', description: 'Objeto de teste' }],
    browserRows: [],
  });
  await expect(page.locator('.candidate-card').first()).toBeVisible();

  const favorite = page.getByRole('button', { name: 'Adicionar aos favoritos' });
  await expect(favorite).toBeVisible();
  await favorite.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Remover dos favoritos' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByTestId('candidate-preview-panel')).toBeHidden();
});

test('candidate selection remains separate from detail and survives capability and Ata projections', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({ status: 200, json: [] }));
  await page.route('**/api/workspace/motion-workspace/capability', route => route.fulfill({
    status: 200,
    json: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'benchmarking' },
  }));
  await page.route('**/api/workspace/motion-workspace/browser?**', route => route.fulfill({
    status: 200,
    json: {
      view: 'atas',
      rows: [{
        kind: 'ata', candidate_id: 42, ata_pncp_id: 'ata-42', numero_ata: 'Ata RP-42/2026',
        numero_controle_pncp: 'pncp-parent-42', parent_summary: { title: 'Pregão 42/2026' },
        resource_state: 'fresh',
      }],
      total: 1, total_candidates: 1, total_atas: 1, offset: 0,
    },
  }));
  await page.goto('/');
  await updateWorkspaceStore(page, {
    activeTab: 'workspace',
    currentWorkspace: { id: 'motion-workspace', nome: 'Workspace de teste', modo_operacao: 'pesquisa_precos' },
    candidates: [
      { id: 42, title: 'Pregão 42/2026', description: 'Objeto 42' },
      { id: 43, title: 'Pregão 43/2026', description: 'Objeto 43' },
    ],
    browserRows: [],
    browserTotals: { editais: 2, atas: 1, filtered: 2 },
  });
  const firstCard = page.locator('.candidate-card[data-candidate-id="42"]');
  await firstCard.getByRole('button', { name: 'Mais opções' }).click();
  const firstSelection = page.getByRole('button', { name: 'Selecionar contratação Pregão 42/2026' });
  await firstSelection.focus();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Escape');
  await page.locator('.candidate-card[data-candidate-id="43"]').getByRole('button', { name: 'Mais opções' }).click();
  const selectionEntryAnimation = captureAnimationOnMount(page, '.workspace-selection-panel');
  await page.getByRole('button', { name: 'Selecionar contratação Pregão 43/2026' }).click();
  await page.keyboard.press('Escape');
  const selection = page.getByRole('region', { name: 'Candidatos selecionados' });
  await expect(selection).toBeVisible();
  expect(await selectionEntryAnimation).toContain('workspace-selection-panel-in');
  await expect(page.getByRole('status').filter({ hasText: '2 selecionadas' })).toBeVisible();
  await expect(page.getByTestId('candidate-preview-panel')).toBeHidden();
  await expect(selection.getByRole('button', { name: 'Usar seleção no Maestro' })).toBeDisabled();

  await page.setViewportSize({ width: 390, height: 844 });
  for (const control of [
    firstCard.getByRole('button', { name: 'Mais opções' }),
    selection.getByRole('button', { name: 'Limpar seleção' }),
    selection.getByRole('button', { name: 'Remover Pregão 42/2026 da seleção' }),
  ]) {
    const box = await control.boundingBox();
    expect(box?.width).toBeGreaterThanOrEqual(44);
    expect(box?.height).toBeGreaterThanOrEqual(44);
  }

  await page.getByRole('combobox', { name: 'Capacidade do Workspace' }).selectOption('benchmarking');
  await expect(page.locator('.workspace-main')).toHaveAttribute('data-capability', 'benchmarking');
  await expect(selection).toBeVisible();
  await page.getByRole('tab', { name: /Atas/ }).click();
  await expect(page.getByTestId('ata-card')).toHaveAttribute('data-multiselected', 'true');
  await page.getByTestId('ata-card').getByRole('button', { name: 'Mais opções' }).click();
  await expect(page.getByRole('button', { name: 'Remover contratação Pregão 42/2026 da seleção' }))
    .toHaveAttribute('aria-pressed', 'true');
  await page.keyboard.press('Escape');
  await expect(selection).toBeVisible();

  await page.getByRole('button', { name: 'Limpar seleção' }).click();
  await expect(selection).toBeHidden();
});
