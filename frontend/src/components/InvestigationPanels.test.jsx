// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

import { InvestigationIndexPanel, ResearchArtifactPanel } from './InvestigationPanels';


describe('Investigation read-only surfaces (#150)', () => {
  beforeEach(() => {
    global.fetch = vi.fn();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('keeps historical and refreshed populations visible without inventing locators', async () => {
    fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        investigation_id: 'investigation-150',
        question: 'Qual a cobertura da pesquisa?',
        selected_scope_id: 'scope-refreshed',
        sources: ['PNCP-150', 'PNCP-151'],
        syntheses: [
          {
            scope: { id: 'scope-historical', population_count: 1, candidate_ids: [1501] },
            coverage: { resolved: [1501], unresolved: [], excluded: [], contradictory: [], covered_count: 1, population_count: 1 },
            conclusions: [{ text: 'Síntese histórica', evidence_ids: ['observation-historical'] }],
            important_source_refs: ['PNCP-150'],
            admitted_evidence_refs: ['observation-historical'],
            admitted_evidence: [{
              id: 'observation-historical',
              candidate_id: 1501,
              source_reference: 'PNCP-150',
              source_url: 'https://pncp.gov.br/app/editais/150',
              quote: 'Evidência que sustentou a síntese histórica.',
              locator: 'document:edital.pdf#item=garantia',
            }],
            limitations: [],
            open_questions: [],
            recently_added_candidate_ids: [],
            is_current: false,
          },
          {
            scope: { id: 'scope-refreshed', population_count: 2, candidate_ids: [1501, 1502] },
            coverage: { resolved: [1501], unresolved: [1502], excluded: [], contradictory: [], covered_count: 1, population_count: 2 },
            conclusions: [{ text: 'Síntese refreshed', evidence_ids: ['observation-without-page'] }],
            limitations: ['Candidato 1502 pendente'],
            open_questions: ['Revisar candidato 1502'],
            recently_added_candidate_ids: [1502],
            is_current: true,
          },
        ],
        conclusions: [
          { text: 'Síntese refreshed', evidence_ids: ['observation-without-page'] },
          { text: 'Síntese da segunda fonte', evidence_ids: ['observation-second-source'] },
        ],
        limitations: ['Candidato 1502 pendente'],
        open_questions: ['Revisar candidato 1502'],
        admitted_evidence: [{
          id: 'observation-without-page',
          candidate_id: 1501,
          source_reference: 'PNCP-150',
          source_url: 'https://pncp.gov.br/app/editais/150',
          quote: 'Trecho verificado sem página persistida.',
          locator: 'document:edital.pdf',
        }, {
          id: 'observation-second-source',
          candidate_id: 1502,
          source_reference: 'PNCP-151',
          source_url: 'https://pncp.gov.br/app/editais/151',
          quote: 'Segundo trecho admitido que sustenta a mesma conclusão.',
          locator: 'document:anexo.pdf#item=garantia',
        }],
        benchmarking_notice: 'Nenhum Benchmarking Finding canônico foi admitido; a síntese permanece conversacional.',
      }),
    });

    const onRecentlyAdded = vi.fn();
    const onLocator = vi.fn();
    window.addEventListener('maestro:recently_added_candidates', onRecentlyAdded);
    window.addEventListener('maestro:evidence_locator', onLocator);
    render(
      <ResearchArtifactPanel
        workspaceId="ws-150"
        investigationId="investigation-150"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByText('Qual a cobertura da pesquisa?')).toBeDefined();
    expect(screen.getByText(/Histórico · 1 candidato/)).toBeDefined();
    expect(screen.getByText(/Atual · 2 candidatos/)).toBeDefined();
    expect(screen.getByText(/Cobertura: 1\/1/)).toBeDefined();
    expect(screen.getByText(/Cobertura: 1\/2/)).toBeDefined();
    expect(screen.getByText('Síntese histórica')).toBeDefined();
    expect(screen.getAllByText('Síntese refreshed').length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: /document:edital\.pdf#item=garantia/i })).toBeDefined();
    expect(screen.getByText(/Nenhum Benchmarking Finding canônico foi admitido/)).toBeDefined();
    const conclusionsSection = screen.getByLabelText('Conclusões');
    const selectedConclusion = within(conclusionsSection).getByText('Síntese refreshed').closest('li');
    expect(selectedConclusion).not.toBeNull();
    const firstSupportingLocator = within(selectedConclusion).getByRole('button', {
      name: /^Abrir evidência document:edital\.pdf$/i,
    });
    expect(within(selectedConclusion).getByText('Fonte: PNCP-150')).toBeDefined();
    expect(within(selectedConclusion).queryByText('Fonte: PNCP-151')).toBeNull();
    const secondConclusion = within(conclusionsSection).getByText('Síntese da segunda fonte').closest('li');
    expect(secondConclusion).not.toBeNull();
    const secondSourceLocator = within(secondConclusion).getByRole('button', {
      name: /Abrir evidência document:anexo\.pdf#item=garantia/i,
    });
    expect(within(secondConclusion).getByText('Fonte: PNCP-151')).toBeDefined();
    expect(within(secondConclusion).queryByText('Fonte: PNCP-150')).toBeNull();
    fireEvent.click(firstSupportingLocator);
    fireEvent.click(secondSourceLocator);
    expect(onLocator).toHaveBeenCalledTimes(2);
    expect(onLocator.mock.calls.map(([event]) => event.detail.evidence_id)).toEqual([
      'observation-without-page',
      'observation-second-source',
    ]);
    expect(screen.queryByText(/Página/)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Destacar 1 recém-adicionado/i }));
    await waitFor(() => {
      expect(onRecentlyAdded).toHaveBeenCalledTimes(1);
      expect(onRecentlyAdded.mock.calls[0][0].detail).toEqual({ candidate_ids: [1502] });
    });
    window.removeEventListener('maestro:recently_added_candidates', onRecentlyAdded);
    window.removeEventListener('maestro:evidence_locator', onLocator);
  });

  it('lists application-owned investigations and opens an artifact without requiring a child trajectory', async () => {
    fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ([{
        id: 'investigation-150',
        question: 'Qual a cobertura da pesquisa?',
        summary: 'Cobertura de notebooks',
        primary_capability: 'pesquisa_precos',
        status: 'active',
        candidate_count: 2,
        scope: { id: 'scope-refreshed', population_count: 2 },
      }]),
    });
    const onOpenArtifact = vi.fn();

    render(
      <InvestigationIndexPanel
        workspaceId="ws-150"
        onClose={vi.fn()}
        onOpenArtifact={onOpenArtifact}
      />,
    );

    expect(screen.getByTestId('investigation-index-panel')).toBe(document.activeElement);
    expect(await screen.findByText('Cobertura de notebooks')).toBeDefined();
    expect(screen.getByText('Qual a cobertura da pesquisa?')).toBeDefined();
    expect(screen.getByText(/2 candidatos · active · pesquisa_precos/)).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: /Abrir Research Artifact: Cobertura de notebooks/i }));
    expect(onOpenArtifact).toHaveBeenCalledWith('investigation-150');
  });
});
