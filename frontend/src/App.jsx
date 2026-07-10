import React, { useState } from 'react';
import './index.css';

function App() {
  const [activeTab, setActiveTab] = useState('pesquisa');
  const [query, setQuery] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const handleSearch = (e) => {
    e.preventDefault();
    setIsLoading(true);
    // Simulating API call
    setTimeout(() => setIsLoading(false), 2000);
  };

  return (
    <div style={{ display: 'flex', minHeight: '100vh' }}>
      
      {/* Sidebar - Glassmorphism */}
      <aside className="glass-panel" style={{ 
        width: '280px', 
        margin: '20px', 
        padding: '24px',
        display: 'flex',
        flexDirection: 'column',
        gap: '24px'
      }}>
        <div>
          <h2 style={{ fontSize: '1.25rem', color: 'var(--accent-primary)' }}>Inteligência</h2>
          <h2 style={{ fontSize: '1.25rem' }}>de Licitações IA</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginTop: '8px' }}>
            Triagem Semântica & Benchmarking
          </p>
        </div>

        <nav style={{ display: 'flex', flexDirection: 'column', gap: '8px', flex: 1 }}>
          <button 
            className={`btn ${activeTab === 'pesquisa' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ justifyContent: 'flex-start' }}
            onClick={() => setActiveTab('pesquisa')}
          >
            Pesquisa de Mercado
          </button>
          <button 
            className={`btn ${activeTab === 'etp' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ justifyContent: 'flex-start' }}
            onClick={() => setActiveTab('etp')}
          >
            Benchmarking ETP
          </button>
        </nav>

        <div style={{ paddingTop: '20px', borderTop: '1px solid var(--border-color)' }}>
          <button className="btn btn-secondary" style={{ width: '100%', fontSize: '0.85rem' }}>
            Forçar Backup Drive
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main style={{ flex: 1, padding: '40px 40px 40px 0' }}>
        <div className="animate-fade-in">
          <header style={{ marginBottom: '40px' }}>
            <h1 style={{ fontSize: '2.5rem', marginBottom: '8px' }}>
              {activeTab === 'pesquisa' ? 'Pesquisa de Mercado Inteligente' : 'Benchmarking para ETP'}
            </h1>
            <p style={{ color: 'var(--text-secondary)', fontSize: '1.1rem' }}>
              Descreva o objeto da sua contratação e a IA fará a triagem completa no PNCP.
            </p>
          </header>

          {/* Search Area */}
          <div className="glass-panel" style={{ padding: '32px', marginBottom: '40px' }}>
            <form onSubmit={handleSearch} style={{ display: 'flex', gap: '16px', alignItems: 'flex-start' }}>
              <div style={{ flex: 1 }}>
                <textarea 
                  className="input-field" 
                  rows="3" 
                  placeholder="Ex: Contratação de empresa especializada na prestação de serviços de limpeza e conservação com dedicação exclusiva de mão de obra..."
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  style={{ resize: 'vertical' }}
                />
              </div>
              <button 
                type="submit" 
                className="btn btn-primary" 
                style={{ height: '50px', padding: '0 32px' }}
                disabled={isLoading}
              >
                {isLoading ? 'Analisando...' : 'Pesquisar no PNCP'}
              </button>
            </form>
          </div>

          {/* Empty State / Loading State */}
          {isLoading && (
            <div style={{ textAlign: 'center', padding: '60px', color: 'var(--text-muted)' }}>
              <div style={{ 
                width: '40px', height: '40px', 
                border: '3px solid var(--border-color)', 
                borderTopColor: 'var(--accent-primary)', 
                borderRadius: '50%', 
                animation: 'spin 1s linear infinite',
                margin: '0 auto 20px'
              }} />
              <p>A IA está interpretando os critérios, varrendo o PNCP e triando os candidatos...</p>
              <style>{`@keyframes spin { 100% { transform: rotate(360deg); } }`}</style>
            </div>
          )}

          {!isLoading && query === '' && (
            <div className="glass-panel" style={{ padding: '60px', textAlign: 'center', borderStyle: 'dashed' }}>
              <h3 style={{ color: 'var(--text-muted)' }}>Pronto para iniciar a triagem</h3>
              <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', marginTop: '8px' }}>
                O sistema usará a base de conhecimento para classificar a complexidade e avaliar o escopo.
              </p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
