import React, { lazy, Suspense, useMemo, useRef, useState } from 'react';
import { AssistantRuntimeProvider, useExternalStoreRuntime } from '@assistant-ui/react';
import { Bot, FileText, ListFilter } from 'lucide-react';
import { MaestroConversation } from './MaestroConversation';
import ChatComposer from './ChatComposer';
import { MaestroCheckpointDialog } from './MaestroCheckpointDialog';
import { useMaestroPrototypeVariant } from '../hooks/useMaestroUiPresentation';
import styles from './AgentChatWindow.module.css';
import './MaestroVisualPrototype.css';

const MaestroDefaultThread = lazy(() => import('./MaestroDefaultThread'));
// Visual-only fixtures: every procurement record and document is illustrative.
const text = (value) => ({ type: 'text', text: value });
const reasoning = (value) => ({ type: 'reasoning', text: value });
const tool = (id, name, args, result, extra = {}) => ({
  type: 'tool-call', toolCallId: id, toolName: name, args,
  argsText: JSON.stringify(args), result, ...extra,
});
const user = (id, value) => ({ id, role: 'user', content: [text(value)] });
const assistant = (id, content, outcome = 'completed', custom = {}) => ({
  id, role: 'assistant', content,
  status: outcome === 'running' ? { type: 'running' }
    : outcome === 'failed' ? { type: 'incomplete', reason: 'error' }
      : { type: 'complete', reason: 'stop' },
  metadata: { custom: { run_outcome: outcome, ...custom } },
});
const HISTORY = [
  user('hello', 'Olá!'),
  assistant('greeting', [text('Olá! Sou o Maestro. Posso ajudar a selecionar contratações comparáveis, conferir documentos e fundamentar sua pesquisa de preços de papel sulfite A4.')]),
  user('search', 'Consulte 10 candidatos compatíveis com o objeto desta pesquisa.'),
  assistant('search-result', [
    reasoning('Vou priorizar papel A4 branco de 75 g/m² e conferir a unidade de fornecimento antes de comparar os registros.'),
    tool('search-tool', 'listar_candidatos', { limite: 10, objeto: 'Papel A4 branco 75 g/m²' }, '10 registros ilustrativos consultados.'),
    tool('delegate', 'invoke_subagent', { tarefa: 'Triagem técnica e comercial' }, 'Duas verificações demonstrativas concluídas.', {
      messages: [
        assistant('technical', [
          tool('technical-tool', 'verificar_especificacao', { formato: 'A4', gramatura: 75 }, 'Formato e gramatura conferidos no exemplo.'),
          text('A especificação deve ser confirmada no documento de cada contratação.'),
        ], 'completed', { agui: { name: 'Analista técnico', description: 'Compatibilidade do objeto' } }),
        assistant('commercial', [
          tool('commercial-tool', 'verificar_unidade', { unidade: 'resma', folhas: 500 }, 'Unidade de comparação definida no exemplo.'),
          text('Normalizar os preços por resma de 500 folhas.'),
        ], 'completed', { agui: { name: 'Analista de preços', description: 'Unidades de fornecimento' } }),
      ],
    }),
    text('**Triagem demonstrativa de 10 candidatos concluída.** Para a próxima etapa, recomendo verificar a descrição completa do item, a unidade de fornecimento e a vigência de cada contratação. Nenhum registro real foi consultado nesta demonstração.'),
  ]),
  user('pdf', 'Leia o termo de referência e confira se a embalagem é de 500 folhas.'),
];
const PDF_ARGS = { documento: 'termo_referencia_exemplo.pdf', paginas: [4, 5] };
const PDF_REASONING = reasoning('Vou conferir a descrição do item e a unidade de fornecimento no trecho demonstrativo do termo de referência.');
const PDF_RESULT = { filename: 'Termo de referência · Exemplo', source_url: new URL('/maestro-prototype-document.html', window.location.origin).href,
  paginas: [4, 5], trecho: 'Exemplo ilustrativo: papel sulfite A4, branco, 75 g/m², embalagem com 500 folhas.' };
const SCENARIOS = {
  running: assistant('pdf-result', [
    PDF_REASONING,
    tool('pdf-tool', 'ler_documento', PDF_ARGS, undefined, { isPreliminary: true }),
  ], 'running'),
  completed: assistant('pdf-result', [
    PDF_REASONING,
    tool('pdf-tool', 'ler_documento', PDF_ARGS, PDF_RESULT),
    text('No documento **ilustrativo**, o item é descrito como papel sulfite A4, branco, 75 g/m², em resmas de 500 folhas. [termo_referencia_exemplo.pdf, p. 4]'),
    text('Essa referência é fictícia e serve apenas para demonstrar a leitura de PDF; não comprova uma contratação real.'),
  ]),
  failed: assistant('pdf-result', [
    PDF_REASONING,
    tool('pdf-tool', 'ler_documento', PDF_ARGS, 'Falha simulada: não foi possível extrair o texto do PDF.', { isError: true }),
    text('Não consegui ler o PDF nesta simulação. A embalagem de 500 folhas permanece **não confirmada**.'),
  ], 'failed'),
  cancelled: assistant('pdf-result', [
    tool('pdf-tool', 'ler_documento', PDF_ARGS, 'Leitura interrompida nesta demonstração.'),
  ], 'cancelled'),
  question: assistant('pdf-result', [
    text('Preciso confirmar o recorte da pesquisa antes de continuar.'),
  ], 'awaiting_input'),
};
const RECORDS = [
  ['01', 'Papel sulfite A4 · resma', 'Em análise'],
  ['02', 'Material de expediente', 'A conferir'],
  ['03', 'Papel branco 75 g/m²', 'Em análise'],
  ['04', 'Fornecimento de papel A4', 'A conferir'],
  ['05', 'Papel para impressão', 'A conferir'],
  ['06', 'Aquisição de material de consumo', 'Em análise'],
];
const LABELS = { running: 'Em execução', completed: 'Concluído', question: 'Pergunta', failed: 'Erro' };
const REFERENCE_HISTORY = [
  user('style-question', 'Can the chat match our brand?'),
  assistant('style-answer', [text('Yes. Switch the theme above: this reply, your message and the composer all change color, and no component was edited. Each theme is a few CSS variables, shown below the thread.')]),
];
const DEMO_CHECKPOINT = {
  checkpoint_id: 'visual-example',
  interrupts: [{ id: 'visual-question', metadata: { questions: [
    { question: 'Qual unidade devemos comparar?', options: [{ id: 'resma', text: 'Resma de 500 folhas' }, { id: 'caixa', text: 'Caixa fechada' }] },
    { question: 'Quais fontes devemos considerar?', is_multi_select: true, options: [{ id: 'atas', text: 'Atas' }, { id: 'contratos', text: 'Contratos' }] },
  ] } }],
};
const convertMessage = (message) => message;
const noSend = async () => {};
const searchDemoReferences = async (query) => RECORDS.filter(([, title]) =>
  title.toLocaleLowerCase('pt-BR').includes(query.toLocaleLowerCase('pt-BR'))
).map(([id, title]) => ({ id: Number(id), title }));

export default function MaestroVisualPrototype() {
  const variant = useMaestroPrototypeVariant() ?? 'C';
  const useDefaultThread = variant === 'C';
  const stock = useDefaultThread && new URLSearchParams(window.location.search).get('maestro-reference') === '1';
  const [scenario, setScenario] = useState('completed');
  const [sent, setSent] = useState([]);
  const [questionOpen, setQuestionOpen] = useState(false);
  const demoId = useRef(0);
  const messages = useMemo(() => stock ? REFERENCE_HISTORY : [...HISTORY, SCENARIOS[scenario], ...sent],
    [scenario, sent, stock]);
  const cancel = () => { setQuestionOpen(false); setScenario('cancelled'); };
  const submitDemo = async content => {
    const id = ++demoId.current;
    const message = typeof content === 'string' ? content : content.text;
    setSent(previous => [...previous, user(`demo-user-${id}`, message)]);
  };
  const runtime = useExternalStoreRuntime({
    messages, convertMessage, isRunning: !stock && scenario === 'running', onNew: noSend, onCancel: cancel,
  });

  return (
    <main className="maestro-demo">
      <header className="maestro-demo-top">
        <span>Inteligência de licitações</span>
        <span>Ambiente demonstrativo · dados ilustrativos</span>
      </header>
      <section className="maestro-demo-workspace" aria-label="Workspace demonstrativo">
        <div className="maestro-demo-breadcrumb">Pesquisas / Pesquisa de preços</div>
        <h1>Aquisição de papel sulfite A4, branco, 75 g/m²</h1>
        <p>Pesquisa de preços · Dados ilustrativos</p>
        <div className="maestro-demo-tabs"><strong>Licitações</strong><span>Atas</span><span>Relatório</span></div>
        <div className="maestro-demo-list-title"><ListFilter size={17} /> Candidatos à pesquisa <span>10 exemplos</span></div>
        <div className="maestro-demo-list">
          {RECORDS.map(([id, name, status]) => (
            <div className="maestro-demo-record" key={id}>
              <FileText size={19} /><div><strong>{name}</strong><small>Registro ilustrativo {id} · Sem vínculo com órgão real</small></div><span>{status}</span>
            </div>
          ))}
        </div>
      </section>
      <AssistantRuntimeProvider runtime={runtime}>
        <section className={styles.panel + ' maestro-panel maestro-demo-panel'}
          data-maestro-ui="assistant" data-maestro-prototype={variant} aria-label="Maestro">
          <header className="maestro-demo-panel-header">
            <div className="maestro-demo-brand"><Bot size={23} /><div><strong>Maestro</strong><small>Assistente de pesquisa de preços</small></div></div>
            <span className="maestro-demo-badge">{useDefaultThread ? 'Default · assistant-ui' : 'Maestro'}</span>
          </header>
          {useDefaultThread ? <>
            <MaestroCheckpointDialog key={scenario} isOpen={questionOpen && scenario === 'question'}
              checkpointData={DEMO_CHECKPOINT} onClose={() => setQuestionOpen(false)}
              onAction={async () => { setQuestionOpen(false); setScenario('completed'); }} />
            <Suspense fallback={<div role="status">Carregando protótipo…</div>}>
              <MaestroDefaultThread showPrototypeSwitcher isRunning={scenario === 'running'} awaitingInput={scenario === 'question'}
                onSend={submitDemo} onCancel={cancel} searchReferences={searchDemoReferences} stock={stock}
                status={scenario === 'question' && !questionOpen && (
                  <button type="button" className="maestro-kit-checkpoint" onClick={() => setQuestionOpen(true)}>
                    Responder pergunta do Maestro
                  </button>
                )} />
            </Suspense>
          </> : <>
            <MaestroConversation />
            <div className="maestro-demo-composer-note">Composer demonstrativo · envio sem inferência</div>
            <ChatComposer isRunning={scenario === 'running'} handleSendMessage={noSend} />
          </>}
          <footer className="maestro-demo-controls" aria-label="Estados do protótipo">
            <span>{stock ? 'Referência oficial' : `Protótipo ${variant}`}</span>
            {!stock && <div>{Object.entries(LABELS).filter(([key]) => useDefaultThread || key !== 'question').map(([key, label]) => (
              <button key={key} type="button" aria-pressed={scenario === key}
                data-state={key} onClick={() => { setScenario(key); setQuestionOpen(key === 'question'); }}>{label}</button>
            ))}</div>}
          </footer>
          {scenario === 'failed' && <div className="maestro-demo-error" role="alert">Falha simulada na leitura do documento.</div>}
        </section>
      </AssistantRuntimeProvider>
    </main>
  );
}
