# Histórico — estabilização do Maestro e redesenho da Pesquisa de Preços

`status`: HISTORICAL / SUPERSEDED
`archived`: 2026-11-13

Estes checkpoints descrevem o estado em que cada etapa foi executada.
Menções a “próximo passo”, “não implementado”, “sem deploy”, branches ou testes
ainda em andamento não são instruções atuais. O estado vigente está no
[único handoff atual](../handoffs/wave2-final-handoff.md). As pesquisas datadas
citadas abaixo preservam evidência, sem substituir ADRs/specs aceitas.

## Implementação autorizada em andamento — 2026-11-12

O usuário aprovou a arquitetura por ferramenta e pediu implementação, testes e
documentação completos, permitindo subagentes do mesmo modelo. `/ask-matt` foi
lido: neste estágio o fluxo é implementação/TDD/revisão, sem nova entrevista.
A aprovação supersede o estado de proposta não aceita nas seções históricas
abaixo; não autoriza agrupar os patches candidatos em um merge indiscriminado.

Branch atual `codex/price-research-source-admission`, base `07945e9`, na mesma
worktree de estabilização. Fonte/admissão/consulta/filho têm testes públicos
iniciais verdes (10 testes); o catálogo já não expõe os dois inferenciadores
antigos. Alvos/populações/migração `f176c3d4e5f6` foram implementados por subagente
e verificaram 68 testes, 1 skip histórico. Leitura documental durável e integração
de relatório/UI estão sendo integradas; ainda não há aceite da pesquisa completa.
Nada foi publicado no Railway nem integrado à main nesta implementação.

Próximos passos obrigatórios: concluir comprovante durável da expansão homologada,
admissão/leitura/relatório por alvo e UI; migrar regressões dos contratos retirados;
revisar ADRs/specs/glossário; bateria completa, revisão Standards/Spec e aceite DEV
sem alterar providers/configuração nem interromper turno em execução.

### Checkpoint — regressões legadas migradas para o contrato canônico — 2026-11-12

A suíte completa anterior terminou com 5 falhas, todas em testes que ainda esperavam
contratos retirados: três relatórios sem alvo referencial confirmado e dois testes do
`extrair_tabela_de_precos`. Os relatórios foram migrados para revisão/alvo confirmado
(`rev-1:scope`) e o teste do inferenciador aposentado foi removido; catálogo, filho e
idempotência do novo caminho já possuem regressões próprias. Revalidação focada: 5/5
testes verdes. Próximo passo: bateria backend/frontend completa, `diff --check`, revisão
Standards/Spec e somente então validação DEV/integração autorizada.

### Checkpoint — validação local completa antes da revisão — 2026-11-12

A implementação atual passou a suíte backend completa (1555 passed, 11 skipped),
a suíte frontend completa (40 arquivos / 439 testes) e `npm run build`. O
`git diff --check` também passou; os únicos avisos são de conversão LF/CRLF.
A inspeção arquitetural local confirmou que os adapters protegidos não acessam
Workspace ORM/PNCP diretamente, o caminho fonte/admissão não contém `RouterLLM`,
`extrair_tabela_de_precos` e `comparar_candidato` não pertencem ao catálogo
canônico, `source_ref`/`passage_ids` permanecem vinculados à versão documental e
as migrações são aditivas sem reclassificação de avaliações históricas. Para um
alvo confirmado, quantidade e esgotamento da busca homologada são recuperados do
Referencial/receipt persistido, ignorando flags livres do chamador. O relatório
LLM continua limitado à prosa auxiliar; amostra, cálculos, suficiência e exports
são determinísticos.

Próximo gate: revisão independente Standards + Spec do working tree contra
`07945e9`. Só corrigir achados acionáveis; se a revisão ficar limpa, atualizar
este handoff com o resultado final antes de integrar/publicar.

### Checkpoint — achados de revisão corrigidos e contrato público simplificado — 2026-11-12

A revisão Spec encontrou três falhas de fronteira: comparabilidade nova sem alvo
confirmado, política corrente ainda influenciável por quantidade/esgotamento livres
e `passage_id` fabricável a partir de offsets válidos. As três foram corrigidas na
origem: alvo confirmado obrigatório para novas avaliações/congelamentos, quantidade
e esgotamento derivados de Referencial/receipts persistidos, e passages emitidos com
receipt opaco persistente validado pelo servidor. O frontend e as APIs atuais deixaram
de enviar quantidade livre; quantidade desconhecida no Referencial permanece
desconhecida. Regressões focadas: backend 137/137 e frontend 17/17 verdes.

Validação final após esses ajustes: backend completo **1558 passed / 12 skipped**;
frontend completo **40 arquivos / 439 testes**; `npm run build` verde; e
`git diff --check` sem erros (somente avisos LF/CRLF). A revisão Standards
independente terminou sem achados acionáveis. Os quatro testes legados encontrados
na primeira repetição da suíte completa foram migrados para criar/usar Referencial
e alvo confirmados, preservando o objetivo original dos testes; a repetição completa
posterior ficou verde.

Gate local concluído. Próximo passo: integração autorizada na `main` e validação
no Railway DEV, preservando providers, credenciais, dados e configuração de recursos.

### Checkpoint — resposta final do Maestro passa a ser durável no servidor — 2026-11-12

Foi confirmada uma falha independente de persistência: após desconexão do navegador/SSE,
o turno AGY podia continuar e concluir com atividade e resultados duráveis, mas a resposta
final do assistente dependia do PUT posterior do frontend e podia desaparecer do histórico.
O servidor agora acumula eventos `MESSAGE`, persiste a resposta concluída por `turn_id`
antes de finalizar o turno e preserva/reconcilia essa linha contra snapshots obsoletos do
navegador. A fronteira `AgentInputContext`/`AgentEventType` e a conversa canônica do AGY
permanecem inalteradas.

Validação final desta correção: os conjuntos de endpoints de workspace/conversas passaram
55 testes (9 skips); steering não dependente da incompatibilidade local do SDK passou
7 testes; `git diff --check` passou. Quatro testes
de runtime AGY continuam falhando antes de instanciar o agente porque o SDK instalado não
expõe `google.antigravity.types.AgentBehavior`; os arquivos/caminhos desses testes não
foram alterados por este patch.

## HISTÓRICO / SUPERSEDED — arquitetura concreta solicitada — proposta para discussão — 2026-11-12

O usuário pediu desenho completo por ferramenta antes de implementar. A proposta
recomendada está em
[redesenho das ferramentas de Pesquisa de Preços](../architecture/price_research_tools_redesign_proposal.md),
À época desta seção, ela ainda estava NÃO IMPLEMENTADA/NÃO ACEITA. Esse estado foi
superseded pela aprovação registrada no topo deste handoff e pela ADR-005 aceita.

Propõe retirar `extrair_tabela_de_precos` e `comparar_candidato` do catálogo desse
fluxo e expor admissão sem inferência (`registrar_observacao_preco`) e consulta
compacta (`consultar_pesquisa_precos`). Completa referências/paginação da leitura,
vínculo da comparabilidade com item alvo e coerência da população/relatório.
Principal e filho usam o mesmo caminho. A falta do vínculo explícito por item
foi observada no código, mas não é causa comprovada da falha dos elevadores.
Não executar o desenho por inferência desta documentação; apresentar/discutir a
mudança da ADR-005 primeiro. Sem código, testes de provider ou deploy nesta etapa.

## HISTÓRICO / SUPERSEDED — revisão das ADRs — preservar a fronteira de extração vigente — 2026-11-12

A pedido do usuário, a ADR-005 foi conferida integralmente junto às ADRs 006,
008, 009, 012 e 014 e à issue #167. A ADR-005 prevê explicitamente inferência
estruturada dentro dos módulos de extração, com fallback JSON. A ADR-009 mantém
o AGY como orquestrador, mas não proíbe uma inferência especializada na ferramenta.
Portanto, a proposta preliminar abaixo de transferir toda a extração ao Maestro
é uma alternativa arquitetural ainda não aprovada, não a restauração do contrato
existente. Fica suspensa como recomendação de implementação.

O caminho principal `RouterLLM.with_structured_output` não está implementado no
Router: a ferramenta cai no fallback permitido pela ADR. Isso é uma lacuna de
capacidade a avaliar, não prova de que a extração especializada viola a arquitetura.
O prazo total e o contrato de dados incompletos continuam sendo os bloqueios de
execução observados. Prioridade proposta: corrigir/validar a extração dentro da
fronteira vigente antes de trocar sua responsabilidade.

A #167 decide por evals se e como substituir o verificador permissivo, preservando
sua interface. O verificador é chamado depois da inferência e do parsing, logo
não corrige diretamente os timeouts ou a rejeição de unidade nula. Pode reduzir
citações de outra fonte; não garante que cada valor/unidade corresponde
semanticamente à citação, explicitamente fora do escopo da issue. Não tratar #167
e mudança de autoria da extração como alternativas equivalentes.

A pesquisa externa solicitada pelo usuário comparou chamada LLM encapsulada,
interpretação pelo principal e delegação nativa. Os três padrões são documentados;
MCP não exige determinismo. A decisão adaptativa é coerente com a ADR-006, mas
isso não invalida a extração da ADR-005 nem prova a correção dos casos falhos.
Nenhum código/ADR/deploy foi alterado nesta pesquisa. Evidência e alternativas:
[padrões de extração e orquestração](../research/2026-11-12-extraction-agent-orchestration-patterns.md).

## HISTÓRICO / SUPERSEDED — extração — comparação de fonte concluída; proposta antes de implementar — 2026-11-12

> Proposta preliminar suspensa pela revisão das ADRs acima. As evidências da
> comparação permanecem válidas; não há autorização para alterar a ADR-005.

O usuário exige que mudanças sejam explicadas antes de aplicadas. Esta etapa foi
somente de leitura e documentação. No replay, o candidato 5347/`contrato__4`
falhou na extração, embora o OCR preservado tenha apenas 1.914 caracteres em uma
página. A seleção reconstruída tem 2.038 caracteres, sem trechos omitidos, e
preserva R$3.200/mês, R$38.400/ano, R$96.000/30 meses e dois elevadores. Falta de
RAG ou excesso de texto não explica esse caso. A resposta interna completa não
foi persistida, portanto não atribuir um motivo específico ao `unidade: null`.

Uma tentativa posterior associou ao mesmo candidato R$280/R$385 de outra fonte;
a origem da inconsistência (interpretação ou atribuição) segue não isolada.
Nada foi persistido por essa tentativa. A #167 foi relida: verificação de citação
é placeholder permissivo e a própria issue exige evals antes da substituição.

Proposta apresentada, ainda sem implementação: interpretação pelo Maestro/AGY e
registro de fatos estruturados em ferramenta determinística vinculada à fonte,
reutilizando a admissão existente. Avaliar conferência de fonte/citação com esse
caso real e OCR antes de habilitar a fronteira; retirar a inferência interna
obrigatória somente com evidência. Não adicionar nova camada de retries nem
implementar RAG por inferência. Evidência detalhada no diagnóstico abaixo.

## HISTÓRICO / SUPERSEDED — extração — correção local de tolerância e revisão de premissas — 2026-11-12

O usuário autorizou trabalhar na extração e reforçou que a causa-raiz pode estar
no desenho e nas premissas do fluxo. Há um patch local, ainda sem deploy, que
preserva `unidade` desconhecida como null no resultado extraído. O caso existente
de admissão continua exigindo unidade para criar PriceObservation e devolve um
aviso por item; assim, um item incompleto deixa de descartar outros itens válidos.
Dois testes com PDF real, Router e saída simulada falharam antes e passaram depois;
57 testes afetados passaram. Isso prova tolerância a resultados incompletos,
não uma Pesquisa de Preços completa nem recuperação da unidade que faltou.

A chamada interna recebe no máximo 15 mil caracteres selecionados da fonte.
Próxima investigação delimitada: comparar PDF original, seleção efetiva e resposta
nos casos falhos. Questionar se a seleção preserva cabeçalhos/unidades/relações e
se a fronteira de extração/inferência deve ser simplificada. RAG permanece uma
possibilidade a avaliar, não uma causa estabelecida ou implementação autorizada
por inferência. O heartbeat continua pausado; não houve novo teste com provider.

## Pesquisa de Preços — política de falhas e unidade do score — 2026-11-12

Este registro atualiza o estado operacional dos diagnósticos datados abaixo:
DEV já recebeu AGY 0.1.23 e os patches da branch de estabilização. Os registros
anteriores de upgrade sem deploy são históricos. Os patches além da RAM seguem
candidatos até a validação da pesquisa completa.

Dois defeitos concretos foram isolados. `566ea3d` distingue o deadline local da
operação de um timeout reportado pelo provedor; só o primeiro deixa de afetar o
circuit breaker compartilhado. `8445167` explicita `score_percent` (0 a 100) no
contrato da ferramenta. O replay real tinha justificativas de comparabilidade
alta salvas como 0.90/0.85, que a política classificava como menos de 1%.

O turno `2c8c6192cbcf4fc49654bf811c7a4177` chegou a `waiting_for_input`, com
pedido de decisão às 10:16:20 (São Paulo). Não era prova de inferência ainda
rodando. Nenhum score antigo foi corrigido retroativamente. Configuração e
credenciais dos providers permanecem as armazenadas; só Nemotron está ativo.

Testes específicos reproduziram as falhas antes das correções e passaram depois.
Deploy DEV `865b3bb0-50c0-4fa3-a18d-441a9897fa21` confirmado SUCCESS.
Nova conversa criada pela UI: `800c82a7-17da-4b9b-af07-a5aee718d846`; turno
`0aac121c00a64badaa582e7236962d6d`, iniciado às 14:06:23 (São Paulo), executando
com Nemotron. O turno chegou a `waiting_for_input` às 14:20:53: nenhum preço novo
foi persistido e não houve chamada de comparabilidade. Das 31 chamadas LLM,
19 tiveram sucesso, 11 venceram o deadline local de 30 s e uma recebeu 503 da
NVIDIA. Não houve skip por circuito; a instância permaneceu ativa. Logs também
revelaram `unidade: null` rejeitada pelo schema da extração. A escala percentual
continua sem validação comportamental real. Acompanhamento pausado após o
desfecho. Próxima etapa: corrigir/validar a fronteira da extração com o payload
capturado, preservando dados desconhecidos e os critérios de elegibilidade. Os
fixes desta rodada permanecem na branch; não houve integração à main. Evidência e limites:
[política de falhas e contrato percentual](../research/2026-11-12-maestro-failure-policy-and-score-contract.md).

## Pesquisa de Preços — diagnóstico pós-3664201 — 2026-11-12

O replay real no DEV confirmou que `3664201` eliminou o loop antigo em que o
prompt USER/DONE era confundido com resposta terminal: houve inferência do
provider, reasoning e chamadas reais de ferramentas. A execução, porém, foi
interrompida durante `ler_documento`. O audit log do Railway encerrou a dúvida
sobre a causa: às 03:37:11Z houve `Deployment.restarted` iniciado por `CLI Agent`
(`caller=codex`) sobre o próprio deployment. Portanto, aquele reinício não é
evidência de OOM, healthcheck, OCR ou crash espontâneo do app. A documentação do
Railway também confirma que o healthcheck configurado não faz monitoramento
contínuo depois que o deployment entra no ar.

A interrupção revelou dois bugs independentes. Primeiro, a imagem instalava
`tesseract-ocr` sem `tesseract-ocr-por`, embora o fallback local exigisse
`lang="por"`; o container DEV confirmou apenas `eng` e `osd`. A branch passa a
instalar português e o runtime usa `por` quando disponível, com fallback para
`eng`. Segundo, os controles de turno são intencionalmente process-local: após
restart, um `WorkspaceTurn` persistido como `running` ficava órfão e podia manter
o lease/conversa bloqueados. O startup agora reconcilia estados ativos órfãos
como `failed`, registra `completed_at` e remove os leases correspondentes.

Os dois regressions foram escritos vermelhos antes dos patches e depois ficaram
verdes. A bateria afetada passou com 74 testes e 5 skips. Ainda falta a prova
final: publicar este estado no DEV e repetir uma Pesquisa de Preços completa com
Nemotron sem restart/redeploy durante o turno. Só depois desse replay limpo se
pode atribuir qualquer falha remanescente ao fluxo de pesquisa.

## AGY 0.1.23 — atualização isolada, sem deploy — 2026-11-11

Usuário pediu atualizar o AGY como primeira variável do diagnóstico da falha de
Pesquisa de Preços. Branch `codex/upgrade-agy-sdk`, a partir do commit observado
no DEV `a72bfa6bac54f6e7bcacfd384bba8c0d386c10ad`; sem merge/push/deploy nesta
etapa. DEV continua em 0.1.8. A branch anterior de diagnóstico e a `main` local,
com trabalho do usuário, foram preservadas.

Backend fixa 0.1.23 e usa o construtor nativo para continuação/compactação,
removendo a cópia manual do construtor 0.1.8. Orçamentos permanecem 50 mil no
Maestro/preparação e 4 mil no probe. Migração para `CompactionConfig`, turnos
interativos explícitos e nome canônico de delegação. A publicação de raciocínio
evita sobreposição entre ponte e thinking nativo, preservando a barreira de
publicação antes de ferramentas. Fixture de sessão pai/filho agora usa ferramenta
efetivamente admitida no filho, sem ampliar ferramentas do produto.

Validação: 264 testes distintos passaram: bateria de 119 de SDK/harness/ponte/
probe/fronteira, 144 de preparação/investigações e um caso adicional de thinking
nativo sem texto da ponte. Rechecagens focadas também passaram. Controle em processos separados gravou conversa sintética
com 0.1.8 e retomou o mesmo ID/storage com 0.1.23, verificando o turno e a resposta
anteriores. `pip check` do ambiente isolado passou. Inferência dos testes é falsa;
não houve nova Pesquisa de Preços ou alteração de provider no Railway.

O replay capturado da água continua vermelho com 50 mil: o SDK 0.1.23 informa
base fixa estimada em ~75.370 tokens e checkpoint que não cabe no limite. Mesma
carga, mudando somente o limite para 100 mil, passou diretamente no SDK e pela
ponte (cinco ferramentas e resposta sintética). Esse limite maior foi somente
controle local, não configuração aplicada ao app. Não apresentar atualização
como correção comprovada da Pesquisa de Preços.

Próxima decisão: orçamento/carga de contexto e momento de publicar no DEV. Não
incorporar silenciosamente redução de diretório/payload da outra branch nem
alterar providers/credenciais. Evidência, comandos e limitações:
[atualização isolada do SDK](../research/2026-11-11-agy-sdk-upgrade.md).
