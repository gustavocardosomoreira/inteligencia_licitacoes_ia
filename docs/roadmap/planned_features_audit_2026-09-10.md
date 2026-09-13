# Auditoria do backlog histórico `planned_features.md`

`data`: `2026-09-10`

`status`: `HISTORICAL AUDIT SNAPSHOT`

> This audit records where ideas stood on 2026-09-10; issue states and sequencing
> have since changed. It is not a current backlog. Resume from
> [`../handoffs/wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md) and the
> live tracker.

`objetivo`: garantir que ideias antigas tenham um destino explícito sem tratar o arquivo
histórico como spec ou backlog canônico.

O arquivo auditado mistura entregas antigas, comportamento já substituído, ideias de produto
e hipóteses de infraestrutura. Seus checkboxes não descrevem necessariamente o estado atual.
A implementação deve seguir ADRs, specs e issues atuais.

## Resultado por ideia ainda marcada como pendente

| Ideia histórica | Situação em 2026-09-10 | Destino atual |
| --- | --- | --- |
| Contexto e ferramentas do orquestrador | Absorvida pelo desenho atual | Workspace intelligence em #98, Workspace Directory/Focus Packet em #102 e Candidate Dossier em #127. Não recriar um saco global de métricas nem um catálogo especulativo de ferramentas. |
| UI semelhante ao Antigravity, com atividade, ferramentas, reasoning e Markdown | Decomposta | Polimento e shell em #76/#77; atividade por turno em #93; reasoning em #110 e residual #112; interação adaptativa/steering em #94 (trilha de sete tickets). #101 foi absorvida por essa arquitetura. |
| Deep Analysis / Análise Maestro | Rastreada | Arquitetura canônica em #94, implementada pela trilha #147, #152, #148, #149, #153, #150 e #151. A antiga #64 foi encerrada como superseded e não deve orientar implementação. |
| Editar e limpar histórico de chat | Parcialmente coberta | Criar/renomear/excluir conversas foi entregue em #92. A semântica auditável de editar mensagem anterior está em #133. |
| Interface com múltiplas conversas | Entregue | #80 e #92. |
| Valores brutos e outliers no relatório/módulo estatístico | Rastreada e redesenhada | Evidência em #99, mapa estatístico em #128 e separação unitário/global em #131. IQR e outros métodos são lentes investigativas; outlier não é exclusão automática. |
| Busca instantânea alternável em todos os metadados | Lacuna confirmada | A busca atual cobre apenas um conjunto explícito de campos. Exploração registrada em #134. |
| Reasoning não aparece | Núcleo corrigido, residual rastreado | #110 corrigiu a exposição principal; #112 preserva a cronologia intercalada futura. |
| Streaming em todas as interações LLM | Núcleo entregue, integração final pendente | Streaming real do chat em #83; Deep Analysis em #94; verificação/cutover completo do runtime Railway em #97. |
| Chat sempre acompanha a mensagem mais recente | Implementada | `AgentChatWindow.jsx` chama `scrollIntoView` quando mensagens, pensamentos ou estado mudam. Não requer nova issue enquanto não houver reprodução de bug. |
| Framer Motion e microanimações | Absorvida | #76 e #77. A biblioteca específica não é requisito arquitetural. |
| Simplificação de botões primários | Absorvida | #77 e sistema visual atual. |
| Conversation nativa do AGY | Trilha parcialmente concluída | #90–#97; o cutover completo permanece em #97. |
| Deep Research/ReAct agnóstico a modelo | Rastreada como estratégia, não arquitetura paralela | #94 mantém o Agent Runtime/Maestro como dono da orquestração e permite futuros harnesses atrás do mesmo contrato. #64 foi superseded. |
| Benchmarking e ETP | Rastreada, requer respec | #100 permanece como capability futura e precisa fechar ledger/coverage próprio; #5–#7 preservam ideias históricas de UX/ETP/perguntas, mas não são specs executáveis atuais. #4 foi encerrada como histórica. |
| Memória e agrupamento de domínio/NotebookLM | Conceitos separados | Learning Proposals/Experiential Memory em #126. NotebookLM (#63) e RAG (#62) são estratégias futuras de retrieval a avaliar, não defaults. O antigo clustering #4 foi encerrado. |
| Lixeira de Workspaces com retenção de 30 dias | Lacuna confirmada | Exploração registrada em #135. |
| Nome do Maestro e dicas proativas | Ideia preservada, não priorizada | O comportamento proativo se relaciona a #7, #71, #94 e #126; #101 foi absorvida por #94. A escolha de nome permanece uma decisão de produto neste documento; não justifica implementação isolada agora. |
| Debug e perfil de requisições PNCP | Lacuna confirmada | Observabilidade registrada em #136. |
| Migrar `RouterLLM` para LiteLLM Gateway/Proxy | Superada pela arquitetura aceita | ADR-009 mantém AGY como orquestrador e `RouterLLM` como dono do roteamento, usando bridge OpenAI-compatible privado. Não implementar a migração sem uma nova decisão arquitetural. |

## Ideias da issue agregadora #106

- O problema de metadados do modo Atas e a mudança dinâmica entre Atas e contratações
  permanecem em #106 até serem separados/especificados.
- A exploração além do limite operacional inicial de 200 foi separada em #130.

## Lacunas recuperadas nesta auditoria

- [#133](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/133) — edição auditável de mensagens anteriores;
- [#134](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/134) — busca instantânea em metadados enriquecidos;
- [#135](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/135) — lixeira e retenção de Workspaces;
- [#136](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/136) — observabilidade de requisições PNCP.

Historical note: Candidate Dossier (#127) and PNCP observability (#136) were later
completed. Consult the current handoff for present sequencing.
