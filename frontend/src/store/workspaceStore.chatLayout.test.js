// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => {
  localStorage.clear();
  vi.resetModules();
});

it.each(['drawer', 'floating'])('restores the Settings %s layout after a full reload', async (savedLayout) => {
  vi.resetModules();
  localStorage.clear();
  const { useWorkspaceStore } = await import('./workspaceStore');
  useWorkspaceStore.getState().setDefaultChatLayout(savedLayout);
  expect(localStorage.getItem('maestro_default_chat_layout')).toBe(savedLayout);

  vi.resetModules();
  const { useWorkspaceStore: reloadedStore } = await import('./workspaceStore');
  expect(reloadedStore.getState().defaultChatLayout).toBe(savedLayout);
});
