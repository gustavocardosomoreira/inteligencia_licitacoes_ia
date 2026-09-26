const { chromium } = require('../../frontend/node_modules/playwright');

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  });
  const base = 'file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/ux-prototype/index.html?toolbar=a&detail=below';
  const widths = [1600, 1200, 901, 900, 899, 768, 561, 560, 390];

  const snapshot = async page => page.evaluate(() => {
    const rect = selector => {
      const el = document.querySelector(selector);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return {
        display: cs.display,
        position: cs.position,
        x: Math.round(r.x),
        y: Math.round(r.y),
        width: Math.round(r.width),
        height: Math.round(r.height),
      };
    };
    return {
      mode: document.querySelector('.workspace-shell')?.dataset.sidePanelMode,
      mobile: document.querySelector('.workspace-shell')?.classList.contains('view-mobile-prototype'),
      overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      left: rect('.research-rail'),
      leftSpine: rect('.research-rail-spine'),
      list: rect('.candidate-list'),
      rightSpine: rect('.stats-rail-spine'),
      right: rect('.side-rail'),
    };
  });

  for (const cards of ['normal', 'clean']) {
    for (const width of widths) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      await page.goto(`${base}&cards=${cards}`);
      const data = await snapshot(page);
      console.log('MATRIX', cards, width, JSON.stringify(data));
      await page.close();
    }
  }

  for (const cards of ['normal', 'clean']) {
    const page = await browser.newPage({ viewport: { width: 900, height: 800 } });
    await page.goto(`${base}&cards=${cards}`);
    await page.click('#researchRailSpine');
    await page.click('#statsRailSpine');
    const opened = await snapshot(page);
    console.log('OPEN900', cards, JSON.stringify(opened));
    await page.evaluate(() => scrollTo(0, 500));
    const scrolled = await snapshot(page);
    console.log('SCROLL900', cards, JSON.stringify(scrolled));
    await page.screenshot({ path: `.scratch/ux-prototype/_verify-unified-900-${cards}.png`, fullPage: false });
    await page.close();
  }

  for (const cards of ['normal', 'clean']) {
    const page = await browser.newPage({ viewport: { width: 899, height: 800 } });
    await page.goto(`${base}&cards=${cards}`);
    await page.click('#researchRailSpine');
    console.log('DRAWER899', cards, JSON.stringify(await snapshot(page)));
    await page.screenshot({ path: `.scratch/ux-prototype/_verify-unified-899-${cards}.png`, fullPage: false });
    await page.close();
  }

  const page = await browser.newPage({ viewport: { width: 560, height: 800 } });
  await page.goto(`${base}&cards=clean`);
  console.log('MOBILE560', JSON.stringify(await snapshot(page)));
  await page.screenshot({ path: '.scratch/ux-prototype/_verify-unified-560-mobile.png', fullPage: false });
  await page.close();

  await browser.close();
})();
