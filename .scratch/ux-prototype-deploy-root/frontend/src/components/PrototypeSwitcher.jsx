import React from 'react';

export function PrototypeSwitcher({ variants, currentVariant, onSelectVariant }) {
  const currentIndex = variants.findIndex((v) => v.key === currentVariant);

  const goPrev = () => {
    const prevIdx = (currentIndex - 1 + variants.length) % variants.length;
    onSelectVariant(variants[prevIdx].key);
  };

  const goNext = () => {
    const nextIdx = (currentIndex + 1) % variants.length;
    onSelectVariant(variants[nextIdx].key);
  };

  const currentObj = variants[currentIndex] || variants[0];

  return (
    <div
      style={{
        position: 'fixed',
        bottom: '24px',
        left: '50%',
        transform: 'translateX(-50%)',
        zIndex: 9999,
        backgroundColor: '#0f172a',
        color: '#ffffff',
        padding: '10px 24px',
        borderRadius: '999px',
        boxShadow: '0 16px 40px rgba(0, 0, 0, 0.4)',
        display: 'flex',
        alignItems: 'center',
        gap: '16px',
        fontFamily: 'sans-serif',
        fontSize: '13px',
        border: '1px solid rgba(255, 255, 255, 0.2)'
      }}
    >
      <button
        onClick={goPrev}
        style={{
          background: 'rgba(255,255,255,0.1)',
          border: 'none',
          color: '#ffffff',
          cursor: 'pointer',
          fontSize: '14px',
          fontWeight: 'bold',
          padding: '4px 10px',
          borderRadius: '6px'
        }}
        title="Variante Anterior (Seta Esquerda)"
      >
        ← Anterior
      </button>

      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <span style={{ backgroundColor: '#0284c7', padding: '2px 8px', borderRadius: '12px', fontWeight: '700', fontSize: '11px', letterSpacing: '0.5px' }}>
          PROTÓTIPO UI
        </span>
        <span style={{ fontWeight: '600' }}>
          Variante {currentObj.key}: {currentObj.name}
        </span>
      </div>

      <button
        onClick={goNext}
        style={{
          background: 'rgba(255,255,255,0.1)',
          border: 'none',
          color: '#ffffff',
          cursor: 'pointer',
          fontSize: '14px',
          fontWeight: 'bold',
          padding: '4px 10px',
          borderRadius: '6px'
        }}
        title="Próxima Variante (Seta Direita)"
      >
        Próxima →
      </button>
    </div>
  );
}
