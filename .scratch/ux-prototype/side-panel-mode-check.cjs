const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

const localPlaywright = path.resolve(__dirname, '../../frontend/node_modules/playwright');
const playwrightModule = fs.existsSync(localPlaywright)
  ? localPlaywright
  : process.env.PROTOTYPE_PLAYWRIGHT_MODULE;

if (!playwrightModule) {
  throw new Error('Playwright não encontrado; defina PROTOTYPE_PLAYWRIGHT_MODULE.');
}

const { chromium } = require(playwrightModule);

function closeEnough(a, b, tolerance = 1) {
  return Math.abs(a - b) <= tolerance;
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1980, height: 900 } });
  const prototypeUrl = pathToFileURL(path.join(__dirname, 'index.html'));

  try {
    await page.goto(`${prototypeUrl.href}?cards=clean&detail=side`);
    await page.locator('#prototypeShell').waitFor();
    await page.waitForTimeout(80);

    const modeClosed = await page.locator('#prototypeShell').getAttribute('data-side-panel-mode');
    if (modeClosed !== 'panel') {
      throw new Error(`detalhe fechado: esperado panel, recebido ${modeClosed}`);
    }
    const idleWorkspaceWidth = await page.locator('.workspace-shell').evaluate(node => node.getBoundingClientRect().width);
    if (!closeEnough(idleWorkspaceWidth, 1560)) {
      throw new Error(`detalhe fechado: workspace deveria preservar 1560px, recebido ${idleWorkspaceWidth}`);
    }

    await page.locator('.candidate-card .details-btn').first().click();
    await page.waitForTimeout(80);

    const modeOpen = await page.locator('#prototypeShell').getAttribute('data-side-panel-mode');
    if (modeOpen !== 'drawer') {
      throw new Error(`detalhe lateral aberto: esperado drawer, recebido ${modeOpen}`);
    }

    await page.locator('#statsRailSpine').click();
    await page.waitForTimeout(80);

    const geometry = await page.evaluate(() => {
      const rect = (selector) => {
        const node = document.querySelector(selector);
        if (!node) return null;
        const r = node.getBoundingClientRect();
        return { left: r.left, right: r.right, width: r.width };
      };
      return {
        panel: rect('#sideRail'),
        spine: rect('#statsRailSpine'),
      };
    });

    if (!geometry.panel || !geometry.spine) {
      throw new Error('painel direito ou barra fina não encontrado');
    }

    if (!closeEnough(geometry.spine.right, geometry.panel.left)) {
      throw new Error(
        `barra fina não acompanha o painel: spine.right=${geometry.spine.right}, panel.left=${geometry.panel.left}`
      );
    }

    await page.setViewportSize({ width: 1536, height: 900 });
    await page.waitForTimeout(80);
    const modeNarrowOpen = await page.locator('#prototypeShell').getAttribute('data-side-panel-mode');
    if (modeNarrowOpen !== 'drawer') {
      throw new Error(`1536px com detalhe lateral: esperado drawer, recebido ${modeNarrowOpen}`);
    }

    await page.setViewportSize({ width: 2400, height: 900 });
    await page.waitForTimeout(80);
    const modeWideOpen = await page.locator('#prototypeShell').getAttribute('data-side-panel-mode');
    if (modeWideOpen !== 'panel') {
      throw new Error(`2400px com detalhe lateral: esperado panel, recebido ${modeWideOpen}`);
    }
    const wideGeometry = await page.evaluate(() => {
      const panel = document.querySelector('#sideRail').getBoundingClientRect();
      const spine = document.querySelector('#statsRailSpine').getBoundingClientRect();
      return {
        panel: { left: panel.left, right: panel.right, width: panel.width },
        spine: { left: spine.left, right: spine.right, width: spine.width },
      };
    });
    if (!closeEnough(wideGeometry.spine.right, wideGeometry.panel.left)) {
      throw new Error(
        `2400px: barra fina não acompanha o painel docked: spine.right=${wideGeometry.spine.right}, panel.left=${wideGeometry.panel.left}`
      );
    }

    await page.setViewportSize({ width: 1980, height: 900 });
    await page.waitForTimeout(80);
    await page.locator('.candidate-card .details-btn').first().click();
    await page.waitForTimeout(80);
    const modeClosedAgain = await page.locator('#prototypeShell').getAttribute('data-side-panel-mode');
    const restoredWorkspaceWidth = await page.locator('.workspace-shell').evaluate(node => node.getBoundingClientRect().width);
    if (modeClosedAgain !== 'panel' || !closeEnough(restoredWorkspaceWidth, 1560)) {
      throw new Error(
        `fechar detalhe deveria restaurar panel/1560px, recebido ${modeClosedAgain}/${restoredWorkspaceWidth}px`
      );
    }

    console.log(JSON.stringify({
      modeClosed,
      idleWorkspaceWidth,
      modeOpen,
      geometry,
      modeNarrowOpen,
      modeWideOpen,
      wideGeometry,
      modeClosedAgain,
      restoredWorkspaceWidth,
    }));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
