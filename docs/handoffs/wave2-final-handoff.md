# Price Research effectiveness — active handoff

Updated: 2026-12-13. Canonical integration target: `main`.

## #205 — implementação em revisão

A branch `codex/issue-205-implementation` implementa fidelidade do objeto formal,
itens compartilhados com Benchmarking e refinamentos do painel referencial.
O aceite do usuário permanece pendente. Não houve integração ou deploy.
A avaliação semântica real do AGY permanece pendente. A tentativa local terminou
sem publicação. Não há `DATABASE_URL` configurada para o roteador nem serviço
disponível em `localhost:11434` para o Ollama padrão. Os testes com agente
simulado cobrem processamento e contratos.

## Exportação coletiva de documentos do Workspace — integração local

Os dois downloads coletivos usam jobs duráveis: candidatos canônicos analisados
(`analysis_lifecycle == "completed"`) ou seleção explícita. O worker separado
usa Huey/PostgreSQL e `zipstream-ng`, grava um ZIP com pasta por candidato e
registra omissões. O TTL padrão é de sete dias após a conclusão. O ZIP individual
preserva o fluxo existente. A configuração e o aceite do worker Railway DEV
continuam pendentes. Spec: [exportação coletiva](../architecture/workspace_document_export_worker_spec.md).

## Maestro — ponte AGY -> AG-UI -> Assistant UI

A implementação atual está em `codex/maestro-clean-history`. O objetivo é
delegar o ciclo genérico de conversa às bibliotecas: AGY executa e persiste a
conversa do agente, AG-UI transporta eventos e Assistant UI controla runtime,
composer, transcript live e fila local. O Maestro mantém somente responsabilidades
de produto e lacunas upstream comprovadas.

Foram removidos o runtime frontend antigo, parser/SSE e montagem manual paralela,
scheduler/readiness/leases próprios do chat, espelho de mensagens e transporte
backend destacando tasks. Cancelamento usa o lifecycle/lock do AGY; reasoning permanece interno e não é renderizado. A fila não enviada não precisa sobreviver a restart
e um processo que morre durante o turno pode perder apenas aquele turno.

Seams customizados que permanecem: auth/workspace e contexto de licitações,
RouterLLMBridge, vínculo persistente conversa do produto ->
conversa/save-dir AGY, tradução temporária de subagentes para
`SUBAGENT_*`, e a pequena extensão privada de config exigida pelas versões AGY/
ag-ui-antigravity instaladas. Nenhum deles deve virar segundo transcript, fila ou
state machine.

Na branch `codex/maestro-tools`, a [spec #193](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/193)
substitui o catálogo de domínio anterior. O runtime AG-UI não instala mais o
`StopHook` de síntese: a pergunta e seu progresso são registrados explicitamente
pelas ferramentas, inclusive quando há pesquisa de preços sem pergunta aberta.
Os schemas executáveis ficam em `backend/app/domain/maestro_tool_contracts.schemas.json`.
As metas de quantidade são aceitas como dados estruturados do usuário no turno,
validadas contra os alvos confirmados, e não alteradas pelas consultas. Pedidos
diretos de quantidade em texto, com alvos identificáveis pelo item, descrição ou
escopo explícito por item, também são reconhecidos na entrada do turno. Pedidos
ambíguos ou fora desse formato ficam para a interpretação do Maestro; a projeção
mantém a meta padrão na ausência de um valor estruturado. A expansão é
interpretada pelo Maestro no contexto do turno. Cabe ao Maestro decidir quando
chamar `pncp_expandir` e quando o HITL nativo é apropriado; a política
aprovada na #192 distingue instrução explícita, pedido de avaliação e proposta
material do Maestro, inclusive na delegação. A
ferramenta não acrescenta trava própria de autorização.
O contrato determinístico da ferramenta está na [ADR-004](../adr/ADR-004-buscar-pncp-side-effects.md).

Os ajustes pós-revisão da #193 foram implementados em `codex/maestro-tools`.
A [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md) e a
[spec de transformação](../architecture/price_basis_transformation_spec.md)
definem as regras aprovadas para esta etapa e prevalecem sobre os trechos
anteriores da #193 em conflito. A comparabilidade é qualitativa na escala ativa,
com uso explícito por alvo; o score percentual fica somente como alternativa
futura documentada. `precos_salvar` cria ou substitui integralmente a
observação de uma contratação a partir de documento versionado, mantendo o ID
na correção. Avaliações afetadas são substituídas explicitamente por alvo na
revisão vigente, sem reaproveitamento de transformações incompatíveis.
`precos_observacao_excluir_registro_indevido` exige referência exata e justificativa
para uma observação errada ou duplicada. A confirmação de uma mudança material
do referencial no editor compartilhado cria uma revisão sucessora. A participação
é decidida pelo usuário nesse editor. O Maestro recebe os alvos ativos da revisão
do turno e pode consultar revisões anteriores para recuperar evidências. A
emenda da ADR-007 define a relação entre essa confirmação e o HITL de pesquisa.
Conversões fundamentadas preservam o preço original, o convertido, fórmula,
operandos e justificativa, e seguem a elegibilidade da amostra, sem aceite
específico. O HITL nativo geral permanece. O histórico de PDFs emitidos (ID, data,
Workspace e download dos bytes originais) substitui ambos os congelamentos
de amostra de preços; o relatório de trabalho e a prévia usam os dados atuais.
A #192 é uma alteração posterior a esta implementação. A admissão específica de
achados de Benchmarking (#100), `aprendizado_propor` (#126) e ferramentas web
futuras seguem indisponíveis. O teste integrado pela rota AG-UI cobre criação, correção
com o mesmo ID, conversão fundamentada e exclusão de um preço. O teste de
relatório confirma que o histórico entrega os bytes originais após mudanças na
pesquisa. A migração foi validada localmente com dados históricos de teste.

A rodada seguinte removeu o catálogo legado de execução. O Maestro registra a
preço, comparabilidade e conversão aplicável em `precos_salvar`, em uma
transação. A operação de avaliação usa a referência do preço existente e altera
somente os julgamentos dos alvos informados. A operação de correção exige o
registro factual completo e as avaliações afetadas na revisão ativa.
O painel da prévia mostra referências aptas e pendentes antes
da emissão. Falhas de download de PDF usam o aviso do aplicativo e identificam
o Workspace de origem quando o usuário já mudou de espaço.

O eval focal com Nemotron 3.5 Super VL em 2026-12-12 exercitou a ferramenta
unificada pela rota AG-UI em dois turnos, com configuração DEV lida em modo
somente leitura e estado local descartável. O primeiro turno salvou preço anual,
comparabilidade e conversão mensal. O segundo reavaliou sem alterar o fato nem
seus identificadores. Os payloads aceitos são válidos no schema final. O resultado
é parcial, com três tentativas de salvamento por turno até corrigir referências,
escala e substituição. O harness bloqueou 14 tentativas de PNCP externo.
O modo de correção factual tem regressões determinísticas; o eval real
exercitou registro e reavaliação. O pacote foi capturado pelo CLI canônico.

Validação da ferramenta única em 2026-12-12, na branch local. Backend completo
com 1687 testes aprovados, 16 pulados e quatro falhas. Três falhas já eram
conhecidas (arquivo do adaptador antigo, import antigo do runtime e ordem de
eventos AGY). O quarto teste, de timeout do Router, passou na reexecução isolada.
Frontend com 417 testes aprovados e a falha conhecida de restauração da conversa.
Build aprovado. As três revisões independentes identificaram zero regressões
novas. Spec levantou dois comportamentos herdados por análise estática, ainda
pendentes de avaliação de escopo: uma correção pode trocar a contratação de
origem e repetição de uma substituição idêntica pode invalidar achados.
Padrões teve zero achados. Holística sugeriu mensagens de recuperação mais
específicas para referências inválidas, apoiada nos erros do eval real.

A #192 foi implementada no worktree de revisão. A [ADR-011](../adr/ADR-011-directory-focus-packet-context-assembly.md)
define a fotografia por turno raiz, as leituras canônicas e a continuidade no
AGY. Benchmarking usa os contratos existentes de perguntas, progresso e preço
documentado pertinente. A admissão especializada de achados continua em #100.
Na captura pela rota pública, foram conferidos troca de foco e revisão,
referências acima dos limites e continuidade após ferramenta ou HITL. O controle
ao vivo com o mesmo modelo mediu uma primeira requisição 57% menor. No controle
anterior, o aplicativo aceitou cinco fontes, ante duas, com ressalvas na revisão
documental. Em 2026-12-16, o usuário aprovou a rodada com Luna, que reuniu sete
referências, seis consideradas defensáveis na revisão independente. Os testes
focais adicionais verificaram resposta simples, expansão explícita e avaliada,
Benchmarking, registro documental e retomada de HITL. A suíte backend passou com
1.719 testes e 16 ignorados. Permanecem as ressalvas de comparabilidade, replay
da conversão e classificação da base de preço. O uso real de cache por provedor
e a implantação ainda não foram verificados.

Contrato atual: [ponte completa](../architecture/maestro_agui_full_bridge_contract.md)
e [migração da conversa](../architecture/maestro_assistant_ui_migration.md).

Compatibilidade local com `origin/main` (`19e332b`): hydration dedicado,
recuperação de conexão e wake durável de candidatos foram incorporados à branch
`codex/maestro-clean-history`. O runtime AG-UI é criado no primeiro uso, preservando
a inicialização leve da API. A validação desta composição é local; o deploy e os
ciclos reais de sono do PostgreSQL ainda seguem os limites registrados abaixo.
Validação focal: 236 testes distintos de backend aprovados em rodadas, 77 de
frontend, build e diff-check verdes; Alembic tem somente o head `f182c9d0e1f2`.

A conversa produtiva usa a interface aprovada e as primitives do assistant-ui. A issue
#191 unifica live/histórico em um RunActivity recolhido por turno, com ferramentas
e comentários públicos breves, resposta final fora e reasoning sempre oculto.
O prompt comum define quando comentar e evita narração rotineira. Welcome em
português, MarkdownText com hierarquia padrão, tooltips e dismiss externo da
lista de conversas fazem parte da mesma implementação.

O delta de 2026-12-04 usa duas linhas durante a execução, com tempo decorrido
e o último rótulo de ferramenta em gerúndio entre chamadas. Texto provisório
fica na expansão. A última fala pública vai para o transcript após conclusão
bem-sucedida. A #191 está encerrada. Após recarregar, o histórico ainda não
restaura ferramentas, duração ou estado terminal. A correção fica adiada até
haver suporte upstream no `ag-ui-antigravity`.

Consolidação de 2026-12-07: demonstração e variantes de protótipo retiradas.
O caminho legado `?maestro-ui=current` permanece temporariamente para recuperação.
O renderer genérico do registry e seus componentes de ferramentas e reasoning
foram retirados após verificar os consumidores. Anexos, arquivos, imagem, mídia,
TaskCard e RunActivity permanecem. Validação: 398 testes frontend, 2 cenários
Playwright da interface aprovada, build e lint; paridade HTTP/SSE validada nos 7 cenários do contrato atual: a ferramenta
client-side retoma a execução nativa, o resultado chega ao modelo e o transcript
público é recuperado. A restauração do card da ferramenta continua adiada até
suporte upstream.

Validação local de #191 inclui 393 testes frontend, 3 testes do prompt backend,
5 cenários de Configurações no navegador e o fluxo AG-UI com duas ferramentas,
CoT oculto, expansão durante streaming e recolhimento ao concluir. Build e lint
passam com avisos. A suíte composta HTTP/SSE foi alinhada à limitação de
histórico registrada acima, mantendo a verificação da entrega real do resultado
da ferramenta ao modelo. A suíte visual antiga ainda
tem casos que injetam no store/transporte removidos e precisa de migração própria.

## Railway DEV idle-resource remediation

- DEV was observed at about 667 MiB RSS, 51 threads, and roughly 28–34% CPU while
  hydration remained in `draining`.
- Background hydration is now workspace-scoped. Startup no longer drains historical
  workspaces, and candidate commits wake only their owning workspace.
- The global `LLMStatusBar` no longer polls `/api/llm/status` every 12 seconds; it
  refreshes on mount and user interaction.
- Heavy AGY/LLM/report/XLSX dependencies are lazy-loaded. A fresh local `main` import
  dropped from about 332 MiB to about 99 MiB and no longer imports Antigravity,
  LiteLLM, NumPy, OpenPyXL, or ReportLab.
- OpenBLAS/OMP/NumExpr worker counts are capped at one in the backend image.
- Focused validation: 65 scheduler/hydration/import tests, 167 affected backend
  functional tests, 18 frontend tests, frontend build, and focused frontend lint pass.
- DEV deployment verified on 2026-11-18. Backend deployment `60d6a599-f815-4409-9e41-051d108b8bf6`
  and frontend deployment `3090f767-78e2-42f6-8119-9cfd32435ae6` succeeded.
- Post-deploy backend idle measurement: about 111 MiB RSS/HWM, 2 threads, and 0.30% CPU
  over 10 seconds. `/health` is OK, hydration reports `idle_complete`, and no
  `/api/llm/status` requests were observed in the following five-minute HTTP-log window.

## Hydrator split and PostgreSQL sleep recovery

- API/hydrator split and PostgreSQL sleep-recovery implementation are complete locally.
  The split runtime was validated in DEV; the last recorded PostgreSQL sleep deployment is
  `1b174d3`. Subsequent recovery corrections have local regression coverage but no recorded
  deployment.
- Canonical references: `docs/architecture/backend_runtime_cost_and_hydration_split_spec.md`,
  `docs/architecture/minimal_hydrator_execution_plan.md`,
  `docs/architecture/postgres_sleep_transition_plan.md`, and
  `docs/research/postgres_sleep_validation.md`.
- Natural sleep/wake cycles, integrated failure cases, and a representative 24-hour cost
  window remain unverified. The combined $5 budget is not certified, and no heartbeat is
  configured.
- Parallel ZIP-worker and Maestro/assistant-ui changes are intentionally outside this front.
  Any new worker must be added to the DB-consumer inventory when integrated. Production
  remains immutable.

## Goal

Build an evaluator that remains independent from the app's live state while giving Codex
high-signal regression feedback for deterministic behavior and separate semantic feedback
for Maestro behavior. ChatGPT Web is a historical capability reference, not absolute gold.

## Accepted contract

- Canonical spec: `docs/architecture/price_research_evaluation_contract.md`.
- Immutable evaluation packets survive deletion/change of app Workspaces and database rows.
- The evaluator/oracle owns a small stable schema and does not use app ORM/services or the
  live DB as evaluation truth.
- Deterministic replay checks objective invariants only; it never decides semantic
  comparability or emits a general research-quality score.
- Maestro behavior changes require new focused agent evals; replay cannot measure a change
  in agent reasoning.
- Full live research is occasional end-to-end acceptance, not the normal inner loop.
- Semantic judging uses the fixed 12-question rubric in the canonical spec and allows
  `not_evaluable`; no criterion assumes knowledge of the unknown universe of sources.
  A technically justified, explicitly acknowledged deviation may remain acceptable; it
  must not be presented as user-authorized when it was not.
- Price Research defaults to 5 directly valid observations per target, but an explicit
  user-requested cardinality replaces that acquisition target for the affected turn. The
  minimum usable sample remains 3 and the target does not impose a rigid search cutoff.
- Initial durable storage is immutable versioned files, not a second database.

The earlier prototype note is retained as historical evidence at
`docs/research/2026-11-15-price-research-evaluation-harness.md` and is explicitly marked
superseded.

## Current implementation and next step

- The contract is implemented under `evals/price_research/` with no ORM/service dependency
  in the evaluator/oracle.
- The app exposes only two evaluation seams: a pure deterministic adapter and a read-only
  capture/export boundary. A captured packet remains usable after its Workspace is deleted;
  this is covered by integration tests.
- The old ORM-coupled scorer, aggregate deterministic quality score, live scorer, and old
  benchmark file have been removed.
- Developer entry point: `python -m evals.price_research.cli {validate,replay,semantic-case,capture}`.
- Preserve/import historical elevator/ChatGPT evidence only where the evidence actually
  supports a field; unsupported dimensions remain `not_evaluable`.
- Historical baselines are now frozen under
  `evals/price_research/cases/elevator-600kg-maintenance/`: ChatGPT Web capability
  reference plus Maestro runs from 2026-11-13 and 2026-11-15, each with a validated
  12-question semantic judgment. Current Workspace state was not used as historical truth.
- Before the next new Maestro research run used as evaluation evidence, capture its terminal
  state immediately as a durable packet. Full live research remains occasional acceptance.
- Integration validation: backend/evaluator regressions pass 203 tests with 5 skipped;
  the frontend runtime adapter passes 82 tests; frontend build and lint pass with
  existing warnings. Reorganized implementation has the same application/eval files
  as the previously validated branch; only integration documentation changes.
- The nine follow-up commits are consolidated into five logical commits after the
  existing #185–#188 implementation. Historical evaluation packets are retained.
- Last validated research baseline in Railway DEV used branch `dev`, commit `6d60da8`; the explicit sample-goal
  adjustment has local regression coverage but has not received another live acceptance.
- Production frontend/backend autodeploys were explicitly disabled with user permission
  before publishing `main`. Existing production deployments/data remain untouched.

Railway production remains immutable. OpenAI models remain prohibited inside Maestro.

## UX #172 / Research Referential #189 — 2026-11-16

#172 is closed after user acceptance of appearance, motion and Maestro UX, and a live DEV T10 mode-switch/reopen check in the existing cleaning Workspace. Mode switching is direct; it does not require initial capability confirmation. #189 tracks consultation/editing and successor revisions of the Research Referential separately. The confirmed Benchmarking object/initial question display from e31fd08 is reapplied selectively on current main, preserving later item-description behavior; no Home, runtime or evidence changes. The old ux-integration-172 remote branch was deleted after proving ancestry; issue-172-ux-finalization remains preserved.

## Issue #205 — estado em 2026-12-27

Worktree `.worktrees/issue-205-implementation`, branch `codex/issue-205-implementation`,
baseline original `3b6aab3b12ccbf4a279574628aaf7418ca4464e7`. Complemento 2 aplicado.
Probes e testes focados passaram; frontend completo 545/545, E2E 23/23, lint e build passaram.
A suíte backend controlada registrou 1.839 aprovados, 21 ignorados e 1 timeout AGY sob carga.
O teste passou isolado tanto no estado atual quanto na baseline 3b6aab3. Os quatro módulos
afetados passaram 157 testes focados. Frontend 545/545, E2E 23/23, lint e build passaram.
Pyright 1.1.414 existente no cache marcou 32 diagnósticos, sem alteração em relação à rodada
anterior. Standards e Spec não encontraram defeito material no código.
Commits backend 5f011ab2 e frontend c9fb7219 foram registrados localmente. A avaliação semântica real AGY segue pendente. Ollama llama3 está configurado, mas localhost:11434
não está acessível. Sem merge, push, deploy ou produção. Detalhes em
[verification.md](../evidence/issue-205/verification.md).
