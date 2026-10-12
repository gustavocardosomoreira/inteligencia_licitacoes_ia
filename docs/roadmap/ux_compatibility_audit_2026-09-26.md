# Compatibilização da auditoria de UX — 2026-09-26

`hub`: `codex://threads/01a0d019-4fd7-72a3-8b10-d183c3c1d6be`

`etapa`: `Passagem 2 — compatibilização`

`índice-base`: `docs/roadmap/ux_conversation_audit_index_2026-09-26.md`

Este documento cruza as 283 mensagens recuperadas na Passagem 0.1 com as fontes
atuais de autoridade do produto. Ele não transforma automaticamente toda fala antiga
em decisão. Onde há uma sucessão temporal clara, registra a evolução; onde a decisão
continua aberta, preserva-a como pendência.

Esta matriz responde **o que está vigente e onde há conflito**. Para entender **por
que** as decisões surgiram, quais premissas foram corrigidas e quanta certeza existia
em cada momento, ela deve ser lida junto de
`docs/roadmap/ux_messages_1_100_audit.md`. Rótulos como `DECIDIDO`, `PENDENTE`,
`DIREÇÃO MVP CONSISTENTE` ou `STALE` não substituem o cenário e a evolução narrativa.

## Fontes e regra de autoridade

A compatibilização usou, nesta ordem:

1. instruções atuais do usuário e decisões posteriores no HUB;
2. `CONTEXT.md` para terminologia de domínio;
3. ADRs aceitos, em especial ADR-010 a ADR-016;
4. specs canônicas ativas em `docs/architecture/`, sobretudo
   `maestro_workspace_intelligence.md`, `deep_analysis_investigation.md`,
   `catalog_assisted_discovery.md`, `candidate_dossier_spec.md` e
   `frontend_architecture.md`;
5. `docs/handoffs/wave2-final-handoff.md` para estado e ordem de implementação;
6. `docs/roadmap/procurement_product_notebook.md` para memória de produto e hipóteses;
7. as 31 issues abertas em 2026-09-26, incluindo features futuras.

O handoff específico do fork de prototipação não está materializado neste checkout,
mas o usuário confirmou que seu conteúdo foi incorporado primeiro ao planejamento de
UX e depois ao caderno de produto. A compatibilização usa essa incorporação durável,
além dos relatos cronológicos do HUB, como evidência do fechamento do fork.

## Matriz temática

| Tema | Estado após compatibilização | Evidência da conversa | Compatibilidade documental |
| --- | --- | --- | --- |
| Workspace como superfície principal | **DECIDIDO** | 18, 43, 209–224 | ADR-016 e `maestro_workspace_intelligence.md` confirmam navegador PNCP-like como entrada padrão e chat adaptativo. |
| Clique no card | **DECIDIDO** | 18, 43, 46–47, 87–94 | A sucessão é clara: clique explora/abre o dossiê; não muda silenciosamente o foco do Maestro. O caderno já registra isso. |
| Contexto conversacional de candidato | **DECIDIDO** | 87–94 | `@` no compositor é a entrada explícita; não haverá botão permanente `Foco`. A issue #141 ainda descreve o modelo anterior e está **STALE em sua especificação atual**. |
| Foco, abertura e multisseleção | **DECIDIDO** | 43, 59–60, 65–67 | Estados distintos. `Ctrl+clique` monta seleção; painel surge a partir de dois; seleção não vira Research Cohort nem contexto do Maestro sem ação explícita. |
| Favorito | **DECIDIDO** | 87–94 | `Priorizar` passa a `Favorito`, com estrela discreta e reversível. Compatível com a separação de `candidateDisposition` em `CONTEXT.md`; a semântica persistida deve continuar distinta de seleção/coorte. |
| Itens / Documentos / Atas / Contratos no dossiê | **DECIDIDO** | 61–66, 81–86 | Quatro abas de detalhe; `Documentos` é lista única, sem hierarquia artificial de “Principal”. Contratos permanecem no Dossier, sem terceira visão principal. |
| Contratações / Atas como projeções do navegador | **DECIDIDO** | 170, 174–176, 217–224 | #161/#162 e o caderno fecham a dúvida posterior: `Contratações` é a vista padrão e `Atas` é outra projeção da mesma população canônica. Trocar de vista não refaz a busca. |
| Filtros | **DECIDIDO no recorte atual** | 159, 170, 174 | #134 fecha o desenho posterior: facetas locais por visão, sem nova busca PNCP nem mudança de disposição/evidência. A antiga ideia de “Atas como filtro” fica **SUPERADA**. |
| Normal / Clean PNCP | **DECIDIDO após reversão** | 94–105 e 270 | A decisão de 101/105 de eliminar Normal foi **SUPERADA** em 270. Configurações expõe Normal e Clean PNCP como aparências da mesma experiência. |
| Detalhe abaixo / lateral | **DECIDIDO** | 94–105, 115–150, 270 | São preferências de aparência em Configurações; lateral tem fallback para baixo quando não houver espaço útil. |
| Modo Compacto próprio | **SUPERADO** | 43–66, 151–200 e fechamento do fork | O experimento de densidade própria foi retirado no fork final; densidade fica por zoom/app-navegador. Não há `Compacto` como modo autônomo no recorte atual. |
| Painel esquerdo de pesquisas/perguntas | **DECIDIDO como padrão de interação do protótipo** | 211–224, 225–249 | Painel recolhível para pesquisas de preço/perguntas de Benchmarking; inspeção de uma entrada não implica que só ela esteja sendo analisada. A versão final usa um affordance vertical mínimo para abrir/recolher. |
| `Preços rápidos` e linha `Referência` no topo | **SUPERADO** | 178–200, 239–249 | Ambos foram removidos do protótipo final. A referência continua sendo conceito de domínio, mas não precisa daquela linha redundante. |
| Compositor/Maestro disponível durante a exploração | **DECIDIDO em alto nível** | 61–66, 159–170 | ADR-016 e a spec da Investigation exigem compositor disponível e chat como fio único; forma exata lateral/inferior continua adaptativa. |
| Download de anexos | **DECIDIDO em UX** | 157–159 | A ação fica contextual à seleção em vez de ocupar permanentemente a barra principal. A issue #86 permanece útil para o fluxo coletivo futuro. |
| Conteúdo do `⋯` | **PENDENTE** | 94–100, 159–175 | O usuário rejeitou ações inventadas como atualizar PNCP, renomear, Configurações e excluir Workspace naquele menu. `Expandir busca PNCP` foi cogitado, sem fechamento. |
| Indicadores de metadados | **DECIDIDO na semântica; visual pendente** | 61, 81–86 | #107 exige distinguir “ainda não hidratado”, zero confirmado, vazio/falha etc. O usuário rejeitou poluir o card com badges permanentes de carregamento. #139 pode animar atividade real sem reintroduzir ruído. |
| Similaridade no card | **DECIDIDO quanto à proibição do indicador genérico** | 43, 79, 170–200 | Não é metadado prévio geral. Comparabilidade 0–100 pertence à Pesquisa de Preços e surge após avaliação sustentada; Benchmarking não herda esse conceito. A formulação deve obedecer ADR-012 e não inventar percentual agregado por contratação. |
| Estatística rápida / mapa vivo | **PENDENTE no desenho; invariantes decididos** | 61, 66, 170–200 | #128 + ADR-012/#131 definem separação entre preço bruto, `PriceObservation`, comparabilidade e população estatística unitária. População visual inicial, overlays e composição ainda estão abertos. |
| CATMAT/CATSER | **PENDENTE — auditoria encontrou evolução não consolidada** | 193–202, 203–219 | ADR-013 mantém catálogo como sinal positivo e nunca gate. A conversa posterior desloca a escolha do código para o usuário e identifica Pesquisa de Preços como item a item. A hipótese atual de `Catalog Referential` automático/um-para-muitos em #129/caderno precisa ser reavaliada antes de virar spec. |
| Busca PNCP inicial | **DIREÇÃO MVP CONSISTENTE** | 209–219 | Sem etapa obrigatória “Panorama PNCP”. Entrada por texto/TR pode iniciar descoberta exploratória pelo objeto, com capacidades especializadas depois. `researchReferential` já aceita texto/TR em `CONTEXT.md`. |
| Buscas adicionais | **DECIDIDO quanto a não serem silenciosas; gatilho ainda ajustável** | 213–219 | A conversa pede reutilizar candidatos antes de ampliar. ADR-004 é compatível se a expansão proposta pelo Maestro só ocorrer após Research Decision Request; a escrita continua dependente de direção explícita do usuário. #130 ainda decide heurísticas e orçamento. |
| Pesquisa de Preços | **DECIDIDO em domínio** | 201–219 | Pesquisa é orientada por item; múltiplos itens não implicam cem buscas automáticas. Evidência/estatística obedecem ADR-012 e specs de Price Research. |
| Benchmarking | **DECIDIDO em alto nível; capability futura** | 209–224 | É holístico/multidimensional e conversacional, não um dashboard/produto separado. #100 está alinhada; #5–#7 guardam ideias de produto, mas seus contratos de UI/arquitetura precisam ser reespecificados. |
| Aprendizados / Learning Proposals | **DECIDIDO arquiteturalmente; UX futura** | 211–224 | ADR-015/#126 definem proposta não bloqueadora, promoção explícita e projeção persistente. Pode compartilhar linguagem de painel, mas localização final não foi fechada. |
| Início | **PENDENTE — próxima etapa** | 203–224, 250–277 | Jornada de alto nível será fechada no HUB; implementação/protótipo deve virar issue/branch própria. |
| Configurações | **PENDENTE — depois de Início** | 250–277 | Deve incluir Normal/CleanPNCP e detalhe abaixo/lateral; também revisar `Exibir raciocínio` e `Abertura do chat`. #111 é configuração futura de esforço do modelo e deve permanecer separada de visibilidade de raciocínio. |
| Integração real do Workspace | **PENDENTE — última etapa** | 250–277 | Só deve ser planejada depois de Início e Configurações. O protótipo é evidência de UX, não código autorizado para promoção direta. |

## Issues abertas — compatibilidade com o plano UX

Foram auditadas as 31 issues abertas existentes em 2026-09-26.

| Issue | Classificação nesta auditoria | Efeito sobre o planejamento UX |
| --- | --- | --- |
| #167 | **COMPATÍVEL / futura** | Verificação de `evidence_quote`; não muda a shell. |
| #165 | **COMPATÍVEL / futura** | Evals contínuos; deve avaliar também jornadas UX/agênticas, sem virar evidência de domínio. |
| #163 | **COMPATÍVEL / futura** | Fonte externa curada; retrieval contextual separado de evidência e memória. |
| #162 | **ATUAL / COMPATÍVEL** | Canoniza vistas Contratações/Atas. |
| #161 | **ATUAL / COMPATÍVEL** | Canoniza contratação como candidato e hidratação simétrica. |
| #146 | **COMPATÍVEL, requer refresh visual** | Direção mobile fila-primeiro permanece; referências visuais anteriores devem respeitar o fork final e as duas aparências. |
| #141 | **STALE / REESPECIFICAR antes de implementar** | O corpo ainda transforma abrir/selecionar em foco persistente e exige controles extras; isso foi superado por exploração + `@`. O rótulo `ready-for-agent` não representa mais o estado real. |
| #139 | **COMPATÍVEL com ressalva** | Motion deve refletir estado real e acessível; não deve recriar badges de carregamento rejeitados no card. |
| #135 | **COMPATÍVEL / futura** | Gestão de Workspace; relevante sobretudo para Início, fora do recorte atual de Workspace. |
| #134 | **ATUAL / COMPATÍVEL** | Filtros locais por vista, sem nova busca. |
| #133 | **COMPATÍVEL / futura** | Edição auditável de mensagens; não altera decisões atuais da shell. |
| #130 | **PENDENTE / COMPATÍVEL nos invariantes** | Expansão além do orçamento inicial; deve preservar aprovação do usuário para expansão material proposta pelo Maestro. |
| #129 | **PENDENTE / RECONCILIAR** | Sua hipótese de referencial de catálogo automático/um-para-muitos antecede a preferência posterior por código escolhido pelo usuário na Pesquisa de Preços. |
| #128 | **PENDENTE / REFRESH SEMÂNTICO** | Mapa continua válido; apresentação de valor global deve respeitar que estatística primária usa valores unitários comparáveis e transformações auditáveis. |
| #126 | **ATUAL / COMPATÍVEL** | Learning Proposal e Experiential Memory; UX de curadoria futura. |
| #112 | **COMPATÍVEL / futura** | Cronologia de reasoning visível; independente do esforço do modelo. |
| #111 | **COMPATÍVEL / futura** | Configuração de esforço do modelo; separada de `Exibir raciocínio`. |
| #107 | **ATUAL / COMPATÍVEL** | Distinguir zero, desconhecido, carregando, falha e vazio confirmado; visual discreto ainda a resolver. |
| #106 | **STALE como agregadora** | A própria issue é histórica; seus remanescentes foram absorvidos principalmente por #161/#162/#134/#130. |
| #100 | **ATUAL / COMPATÍVEL** | Benchmarking conversacional no mesmo Workspace; fonte correta para reespecificar #5–#7. |
| #98 | **CANÔNICA nos invariantes; estado de implementação parcialmente stale** | Parent map permanece útil, mas seu parágrafo de ordem de implementação ainda trata #94 como futura, enquanto o handoff diz que #94 foi concluída. |
| #89 | **COMPATÍVEL / fundação existente** | Runtime/conversas/atividade; decisões UX posteriores refinam composição visual. |
| #86 | **COMPATÍVEL / futura** | Lista/seleção coletiva converge com multisseleção, mas seleção transitória continua distinta de Research Cohort e ações coletivas exigem intenção explícita. |
| #81 | **ORTOGONAL** | Migração de banco; sem decisão UX nova. |
| #79 | **ORTOGONAL** | Deploy/publicação; sem decisão UX nova. |
| #71 | **COMPATÍVEL** | Research Decision Requests continuam o mecanismo bloqueador para decisões materiais do Maestro. |
| #63 | **FUTURA / não canônica como arquitetura padrão** | NotebookLM permanece estratégia substituível sujeita a evals. |
| #62 | **FUTURA / não canônica como arquitetura padrão** | RAG local permanece estratégia substituível sujeita a evals. |
| #7 | **STALE como especificação; ideia preservada** | Perguntas proativas continuam úteis, mas escrita direta em `maestro_instructions`, RAG/cluster e UI fixa conflitam com ADR-015/#100/ADR-016. |
| #6 | **STALE como especificação; ideia preservada** | Geração de ETP permanece oportunidade, mas pipeline, evidência e “quórum” precisam ser reespecificados contra a arquitetura atual. |
| #5 | **STALE como especificação; ideia preservada** | Dashboard separado de Benchmarking, Memory Toggle e shell própria conflitam com ADR-014/ADR-016/#100. |

## Evoluções temporais resolvidas

Estas divergências não exigem nova decisão do usuário porque a sucessão temporal é
clara:

- **Clique/foco:** o desenho inicial que ligava clique/seleção ao foco do Maestro foi
  substituído por clique para exploração e `@` explícito. #141 precisa ser atualizada.
- **Aparência:** a decisão de remover Normal foi revertida; Normal e Clean PNCP são
  preferências de Configurações.
- **Compacto:** a densidade compacta experimental deixou de ser um modo próprio.
- **Atas:** deixou de ser apenas hipótese de filtro/dropdown e passou a projeção
  integrada própria do navegador, sem nova busca ao alternar.
- **Benchmarking:** as issues antigas #5–#7 não definem mais uma aplicação/dashboard
  paralelo; #100 + ADR-014/ADR-016 definem a direção atual.

## Pendências reais recuperadas

1. **CATMAT/CATSER e autoria do código na Pesquisa de Preços.** O HUB termina com
   forte preferência por código escolhido pelo usuário, uma pesquisa por item e
   desconfiança de sugestão automática. O caderno/#129 ainda preservam hipótese de
   referencial automático e múltiplos códigos. Isso deve ser fechado antes de
   transformar #129 em spec.
2. **Conteúdo do menu `⋯`.** A conversa rejeitou várias ações inventadas, mas não
   fechou a lista final.
3. **Mapa estatístico.** A semântica estatística ficou mais madura depois do
   protótipo; população visual, overlays e colocação na shell permanecem #128.
4. **Visual de estados de hidratação.** A distinção semântica de #107 é necessária,
   mas o card não deve ficar coberto por marcadores persistentes.
5. **Shell final do Maestro em desktop/mobile.** ADR-016 define invariantes; a
   composição exata continua adaptativa e deverá ser integrada ao planejamento final
   do Workspace.
6. **Início e Configurações.** São deliberadamente as próximas etapas de UX antes da
   integração real do Workspace.

## Resultado sobre a etapa 0.2

A etapa 0.2 de reconstrução do zero **não é necessária neste momento**. O fork de
prototipação está coberto pela cadeia handoff → planejamento mestre → caderno de
produto, conforme confirmação atual do usuário. O único registro interrompido vazio
da conversa não produziu, após o cruzamento com as fontes posteriores, uma decisão
material sem representação em outra fonte. As divergências encontradas são
explicáveis por evolução temporal ou estão explicitamente listadas acima como
pendências, sem necessidade de reconstrução por adivinhação.
