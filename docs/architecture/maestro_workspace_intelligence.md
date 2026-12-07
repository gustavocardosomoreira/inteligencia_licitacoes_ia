# Maestro Workspace Intelligence and Research Flow

`date`: `2026-08-26`
`updated`: `2026-12-01`
`status`: `ACTIVE CANONICAL REFERENCE`

O catálogo e os contratos de ferramentas alinhados até 2026-12-07 estão consolidados
em [Contratos das ferramentas do Maestro](maestro_tool_contracts_spec.md).
Essa especificação rege as operações planejadas. Nomes antigos presentes nas seções
de implementação servem à rastreabilidade durante a migração.

This document defines how Maestro understands a workspace, collaborates with the user, selects candidate contratações, delegates document work, and produces auditable research. It complements the AGY runtime architecture: AGY owns the conversation and agent lifecycle, while application-owned research state remains durable outside chat history.

## 1. Core model

Maestro is the conversational orchestrator for one workspace. The application must give it enough structured awareness to act intelligently without injecting every item, file, extraction, and document into every turn.

The workspace has six distinct kinds of durable knowledge and research state:

1. **Workspace directory and statistics** — compact awareness of all discovered candidates.
2. **Research referential** — the confirmed, revisioned shared understanding of the research need and intent.
3. **Investigations and checkpoints** — durable lines of inquiry and compact continuation state, without owning evidence semantics.
4. **Candidate evidence and research ledger** — structured findings, citations, decisions, freshness, and cross-candidate progress.
5. **Learning proposals** — non-blocking suggestions that supported findings may deserve reuse, awaiting later curation.
6. **Experiential memory** — user-confirmed reusable patterns and organizational preferences, kept separate from case-specific decisions.

AGY conversation history, Investigation checkpoints, and safe turn activity are separate records. Full conversation history is preferred while valid; a checkpoint preserves enough semantic work state to continue when it is compacted or unavailable. Conversation compaction must not delete workspace research state, and UI activity must never be replayed as model context.

The user-visible conversation projection is also durable application state. A completed
assistant turn is persisted by the server using its `turn_id`; browser history snapshots
reconcile with that row instead of owning or deleting it. Closing an SSE/browser client
therefore must not discard the final assistant response when the server-side turn later
finishes successfully.

### 1.1 Knowledge capture, curation, and reuse

Maestro automatically captures useful evidence and conclusions without asking merely to avoid losing them. Candidate and cross-candidate **Research Findings** remain in the active capability's Research Ledger, carry source provenance and Referential Revision, and may be provisional, supported, contradicted, superseded, or stale. Pesquisa de Preços and Benchmarking own the semantics of their respective findings; changing `modo_operacao` neither converts nor reinterprets them.

A supported finding that may be reusable becomes a **Learning Proposal**. Proposals are Workspace-owned, non-blocking, and separate from model context trusted as Experiential Memory. The frontend may expose pending proposals as a persistent list, set of colored cards, or idea cloud independent of any one conversation. Maestro may also mention a proposal through an optional, dismissible conversational interaction, but research does not suspend for an answer.

Accepting a proposal creates an **Experiential Memory** entry and preserves a reference to the original finding. Promotion never moves, mutates, or deletes research history. Memory content may remain free text, but each entry retains minimal lifecycle, capability scope, provenance, confirmation, and supersession metadata. Memory is scoped to the current Workspace for now; organization-wide and cross-workspace learning remain deferred.

A **Research Decision Request** is different. It represents a material choice required to continue a live research path responsibly, such as expanding the pool, changing search terms, stopping below a usable sample, changing the procurement approach, or confirming a material Referential change. It uses a blocking HITL checkpoint, remains durable while pending, and is resolved or expires with that operational state rather than becoming a permanent learning card.

Model prompts and a future **Learning Curation Policy** may use explicit user guidance and recorded accept/edit/reject feedback to influence what Maestro considers useful enough to propose and how proposals are ranked. They do not establish evidence, silently promote memory, or revive the retired pre-triage pipeline. The exact prompting strategy and checkpoint timing are replaceable policy; the capture, provenance, scope, and promotion lifecycle are application-owned invariants. See ADR-007 and ADR-015.

## 2. Context assembly: directory plus detail on demand

### 2.1 Maestro-facing base context, tools, and hidden application state

Design approved in the 2026-12-01 alignment; this section specifies the target agent
contract. It does not claim that the current prompts, tool registry or schemas already
implement these decisions. Existing implementation names used elsewhere remain traceability
references until migration, not additional model-facing tools.

The application must distinguish three surfaces that serve different purposes:

1. **Maestro base context** — compact, task-oriented awareness supplied without a tool call;
2. **tools** — explicit operations Maestro may invoke when it needs data or wants to perform an action;
3. **internal application state** — persistence/orchestration mechanics that remain outside the model's working vocabulary.

The base context uses stable task language rather than mirroring database or architecture names.
Internal `Investigation` records are therefore presented to Maestro as **Perguntas em investigação**.
Likewise, internal capability/revision fields are expressed as concepts such as **Modo: Benchmarking**,
**Modo: Pesquisa de Preços** and **Base de referência: vigente** rather than exposing fields such as
`primary_capability`, `investigation_id` or `referential_revision`.

The normal base-context envelope contains:

- current mode/capability in user-facing language;
- the research object;
- a compact description of the object's structure and total confirmed item/scope count;
- the optional initial objective/question supplied at entry;
- a compact index of all open questions, with a stable short reference, question text and state;
- reference-basis status, normally only whether the current basis is vigente or historical;
- a compact index of user-supplied reference documents when the collection is small;
- a compact capability-specific research summary when useful;
- an explicit current focus only when the user, UI or Maestro has established a real focus for that turn.

The open-question index provides **awareness, not work assignment**. A question appearing in the
base context does not instruct Maestro to advance it. The current conversation and user message
decide whether zero, one or several open questions are relevant to the turn.

The base context does **not** eagerly include search terms, intake `lacunas`/"Pontos para conferir",
full reference-source contents, large complete item collections, price observations, assessments, tool
receipts, checkpoints or internal lifecycle metadata. Those enter only when relevant to the current
focus or are retrieved through an appropriate read operation.

Items/scopes belong to the shared research need, not to Price Research. When the complete confirmed
item set is small enough to fit compactly, it may be included in the base context in full. Otherwise
the base context carries structure/count plus any real current focus, and Maestro uses a shared,
task-oriented `itens_referencia_listar` operation to inspect or page the confirmed items. Price Research then
adds its own target/progress/comparability state on top of that shared scope; Benchmarking may use the
same items without invoking a price-specific operation.

Internal identifiers such as Workspace IDs, Referential Revision IDs, Investigation IDs, trajectory
IDs, checkpoint IDs and persistence enums are hidden from Maestro by default. The runtime supplies
technical scope/version information to operations that require it. Entities Maestro must actually
choose between may receive stable short references such as a question, candidate or item reference;
the model does not need the backing database key.

The exposed tool catalog follows the same principle. Tool names and descriptions should be
task-oriented, internally consistent and preferably Portuguese. A model-facing tool should describe
the action Maestro intends to perform, not teach the model the persistence ontology. Shared operations
remain available across capabilities. Capability-specific operations may be selected by relevance to
the current turn rather than being rigidly hidden by the persisted mode. If runtime-level dynamic tool
selection would materially complicate or weaken cross-capability work, a small complete catalog with
clear capability-specific names is preferable to a hard mode-based tool firewall. Backend/module names
may remain different while implementation is migrated.

This separation is an agent-contract rule, not a UI naming decision. UI labels may evolve independently
provided they preserve the same domain semantics.

#### Vocabulário de trabalho e catálogo em alinhamento — 2026-12-01

O vocabulário apresentado ao Maestro deve usar termos naturais ao trabalho de pesquisa
em licitações. A preferência do usuário é por ações como listar, ler e ver detalhes,
evitando conceitos de infraestrutura quando o agente não precisa deles. A tradução dos
nomes internos não altera os vínculos de evidência, versão ou capacidade.

| Nome exposto | Decisão e finalidade |
| --- | --- |
| `contratacoes_listar` | Aceito em substituição a `contratacoes_consultar`. Lista, filtra e pagina as contratações incorporadas, com total da população filtrada; também atende pedidos de contagem. |
| `contratacao_detalhes` | Aceito em substituição a `contratacao_obter`. Apresenta os detalhes de uma contratação identificada, incluindo itens e índice documental limitado. |
| `documentos_listar` | Aceito em Q17 para localizar/paginar documentos das contratações e documentos de referência fornecidos na Início, incluindo anexos e membros de arquivos compactados. Retorna referências e metadados, sem ler o conteúdo. |
| `documento_ler` | Aceito em substituição a `fonte_ler`, acompanhando a família `documentos_listar`. Lê conteúdo documental limitado e preserva referências aos trechos e à versão. |
| `itens_referencia_listar` | Aceito em Q16 em substituição a `escopo_consultar`. Lista/filtra/pagina os itens confirmados da necessidade; disponível em ambos os modos. |
| `web_pesquisar`, `web_ler` | Preferência aceita por `web` em vez de `internet` na futura família de acesso à Web. Backend ainda não implementado; não expor como ferramentas executáveis. |

`contratacoes_listar` precisa explicar na descrição que a busca e os totais dizem
respeito ao acervo incorporado no espaço de trabalho. O nome não autoriza uma busca
externa implícita no PNCP nem uma seleção de semelhantes feita pelo backend.

No contexto-base, apresentar um índice compacto dos documentos de referência fornecidos
pelo usuário quando a coleção for pequena. No contexto de foco, apresentar o índice
limitado dos documentos da contratação em foco. Cada entrada identifica referência,
nome/tipo e origem; a presença no índice não significa que o conteúdo foi lido.
Quando a coleção for limitada, informar a cobertura e como consultar o restante.

O índice recebido pode bastar para a próxima leitura. Nessa situação, o Maestro chama
`documento_ler` com a referência já disponível, sem repetir a listagem. `documentos_listar`
serve para descobrir documentos ainda não apresentados, filtrar/paginar coleções grandes
ou consultar documentos de outra contratação. O contexto e a ferramenta projetam as
mesmas identidades documentais; não existem dois cadastros de documentos nem uma
sequência obrigatória de listar antes de ler.

Na apresentação, distinguir documentos da contratação e documentos de referência da
necessidade. Texto fornecido pelo usuário também pode ser uma referência documental:
identificar sua origem como texto fornecido, sem inventar um arquivo PDF. A leitura
permanece limitada e auditável, conforme ADR-005. O índice documental não precisa ser
acoplado à consulta dos itens: são decisões de acesso distintas.

O nome `referencial_consultar` foi retirado do catálogo proposto. Isso preserva a
consulta aos dados: objeto e objetivo ficam no contexto, itens usam a operação
compartilhada, documentos usam listagem/leitura, e os detalhes da pesquisa de preços
usam `precos_consultar`. Termos de busca e pontos para conferir continuam recuperáveis
quando necessários; a forma exata de recuperá-los ainda deve ser fechada no schema,
sem pressupor que o modelo adivinhe informação omitida.

#### Outras decisões aprovadas no alinhamento

- Progresso, decisão de 2026-12-06: adotar `progresso_consultar` e `progresso_registrar`
  para anotação livre, pendências, cobertura e achados da pesquisa, com campos próprios
  e referências à pergunta, aos alvos e à população pertinentes. Essas operações
  substituem as propostas `pergunta_cobertura_consultar`, `pergunta_cobertura_registrar`
  e `pesquisa_resultado_registrar`. A referência estável da população preserva a
  cobertura reprodutível. O contrato declara sua eventual materialização técnica.
  Consultar progresso não inicia uma pergunta.
- Análise da contratação, decisão de 2026-12-06: retirar `contratacao_analise_registrar`
  do catálogo planejado. Análises históricas continuam consultáveis nos detalhes.
  Novos fatos de preço e avaliações usam seus registros específicos, enquanto
  conclusões e anotações da pesquisa usam progresso com referência à contratação.
- Integridade do progresso: referências a preços e avaliações evitam retranscrever
  esses dados. Contagens de preços válidos e estatísticas são calculadas sobre os
  registros canônicos. Achados permanecem sujeitos às validações de evidência de
  cada capacidade. Benchmarking mantém a dependência do contrato da #100.
- Artefatos AGY: o reaproveitamento para apresentação de planos e anotações permanece
  em avaliação. A captura local contém instruções sobre artefatos, mas a allowlist
  atual não habilita criar/editar arquivos. Recuperação entre conversas e integração
  com a apresentação do app precisam ser verificadas antes de escolher esse suporte.
- Abertura de pergunta: consultar, ler e responder em chat não exige criar uma pergunta
  durável. A criação é explícita quando há valor em acompanhamento/retomada, por pedido
  do usuário ou decisão visível do Maestro. Histórico, cache documental e registros de
  evidência continuam sujeitos aos seus próprios contratos de persistência.
- Pesquisa de Preços: fornecer resumo compacto dos alvos/progresso/limitações e a escala
  de comparabilidade ativa; a escala padrão é Muito alta / Alta / Média / Baixa / Incerta.
  Outra escala fundamentada pode ser adotada e mantida consistente no contexto. Conservar
  o método histórico de score nos documentos; a escala qualitativa é a direção de produto
  aprovada, ainda sem migração de implementação neste alinhamento.
- Modo: perguntas pontuais de outra capacidade não alteram o modo persistido. Mudança
  durável de modo depende da orientação do usuário; uma pergunta sobre preços não cria
  automaticamente uma Pesquisa de Preços formal.

#### Protótipo de apresentação ao Maestro — ilustrativo, não dados de um Workspace real

```text
AMBIENTE DE TRABALHO
Você pesquisa contratações reunidas neste espaço de trabalho e os documentos de
referência fornecidos pelo usuário. A mensagem atual orienta o trabalho.

Modo padrão: Pesquisa de Preços
Objeto da contratação: manutenção preventiva e corretiva de elevadores.
Objetivo inicial: comparar condições de manutenção e preços praticados.
Necessidade confirmada: vigente.
Itens de referência: 18. Consulte a lista quando precisar das especificações.

PERGUNTAS EM INVESTIGAÇÃO
P1 — Como os contratos tratam o fornecimento de peças? — Aberta.
P2 — Quais prazos de atendimento emergencial aparecem? — Aberta.
As perguntas indicam trabalho existente. Avance aquelas que a conversa solicitar;
estar aberta não é uma ordem para continuar nem um bloqueio a outros assuntos.

PESQUISA DE PREÇOS
18 alvos: 7 concluídos, 3 com limitação, 8 pendentes.
Comparabilidade: Muito alta / Alta / Média / Baixa / Incerta.
Foco deste turno: nenhum item ou contratação indicado.

ACESSO AOS DADOS
contratacoes_listar: localizar, filtrar e contar contratações já incorporadas.
contratacao_detalhes: consultar uma contratação identificada.
itens_referencia_listar: consultar os itens da necessidade confirmada.
documentos_listar: localizar documentos da necessidade ou de uma contratação.
documento_ler: ler um documento identificado, por trechos verificáveis.
precos_consultar: consultar registros e progresso da pesquisa de preços.
```

Este protótipo testa vocabulário de processo, não um novo modelo de armazenamento.
Os nomes `itens_referencia_listar` e `documentos_listar` foram aprovados em Q16–Q17;
campos ilustrativos só entram quando existem no fluxo real. O schema e a implementação
das operações permanecem trabalho posterior.

Every Maestro turn receives a compact **Workspace Directory** containing the same decision-useful card-level information the user can see: candidate identifier, PNCP identity, object summary, organization, modality, dates, estimated and homologated values when present, triage signals, user disposition, analysis lifecycle, evidence counts, file counts and sizes, and freshness markers. Candidates have stable identifiers that can be referenced with `@`.

The directory is not an empty index. It gives Maestro broad situational awareness and enough information to choose where to look next. Full item lists, file contents, raw extraction payloads, and document text are not included for all candidates.

The directory is the current deduplicated population, not the historical scope of
every answer. Cross-candidate syntheses reference an immutable Candidate Population
Snapshot so later query/pagination growth cannot silently enlarge their claimed
coverage. Expanding discovery for the same confirmed need preserves the Research
Referential, evaluates new candidates incrementally, and changes only an explicitly
attributed Investigation; unrelated historical Investigations keep their prior scope.

A **Candidate Dossier** is the canonical focused record for one candidate. It assembles useful PNCP facts, complete item data, unified contratação/ata/contrato file awareness, archive manifests, cached extractions, research state, freshness, and relevant workspace knowledge behind one interface. Every caller that needs focused candidate detail, including `obter_detalhes_candidato` and context assembly, consumes this dossier rather than fetching and merging a parallel representation.

A **Focus Packet** is a bounded, decision-useful projection of the Candidate Dossier assembled when the user references a candidate, the UI selects or prioritizes one, or Maestro autonomously chooses one. It contains:

- complete useful candidate metadata;
- item lists and cached structured extractions;
- file manifest and archive-member manifest;
- prior analyses, evidence, user decisions, and freshness;
- the active research-referential revision;
- relevant confirmed Workspace memory and supported cross-candidate findings.

Pending Learning Proposals are supplied through a separate Workspace curation projection rather than being silently injected as trusted Focus Packet memory.

The `obter_detalhes_candidato` tool is another projection of the same Candidate Dossier. Its tool-oriented shape may differ from the Focus Packet, but its facts, freshness, file identities, archive state, and partial-failure semantics must agree.

Document work is routed adaptively. A bounded question may use focused retrieval; broad, multi-file, or context-risking work uses a child trajectory or another compatible bounded strategy. The parent Maestro receives compact proposed findings and source locators, not an eager replay of raw document text.

### Capacity evidence

A simulation over the local 200-candidate workspace measured approximately:

| Representation | Approximate tokens |
| --- | ---: |
| Complete card-level directory | 36,561 |
| Directory plus first 3 compact items per candidate | 66,240 |
| Directory plus first 10 compact items per candidate | 109,603 |
| Raw full ORM-shaped candidate JSON | 1,150,598 |
| Sequential full cached items across all candidates | 890,645 |

Even with a one-million-token model, raw eager hydration consumes most of the window before conversation, tool results, research synthesis, or compaction overhead. The directory-plus-focus strategy therefore remains the default for Flash-class and larger models.

## 3. Research referential lifecycle

The **Research Referential** is workspace-owned. A conversation may propose changes, but deleting a conversation must not delete the referential or research results.

Inputs may be:

- free-text description;
- a Termo de Referência;
- a full planning-document set;
- combinations of those sources and later user clarification.

Maestro synthesizes the sources into normalized requirements, item structure, units, quantities, constraints, acceptable equivalences, investigation concerns, unresolved questions, operational mode, and price-research objective where applicable. It then asks the user to confirm the initial version.

The lifecycle is:

```text
draft -> confirmed/active -> superseded
```

Each confirmed version is immutable. Maestro may accumulate hypotheses while working, but a material change to the authoritative referential is presented as a concise diff and confirmed by the user. Minor clarifications that do not change candidate eligibility or evidence interpretation may be recorded without interruption.

Every triage result, comparison, deep analysis, price observation, benchmark finding, and report records the referential revision and relevant source-file hashes. A new revision marks affected results stale; it does not erase them. Reanalysis creates a new revision and preserves the prior result.

### 3.1 Research capability activation and transitions

A Workspace is the durable container for the research, not a permanent Price Research or Benchmarking type. `modo_operacao` selects the research capability active for the next run and may change over the Workspace lifetime. A pure Price Research workspace may never activate Benchmarking; a pure Benchmarking workspace may never activate Price Research; both remain first-class cases.

The active capability is a **default operational orientation**, not an authorization boundary. A
Benchmarking-style question may be answered while the Workspace default is Price Research, and one
turn may legitimately use operations from both capabilities when the user's request requires it.
Durable capability-specific evidence still enters only through its owning capability's admission rules.

Switching capability preserves shared Workspace state: the confirmed Research Referential and revisions, candidate directory, source documents, PNCP hydration, provenance, memory, and user dispositions. Capability-specific outputs remain owned by their capability. Benchmark findings are not converted into Price Observations, and Price Research samples/reports do not become benchmark coverage.

Changing capability alone does not create a new Referential Revision. If the user materially changes the research need while switching capability, the normal Referential lifecycle applies and a successor revision is confirmed. Switching back to a previously used capability resumes its preserved outputs when still current; outputs tied to superseded revisions remain historical/stale rather than being overwritten.

## 4. Candidate states and scheduling

The system must not overload one flag with several meanings. It keeps these dimensions separate:

1. **Quick viability** — deterministic, advisory metadata signal; never a terminal filter.
2. **Semantic assessment** — optional, revisioned recall-first research assessment and rationale; never a mandatory light-LLM pre-triage stage.
3. **User disposition** — neutral, prioritized, or reversibly excluded, with reason and timestamp.
4. **Analysis lifecycle** — not started, queued, running, awaiting input, completed, failed, cancelled, or stale.
5. **Evidence/report eligibility** — determined from evidence and the active referential, not from a UI flag.

Explicit revisioned machine assessment may advise focus and never becomes an irreversible gate. The retired automatic SLM pipeline, batch evaluation and legacy blended scores are not authoritative scheduling inputs (ADR-014). Quick viability remains advisory. A user exclusion remains visible, is omitted from the automatic queue and default report sample, and can be explicitly reintroduced. User decisions never erase machine assessment; conflicts remain explainable.

Scheduling priority is:

```text
explicit current intent > user priority > explicit current research assessment (when available) > natural PNCP rank
```

When work is already running, Maestro finishes the current safe candidate step before moving a newly prioritized candidate to the front. Selecting the already-running candidate joins or focuses that run. Reanalysis creates a revision rather than overwriting the completed result.

The application distinguishes the complete directory, transient focus queue, user research cohort, eligible evidence set, and frozen report sample. A report records its exact sample so later discoveries or referential revisions cannot silently change it.

CATMAT/CATSER is available through **Catalog-Assisted Discovery**, a positive-only item-level lane shared by Pesquisa de Preços and Benchmarking. Catalog matches may add or prioritize candidates for research assessment; missing, generic, conflicting, or different codes never exclude a candidate, and equal codes never establish comparability. An exact-code UI lens is reversible and does not narrow Maestro's authoritative directory awareness. See [catalog_assisted_discovery.md](./catalog_assisted_discovery.md) and ADR-013.

## 5. UI and agent interaction

### 5.1 Investigations and adaptive execution

An **Investigation** is a durable line of inquiry centered on a question or subproblem. It may focus one candidate, span several candidates, or pursue a cross-cutting concern. It records progress, open hypotheses, gaps, trajectory references and links to durable outcomes, but it does not replace a capability's Research Ledger.

**Deep analysis** is a user-facing candidate-investigation intent, not a fixed processing tier. Maestro chooses the minimum sufficient strategy: bounded document retrieval, continuation of an existing child conversation, a new candidate-focused trajectory, or controlled cross-candidate work. The user may initiate it with a question through chat, an explicit `@candidate-id`, or a card action; Maestro may initiate it autonomously while pursuing the confirmed research objective.

Resuming the same child is preferred while its context remains valid. A successor or second trajectory may examine the same candidate when an independent perspective, different expertise, stale/polluted context, or bounded parallelism justifies it. Only Maestro owns child topology initially; a child may ask Maestro for another trajectory but does not recursively create one.

When full history should not or cannot be carried forward, an **Investigation checkpoint** preserves mission, progress, decisions, constraints, attempted paths, open questions, important sources, and next steps. A **Research artifact** projects the question, scope, admitted findings, evidence, limitations, and open questions for human and LLM use. Neither checkpoint nor artifact becomes a parallel evidence store. See [`deep_analysis_investigation.md`](deep_analysis_investigation.md) and ADR-006.

### 5.2 Workspace-first shell and active turns

Agentic actions in the UI are visible Maestro turns. A button such as **Deep analysis** requires a question and sends the same user-visible instruction as chat plus a structured intent envelope containing workspace, intent, target candidates, idempotency key, and ephemeral client context.

Chat and buttons that express the same intent share one auditable run record and deduplicate retries. UI selection, filtering, and direct actions may supply ephemeral context to the next turn, but an explicit `@candidate-id` reference is durable and authoritative.

Deterministic UI actions do not call Maestro: open/close a drawer, filter, sort, scroll, resize, follow a link, download a known artifact, edit a form field, or change a simple user disposition.

The PNCP-like candidate browser remains the default surface when a Workspace is opened or reopened. Maestro may visibly filter it, highlight a candidate, scroll a card into view, or open a related projection. These effects are reversible presentation state and never alter candidate disposition, evidence eligibility, canonical discovery order, or persisted domain truth.

Chat remains the single logical dialogue and control thread but need not always occupy the largest region. Candidate detail, documents, maps, evidence, reports, and research artifacts may become focal while chat is docked or expanded. Mobile presents one principal surface at a time with persistent progress and explicit return paths. Exact layout and labels remain subject to prototype; see ADR-016.

During an active turn, the UI distinguishes user messages, safe live activity, and the final assistant response. Safe activity may show progress summaries, tool status, child attribution, evidence counts, requests, and errors. It must not expose raw tool arguments/results, provider payloads, secrets, signatures, or hidden chain-of-thought.

Live SSE carries `activity: serialize_activity(row)`, the same public envelope as GET `/workspace/{id}/activity`, including application row ID, persisted sequence, type, status, safe summary and trajectory attribution. The browser validates/adapts that envelope into Assistant UI parts without deriving those fields from event names. Historical database rows also pass through the current serializer; they require no legacy wire-format mapper. The outer SSE `turn_id` addresses the root stream, while `activity.turn_id` may identify a child. The event payload remains alongside activity for response text/deltas and HITL questions/options. Opt-in provider reasoning is live only, outside the durable safe summary; `execution_readiness` remains a control event without activity.

The composer remains available while work runs. New messages are addressed to Maestro and may steer the current work immediately or wait in order for the next safe boundary. Opening a child shows a related read-only activity/conversation panel with clear parent navigation and real lifecycle state; the main composer still directs Maestro.

### 5.3 User attention and decisions

The UI keeps two kinds of user attention separate:

- **Learning curation** is non-blocking. A Workspace-level projection lists pending Learning Proposals and lets the user accept, edit before acceptance, reject, or defer them, with optional feedback that a future curation policy may use. A conversational card is optional and dismissible; unanswered proposals do not suspend research.
- **Research control** is blocking when Maestro cannot responsibly choose the next path. A Research Decision Request is tied to the current run and its evidence state, appears as HITL in the conversation, and does not remain as an unresolved knowledge card after it is answered or expires.

## 6. File and archive awareness

The Candidate Dossier file manifest includes, when available:

- name, type, source, original size, compressed size, expanded size, page count, hash, and cache state;
- archive members with their paths, sizes, detected types, page counts, and hashes;
- nested-archive and extraction status.

Archive inspection is lazy on candidate focus, not eager across the directory. Focusing a candidate automatically downloads its remote ZIP, RAR, and 7z files into the bounded cache and indexes their directory metadata; it does not read or extract ordinary document contents. The initial operational safeguards are configurable limits of 200 MiB compressed per archive and 500 MiB downloaded across one candidate focus. Downloads stream to disk and stop when a limit is crossed.

The complete persisted archive manifest is distinct from the bounded projection supplied to the model. Manifest indexing initially records at most 10,000 members or 5 MiB of manifest metadata, whichever is reached first, while retaining total counts and truncation state. The Focus Packet and `obter_detalhes_candidato` expose at most 100 archive-member records across the candidate, subject to an additional serialized-context budget. They also expose total, included, and omitted counts; directory and type summaries; archive status; and the most decision-relevant members. A focused manifest query can page and filter the persisted index without requiring `ler_documento`.

Manifest indexing reads archive directory metadata. Hashes, page counts, and document content are added only when already cached or when a selected member is explicitly read. Member extraction and document reading remain separate focused operations. Archive handling enforces bounded nesting, member-count and byte quotas, temporary-directory containment, and rejection of traversal paths, symlinks, device files, and encrypted archives unless a later policy explicitly supports them.

## 7. Price-research evidence protocol

### 7.1 Evidence identity and validity

A **Price Observation** is an item- or lot-level factual price tied to a distinct source, candidate contratação, document or authoritative PNCP field, item description, unit, quantity, date, price basis, citation, and verification state. Every grounded observation found is persisted, regardless of its current similarity score or report eligibility.

Comparability is a separate **Comparability Assessment** between an observation and one confirmed **Reference Target** inside a specific Research Referential revision. This separation allows the same immutable observation to be reassessed for different confirmed targets or after the referential evolves without re-extraction or loss of prior interpretation.

One candidate does not automatically equal one price observation. An observation is directly valid for a referential when:

- its source evidence is explicit and verifiable;
- it is sufficiently comparable under the structured item-by-item analysis;
- its score is at least the configured threshold, currently 80%;
- its unit and price basis are understood;
- it is eligible under the active workspace policy.

The comparison persists a structured rationale and dimension scores. It does not depend on exposing private model chain-of-thought.

Report visibility and statistical inclusion are also separate:

- observations assessed at 80% or above form the directly comparable primary sample;
- observations assessed from 50% through 79% remain in the final report as partial but useful evidence, with score and unresolved mismatches, while staying outside primary statistics by default;
- observations below 50% remain durably available in workspace intelligence and audit history, but are omitted from the normal final report unless requested;
- explicit user promotion of a partial observation records the actor, rationale, referential revision, and statistical effect.

The persistence rule is broader than output eligibility: all grounded reusable findings are retained, while speculative prose, repeated logs, raw tool payloads, and hidden reasoning are not treated as domain intelligence.

### 7.2 Collection target and minimum sample

- **Default collection target:** 5 directly valid observations from distinct sources for each Reference Target.
- **Minimum usable sample:** 3 directly valid observations for each Reference Target.
- **Explicit user target:** when the user requests a different number of references, that number replaces the default collection target for the affected target during the turn. It guides progress and closure but does not prescribe query count, tool order, or a search cutoff.
- Five is the default acquisition target and provides room for later justified exclusions; reaching the active target does not technically block additional search requested or chosen for a material reason.
- With three or four, Maestro may proceed with an explicit limitation.
- Below three, Maestro continues bounded search expansion and eventually requests direction if reasonable routes are exhausted.
- The user may always request additional searching after Maestro stops.

Meeting the collection target or minimum usable sample for one Reference Target does not complete another target in the same Referential Revision.

These are research-workflow rules, not a claim that a universal legal quorum exists for every case.

### 7.3 Price basis policy

The organizational default is to prefer **homologated prices**. Maestro extends the search for directly comparable homologated evidence before supplementing with officially published estimated prices.

Before Maestro can search published estimated prices, the application requires a persisted receipt proving that at least one bounded homologated expansion actually ran for that Reference Target and Referential Revision. After that invariant is satisfied, Maestro owns the strategy decision to keep searching homologated sources, reformulate the query, try another route, or explicitly request the estimated route. The backend never promotes a bounded result into a claim that the homologated market is globally exhausted.

Homologated and estimated observations remain distinguishable. An estimated observation enters the live statistical population only after an estimated route was explicitly executed for that target/revision. Statistics expose the separate counts and distributions, and any consolidated result discloses the composition and supplementation methodology. “Estimated” means an estimated value published by the source, never a value invented by the model.

Homologation records and documents may be primary price evidence and must not be categorically discarded as bureaucratic noise.

### 7.4 Directional research objective

Conversational planning may establish a neutral/central, upper-oriented, lower-oriented, bounded-range, or exploratory price-research objective. This objective may affect search priority, sample-selection methodology, and the statistic emphasized. It never changes evidence validity or silently hides contrary valid evidence.

When the user is exploring whether a defensible estimate falls below an external threshold, Maestro produces the evidence-grounded estimate independently, shows sensitivity and alternatives, preserves contrary evidence, and warns when the desired result would require questionable exclusions or assumptions. External thresholds are versioned inputs, not hard-coded conclusions.

### 7.5 Price-basis transformations

The relation between an admitted observation and the confirmed Reference Target is revisioned independently from the comparability score and uses the explicit states `same_basis`, `derived_from_global`, `converted_basis`, and `unclear`.

When a deterministic transformation is needed, the original Price Observation remains immutable and the transformation records its formula, operands, units, assumptions, evidence references, provenance, and resulting value. `derived_from_global` may establish an auditable item value from a documented source total when the source supplies the necessary operands. `converted_basis` represents a commercial or unit-basis conversion and requires explicit acceptance before it may enter primary statistics. `unclear` preserves the unresolved relationship instead of forcing a conversion.

The normative transformation contract is ADR-012 and [`price_basis_transformation_spec.md`](./price_basis_transformation_spec.md).

## 8. Benchmark planning

Benchmarking is one conversational workflow, not separate UI modes. Through planning, Maestro determines whether the referential calls for comprehensive coverage or greater depth on selected concerns. The user may begin with a concern such as whether technical-qualification requirements are unusually strict; this is stored as an investigation concern or hypothesis, not as a conclusion.

Benchmark evidence is evaluated per relevant dimension as supported, contradicted, insufficient, or not applicable. Evidence strength is separate from concern importance. Benchmark completion depends on adequate multidimensional coverage of the confirmed referential and must not inherit the price-research sample rule merely because price is one possible dimension.

## 9. Completion and invariants

An analysis is complete only when its structured findings, citations, referential revision, source hashes, and outcome are durably persisted. A final text message alone is not completion.

The following invariants apply:

- Maestro can see the compact full workspace and can autonomously focus candidates.
- Raw files and large item payloads remain external until needed.
- Conversation deletion never deletes workspace research state.
- Activity is observable but never becomes model replay context.
- Investigation coordination never becomes a universal capability evidence model.
- Deep analysis chooses depth adaptively and does not imply one permanent child per candidate.
- The candidate browser remains the default Workspace entry point; Maestro view commands remain reversible presentation state.
- Users can steer an active turn through Maestro while child activity remains inspectable and read-only.
- User disposition, machine triage, analysis lifecycle, and report eligibility remain separate.
- Evidence provenance is never overwritten by a derived value or directional objective.
- Reports are reproducible from a frozen sample and versioned referential.
- Useful research findings are captured before any decision about reuse.
- Learning Proposals never behave as confirmed memory or blocking research decisions.
- Memory promotion preserves the source finding and cannot change the Research Referential implicitly.
- Capability-specific findings and memory remain correctly scoped when the active capability changes.

## 10. Known implementation gaps

The AGY/runtime, Workspace Core, revisioned Referential, candidate-decision, source-acquisition, Price Observation, and canonical Candidate Dossier foundations have been implemented incrementally. Candidate Dossier and its bounded projections are documented in [`candidate_dossier_spec.md`](candidate_dossier_spec.md) and were delivered by [#127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127) / PR #140. Adaptive Investigations, resumable child trajectories, checkpoints, active-turn steering, and the related UX are specified in [`deep_analysis_investigation.md`](deep_analysis_investigation.md) and tracked by [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94). Other remaining architecture work includes the future Benchmarking evidence model and the knowledge lifecycle defined by ADR-015 and tracked by [#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126).

Current memory persistence still appends model-provided text directly to a bounded Workspace JSON envelope. It has no durable Learning Proposal state, confirmation provenance, capability scope, source-finding relationship, or frontend curation projection. The current chat also blocks new messages during an active run and older UI/runtime contracts still expose fixed deep-analysis and `thought`-oriented shapes. Some runtime contracts still describe Maestro instructions as Experiential Memory, and the older HITL aggregate implementation retains a fixed fifteen-candidate cap and retired synthetic-ranking concepts. These shapes are transitional implementation details, not the target domain model.
