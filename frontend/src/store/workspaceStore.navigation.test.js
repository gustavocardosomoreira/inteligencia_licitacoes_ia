// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => {
  delete document.startViewTransition;
  localStorage.clear();
  vi.resetModules();
});

it('wraps app-tab changes in a view transition when the browser supports it', async () => {
  const startViewTransition = vi.fn((update) => {
    update();
    return { finished: Promise.resolve() };
  });
  document.startViewTransition = startViewTransition;

  const { useWorkspaceStore } = await import('./workspaceStore');
  useWorkspaceStore.getState().setActiveTab('config');

  expect(startViewTransition).toHaveBeenCalledOnce();
  expect(useWorkspaceStore.getState().activeTab).toBe('config');
});

it('changes app tabs immediately when view transitions are unavailable', async () => {
  const { useWorkspaceStore } = await import('./workspaceStore');
  useWorkspaceStore.getState().setActiveTab('workspace');

  expect(useWorkspaceStore.getState().activeTab).toBe('workspace');
});
