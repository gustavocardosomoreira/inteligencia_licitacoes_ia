// @vitest-environment jsdom
import { describe, it, expect } from 'vitest';

export const formatValorEstimadoText = (val, isSigiloso) => {
  if (isSigiloso || val === -1) {
    return 'Sigiloso';
  }
  if (val === null || val === undefined || val === 0) {
    return 'Não capturado';
  }
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
};

export const formatValorHomologadoText = (val) => {
  if (val === null || val === undefined) {
    return 'Não capturado';
  }
  if (val === 0 || val === 0.0) {
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(0);
  }
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
};

describe('Valor Estimado 3-State Formatter', () => {
  it('should return "Não capturado" when value is null, undefined, or 0', () => {
    expect(formatValorEstimadoText(null, false)).toBe('Não capturado');
    expect(formatValorEstimadoText(undefined, false)).toBe('Não capturado');
    expect(formatValorEstimadoText(0, false)).toBe('Não capturado');
  });

  it('should return "Sigiloso" when isSigiloso is true or value is -1', () => {
    expect(formatValorEstimadoText(150000, true)).toBe('Sigiloso');
    expect(formatValorEstimadoText(-1, false)).toBe('Sigiloso');
  });

  it('should return formatted currency when positive captured value exists', () => {
    const result = formatValorEstimadoText(150000, false);
    expect(result).toContain('150.000,00');
  });
});

describe('Valor Homologado Formatter', () => {
  it('should return "Não capturado" when value is null or undefined', () => {
    expect(formatValorHomologadoText(null)).toBe('Não capturado');
    expect(formatValorHomologadoText(undefined)).toBe('Não capturado');
  });

  it('should return R$ 0,00 when value is 0 (not homologado yet)', () => {
    const result = formatValorHomologadoText(0);
    expect(result).toContain('0,00');
  });

  it('should return formatted currency when positive homologated value exists', () => {
    const result = formatValorHomologadoText(145000.50);
    expect(result).toContain('145.000,50');
  });
});
