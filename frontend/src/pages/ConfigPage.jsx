import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import {
  Activity,
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  Cpu,
  Edit2,
  ExternalLink,
  GripVertical,
  Layers,
  MoreHorizontal,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  XCircle,
} from 'lucide-react';
import { API_BASE } from '../config/api';
import { readJson, responseErrorMessage } from '../services/httpResponse';
import { runAsResourcePollingLeader } from '../services/crossTabPolling';
import './ConfigPage.css';

const PERIODS = [
  { value: 'today', label: 'Hoje' },
  { value: 'week', label: '7 dias' },
  { value: 'month', label: '30 dias' },
];

const TIER_LABELS = {
  any: 'Any',
  maestro: 'Maestro',
  worker: 'Worker',
};

const AGY_PROBE_CHECKS = [
  ['connectivity', 'Conectividade'],
  ['first_tool_call', 'Tool A'],
  ['valid_arguments', 'Argumentos'],
  ['continuation_after_tool_result', 'Continuação'],
  ['second_tool_call', 'Tool B'],
  ['terminal_response', 'Terminal'],
];

const AGY_PROBE_CLASSIFICATIONS = {
  compatible: { label: 'Compatível', tone: 'success' },
  unstable: { label: 'Instável', tone: 'warning' },
  inconclusive: { label: 'Inconclusivo', tone: 'warning' },
  incompatible: { label: 'Incompatível', tone: 'danger' },
};

const AGY_PROBE_FAILURE_LABELS = {
  connectivity: 'Conectividade',
  missing_first_tool_call: 'Tool A ausente',
  invalid_arguments: 'Argumentos inválidos',
  continuation_failure: 'Falha de continuação',
  missing_second_tool_call: 'Tool B ausente',
  incorrect_order: 'Ordem incorreta',
  non_termination: 'Loop sem término',
  incorrect_terminal_response: 'Terminal incorreto',
  rate_limit: 'Rate limit',
  circuit_breaker: 'Circuit breaker',
};

const numberFormatter = new Intl.NumberFormat('pt-BR');

function getUsage(status, period) {
  const raw = status?.usage?.[period];
  return {
    total_tokens: raw?.total_tokens || 0,
    prompt_tokens: raw?.prompt_tokens || 0,
    completion_tokens: raw?.completion_tokens || 0,
    estimated_cost: raw?.estimated_cost || 0,
    call_count: raw?.call_count || 0,
  };
}

function formatTimestamp(value) {
  if (!value) return 'Sem chamadas';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function getProviderHealth(provider, status) {
  if (!provider.enabled) {
    return { tone: 'neutral', label: 'Desativado', detail: 'Fora do roteamento' };
  }
  if (!status) {
    return { tone: 'neutral', label: 'Sem telemetria', detail: 'Status indisponível' };
  }
  if (status.circuit_state === 'open') {
    return {
      tone: 'danger',
      label: 'Circuito aberto',
      detail: `Cooldown ${status.circuit_cooldown_remaining || 0}s`,
    };
  }
  if (status.circuit_state === 'half_open') {
    return { tone: 'warning', label: 'Recuperando', detail: 'Circuito semiaberto' };
  }
  if (status.rate_limited) {
    return {
      tone: 'warning',
      label: 'Limitado',
      detail: status.rate_limit_remaining_seconds
        ? `Retoma em ${status.rate_limit_remaining_seconds}s`
        : 'Rate limit temporário',
    };
  }
  return { tone: 'success', label: 'Saudável', detail: 'Circuito fechado' };
}

function StatusDot({ tone = 'neutral' }) {
  return <span className={`config-status-dot config-status-dot--${tone}`} aria-hidden="true" />;
}

function ToggleSwitch({ checked, disabled, label, onClick, className = '' }) {
  return (
    <button
      type="button"
      className={`config-switch ${checked ? 'is-on' : ''} ${className}`}
      aria-label={label}
      aria-pressed={checked}
      disabled={disabled}
      onClick={onClick}
    />
  );
}

function formatProbeDuration(durationMs) {
  if (durationMs == null) return '—';
  if (durationMs < 1000) return `${durationMs} ms`;
  return `${(durationMs / 1000).toFixed(1)} s`;
}

function ProbeCheckMark({ status }) {
  if (status === 'passed') {
    return <CheckCircle2 size={13} aria-label="Aprovado" />;
  }
  if (status === 'failed') {
    return <XCircle size={13} aria-label="Falhou" />;
  }
  return <span className="config-probe-not-reached" aria-label="Não alcançado">—</span>;
}

function AGYProbeResult({ state }) {
  if (!state || state.status === 'idle') return null;
  if (state.status === 'loading') {
    return (
      <div className="config-probe-loading" role="status">
        <RefreshCw size={14} aria-hidden="true" />
        Executando {state.rounds === 5 ? 'bateria de 5 rodadas com espaçamento seguro' : 'probe rápido'}…
      </div>
    );
  }
  if (state.status === 'error') {
    return (
      <div className="config-probe-error" role="alert">
        <XCircle size={14} aria-hidden="true" /> {state.message}
      </div>
    );
  }

  const result = state.result;
  const classification = AGY_PROBE_CLASSIFICATIONS[result.classification]
    || AGY_PROBE_CLASSIFICATIONS.incompatible;
  return (
    <div className="config-probe-result">
      <div className="config-probe-summary">
        <div className="config-probe-summary-main">
          <span className={`config-state-tag config-state-tag--${classification.tone}`}>
            {classification.label}
          </span>
          <strong>{result.score}</strong>
          {result.inconclusive_rounds > 0 && (
            <span>{result.inconclusive_rounds} {result.inconclusive_rounds === 1 ? 'inconclusiva' : 'inconclusivas'}</span>
          )}
          <span>{result.llm_calls} chamadas LLM</span>
          <span>{formatProbeDuration(result.duration_ms)}</span>
          {result.request_interval_ms > 0 && (
            <span>intervalo ≥ {formatProbeDuration(result.request_interval_ms)}</span>
          )}
          <span>
            {result.tokens?.total_tokens != null
              ? `${numberFormatter.format(result.tokens.total_tokens)} tokens`
              : 'Tokens indisponíveis'}
          </span>
        </div>
        <div className="config-probe-aggregate-checks" aria-label="Resultado agregado do probe AGY">
          {AGY_PROBE_CHECKS.map(([key, label]) => {
            const check = result.checks?.[key] || { passed: 0, total: result.total_rounds };
            return (
              <div key={key}>
                <span>{label}</span>
                <strong>{check.passed}/{check.total}</strong>
              </div>
            );
          })}
        </div>
      </div>

      <div className="config-probe-rounds">
        {result.rounds.map((round) => (
          <div className={`config-probe-round ${round.ok ? 'is-ok' : round.inconclusive ? 'is-inconclusive' : 'is-failed'}`} key={round.round}>
            <div className="config-probe-round-head">
              <strong>Rodada {round.round}</strong>
              <span>{round.llm_calls} chamadas · {formatProbeDuration(round.duration_ms)}</span>
              <span>
                {round.tokens?.total_tokens != null
                  ? `${numberFormatter.format(round.tokens.total_tokens)} tokens`
                  : 'tokens —'}
              </span>
            </div>
            <div className="config-probe-round-checks">
              {AGY_PROBE_CHECKS.map(([key, label]) => (
                <span className={`config-probe-check is-${round.checks?.[key] || 'not_reached'}`} key={key}>
                  <ProbeCheckMark status={round.checks?.[key]} /> {label}
                </span>
              ))}
            </div>
            {!round.ok && (
              <div className={`config-probe-failure ${round.inconclusive ? 'is-inconclusive' : ''}`}>
                <strong>{AGY_PROBE_FAILURE_LABELS[round.failure_stage] || 'Falha'}</strong>
                {round.error && <span>{round.error}</span>}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function ConfigPage() {
  const showThinking = useWorkspaceStore((state) => state.showThinking);
  const setShowThinking = useWorkspaceStore((state) => state.setShowThinking);
  const defaultChatLayout = useWorkspaceStore((state) => state.defaultChatLayout);
  const setDefaultChatLayout = useWorkspaceStore((state) => state.setDefaultChatLayout);
  const workspaceBrowserAppearance = useWorkspaceStore((state) => state.workspaceBrowserAppearance);
  const setWorkspaceBrowserAppearance = useWorkspaceStore((state) => state.setWorkspaceBrowserAppearance);
  const workspaceDetailPlacement = useWorkspaceStore((state) => state.workspaceDetailPlacement);
  const setWorkspaceDetailPlacement = useWorkspaceStore((state) => state.setWorkspaceDetailPlacement);

  const [view, setView] = useState('root');
  const [providers, setProviders] = useState([]);
  const [statusData, setStatusData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [telemetryError, setTelemetryError] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [pendingAction, setPendingAction] = useState(null);
  const [period, setPeriod] = useState('today');
  const [routerTest, setRouterTest] = useState({ status: 'idle', message: '', modelUsed: null });
  const [agyProbeByProvider, setAgyProbeByProvider] = useState({});
  const [expandedProviderId, setExpandedProviderId] = useState(null);
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [draggedIndex, setDraggedIndex] = useState(null);
  const [dragOverIndex, setDragOverIndex] = useState(null);

  const [formPhase, setFormPhase] = useState('closed');
  const [editingId, setEditingId] = useState(null);
  const [formData, setFormData] = useState({
    name: '',
    model: '',
    api_key: '',
    api_base: '',
    input_token_limit: 128000,
    output_token_limit: 4096,
    monthly_cost_limit: 100.0,
    timeout: 30,
    retries: 1,
    max_retries: 3,
    base_backoff_seconds: 1.0,
    tier: 'any',
    enabled: true,
    priority: 1,
  });

  const dialogRef = useRef(null);
  const firstFieldRef = useRef(null);
  const restoreFocusRef = useRef(null);
  const rootTitleRef = useRef(null);
  const routerTitleRef = useRef(null);
  const showForm = formPhase !== 'closed';
  const isFormClosing = formPhase === 'closing';

  const fetchData = async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    else setLoading(true);
    setError(null);
    setTelemetryError(null);

    const loadProviders = async () => {
      try {
        const provRes = await fetch(`${API_BASE}/config/llm`);
        if (!provRes.ok) {
          throw new Error(await responseErrorMessage(provRes, 'Falha ao carregar provedores de LLM'));
        }

        const data = await readJson(provRes, 'Lista de provedores');
        setProviders(data);
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    const loadTelemetry = async () => {
      try {
        const statusRes = await fetch(`${API_BASE}/llm/status`);
        if (statusRes.ok) {
          const statusPayload = await readJson(statusRes, 'Status dos provedores');
          setStatusData(statusPayload.providers || []);
        } else {
          setStatusData([]);
          setTelemetryError(await responseErrorMessage(statusRes, 'Telemetria temporariamente indisponível'));
        }
      } catch (err) {
        setStatusData([]);
        setTelemetryError(err.message);
      }
    };
    try {
      await Promise.all([loadProviders(), loadTelemetry()]);
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    fetchData();
    const refreshOnReturn = () => {
      if (document.hidden) return;
      void runAsResourcePollingLeader(
        'router-config-status',
        () => fetchData({ background: true }),
        { minIntervalMs: 5000 },
      );
    };
    window.addEventListener('focus', refreshOnReturn);
    document.addEventListener('visibilitychange', refreshOnReturn);
    return () => {
      window.removeEventListener('focus', refreshOnReturn);
      document.removeEventListener('visibilitychange', refreshOnReturn);
    };
  }, []);

  useEffect(() => {
    if (formPhase === 'open') {
      firstFieldRef.current?.focus();
      return;
    }
    if (formPhase === 'closed' && restoreFocusRef.current) {
      restoreFocusRef.current.focus?.();
      restoreFocusRef.current = null;
    }
  }, [formPhase]);

  useEffect(() => {
    if (formPhase !== 'closing') return undefined;
    const dialog = dialogRef.current;
    if (!dialog) return undefined;

    const handleExitComplete = (event) => {
      if (event.target === dialog) setFormPhase('closed');
    };
    dialog.addEventListener('animationend', handleExitComplete);
    dialog.addEventListener('animationcancel', handleExitComplete);
    return () => {
      dialog.removeEventListener('animationend', handleExitComplete);
      dialog.removeEventListener('animationcancel', handleExitComplete);
    };
  }, [formPhase]);

  const statusById = useMemo(
    () => new Map(statusData.map((status) => [status.id, status])),
    [statusData],
  );

  const overview = useMemo(() => {
    const enabled = providers.filter((provider) => provider.enabled);
    const attention = enabled.filter((provider) => {
      const status = statusById.get(provider.id);
      return status?.circuit_state === 'open' || status?.circuit_state === 'half_open' || status?.rate_limited;
    });
    const enabledWithStatus = enabled.filter((provider) => statusById.has(provider.id));
    const healthy = Math.max(0, enabledWithStatus.length - attention.length);
    const totals = providers.reduce(
      (acc, provider) => {
        const usage = getUsage(statusById.get(provider.id), period);
        acc.tokens += usage.total_tokens;
        acc.cost += usage.estimated_cost;
        acc.calls += usage.call_count;
        return acc;
      },
      { tokens: 0, cost: 0, calls: 0 },
    );
    const latestStatus = statusData
      .filter((status) => status.last_call?.timestamp)
      .sort((a, b) => new Date(b.last_call.timestamp) - new Date(a.last_call.timestamp))[0];
    const latestProvider = latestStatus
      ? providers.find((provider) => provider.id === latestStatus.id)
      : null;

    return {
      enabled: enabled.length,
      attention: attention.length,
      healthy,
      totals,
      latestStatus,
      latestProvider,
    };
  }, [period, providers, statusById, statusData]);

  const routerSummary = useMemo(() => {
    if (error) return { tone: 'danger', label: 'Indisponível', detail: 'Não foi possível carregar os providers' };
    if (loading && providers.length === 0) return { tone: 'neutral', label: 'Carregando', detail: 'Lendo configuração' };
    if (telemetryError) return { tone: 'neutral', label: 'Status indisponível', detail: `${overview.enabled} ativos` };
    if (overview.enabled === 0) return { tone: 'neutral', label: 'Sem rota ativa', detail: 'Nenhum provider habilitado' };
    if (overview.attention > 0) {
      return {
        tone: 'warning',
        label: 'Atenção',
        detail: `${overview.attention} provider${overview.attention === 1 ? '' : 's'} com atenção`,
      };
    }
    return {
      tone: 'success',
      label: 'Operacional',
      detail: `${overview.healthy} saudável${overview.healthy === 1 ? '' : 'is'}`,
    };
  }, [error, loading, overview, providers.length, telemetryError]);

  const navigateToRouter = (providerId = null) => {
    if (providerId != null) setExpandedProviderId(providerId);
    setView('router');
    requestAnimationFrame(() => routerTitleRef.current?.focus());
  };

  const navigateToRoot = () => {
    setView('root');
    setExpandedProviderId(null);
    requestAnimationFrame(() => rootTitleRef.current?.focus());
  };

  const requestCloseForm = () => {
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    setFormPhase((currentPhase) => (
      currentPhase === 'open' ? (reduceMotion ? 'closed' : 'closing') : currentPhase
    ));
  };

  const handleDialogKeyDown = (event) => {
    if (formPhase !== 'open') return;
    if (event.key === 'Escape') {
      event.preventDefault();
      requestCloseForm();
      return;
    }
    if (event.key !== 'Tab') return;

    const dialog = dialogRef.current;
    if (!dialog) return;
    const focusable = Array.from(
      dialog.querySelectorAll(
        'button:not(:disabled), input:not(:disabled), select:not(:disabled), [href], [tabindex]:not([tabindex="-1"])',
      ),
    );
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const openForm = (provider = null) => {
    restoreFocusRef.current = document.activeElement;
    setEditingId(provider?.id ?? null);
    setFormData(
      provider
        ? {
            name: provider.name || '',
            model: provider.model || '',
            api_key: provider.api_key || '',
            api_base: provider.api_base || '',
            input_token_limit: provider.input_token_limit || 128000,
            output_token_limit: provider.output_token_limit || 4096,
            monthly_cost_limit: provider.monthly_cost_limit || 100.0,
            timeout: provider.timeout || 30,
            retries: provider.retries || 1,
            max_retries: provider.max_retries !== undefined ? provider.max_retries : 3,
            base_backoff_seconds:
              provider.base_backoff_seconds !== undefined ? provider.base_backoff_seconds : 1.0,
            tier: provider.tier || 'any',
            enabled: provider.enabled !== undefined ? provider.enabled : true,
            priority: provider.priority || 1,
          }
        : {
            name: '',
            model: 'openai/gpt-4o',
            api_key: '',
            api_base: '',
            input_token_limit: 128000,
            output_token_limit: 4096,
            monthly_cost_limit: 100.0,
            timeout: 30,
            retries: 1,
            max_retries: 3,
            base_backoff_seconds: 1.0,
            tier: 'any',
            enabled: true,
            priority: providers.length + 1,
          },
    );
    setFormPhase('open');
  };

  const handleTestRouter = async () => {
    setRouterTest({ status: 'loading', message: '', modelUsed: null });
    try {
      const res = await fetch(`${API_BASE}/llm/test`, { method: 'POST' });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Falha ao testar o RouterLLM'));
      const data = await readJson(res, 'Teste do RouterLLM');
      setRouterTest({
        status: 'success',
        message: data.response || '(resposta vazia)',
        modelUsed: data.model_used || null,
      });
      fetchData({ background: true });
    } catch (err) {
      setRouterTest({ status: 'error', message: err.message, modelUsed: null });
    }
  };

  const handleAgyProbe = async (provider, rounds) => {
    setAgyProbeByProvider((current) => ({
      ...current,
      [provider.id]: { status: 'loading', rounds },
    }));
    try {
      const res = await fetch(`${API_BASE}/config/llm/${provider.id}/agy-probe`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rounds }),
      });
      if (!res.ok) {
        throw new Error(await responseErrorMessage(res, 'Falha ao testar compatibilidade AGY'));
      }
      const result = await readJson(res, 'Probe de compatibilidade AGY');
      setAgyProbeByProvider((current) => ({
        ...current,
        [provider.id]: { status: 'success', rounds, result },
      }));
      fetchData({ background: true });
    } catch (err) {
      setAgyProbeByProvider((current) => ({
        ...current,
        [provider.id]: { status: 'error', rounds, message: err.message },
      }));
    }
  };

  const handleDelete = async (provider) => {
    if (!window.confirm(`Tem certeza que deseja remover o provedor “${provider.name}”?`)) return;
    setPendingAction(`delete-${provider.id}`);
    setFeedback(null);
    try {
      const res = await fetch(`${API_BASE}/config/llm/${provider.id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Erro ao excluir provedor'));
      setFeedback({ type: 'success', message: `${provider.name} foi removido.` });
      if (expandedProviderId === provider.id) setExpandedProviderId(null);
      await fetchData({ background: true });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
    } finally {
      setPendingAction(null);
    }
  };

  const handleToggle = async (provider) => {
    const nextState = !provider.enabled;
    setPendingAction(`toggle-${provider.id}`);
    setFeedback(null);
    try {
      const res = await fetch(`${API_BASE}/config/llm/${provider.id}/toggle`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: nextState }),
      });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Erro ao alterar status do provedor'));
      setFeedback({
        type: 'success',
        message: `${provider.name} foi ${nextState ? 'habilitado' : 'desabilitado'} no Router.`,
      });
      await fetchData({ background: true });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
    } finally {
      setPendingAction(null);
    }
  };

  const handleTierChange = async (provider, newTier) => {
    setPendingAction(`tier-${provider.id}`);
    setFeedback(null);
    try {
      const res = await fetch(`${API_BASE}/config/llm/${provider.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...provider, tier: newTier }),
      });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Erro ao atualizar tier do provedor'));
      setFeedback({ type: 'success', message: `Papel de ${provider.name} atualizado para ${TIER_LABELS[newTier]}.` });
      await fetchData({ background: true });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
    } finally {
      setPendingAction(null);
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setPendingAction('save-provider');
    setFeedback(null);
    try {
      const url = editingId ? `${API_BASE}/config/llm/${editingId}` : `${API_BASE}/config/llm`;
      const method = editingId ? 'PUT' : 'POST';
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(formData),
      });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Falha ao salvar o provedor de LLM'));
      const providerName = formData.name;
      const wasEditing = Boolean(editingId);
      requestCloseForm();
      setFeedback({
        type: 'success',
        message: wasEditing ? `${providerName} foi atualizado.` : `${providerName} foi adicionado ao Router.`,
      });
      await fetchData({ background: true });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
    } finally {
      setPendingAction(null);
    }
  };

  const handleReorder = async (fromIndex, toIndex) => {
    if (fromIndex === null || toIndex === null || fromIndex === toIndex) return;
    if (fromIndex < 0 || fromIndex >= providers.length || toIndex < 0 || toIndex >= providers.length) return;

    const newProviders = [...providers];
    const [movedItem] = newProviders.splice(fromIndex, 1);
    newProviders.splice(toIndex, 0, movedItem);
    setProviders(newProviders);
    setPendingAction('reorder');
    setFeedback(null);

    try {
      const res = await fetch(`${API_BASE}/config/llm/order`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: newProviders.map((provider) => provider.id) }),
      });
      if (!res.ok) throw new Error(await responseErrorMessage(res, 'Erro ao atualizar prioridade dos provedores'));
      setFeedback({ type: 'success', message: 'Prioridade dos provedores atualizada.' });
      await fetchData({ background: true });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
      await fetchData({ background: true });
    } finally {
      setPendingAction(null);
    }
  };

  const handleMovePriority = (index, direction) => {
    if (direction === 'up' && index === 0) return;
    if (direction === 'down' && index === providers.length - 1) return;
    handleReorder(index, direction === 'up' ? index - 1 : index + 1);
  };

  const renderLiveFeedback = () => (
    <div className="config-live-region" aria-live="polite" aria-atomic="true">
      {feedback && !showForm && (
        <div
          className={`config-feedback config-feedback--${feedback.type}`}
          role={feedback.type === 'error' ? 'alert' : 'status'}
        >
          {feedback.type === 'success' ? (
            <CheckCircle2 size={15} aria-hidden="true" />
          ) : (
            <XCircle size={15} aria-hidden="true" />
          )}
          <span>{feedback.message}</span>
        </div>
      )}
      {telemetryError && (
        <div className="config-feedback config-feedback--warning" role="status">
          <ShieldAlert size={15} aria-hidden="true" />
          <span>{telemetryError}. A configuração dos providers continua disponível.</span>
        </div>
      )}
    </div>
  );

  const renderMiniProvider = (provider, index) => {
    const health = getProviderHealth(provider, statusById.get(provider.id));
    const isBusy = pendingAction === `toggle-${provider.id}` || pendingAction === 'reorder';
    return (
      <div className="config-router-mini-row" key={provider.id}>
        <span className="config-router-mini-priority">#{index + 1}</span>
        <div className="config-router-mini-id">
          <strong title={provider.name}>{provider.name}</strong>
          <span title={provider.model}>{provider.model}</span>
        </div>
        <div className="config-router-mini-health" title={`${health.label} — ${health.detail}`}>
          <StatusDot tone={health.tone} />
          <span>{health.label}</span>
        </div>
        <ToggleSwitch
          checked={provider.enabled}
          disabled={isBusy}
          label={`${provider.enabled ? 'Desativar' : 'Ativar'} ${provider.name}`}
          onClick={() => handleToggle(provider)}
          className="config-switch--compact"
        />
        <button
          type="button"
          className="config-kebab"
          aria-label={`Mais configurações para ${provider.name}`}
          onClick={() => navigateToRouter(provider.id)}
        >
          <MoreHorizontal size={18} aria-hidden="true" />
        </button>
      </div>
    );
  };

  return (
    <div className="config-page">
      {view === 'root' ? (
        <div className="config-settings-root">
          <header className="config-settings-head">
            <h1 ref={rootTitleRef} tabIndex="-1">Configurações</h1>
            <p>Ajuste a aparência do Workspace, o comportamento do Maestro e os modelos usados pelo aplicativo.</p>
          </header>

          {renderLiveFeedback()}

          <div className="config-panel">
          <section className="config-settings-section" aria-labelledby="config-appearance-title">
            <div className="config-section-copy">
              <h2 id="config-appearance-title">Aparência</h2>
              <p>Como as contratações e seus detalhes aparecem no Workspace.</p>
            </div>
            <div className="config-settings-list">
              <div className="config-setting-row">
                <div className="config-setting-main">
                  <div className="config-setting-label">
                    <strong>Visual das contratações</strong>
                    <span>Escolha entre o visual atual e a lista inspirada no PNCP.</span>
                  </div>
                </div>
                <fieldset className="config-choice-group">
                  <legend className="config-choice-legend">Visual das contratações</legend>
                  <label className={workspaceBrowserAppearance === 'normal' ? 'is-selected' : ''}>
                    <input type="radio" name="workspace-appearance" value="normal" checked={workspaceBrowserAppearance === 'normal'} onChange={() => setWorkspaceBrowserAppearance('normal')} />
                    <span>Normal</span>
                  </label>
                  <label className={workspaceBrowserAppearance === 'clean' ? 'is-selected' : ''}>
                    <input type="radio" name="workspace-appearance" value="clean" checked={workspaceBrowserAppearance === 'clean'} onChange={() => setWorkspaceBrowserAppearance('clean')} />
                    <span>CleanPNCP</span>
                  </label>
                </fieldset>
              </div>

              <div className="config-setting-row">
                <div className="config-setting-main">
                  <div className="config-setting-label">
                    <strong>Detalhes da contratação</strong>
                    <span>Defina onde Itens, Documentos, Atas e Contratos abrem.</span>
                  </div>
                </div>
                <fieldset className="config-choice-group">
                  <legend className="config-choice-legend">Posição dos detalhes da contratação</legend>
                  <label className={workspaceDetailPlacement === 'below' ? 'is-selected' : ''}>
                    <input type="radio" name="workspace-detail-placement" value="below" checked={workspaceDetailPlacement === 'below'} onChange={() => setWorkspaceDetailPlacement('below')} />
                    <span>Abaixo</span>
                  </label>
                  <label className={workspaceDetailPlacement === 'side' ? 'is-selected' : ''}>
                    <input type="radio" name="workspace-detail-placement" value="side" checked={workspaceDetailPlacement === 'side'} onChange={() => setWorkspaceDetailPlacement('side')} />
                    <span>Lateral quando houver espaço</span>
                  </label>
                </fieldset>
              </div>
            </div>
          </section>

          <section className="config-settings-section" aria-labelledby="config-agent-title">
            <div className="config-section-copy">
              <h2 id="config-agent-title">Agente</h2>
              <p>Comportamento do assistente durante a conversa.</p>
            </div>
            <div className="config-settings-list">
              <div className="config-setting-row">
                <div className="config-setting-main">
                  <div className="config-setting-label">
                    <strong>Exibir raciocínio</strong>
                    <span>Quando ativado, mostra o raciocínio enviado pelo modelo enquanto ele gera a resposta.</span>
                  </div>
                </div>
                <div className="config-setting-control">
                  <span className="config-value-text">{showThinking ? 'Ativo' : 'Desativado'}</span>
                  <ToggleSwitch
                    checked={showThinking}
                    label={`${showThinking ? 'Desativar' : 'Ativar'} exibição de raciocínio`}
                    onClick={() => setShowThinking(!showThinking)}
                  />
                </div>
              </div>

              <div className="config-setting-row">
                <div className="config-setting-main">
                  <div className="config-setting-label">
                    <strong>Abertura do chat</strong>
                    <span>Como o assistente abre por padrão no computador.</span>
                  </div>
                </div>
                <fieldset className="config-choice-group">
                  <legend className="config-choice-legend">Abertura do chat</legend>
                  <label className={defaultChatLayout === 'drawer' ? 'is-selected' : ''}>
                    <input type="radio" name="chat-layout" value="drawer" checked={defaultChatLayout === 'drawer'} onChange={() => setDefaultChatLayout('drawer')} />
                    <span>Painel lateral</span>
                  </label>
                  <label className={defaultChatLayout === 'floating' ? 'is-selected' : ''}>
                    <input type="radio" name="chat-layout" value="floating" checked={defaultChatLayout === 'floating'} onChange={() => setDefaultChatLayout('floating')} />
                    <span>Janela central inferior</span>
                  </label>
                </fieldset>
              </div>
            </div>
          </section>

          <section className="config-settings-section" aria-labelledby="config-routing-title">
            <div className="config-section-copy">
              <h2 id="config-routing-title">Modelos e roteamento</h2>
              <p>Disponibilidade, prioridade e fallback dos modelos.</p>
            </div>
            <div className="config-router-card">
              <div className="config-router-card-head">
                <div className="config-router-card-title">
                  <div className="config-setting-label">
                    <strong>RouterLLM</strong>
                    <span>Ordem, disponibilidade e fallback.</span>
                  </div>
                </div>
                <div className="config-router-card-meta">
                  {!loading && !error && <strong>{overview.enabled} ativo{overview.enabled === 1 ? '' : 's'}</strong>}
                  <span className={`config-router-health config-router-health--${routerSummary.tone}`}>
                    <StatusDot tone={routerSummary.tone} />
                    {routerSummary.label}
                  </span>
                  <button
                    type="button"
                    className="config-kebab"
                    aria-label="Abrir configurações completas do RouterLLM"
                    onClick={() => navigateToRouter()}
                  >
                    <MoreHorizontal size={18} aria-hidden="true" />
                  </button>
                </div>
              </div>

              {error ? (
                <div className="config-inline-error" role="alert">
                  <ShieldAlert size={18} aria-hidden="true" />
                  <div>
                    <strong>Não foi possível carregar o RouterLLM.</strong>
                    <span>{error}</span>
                  </div>
                  <button type="button" className="config-btn config-btn--secondary" onClick={() => fetchData()}>
                    <RefreshCw size={15} aria-hidden="true" /> Tentar novamente
                  </button>
                </div>
              ) : loading && providers.length === 0 ? (
                <div className="config-router-mini-list" aria-label="Carregando providers">
                  {[0, 1, 2].map((item) => <div className="config-skeleton config-skeleton--mini" key={item} />)}
                </div>
              ) : providers.length === 0 ? (
                <div className="config-router-empty">
                  <span>Nenhum provider cadastrado.</span>
                  <button type="button" className="config-btn config-btn--secondary" onClick={() => navigateToRouter()}>
                    Configurar Router
                  </button>
                </div>
              ) : (
                <>
                  <div className="config-router-mini-list">
                    {providers.slice(0, 3).map(renderMiniProvider)}
                  </div>
                  {providers.length > 3 && (
                    <button type="button" className="config-router-more" onClick={() => navigateToRouter()}>
                      +{providers.length - 3} outro{providers.length - 3 === 1 ? '' : 's'} provider{providers.length - 3 === 1 ? '' : 's'}
                      <span>Gerenciar todos</span>
                    </button>
                  )}
                </>
              )}
            </div>
          </section>
          </div>
        </div>
      ) : (
        <div className="config-router-view">
          <button type="button" className="config-back" onClick={navigateToRoot}>
            <ArrowLeft size={15} aria-hidden="true" /> Configurações
          </button>

          <header className="config-router-head">
            <div>
              <div className="config-eyebrow">Modelos e roteamento</div>
              <h1 ref={routerTitleRef} tabIndex="-1">RouterLLM</h1>
              <div className="config-router-sub">
                <span className={`config-router-health config-router-health--${routerSummary.tone}`}>
                  <StatusDot tone={routerSummary.tone} /> {routerSummary.label}
                </span>
                {!loading && !error && <strong>{overview.enabled} ativo{overview.enabled === 1 ? '' : 's'}</strong>}
                <span>{routerSummary.detail}</span>
                {refreshing && <span className="config-refreshing"><RefreshCw size={13} aria-hidden="true" /> Atualizando</span>}
              </div>
            </div>
            <div className="config-router-actions">
              <button
                type="button"
                className={`config-btn config-btn--secondary ${routerTest.status === 'loading' ? 'is-loading' : ''}`}
                aria-busy={routerTest.status === 'loading'}
                onClick={handleTestRouter}
                disabled={routerTest.status === 'loading' || Boolean(error)}
              >
                {routerTest.status === 'loading'
                  ? <RefreshCw size={15} className="config-icon-spin" aria-hidden="true" />
                  : <Activity size={15} aria-hidden="true" />}
                {routerTest.status === 'loading' ? 'Testando…' : 'Testar Router'}
              </button>
              <button type="button" className="config-btn config-btn--primary" onClick={() => openForm()}>
                <Plus size={15} aria-hidden="true" /> Adicionar
              </button>
            </div>
          </header>

          {renderLiveFeedback()}

          {routerTest.status !== 'idle' && routerTest.status !== 'loading' && (
            <div
              className={`config-router-result config-router-result--${routerTest.status}`}
              role={routerTest.status === 'error' ? 'alert' : 'status'}
            >
              {routerTest.status === 'success' ? <CheckCircle2 size={16} aria-hidden="true" /> : <XCircle size={16} aria-hidden="true" />}
              <div>
                <strong>{routerTest.status === 'success' ? 'Router OK' : 'Falha no Router'}</strong>
                {routerTest.modelUsed && <span>{routerTest.modelUsed}</span>}
                <p>{routerTest.message}</p>
              </div>
            </div>
          )}

          <section className="config-provider-section" aria-labelledby="config-provider-title">
            <div className="config-provider-toolbar">
              <div>
                <h2 id="config-provider-title">Prioridade de fallback</h2>
                <span>Arraste no desktop ou use as setas para alterar a ordem.</span>
              </div>
              {!loading && !error && <span>{providers.length} cadastrado{providers.length === 1 ? '' : 's'}</span>}
            </div>

            {error ? (
              <div className="config-inline-error config-inline-error--standalone" role="alert">
                <ShieldAlert size={18} aria-hidden="true" />
                <div>
                  <strong>Não foi possível carregar os providers.</strong>
                  <span>{error}</span>
                </div>
                <button type="button" className="config-btn config-btn--secondary" onClick={() => fetchData()}>
                  <RefreshCw size={15} aria-hidden="true" /> Tentar novamente
                </button>
              </div>
            ) : loading && providers.length === 0 ? (
              <div className="config-provider-list" aria-label="Carregando providers">
                {[0, 1, 2].map((item) => <div className="config-skeleton config-skeleton--provider" key={item} />)}
              </div>
            ) : providers.length === 0 ? (
              <div className="config-empty-state">
                <Cpu size={26} aria-hidden="true" />
                <strong>Nenhum provider cadastrado</strong>
                <p>Adicione o primeiro provider para criar uma rota de LLM.</p>
                <button type="button" className="config-btn config-btn--primary" onClick={() => openForm()}>
                  <Plus size={15} aria-hidden="true" /> Adicionar provider
                </button>
              </div>
            ) : (
              <div className="config-provider-list">
                {providers.map((provider, index) => {
                  const status = statusById.get(provider.id);
                  const health = getProviderHealth(provider, status);
                  const usage = getUsage(status, period);
                  const isExpanded = expandedProviderId === provider.id;
                  const probeState = agyProbeByProvider[provider.id] || { status: 'idle' };
                  const isProbeRunning = probeState.status === 'loading';
                  const isBusy = pendingAction?.endsWith(`-${provider.id}`) || pendingAction === 'reorder' || isProbeRunning;

                  return (
                    <article
                      className={`config-provider ${!provider.enabled ? 'is-disabled' : ''} ${dragOverIndex === index && draggedIndex !== index ? 'is-drag-over' : ''}`}
                      key={provider.id}
                      onDragOver={(event) => {
                        event.preventDefault();
                        event.dataTransfer.dropEffect = 'move';
                        if (dragOverIndex !== index) setDragOverIndex(index);
                      }}
                      onDragLeave={() => {
                        if (dragOverIndex === index) setDragOverIndex(null);
                      }}
                      onDrop={(event) => {
                        event.preventDefault();
                        if (draggedIndex !== null && draggedIndex !== index) handleReorder(draggedIndex, index);
                        setDraggedIndex(null);
                        setDragOverIndex(null);
                      }}
                    >
                      <div className="config-provider-row">
                        <div className="config-priority">
                          <span className="config-priority-number">#{index + 1}</span>
                          <div
                            className="config-drag-handle"
                            draggable
                            aria-hidden="true"
                            title="Arrastar para reordenar prioridade"
                            onDragStart={(event) => {
                              setDraggedIndex(index);
                              event.dataTransfer.effectAllowed = 'move';
                              event.dataTransfer.setData('text/plain', index.toString());
                            }}
                            onDragEnd={() => {
                              setDraggedIndex(null);
                              setDragOverIndex(null);
                            }}
                          >
                            <GripVertical size={17} />
                          </div>
                          <div className="config-priority-buttons">
                            <button
                              type="button"
                              aria-label={`Aumentar prioridade de ${provider.name}`}
                              title="Aumentar prioridade"
                              disabled={index === 0 || pendingAction === 'reorder'}
                              onClick={() => handleMovePriority(index, 'up')}
                            >
                              <ArrowUp size={14} aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              aria-label={`Diminuir prioridade de ${provider.name}`}
                              title="Diminuir prioridade"
                              disabled={index === providers.length - 1 || pendingAction === 'reorder'}
                              onClick={() => handleMovePriority(index, 'down')}
                            >
                              <ArrowDown size={14} aria-hidden="true" />
                            </button>
                          </div>
                        </div>

                        <div className="config-provider-id">
                          <div className="config-provider-name">
                            <strong title={provider.name}>{provider.name}</strong>
                            <span className={`config-state-tag config-state-tag--${health.tone}`}>{health.label}</span>
                          </div>
                          <div className="config-provider-model" title={provider.model}>{provider.model}</div>
                        </div>

                        <div className="config-provider-health" title={`${health.label} — ${health.detail}`}>
                          <StatusDot tone={health.tone} />
                          <div>
                            <strong>{health.detail}</strong>
                            <small>
                              {status?.last_call?.latency != null
                                ? `Última chamada ${status.last_call.latency}s`
                                : formatTimestamp(status?.last_call?.timestamp)}
                            </small>
                          </div>
                        </div>

                        <ToggleSwitch
                          checked={provider.enabled}
                          disabled={isBusy}
                          label={`${provider.enabled ? 'Desativar' : 'Ativar'} ${provider.name}`}
                          onClick={() => handleToggle(provider)}
                          className="config-switch--compact"
                        />

                        <button
                          type="button"
                          className="config-kebab"
                          aria-label={`Mais configurações para ${provider.name}`}
                          aria-expanded={isExpanded}
                          aria-controls={`provider-details-${provider.id}`}
                          onClick={() => setExpandedProviderId(isExpanded ? null : provider.id)}
                        >
                          <MoreHorizontal size={18} aria-hidden="true" />
                        </button>
                      </div>

                      <div
                        className={`config-provider-details-panel ${isExpanded ? 'is-open' : ''}`}
                        id={`provider-details-${provider.id}`}
                        aria-hidden={!isExpanded}
                        inert={!isExpanded}
                      >
                        <div className="config-provider-details">
                          <div className="config-detail-grid">
                            <section className="config-detail-panel">
                              <div className="config-detail-heading"><Layers size={14} aria-hidden="true" /> Telemetria</div>
                              <dl>
                                <div><dt>Tokens totais</dt><dd>{numberFormatter.format(usage.total_tokens)}</dd></div>
                                <div><dt>Prompt</dt><dd>{numberFormatter.format(usage.prompt_tokens)}</dd></div>
                                <div><dt>Completion</dt><dd>{numberFormatter.format(usage.completion_tokens)}</dd></div>
                                <div><dt>Chamadas</dt><dd>{usage.call_count}</dd></div>
                                <div><dt>Custo estimado</dt><dd>${usage.estimated_cost.toFixed(4)} USD</dd></div>
                              </dl>
                            </section>

                            <section className="config-detail-panel">
                              <div className="config-detail-heading"><Activity size={14} aria-hidden="true" /> Resiliência</div>
                              <dl>
                                <div><dt>Circuito</dt><dd>{status?.circuit_state || 'closed'}</dd></div>
                                <div><dt>Falhas na janela</dt><dd>{status?.circuit_failure_count || 0}/3</dd></div>
                                <div><dt>Cooldown</dt><dd>{status?.circuit_cooldown_remaining ? `${status.circuit_cooldown_remaining}s` : '—'}</dd></div>
                                <div><dt>Rate limit</dt><dd>{status?.rate_limited ? status.rate_limit_reason || 'Ativo' : 'Não'}</dd></div>
                                <div><dt>Última chamada</dt><dd>{formatTimestamp(status?.last_call?.timestamp)}</dd></div>
                              </dl>
                              {status?.last_call?.error && <div className="config-last-error">{status.last_call.error}</div>}
                            </section>

                            <section className="config-detail-panel">
                              <div className="config-detail-heading"><Cpu size={14} aria-hidden="true" /> Roteamento</div>
                              <label className="config-inline-field" htmlFor={`tier-${provider.id}`}>
                                <span>Papel agêntico</span>
                                <select
                                  id={`tier-${provider.id}`}
                                  value={provider.tier || 'any'}
                                  disabled={pendingAction === `tier-${provider.id}`}
                                  onChange={(event) => handleTierChange(provider, event.target.value)}
                                >
                                  <option value="any">Qualquer / fallback geral</option>
                                  <option value="maestro">Maestro / orquestrador Pro</option>
                                  <option value="worker">Worker / micro-skill Flash</option>
                                </select>
                              </label>
                              <dl>
                                <div><dt>Max retries</dt><dd>{provider.max_retries ?? 3}x</dd></div>
                                <div><dt>Base backoff</dt><dd>{provider.base_backoff_seconds ?? 1}s</dd></div>
                                <div><dt>Timeout</dt><dd>{provider.timeout ?? 30}s</dd></div>
                              </dl>
                            </section>
                          </div>

                          <section className="config-agy-probe-panel" aria-label={`Compatibilidade AGY de ${provider.name}`}>
                            <div className="config-agy-probe-head">
                              <div>
                                <div className="config-detail-heading"><Activity size={14} aria-hidden="true" /> Compatibilidade AGY</div>
                                <p>Valida o loop real com este provider isolado, sem fallback e sem persistir dados de workspace. As chamadas são espaçadas conforme o limite de RPM.</p>
                              </div>
                              <div className="config-agy-probe-actions">
                                <button
                                  type="button"
                                  className="config-btn config-btn--secondary"
                                  disabled={isProbeRunning}
                                  onClick={() => handleAgyProbe(provider, 1)}
                                >
                                  <Activity size={14} aria-hidden="true" />
                                  {isProbeRunning && probeState.rounds === 1 ? 'Testando…' : 'Testar compatibilidade AGY'}
                                </button>
                                <button
                                  type="button"
                                  className="config-btn config-btn--secondary"
                                  disabled={isProbeRunning}
                                  onClick={() => handleAgyProbe(provider, 5)}
                                >
                                  <RefreshCw size={14} aria-hidden="true" />
                                  {isProbeRunning && probeState.rounds === 5 ? 'Executando 5x…' : 'Bateria 5x'}
                                </button>
                              </div>
                            </div>
                            <AGYProbeResult state={probeState} />
                          </section>

                          <div className="config-detail-actions">
                            <div className="config-detail-actions-main">
                              {status?.dashboard_url && (
                                <a href={status.dashboard_url} target="_blank" rel="noopener noreferrer" className="config-btn config-btn--secondary">
                                  <ExternalLink size={14} aria-hidden="true" /> Provider dashboard
                                </a>
                              )}
                              <button type="button" className="config-btn config-btn--secondary" onClick={() => openForm(provider)}>
                                <Edit2 size={14} aria-hidden="true" /> Editar configuração
                              </button>
                            </div>
                            <button
                              type="button"
                              className="config-btn config-btn--danger"
                              disabled={pendingAction === `delete-${provider.id}`}
                              onClick={() => handleDelete(provider)}
                            >
                              <Trash2 size={14} aria-hidden="true" />
                              {pendingAction === `delete-${provider.id}` ? 'Excluindo…' : 'Excluir provider'}
                            </button>
                          </div>
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {!error && providers.length > 0 && (
            <section className={`config-diagnostics ${showDiagnostics ? 'is-open' : ''}`}>
              <button
                type="button"
                className="config-diagnostics-trigger"
                aria-expanded={showDiagnostics}
                aria-controls="config-diagnostics-content"
                onClick={() => setShowDiagnostics(!showDiagnostics)}
              >
                <span>
                  <strong>Diagnóstico e telemetria</strong>
                  <small>Circuit breaker, última chamada, latência, custo e uso agregado.</small>
                </span>
                <span className="config-diagnostics-side">
                  {showDiagnostics ? 'Fechar' : 'Abrir'} <ChevronDown size={15} aria-hidden="true" />
                </span>
              </button>

              <div
                className={`config-diagnostics-panel ${showDiagnostics ? 'is-open' : ''}`}
                id="config-diagnostics-content"
                aria-hidden={!showDiagnostics}
                inert={!showDiagnostics}
              >
                <div className="config-diagnostics-content">
                  <div className="config-period-control" aria-label="Período da telemetria">
                    {PERIODS.map((item) => (
                      <button
                        type="button"
                        key={item.value}
                        className={period === item.value ? 'is-active' : ''}
                        aria-pressed={period === item.value}
                        onClick={() => setPeriod(item.value)}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                  <div className="config-diagnostics-grid">
                    <div><span>Uso</span><strong>{numberFormatter.format(overview.totals.tokens)} tokens</strong><small>{overview.totals.calls} chamadas</small></div>
                    <div><span>Custo estimado</span><strong>${overview.totals.cost.toFixed(4)} USD</strong><small>{PERIODS.find((item) => item.value === period)?.label}</small></div>
                    <div><span>Saúde</span><strong>{routerSummary.label}</strong><small>{routerSummary.detail}</small></div>
                    <div><span>Última chamada</span><strong>{overview.latestProvider?.name || 'Sem atividade'}</strong><small>{formatTimestamp(overview.latestStatus?.last_call?.timestamp)}</small></div>
                  </div>
                </div>
              </div>
            </section>
          )}
        </div>
      )}

      {showForm && (
        <div
          className={`config-dialog-backdrop ${isFormClosing ? 'is-closing' : ''}`}
          aria-hidden={isFormClosing ? 'true' : undefined}
          onMouseDown={(event) => {
            if (formPhase === 'open' && event.target === event.currentTarget) requestCloseForm();
          }}
        >
          <div
            ref={dialogRef}
            className={`config-dialog ${isFormClosing ? 'is-closing' : ''}`}
            role={formPhase === 'open' ? 'dialog' : undefined}
            aria-modal={formPhase === 'open' ? 'true' : undefined}
            aria-labelledby={formPhase === 'open' ? 'config-dialog-title' : undefined}
            inert={isFormClosing}
            onKeyDown={handleDialogKeyDown}
          >
            <div className="config-dialog-header">
              <div>
                <div className="config-eyebrow">Configuração do provider</div>
                <h2 id="config-dialog-title">{editingId ? 'Editar provider LLM' : 'Novo provider LLM'}</h2>
              </div>
              <button type="button" className="config-dialog-close" aria-label="Fechar edição" onClick={requestCloseForm}>
                <XCircle size={20} aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="config-form">
              <section className="config-form-section">
                <div className="config-form-section-heading">
                  <strong>Identidade</strong>
                  <span>Nome legível e identificador de modelo usado pelo LiteLLM.</span>
                </div>
                <div className="config-form-grid">
                  <label className="config-field">
                    <span>Nome do provider</span>
                    <input
                      ref={firstFieldRef}
                      type="text"
                      placeholder="Ex: Gemini 1.5 Flash"
                      value={formData.name}
                      onChange={(event) => setFormData({ ...formData, name: event.target.value })}
                      required
                    />
                  </label>
                  <label className="config-field">
                    <span>Modelo (formato LiteLLM)</span>
                    <input
                      type="text"
                      placeholder="Ex: openai/gpt-4o"
                      value={formData.model}
                      onChange={(event) => setFormData({ ...formData, model: event.target.value })}
                      required
                    />
                  </label>
                </div>
              </section>

              <section className="config-form-section">
                <div className="config-form-section-heading">
                  <strong>Conexão</strong>
                  <span>Credencial e endpoint opcional, preservando a configuração já existente.</span>
                </div>
                <div className="config-form-grid">
                  <label className="config-field">
                    <span>API Key</span>
                    <input
                      type="password"
                      placeholder="sk-... / AIza..."
                      value={formData.api_key}
                      onChange={(event) => setFormData({ ...formData, api_key: event.target.value })}
                    />
                  </label>
                  <label className="config-field">
                    <span>API Base URL <small>(opcional)</small></span>
                    <input
                      type="text"
                      placeholder="Ex: http://localhost:11434"
                      value={formData.api_base}
                      onChange={(event) => setFormData({ ...formData, api_base: event.target.value })}
                    />
                  </label>
                </div>
              </section>

              <section className="config-form-section">
                <div className="config-form-section-heading">
                  <strong>Resiliência e papel</strong>
                  <span>Ajustes de retry/backoff e papel agêntico do provider.</span>
                </div>
                <div className="config-form-grid config-form-grid--three">
                  <label className="config-field">
                    <span>Max retries</span>
                    <input
                      type="number"
                      value={formData.max_retries}
                      onChange={(event) => setFormData({ ...formData, max_retries: parseInt(event.target.value, 10) || 3 })}
                    />
                  </label>
                  <label className="config-field">
                    <span>Base backoff (s)</span>
                    <input
                      type="number"
                      step="0.5"
                      value={formData.base_backoff_seconds}
                      onChange={(event) => setFormData({ ...formData, base_backoff_seconds: parseFloat(event.target.value) || 1.0 })}
                    />
                  </label>
                  <label className="config-field">
                    <span>Tier do provider</span>
                    <select value={formData.tier} onChange={(event) => setFormData({ ...formData, tier: event.target.value })}>
                      <option value="any">Qualquer / fallback geral</option>
                      <option value="maestro">Maestro / orquestrador Pro</option>
                      <option value="worker">Worker / micro-skill Flash</option>
                    </select>
                  </label>
                </div>
                <label className="config-checkbox">
                  <input
                    type="checkbox"
                    checked={formData.enabled}
                    onChange={(event) => setFormData({ ...formData, enabled: event.target.checked })}
                  />
                  <span>
                    <strong>Habilitar no Router</strong>
                    <small>O provider participa da fila de roteamento quando esta opção está ativa.</small>
                  </span>
                </label>
              </section>

              {feedback?.type === 'error' && (
                <div className="config-form-error" role="alert">
                  <XCircle size={15} aria-hidden="true" /> {feedback.message}
                </div>
              )}

              <div className="config-dialog-actions">
                <button type="button" className="config-btn config-btn--secondary" onClick={requestCloseForm} disabled={pendingAction === 'save-provider'}>
                  Cancelar
                </button>
                <button type="submit" className="config-btn config-btn--primary" disabled={pendingAction === 'save-provider'}>
                  {pendingAction === 'save-provider' && <RefreshCw size={14} className="config-icon-spin" aria-hidden="true" />}
                  {pendingAction === 'save-provider' ? 'Salvando…' : editingId ? 'Salvar alterações' : 'Cadastrar provider'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
