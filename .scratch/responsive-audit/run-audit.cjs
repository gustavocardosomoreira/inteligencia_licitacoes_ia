const fs = require('fs');
const path = require('path');
const localPlaywright = path.resolve(__dirname, '../../frontend/node_modules/playwright');
const playwrightModule = fs.existsSync(localPlaywright)
  ? localPlaywright
  : process.env.PROTOTYPE_PLAYWRIGHT_MODULE;
if (!playwrightModule) throw new Error('Playwright não encontrado; defina PROTOTYPE_PLAYWRIGHT_MODULE para o módulo de outro worktree deste repositório.');
const { chromium } = require(playwrightModule);

const root = path.resolve(__dirname, '../..');
const outDir = path.join(__dirname, 'artifacts');
fs.mkdirSync(outDir, { recursive: true });

const profiles = [
  { id: 'fullhd-100', label: 'Full HD 100%', viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 },
  { id: 'fullhd-125', label: 'Full HD 125%', viewport: { width: 1536, height: 864 }, deviceScaleFactor: 1.25 },
  { id: 'detail-breakpoint-above', label: 'Detalhe +1 px', viewport: { width: 1281, height: 900 }, deviceScaleFactor: 1 },
  { id: 'detail-breakpoint-exact', label: 'Detalhe no breakpoint', viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 },
  { id: 'detail-breakpoint-below', label: 'Detalhe -1 px', viewport: { width: 1279, height: 900 }, deviceScaleFactor: 1 },
];

const workspace = {
  id: 'audit-workspace-001',
  workspace_id: 'audit-workspace-001',
  name: 'Aquisição de notebooks e monitores',
  descricao_necessidade: 'Aquisição de notebooks e monitores',
  total_candidates: 7,
  active_referential_revision: 'rev-audit-001',
  criterios_json: JSON.stringify({
    objeto: 'Aquisição de notebooks e monitores',
    sinonimos_tecnicos: ['notebook corporativo', 'monitor QHD'],
  }),
  created_at: '2026-09-25T12:00:00Z',
};

const baseItems = [
  { numeroItem: 1, descricao: 'Notebook corporativo i7, 16 GB, SSD 512 GB', quantidade: 12, unidadeMedida: 'UN', valorUnitarioEstimado: 6180 },
  { numeroItem: 2, descricao: 'Monitor 27 polegadas QHD com ajuste de altura', quantidade: 18, unidadeMedida: 'UN', valorUnitarioEstimado: 1540 },
  { numeroItem: 3, descricao: 'Docking station USB-C com alimentação', quantidade: 10, unidadeMedida: 'UN', valorUnitarioEstimado: 890 },
];

const candidates = Array.from({ length: 7 }, (_, index) => ({
  id: 9100 + index,
  title: `Edital nº ${String(12 + index).padStart(3, '0')}/2026`,
  description: `Aquisição de equipamentos de informática, notebooks e monitores para modernização do parque computacional, com garantia e suporte técnico. Lote de teste responsivo ${index + 1}.`,
  orgao_nome: index % 2 ? 'Tribunal Regional Federal' : 'Prefeitura Municipal de Niterói',
  municipio: index % 2 ? 'Rio de Janeiro' : 'Niterói',
  uf: 'RJ',
  numero_controle_pncp: `12345678000199-1-${String(112 + index).padStart(6, '0')}/2026`,
  modalidade_nome: index === 2 ? 'Concorrência' : 'Pregão - Eletrônico',
  valor_estimado: 428000 + index * 87400,
  valor_homologado: 411820 + index * 87080,
  data_publicacao: '2026-09-10',
  data_atualizacao: '2026-09-14',
  metadata_json: JSON.stringify({ itens: baseItems, valorTotalEstimado: 428000 + index * 87400 }),
  user_disposition: index === 1 ? 'prioritized' : 'neutral',
  semantic_similarity: 0.72 + index * 0.02,
}));

const providers = [
  { id: 1, name: 'OpenAI principal', model: 'openai/gpt-5.6-sol', enabled: true, tier: 'maestro', priority: 1, max_retries: 3, base_backoff_seconds: 1, timeout: 30 },
  { id: 2, name: 'OpenRouter fallback', model: 'openrouter/anthropic/claude-sonnet-4', enabled: true, tier: 'any', priority: 2, max_retries: 2, base_backoff_seconds: 1.5, timeout: 45 },
];

const llmStatus = {
  providers: providers.map((provider, index) => ({
    ...provider,
    circuit_state: index ? 'open' : 'closed',
    circuit_failure_count: index ? 3 : 0,
    circuit_cooldown_remaining: index ? 45 : 0,
    rate_limited: false,
    usage: {
      today: { total_tokens: 12480, prompt_tokens: 8320, completion_tokens: 4160, estimated_cost: 0.18, call_count: 18 },
      week: { total_tokens: 50100, prompt_tokens: 33400, completion_tokens: 16700, estimated_cost: 0.75, call_count: 72 },
      month: { total_tokens: 180400, prompt_tokens: 120300, completion_tokens: 60100, estimated_cost: 2.7, call_count: 254 },
    },
    last_call: index ? { status: 'error', latency: 1.83, error: 'upstream timeout' } : { status: 'success', latency: 0.72 },
  })),
};

const reportPreview = {
  estatisticas: { quantidade_amostras: 7, media: 486000, mediana: 428000, percentil_25: 392000, percentil_75: 516000, desvio_padrao: 51000, referencia_recomendada: 428000 },
  sintese_executiva: 'Síntese de teste para validação visual do relatório.',
  parecer_tecnico_auditavel: 'Parecer de teste para validação responsiva.',
  estimated_total: 428000,
};

function decisionState(candidate, disposition = candidate.user_disposition || 'neutral') {
  return {
    candidate_id: candidate.id,
    current_referential_revision: 'rev-audit-001',
    semantic_triage_referential_revision: 'rev-audit-001',
    disposition_referential_revision: 'rev-audit-001',
    semantic_triage: 'not_evaluated',
    user_disposition: disposition,
    analysis_lifecycle: 'not_started',
    evidence_eligibility: 'eligible',
  };
}

async function installMocks(page) {
  await page.addInitScript(() => {
    window.URL.createObjectURL = () => 'blob:audit';
    window.URL.revokeObjectURL = () => {};
    HTMLAnchorElement.prototype.click = function click() {};
  });
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathname = url.pathname;
    const method = request.method();
    const json = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

    if (pathname === '/api/workspaces' && method === 'GET') return json([workspace]);
    if (pathname === '/api/workspace' && method === 'POST') return json(workspace);
    if (pathname === `/api/workspace/${workspace.id}` && method === 'GET') return json(workspace);
    if (pathname.endsWith('/candidates') && method === 'GET') return json(candidates);
    if (pathname.endsWith('/candidate-decisions') && method === 'GET') return json(candidates.map((candidate) => decisionState(candidate)));
    if (pathname.endsWith('/candidate-decisions/disposition') && method === 'POST') {
      const payload = request.postDataJSON();
      return json(decisionState(candidates.find((candidate) => candidate.id === payload.candidate_id) || candidates[0], payload.disposition));
    }
    if (/\/candidate\/\d+$/.test(pathname) && method === 'GET') {
      const id = Number(pathname.match(/\/candidate\/(\d+)$/)[1]);
      const candidate = candidates.find((item) => item.id === id) || candidates[0];
      const withFiles = url.searchParams.get('fetch_files') === 'true';
      return json({
        candidate,
        metadata: JSON.parse(candidate.metadata_json),
        arquivos: withFiles ? [{ id: 1, titulo: 'termo-de-referencia.pdf', url: 'https://example.test/tr.pdf' }] : [],
      });
    }
    if (pathname.endsWith('/download-all-files') || pathname.endsWith('/download-files')) {
      return route.fulfill({ status: 200, contentType: 'application/zip', body: 'audit-zip' });
    }
    if (pathname.endsWith('/criteria') && method === 'PATCH') return json(workspace);
    if (pathname.endsWith('/relatorio/preview') && method === 'POST') return json(reportPreview);
    if (pathname.endsWith('/relatorio/export') && method === 'POST') return route.fulfill({ status: 200, contentType: 'application/octet-stream', body: 'audit-export' });
    if (pathname.endsWith('/conversations') && method === 'GET') return json([{ id: 'audit-thread-1', title: 'Conversa Principal', created_at: '2026-09-25T12:00:00Z' }]);
    if (pathname.endsWith('/conversations') && method === 'POST') return json({ id: 'audit-thread-2', title: 'Nova conversa', created_at: '2026-09-25T12:01:00Z' });
    if (/\/conversations\/[^/]+$/.test(pathname) && method === 'PATCH') return json({ ok: true });
    if (/\/conversations\/[^/]+$/.test(pathname) && method === 'DELETE') return json({ replacement_conversation: { id: 'audit-thread-1', title: 'Conversa Principal' } });
    if (/\/conversations\/[^/]+\/messages$/.test(pathname)) return json([]);
    if (/\/chat(\/.*)?$/.test(pathname) && method === 'GET') return json({ messages: [], turns: [], activity: [] });
    if (pathname === '/api/llm/status') return json(llmStatus);
    if (pathname === '/api/config/llm' && method === 'GET') return json(providers);
    if (pathname === '/api/llm/test') return json({ response: 'pong — rota operacional', model_used: providers[0].model });
    if (/\/api\/config\/llm\/\d+\/toggle$/.test(pathname)) return json({ ok: true });
    if (/\/api\/config\/llm\/\d+\/agy-probe$/.test(pathname)) return json({ overall_status: 'passed', rounds: [] });
    if (/\/api\/config\/llm\/\d+$/.test(pathname)) return json({ ok: true });
    if (pathname === '/api/config/llm/order') return json({ ok: true });
    return json({});
  });
}

function roundedBox(box) {
  if (!box) return null;
  return Object.fromEntries(Object.entries(box).map(([key, value]) => [key, Math.round(value * 10) / 10]));
}

async function pageGeometry(page) {
  return page.evaluate(() => {
    const visible = (element) => {
      if (!element) return false;
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
    };
    const overlapPairs = [];
    const controls = [...document.querySelectorAll('button,input,textarea,select,a[href]')]
      .filter((element) => !element.closest('.prototype-switcher'))
      .filter(visible);
    for (let i = 0; i < controls.length; i += 1) {
      const a = controls[i].getBoundingClientRect();
      for (let j = i + 1; j < controls.length; j += 1) {
        const b = controls[j].getBoundingClientRect();
        if (controls[i].contains(controls[j]) || controls[j].contains(controls[i])) continue;
        const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
        const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
        if (x > 4 && y > 4 && x * y > 80) {
          overlapPairs.push([
            controls[i].getAttribute('aria-label') || controls[i].textContent.trim().slice(0, 35),
            controls[j].getAttribute('aria-label') || controls[j].textContent.trim().slice(0, 35),
          ]);
        }
      }
    }
    return {
      viewport: { width: innerWidth, height: innerHeight, dpr: devicePixelRatio },
      document: { width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight },
      horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1 || document.body.scrollWidth > innerWidth + 1,
      visibleControls: controls.length,
      unlabeledIconButtons: controls.filter((element) => element.tagName === 'BUTTON' && !element.textContent.trim() && !element.getAttribute('aria-label') && !element.getAttribute('title')).length,
      overlapPairs: overlapPairs.slice(0, 20),
    };
  });
}

async function safeStep(results, name, action) {
  try {
    await action();
    results.push({ name, status: 'PASS' });
  } catch (error) {
    results.push({ name, status: 'FAIL', error: String(error.message || error).slice(0, 700) });
  }
}

async function auditRealFrontend(browser, profile) {
  const context = await browser.newContext({ viewport: profile.viewport, deviceScaleFactor: profile.deviceScaleFactor, reducedMotion: 'no-preference' });
  const page = await context.newPage();
  await installMocks(page);
  const steps = [];
  const consoleErrors = [];
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('pageerror', (error) => consoleErrors.push(error.message));

  await safeStep(steps, 'Home: carregar histórico, formulário e três escopos de busca', async () => {
    await page.goto('http://127.0.0.1:5173/');
    await page.getByText(workspace.descricao_necessidade, { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Editais Vivos' }).click();
    await page.getByRole('button', { name: 'Atas RP' }).click();
    await page.getByRole('button', { name: 'Ambos' }).click();
  });
  await safeStep(steps, 'Cabeçalho: status LLM abre, alterna provider, fecha com Escape', async () => {
    const trigger = page.getByTestId('llm-status-trigger');
    await trigger.click();
    await page.getByTestId('llm-status-popover').waitFor();
    await page.getByRole('button', { name: 'Desativar OpenAI principal' }).click();
    await page.keyboard.press('Escape');
  });
  await safeStep(steps, 'Workspace: abrir cartão do histórico e carregar sete candidatos', async () => {
    await page.getByText(workspace.descricao_necessidade, { exact: true }).click();
    await page.getByTestId('workspace-shell').waitFor();
    await page.getByTestId('single-card-container').first().waitFor();
  });
  await safeStep(steps, 'Workspace: alternar Floating Bar/Overlay Drawer, filtros e atualizar', async () => {
    await page.getByRole('button', { name: 'Overlay Drawer' }).click();
    await page.getByRole('button', { name: 'Floating Bar' }).click();
    await page.getByTitle('Alternar exibição do painel lateral de critérios e filtros de busca').click();
    await page.getByRole('button', { name: 'Editar' }).click();
    await page.getByRole('button', { name: 'Adicionar sinônimo' }).click();
    await page.getByRole('button', { name: 'Salvar' }).click();
    await page.getByTitle('Alternar exibição do painel lateral de critérios e filtros de busca').click();
    await page.getByTitle('Recarregar fila de candidatos do workspace').click();
  });
  await safeStep(steps, 'Fila: pesquisar, limpar e baixar ZIP geral', async () => {
    const search = page.getByRole('textbox', { name: 'Buscar candidatos por título, órgão, PNCP ou UF' });
    await search.fill('Tribunal');
    await page.getByRole('button', { name: 'Limpar busca de candidatos' }).click();
    await page.getByTitle('Baixar e compactar em formato ZIP todos os anexos e editais').click();
  });
  await safeStep(steps, 'Card: expandir/recolher itens e conservar tabela utilizável', async () => {
    const firstCard = page.getByTestId('single-card-container').first();
    await firstCard.click();
    await page.getByTestId('items-section').waitFor();
    await firstCard.click({ position: { x: 20, y: 20 } });
  });
  await safeStep(steps, 'Card: priorizar, excluir e neutralizar decisão do usuário', async () => {
    const firstCard = page.getByTestId('single-card-container').first();
    await firstCard.getByTitle('Priorizar na fila automática').click();
    await firstCard.getByTitle('Excluir da fila automática e da amostra padrão').click();
    await firstCard.getByTitle('Retornar a decisão do usuário para neutra').click();
  });
  await safeStep(steps, 'Detalhes: abrir painel, carregar arquivos, ZIP individual e fechar por Escape', async () => {
    await page.getByRole('button', { name: 'Detalhes & Arquivos' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'Detalhes do Edital' });
    await dialog.waitFor();
    await dialog.getByTitle('Baixar todos os anexos desta contratação em arquivo ZIP').click();
    await page.keyboard.press('Escape');
  });
  await safeStep(steps, 'Relatório: prévia, métricas, quantidade, seleção, observação e três exportações', async () => {
    await page.getByTitle(/Gerar Relatório Consolidado/).click();
    const dialog = page.getByRole('dialog', { name: 'Relatório de Fechamento & Pesquisa de Mercado' });
    await dialog.waitFor();
    await dialog.getByLabel('Média Aritmética').check();
    await dialog.getByLabel('Quantidade requerida da pesquisa').fill('100');
    await dialog.getByRole('button', { name: 'Desmarcar Todos' }).click();
    await dialog.getByRole('button', { name: 'Marcar Todos' }).click();
    await dialog.getByPlaceholder(/Adicione ressalvas/).fill('Observação de auditoria responsiva.');
    await dialog.getByRole('button', { name: 'JSON' }).click();
    await dialog.getByRole('button', { name: 'PDF' }).click();
    await dialog.getByRole('button', { name: /Baixar Excel/ }).click();
    await dialog.getByRole('button', { name: 'Cancelar' }).click();
  });
  await safeStep(steps, 'Maestro: abrir, seletor de conversas, criar, alternar layout e minimizar', async () => {
    await page.getByTestId('resting-chat-pill').click();
    await page.getByRole('button', { name: 'Selecionar ou criar conversa' }).click();
    await page.getByRole('option', { name: /Nova conversa/ }).click();
    await page.getByTitle(/Fixar no Painel Lateral|Desafixar para Janela Central/).click();
    await page.getByTitle('Minimizar para Botão Ícone').click();
  });
  await safeStep(steps, 'Configurações: preferências, Router, teste, detalhes e diagnóstico', async () => {
    await page.getByRole('button', { name: 'Configurações' }).click();
    await page.getByRole('heading', { name: 'Configurações' }).waitFor();
    await page.getByRole('button', { name: /exibição de raciocínio/i }).click();
    await page.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }).click();
    await page.getByRole('button', { name: 'Testar Router' }).click();
    await page.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }).click();
    await page.locator('.config-diagnostics-trigger').click();
  });

  const geometry = await pageGeometry(page);
  await page.screenshot({ path: path.join(outDir, `real-config-${profile.id}.png`), fullPage: true });
  await context.close();
  return { surface: 'real-frontend', profile, steps, geometry, consoleErrors: [...new Set(consoleErrors)].slice(0, 20) };
}

async function auditPrototype(browser, profile, cardStyle, detailPlacement) {
  const context = await browser.newContext({ viewport: profile.viewport, deviceScaleFactor: profile.deviceScaleFactor });
  const page = await context.newPage();
  const steps = [];
  const states = [];
  const variant = `${cardStyle}-${detailPlacement}`;
  const prototypeFile = `file:///${path.join(root, '.scratch/ux-prototype/index.html').replace(/\\/g, '/')}`;
  const fileUrl = `${prototypeFile}?cards=${cardStyle}&detail=${detailPlacement === 'lateral' ? 'side' : 'below'}&toolbar=a${detailPlacement === 'lateral' ? '&open=first' : ''}`;
  const capture = async (state) => {
    const geometry = await pageGeometry(page);
    const layout = await page.evaluate(() => {
      const box = (selector) => {
        const element = document.querySelector(selector);
        if (!element) return null;
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return {
          display: style.display,
          position: style.position,
          x: Math.round(rect.x * 10) / 10,
          y: Math.round(rect.y * 10) / 10,
          width: Math.round(rect.width * 10) / 10,
          height: Math.round(rect.height * 10) / 10,
          right: Math.round(rect.right * 10) / 10,
          bottom: Math.round(rect.bottom * 10) / 10,
        };
      };
      const list = box('.candidate-list');
      const detail = box('.candidate-card.open .candidate-detail');
      const header = box('.codex-header');
      const toolbar = box('.candidate-queue-toolbar');
      const title = document.querySelector('.header-workspace-title');
      return {
        sidePanelMode: document.querySelector('#prototypeShell')?.dataset.sidePanelMode,
        detailPlacementPreference: document.querySelector('#prototypeShell')?.dataset.detailPlacementPreference,
        detailPlacementActual: document.querySelector('#prototypeShell')?.dataset.detailPlacementActual,
        workspaceShell: box('.workspace-shell'),
        workArea: box('.work-area'),
        candidateList: list,
        lateralDetail: detail,
        cardToDetailGap: list && detail ? Math.round((detail.x - list.right) * 10) / 10 : null,
        researchRail: box('.research-rail'),
        researchSpine: box('.research-rail-spine'),
        statsRail: box('.side-rail'),
        statsSpine: box('.stats-rail-spine'),
        header,
        toolbar,
        workspaceTitle: title ? {
          fontSize: getComputedStyle(title).fontSize,
          lineHeight: getComputedStyle(title).lineHeight,
          box: box('.header-workspace-title'),
        } : null,
        openCard: box('.candidate-card.open'),
        openDetail: box('.candidate-card.open .candidate-detail'),
        maestro: box('.maestro-popover.open'),
        multiPanel: box('.side-rail.has-selection'),
      };
    });
    const filename = `prototype-${variant}-${profile.id}-${state}.png`;
    await page.screenshot({ path: path.join(outDir, filename), fullPage: false });
    states.push({ state, geometry, layout, screenshot: filename });
  };
  await safeStep(steps, 'Carregar visualização e manter controles principais visíveis', async () => {
    await page.goto(fileUrl);
    await page.locator('#prototypeShell').waitFor();
    await page.getByText('Todos', { exact: false }).first().waitFor();
    await capture('01-base');
    await page.locator('.candidate-card').first().hover();
    await capture('01b-hover-card');
    await page.locator('.candidate-search-wrap input').focus();
    await capture('01c-foco-busca');
  });
  await safeStep(steps, 'Painel esquerdo: revelar estado aberto e voltar ao recolhido', async () => {
    const spine = page.locator('#researchRailSpine');
    if (await spine.isVisible()) await spine.click();
    await capture('02-painel-esquerdo-aberto');
    const researchItem = page.locator('.research-item').nth(1);
    if (await researchItem.isVisible()) {
      await researchItem.hover();
      await capture('02b-pesquisa-hover');
      await researchItem.click();
      await capture('02c-pesquisa-inspecionada');
    }
    const pin = page.locator('#pinResearchRail');
    if (await pin.isVisible()) {
      await pin.click();
      await capture('02d-painel-esquerdo-fixado');
      await pin.click();
    }
    if (await spine.isVisible()) await spine.click();
  });
  await safeStep(steps, 'Painel direito: revelar estado aberto e voltar ao recolhido', async () => {
    const spine = page.locator('#statsRailSpine');
    if (await spine.isVisible()) await spine.click();
    await page.waitForTimeout(40);
    await capture('03-painel-direito-aberto');
    const collapse = page.locator('#collapseStats');
    const expand = page.locator('#expandStats');
    if (await expand.isVisible()) {
      await expand.click();
      await capture('03b-estatisticas-completas');
      if (await collapse.isVisible()) await collapse.click();
      await capture('03c-estatisticas-resumidas');
    } else if (await collapse.isVisible()) {
      await capture('03b-estatisticas-completas');
      await collapse.click();
      await capture('03c-estatisticas-resumidas');
    }
    const pin = page.locator('[data-pin-stats]').first();
    if (await pin.isVisible()) {
      await pin.click();
      await capture('03d-painel-direito-fixado');
      await pin.click();
    }
    if (await spine.isVisible()) await spine.click();
  });
  await safeStep(steps, 'Painéis: revelar a combinação visual disponível no desktop', async () => {
    const left = page.locator('#researchRailSpine');
    const right = page.locator('#statsRailSpine');
    if (await left.isVisible()) await left.click();
    if (await right.isVisible()) await right.click();
    await capture('04-paineis-combinados');
    if (await left.isVisible()) await left.click();
    if (await right.isVisible()) await right.click();
  });
  await safeStep(steps, 'Card: expandir/recolher e navegar Itens/Documentos/Atas/Contratos', async () => {
    const summary = page.locator('.candidate-summary').first();
    if (!(await page.locator('.candidate-card').first().evaluate((element) => element.classList.contains('open')))) await summary.click();
    await capture('05-card-itens');
    for (const tab of ['Itens', 'Documentos', 'Atas', 'Contratos']) {
      const button = page.getByRole('button', { name: new RegExp(`^${tab}`) }).first();
      if (await button.isVisible()) {
        await button.click();
        await capture(`06-aba-${tab.toLowerCase()}`);
      }
    }
    if (detailPlacement === 'below') await summary.click();
  });
  await safeStep(steps, 'Card: favorito, mais ações e detalhes', async () => {
    await page.locator('.favorite-btn').first().click();
    await capture('06b-card-favorito');
    await page.locator('.more-btn').first().click();
    const details = page.locator('.details-btn').first();
    if (await details.isVisible()) await details.click();
  });
  await safeStep(steps, 'Multisseleção: Ctrl+clique em dois cards e limpar seleção', async () => {
    const summaries = page.locator('.candidate-summary');
    await summaries.nth(0).click({ modifiers: ['Control'] });
    await summaries.nth(1).click({ modifiers: ['Control'] });
    await capture('07-multisselecao');
    const clear = page.locator('#clearSelection');
    if (await clear.isVisible()) await clear.click();
  });
  await safeStep(steps, 'Maestro: abrir e fechar a janela', async () => {
    await page.locator('#openMaestro').click();
    await capture('08-maestro-aberto');
    await page.locator('#closeMaestro').click();
  });
  await safeStep(steps, 'Toolbar da fila: recolher no scroll e reaparecer ao retornar', async () => {
    await page.evaluate(() => window.scrollTo(0, 450));
    await page.waitForTimeout(60);
    await capture('09-lista-rolada');
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(60);
    await capture('10-lista-topo-restaurado');
  });
  await context.close();
  return { surface: 'prototype', variant, profile, steps, states };
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const results = [];
  for (const profile of profiles) {
    for (const cards of ['normal', 'clean']) {
      for (const detail of ['below', 'lateral']) {
        results.push(await auditPrototype(browser, profile, cards, detail));
      }
    }
  }
  await browser.close();
  fs.writeFileSync(path.join(__dirname, 'results.json'), JSON.stringify(results, null, 2));
  const failures = results.flatMap((result) => result.steps.filter((step) => step.status === 'FAIL').map((step) => ({ surface: result.surface, variant: result.variant, profile: result.profile.id, ...step })));
  console.log(JSON.stringify({ runs: results.length, failures, summaries: results.map((result) => ({ surface: result.surface, variant: result.variant, profile: result.profile.id, states: result.states.map((state) => ({ state: state.state, horizontalOverflow: state.geometry.horizontalOverflow, overlapPairs: state.geometry.overlapPairs, layout: state.layout })) })) }, null, 2));
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
