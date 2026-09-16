# Inteligência de Licitações IA

Plataforma agêntica para apoiar pesquisa de preços e inteligência sobre contratações
públicas brasileiras a partir do PNCP, com rastreabilidade de fontes, decisões humanas
e estado durável por Workspace.

## Comece por aqui

Para retomar o projeto ou planejar a próxima implementação, leia nesta ordem:

1. [`AGENTS.md`](AGENTS.md) — guardrails operacionais e autoridade documental;
2. [`docs/handoffs/wave2-final-handoff.md`](docs/handoffs/wave2-final-handoff.md) —
   único handoff atual, com estado e ordem de trabalho;
3. [`CONTEXT.md`](CONTEXT.md) — linguagem canônica do domínio;
4. [`docs/architecture/README.md`](docs/architecture/README.md) — índice das specs e
   ADRs ativas;
5. [`docs/roadmap/procurement_product_notebook.md`](docs/roadmap/procurement_product_notebook.md)
   — conhecimento prático, ideias e pendências com status explícito;
6. a issue GitHub atualmente indicada pelo handoff.

Arquivos em pastas `historical`, o antigo `PROJECT.md`, o backlog
`planned_features.md`, notas de pesquisa e documentos marcados `HISTORICAL` ou
`SUPERSEDED` não são planos atuais.

## Estado atual

- Wave 2, o refactor modular do backend (#115–#122) e o Candidate Dossier (#127)
  estão concluídos e integrados em `main`.
- Pesquisa de Preços possui fundações revisionadas e auditáveis, incluindo Research
  Referential, Price Observations, comparabilidade e amostra congelada.
- Benchmarking é uma capacidade planejada; seu modelo próprio de evidência e
  completude ainda não foi implementado.
- A próxima feature é #94. Seu planejamento arquitetural e de UX de alto nível está
  concluído em
  [`deep_analysis_investigation.md`](docs/architecture/deep_analysis_investigation.md).
  O próximo passo é o planejamento de engenharia antes da implementação.
- #97 permanece como validação end-to-end no Railway DEV após #94, não como uma
  segunda implementação de Deep Analysis.

O [handoff atual](docs/handoffs/wave2-final-handoff.md) é a fonte de verdade para
mudanças posteriores a este resumo.

## Modelo do produto

- O **Workspace** é o contêiner durável da pesquisa.
- O **Research Referential** representa o entendimento confirmado e revisionado da
  necessidade.
- O navegador de contratações familiar ao PNCP permanece a entrada padrão: cards,
  itens, detalhes, fontes e documentos continuam diretamente navegáveis.
- O **Maestro** é o interlocutor e orquestrador principal. Chat, atividade ao vivo,
  filhos e artefatos complementam o Workspace sem substituir sua navegação.
- O **Candidate Dossier** é a projeção focal canônica de um candidato; Focus Packet,
  ferramenta e HTTP derivam da mesma montagem.
- Cada capacidade possui seu próprio **Research Ledger**. Conversas e atividade não
  são evidência nem donas do caso.
- HITL bloqueia apenas decisões materiais da pesquisa. Learning Proposals permanecem
  não bloqueantes até eventual promoção explícita para Experiential Memory.

## Arquitetura

O backend continua como um único deploy modular:

- **Workspace Core** — Workspace, Research Referential, conversas, decisões, coortes
  e relatórios congelados;
- **Procurement/PNCP** — descoberta, identidade de fonte, aquisição, cache, arquivos e
  acesso documental;
- **Price Research** — Price Observations, comparabilidade, amostra e relatório;
- **Agent Runtime** — `AgentProtocol`, Maestro AGY, trajetórias, atividade, steering e
  interação suportada;
- **Candidate Dossier** — composição focal read-only sobre os proprietários acima.

`RouterLLM` executa roteamento de inferência; não é um segundo orquestrador. Uma
capacidade genérica `ResearchEngine` não deve ser inventada para misturar Pesquisa de
Preços e Benchmarking.

## Deep Analysis / #94

Deep Analysis é uma intenção de investigar uma pergunta sobre candidato, não um tier
rígido e não uma obrigação de manter um agente permanente por candidato. Maestro pode
usar leitura focal, retomar uma trajetória, criar uma nova trajetória ou ampliar a
investigação entre candidatos. Continuidade operacional, evidência canônica e artefato
legível permanecem conceitos distintos.

As decisões vigentes estão em:

- [`deep_analysis_investigation.md`](docs/architecture/deep_analysis_investigation.md);
- [`ADR-006`](docs/adr/ADR-006-subagent-architecture.md);
- [`ADR-016`](docs/adr/ADR-016-workspace-first-adaptive-maestro-interaction.md);
- [`maestro_workspace_intelligence.md`](docs/architecture/maestro_workspace_intelligence.md).

NotebookLM, RAG local e outros harnesses de pesquisa são estratégias futuras
substituíveis. Nenhum deles é atualmente a engine primária obrigatória.

## Qualidade e segurança

- Afirmações materiais apresentadas como estabelecidas devem voltar à evidência de
  origem e à revisão aplicável do Research Referential.
- Atividade pública pode mostrar progresso, ferramentas e atribuição a filhos, mas
  nunca payloads privados, segredos ou Chain-of-Thought oculto.
- Filtros, destaques e scroll comandados pelo Maestro são estado reversível de
  apresentação, não exclusão ou alteração da verdade do domínio.
- A pré-triagem automática legada por SLM foi retirada; quick viability permanece
  apenas como sinal determinístico e consultivo.
- Railway production é imutável. Regras completas de ambiente e Git estão em
  [`AGENTS.md`](AGENTS.md).

## Desenvolvimento

- Backend: FastAPI, SQLAlchemy, Pydantic e Alembic.
- Frontend: React/Vite e `@assistant-ui/react`.
- Testes backend: execute `python scripts/run_tests.py tests/ -v --tb=short`
  dentro de `backend/`. O runner usa 4 workers com `pytest-xdist` e
  `--dist=worksteal` quando o plugin está disponível; sem ele, informa e executa
  a suíte serialmente. O CI usa o mesmo runner.
- Instruções locais: [`docs/guides/INSTALL.md`](docs/guides/INSTALL.md).
- Navegação arquitetural: [`docs/architecture/README.md`](docs/architecture/README.md).
