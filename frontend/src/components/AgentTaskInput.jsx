import React, { useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Sparkles, Send, Loader2, Bot } from 'lucide-react';

export function AgentTaskInput() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const [instruction, setInstruction] = useState('');
  const [isRunning, setIsRunning] = useState(false);
  const [logs, setLogs] = useState([]);
  const [agentResult, setAgentResult] = useState(null);

  if (!currentWorkspace) return null;

  const handleRunTask = async (e) => {
    e.preventDefault();
    if (!instruction.trim() || isRunning) return;

    setIsRunning(true);
    setLogs([]);
    setAgentResult(null);

    try {
      const API_BASE = import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api';
      const res = await fetch(`${API_BASE}/workspace/${currentWorkspace.id}/agent-task`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ instruction: instruction.trim() })
      });

      if (res.ok) {
        const data = await res.json();
        setLogs(data.events || []);
        const lastEvent = (data.events || []).find((ev) => ev.step === 'completed');
        if (lastEvent) {
          setAgentResult(lastEvent.result);
        }
      }
    } catch (err) {
      console.error("Error executing agent task:", err);
    } finally {
      setIsRunning(false);
    }
  };

  return (
    <div className="codex-card" style={{ marginBottom: '6px', padding: '6px 10px', backgroundColor: 'var(--color-surface)' }}>
      <form onSubmit={handleRunTask} style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
        <Bot size={16} color="var(--color-primary)" style={{ flexShrink: 0 }} />
        <input
          type="text"
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="Peça uma tarefa ao Agente (ex: 'Analise os 10 primeiros editais e liste exigências de ISO')..."
          style={{
            flex: 1,
            padding: '4px 10px',
            fontSize: '12px',
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-sm)',
            fontFamily: 'var(--font-sans)',
            backgroundColor: 'var(--color-surface-subtle)'
          }}
        />
        <button
          type="submit"
          disabled={isRunning || !instruction.trim()}
          className="codex-pill-btn"
          style={{ padding: '3px 10px', fontSize: '11px', flexShrink: 0 }}
        >
          {isRunning ? <Loader2 size={12} className="animate-spin" /> : <Send size={12} />} Executar
        </button>
      </form>

      {logs.length > 0 && (
        <div style={{ marginTop: '6px', padding: '6px 8px', backgroundColor: 'var(--color-surface-subtle)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', fontSize: '11px' }}>
          <div style={{ fontWeight: '600', marginBottom: '2px', color: 'var(--color-text-secondary)', fontFamily: 'var(--font-mono)' }}>
            Passos do Agente:
          </div>
          {logs.map((log, idx) => (
            <div key={idx} style={{ color: log.step === 'error' ? 'var(--color-danger)' : 'var(--color-text)' }}>
              • {log.message}
            </div>
          ))}
        </div>
      )}

      {agentResult && (
        <div style={{ marginTop: '6px', padding: '8px', backgroundColor: 'var(--color-surface-subtle)', borderLeft: '3px solid var(--color-success)', borderRadius: 'var(--radius-sm)', fontSize: '12px', lineHeight: '1.4' }}>
          <strong>Resposta do Agente:</strong>
          <div style={{ marginTop: '4px', whiteSpace: 'pre-wrap' }}>{agentResult}</div>
        </div>
      )}
    </div>
  );
}
