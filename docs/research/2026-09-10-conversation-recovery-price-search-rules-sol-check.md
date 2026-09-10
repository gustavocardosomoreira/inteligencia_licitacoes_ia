# Verificação independente — recuperação conversacional das regras de Pesquisa de Preços

Data: 2026-09-10  
Escopo: conversas acessíveis do Codex/ChatGPT, seguidas de confronto documental.  
Método anti-viés: o relatório `2026-09-10-conversation-recovery-price-search-rules.md` não foi aberto antes do encerramento da busca conversacional inicial.

## Conclusão objetiva

**Não encontrei evidência conversacional adicional material sobre as regras antigas de construção de queries, objetivos `neutral`/`upper`/`lower`/`bounded`/`exploratory`, quantidades por tipo de objeto ou a formulação completa da “Regra da Estufa”.**

A verificação independente confirmou as decisões conversacionais já recuperadas pelo Luna: abandono da pré-triagem por LLM leve, preservação de `quick_viability`, Workspace capaz de manter casos puros e de mudar entre Pesquisa de Preços e Benchmarking sem converter evidências, e captura não intrusiva de conhecimento com memória textual ainda sem regra fechada de promoção.

Houve dois ganhos de precisão, mas nenhum muda essa conclusão:

1. a conversa compartilhada também foi localizada como uma tarefa Codex acessível, com ID `01a08198-d8b2-7053-9eb5-60fea9312375`, e paginada integralmente; a correspondência é inferida pela identidade do conteúdo, pois o preview público não expõe o ID interno;
2. no confronto posterior, a issue #64 e os prompts legados preservam literalmente o requisito de comparação item a item e identificam as quatro micro-skills antigas. Isso é **evidência documental**, não uma nova fala recuperada do usuário.

Ausência de uma regra neste relatório significa apenas “não localizada nas fontes que as ferramentas expuseram nesta execução”. Não prova que a decisão nunca tenha existido.

## Cobertura e limitações

- `list_threads` foi chamado com o limite máximo aceito, 50. A ferramenta não oferece cursor para itens não arquivados nem busca textual global. Portanto, houve cobertura ampla do índice exposto, mas não há como provar cobertura de todo o histórico da conta.
- Títulos e resumos foram usados somente como pistas de seleção, nunca como evidência.
- `list_archived_threads` foi percorrido até o fim: uma página com 7 tarefas e `nextCursor: null`.
- `read_thread` foi paginado com cursores até `hasMore: false` em toda conversa considerada plausível e legível pelo app.
- Foram incluídas tarefas Codex e conversas ChatGPT.
- A URL compartilhada foi aberta com sucesso e o preview público foi lido. A tentativa de resolver o sufixo `cx_...` como um ID interno de `read_thread` falhou; o preview público continuou acessível.
- A página principal do ChatGPT no navegador interno estava desautenticada e, por isso, não expôs histórico salvo. Os chats ChatGPT acessíveis vieram de `list_threads`/`read_thread`.
- A trilha paralela de pesquisa não expôs nenhuma fonte conversacional adicional.
- Não há busca global nas ferramentas do app. Consequentemente, nenhuma ausência abaixo deve ser interpretada como prova de inexistência.

## Inventário das conversas realmente lidas

| Fonte | Título literal | ID / URL | Cobertura | Resultado |
|---|---|---|---|---|
| Codex | `O agents.md tem instrução sobre comandos?` | `01a085a5-6d4f-71a1-b9a8-4d90ab7453f8` | 5 páginas, 42 turnos | Relevante para memória, aprendizado e HITL não intrusivo; não contém as heurísticas antigas de query. |
| Codex | título longo reproduzido abaixo | `01a08198-d8b2-7053-9eb5-60fea9312375` | 4 páginas, toda a tarefa | Mesma linha narrativa do preview compartilhado; decisões sobre pré-triagem, `quick_viability`, modos e arquitetura. |
| Preview ChatGPT/Codex compartilhado | `Shared Codex chat` (heading: `Shared chat preview`) | https://chatgpt.com/s/cx_6aa22870ae148191bdf9902225ed66f4 | Todo o conteúdo visível do preview | Fonte conversacional mais rica, mas sem a matriz antiga de queries. |
| Codex | título longo reproduzido abaixo | `01a083c7-712c-7f50-899a-d1479a078e6f` | 1 página, 5 turnos | Continuação de implementação do refactor; sem decisão antiga nova de Pesquisa de Preços. |
| ChatGPT | `Explicar coortes e amostras congeladas` | `6aa22e04-3934-83e9-86b6-445100b07ab3` | 1 página, 1 turno | Só havia mensagem do assistente; não serve como formulação atribuível ao usuário. |
| ChatGPT | `Implementar Agente OpenRouter` | `6a9da5a8-6ea4-83e9-8842-121fef7b6a32` | 1 página, 4 turnos | Projeto relacionado, mas sem regras de Pesquisa de Preços. |
| Codex arquivada | `Registrar pausa atual` | `01a0619d-2835-7792-9b32-ba8084bc2f60` | 1 página, 4 turnos | Handoff fragmentário da Wave 2; sem conteúdo relevante. |

### Títulos literais longos

`01a08198-d8b2-7053-9eb5-60fea9312375`:

> Sim. O handoff está pronto em:  
> C:\Users\gusta\AppData\Local\Temp\inteligencia-licitacoes-refactor-planning-handoff.md  
> Ele instrui a próxima conversa a:  
> Fazer research profunda da arquitetura atual.  
> Comparar alternativas de macroarquitetura e recomendar uma.  
> Alinhar com você antes de qualquer spec.  
> Só então fazer /to-spec → tickets → implementar o refactor em branch.  
> Voltar para esta conversa com o resultado.  
> Também deixa explicitamente para esta conversa depois do refactor:  
> /to-spec do Candidate Dossier / obter_detalhes_candidato;  
> atualização final do handoff das Waves.  
> Nenhuma alteração adicional foi feita no repositório.  
> Estamos planejando o refactor, vamos lá!

`01a083c7-712c-7f50-899a-d1479a078e6f`:

> Continue o refactor modular do backend no repositório inteligencia_licitacoes_ia, usando exclusivamente a branch/worktree codex/backend-modular-refactor; mantenha main imutável.
>
> As issues #116, #117 e #118 estão concluídas. A #118 foi fechada com os commits e9e8418 e 53a6e29. A branch está limpa e sincronizada. Próximo passo: identificar a próxima issue pendente da sequência aprovada, implementar integralmente, revisar, validar, commit/push e fechar.
>
> Para reviews, use no máximo dois subagentes simultâneos: um de Spec e um de Standards, ambos em ChatGPT Web Medium. Deixe-os terminar sem mensagens intermediárias; duas iterações de review são suficientes.
>
> Baseline da #118: suíte focada com 155 testes passando e 1 ignorado. Na suíte completa, restam 9 falhas preexistentes: uma por ausência de backend/venv no teste Alembic e oito relacionadas a WorkspaceConversation/default/storage cleanup. Não trate essas falhas como regressões sem nova evidência.
>
> Candidate Dossier / obter_detalhes_candidato dedicado e a atualização final do handoff das Waves continuam fora deste refactor e serão tratados na conversa original depois. Ativei a meta do Codex que é terminar esse refactor specced em #115

### Inventário completo de arquivadas indexadas

A página arquivada continha os sete títulos abaixo. Apenas `Registrar pausa atual` era plausível pelo workspace/conteúdo e foi lida integralmente; os demais títulos/resumos indicavam testes da Wave 2, configuração do Codex, limpeza de notebook ou saudações.

| Título literal | ID |
|---|---|
| `Wave 2 Railway tests — Luna` | `01a07d1d-b3a6-7e33-a6a3-f6c9d3709a9c` |
| `Mudar pensamento para instantâneo` | `01a07866-bc91-7011-a350-278c6a00101b` |
| `Encontrar produto seguro para limpar` | `01a0788d-a4e2-7ef1-b469-8823412bae7c` |
| `Registrar pausa atual` | `01a0619d-2835-7792-9b32-ba8084bc2f60` |
| `Acknowledge greeting` | `01a06096-14f9-7e60-a2bd-9bc065a463cd` |
| `Responder à saudação` | `01a0608b-d1cc-71a2-822b-e5ce30a8b66d` |
| `Iniciar conversa` | `01a06086-5dbe-7b00-9970-10d6afef3cf3` |

## Evidência conversacional atribuível ao usuário

### 1. Pré-triagem leve abandonada; `quick_viability` preservada

Na tarefa `01a08198...`, o usuário disse:

> “O app contém código legado de uma fase de pré-triagem (com LLM leve) que eu não adoto mais.”  
> — turno `01a081e2-3ebc-71c0-8227-eef58168a8c1`

Depois afirmou diretamente:

> “Quick viability permanece.”  
> — turno `01a08232-c9df-7431-b184-bf6bb57fd368`

Isso confirma sem inferência: pré-triagem por LLM leve não é desejada; `quick_viability` deve permanecer. A definição mais detalhada — determinística, consultiva, não terminal e sem excluir candidatos — foi proposta pelo assistente e aceita no alinhamento posterior, não foi pronunciada originalmente pelo usuário com essas palavras.

Na tarefa principal, a pergunta “porque estamos permitindo filtros legados se o plano é retirar a funcionalidade legada de pré triagem LLM?” (turno `01a08662-6f95-7963-9947-1c4f23c14b44`) reforça a intenção de não preservar filtros legados como autoridade.

### 2. Modos puros e transição entre capacidades

O usuário pediu explicitamente suporte para:

- Workspace que começa em Benchmarking e depois migra para Pesquisa de Preços — turno `01a0825d-47f7-7521-b5e1-e991ab7fe679`;
- casos puros de somente Pesquisa de Preços ou somente Benchmarking — turno `01a0825f-e571-7e20-957b-7270581515a9`;
- preservação das funcionalidades documentadas dentro do escopo de um refactor compatível — turno `01a08264-a76a-7c40-bb19-ae8885d60636`.

O assistente propôs que Workspace fosse o contêiner durável, que a troca de modo não convertesse evidências e que candidatos/documentos/referencial/proveniência fossem preservados. O usuário respondeu “legal, de acordo com t” (texto truncado na origem, turno `01a0824a-b73d-77d2-b566-93177f8cf31f`) e depois “Aprovo as issues” (turno `01a0826c-1e67-7843-821d-20bff27d5fd6`). Logo, a arquitetura detalhada é melhor classificada como **proposta do assistente aceita pelo usuário**, e não como formulação textual original do usuário.

### 3. Captura de conhecimento, memória textual e HITL não intrusivo

Na tarefa `01a085a5...`, turno `01a08999-bb73-78c3-9081-ac5402134c50`, o usuário registrou diretamente que:

- a IA deve gerar conhecimento durante a pesquisa e “salvar toda informação e conclusão útil”;
- ele não especificou uma regra fixa para quando pedir confirmação, para que a IA trabalhe “sem ser intrusiva”;
- se houver dúvida sobre o avanço da pesquisa, deve confirmar com o usuário;
- a memória poderia ser “um banco de texto” e “não precisava ser json estruturado”;
- ainda não estava decidido como conhecimento construído durante a pesquisa se transformaria em memória.

Esta é a formulação conversacional mais forte encontrada sobre conhecimento procedural/memória. Ela confirma uma lacuna deliberada: o gatilho e o mecanismo de promoção não estavam fechados naquela fala.

## Confirmações independentes por tema solicitado

| Tema | Resultado conversacional independente |
|---|---|
| “CoT comparando por critérios”, critério/requisito a requisito | Não localizado como fala do usuário. Também não apareceu a expressão exata no transcript acessível. |
| Essencial/acessório, equivalente/superior, Regra da Estufa | Não localizado como formulação conversacional do usuário. |
| Queries/keywords/sinônimos para `neutral`, `upper`, `lower`, `bounded`, `exploratory` | Nenhuma regra concreta adicional encontrada. |
| Buscar mais/menos, número de candidatos, expansão, parada | Nenhuma matriz antiga recuperada. Só foi confirmada a preferência por não interromper de forma intrusiva e por perguntar quando a decisão afeta o avanço. |
| HITL | Confirmado como adaptativo/não intrusivo na fala recente sobre memória; os gatilhos operacionais detalhados não foram recuperados da conversa antiga. |
| Bem/Compra, Serviço, Serviço DEMO, Engenharia simples/complexa, Integrada/Agregada | Nenhuma matriz conversacional completa encontrada. |
| Quatro prompts/tipos da pré-triagem | Não encontrados em uma conversa acessível. |
| Conhecimento procedural/memória | Confirmada memória textual, captura de informação útil e ausência de regra fechada de promoção; estrutura detalhada posterior é evolução arquitetural. |

## O que só aparece como resposta do assistente ou inferência

As afirmações abaixo aparecem no transcript compartilhado como respostas do agente e foram aceitas no alinhamento arquitetural, mas não devem ser citadas como palavras originais do usuário:

- `PriceObservation`, comparabilidade revisionada, homologado-first, alvo 5/mínimo 3 e relatório congelado pertencem a Price Research;
- Benchmarking não herda o quórum de preços;
- Procurement é neutro ao modo;
- mudar de modo não converte findings de Benchmarking em evidência de preço;
- mudar somente o modo não cria revisão do Research Referential;
- `quick_viability` é determinística, consultiva e não terminal.

A inferência segura é que o usuário aceitou esse pacote arquitetural. Não é seguro inferir daí as queries históricas, limites de expansão ou decomposição completa de critérios.

## Confronto com o relatório do Luna

### Confirmações independentes

O relatório do Luna está correto nos pontos centrais que pude verificar diretamente:

- nenhuma conversa acessível continha as heurísticas completas de `neutral`/`upper`/`lower`/`bounded`/`exploratory`;
- não foi recuperada a formulação textual antiga completa de “CoT comparando por critérios”;
- a pré-triagem LLM foi abandonada e `quick_viability` foi preservada;
- os modos são capacidades separadas e podem coexistir ao longo da vida do Workspace;
- a fala do usuário sobre memória sustenta captura não intrusiva, texto livre e promoção ainda não decidida;
- a ausência de busca global impede concluir inexistência.

### Novos achados que o Luna não recuperou ou não explicitou

Não há nova decisão conversacional material. Há apenas estes acréscimos de rastreabilidade:

1. o ID Codex `01a08198-d8b2-7053-9eb5-60fea9312375` foi lido integralmente e apresenta conteúdo correspondente ao preview compartilhado;
2. foram registrados os IDs de turno das falas do usuário citadas acima;
3. a tarefa de continuação `01a083c7...` foi integralmente lida e descartada como fonte de decisão antiga;
4. `Explicar coortes e amostras congeladas` continha somente resposta do assistente, portanto não deve ser usada como fala atribuível ao usuário.

## Confronto posterior com ADRs, issues e prompts

Esta seção identifica preservação; não transforma artefatos do repositório em evidência conversacional.

### CoT criterial e Regra da Estufa

A [issue #64](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/64) preserva literalmente:

> “CoT Evaluation Requirement: MUST evaluate specs item-by-item explicitly before scoring.”

O prompt atual de Pesquisa de Preços preserva a “Regra da Estufa”: comparação individual de componentes, separação entre requisitos essenciais e acessórios e avaliação de dimensões maiores ou materiais equivalentes/superiores (`backend/app/skills/pesquisa_precos_skill.md:106-110`).

A spec atual substitui a exigência de expor Chain-of-Thought privado por rationale estruturado e auditável: dimensões, evidências, discrepâncias, score e itens utilizáveis; direção de preço não entra na comparabilidade (`docs/architecture/comparar_candidato_spec.md:27-44`). Assim, o conhecimento criterial foi preservado, mas a forma correta atual é **raciocínio estruturado verificável**, não CoT privado.

### Quatro prompts legados e migração parcial do conhecimento

O legado identifica exatamente quatro micro-skills, tanto no orquestrador quanto no documento de workflow:

1. `analisar_escopo` — perímetro, inclusões/exclusões e localidade;
2. `extrair_precos` — valores, quantitativos, unidades, regime e vigência;
3. `comparar_specs` — cost drivers, SLAs, certificações, garantias e divergências;
4. `avaliar_compatibilidade` — síntese ALTA/MÉDIA/BAIXA.

Fontes: `backend/app/skills/pesquisa_mercado.md:18-21`, `backend/app/skills/_registry.yaml:9-27` e `docs/architecture/legacy_workflow.md:50-57`.

O mapeamento documental recuperável é parcial, porém explícito:

- #64 diz que `extrair_tabela_de_precos_skill` substitui/absorve `extrair_precos` e `extrair_especificacoes`;
- #64 diz que `comparar_candidato_skill` substitui `comparar_itens` e deve comparar item a item antes do score;
- o prompt atual preserva extração sem inferência, cascata documental, comparabilidade criterial e síntese para relatório (`backend/app/skills/pesquisa_precos_skill.md`);
- a arquitetura atual separa fato (`PriceObservation`), comparabilidade e inclusão estatística, em vez de conservar o veredito único ALTA/MÉDIA/BAIXA como autoridade.

Portanto, **parte do conhecimento dos quatro prompts foi levada ao fluxo atual**, mas não encontrei evidência conversacional nem documental de um mapeamento 1:1 completo dos quatro prompts para um único prompt moderno.

### Objetivos de pesquisa, expansão e parada

O estado normativo atual está preservado em ADR-012, issue #99 e no prompt:

- objetivos `neutral`, `upper-oriented`, `lower-oriented`, `bounded` e `exploratory` orientam busca/metodologia, sem mudar validade nem ocultar evidência contrária;
- alvo de 5 observações diretamente comparáveis e mínimo de 3;
- 3 ou 4 permitem relatório com limitação explícita;
- abaixo de 3, expansão bounded e pedido de direção somente após `input_required`/esgotamento razoável;
- preferência por preços homologados antes de estimados oficiais publicados.

Fontes: `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md`, issue [#99](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/99) e `backend/app/skills/pesquisa_precos_skill.md:12-18,31-42,115-122`.

Esses artefatos não preservam a fórmula antiga de geração de queries por objetivo, sequência de sinônimos ou número de candidatos por objeto.

### Tipos de contratação

A matriz está preservada documentalmente em #64/#66:

| Tipo | Regra preservada |
|---|---|
| Bem simples / Serviço / Serviço DEMO | Itens independentes; comparar item a item. |
| Engenharia simples padronizada / Obra padronizada | Fora do foco; skip por SINAPI/EMOP. |
| Engenharia complexa, não padronizada e mista | Tratar como Contratação Integrada. |
| Contratação Integrada | Comparar o todo/frentes; item individual só é reutilizável quando seu escopo não foi fundido ou ampliado materialmente. |

A issue [#66](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/66) também preserva o espectro 90/70/40/20/0 e três camadas de conhecimento de domínio. Não foi localizado um tratamento separado e autoritativo para “Agregada”; ela permanece uma lacuna terminológica/histórica.

### Memória e conhecimento procedural

O desenho antigo em #64 previa memória no Workspace, `salvar_aprendizado`, aproximadamente 15 avaliações antes de HITL e três camadas: classificação de objeto, evolução de especificações e padrões de documentos de contratação.

O estado atual evoluiu isso:

- ADR-015 separa Research Finding, Learning Proposal não bloqueante e Experiential Memory confirmada;
- memória continua texto livre, com metadados mínimos de ciclo, escopo, proveniência e supersessão;
- issue #71 torna “~15 candidatos” uma heurística configurável, não um limite universal, e prioriza gatilhos de estado;
- issue #126 proíbe reintroduzir prompts/scores da pré-triagem como autoridade da política de aprendizado.

Fontes: `docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md`, issues [#71](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/71) e [#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126).

## Lacunas remanescentes

- conversa original com a construção concreta das queries por objetivo;
- listas e ordem de keywords/sinônimos, incluindo regras de ampliação;
- diferença histórica exata entre buscar “mais”, “menos” e “dentro da faixa”;
- números de candidatos e critérios de parada por objetivo e por tipo;
- formulação conversacional completa de requisito essencial/acessório e superior/equivalente;
- fronteira original entre Contratação Integrada e “Agregada”;
- mapeamento conversacional dos quatro prompts antigos para o prompt atual;
- política final para converter um achado em Learning Proposal/Experiential Memory;
- acesso a conversas anteriores aos 50 itens recentes não arquivados que o app expôs.

## Veredito final

**Não foi encontrada evidência conversacional adicional material além do que o Luna já havia recuperado.** A auditoria independente aumentou a precisão de atribuição e confirmou a cobertura da conversa compartilhada por uma segunda superfície. O confronto documental posterior encontrou preservação forte do requisito criterial, da Regra da Estufa, da matriz por tipo, do quórum 5/3 e das quatro micro-skills legadas; porém as heurísticas históricas detalhadas de queries, expansão e parada continuam não recuperadas como decisão conversacional do usuário.
