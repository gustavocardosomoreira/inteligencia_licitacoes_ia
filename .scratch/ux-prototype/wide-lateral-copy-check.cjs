const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const localPlaywright = path.resolve(__dirname, '../../frontend/node_modules/playwright');
const playwrightModule = fs.existsSync(localPlaywright)
  ? localPlaywright
  : process.env.PROTOTYPE_PLAYWRIGHT_MODULE;
if (!playwrightModule) throw new Error('Playwright não encontrado; defina PROTOTYPE_PLAYWRIGHT_MODULE para o módulo de outro worktree deste repositório.');
const { chromium } = require(playwrightModule);

(async () => {
  const browser = await chromium.launch({ headless: true });
  const prototypeUrl = process.env.PROTOTYPE_URL
    ? new URL(process.env.PROTOTYPE_URL)
    : pathToFileURL(path.join(__dirname, 'index.html'));
  const cases = [
    { id: 'normal-idle', query: 'cards=normal&detail=side', open: false },
    { id: 'clean-idle', query: 'cards=clean&detail=side', open: false },
    { id: 'normal-open', query: 'cards=normal&detail=side&open=first', open: true },
    { id: 'clean-open', query: 'cards=clean&detail=side&open=first', open: true },
  ];
  for (const viewport of [
    { width: 1920, height: 1080 },
    { width: 1536, height: 864 },
    { width: 1279, height: 900 },
    { width: 390, height: 844 },
  ]) {
    for (const testCase of cases) {
    const page = await browser.newPage({ viewport });
    await page.goto(`${prototypeUrl.href}?${testCase.query}`);
    await page.waitForTimeout(180);
    const geometry = await page.evaluate(() => {
      const box = selector => {
        const node = document.querySelector(selector);
        if (!node) return null;
        const r = node.getBoundingClientRect();
        return { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height), right: Math.round(r.right) };
      };
      return {
        shell: document.querySelector('#prototypeShell')?.className,
        detailPlacementActual: document.querySelector('#prototypeShell')?.dataset.detailPlacementActual,
        workspaceShell: box('.workspace-shell'),
        workspaceMain: box('.workspace-main'),
        workspaceContent: box('.workspace-content'),
        queue: box('.candidate-queue'),
        workArea: box('.work-area'),
        list: box('.candidate-list'),
        firstCard: box('.candidate-card'),
        detail: box('.candidate-card.open .candidate-detail'),
        statsSpine: box('.stats-rail-spine'),
        researchSpine: box('.research-rail-spine'),
        listStyle: (() => {
          const s = getComputedStyle(document.querySelector('.candidate-list'));
          return { flex: s.flex, width: s.width, marginLeft: s.marginLeft, marginRight: s.marginRight, maxWidth: s.maxWidth };
        })(),
        horizontalOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      };
    });
    console.log(`${testCase.id} ${viewport.width}x${viewport.height}`, JSON.stringify(geometry));
    const expectedPlacement = viewport.width >= 1280 ? 'side' : 'below';
    if (geometry.detailPlacementActual !== expectedPlacement) {
      throw new Error(`${testCase.id} ${viewport.width}: esperado detail=${expectedPlacement}, obtido ${geometry.detailPlacementActual}`);
    }
    if (testCase.open && !geometry.detail) {
      throw new Error(`${testCase.id} ${viewport.width}: detalhe deveria estar aberto`);
    }
    if (geometry.horizontalOverflow !== 0) {
      throw new Error(`${testCase.id} ${viewport.width}: overflow horizontal ${geometry.horizontalOverflow}px`);
    }
    await page.close();
    }
  }
  await browser.close();
})();
