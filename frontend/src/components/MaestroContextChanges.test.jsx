// @vitest-environment jsdom
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MaestroContextChanges } from './MaestroContextChanges';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('opens the actual revision represented by each historical change chip', async () => {
  const records = [
    { revision_id: 'rev-1', sequence: 1, confirmed_at: '2026-12-01T10:00:00Z' },
    { revision_id: 'rev-2', sequence: 2, confirmed_at: '2026-12-02T10:00:00Z' },
    { revision_id: 'rev-3', sequence: 3, confirmed_at: '2026-12-03T10:00:00Z' },
  ];
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => records })));
  const onOpen = vi.fn();
  render(<MaestroContextChanges workspaceId="ws-1" activeRevision="rev-3" threadId="conversation" isRunning={false} onOpen={onOpen} />);
  const chips = await screen.findAllByRole('button', { name: 'Referencial atualizado' });
  expect(chips).toHaveLength(2);
  fireEvent.click(chips[0]);
  fireEvent.click(chips[1]);
  expect(onOpen.mock.calls.map(([, section, revision]) => [section, revision])).toEqual([['items', 'rev-2'], ['items', 'rev-3']]);
});
