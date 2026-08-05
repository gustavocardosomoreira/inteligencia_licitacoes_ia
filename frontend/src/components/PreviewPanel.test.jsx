// @vitest-environment jsdom
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { PreviewPanel } from './PreviewPanel';

describe('PreviewPanel Component (No Classification Badges TDD)', () => {
  it('should NOT render Resultado da Triagem IA or Classificação: MATCH text', () => {
    render(<PreviewPanel />);
    expect(screen.queryByText(/Resultado da Triagem IA/i)).toBeNull();
    expect(screen.queryByText(/Classificação:/i)).toBeNull();
  });
});
