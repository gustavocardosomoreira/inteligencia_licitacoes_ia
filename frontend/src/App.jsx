import React, { useState, useEffect } from 'react';
import './index.css';

// Base URL for API
const API_BASE = import.meta.env.VITE_API_URL || (window.location.hostname === 'localhost' ? 'http://localhost:8000/api' : '/api');

function App() {
  const [activeTab, setActiveTab] = useState('pesquisa'); // 'pesquisa', 'history', 'config'
  
  // Workflow State
  const [threadId, setThreadId] = useState(null);
  const [workflowStatus, setWorkflowStatus] = useState('idle'); // 'idle', 'generating_criteria', 'criteria_ready', 'processing_triage', 'triage_ready', 'finalizing', 'completed', 'paused'
  const [statusMessage, setStatusMessage] = useState('');
  const [descricaoNecessidade, setDescricaoNecessidade] = useState('');
  const [dataInicial, setDataInicial] = useState('2026-07-01');
  const [dataFinal, setDataFinal] = useState('');
  const [statusFilter, setStatusFilter] = useState('todos'); // PNCP status filter
  const [modo, setModo] = useState('pesquisa_mercado'); // 'pesquisa_mercado' or 'benchmarking'
  
  // Step 1: Criteria data
  const [criterios, setCriterios] = useState(null);
  const [feedbackCriterios, setFeedbackCriterios] = useState('');
  
  // Step 2: Triage results
  const [resultadosTriagem, setResultadosTriagem] = useState([]);
  const [excluidosIds, setExcluidosIds] = useState([]);
  const [feedbackTriagem, setFeedbackTriagem] = useState('');
  
  // Telemetry & Progress state
  const [progress, setProgress] = useState({ processed: 0, total: 0 });
  const [llmLogs, setLlmLogs] = useState([]);
  const [showLogsConsole, setShowLogsConsole] = useState(false);
  const [showCriteriaDetail, setShowCriteriaDetail] = useState(false);
  // Rate-limit cooldown state: { [model]: { reason, remaining_seconds, name } }
  const [cooldowns, setCooldowns] = useState({});
  // Pre-search counts: { [term]: count }
  const [preSearchCounts, setPreSearchCounts] = useState({});
  const [isFetchingCounts, setIsFetchingCounts] = useState(false);
  
  // LLM Configurations State
  const [providers, setProviders] = useState([]);
  const [isEditingProvider, setIsEditingProvider] = useState(false);
  const [editingProvider, setEditingProvider] = useState(null);
  
  // History State
  const [history, setHistory] = useState([]);
  
  // Toggle cloud/local
  const [localCloudToggle, setLocalCloudToggle] = useState('cloud'); // 'cloud' or 'local'

  // Countdown ticker: decrement each active cooldown by 1s every second
  useEffect(() => {
    const hasCooldowns = Object.keys(cooldowns).length > 0;
    if (!hasCooldowns) return;
    const timer = setInterval(() => {
      setCooldowns(prev => {
        const next = {};
        for (const [model, info] of Object.entries(prev)) {
          const remaining = info.remaining_seconds - 1;
          if (remaining > 0) {
            next[model] = { ...info, remaining_seconds: remaining };
          }
        }
        return next;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [cooldowns]);

  // Load providers and history at startup
  useEffect(() => {
    fetchProviders();
    fetchHistory();
    requestNotificationPermission();
  }, []);

  const requestNotificationPermission = () => {
    if ('Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission();
    }
  };

  const triggerBrowserNotification = (title, body) => {
    if ('Notification' in window && Notification.permission === 'granted') {
      new Notification(title, { body, icon: '/favicon.ico' });
    }
  };

  const fetchProviders = async () => {
    try {
      const res = await fetch(`${API_BASE}/config/llm`);
      if (res.ok) {
        const data = await res.json();
        setProviders(data);
        // Sync localCloudToggle based on enabled providers
        const anyCloudEnabled = data.some(p => p.enabled && !p.model.startsWith('ollama'));
        setLocalCloudToggle(anyCloudEnabled ? 'cloud' : 'local');
      }
    } catch (err) {
      console.error("Erro ao buscar provedores:", err);
    }
  };

  const fetchHistory = async () => {
    try {
      const res = await fetch(`${API_BASE}/workflow/history`);
      if (res.ok) {
        const data = await res.json();
        setHistory(data);
      }
    } catch (err) {
      console.error("Erro ao buscar histórico:", err);
    }
  };

  const handleToggleLocalCloud = async (mode) => {
    setLocalCloudToggle(mode);
    // Disable cloud / enable Ollama or vice-versa
    const promises = providers.map(p => {
      const isOllama = p.model.startsWith('ollama');
      let shouldEnable = false;
      if (mode === 'local') {
        shouldEnable = isOllama;
      } else {
        // Cloud mode: enable Gemini and OpenRouter, keep Ollama as backup enabled
        shouldEnable = true; 
      }
      return fetch(`${API_BASE}/config/llm/${p.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...p, enabled: shouldEnable })
      });
    });
    
    await Promise.all(promises);
    fetchProviders();
  };

  // SSE listening stream
  let eventSource = null;
  const startSSEListener = (id) => {
    if (eventSource) eventSource.close();
    
    eventSource = new EventSource(`${API_BASE}/workflow/${id}/stream`);
    
    eventSource.addEventListener('status', (e) => {
      const data = JSON.parse(e.data);
      setStatusMessage(data.message);
    });
    
    eventSource.addEventListener('progress', (e) => {
      const data = JSON.parse(e.data);
      setProgress(data);
    });
    
    eventSource.addEventListener('llm_logs', (e) => {
      const data = JSON.parse(e.data);
      setLlmLogs(data);
    });

    eventSource.addEventListener('llm_cooldowns', (e) => {
      const data = JSON.parse(e.data); // array of { model, name, reason, remaining_seconds }
      setCooldowns(prev => {
        // Build a fresh map from latest server data, preserving client-side countdown for unchanged entries
        const next = {};
        for (const item of data) {
          const existing = prev[item.model];
          // Use server value if it's more accurate (within 2s drift tolerance)
          const remaining = existing && Math.abs(existing.remaining_seconds - item.remaining_seconds) < 2
            ? existing.remaining_seconds
            : item.remaining_seconds;
          next[item.model] = { ...item, remaining_seconds: remaining };
        }
        return next;
      });
    });
    
    eventSource.addEventListener('criteria_ready', (e) => {
      const data = JSON.parse(e.data);
      setCriterios(data);
      setWorkflowStatus('criteria_ready');
      eventSource.close();
      // Auto-fetch pre-search counts for the regenerated criteria
      fetchPreSearchCounts(data, dataInicial, dataFinal || undefined);
    });
    
    eventSource.addEventListener('triage_ready', (e) => {
      const data = JSON.parse(e.data);
      setResultadosTriagem(data);
      setWorkflowStatus('triage_ready');
      triggerBrowserNotification("Triagem de Licitações Concluída!", "Os resultados estão prontos para sua revisão humana.");
      fetchHistory();
      eventSource.close();
    });
    
    eventSource.addEventListener('finished', (e) => {
      setWorkflowStatus('completed');
      fetchHistory();
      eventSource.close();
    });

    eventSource.addEventListener('paused', (e) => {
      const data = JSON.parse(e.data);
      setProgress(prev => ({ ...prev, ...data }));
      setWorkflowStatus('paused');
      eventSource.close();
    });
    
    eventSource.addEventListener('error', (e) => {
      console.error("Erro no SSE Stream:", e);
      eventSource.close();
    });
  };

  // Stop an active triage
  const handleStopSearch = async () => {
    if (!threadId) return;
    try {
      await fetch(`${API_BASE}/workflow/${threadId}/stop`, { method: 'POST' });
      // The SSE stream will emit a 'paused' event and update state accordingly
    } catch (err) {
      console.error('Erro ao pausar busca:', err);
    }
  };

  // Resume a paused triage
  const handleResumeSearch = async () => {
    if (!threadId) return;
    try {
      const res = await fetch(`${API_BASE}/workflow/${threadId}/resume`, { method: 'POST' });
      if (res.ok) {
        setWorkflowStatus('processing_triage');
        setStatusMessage('Retomando triagem de onde parou...');
        startSSEListener(threadId);
      } else {
        alert('Erro ao retomar busca.');
      }
    } catch (err) {
      console.error('Erro ao retomar busca:', err);
    }
  };

  // Fetch pre-search counts for objeto + synonyms
  const fetchPreSearchCounts = async (criteriosData, dataIni, dataFin, statusOverride) => {
    if (!criteriosData || !criteriosData.objeto) return;
    setIsFetchingCounts(true);
    try {
      const res = await fetch(`${API_BASE}/workflow/pre-search-counts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          objeto: criteriosData.objeto,
          sinonimos: criteriosData.sinonimos_tecnicos || [],
          data_inicial: dataIni || dataInicial,
          data_final: dataFin !== undefined ? dataFin : dataFinal,
          status: statusOverride !== undefined ? statusOverride : statusFilter
        })
      });
      if (res.ok) {
        const data = await res.json();
        setPreSearchCounts(data.counts || {});
      }
    } catch (err) {
      console.error('Erro ao buscar contagens:', err);
    } finally {
      setIsFetchingCounts(false);
    }
  };

  // Start workflow
  const handleStartWorkflow = async (e) => {
    e.preventDefault();
    if (!descricaoNecessidade.trim()) return;
    
    setWorkflowStatus('generating_criteria');
    setStatusMessage('Inicializando workflow e conectando ao LLM...');
    setProgress({ processed: 0, total: 0 });
    setLlmLogs([]);
    setCooldowns({});
    setShowLogsConsole(false);
    
    try {
      const res = await fetch(`${API_BASE}/workflow/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          descricao_necessidade: descricaoNecessidade,
          data_inicial: dataInicial,
          data_final: dataFinal || undefined,
          status: statusFilter,
          modo: modo
        })
      });
      
      if (res.ok) {
        const data = await res.json();
        setThreadId(data.thread_id);
        setCriterios(data.criterios);
        setWorkflowStatus('criteria_ready');
        startSSEListener(data.thread_id);
        // Auto-fetch pre-search counts for the generated criteria
        if (data.criterios) {
          fetchPreSearchCounts(data.criterios, dataInicial, dataFinal || undefined);
        }
      } else {
        setWorkflowStatus('idle');
        alert("Falha ao iniciar o fluxo. Verifique as configurações de LLM.");
      }
    } catch (err) {
      console.error(err);
      setWorkflowStatus('idle');
      alert("Erro de conexão ao servidor.");
    }
  };

  // Approve criteria
  const handleApproveCriteria = async () => {
    setWorkflowStatus('processing_triage');
    setStatusMessage('Buscando contratações PNCP e realizando triagem IA...');
    setProgress({ processed: 0, total: 0 });
    setLlmLogs([]);
    setPreSearchCounts({});
    
    try {
      const res = await fetch(`${API_BASE}/workflow/${threadId}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          criterios,
          data_inicial: dataInicial,
          data_final: dataFinal || undefined,
          status: statusFilter
        })
      });
      
      if (res.ok) {
        startSSEListener(threadId);
      } else {
        setWorkflowStatus('criteria_ready');
        alert("Erro ao aprovar critérios.");
      }
    } catch (err) {
      console.error(err);
      setWorkflowStatus('criteria_ready');
    }
  };

  // Reject and regenerate criteria
  const handleFeedbackCriteria = async () => {
    if (!feedbackCriterios.trim()) return;
    setWorkflowStatus('generating_criteria');
    setStatusMessage('Regenerando critérios com seu feedback...');
    
    try {
      const res = await fetch(`${API_BASE}/workflow/${threadId}/feedback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ feedback: feedbackCriterios })
      });
      
      if (res.ok) {
        setFeedbackCriterios('');
        startSSEListener(threadId);
      } else {
        setWorkflowStatus('criteria_ready');
        alert("Erro ao enviar feedback.");
      }
    } catch (err) {
      console.error(err);
      setWorkflowStatus('criteria_ready');
    }
  };

  // Exclude contract manually
  const handleExcludeContract = (numControle) => {
    setExcluidosIds([...excluidosIds, numControle]);
  };

  // Approve triage results
  const handleApproveTriage = async () => {
    setWorkflowStatus('finalizing');
    setStatusMessage('Consolidando resultados finais...');
    
    try {
      const res = await fetch(`${API_BASE}/workflow/${threadId}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ excluidos_ids: excluidosIds })
      });
      
      if (res.ok) {
        setWorkflowStatus('completed');
        fetchHistory();
      } else {
        setWorkflowStatus('triage_ready');
        alert("Erro ao finalizar workflow.");
      }
    } catch (err) {
      console.error(err);
      setWorkflowStatus('triage_ready');
    }
  };

  // Reject and retriage
  const handleFeedbackTriage = async () => {
    if (!feedbackTriagem.trim()) return;
    setWorkflowStatus('processing_triage');
    setStatusMessage('Refinando a triagem com seu feedback...');
    
    try {
      const res = await fetch(`${API_BASE}/workflow/${threadId}/feedback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ feedback: feedbackTriagem })
      });
      
      if (res.ok) {
        setFeedbackTriagem('');
        startSSEListener(threadId);
      } else {
        setWorkflowStatus('triage_ready');
        alert("Erro ao enviar feedback.");
      }
    } catch (err) {
      console.error(err);
      setWorkflowStatus('triage_ready');
    }
  };

  // Load workflow from history
  const handleLoadWorkflow = async (id) => {
    try {
      const res = await fetch(`${API_BASE}/workflow/${id}/result`);
      if (res.ok) {
        const data = await res.json();
        setThreadId(id);
        setDescricaoNecessidade(data.values.descricao_necessidade || '');
        setDataInicial(data.values.data_inicial || '2026-07-01');
        setCriterios(data.values.criterios);
        setResultadosTriagem(data.values.resultados_triagem || []);
        setExcluidosIds(data.values.excluidos_ids || []);
        
        const nextNode = data.next ? data.next[0] : null;
        if (!nextNode) {
          setWorkflowStatus('completed');
        } else if (nextNode === 'node_gerar_criterios') {
          setWorkflowStatus('criteria_ready');
        } else if (nextNode === 'node_buscar_e_triar') {
          setWorkflowStatus('triage_ready');
        }
        
        setActiveTab('pesquisa');
      }
    } catch (err) {
      console.error(err);
    }
  };

  // Reset workflow for a new search
  const handleNewSearch = () => {
    setThreadId(null);
    setWorkflowStatus('idle');
    setStatusMessage('');
    setLlmLogs([]);
    setCooldowns({});
    setCriterios(null);
    setResultadosTriagem([]);
    setExcluidosIds([]);
    setFeedbackCriterios('');
    setFeedbackTriagem('');
    setPreSearchCounts({});
    setDataFinal('');
    setStatusFilter('todos');
  };

  // Provider CRUD Actions
  const handleSaveProvider = async (e) => {
    e.preventDefault();
    const url = editingProvider.id 
      ? `${API_BASE}/config/llm/${editingProvider.id}` 
      : `${API_BASE}/config/llm`;
    const method = editingProvider.id ? 'PUT' : 'POST';
    
    try {
      const res = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(editingProvider)
      });
      if (res.ok) {
        setIsEditingProvider(false);
        setEditingProvider(null);
        fetchProviders();
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleDeleteProvider = async (id) => {
    if (!confirm("Tem certeza que deseja excluir este provedor?")) return;
    try {
      const res = await fetch(`${API_BASE}/config/llm/${id}`, {
        method: 'DELETE'
      });
      if (res.ok) {
        fetchProviders();
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleMoveProvider = async (index, direction) => {
    const list = [...providers];
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= list.length) return;
    
    // Swap
    const temp = list[index];
    list[index] = list[targetIndex];
    list[targetIndex] = temp;
    
    const ids = list.map(p => p.id);
    try {
      const res = await fetch(`${API_BASE}/config/llm/order`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids })
      });
      if (res.ok) {
        fetchProviders();
      }
    } catch (err) {
      console.error(err);
    }
  };

  const getStats = () => {
    const total = resultadosTriagem.length;
    const excludedCount = excluidosIds.length;
    
    const classificationCounts = {
      MATCH: 0,
      COMPLETO: 0,
      PARCIAL: 0,
      DISCARD: 0
    };
    
    let totalValue = 0;
    
    resultadosTriagem.forEach(r => {
      const isExcluded = excluidosIds.includes(r.contratacao.numero_controle_pncp);
      const resType = r.triagem_ia?.resultado || 'DISCARD';
      
      if (!isExcluded) {
        if (classificationCounts.hasOwnProperty(resType)) {
          classificationCounts[resType]++;
        }
        
        // Sum values of Match and Completo
        if (['MATCH', 'COMPLETO'].includes(resType)) {
          const val = r.contratacao.valorTotalEstimado || 0;
          totalValue += val;
        }
      }
    });
    
    return {
      total,
      excludedCount,
      classificationCounts,
      totalValue
    };
  };

  const getWorkflowStepClass = (step) => {
    if (workflowStatus === 'idle') return 'pending';
    
    if (step === 1) {
      if (workflowStatus === 'generating_criteria') return 'active animate-pulse';
      if (workflowStatus === 'criteria_ready') return 'active';
      return 'completed';
    }
    
    if (step === 2) {
      if (['generating_criteria', 'criteria_ready'].includes(workflowStatus)) return 'pending';
      if (workflowStatus === 'processing_triage') return 'active animate-pulse';
      if (workflowStatus === 'triage_ready') return 'active';
      return 'completed';
    }
    
    if (step === 3) {
      if (workflowStatus === 'completed') return 'completed';
      if (workflowStatus === 'finalizing') return 'active animate-pulse';
      return 'pending';
    }
    
    return 'pending';
  };

  return (
    <div style={{ display: 'flex', minHeight: '100vh', backgroundColor: 'var(--bg-primary)' }}>
      
      {/* Sidebar - Glassmorphism */}
      <aside className="glass-panel" style={{ 
        width: '260px', 
        margin: '12px', 
        padding: '16px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        height: 'calc(100vh - 24px)',
        position: 'sticky',
        top: '12px'
      }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="var(--accent-primary)" strokeWidth="2">
              <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"/>
            </svg>
            <span style={{ fontSize: '1.25rem', fontWeight: 700, tracking: '-0.03em' }}>Licitacoes.IA</span>
          </div>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginTop: '6px' }}>
            Triagem Humana no Circuito (HITL)
          </p>
        </div>

        <nav style={{ display: 'flex', flexDirection: 'column', gap: '8px', flex: 1 }}>
          <button 
            className={`btn ${activeTab === 'pesquisa' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ justifyContent: 'flex-start', width: '100%' }}
            onClick={() => setActiveTab('pesquisa')}
          >
            <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
              <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
            </svg>
            Nova Busca Ativa
          </button>
          
          <button 
            className={`btn ${activeTab === 'history' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ justifyContent: 'flex-start', width: '100%' }}
            onClick={() => setActiveTab('history')}
          >
            <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
              <path d="M12 8v4l3 3m6-3a9 9 0 1 1-9-9 9 9 0 0 1 9 9Z"/>
            </svg>
            Histórico de Fluxos
          </button>
          
          <button 
            className={`btn ${activeTab === 'config' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ justifyContent: 'flex-start', width: '100%' }}
            onClick={() => setActiveTab('config')}
          >
            <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
              <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.1a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>
              <circle cx="12" cy="12" r="3"/>
            </svg>
            Configurações LLM
          </button>

          {/* Workflow progress sidebar view */}
          {workflowStatus !== 'idle' && activeTab === 'pesquisa' && (
            <div className="glass-panel" style={{ padding: '12px', marginTop: '12px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <span style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Status do Fluxo</span>
              
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', position: 'relative', paddingLeft: '24px' }}>
                <div style={{ position: 'absolute', left: '7px', top: '8px', bottom: '8px', width: '2px', backgroundColor: 'rgba(255,255,255,0.08)' }} />
                
                {/* Step 1 */}
                <div style={{ display: 'flex', flexDirection: 'column', position: 'relative' }}>
                  <div className={`step-dot ${getWorkflowStepClass(1)}`} style={{ position: 'absolute', left: '-24px', top: '2px' }} />
                  <span style={{ fontSize: '0.85rem', fontWeight: getWorkflowStepClass(1) === 'active' ? 600 : 400 }}>1. Critérios de Busca</span>
                  {workflowStatus === 'criteria_ready' && <span style={{ fontSize: '0.75rem', color: 'var(--warning)' }}>Aguardando Revisão</span>}
                </div>

                {/* Step 2 */}
                <div style={{ display: 'flex', flexDirection: 'column', position: 'relative' }}>
                  <div className={`step-dot ${getWorkflowStepClass(2)}`} style={{ position: 'absolute', left: '-24px', top: '2px' }} />
                  <span style={{ fontSize: '0.85rem', fontWeight: getWorkflowStepClass(2) === 'active' ? 600 : 400 }}>2. Triagem e Filtro</span>
                  {workflowStatus === 'triage_ready' && <span style={{ fontSize: '0.75rem', color: 'var(--warning)' }}>Aguardando Aprovação</span>}
                </div>

                {/* Step 3 */}
                <div style={{ display: 'flex', flexDirection: 'column', position: 'relative' }}>
                  <div className={`step-dot ${getWorkflowStepClass(3)}`} style={{ position: 'absolute', left: '-24px', top: '2px' }} />
                  <span style={{ fontSize: '0.85rem', fontWeight: getWorkflowStepClass(3) === 'active' ? 600 : 400 }}>3. Resultados Finais</span>
                </div>
              </div>
            </div>
          )}

          {/* Persistent Search Criteria Summary Card inside Sidebar */}
          {criterios && activeTab === 'pesquisa' && (
            <div className="glass-panel" style={{ padding: '12px', marginTop: '12px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <span style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '4px' }}>
                🔍 Critérios Ativos
              </span>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div>
                  <span style={{ fontSize: '0.65rem', color: 'var(--text-secondary)', display: 'block', textTransform: 'uppercase' }}>Objeto:</span>
                  <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)', wordBreak: 'break-word' }}>{criterios.objeto}</span>
                </div>
                
                {criterios.sinonimos_tecnicos && criterios.sinonimos_tecnicos.length > 0 && (
                  <div>
                    <span style={{ fontSize: '0.65rem', color: 'var(--text-secondary)', display: 'block', marginBottom: '4px', textTransform: 'uppercase' }}>Sinônimos:</span>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                      {criterios.sinonimos_tecnicos.map((s, idx) => (
                        <span key={idx} style={{ 
                          fontSize: '0.7rem', 
                          padding: '2px 6px', 
                          backgroundColor: 'rgba(255,255,255,0.04)', 
                          borderRadius: '4px',
                          color: 'var(--text-secondary)',
                          border: '1px solid rgba(255,255,255,0.06)'
                        }}>
                          {s}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </nav>

        {/* Local / Cloud Toggle Widget */}
        <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: '12px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Modo Roteamento:</span>
          <div style={{ display: 'flex', backgroundColor: 'var(--bg-primary)', borderRadius: 'var(--radius-sm)', padding: '4px', border: '1px solid var(--border-color)' }}>
            <button 
              onClick={() => handleToggleLocalCloud('cloud')}
              style={{ 
                flex: 1, border: 'none', background: localCloudToggle === 'cloud' ? 'var(--accent-primary)' : 'transparent',
                color: 'white', borderRadius: '4px', padding: '6px', fontSize: '0.8rem', cursor: 'pointer', fontWeight: 500,
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '4px'
              }}
            >
              ☁️ Cloud / Híbrido
            </button>
            <button 
              onClick={() => handleToggleLocalCloud('local')}
              style={{ 
                flex: 1, border: 'none', background: localCloudToggle === 'local' ? 'var(--accent-primary)' : 'transparent',
                color: 'white', borderRadius: '4px', padding: '6px', fontSize: '0.8rem', cursor: 'pointer', fontWeight: 500,
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '4px'
              }}
            >
              💻 Local Apenas
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <main style={{ flex: 1, padding: '24px 24px 24px 0', overflowY: 'auto', height: '100vh' }}>
        
        {activeTab === 'pesquisa' && (
          <div className="animate-fade-in">
            {/* Persistent Collapsible Criteria Banner (Desire 3) */}
            {criterios && !['idle', 'criteria_ready'].includes(workflowStatus) && (
              <div className="glass-panel" style={{ marginBottom: '20px', padding: '0', overflow: 'hidden' }}>
                <button
                  type="button"
                  onClick={() => setShowCriteriaDetail(!showCriteriaDetail)}
                  style={{
                    width: '100%',
                    padding: '14px 20px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    background: 'rgba(255,255,255,0.01)',
                    border: 'none',
                    color: 'white',
                    cursor: 'pointer',
                    fontSize: '0.9rem',
                    fontWeight: 600,
                    textAlign: 'left'
                  }}
                >
                  <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    🔍 Critérios de Busca Ativos: <span style={{ color: 'var(--accent-primary)', fontWeight: 700 }}>{criterios.objeto}</span>
                  </span>
                  <span style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>
                    {showCriteriaDetail ? '🔽 Ocultar Diretrizes' : '▶️ Mostrar Diretrizes'}
                  </span>
                </button>

                {showCriteriaDetail && (
                  <div style={{ padding: '20px', borderTop: '1px solid var(--border-color)', display: 'flex', flexDirection: 'column', gap: '16px', fontSize: '0.85rem', backgroundColor: 'rgba(0,0,0,0.1)' }}>
                    <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap' }}>
                      <div style={{ flex: 1, minWidth: '180px' }}>
                        <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '4px' }}>Objeto Principal</span>
                        <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{criterios.objeto}</span>
                      </div>
                      <div style={{ width: '120px' }}>
                        <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '4px' }}>Complexidade</span>
                        <span className={`badge ${
                          criterios.tipo_classificacao === 1 ? 'badge-match' :
                          criterios.tipo_classificacao === 2 ? 'badge-completo' :
                          'badge-parcial'
                        }`} style={{ fontSize: '0.7rem', display: 'inline-block', padding: '2px 8px' }}>
                          {criterios.tipo_classificacao === 1 ? 'SIMPLES' :
                           criterios.tipo_classificacao === 2 ? 'COMPLEXO' :
                           'OBRAS'}
                        </span>
                      </div>
                      <div style={{ flex: 2, minWidth: '220px' }}>
                        <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '4px' }}>Sinônimos Técnicos</span>
                        <span style={{ color: 'var(--text-secondary)' }}>{criterios.sinonimos_tecnicos?.join(', ') || 'Nenhum'}</span>
                      </div>
                    </div>

                    {criterios.tipo_classificacao !== 1 && (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: '12px' }}>
                        {criterios.criterio_completo && (
                          <div>
                            <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '2px' }}>Diretrizes - COMPLETO</span>
                            <span style={{ color: 'var(--text-secondary)', display: 'block', whiteSpace: 'pre-wrap' }}>{criterios.criterio_completo}</span>
                          </div>
                        )}
                        {criterios.criterio_parcial && (
                          <div>
                            <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '2px' }}>Diretrizes - PARCIAL</span>
                            <span style={{ color: 'var(--text-secondary)', display: 'block', whiteSpace: 'pre-wrap' }}>{criterios.criterio_parcial}</span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
            {workflowStatus === 'idle' && (
              <div>
                <header style={{ marginBottom: '24px' }}>
                  <h1 style={{ fontSize: '1.8rem', marginBottom: '6px' }}>Pesquisa de Mercado Inteligente</h1>
                  <p style={{ color: 'var(--text-secondary)', fontSize: '0.95rem' }}>
                    Descreva a necessidade da licitação. O sistema configurará os critérios de IA, fará a busca PNCP e a triagem com o usuário no circuito.
                  </p>
                </header>

                <div className="glass-panel" style={{ padding: '32px' }}>
                  <form onSubmit={handleStartWorkflow} style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
                    <div>
                      <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Descrição do Escopo / Necessidade:</label>
                      <textarea 
                        className="input-field" 
                        rows="5" 
                        placeholder="Ex: Contratação de serviços de copeiragem e garçom para atendimento das demandas dos órgãos públicos..."
                        value={descricaoNecessidade}
                        onChange={(e) => setDescricaoNecessidade(e.target.value)}
                        style={{ resize: 'vertical' }}
                      />
                    </div>

                    <div style={{ display: 'flex', gap: '20px' }}>
                      <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Data Inicial Publicação:</label>
                        <input 
                          type="date" 
                          className="input-field"
                          value={dataInicial}
                          onChange={(e) => setDataInicial(e.target.value)}
                        />
                      </div>
                      <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Modo do Workflow:</label>
                        <select 
                          className="input-field"
                          value={modo}
                          onChange={(e) => setModo(e.target.value)}
                        >
                          <option value="pesquisa_mercado">Pesquisa de Mercado (Filtro MATCH/COMPLETO)</option>
                          <option value="benchmarking">Benchmarking/ETP (Inclui PARCIAL)</option>
                        </select>
                      </div>
                    </div>

                    <button 
                      type="submit" 
                      className="btn btn-primary" 
                      style={{ padding: '10px 20px', alignSelf: 'flex-start' }}
                      disabled={!descricaoNecessidade.trim()}
                    >
                      Iniciar Fluxo HITL
                    </button>
                  </form>
                </div>
              </div>
            )}

            {/* Paused state card */}
            {workflowStatus === 'paused' && (
              <div className="glass-panel animate-fade-in" style={{ padding: '40px 60px', textAlign: 'center', margin: '40px auto', maxWidth: '600px', border: '1px solid rgba(251,146,60,0.3)' }}>
                <div style={{ fontSize: '2.5rem', marginBottom: '16px' }}>⏸️</div>
                <h3 style={{ fontSize: '1.25rem', marginBottom: '8px', color: 'var(--warning)' }}>Busca Pausada</h3>
                <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', marginBottom: '24px' }}>
                  A triagem foi interrompida. Os {progress.processed} editais já avaliados foram salvos.
                </p>
                {progress.total > 0 && (
                  <div style={{ marginBottom: '24px', width: '100%', textAlign: 'left' }}>
                    <div style={{ height: '8px', width: '100%', backgroundColor: 'rgba(255,255,255,0.06)', borderRadius: '4px', overflow: 'hidden', border: '1px solid rgba(255,255,255,0.08)' }}>
                      <div style={{ height: '100%', width: `${(progress.processed / progress.total) * 100}%`, backgroundColor: 'var(--warning)', transition: 'width 0.4s ease-out' }} />
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: '6px' }}>
                      <span>Progresso salvo</span>
                      <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                        {progress.processed} / {progress.total} editais ({Math.round((progress.processed / progress.total) * 100)}%)
                      </span>
                    </div>
                  </div>
                )}
                <div style={{ display: 'flex', gap: '12px', justifyContent: 'center' }}>
                  <button
                    id="btn-retomar-busca"
                    className="btn btn-primary"
                    onClick={handleResumeSearch}
                    style={{ background: 'linear-gradient(135deg, #10b981, #059669)' }}
                  >
                    ▶️ Retomar Busca
                  </button>
                  <button
                    className="btn btn-secondary"
                    onClick={handleNewSearch}
                  >
                    🔄 Nova Pesquisa
                  </button>
                </div>
              </div>
            )}

            {/* Loaders */}
            {['generating_criteria', 'processing_triage', 'finalizing', 'retrying_triage', 'regenerating_criteria'].includes(workflowStatus) && (
              <div className="glass-panel animate-fade-in" style={{ padding: '40px 60px', textAlign: 'center', margin: '40px auto', maxWidth: '600px' }}>
                <div style={{ 
                  width: '50px', height: '50px', 
                  border: '4px solid var(--border-color)', 
                  borderTopColor: 'var(--accent-primary)', 
                  borderRadius: '50%', 
                  animation: 'spin 1s linear infinite',
                  margin: '0 auto 24px'
                }} />
                <h3 style={{ fontSize: '1.25rem', marginBottom: '8px' }}>Processando...</h3>
                <p style={{ color: 'var(--text-secondary)', fontSize: '0.95rem' }}>{statusMessage}</p>
                
                {/* Real-time Progress Bar */}
                {progress.total > 0 && (
                  <div style={{ marginTop: '24px', width: '100%', textAlign: 'left' }}>
                    <div style={{ 
                      height: '8px', 
                      width: '100%', 
                      backgroundColor: 'rgba(255,255,255,0.06)', 
                      borderRadius: '4px', 
                      overflow: 'hidden',
                      border: '1px solid rgba(255,255,255,0.08)'
                    }}>
                      <div style={{ 
                        height: '100%', 
                        width: `${(progress.processed / progress.total) * 100}%`, 
                        backgroundColor: 'var(--accent-primary)',
                        transition: 'width 0.4s ease-out',
                        boxShadow: '0 0 12px var(--accent-primary)'
                      }} />
                    </div>
                    <div style={{ 
                      display: 'flex', 
                      justifyContent: 'space-between', 
                      fontSize: '0.75rem', 
                      color: 'var(--text-secondary)',
                      marginTop: '6px'
                    }}>
                      <span>Progresso da Triagem</span>
                      <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                        {progress.processed} / {progress.total} editais ({Math.round((progress.processed / progress.total) * 100)}%)
                      </span>
                    </div>
                  </div>
                )}
                
                {/* Real-time Collapsible Routing Console */}
                {llmLogs.length > 0 && (
                  <div style={{ marginTop: '32px', textAlign: 'left' }}>
                    <button 
                      type="button"
                      className="btn btn-secondary" 
                      onClick={() => setShowLogsConsole(!showLogsConsole)}
                      style={{ 
                        fontSize: '0.75rem', 
                        padding: '6px 12px', 
                        display: 'flex', 
                        alignItems: 'center', 
                        gap: '6px',
                        margin: '0 auto',
                        backgroundColor: 'rgba(255,255,255,0.03)',
                        border: '1px solid var(--border-color)',
                        borderRadius: 'var(--radius-sm)'
                      }}
                    >
                      <span>{showLogsConsole ? '🔽 Ocultar' : '▶️ Mostrar'} Console de Roteamento IA</span>
                      <span className="badge" style={{ backgroundColor: 'rgba(255,255,255,0.1)', color: 'white', fontSize: '0.7rem', padding: '2px 6px', borderRadius: '4px' }}>
                        {llmLogs.length} chamadas
                      </span>
                    </button>
                    
                    {showLogsConsole && (
                      <div className="glass-panel" style={{ 
                        marginTop: '16px', 
                        padding: '16px', 
                        backgroundColor: 'rgba(0,0,0,0.6)', 
                        fontFamily: 'SFMono-Regular, Consolas, "Liberation Mono", Menlo, monospace', 
                        fontSize: '0.75rem',
                        maxHeight: '220px',
                        overflowY: 'auto',
                        border: '1px solid rgba(255,255,255,0.08)',
                        borderRadius: 'var(--radius-sm)',
                        boxShadow: 'inset 0 2px 8px rgba(0,0,0,0.5)',
                        lineHeight: '1.4'
                      }}>
                        <div style={{ color: 'var(--text-muted)', fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', marginBottom: '8px', borderBottom: '1px solid rgba(255,255,255,0.08)', paddingBottom: '4px', letterSpacing: '0.05em' }}>
                          Registro de Chamadas do Roteador (Live):
                        </div>

                        {/* Active cooldown warning panel */}
                        {Object.keys(cooldowns).length > 0 && (
                          <div style={{
                            marginBottom: '12px',
                            padding: '10px 12px',
                            backgroundColor: 'rgba(251, 146, 60, 0.08)',
                            border: '1px solid rgba(251, 146, 60, 0.25)',
                            borderRadius: '6px',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '6px'
                          }}>
                            <div style={{ fontSize: '0.65rem', fontWeight: 700, color: '#fb923c', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '2px' }}>
                              ⚠️ Modelos em Cooldown por Rate Limit
                            </div>
                            {Object.entries(cooldowns).map(([model, info]) => (
                              <div key={model} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                                <span style={{ color: '#fdba74', fontSize: '0.72rem' }}>
                                  🟡 <strong>{info.name || model}</strong>
                                  <span style={{ color: 'var(--text-muted)', fontWeight: 400, marginLeft: '6px' }}>({info.reason})</span>
                                </span>
                                <span style={{
                                  backgroundColor: 'rgba(251,146,60,0.15)',
                                  border: '1px solid rgba(251,146,60,0.3)',
                                  borderRadius: '4px',
                                  padding: '2px 8px',
                                  color: '#fb923c',
                                  fontWeight: 700,
                                  fontSize: '0.72rem',
                                  minWidth: '70px',
                                  textAlign: 'center',
                                  fontVariantNumeric: 'tabular-nums'
                                }}>
                                  ⏳ {Math.ceil(info.remaining_seconds)}s
                                </span>
                              </div>
                            ))}
                          </div>
                        )}

                        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                          {llmLogs.map((log, index) => {
                            let statusColor = 'var(--text-secondary)';
                            let statusSymbol = '⚪';
                            if (log.status === 'success') {
                              statusColor = '#10b981'; // Green
                              statusSymbol = '🟢';
                            } else if (log.status === 'failed') {
                              statusColor = '#ef4444'; // Red
                              statusSymbol = '🔴';
                            } else if (log.status === 'pending') {
                              statusColor = 'var(--warning)'; // Yellow
                              statusSymbol = '🔄';
                            } else if (log.status === 'skipped') {
                              statusColor = '#f59e0b'; // Amber
                              statusSymbol = '🟡';
                            } else if (log.status === 'skipped_rate_limit') {
                              statusColor = '#f97316'; // Orange
                              statusSymbol = '⏳';
                            }
                            
                            return (
                              <div key={index} style={{ borderBottom: '1px dotted rgba(255,255,255,0.05)', paddingBottom: '6px' }}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                                  <span style={{ color: statusColor, fontWeight: 'bold' }}>
                                    {statusSymbol} {log.model} (Tentativa {log.attempt})
                                  </span>
                                  <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                                    {log.latency ? `${log.latency.toFixed(2)}s` : ''}
                                  </span>
                                </div>
                                {log.status === 'success' && (
                                  <div style={{ color: 'var(--text-muted)', fontSize: '0.7rem', marginTop: '2px', paddingLeft: '20px' }}>
                                    Tokens: {log.prompt_tokens} (prompt) | {log.completion_tokens} (resposta)
                                  </div>
                                )}
                                {log.status === 'failed' && (
                                  <div style={{ color: '#fca5a5', fontSize: '0.7rem', marginTop: '2px', paddingLeft: '20px', whiteSpace: 'pre-wrap' }}>
                                    Erro: {log.error}
                                  </div>
                                )}
                                {log.status === 'skipped' && (
                                  <div style={{ color: '#fde047', fontSize: '0.7rem', marginTop: '2px', paddingLeft: '20px' }}>
                                    Ignorado: {log.error}
                                  </div>
                                )}
                                {log.status === 'skipped_rate_limit' && (
                                  <div style={{ color: '#fb923c', fontSize: '0.7rem', marginTop: '2px', paddingLeft: '20px' }}>
                                    ⏳ Rate limit ativo: {log.error}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Pausar Busca button — only during triage, not during criteria generation or finalizing */}
                {workflowStatus === 'processing_triage' && (
                  <div style={{ marginTop: '32px' }}>
                    <button
                      id="btn-pausar-busca"
                      type="button"
                      className="btn btn-secondary"
                      onClick={handleStopSearch}
                      style={{
                        fontSize: '0.85rem',
                        padding: '8px 20px',
                        border: '1px solid rgba(251,146,60,0.4)',
                        color: '#fb923c',
                        backgroundColor: 'rgba(251,146,60,0.07)',
                        borderRadius: 'var(--radius-sm)'
                      }}
                    >
                      ⏸️ Pausar Busca
                    </button>
                  </div>
                )}
                
                <style>{`@keyframes spin { 100% { transform: rotate(360deg); } }`}</style>
              </div>
            )}

            {/* Step 1: Criteria Ready */}
            {workflowStatus === 'criteria_ready' && criterios && (
              <div className="animate-fade-in">
                <header style={{ marginBottom: '20px' }}>
                  <h1 style={{ fontSize: '1.5rem', marginBottom: '4px' }}>Revisão de Critérios de Busca (Etapa 1)</h1>
                  <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>Ajuste os termos gerados pela IA para calibrar a triagem e buscar no PNCP.</p>
                </header>

                <div className="glass-panel" style={{ padding: '32px', display: 'flex', flexDirection: 'column', gap: '24px' }}>

                  {/* Date range pickers + Status filter */}
                  <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', padding: '16px', backgroundColor: 'rgba(255,255,255,0.03)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-color)' }}>
                    <div style={{ flex: 1, minWidth: '160px' }}>
                      <label style={{ display: 'block', marginBottom: '6px', fontWeight: 500, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>📅 Data Inicial:</label>
                      <input
                        id="data-inicial-step1"
                        type="date"
                        className="input-field"
                        value={dataInicial}
                        onChange={(e) => {
                          setDataInicial(e.target.value);
                          fetchPreSearchCounts(criterios, e.target.value, dataFinal);
                        }}
                        style={{ fontSize: '0.9rem' }}
                      />
                    </div>
                    <div style={{ flex: 1, minWidth: '160px' }}>
                      <label style={{ display: 'block', marginBottom: '6px', fontWeight: 500, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>📅 Data Final (opcional):</label>
                      <input
                        id="data-final-step1"
                        type="date"
                        className="input-field"
                        value={dataFinal}
                        onChange={(e) => {
                          setDataFinal(e.target.value);
                          fetchPreSearchCounts(criterios, dataInicial, e.target.value);
                        }}
                        style={{ fontSize: '0.9rem' }}
                      />
                    </div>
                    <div style={{ flex: 1, minWidth: '200px' }}>
                      <label style={{ display: 'block', marginBottom: '6px', fontWeight: 500, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>🔎 Situação (Status):</label>
                      <select
                        id="status-filter-step1"
                        className="input-field"
                        value={statusFilter}
                        onChange={(e) => {
                          setStatusFilter(e.target.value);
                          fetchPreSearchCounts(criterios, dataInicial, dataFinal, e.target.value);
                        }}
                        style={{ fontSize: '0.9rem' }}
                      >
                        <option value="todos">Todos</option>
                        <option value="recebendo_proposta">A Receber / Recebendo Proposta</option>
                        <option value="propostas_encerradas">Em Julgamento / Propostas Encerradas</option>
                        <option value="encerradas">Encerradas</option>
                      </select>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'flex-end' }}>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => fetchPreSearchCounts(criterios, dataInicial, dataFinal)}
                        disabled={isFetchingCounts}
                        style={{ fontSize: '0.8rem', padding: '8px 14px', whiteSpace: 'nowrap' }}
                      >
                        {isFetchingCounts ? '⏳ Buscando...' : '🔍 Atualizar Contagens'}
                      </button>
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '20px' }}>
                    <div style={{ flex: 2 }}>
                      <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Objeto de Busca (Padronizado):</label>
                      <input 
                        type="text" 
                        className="input-field"
                        value={criterios.objeto}
                        onChange={(e) => setCriterios({ ...criterios, objeto: e.target.value })}
                      />
                      {preSearchCounts[criterios.objeto] !== undefined && (
                        <div style={{ marginTop: '6px', display: 'inline-flex', alignItems: 'center', gap: '6px', backgroundColor: 'rgba(99,102,241,0.12)', border: '1px solid rgba(99,102,241,0.3)', borderRadius: '20px', padding: '3px 10px', fontSize: '0.78rem' }}>
                          <span style={{ color: 'var(--accent-primary)', fontWeight: 700 }}>{preSearchCounts[criterios.objeto].toLocaleString()}</span>
                          <span style={{ color: 'var(--text-secondary)' }}>editais encontrados no PNCP</span>
                        </div>
                      )}
                    </div>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Complexidade:</label>
                      <select 
                        className="input-field"
                        value={criterios.tipo_classificacao}
                        onChange={(e) => setCriterios({ ...criterios, tipo_classificacao: parseInt(e.target.value) })}
                      >
                        <option value={1}>SIMPLES (Bens/Serviços comuns)</option>
                        <option value={2}>COMPLEXO (Guarda-chuva/Facilities)</option>
                        <option value={3}>OBRAS (Construção civil)</option>
                      </select>
                    </div>
                  </div>

                  <div>
                    <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Sinônimos Técnicos:</label>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                      {criterios.sinonimos_tecnicos.filter(s => s.trim()).map((sin, i) => (
                        <div key={i} style={{ display: 'inline-flex', flexDirection: 'column', gap: '4px' }}>
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', backgroundColor: 'rgba(99,102,241,0.1)', border: '1px solid rgba(99,102,241,0.25)', borderRadius: '16px', padding: '4px 12px', fontSize: '0.85rem', color: 'var(--text-primary)' }}>
                            {sin}
                            {preSearchCounts[sin] !== undefined && (
                              <span style={{ backgroundColor: 'rgba(99,102,241,0.2)', borderRadius: '10px', padding: '1px 7px', fontSize: '0.72rem', fontWeight: 700, color: 'var(--accent-primary)' }}>
                                {preSearchCounts[sin].toLocaleString()}
                              </span>
                            )}
                          </span>
                        </div>
                      ))}
                    </div>
                    <input 
                      type="text" 
                      className="input-field"
                      value={criterios.sinonimos_tecnicos.join(', ')}
                      onChange={(e) => setCriterios({ ...criterios, sinonimos_tecnicos: e.target.value.split(',').map(s => s.trim()) })}
                    />
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '4px' }}>Separados por vírgula. Clique em "Atualizar Contagens" para ver o volume no PNCP.</div>
                  </div>

                  {criterios.tipo_classificacao !== 1 && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                      <div>
                        <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Diretrizes para Escopo COMPLETO:</label>
                        <textarea 
                          className="input-field"
                          rows="3"
                          value={criterios.criterio_completo}
                          onChange={(e) => setCriterios({ ...criterios, criterio_completo: e.target.value })}
                        />
                      </div>
                      <div>
                        <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Diretrizes para Escopo PARCIAL:</label>
                        <textarea 
                          className="input-field"
                          rows="3"
                          value={criterios.criterio_parcial}
                          onChange={(e) => setCriterios({ ...criterios, criterio_parcial: e.target.value })}
                        />
                      </div>
                    </div>
                  )}

                  {/* Feedback field to regenerate */}
                  <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: '24px' }}>
                    <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500, color: 'var(--text-secondary)' }}>Instrução para Regenerar Critérios:</label>
                    <textarea 
                      className="input-field"
                      rows="2"
                      placeholder="Ex: Altere a complexidade para SIMPLES ou inclua 'locação de gerador' nos sinônimos..."
                      value={feedbackCriterios}
                      onChange={(e) => setFeedbackCriterios(e.target.value)}
                    />
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px' }}>
                    <button 
                      onClick={handleFeedbackCriteria}
                      className="btn btn-secondary"
                      disabled={!feedbackCriterios.trim()}
                    >
                      🔄 Regenerar com Feedback
                    </button>

                    <button 
                      onClick={handleApproveCriteria}
                      className="btn btn-primary"
                    >
                      ✅ Confirmar e Buscar Editais
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Step 2: Triage Ready */}
            {workflowStatus === 'triage_ready' && (
              <div className="animate-fade-in">
                <header style={{ marginBottom: '20px' }}>
                  <h1 style={{ fontSize: '1.5rem', marginBottom: '4px' }}>Revisão da Triagem (Etapa 2)</h1>
                  <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
                    Revise as classificações da IA e descarte contratos indesejados antes de consolidar.
                  </p>
                </header>

                {/* Search Statistics Card Grid (Desire 2) */}
                {resultadosTriagem.length > 0 && (() => {
                  const stats = getStats();
                  return (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '24px' }}>
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Total de Editais</span>
                        <span style={{ fontSize: '1.8rem', fontWeight: 700, color: 'var(--text-primary)' }}>{stats.total}</span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Retornados do PNCP</span>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Classificação IA (Ativos)</span>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '4px' }}>
                          <span className="badge badge-match" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            MATCH: {stats.classificationCounts.MATCH}
                          </span>
                          <span className="badge badge-completo" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            COMPLETO: {stats.classificationCounts.COMPLETO}
                          </span>
                          <span className="badge badge-parcial" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            PARCIAL: {stats.classificationCounts.PARCIAL}
                          </span>
                          <span className="badge badge-discard" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            DISCARD: {stats.classificationCounts.DISCARD}
                          </span>
                        </div>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Excluídos Manualmente</span>
                        <span style={{ fontSize: '1.8rem', fontWeight: 700, color: stats.excludedCount > 0 ? 'var(--warning)' : 'var(--text-primary)' }}>
                          {stats.excludedCount}
                        </span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Descartados pelo usuário</span>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Oportunidade (MATCH/COMPLETO)</span>
                        <span style={{ fontSize: '1.45rem', fontWeight: 700, color: '#10b981', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', marginTop: '2px' }}>
                          {stats.totalValue > 0 ? `R$ ${stats.totalValue.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : 'R$ 0,00'}
                        </span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Valor total estimado ativo</span>
                      </div>
                    </div>
                  );
                })()}

                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', marginBottom: '40px' }}>
                  {resultadosTriagem.length === 0 ? (
                    <div className="glass-panel" style={{ padding: '40px', textAlign: 'center' }}>
                      <p>Nenhuma contratação encontrada no PNCP para estes critérios.</p>
                    </div>
                  ) : (
                    resultadosTriagem
                      .filter(r => !excluidosIds.includes(r.contratacao.numero_controle_pncp))
                      .map((res, index) => (
                        <div key={index} className="glass-panel animate-fade-in" style={{ padding: '24px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                            <div>
                              <span style={{ fontSize: '0.8rem', color: 'var(--accent-primary)', fontWeight: 600 }}>{res.contratacao.numero_controle_pncp}</span>
                              <h3 style={{ fontSize: '1.2rem', marginTop: '4px' }}>{res.contratacao.orgao_nome}</h3>
                              <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>UF: {res.contratacao.uf || 'Federal'} | Publicado em: {res.contratacao.data_publicacao_pncp.split('T')[0]}</p>
                            </div>
                            
                            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
                              <span className={`badge badge-${res.triagem_ia.resultado.toLowerCase()}`}>
                                {res.triagem_ia.resultado}
                              </span>
                              <span style={{ fontSize: '1.1rem', fontWeight: 600, color: 'var(--success)' }}>
                                {res.contratacao.valorTotalEstimado ? `R$ ${res.contratacao.valorTotalEstimado.toLocaleString()}` : 'R$ Não Informado'}
                              </span>
                            </div>
                          </div>

                          <p style={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>
                            <strong>Objeto:</strong> {res.contratacao.description || res.contratacao.title}
                          </p>

                          <div style={{ background: 'rgba(255,255,255,0.03)', padding: '16px', borderRadius: 'var(--radius-sm)', borderLeft: '3px solid var(--accent-primary)' }}>
                            <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                              <strong>Análise da IA:</strong> {res.triagem_ia.analysis}
                            </p>
                          </div>

                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            {res.contratacao.linkSistemaOrigem && (
                              <a href={res.contratacao.linkSistemaOrigem} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--accent-primary)', fontSize: '0.85rem', textDecoration: 'none' }}>
                                🔗 Ver no portal original
                              </a>
                            )}
                            <button 
                              onClick={() => handleExcludeContract(res.contratacao.numero_controle_pncp)}
                              className="btn btn-secondary"
                              style={{ padding: '6px 14px', fontSize: '0.8rem', color: 'var(--danger)', borderColor: 'rgba(239, 68, 68, 0.2)' }}
                            >
                              ❌ Excluir da Seleção
                            </button>
                          </div>
                        </div>
                      ))
                  )}
                </div>

                <div className="glass-panel" style={{ padding: '32px', display: 'flex', flexDirection: 'column', gap: '24px' }}>
                  <div>
                    <label style={{ display: 'block', marginBottom: '8px', fontWeight: 500 }}>Feedback para Refinar Triagem (Opcional):</label>
                    <textarea 
                      className="input-field"
                      rows="2"
                      placeholder="Ex: Considere o edital X como MATCH pois o valor está condizente com nosso escopo..."
                      value={feedbackTriagem}
                      onChange={(e) => setFeedbackTriagem(e.target.value)}
                    />
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px' }}>
                    <button 
                      onClick={handleFeedbackTriage}
                      className="btn btn-secondary"
                      disabled={!feedbackTriagem.trim()}
                    >
                      🔄 Re-triar com Feedback
                    </button>

                    <button 
                      onClick={handleApproveTriage}
                      className="btn btn-primary"
                    >
                      ✅ Confirmar Seleção e Finalizar
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Step 3: Completed Results */}
            {workflowStatus === 'completed' && (
              <div className="animate-fade-in">
                <header style={{ marginBottom: '20px' }}>
                  <h1 style={{ fontSize: '1.5rem', marginBottom: '4px' }}>Resultados Consolidados</h1>
                  <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>Workflow finalizado com sucesso! Veja abaixo a lista das contratações aprovadas.</p>
                </header>

                {/* Search Statistics Card Grid (Desire 2) */}
                {resultadosTriagem.length > 0 && (() => {
                  const stats = getStats();
                  return (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '24px' }}>
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Total de Editais</span>
                        <span style={{ fontSize: '1.8rem', fontWeight: 700, color: 'var(--text-primary)' }}>{stats.total}</span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Retornados do PNCP</span>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Classificação IA (Ativos)</span>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '4px' }}>
                          <span className="badge badge-match" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            MATCH: {stats.classificationCounts.MATCH}
                          </span>
                          <span className="badge badge-completo" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            COMPLETO: {stats.classificationCounts.COMPLETO}
                          </span>
                          <span className="badge badge-parcial" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            PARCIAL: {stats.classificationCounts.PARCIAL}
                          </span>
                          <span className="badge badge-discard" style={{ fontSize: '0.65rem', padding: '1px 5px' }}>
                            DISCARD: {stats.classificationCounts.DISCARD}
                          </span>
                        </div>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Excluídos Manualmente</span>
                        <span style={{ fontSize: '1.8rem', fontWeight: 700, color: stats.excludedCount > 0 ? 'var(--warning)' : 'var(--text-primary)' }}>
                          {stats.excludedCount}
                        </span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Descartados pelo usuário</span>
                      </div>
                      
                      <div className="glass-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>Oportunidade (MATCH/COMPLETO)</span>
                        <span style={{ fontSize: '1.45rem', fontWeight: 700, color: '#10b981', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', marginTop: '2px' }}>
                          {stats.totalValue > 0 ? `R$ ${stats.totalValue.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : 'R$ 0,00'}
                        </span>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Valor total estimado ativo</span>
                      </div>
                    </div>
                  );
                })()}

                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', marginBottom: '40px' }}>
                  {resultadosTriagem
                    .filter(r => !excluidosIds.includes(r.contratacao.numero_controle_pncp))
                    .map((res, index) => (
                      <div key={index} className="glass-panel" style={{ padding: '24px', borderLeft: '4px solid var(--success)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '10px' }}>
                          <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>{res.contratacao.numero_controle_pncp}</span>
                          <span style={{ fontWeight: 600, color: 'var(--success)' }}>
                            {res.contratacao.valorTotalEstimado ? `R$ ${res.contratacao.valorTotalEstimado.toLocaleString()}` : 'R$ Não Informado'}
                          </span>
                        </div>
                        <h3 style={{ fontSize: '1.15rem' }}>{res.contratacao.orgao_nome}</h3>
                        <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', marginTop: '6px' }}>{res.contratacao.description || res.contratacao.title}</p>
                      </div>
                    ))}
                </div>

                <button onClick={handleNewSearch} className="btn btn-primary">
                  Nova Pesquisa Ativa
                </button>
              </div>
            )}
          </div>
        )}

        {/* Tab: History */}
        {activeTab === 'history' && (
          <div className="animate-fade-in">
            <header style={{ marginBottom: '24px' }}>
              <h1 style={{ fontSize: '1.8rem', marginBottom: '6px' }}>Histórico de Fluxos</h1>
              <p style={{ color: 'var(--text-secondary)', fontSize: '0.95rem' }}>Retome ou revise sessões de triagem salvas localmente no SQLite.</p>
            </header>

            <div className="glass-panel" style={{ padding: '24px' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                    <th style={{ padding: '12px' }}>Descrição Busca</th>
                    <th style={{ padding: '12px' }}>Data Filtro</th>
                    <th style={{ padding: '12px' }}>Candidatos</th>
                    <th style={{ padding: '12px' }}>Status</th>
                    <th style={{ padding: '12px', textAlign: 'right' }}>Ação</th>
                  </tr>
                </thead>
                <tbody>
                  {history.map((h, i) => (
                    <tr key={i} style={{ borderBottom: '1px solid rgba(255,255,255,0.03)' }}>
                      <td style={{ padding: '16px 12px', fontWeight: 500 }}>{h.descricao_necessidade}</td>
                      <td style={{ padding: '16px 12px', color: 'var(--text-secondary)' }}>{h.data_inicial}</td>
                      <td style={{ padding: '16px 12px', color: 'var(--accent-primary)', fontWeight: 600 }}>{h.num_candidatos}</td>
                      <td style={{ padding: '16px 12px' }}>
                        <span style={{ 
                          padding: '4px 8px', borderRadius: '12px', fontSize: '0.75rem', fontWeight: 600,
                          backgroundColor: h.status === 'completed' ? 'rgba(16, 185, 129, 0.1)' : 'rgba(245, 158, 11, 0.1)',
                          color: h.status === 'completed' ? 'var(--success)' : 'var(--warning)'
                        }}>
                          {h.status === 'completed' ? 'CONCLUÍDO' : 'PENDENTE'}
                        </span>
                      </td>
                      <td style={{ padding: '16px 12px', textAlign: 'right' }}>
                        <button onClick={() => handleLoadWorkflow(h.thread_id)} className="btn btn-secondary" style={{ padding: '6px 12px', fontSize: '0.8rem' }}>
                          Retomar
                        </button>
                      </td>
                    </tr>
                  ))}
                  {history.length === 0 && (
                    <tr>
                      <td colSpan="5" style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>Nenhum fluxo encontrado no histórico.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Tab: LLM Configs */}
        {activeTab === 'config' && (
          <div className="animate-fade-in">
            <header style={{ marginBottom: '24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <h1 style={{ fontSize: '1.8rem', marginBottom: '6px' }}>Configurações de LLM</h1>
                <p style={{ color: 'var(--text-secondary)', fontSize: '0.95rem' }}>Cadastre e ordene os provedores para o roteador com fallback automático.</p>
              </div>
              <button 
                onClick={() => {
                  setEditingProvider({
                    name: '', model: '', api_key: '', api_base: '',
                    input_token_limit: '', output_token_limit: '',
                    timeout: 30, retries: 1, enabled: true, priority: providers.length + 1
                  });
                  setIsEditingProvider(true);
                }} 
                className="btn btn-primary"
              >
                + Adicionar Provedor
              </button>
            </header>

            {isEditingProvider && editingProvider && (
              <div className="glass-panel animate-fade-in" style={{ padding: '32px', marginBottom: '40px' }}>
                <h2 style={{ fontSize: '1.5rem', marginBottom: '20px' }}>{editingProvider.id ? 'Editar Provedor' : 'Cadastrar Novo Provedor'}</h2>
                <form onSubmit={handleSaveProvider} style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                  <div style={{ display: 'flex', gap: '20px' }}>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Nome/Rótulo:</label>
                      <input 
                        type="text" className="input-field" required
                        value={editingProvider.name}
                        onChange={(e) => setEditingProvider({ ...editingProvider, name: e.target.value })}
                        placeholder="Ex: Google AI Studio"
                      />
                    </div>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Modelo Exato:</label>
                      <input 
                        type="text" className="input-field" required
                        value={editingProvider.model}
                        onChange={(e) => setEditingProvider({ ...editingProvider, model: e.target.value })}
                        placeholder="Ex: gemini/gemini-1.5-flash"
                      />
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '20px' }}>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Chave de API (opcional):</label>
                      <input 
                        type="password" className="input-field"
                        value={editingProvider.api_key || ''}
                        onChange={(e) => setEditingProvider({ ...editingProvider, api_key: e.target.value })}
                        placeholder="••••••••••••••••"
                      />
                    </div>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>URL Base Customizada (opcional):</label>
                      <input 
                        type="text" className="input-field"
                        value={editingProvider.api_base || ''}
                        onChange={(e) => setEditingProvider({ ...editingProvider, api_base: e.target.value })}
                        placeholder="Ex: http://localhost:11434"
                      />
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '20px' }}>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Limite Tokens Entrada:</label>
                      <input 
                        type="number" className="input-field"
                        value={editingProvider.input_token_limit || ''}
                        onChange={(e) => setEditingProvider({ ...editingProvider, input_token_limit: e.target.value ? parseInt(e.target.value) : '' })}
                      />
                    </div>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Limite Tokens Saída:</label>
                      <input 
                        type="number" className="input-field"
                        value={editingProvider.output_token_limit || ''}
                        onChange={(e) => setEditingProvider({ ...editingProvider, output_token_limit: e.target.value ? parseInt(e.target.value) : '' })}
                      />
                    </div>
                    <div style={{ flex: 1 }}>
                      <label style={{ display: 'block', marginBottom: '6px' }}>Timeout (s):</label>
                      <input 
                        type="number" className="input-field"
                        value={editingProvider.timeout}
                        onChange={(e) => setEditingProvider({ ...editingProvider, timeout: parseInt(e.target.value) })}
                      />
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '20px', alignItems: 'center' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
                      <input 
                        type="checkbox"
                        checked={editingProvider.enabled}
                        onChange={(e) => setEditingProvider({ ...editingProvider, enabled: e.target.checked })}
                      />
                      Habilitado
                    </label>
                  </div>

                  <div style={{ display: 'flex', gap: '12px' }}>
                    <button type="submit" className="btn btn-primary">Salvar</button>
                    <button type="button" onClick={() => setIsEditingProvider(false)} className="btn btn-secondary">Cancelar</button>
                  </div>
                </form>
              </div>
            )}

            <div className="glass-panel" style={{ padding: '24px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {providers.map((p, idx) => (
                  <div key={p.id} style={{ 
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center', 
                    padding: '16px', background: 'rgba(255,255,255,0.02)', borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--border-color)'
                  }}>
                    <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
                      {/* Priority Controls */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                        <button 
                          onClick={() => handleMoveProvider(idx, -1)}
                          disabled={idx === 0}
                          style={{ border: 'none', background: 'transparent', cursor: 'pointer', color: idx === 0 ? 'var(--text-muted)' : 'white' }}
                        >
                          ▲
                        </button>
                        <button 
                          onClick={() => handleMoveProvider(idx, 1)}
                          disabled={idx === providers.length - 1}
                          style={{ border: 'none', background: 'transparent', cursor: 'pointer', color: idx === providers.length - 1 ? 'var(--text-muted)' : 'white' }}
                        >
                          ▼
                        </button>
                      </div>

                      <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <span style={{ fontWeight: 600 }}>{p.name}</span>
                          <span style={{ 
                            fontSize: '0.65rem', padding: '2px 6px', borderRadius: '4px',
                            background: p.enabled ? 'rgba(16,185,129,0.15)' : 'rgba(255,255,255,0.05)',
                            color: p.enabled ? 'var(--success)' : 'var(--text-muted)'
                          }}>
                            {p.enabled ? 'ATIVO' : 'INATIVO'}
                          </span>
                        </div>
                        <span style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>{p.model}</span>
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: '10px' }}>
                      <button 
                        onClick={() => {
                          setEditingProvider(p);
                          setIsEditingProvider(true);
                        }} 
                        className="btn btn-secondary" 
                        style={{ padding: '6px 12px', fontSize: '0.8rem' }}
                      >
                        Editar
                      </button>
                      <button 
                        onClick={() => handleDeleteProvider(p.id)} 
                        className="btn btn-secondary" 
                        style={{ padding: '6px 12px', fontSize: '0.8rem', color: 'var(--danger)', borderColor: 'rgba(239, 68, 68, 0.2)' }}
                      >
                        Excluir
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
