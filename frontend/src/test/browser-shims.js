// jsdom has no layout engine. Keep browser-only layout APIs inert in unit
// tests; real scrolling, resizing and focus are exercised in Playwright.
if (typeof window !== 'undefined') {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  window.matchMedia ??= (media) => ({
    matches: false, media,
    addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, dispatchEvent() { return true; },
  });
  HTMLElement.prototype.scrollTo ??= function ({ top = 0, left = 0 } = {}) {
    this.scrollTop = top;
    this.scrollLeft = left;
  };
}
