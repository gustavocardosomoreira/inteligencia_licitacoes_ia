// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';

import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateQueue } from './CandidateQueue';

vi.mock('./CandidateCard', () => ({
  CandidateCard: ({ candidate, isHighlighted, isSelected, onToggleSelection }) => (
    <div data-testid={`candidate-${candidate.id}`} data-highlighted={String(Boolean(isHighlighted))}>
      {candidate.title}
      <input
        type="checkbox"
        aria-label={`Selecionar ${candidate.title}`}
        checked={isSelected}
        onChange={() => onToggleSelection(candidate.id)}
      />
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
      downloadSelectedFilesZip: vi.fn(),
    });
  });

  afterEach(() => cleanup());

  it('uses a reversible view lens without duplicating canonical candidate membership', () => {
    render(<CandidateQueue />);
    expect(screen.getByText('Todos (2)')).toBeDefined();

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

  it('downloads only the candidates explicitly selected in the browser', () => {
    const downloadSelectedFilesZip = vi.fn();
    useWorkspaceStore.setState({ downloadSelectedFilesZip });
    render(<CandidateQueue />);

    const downloadButton = screen.getByRole('button', { name: /Baixar ZIPs selecionados \(0\)/i });
    expect(downloadButton.disabled).toBe(true);

    fireEvent.click(screen.getByRole('checkbox', { name: 'Selecionar Notebook histórico' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Selecionar Notebook novo' }));

    const enabledButton = screen.getByRole('button', { name: /Baixar ZIPs selecionados \(2\)/i });
    expect(enabledButton.disabled).toBe(false);
    fireEvent.click(enabledButton);
    expect(downloadSelectedFilesZip).toHaveBeenCalledWith([1501, 1502]);
  });
});
