// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateQueue } from './CandidateQueue';

vi.mock('./CandidateCard', () => ({
  CandidateCard: ({ candidate, isHighlighted }) => (
    <div data-testid={`candidate-${candidate.id}`} data-highlighted={String(Boolean(isHighlighted))}>
      {candidate.title}
    </div>
  ),
}));

vi.mock('./PrototypeSwitcher', () => ({
  PrototypeSwitcher: () => null,
}));

describe('Candidate Browser recently-added lens (#150)', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      candidates: [
        { id: 1501, title: 'Notebook histórico' },
        { id: 1502, title: 'Notebook novo' },
      ],
      isLoadingCandidates: false,
      isDownloadingZip: false,
      downloadAllFilesZip: vi.fn(),
    });
  });

  afterEach(() => cleanup());

  it('uses a reversible view lens without duplicating canonical candidate membership', () => {
    render(<CandidateQueue />);
    expect(screen.getByRole('tab', { name: /Editais/ })).toBeDefined();

    act(() => {
      window.dispatchEvent(new CustomEvent('maestro:recently_added_candidates', {
        detail: { candidate_ids: [1502] },
      }));
    });

    const lens = screen.getByRole('button', { name: /Recém-adicionados \(1\)/i });
    expect(lens.getAttribute('aria-pressed')).toBe('false');
    expect(screen.getByTestId('candidate-1502').dataset.highlighted).toBe('true');

    fireEvent.click(lens);
    expect(lens.getAttribute('aria-pressed')).toBe('true');
    expect(screen.queryByTestId('candidate-1501')).toBeNull();
    expect(screen.getByTestId('candidate-1502')).toBeDefined();
    expect(useWorkspaceStore.getState().candidates).toHaveLength(2);

    fireEvent.click(lens);
    expect(screen.getByTestId('candidate-1501')).toBeDefined();
    expect(screen.getByTestId('candidate-1502')).toBeDefined();
    expect(useWorkspaceStore.getState().candidates).toHaveLength(2);
  });

  it('reports the exact Editais that remain visible when the recently-added lens is active', async () => {
    const onVisibleCandidateIdsChange = vi.fn();
    render(<CandidateQueue onVisibleCandidateIdsChange={onVisibleCandidateIdsChange} />);

    await waitFor(() => {
      expect(onVisibleCandidateIdsChange).toHaveBeenLastCalledWith(['1501', '1502']);
    });

    act(() => {
      window.dispatchEvent(new CustomEvent('maestro:recently_added_candidates', {
        detail: { candidate_ids: [1502] },
      }));
    });
    fireEvent.click(screen.getByRole('button', { name: /Recém-adicionados \(1\)/i }));

    await waitFor(() => {
      expect(onVisibleCandidateIdsChange).toHaveBeenLastCalledWith(['1502']);
    });
  });
});
