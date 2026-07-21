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
      const res = await fetch(`http://localhost:8000/api/workspace/${currentWorkspace.id}/agent-task`, {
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
    <div className="codex-card" style={{ marginBottom: '16px', backgroundColor: 'var(--color-surface-subtle)' }}>
      <form onSubmit={handleRunTask} style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
        <Bot size={20} color="var(--color-primary)" />
        <input
          type="text"
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="Peça uma tarefa ao Agente (ex: 'Analise os 10 primeiros editais e liste exigências de ISO')..."
          style={{ flex: 1, padding: '8px 12px', fontSize: '13px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-pill)', fontFamily: 'var(--font-sans)' }}
        />
        <button
          type="submit"
          disabled={isRunning || !instruction.trim()}
          className="codex-pill-btn"
          style={{ padding: '6px 16px', fontSize: '12px' }}
        >
          {isRunning ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} Executar
        </button>
      </form>

      {logs.length > 0 && (
        <div style={{ marginTop: '12px', padding: '10px', backgroundColor: 'var(--color-surface)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', fontSize: '12px' }}>
          <div style={{ fontWeight: '600', marginBottom: '4px', color: 'var(--color-text-secondary)', fontFamily: 'var(--font-mono)' }}>
            Passos do Agente:
          </div>
          {logs.map((log, idx) => (
            <div key={idx} style={{ color: log.step === 'error' ? 'var(--color-danger)' : 'var(--color-text)', marginBottom: '2px' }}>
              • {log.message}
            </div>
          ))}
        </div>
      )}

      {agentResult && (
        <div style={{ marginTop: '12px', padding: '12px', backgroundColor: 'var(--color-surface)', borderLeft: '3px solid var(--color-success)', borderRadius: 'var(--radius-sm)', fontSize: '13px', lineHeight: '1.5' }}>
          <strong>Resposta do Agente:</strong>
          <div style={{ marginTop: '6px', whiteSpace: 'pre-wrap' }}>{agentResult}</div>
        </div>
      )}
    </div>
  );
}
