import React, { useState } from 'react';
import {
  Sparkles, Bot, Send, X, ChevronDown, ChevronRight, Plus,
  Layers, CheckCircle2, MessageSquare, Play, Filter, AlertCircle,
  Smartphone, Monitor, RefreshCw, PanelRight, Minimize2, Maximize2,
  ExternalLink, Eye, EyeOff, Terminal, ArrowRight, ArrowLeft,
  HelpCircle, CheckSquare, Square
} from 'lucide-react';
import { PrototypeSwitcher } from '../PrototypeSwitcher';

// ── Micro-Animation Stylesheets (Self-Contained & Gorgeous) ───────────────────
const PROTOTYPE_STYLES = `
  @keyframes ambient-glow {
    0%, 100% { box-shadow: 0 8px 32px rgba(2, 132, 199, 0.35), 0 0 0 1px rgba(56, 189, 248, 0.25); }
    50% { box-shadow: 0 12px 40px rgba(59, 130, 246, 0.55), 0 0 0 2px rgba(96, 165, 250, 0.45); }
  }

  @keyframes spring-pop-center {
    0% { opacity: 0; transform: translate(-50%, 40px) scale(0.92); }
    70% { opacity: 1; transform: translate(-50%, -4px) scale(1.01); }
    100% { opacity: 1; transform: translate(-50%, 0) scale(1); }
  }

  @keyframes spring-pop-modal {
    0% { opacity: 0; transform: scale(0.9) translateY(20px); }
    70% { transform: scale(1.02) translateY(-2px); }
    100% { opacity: 1; transform: scale(1) translateY(0); }
  }

  @keyframes message-slide-in {
    from { opacity: 0; transform: translateY(12px) scale(0.98); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }

  @keyframes pulse-caret {
    0%, 100% { opacity: 1; transform: scaleY(1); }
    50% { opacity: 0.15; transform: scaleY(0.85); }
  }

  .interactive-chip {
    transition: transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), background-color 0.18s ease, box-shadow 0.18s ease;
  }
  .interactive-chip:hover {
    transform: translateY(-1.5px) scale(1.02);
    box-shadow: 0 4px 12px rgba(56, 189, 248, 0.25);
  }
  .interactive-chip:active {
    transform: scale(0.95);
  }

  .interactive-btn {
    transition: transform 0.15s cubic-bezier(0.16, 1, 0.3, 1), filter 0.15s ease, background-color 0.15s ease;
  }
  .interactive-btn:hover {
    transform: translateY(-1px) scale(1.03);
    filter: brightness(1.12);
  }
  .interactive-btn:active {
    transform: scale(0.94);
  }

  .pulse-border-glow {
    animation: ambient-glow 3s ease-in-out infinite;
  }
`;

// ── Mock Subagent Data ───────────────────────────────────────────────────────
const MOCK_SUBAGENTS = {
  analyst_1: {
    name: 'Subagente #42: Leitor de Editais',
    role: 'ler_documento (Quick Mode)',
    file: 'edital__104.pdf',
    pages: '14 de 86',
    transcript: [
      { step: '1. Invocação', desc: 'Recebido candidate_id=104, query="tração 4x4".' },
      { step: '2. Download & OCR', desc: 'Baixado PDF do PNCP (12.4 MB). Extração pág 10-25.' },
      { step: '3. Extração', desc: 'Item 4.2: "Caminhão com tração integral 4x4 e 280cv".' },
      { step: '4. Decisão', desc: 'Similaridade: 100% com o TR.' }
    ]
  },
  analyst_2: {
    name: 'Subagente #43: Analista de Atas',
    role: 'ler_documento (Deep Mode)',
    file: 'ata__88.pdf',
    pages: '3 de 12',
    transcript: [
      { step: '1. Invocação', desc: 'Verificando preços homologados em ata de registro de preços.' },
      { step: '2. Extração de Tabela', desc: 'Item 1: R$ 685.000,00 (Auto Máquinas Ltda).' },
      { step: '3. Validação Art. 23', desc: 'Preço validado dentro do intervalo P25-P75.' }
    ]
  }
};

const MOCK_THREADS = [
  { id: 't1', title: 'Caminhão Pipa 4x4', count: 4 },
  { id: 't2', title: 'Exigências ISO 9001', count: 2 },
  { id: 't3', title: 'Editais Região Sul', count: 5 }
];

const INITIAL_MESSAGES = [
  {
    id: 'm1',
    role: 'user',
    text: 'Analise os 5 primeiros editais e verifique a exigência de tração 4x4.',
    time: '14:20'
  },
  {
    id: 'm2',
    role: 'assistant',
    text: 'Identifiquei **3 editais compatíveis com tração 4x4** (Média: R$ 680.000,00). Há 1 edital com dúvida de similaridade.',
    time: '14:21',
    thoughts: [
      { subagentId: 'analyst_1', summary: 'Item 4.2 exige tração integral 4x4 em edital__104.pdf' },
      { subagentId: 'analyst_2', summary: 'Preço de R$ 685.000,00 validado em ata__88.pdf' }
    ],
    hasPendingQuestion: true
  }
];

// ── AGY 2.0 Interactive Question Modal ───────────────────────────────────────
function AGYQuestionModal({ isOpen, onClose, onSubmit }) {
  const [selectedOption, setSelectedOption] = useState('opt1');
  const [customText, setCustomText] = useState('');

  if (!isOpen) return null;

  const options = [
    { id: 'opt1', label: 'Aceitar Parcial (50%+)', desc: 'Inclui o caminhão 4x2 com redução na amostragem do Art. 23' },
    { id: 'opt2', label: 'Manter Apenas MATCH 100%', desc: 'Descarta modelos 4x2 e busca novos editais 4x4 no PNCP' },
    { id: 'opt3', label: 'Redirecionar Foco da Pesquisa', desc: 'Especificar critérios adicionais por texto livre' },
  ];

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        backgroundColor: 'rgba(5, 10, 20, 0.86)',
        backdropFilter: 'blur(16px)',
        zIndex: 1200,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '16px',
        animation: 'fadeIn 0.2s ease'
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: '450px',
          backgroundColor: '#0f172a',
          border: '1px solid rgba(234, 179, 8, 0.45)',
          borderRadius: '16px',
          boxShadow: '0 25px 60px rgba(0, 0, 0, 0.8), 0 0 30px rgba(234, 179, 8, 0.15)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          color: '#ffffff',
          animation: 'spring-pop-modal 0.32s cubic-bezier(0.16, 1, 0.3, 1)'
        }}
      >
        <div style={{ padding: '12px 16px', backgroundColor: 'rgba(234, 179, 8, 0.12)', borderBottom: '1px solid rgba(234, 179, 8, 0.25)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <HelpCircle size={17} color="#fde047" />
            <span style={{ fontSize: '12.5px', fontWeight: '700', color: '#fef08a' }}>
              AGY 2.0 • Decisão do Usuário (HITL)
            </span>
          </div>
          <button onClick={onClose} className="interactive-btn" style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '2px' }}>
            <X size={16} />
          </button>
        </div>

        <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ fontSize: '12px', fontWeight: '600', color: '#f8fafc', lineHeight: '1.45' }}>
            O edital de Maringá/PR especifica caminhão 4x2 com redução de torque. Como deseja prosseguir para fechar o quórum legal do Art. 23?
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {options.map((opt) => (
              <label
                key={opt.id}
                onClick={() => setSelectedOption(opt.id)}
                className="interactive-chip"
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: '10px',
                  padding: '10px 12px',
                  borderRadius: '8px',
                  backgroundColor: selectedOption === opt.id ? 'rgba(56, 189, 248, 0.14)' : 'rgba(255, 255, 255, 0.04)',
                  border: selectedOption === opt.id ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.08)',
                  cursor: 'pointer'
                }}
              >
                <input
                  type="radio"
                  name="agy_option"
                  checked={selectedOption === opt.id}
                  onChange={() => setSelectedOption(opt.id)}
                  style={{ marginTop: '2px', accentColor: '#38bdf8' }}
                />
                <div>
                  <div style={{ fontSize: '11.5px', fontWeight: '700', color: selectedOption === opt.id ? '#38bdf8' : '#ffffff' }}>
                    {opt.label}
                  </div>
                  <div style={{ fontSize: '10.5px', color: '#94a3b8', marginTop: '2px' }}>{opt.desc}</div>
                </div>
              </label>
            ))}
          </div>

          {selectedOption === 'opt3' && (
            <input
              type="text"
              placeholder="Ex: Priorize editais estaduais..."
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              style={{ width: '100%', padding: '8px 12px', fontSize: '11px', borderRadius: '6px', border: '1px solid #eab308', backgroundColor: 'rgba(0,0,0,0.3)', color: '#fff', outline: 'none' }}
              autoFocus
            />
          )}
        </div>

        <div style={{ padding: '12px 16px', borderTop: '1px solid rgba(255, 255, 255, 0.1)', backgroundColor: 'rgba(0, 0, 0, 0.3)', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
          <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn" style={{ padding: '5px 12px', fontSize: '11px', color: '#94a3b8' }}>
            Pular
          </button>
          <button
            onClick={() => {
              const label = options.find((o) => o.id === selectedOption)?.label;
              onSubmit(label + (customText ? `: ${customText}` : ''));
            }}
            className="codex-pill-btn interactive-btn"
            style={{ padding: '5px 14px', fontSize: '11.5px', backgroundColor: '#0284c7', color: '#fff', border: 'none' }}
          >
            Confirmar Decisão
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Subagent Inspector Modal ─────────────────────────────────────────────────
function SubagentInspector({ subagentId, onClose }) {
  const subagent = MOCK_SUBAGENTS[subagentId];
  if (!subagent) return null;

  return (
    <div style={{ position: 'absolute', inset: 0, backgroundColor: 'rgba(10, 15, 29, 0.97)', backdropFilter: 'blur(16px)', zIndex: 1150, display: 'flex', flexDirection: 'column', padding: '14px', color: '#ffffff', animation: 'fadeIn 0.2s ease' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid rgba(255, 255, 255, 0.12)', paddingBottom: '8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Terminal size={16} color="#38bdf8" />
          <div>
            <div style={{ fontSize: '12px', fontWeight: '700', color: '#38bdf8' }}>{subagent.name}</div>
            <div style={{ fontSize: '10px', color: '#94a3b8' }}>{subagent.role} • {subagent.file}</div>
          </div>
        </div>
        <button onClick={onClose} className="interactive-btn" style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '2px' }}><X size={16} /></button>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '12px 0', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        {subagent.transcript.map((item, idx) => (
          <div key={idx} className="interactive-chip" style={{ padding: '8px 10px', backgroundColor: 'rgba(255, 255, 255, 0.05)', borderRadius: '6px', borderLeft: '3px solid #0284c7' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: '#93c5fd' }}>{item.step}</div>
            <div style={{ fontSize: '11px', color: '#e2e8f0', marginTop: '2px' }}>{item.desc}</div>
          </div>
        ))}
      </div>

      <button onClick={onClose} className="codex-pill-btn interactive-btn" style={{ padding: '6px', fontSize: '11px', backgroundColor: '#0284c7', color: '#fff', border: 'none' }}>
        <ArrowLeft size={12} /> Voltar ao Chat Principal
      </button>
    </div>
  );
}

// ── Variant A: Desktop Bottom-Center Google Drive Pattern (Icon Pill ↔ Bottom Center Window ↔ Side Drawer) ──
function VariantA() {
  const [layoutMode, setLayoutMode] = useState('floating'); // 'floating' (bottom-center window) | 'drawer' (side panel)
  const [isMinimized, setIsMinimized] = useState(false);
  const [showThinking, setShowThinking] = useState(true);
  const [reasoningOpen, setReasoningOpen] = useState(false);
  const [activeThread, setActiveThread] = useState(MOCK_THREADS[0].id);
  const [inspectingSubagent, setInspectingSubagent] = useState(null);
  const [isQuestionModalOpen, setIsQuestionModalOpen] = useState(false);
  const [inputValue, setInputValue] = useState('');
  const [messages, setMessages] = useState(INITIAL_MESSAGES);
  const [isStreaming, setIsStreaming] = useState(false);

  const isDrawer = layoutMode === 'drawer';

  const handleSend = (e) => {
    e.preventDefault();
    if (!inputValue.trim()) return;
    const userMsg = { id: Date.now().toString(), role: 'user', text: inputValue, time: 'Agora' };
    setMessages((prev) => [...prev, userMsg]);
    setInputValue('');
    setIsStreaming(true);

    setTimeout(() => {
      setIsStreaming(false);
      setMessages((prev) => [
        ...prev,
        {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          text: 'Com base no TR e nos editais do PNCP, atualizei a amostragem com 3 preços válidos.',
          time: 'Agora'
        }
      ]);
    }, 1000);
  };

  const handleAnswerQuestion = (decisionText) => {
    setIsQuestionModalOpen(false);
    setMessages((prev) => [
      ...prev,
      { id: Date.now().toString(), role: 'user', text: `[Decisão Confirmada]: ${decisionText}`, time: 'Agora' },
      { id: (Date.now() + 1).toString(), role: 'assistant', text: 'Decisão registrada. O quórum foi recalculado com sucesso no relatório do Art. 23.', time: 'Agora' }
    ]);
  };

  return (
    <div style={{ display: 'flex', height: '100%', width: '100%', position: 'relative', overflow: 'hidden', backgroundColor: 'var(--color-surface-subtle)' }}>
      <style>{PROTOTYPE_STYLES}</style>

      {/* Background Main Page (Table) */}
      <div style={{ flex: 1, padding: '16px 20px', overflowY: 'auto', transition: 'margin-right 0.3s ease', marginRight: isDrawer && !isMinimized ? '420px' : 0 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <div>
            <span style={{ fontSize: '11px', color: 'var(--color-primary)', fontWeight: '700', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              GOOGLE DRIVE / GEMINI PATTERN (BOTTOM-CENTER PINNED)
            </span>
            <h2 style={{ fontSize: '15px', fontWeight: '700', color: 'var(--color-text)', margin: '2px 0 0 0' }}>
              Aquisição de Caminhão Pipa 15.000L — PNCP
            </h2>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <span className="codex-badge" style={{ backgroundColor: '#ecfdf5', color: '#059669' }}>3 Preços Art. 23</span>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {[
            { orgao: 'Cascavel / PR', valor: 'R$ 685.000,00', status: 'MATCH 100%' },
            { orgao: 'Consórcio Vale / SC', valor: 'R$ 710.000,00', status: 'MATCH 92%' },
            { orgao: 'Sec. Obras / SP', valor: 'R$ 640.000,00', status: 'PARCIAL 65%' },
          ].map((row, idx) => (
            <div key={idx} className="interactive-chip" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 14px', backgroundColor: 'var(--color-surface)', border: '1px solid var(--color-border)', borderRadius: '6px' }}>
              <span style={{ fontWeight: '600', fontSize: '12px' }}>{row.orgao}</span>
              <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
                <span style={{ fontFamily: 'monospace', fontWeight: '700', color: 'var(--color-primary)' }}>{row.valor}</span>
                <span style={{ fontSize: '10px', fontWeight: '700', padding: '2px 6px', borderRadius: '4px', backgroundColor: '#ecfdf5', color: '#059669' }}>{row.status}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── Resting Pill: DOCKED TO BOTTOM CENTER (Icon Only, Glowing Ambient Border) ── */}
      {isMinimized && (
        <button
          onClick={() => setIsMinimized(false)}
          className="pulse-border-glow interactive-btn"
          style={{
            position: 'fixed',
            bottom: '72px',
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 1000,
            width: '48px',
            height: '48px',
            borderRadius: '50%',
            backgroundColor: 'var(--color-primary)',
            color: '#ffffff',
            border: '1px solid rgba(255, 255, 255, 0.3)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: 'pointer'
          }}
          title="Abrir Assistente Maestro AI"
        >
          <Sparkles size={21} color="#93c5fd" />
        </button>
      )}

      {/* ── Active Window: DOCKED TO BOTTOM CENTER OR Side Drawer ── */}
      {!isMinimized && (
        <div
          style={{
            position: 'fixed',
            ...(isDrawer
              ? { top: '40px', right: 0, bottom: 0, width: '420px', borderRadius: 0, borderLeft: '1px solid rgba(255, 255, 255, 0.15)' }
              : { bottom: '72px', left: '50%', transform: 'translateX(-50%)', width: '620px', maxWidth: '94vw', height: '440px', borderRadius: '16px', border: '1px solid rgba(255, 255, 255, 0.18)', animation: 'spring-pop-center 0.34s cubic-bezier(0.16, 1, 0.3, 1)' }),
            backgroundColor: 'rgba(15, 23, 42, 0.97)',
            backdropFilter: 'blur(16px)',
            boxShadow: '0 24px 60px rgba(0, 0, 0, 0.65), 0 0 20px rgba(2, 132, 199, 0.2)',
            display: 'flex',
            flexDirection: 'column',
            zIndex: 1050,
            color: '#ffffff',
            overflow: 'hidden',
            transition: 'all 0.28s cubic-bezier(0.16, 1, 0.3, 1)'
          }}
        >
          {inspectingSubagent && (
            <SubagentInspector subagentId={inspectingSubagent} onClose={() => setInspectingSubagent(null)} />
          )}

          <AGYQuestionModal
            isOpen={isQuestionModalOpen}
            onClose={() => setIsQuestionModalOpen(false)}
            onSubmit={handleAnswerQuestion}
          />

          {/* Window Header */}
          <div style={{ padding: '10px 14px', borderBottom: '1px solid rgba(255, 255, 255, 0.1)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', backgroundColor: 'rgba(255, 255, 255, 0.03)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flex: 1 }}>
              <div style={{ width: '24px', height: '24px', borderRadius: '6px', backgroundColor: 'rgba(56, 189, 248, 0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <Sparkles size={14} color="#38bdf8" />
              </div>
              <select
                value={activeThread}
                onChange={(e) => setActiveThread(e.target.value)}
                style={{ backgroundColor: 'rgba(255, 255, 255, 0.08)', color: '#fff', border: '1px solid rgba(255, 255, 255, 0.15)', borderRadius: '6px', padding: '3px 8px', fontSize: '11.5px', fontWeight: '600', outline: 'none', cursor: 'pointer' }}
              >
                {MOCK_THREADS.map((t) => (
                  <option key={t.id} value={t.id} style={{ backgroundColor: '#1e293b' }}>
                    {t.title}
                  </option>
                ))}
              </select>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <button
                onClick={() => setShowThinking(!showThinking)}
                className="interactive-btn"
                style={{ background: 'none', border: 'none', color: showThinking ? '#38bdf8' : '#64748b', cursor: 'pointer', padding: '4px 6px', fontSize: '10.5px', fontWeight: '700', display: 'flex', alignItems: 'center', gap: '4px', borderRadius: '4px', backgroundColor: 'rgba(255,255,255,0.05)' }}
                title="Alternar Raciocínio (Modo Conciso vs Detalhado)"
              >
                {showThinking ? <Eye size={12} /> : <EyeOff size={12} />}
                {showThinking ? 'CoT Ativo' : 'Conciso'}
              </button>

              <button
                onClick={() => setLayoutMode(isDrawer ? 'floating' : 'drawer')}
                className="interactive-btn"
                style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '4px', borderRadius: '4px' }}
                title={isDrawer ? 'Desafixar para Janela Central Inferior' : 'Fixar no Painel Lateral (Drawer)'}
              >
                <PanelRight size={14} color={isDrawer ? '#38bdf8' : '#94a3b8'} />
              </button>

              <button
                onClick={() => setIsMinimized(true)}
                className="interactive-btn"
                style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '4px', borderRadius: '4px' }}
                title="Minimizar para Botão Ícone"
              >
                <Minimize2 size={14} />
              </button>
            </div>
          </div>

          {/* Message Stream */}
          <div style={{ flex: 1, padding: '12px 14px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {messages.map((m) => (
              <div key={m.id} style={{ display: 'flex', flexDirection: 'column', alignItems: m.role === 'user' ? 'flex-end' : 'flex-start', animation: 'message-slide-in 0.25s ease-out' }}>
                <div
                  style={{
                    maxWidth: '90%',
                    padding: '9px 13px',
                    borderRadius: m.role === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                    backgroundColor: m.role === 'user' ? '#0284c7' : 'rgba(255, 255, 255, 0.07)',
                    border: m.role === 'user' ? 'none' : '1px solid rgba(255, 255, 255, 0.09)',
                    fontSize: '12px',
                    lineHeight: '1.45',
                    boxShadow: '0 2px 8px rgba(0,0,0,0.2)'
                  }}
                >
                  <div>{m.text}</div>

                  {/* Thinking Section */}
                  {showThinking && m.thoughts && (
                    <div style={{ marginTop: '8px', borderTop: '1px solid rgba(255, 255, 255, 0.1)', paddingTop: '6px' }}>
                      <button
                        onClick={() => setReasoningOpen(!reasoningOpen)}
                        className="interactive-btn"
                        style={{ background: 'none', border: 'none', color: '#93c5fd', fontSize: '10.5px', fontWeight: '700', display: 'flex', alignItems: 'center', gap: '4px', cursor: 'pointer', padding: 0 }}
                      >
                        <Sparkles size={11} color="#60a5fa" />
                        Raciocínio ({m.thoughts.length} passos)
                        {reasoningOpen ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                      </button>

                      {reasoningOpen && (
                        <div style={{ marginTop: '6px', display: 'flex', flexDirection: 'column', gap: '4px', animation: 'fadeIn 0.2s ease' }}>
                          {m.thoughts.map((t, idx) => (
                            <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11px', color: '#cbd5e1' }}>
                              <button
                                onClick={() => setInspectingSubagent(t.subagentId)}
                                className="interactive-chip"
                                style={{
                                  backgroundColor: 'rgba(56, 189, 248, 0.15)',
                                  border: '1px solid rgba(56, 189, 248, 0.4)',
                                  color: '#38bdf8',
                                  borderRadius: '4px',
                                  padding: '2px 6px',
                                  fontSize: '10px',
                                  fontFamily: 'monospace',
                                  cursor: 'pointer',
                                  display: 'flex',
                                  alignItems: 'center',
                                  gap: '3px'
                                }}
                                title="Abrir transcript isolado do subagente"
                              >
                                <span>{t.subagentId}</span>
                                <ExternalLink size={9} />
                              </button>
                              <span style={{ fontSize: '10.5px' }}>{t.summary}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* AGY 2.0 Question Trigger Button */}
                  {m.hasPendingQuestion && (
                    <div style={{ marginTop: '8px', padding: '8px 10px', backgroundColor: 'rgba(234, 179, 8, 0.12)', border: '1px solid rgba(234, 179, 8, 0.35)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <div style={{ fontSize: '11px', color: '#fef08a', display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <HelpCircle size={13} color="#fde047" />
                        <span>Decisão pendente (HITL)</span>
                      </div>
                      <button
                        onClick={() => setIsQuestionModalOpen(true)}
                        className="codex-pill-btn interactive-btn"
                        style={{ padding: '4px 10px', fontSize: '10.5px', backgroundColor: '#eab308', color: '#000', fontWeight: '700', border: 'none' }}
                      >
                        Responder Pergunta →
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}

            {isStreaming && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#94a3b8', fontSize: '12px', padding: '4px 0' }}>
                <Sparkles size={13} color="#38bdf8" />
                <span>Agente Maestro digitando</span>
                <span style={{ display: 'inline-block', width: '2px', height: '14px', backgroundColor: '#38bdf8', animation: 'pulse-caret 1s infinite' }} />
              </div>
            )}
          </div>

          {/* Input Composer */}
          <form
            onSubmit={handleSend}
            style={{ padding: '10px 12px', borderTop: '1px solid rgba(255, 255, 255, 0.1)', display: 'flex', gap: '8px', backgroundColor: 'rgba(0, 0, 0, 0.25)' }}
          >
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              placeholder="Digite uma instrução ao Maestro..."
              style={{ flex: 1, padding: '7px 12px', fontSize: '12px', borderRadius: '8px', border: '1px solid rgba(255, 255, 255, 0.12)', backgroundColor: 'rgba(255, 255, 255, 0.05)', color: '#fff', outline: 'none' }}
            />
            <button type="submit" className="codex-pill-btn interactive-btn" style={{ padding: '7px 14px', backgroundColor: '#0284c7', color: '#fff', border: 'none' }}>
              <Send size={13} />
            </button>
          </form>
        </div>
      )}
    </div>
  );
}

// ── Variant B: Mobile Bottom Sheet ───────────────────────────────────────────
function VariantB() {
  const [isOpen, setIsOpen] = useState(true);
  const [reasoningOpen, setReasoningOpen] = useState(false);
  const [inspectingSubagent, setInspectingSubagent] = useState(null);
  const [isQuestionModalOpen, setIsQuestionModalOpen] = useState(false);
  const [inputValue, setInputValue] = useState('');
  const [messages, setMessages] = useState(INITIAL_MESSAGES);

  const handleAnswerQuestion = (decisionText) => {
    setIsQuestionModalOpen(false);
    setMessages((prev) => [
      ...prev,
      { id: Date.now().toString(), role: 'user', text: `[Decisão]: ${decisionText}`, time: 'Agora' }
    ]);
  };

  return (
    <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100%', width: '100%', backgroundColor: '#0f172a', padding: '10px' }}>
      <style>{PROTOTYPE_STYLES}</style>
      <div style={{ width: '390px', height: '720px', maxHeight: '92vh', backgroundColor: 'var(--color-surface-subtle)', borderRadius: '32px', border: '6px solid #334155', position: 'relative', overflow: 'hidden', display: 'flex', flexDirection: 'column', boxShadow: '0 20px 50px rgba(0,0,0,0.5)' }}>
        
        {/* Mobile Header */}
        <div style={{ height: '40px', backgroundColor: 'var(--color-primary)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 14px', color: '#fff' }}>
          <span style={{ fontWeight: '700', fontSize: '12px' }}>Licitações IA Mobile</span>
          <span style={{ fontSize: '9px', backgroundColor: 'rgba(255,255,255,0.2)', padding: '1px 5px', borderRadius: '8px' }}>PNCP</span>
        </div>

        {/* Mobile Main List */}
        <div style={{ flex: 1, padding: '10px', overflowY: 'auto' }}>
          <div style={{ fontSize: '10px', color: '#64748b', fontWeight: '700', marginBottom: '6px' }}>EDITAIS (3)</div>
          {['Cascavel / PR — R$ 685k', 'Consórcio Vale — R$ 710k', 'Sec. Obras SP — R$ 640k'].map((title, i) => (
            <div key={i} className="interactive-chip" style={{ padding: '8px', backgroundColor: '#fff', borderRadius: '6px', border: '1px solid #e2e8f0', marginBottom: '6px', fontSize: '11px', fontWeight: '600' }}>
              {title}
            </div>
          ))}
        </div>

        {/* Mobile FAB Pill: Icon Only at Bottom Center */}
        {!isOpen && (
          <button
            onClick={() => setIsOpen(true)}
            className="pulse-border-glow interactive-btn"
            style={{ position: 'absolute', bottom: '16px', left: '50%', transform: 'translateX(-50%)', width: '46px', height: '46px', borderRadius: '50%', backgroundColor: 'var(--color-primary)', color: '#fff', border: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
            title="Abrir Maestro"
          >
            <Sparkles size={19} color="#93c5fd" />
          </button>
        )}

        {/* Mobile Slide-Up Bottom Sheet */}
        {isOpen && (
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: '84%', backgroundColor: 'rgba(15, 23, 42, 0.98)', backdropFilter: 'blur(16px)', borderRadius: '18px 18px 0 0', borderTop: '1px solid rgba(255, 255, 255, 0.18)', display: 'flex', flexDirection: 'column', zIndex: 100, color: '#fff', animation: 'slideUp 0.3s cubic-bezier(0.16, 1, 0.3, 1)' }}>
            {inspectingSubagent && (
              <SubagentInspector subagentId={inspectingSubagent} onClose={() => setInspectingSubagent(null)} />
            )}

            <AGYQuestionModal
              isOpen={isQuestionModalOpen}
              onClose={() => setIsQuestionModalOpen(false)}
              onSubmit={handleAnswerQuestion}
            />

            <div style={{ width: '100%', display: 'flex', justifyContent: 'center', padding: '6px 0', cursor: 'grab' }}>
              <div style={{ width: '36px', height: '4px', backgroundColor: 'rgba(255, 255, 255, 0.35)', borderRadius: '2px' }} />
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '4px 12px 8px 12px', borderBottom: '1px solid rgba(255, 255, 255, 0.1)' }}>
              <span style={{ fontSize: '12px', fontWeight: '700', display: 'flex', alignItems: 'center', gap: '4px' }}><Sparkles size={13} color="#38bdf8" /> Maestro Mobile</span>
              <button onClick={() => setIsOpen(false)} className="interactive-btn" style={{ background: 'none', border: 'none', color: '#94a3b8' }}><X size={15} /></button>
            </div>

            <div style={{ flex: 1, padding: '8px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {messages.map((m) => (
                <div key={m.id} style={{ alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '90%', padding: '7px 11px', borderRadius: '10px', backgroundColor: m.role === 'user' ? '#0284c7' : 'rgba(255,255,255,0.08)', fontSize: '11.5px' }}>
                  {m.text}
                  {m.hasPendingQuestion && (
                    <div style={{ marginTop: '6px' }}>
                      <button
                        onClick={() => setIsQuestionModalOpen(true)}
                        className="codex-pill-btn interactive-btn"
                        style={{ padding: '3px 8px', fontSize: '10.5px', backgroundColor: '#eab308', color: '#000', fontWeight: '700', border: 'none' }}
                      >
                        ⚡ Responder Pergunta HITL
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>

            <form onSubmit={(e) => { e.preventDefault(); if (inputValue) { setMessages([...messages, { id: Date.now().toString(), role: 'user', text: inputValue }]); setInputValue(''); } }} style={{ padding: '6px 8px 10px 8px', display: 'flex', gap: '4px', borderTop: '1px solid rgba(255,255,255,0.1)' }}>
              <input type="text" value={inputValue} onChange={(e) => setInputValue(e.target.value)} placeholder="Pergunte ao Maestro..." style={{ flex: 1, padding: '6px 10px', fontSize: '11px', borderRadius: '16px', backgroundColor: 'rgba(255,255,255,0.08)', border: '1px solid rgba(255,255,255,0.15)', color: '#fff', outline: 'none' }} />
              <button type="submit" className="interactive-btn" style={{ width: '30px', height: '30px', borderRadius: '50%', backgroundColor: '#0284c7', border: 'none', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Send size={12} /></button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Variant C: Dual-Mode Simulator ──────────────────────────────────────────
function VariantC() {
  const [deviceMode, setDeviceMode] = useState('desktop');

  return (
    <div style={{ height: '100%', width: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ height: '36px', backgroundColor: '#0f172a', borderBottom: '1px solid rgba(255,255,255,0.1)', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '10px', color: '#fff' }}>
        <span style={{ fontSize: '10px', color: '#94a3b8', fontWeight: '700' }}>SIMULADOR:</span>
        <button onClick={() => setDeviceMode('desktop')} className="interactive-btn" style={{ padding: '3px 10px', borderRadius: '4px', fontSize: '10.5px', fontWeight: '700', backgroundColor: deviceMode === 'desktop' ? '#0284c7' : 'transparent', color: '#fff', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px' }}>
          <Monitor size={12} /> Desktop (Janela Central Inferior ↔ Drawer)
        </button>
        <button onClick={() => setDeviceMode('mobile')} className="interactive-btn" style={{ padding: '3px 10px', borderRadius: '4px', fontSize: '10.5px', fontWeight: '700', backgroundColor: deviceMode === 'mobile' ? '#0284c7' : 'transparent', color: '#fff', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px' }}>
          <Smartphone size={12} /> Mobile (Bottom Sheet)
        </button>
      </div>

      <div style={{ flex: 1, overflow: 'hidden' }}>
        {deviceMode === 'desktop' ? <VariantA /> : <VariantB />}
      </div>
    </div>
  );
}

// ── Main Export ─────────────────────────────────────────────────────────────
export function ChatUIPrototype() {
  const [variant, setVariant] = useState('A');

  const VARIANTS = [
    { key: 'A', name: 'Desktop Drive (Botão Ícone Central → Janela Central Inferior ↔ Drawer)' },
    { key: 'B', name: 'Mobile Sheet (Ícone FAB Central → Bottom Sheet)' },
    { key: 'C', name: 'Simulador Desktop ↔ Mobile' },
  ];

  return (
    <div style={{ height: 'calc(100vh - 40px)', width: '100vw', display: 'flex', flexDirection: 'column', position: 'relative', overflow: 'hidden' }}>
      {variant === 'A' && <VariantA />}
      {variant === 'B' && <VariantB />}
      {variant === 'C' && <VariantC />}

      <PrototypeSwitcher
        variants={VARIANTS}
        currentVariant={variant}
        onSelectVariant={setVariant}
      />
    </div>
  );
}
