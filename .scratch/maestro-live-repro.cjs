const { chromium } = require('../frontend/node_modules/playwright');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
  });

  await page.goto('https://frontend-dev-5151.up.railway.app/ux-prototype/', {
    waitUntil: 'networkidle',
  });
  await page.waitForSelector('.maestro-launcher');

  const snapshot = async (label) =>
    page.evaluate((currentLabel) => {
      const el = document.querySelector('.maestro-launcher');
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      const ancestors = [];
      let node = el.parentElement;

      while (node) {
        const ancestorStyle = getComputedStyle(node);
        ancestors.push({
          tag: node.tagName,
          className: node.className,
          position: ancestorStyle.position,
          transform: ancestorStyle.transform,
          filter: ancestorStyle.filter,
          perspective: ancestorStyle.perspective,
          contain: ancestorStyle.contain,
          willChange: ancestorStyle.willChange,
          overflow: ancestorStyle.overflow,
          overflowY: ancestorStyle.overflowY,
        });
        node = node.parentElement;
      }

      return {
        label: currentLabel,
        scrollY: window.scrollY,
        innerHeight: window.innerHeight,
        documentHeight: document.documentElement.scrollHeight,
        htmlClass: document.documentElement.className,
        bodyClass: document.body.className,
        appClass: document.querySelector('.app-container')?.className,
        rect: {
          top: rect.top,
          right: rect.right,
          bottom: rect.bottom,
          left: rect.left,
          width: rect.width,
          height: rect.height,
        },
        computed: {
          position: style.position,
          top: style.top,
          right: style.right,
          bottom: style.bottom,
          left: style.left,
          transform: style.transform,
        },
        candidateScrollTop: document.querySelector('.candidate-list')?.scrollTop,
        ancestors,
      };
    }, label);

  const before = await snapshot('before');
  await page.evaluate(() => {
    window.scrollTo(
      0,
      Math.max(
        600,
        document.documentElement.scrollHeight - window.innerHeight,
      ),
    );
  });
  await page.waitForTimeout(150);
  const after = await snapshot('after');
  const drift = Math.abs(after.rect.top - before.rect.top);

  console.log(
    JSON.stringify(
      {
        before,
        after,
        drift,
        verdict: drift <= 1 && after.scrollY > 0 ? 'PASS' : 'FAIL',
      },
      null,
      2,
    ),
  );

  await browser.close();
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
