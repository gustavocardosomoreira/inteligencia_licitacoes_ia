# Auditoria de responsabilidades entre app e AGY

Data: 2026-11-14. Base examinada: `32f1f5222725f06aa5e44c4af69a89aac9db8526`,
branch `codex/issue-188-research-resumption`, publicada em DEV.
Auditoria estática do backend/frontend e das referências de chamada; sem novas
chamadas a modelos, alteração de implementação, configuração ou deployment.

## Critério

ADR-001, ADR-006 e ADR-009 atribuem planejamento, ferramentas, trajetórias e
contexto conversacional ao Maestro/AGY. O app possui os dados de domínio,
autorização, admissão de evidência, aritmética e projeção pública da atividade.
ADR-012 também contém políticas de amostra e preferência por homologados:
essas políticas não são automaticamente bugs nem funções que o SDK resolverá.

O problema procurado é o app inferir ou comandar a execução do agente por uma
segunda máquina de controle. Os itens abaixo não são novas causas-raiz comprovadas
do travamento de 50 minutos. Diferencio reprodução existente, comportamento
visível no código e acoplamento que pode ter justificativa.

## A. Controle do turno e de sua conclusão

### 1. Texto intermediário interpretado como fim de execução — reproduzido

- `backend/app/services/maestro_agent.py:1879`: considera `TEXT_RESPONSE` um
  candidato a fim do turno, inclusive para decidir a fronteira de steering.
- `:1930`: `TEXT_RESPONSE/DONE` equivale a conclusão principal, mesmo com
  ferramentas subsequentes no stream do SDK.
- `:1940`: obrigações pendentes interrompem a leitura e geram continuação.
- `:2074`: novo `agent.chat(recovery_prompt)` é enviado.

O teste diagnóstico local `backend/tests/test_probe_188_continuation.py` já
reproduziu uma resposta com texto + ferramenta: a ferramenta executou, mas seu
evento não foi publicado pelo app. O SDK drena internamente o stream ainda ativo
antes de enviar a continuação. Isso prova a perda de projeção nesse caminho;
não prova sozinho toda a duração/travamento observado no Railway.

### 2. Chamada de ferramenta usada como prova de obrigação cumprida — código

- `maestro_agent.py:1122`: ledger de IDs de chamadas realizadas.
- `:1353`: uma entrada `TOOL_CALL` já alimenta esse ledger.
- `:1281`: callback também registra a chamada antes de considerar seu status.
- `:1157`: obrigação de síntese verifica somente contagem de chamadas.

Uma tentativa registrada não demonstra admissão/persistência de uma síntese.
Mesmo um resultado com erro pode satisfazer essa contagem. A ferramenta possui
resultado canônico com IDs em `backend/app/domain/tools.py:712`; o controle de
conclusão não verifica esse resultado. É uma inconsistência observável por
inspeção, ainda sem reprodução adicional de ponta a ponta nesta auditoria.

### 3. Recuperação e continuação controladas por loop externo — código

- `maestro_agent.py:1134`, `:1174`: interpreta obrigações e escreve nova instrução.
- `:1739`, `:1760`: loops externos de consumo e recuperação.
- `:1794`: ao esgotar o stream, decide continuar por obrigações/steering.
- `:1818`, `:1830`: tratamento próprio de validação HITL, saída vazia e erro do SDK.
- `:1965`: contadores próprios de recuperação/continuação (limites 3 e 6).
- `:2016`: cancelamento da resposta; `:2028`: espera por conexão privada ociosa;
  `:2040`: fecha/reabre agente persistido; `:2074`: envia outra instrução.

Esse é o núcleo do segundo controlador. Recuperar erro, atender steering e exigir
persistência têm objetivos legítimos; não devem ser apagados em bloco. O problema
reproduzido do item 1 ocorre dentro desse mecanismo.

### 4. Consulta cria investigação e ativa obrigação de execução — código

- `backend/app/domain/tools.py:1716`: consultar progresso também chama
  `_ensure_price_research_investigation` (`:204`).
- `:239`: callbacks atualizam a atribuição da investigação/capability.
- `maestro_agent.py:1157`: essa atribuição ativa a síntese obrigatória no loop.

Criar uma investigação durável pode ser necessário. O acoplamento é uma operação
aparentemente de leitura alterar implicitamente o que o controlador passa a exigir
do agente. Não é motivo para remover o registro canônico.

## B. Estratégia de pesquisa codificada nas operações

### 5. Meta numérica vira bloqueio de busca e limite da amostra — código/política

- `backend/app/services/price_evidence_service.py:39`, `:76`: padrão 5/meta e 3/mínimo.
- `:1705`, `:1717`: progresso deriva dessa política.
- `backend/app/price_research/cases.py:1332`: ao atingir a meta,
  `buscar_evidencias_preco` retorna `phase=complete` sem executar nova busca.
- `:577`: estado compacto classifica alvo como `satisfied`.
- `backend/app/skills/pesquisa_precos_skill.md`: orienta parar exploração do alvo
  satisfeito, permitindo reabertura por instrução explícita/materialidade.
- `price_evidence_service.py:1479`: seleção primária também limita a amostra à
  meta e marca excedentes como `outside_primary_target`.

A política de cinco existe na ADR-012, portanto não é invenção isolada do patch.
O risco é transformar um padrão em impedimento operacional para pedido diferente
do usuário. O modelo ainda dispõe de `buscar_pncp`: não é proibição global de
pesquisar. Amostra estatística, meta de pesquisa e permissão para buscar são
responsabilidades distintas que hoje compartilham essa política.

### 6. Ferramenta decide fases e esgotamento da pesquisa — código/política

- `backend/app/domain/tools.py:1645`: `buscar_evidencias_preco` expõe fluxo
  homologados primeiro.
- `backend/app/price_research/cases.py:1292`: implementa esse fluxo.
- `:1402`: infere esgotamento da rota por quantidade retornada e ausência de erros.
- `:1392`: filtra candidatos já observados, sem recorte por alvo nesse filtro.
- `:1407`: combina isso com ausência de candidatos para marcar esgotamento.
- `:1421`: retém fallback estimado e indica a próxima ação.
- `:1439`: executa a fase estimada automaticamente após essa condição.
- `price_evidence_service.py:1458`, `:1502`: elegibilidade de estimados na
  população padrão também depende do estado de esgotamento.
- `:1724`: projeção recomenda continuar ou pedir direção com base nessas condições.

Preferir homologados é decisão de produto registrada na ADR-012. Já inferir o
esgotamento de uma pesquisa ampla a partir de uma consulta limitada e escolher
sua próxima etapa embute estratégia no código. Isso não é o mesmo defeito de
stream do item 1 e requer reconciliar política e autonomia antes de alterar.

## C. Observação do SDK e autoria do histórico

### 7. Observação com interceptação de estruturas privadas — acoplamento

- `maestro_agent.py:436`: `_LocalToolCompletionStrategy` substitui
  `connection._processor._send_tool_results` (`:479`).
- `:1277`, `:1315`, `:1465`: reconcilia resultados locais e eventos do SDK.
- `:1373`, `:1396`, `:1494`: combina reasoning do bridge, passos nativos e fila
  de publicação do app; evita duplicação e preserva atribuição.
- `:2028`, `:2046`: recuperação inspeciona `_connection`, `_strategy`, `_save_dir`.
- `backend/app/llm/router_bridge.py:465`: recompõe extensões de reasoning
  descartadas pelo harness, inclusive fallback por ordem (`:499`).

São adaptações de compatibilidade/observabilidade, não necessariamente um segundo
planejador. Há justificativas documentadas para a versão 0.1.23. Mesmo assim, o
uso de privados e múltiplos canais aumenta a fragilidade. Não há evidência nesta
auditoria para simplesmente remover cada adaptação.

### 8. Browser e backend escrevem a mesma resposta — código/evidência observada

- `frontend/src/adapters/MaestroRuntimeAdapter.js:1535`: erro de transporte vira
  conteúdo de mensagem do assistente com status local completo.
- `:1547`, `:1580`: o `finally` salva snapshot do chat mesmo após desconexão.
- `:925`: envio de histórico inteiro por PUT.
- `backend/app/api/workspace_endpoints.py:2477`: backend também persiste a
  resposta principal, mas ao encerrar com sucesso.
- `backend/app/workspace_core/service.py:1780`: aceita o snapshot do browser.
- `:1814`, `:1846`: já protege respostas canônicas existentes por `turn_id`.

Essa proteção impede um snapshot tardio de regredir uma resposta já salva pelo
servidor, mas não resolve o intervalo em que essa resposta ainda não existe.
O reteste mostrou texto `Erro: network error` persistido enquanto o turno seguia
running. A origem da queda aos 15 minutos não foi determinada. Isso é conflito
de autoria/projeção no app; não atribuo a desconexão ao AGY.

## D. Outros pontos examinados, sem equipará-los ao defeito demonstrado

### 9. Preparação da tela inicial — outro loop de validação

`backend/app/entry_preparation/agent.py:360` chama AGY até quatro vezes e,
sem publicação, manda corrigir campos da ferramenta (`:374`), mesmo que o motivo
seja ausência de chamada. A validação determinística é legítima. Aqui o código
consome o stream até o fim (`:365`), portanto não reproduz a interrupção prematura
do Maestro. É um fluxo separado, com a mesma duplicação parcial de controle.

### 10. Heurísticas de linguagem para preparar trajetórias

`maestro_agent.py:141`, `:184`, `:2289`, `:2296` reconhecem palavras como
aprofundar/continuar/revisão independente e escolhem intent de trajetória antes
da execução. `:923` suporta rota de resume por adapter; `:2677` cria sucessora
quando resume fica indisponível. Nenhuma injeção concreta de
`trajectory_continuation_adapter` foi encontrada em `backend/app`.
Há sobreposição potencial com decisão do Maestro, mas preparar identidade e
checkpoint não prova que o código force o lançamento de filho. O hook atual
não impõe ordem ampla/profunda nem orçamento de filhos.

### 11. Síntese auxiliar do relatório fora do AGY

`backend/app/services/report_service.py:535` chama `gerar_sintese_maestro`, que
usa diretamente `self.maestro_service.llm.ainvoke` (`:416`). É alcançável pelo
fluxo de relatório. O nome mistura papéis, mas a operação é geração de prosa
auxiliar em chamada única, com fallback factual (`:449`), não pesquisa nem loop
de ferramentas. Não há base para chamá-la de causa do travamento da pesquisa.

## Exclusões e controles necessários

- `services/cross_examiner.py` e `services/hitl_aggregate.py` ainda têm caminhos
  antigos `llm.chat`; referências encontradas apenas nas definições/testes, não
  no fluxo ativo de `backend/app`. Legado para limpeza, não causa ativa demonstrada.
- O veto terminal de #188 e a sequência ampla/filho rígida de versões anteriores
  não estão presentes nessa base; não foram contados como problemas atuais.
- Ferramentas de leitura/registro não executam a antiga inferência LLM oculta:
  `domain/tools.py:1303` retorna texto para interpretação pelo AGY.
- Autorização, ferramentas com sessões curtas, observações/comparabilidade,
  transformações aritméticas, admissão de Findings e revisões são funções do app.
- `conversation_lease.py:107` mantém execução independente do assinante SSE;
  desconectar a página não deve cancelar a pesquisa.
- RouterLLM mantém retries/fallback/circuito de provider conforme ADR-009.
  Isso é política de transporte, distinta de reenviar instruções ao agente.
- Compactação é configurada no SDK (`maestro_agent.py:1604`), não há compactador
  paralelo implementado pelo app nesse caminho. Atividade pública não é replay
  do histórico para o modelo.

## Direção proposta, sem implementação

Prioridade: corrigir o contrato de consumo/conclusão do SDK e verificar sucesso
canônico de escrita, mantendo ferramentas de persistência. Depois resolver a
autoria da resposta no backend. Separadamente, reconciliar as políticas da
ADR-012 com busca adaptativa e objetivos do usuário. Não remover proteções,
introduzir outro harness ou reescrever todas as áreas por associação.
