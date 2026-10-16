// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, waitFor } from '@testing-library/react';
import { ReportModal } from './ReportModal';
import { useWorkspaceStore } from '../store/workspaceStore';

describe('ReportModal candidate decision semantics', () => {
  const fetchReportPreview = vi.fn();

  afterEach(() => vi.useRealTimers());

  beforeEach(() => {
    fetchReportPreview.mockReset();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      isReportModalOpen: true,
      candidates: [
        { id: 1, title: 'Priorizado', user_disposition: 'prioritized', semantic_triage: 'MATCH' },
        { id: 2, title: 'Excluído', user_disposition: 'excluded', semantic_triage: 'MATCH' },
        { id: 3, title: 'Revisão automática', user_disposition: 'neutral', semantic_triage: 'DISCARD' },
      ],
      fetchReportPreview,
      reportPreviewData: null,
      isFetchingReportPreview: false,
      exportReport: vi.fn(),
      setReportModalOpen: vi.fn(),
    });
  });

  it('omits only reversible user exclusions from the default report sample', async () => {
    render(<ReportModal />);

    await waitFor(() => {
      expect(fetchReportPreview).toHaveBeenCalledWith([1, 3], 'mediana', '', null);
    });
  });

  it('sends the research quantity separately from collected observation quantities', async () => {
    const { getByLabelText } = render(<ReportModal />);

    fireEvent.change(getByLabelText('Quantidade requerida da pesquisa'), {
      target: { value: '25' },
    });

    await waitFor(() => {
      expect(fetchReportPreview).toHaveBeenLastCalledWith([1, 3], 'mediana', '', 25);
    });
  });

  it('keeps the report dialog present for its closing transition before releasing the modal state', () => {
    vi.useFakeTimers();
    useWorkspaceStore.setState({
      setReportModalOpen: vi.fn(open => useWorkspaceStore.setState({ isReportModalOpen: open })),
    });
    render(<ReportModal />);

    const dialog = document.querySelector('.report-modal');
    fireEvent.click(document.querySelector('.report-modal-close'));

    expect(dialog.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(180));
    expect(document.querySelector('[role="dialog"]')).toBeNull();
  });

  it('closes immediately when reduced motion is enabled', () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn(() => ({ matches: true }));
    const setReportModalOpen = vi.fn(open => useWorkspaceStore.setState({ isReportModalOpen: open }));
    useWorkspaceStore.setState({ setReportModalOpen });

    try {
      render(<ReportModal />);
      fireEvent.click(document.querySelector('.report-modal-close'));

      expect(setReportModalOpen).toHaveBeenCalledWith(false);
      expect(document.querySelector('[role="dialog"]')).toBeNull();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });
});
