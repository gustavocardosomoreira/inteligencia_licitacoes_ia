# Wave 2 — final post-merge handoff

`updated`: 2026-11-12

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

## #183 — concluída e integrada — 2026-11-10

A #183 foi aprovada pelo usuário, integrada à `main` no merge `6292e07`
(`Merge issue #183 redesign`) e encerrada no GitHub. A branch antiga
`codex/issue-183-item-fidelity` e o worktree de reconstrução foram removidos;
a branch publicada `codex/issue-183-redesign` permanece apenas como histórico remoto.
Os registros abaixo de “sem merge/deploy”, worktrees e checkpoints descrevem o estado
da implementação no momento em que foram escritos e não representam pendência atual.
Não houve deploy desta conclusão.

## #183 — entrada e revisão no mesmo formulário — 2026-11-10

Por aprovação explícita do usuário, a apresentação em duas telas foi substituída
por transição no mesmo formulário: o campo de necessidade passa a mostrar o objeto
organizado, anexos permanecem abaixo e a revisão expande com animação. Rodapé
conserva modalidade, acrescenta economicidade em Preços e passa à confirmação.
Workspaces recentes permanecem abaixo. O título Objeto usa 14 px. Ajustes à IA
ficam em campo aberto sob demanda pelo botão junto ao objeto. Pontos para conferir
ficam antes dos itens/termos quando presentes.

MUI Data Grid oferece edição de células, texto multilinha, Escape/Tab, validação
de quantidade, checkbox de participação e lixeira. Identidades internas e números
hierárquicos são preservados. Altura limitada e paginação dão acesso a 220 itens
sem estender toda a página. Confirmar conclui a edição ativa e bloqueia valor
inválido. Consentimento de bases oficiais continua no diálogo existente.

Termos permanecem recolhidos, com Atualizar termos e indicação contextual Revisar
após mudar objeto ou descrições/composição dos itens incluídos. Quantidade/unidade
isoladas não geram aviso. Revisão manual também resolve a pendência; confirmação
pendente abre e foca essa seção. O turno existente aceita `search_terms_only`:
o backend aplica só os termos publicados à proposta humana e valida o resultado,
preservando os demais campos. Falha conserva edições para retry/revisão manual.
Nenhum prompt de sistema ou configuração de inferência mudou. O texto original
continua preservado internamente como fonte. O usuário adiou explicitamente
suporte de itens no backend de Benchmarking; esse contrato permanece sem tabela.

Validação isolada: 426 testes frontend na suíte completa e 46 da Home na rodada
final, 94 testes backend afetados, build e lint passaram. Oito E2Es exercitam
320/1440 px, upload e erros, continuidade do campo, termos, Benchmarking, 220 itens
e confirmação com célula ativa válida/inválida. Capturas inspecionadas. Esses
testes interceptam APIs/fazem fake de inferência e não comprovam qualidade semântica
dos novos termos. Fontes canônicas e notebook atualizados. A entrega final foi integrada à `main`
no merge `6292e07`; os testes desta seção registram a validação anterior à integração.

## #183 — planilha integrada ao campo de necessidade — 2026-11-10

Decisão de UX atual substitui a faixa azul/amarela descrita abaixo e na spec
anterior: importação no canto inferior direito do campo de texto, nome/estado
da tabela no mesmo canto, erro específico abaixo, formato em ajuda por mouse,
teclado ou toque. Arrastar/soltar fica restrito ao alvo ao redor do botão;
PDF solto ali orienta a usar “Anexar”. O textarea continua redimensionável.
A regra de 15 itens aparece quando a tabela é necessária. A spec consolidada
e o notebook registram a substituição. Na worktree isolada da #183, passaram
43 testes da Home, dois E2Es em 320/1440 px, build e lint; capturas de erro,
exigência e sucesso inspecionadas. Sem merge/deploy.

## #183 — tabela sem lacunas da LLM e coluna Pesquisar — 2026-11-10

Usuário aprovou retirar `lacunas` da saída solicitada à LLM quando há tabela,
inclusive em reinterpretação. Schema/contexto não incluem esse campo; publicação
inicia a lista vazia e conserva avisos determinísticos de tabela e leitura.
Sem tabela, a interpretação mantém o comportamento existente.
Coluna opcional `Pesquisar` aceita Sim/Não (ausente/vazia = Sim), com validação
de valor, duplicidade de cabeçalho e fórmulas. Demais colunas extras seguem ignoradas.
Itens Não ficam na revisão, com controles de incluir/retirar e preservação da escolha
humana na reinterpretação. Essa escolha não identifica base oficial nem exige
consentimento excepcional. Detecção por LLM de SINAPI/SICRO/EMOP continua somente
sem tabela. Spec consolidada e revisão participativa registram a supersessão.
Validação isolada: 131 testes backend distintos aprovados (47 da tabela na rodada
final e 84 de preparação/feedback na rodada anterior); 43 da Home, build e lint
passaram. Dois E2Es em 320/1440 px conferem ajuda da coluna, participação reversível
e bloqueio sem itens incluídos, com APIs interceptadas e Vite próprio; capturas
inspecionadas. Não houve inferência real; a retirada das lacunas da LLM é garantida
pelo contrato e pela montagem da proposta, sem alegar qualidade semântica por mocks.
Sem merge/deploy.

## #183 — importação de itens separada de documentos referenciais — 2026-11-10

Decisão atual do usuário substitui a leitura original da tabela pelo Maestro:
a planilha é insumo de importação, não fonte referencial. A revisão deixa de
incluí-la em “Arquivos considerados”; a apresentação visual daquela data foi
substituída pela decisão acima. O backend filtra `role=items` da projeção/índice referencial e
rejeita leitura direta por ID, incluindo manifests legados sem `source_hashes`.
Os originais/hash permanecem na proveniência interna; itens e edições confirmadas
continuam disponíveis. Sem alteração de prompt/providers nem migração de dados.
Passaram 55 testes backend, 42 da Home, build e lint focado. E2Es isolados em
320/1440 px verificam redução de altura e ausência da tabela nos anexos da revisão.
Sem merge/deploy.

## #183 — estados visuais da tabela (substituídos pela decisão acima) — 2026-11-10

Após a validação bem-sucedida, a faixa recolhe a orientação de importação e a
regra dos 15 itens. O arquivo rejeitado reutiliza o fundo/borda de falha dos anexos,
com texto “Falha na validação”; a explicação detalhada continua visível. Remover
a tabela válida restaura as orientações. Sem mudanças na validação ou backend.

## #183 — upload imediato da tabela — 2026-11-10

Por solicitação do usuário, a faixa aceita um arquivo por seleção ou arrastar/soltar,
rejeita múltiplos/formatos incompatíveis e envia imediatamente ao endpoint existente
para validar leitura, colunas e linhas. Mostra progresso e sucesso/erros; conserva a
tabela válida e as edições anteriores quando a substituta falha. A sessão pode ser
criada antes da interpretação; o botão principal conserva o estado inicial até o
usuário iniciar a LLM. Nenhum upload imediato dos documentos comuns. Validação de
navegador isolada em 320/1440 px cobre seleção/drop, múltiplos, erro e retomada;
testes de estado verificam preservação e bloqueio durante o envio. Sem merge/deploy.
Passaram 42 testes da Home, dois E2Es isolados, build e lint focado. Os E2Es
interceptam a API; a validação de colunas continua pertencendo ao backend existente.

## #183 — hierarquia visual da tabela na Home (substituída pela decisão acima) — 2026-11-10

Mockup aprovado pelo usuário: faixa azul suave com ícone, benefício curto,
regra explícita de obrigatoriedade acima de 15 itens, botão “Importar planilha”
e ajuda recolhível. A mesma faixa fica amarela quando a tabela é exigida;
entrada e revisão mantidas, sem nomes numerados de etapa. Implementação somente
visual na worktree `issue-183-redesign`, sem mudanças de prompt/backend/providers.
Validação: 38 testes da Home, build e lint focado passaram; dois E2Es com APIs
interceptadas e servidor próprio conferiram o fluxo em 320/1440 px, incluindo
formato expansível, importação e revisão. Capturas inspecionadas em
`frontend/test-results/issue183/`. Sem merge/deploy.

## #183 — correção pontual da nova tentativa de publicação — 2026-11-10

A reconstrução descrita abaixo foi salva no checkpoint local `b65c890`, sem merge,
push ou deploy. O diagnóstico posterior com o PDF da Marinha identificou referências
inválidas seguidas de reescrita de descrição durante a correção. O usuário aprovou
manter o ciclo existente: erros agora informam campo exato, valor rejeitado e IDs
válidos; a instrução pede corrigir exclusivamente os campos indicados, preservando
literalmente os demais valores. Alterações de prompt registradas na revisão
participativa e incorporadas à spec consolidada. Sem novas ferramentas ou travas.

Validação mecânica: quatro testes reproduziram o feedback incorreto antes da
correção; depois, os 131 testes de preparação, tabela, API e feedback passaram.
Avaliação real do PDF delegada ao subagente Luna, sem subdelegação, em ambiente
isolado e com os providers DEV existentes, mantendo modelos/thinking/effort.
Resultado real: três execuções naturais concluíram com um item, UN, quantidade 1
e a mesma descrição completa, preservando corano, preto, 95 cm, 45 cm, galvanizado,
aço e 150 kg. Uma delas deixou `source_refs` do item vazio, conservando a fonte
geral da proposta. Isso é uma amostra limitada de um único PDF, via API real da Home.

No cenário controlado, duas tentativas não exercitaram a correção por erro de
assinatura no adaptador temporário do teste; não são falhas atribuíveis ao app.
Após corrigir somente esse adaptador, a rejeição real apontou
`itens.0.source_refs.0`, o valor inválido e o ID válido. A LLM corrigiu a referência,
mas também reescreveu descrição, identidade do item, termos e título. A quantidade
continuou numericamente 1 (JSON 1 para 1.0). A descrição perdeu a expressão explícita
da quantidade de bancos, embora a quantidade estruturada permanecesse correta.
Conclusão: o defeito de feedback foi corrigido; a instrução pontual não garantiu
preservação literal dos outros campos. Não ampliar o prompt ou adicionar travas
automaticamente; a próxima solução requer decisão do usuário. Evidência redigida
e trajetórias conservadas em `.scratch/retry183-luna/`, com `report.json` e
`controlled-retry-3-capture.json`. Processos próprios encerrados. O agente concluiu
o relatório antes do aviso de falha de metadados da plataforma de subagentes.
Testes mecânicos não atestam fidelidade da interpretação. Sem merge/deploy.

## #183 — reconstrução seletiva autorizada em 2026-11-09

O usuário aprovou reconstruir a #183 a partir de `badf72f`, na branch
`codex/issue-183-redesign`, worktree
`C:/Users/gusta/.codex/worktrees/issue-183-redesign/inteligencia_licitacoes_ia`.
A branch anterior `codex/issue-183-item-fidelity` foi preservada durante a reconstrução
e removida após a integração final; seus commits continuam acessíveis pelo histórico Git enquanto alcançáveis. Não fazer rebase,
reset ou cherry-pick integral dos commits mistos; reaplicar somente os hunks pertinentes.

As decisões de prompt P01–P17 e do novo fluxo N01–N25 estão registradas em
[revisão participativa](../architecture/home_item_fidelity_183_prompt_review.md).
Esse registro e a instrução atual do usuário substituem prospectivamente o plano
original abaixo nos pontos conflitantes: descrição técnica em campo único; até 15
itens aparentes interpretados pela LLM; relações de 16 ou mais exigem tabela do
usuário `Item | Descrição | Unidade | Quantidade`, importada deterministicamente.
Upload/Nginx e acesso do Maestro às fontes referenciais permanecem no escopo.
Não transportar lotes, revisão semântica automática ou acumulação de lacunas da
arquitetura abandonada. Aplicar apenas as redações de prompt aprovadas.

Estado deste checkpoint: reaplicados os hunks de Nginx/upload e erro 413, com
31 testes frontend passando. Extraído o leitor compartilhado com o comportamento
da baseline, sem heurísticas `prefer_breadth`/`prefer_item_details`; os 79 testes de
preparação passaram. O teste real Nginx → API passou em 127,39 s: PDF de 1.104.735
bytes e arquivo de 25 MiB com envelope aceitos; rejeições de arquivo acima de 25 MiB,
corpo acima de 26 MiB e corpo grande fora da rota de upload; limites de 100 MiB e 20
arquivos preservados. API, armazenamento e contêiner foram isolados do app da #172.
Atualização da composição: fontes referenciais/Maestro, importador CSV/XLSX, descrição
única e fluxo simples/complexo estão implementados localmente. Contrato atual:
[spec consolidada](../architecture/home_item_table_preparation_183_spec.md).
[Inventário dos hunks, validação e limites](../architecture/home_item_fidelity_183_rebuild_implementation.md).
Frontend: 413 na suíte completa e 35 da Home após acrescentar um teste (414 distintos);
2 E2Es isolados em 320/1440 px; build/lint aprovados. Backend completo: 1.384 passaram,
11 skips e uma falha de compatibilidade do referencial legado; corrigida a dependência
do schema de escrita, 168 testes afetados passaram. Nginx real passou novamente
na composição atual. Nenhum aceite semântico decorre desses testes; não houve nova
inferência real. A próxima fase é a revisão orientada pelo usuário e posterior
avaliação semântica do novo prompt/fluxo, preservando os originais e dados legados.

Revisão independente concluída nos eixos Standards e Spec, sem subdelegação. O usuário
selecionou Standards P3 (glossário) e os dois primeiros Spec P2 (edições da tabela
perdidas após mudar entrada/anexos; limite de 15 aplicado a itens humanos) para correção.
As correções locais preservam as linhas revisadas durante a reinterpretação e permitem
conservar propostas ampliadas pelo usuário. A definição de especificação foi removida
do glossário por instrução atual. Permanecem pendentes os achados de revisão sucessora
legada sem `source_hashes` e de formas adicionais de CATMAT/CATSER.
Validação das correções selecionadas: 126 testes backend e 38 da Home passaram;
build, lint e diff-check aprovados. Não houve inferência real nesta rodada.

Preservar dados legados e app/banco/processos da validação #172. Não alterar modelos,
providers, thinking ou reasoning effort. Sem merge ou deploy autorizado. Reviews
adicionais aguardam orientações do usuário.

## Planejamento original #183 — histórico de 2026-11-05

Spec consolidada e publicada como [#183](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/183),
ready-for-agent, em conversa paralela sem implementação. Cópia local:
`docs/architecture/home_item_fidelity_reference_documents_spec.md`.
Branch somente documental `codex/spec-home-item-fidelity`, baseada em `fa5a5fc`
de `codex/issue-172-ux-finalization`; não integrada nem publicada como branch.

Escopo acordado: descrição curta + especificação técnica nos dois campos existentes,
alteração localizada do prompt atual e das instruções do Maestro quando necessárias,
Pontos para conferir na revisão existente, correção do limite multipart no Nginx e
consulta de texto/documentos referenciais pelo Maestro usando o pipeline atual.
Não adicionar Contexto do item/nome curto, não ativar/desativar thinking e não mudar
modelos, providers ou seus parâmetros. RAG/NotebookLM e ampliação da leitura fora.
As simulações foram aprovadas como intenção, não como inferências reais validadas.
Testes de contrato não demonstram qualidade semântica; avaliar documentos reais
separadamente, sem usar o banco do usuário nos testes mecânicos.

Somente documentação nesta entrega; sem subagentes, alteração do app, Git remoto,
Railway, providers ou dados. Não continuar a implementação automaticamente a partir
deste registro; executar a #183 apenas na conversa/branch de implementação autorizada.

## AGY probe — correção local de timezone — 2026-11-04

Correção criada na branch isolada `codex/fix-agy-probe-datetime`, baseada em
`f8ca987`, e incorporada por solicitação do usuário em
`codex/issue-172-ux-finalization`. Ainda não publicada/deployada nesta rodada.
O POST real `/api/config/llm/11/agy-probe` reproduziu HTTP 502 com
`can't subtract offset-naive and offset-aware datetimes`. A consulta de status
também falhou, com traceback real em `CircuitBreaker.should_allow_request`.
Um teste pelo serviço real do probe reproduziu a mesma exceção na checagem
anterior à inferência; a correção faz o bloqueio retornar resultado inconclusivo.
`should_allow_request` e `record_failure` agora usam UTC aware e o helper
existente `as_utc`, preservando timestamps naive devolvidos pelo SQLite.
Validação: 66 testes de circuit breaker, probe, rate limit e retry passaram;
casos incluem UTC, UTC-3, naive, cooldown e janela de falhas, sem provider real.
Não alterar sincronização de cache por hipótese: a leitura do banco DEV mostrou
ambos os providers fechados, mas o estado do processo vivo não foi inspecionado.
A compatibilidade AGY real de DeepSeek/Nemotron após a correção ainda requer
publicação e reteste autorizado no DEV. Nenhum dado/configuração foi alterado.

## #172 — painel de itens, abertura do chat e consolidação — 2026-11-04

Worktree `C:/Users/gusta/.codex/worktrees/ux-finalization-172/inteligencia_licitacoes_ia`,
branch `codex/issue-172-ux-finalization`, derivada do HEAD publicado `d5d0a9c` de
`codex/home-intake-docs-statistics` e rebaseada na main `4ca282e`. O único conflito
foi este handoff: preservados os relatos de #178/#181, #180 e indicador visual.
Os diffs ainda sem commit dos outros worktrees não foram movidos.

O painel esquerdo de Preços agora consome o endpoint existente `entry-reference`
da revisão ativa: itens, unidades/quantidades/especificações, itens fora da
pesquisa e termos de apoio. Disclosure nativo permite inspeção sem filtrar a fila.
Workspaces legados sem base mostram aviso honesto; falhas permitem retry e
respostas antigas são canceladas/ignoradas. O código usa a projeção confirmada,
não os critérios ainda em edição. Nenhum preço por item é inferido.

Por decisão do usuário, Configurações conserva `Abertura do chat`; o menu do
Workspace e o cabeçalho do chat perdem seus controles temporários de layout.
O layout salvo segue válido na navegação/reload, com bottom sheet no mobile.
O usuário aprovou as transições entre telas (T08); os demais aceites continuam
individualizados. As verificações reais restantes podem ser feitas no Railway DEV
quando o usuário selecionar a branch publicada. Não houve deploy nesta rodada.

Validação: 407 testes frontend, 9 E2Es de Configurações/painel de itens em
1440/320 px e Normal/CleanPNCP, build e lint passaram; avisos preexistentes de
lint/bundle grande permanecem. E2Es desta rodada interceptam todas as APIs.

Auditoria pontual concluída por Newton e conferida no código/contrato:
`docs/roadmap/ux_completion_audit_2026-11-04.md`. **#172 não está encerrada**:
a confirmação/registro da primeira base ao trocar capacidade (T10) ainda precisa
ser implementada; hoje há troca direta. Expansão remota pertence à #130;
perguntas/respostas/evidências de Benchmarking à #100. A revisão referencial
sucessora tem backend, mas não jornada frontend definida/implementada: não
anunciá-la como pronta para teste nem inventá-la nesta publicação. T17 não exige
novo viewer; validar retorno nas superfícies existentes. Home Benchmarking e
Maestro real aguardam smoke no DEV. T08 está aprovado, sem aceite genérico de
todos os microefeitos. O auditor foi consumido/fechado; não iniciar nova rodada
completa de revisão para contradizer seu status final.

## PNCP: metadados ricos da busca e redução de hidratação — 2026-11-10

Trabalho em `codex/pncp-search-metadata`, baseado em `origin/main` `4ca282e`.
O parser da busca atual do PNCP passa a preservar modalidade, município/local,
SRP, atualização, valores estimado/homologado e sigilo de Editais, além da modalidade
e atualização das Atas. O browser usa o snapshot persistido da descoberta para esses
resumos, sem exigir METADATA por linha; cards de Editais exibem SRP e sigilo nos dois
valores, e cards de Atas exibem modalidade com Órgão + Local na mesma linha.

O scheduler distingue ocorrências de Edital com o schema rico atual. Nesses candidatos,
METADATA ainda `UNATTEMPTED` deixa de gerar uma chamada remota redundante; itens,
documentos, atas e contratos continuam sendo aquecidos, e pais somente de Ata,
snapshots legados/incompletos e METADATA stale/failed preservam o comportamento anterior.
Detalhes completos continuam usando Procurement para os recursos que a busca não fornece.

Integração em main e deploy não fazem parte deste checkpoint.
## #178 — contratação vinculada à ata e títulos estáveis — 2026-11-04

Correção isolada em `codex/issue-178-parent-detail`, PR #181, baseada na main
remota `45475fe`. `navigateToParent` abre o Dossier da contratação localizada
por `openCandidateDetail`, sem abrir em duplicidade a tabela legada de itens.

A validação do usuário encontrou regressões adicionais no workspace de garrafas
d'água. O diagnóstico confirmou quatro causas no caminho existente:

- O destino de rolagem era consumido antes de o cartão existir; a animação de
  rolagem também competia com o layout do detalhe. A lista agora é posicionada
  no layout, com o destino montado, sem esconder as abas durante essa navegação.
- Respostas atrasadas da atualização automática de Atas podiam substituir a
  página de Editais já selecionada. A sequência de requests invalida páginas
  antigas no início e na conclusão da navegação, inclusive respostas de erro.
- O detalhe lateral do edital anterior continuava montado em Atas e interceptava
  cliques. O painel de contratação agora pertence visualmente apenas a Editais;
  sua seleção é preservada ao alternar as projeções.
- O cache substituía `Ata nº 00464/2026` pelo número cru `00464`. A projeção mantém
  o título descoberto quando o cache só repete o mesmo número, preservando zeros
  e ano. Outros números e demais campos continuam recebendo os dados do cache.

Validação: 95 testes frontend focados, 16 testes backend do browser e 10 E2Es
passaram, além de build, lint dos arquivos alterados e diff-check. Dois testes
novos reproduziram a resposta atrasada devolvendo a tela a Atas antes da correção;
o E2E sequencial lateral também capturou a sobreposição antes da correção.
Os E2Es cobrem as posições 15/29/47/56/57, duas páginas, Normal/CleanPNCP,
abaixo/lateral e celular. O banco local indicado pelo usuário foi usado para
repetir as cinco atas reais: 00464, 00003, 00001, 219 e 180/Vinhedo.

App local: frontend em `http://127.0.0.1:5173`, backend na porta 8000 a partir
deste worktree, com `sqlite:///C:/Users/gusta/.codex/worktrees/home-intake-docs-statistics/inteligencia_licitacoes_ia/data/local.db`.
Um worker antigo de backend que continuava atendendo na mesma porta foi encerrado.
Coordenação: alterações limitadas a este worktree/PR, preservando os trabalhos de
`atualiza pncp (2)` e `atualiza PNCP 4`. O usuário aprovou a correção e autorizou
o merge da PR #181 em 2026-11-04.
A composição incorpora `db57f4d` (#180), preservando ambas as entradas deste
handoff. Nenhum deploy Railway foi feito por esta conversa.

Validação da composição: 402 testes frontend e 95 testes backend de browser/Home
passaram; os 12 E2Es de atas e reinterpretação passaram, com uma reexecução após
falha transitória de inicialização (`Resulting promise was garbage collected`).
Build, lint dos arquivos de integração e diff-check passaram.

## #180: editar objeto e reinterpretar — 2026-11-03

Atualização de integração em 2026-11-04: entregue na main pela PR #182,
commit `db57f4d`. O relato abaixo registra o checkpoint de desenvolvimento.

Branch local `codex/issue-180-home-preparation`, baseada em `origin/main`
`45475fe5f2eae60e32a9fca42595d9414c0e46f4`. Worktree:
`C:/Users/gusta/.codex/worktrees/issue-180-home-preparation/inteligencia_licitacoes_ia`.
Preservados o app aberto e todos os diffs de `home-intake-docs-statistics`.

Reprodução RED: pedir ajuste chamava o PUT humano antes do turno; a alteração do
objeto com os mesmos termos recebia `stale_search_terms`, impedindo a interpretação.
Um segundo teste RED comprovou que a rota de turno ignorava o JSON editado e o
agente recebia o objeto anterior. A hipótese de versão incorreta não explica esse
422; o retry conserva a versão até a publicação válida.

A rota de turno passa a aceitar a proposta humana como input transitório,
validado por Entry Preparation Cases. Uma cópia de leitura para o agente contém
as edições; a preparação original continua responsável pelo claim, tarefa,
cancelamento e publicação. A proposta atual só muda ao sucesso. Isso mantém a
conversa AGY e evita salvar antecipadamente termos desatualizados. Ao falhar, o
JSON anterior fica não confirmável e a UI conserva o que foi digitado para retry.
O PUT humano continua exigindo termos alterados ou revisão explícita quando o
objeto muda. Nenhuma migração ou alteração no Maestro/leitor compartilhado.

A Home oferece **Reinterpretar alterações**, além do campo opcional **Pedir
ajuste**. Ambos entregam as edições ao agente. O botão novo usa o tema existente
e evita exigir que o usuário adivinhe uma instrução para sair do bloqueio.

Validação: 116 testes backend (90 de preparação/autorização/races e 26 de
criação/descoberta), suíte frontend completa com 395 testes, 2 E2Es interceptados
(320/1440 px), build, lint dos arquivos alterados e compileall passaram.
As revisões cumulativas sequenciais do snapshot `fb540ac`, contra a base acima,
terminaram: Spec (Zeno) **0 apontamentos**; Standards (Ptolemy) **0 apontamentos**,
incluindo padrões documentados e baseline de smells. Ambos os resultados foram
consumidos e os revisores fechados; nenhuma correção adicional foi necessária.
O diff-check também passou.

Testes usam SQLite/fixtures e agente falso, sem provider pago, PNCP real ou
alteração no banco do usuário. Não houve validação desta correção com PostgreSQL
ou AGY real. Publicação, merge, deploy e fechamento da issue não fazem parte
deste checkpoint; o app aberto em outro worktree não foi atualizado.
Validação visual do usuário pendente: editar o objeto na revisão, reinterpretar
com e sem instrução adicional e confirmar a proposta atualizada; em falha,
conferir que edição e instrução continuam disponíveis para nova tentativa.

## UI dos anexos por entidade — 2026-11-02 (pendente de revisão/commit)

Na mesma branch `codex/hydration-active-candidate`, após `3b404bf7`, o painel
separa arquivos da contratação (Documentos) dos anexos de cada ata/contrato.
Atas usam número/ano e vigência; contratos usam número, fornecedor e valor global.
Cada entidade tem um link Abrir arquivo ou um único botão Arquivos (N), expansível.
Não há alteração backend, de aquisição, coordinator ou retry. O ZIP permanece do
dossiê completo, com tooltip explícito. A projeção continua combinada na API e é
particionada somente na UI por origem e ID PNCP completo. Ausência confirmada e
falha de arquivo permanecem distintas; uma falha de anexo relacionado não marca
Documentos como falho quando a aquisição principal foi bem-sucedida. O aviso de
truncamento continua referindo-se ao dossiê, sem inventar total por origem.

TDD em PreviewPanel: isolamento de arquivos, metadados, botão único expansível,
associação entre entidades com sequenciais iguais e estados vazio/falha. Os testes
centrais de separação e múltiplos arquivos falharam antes da implementação. Caso
real conferido nas APIs públicas: `05288790000176-1-000237/2024` (3 atas, 6
contratos, 1 arquivo principal). Dois testes Playwright determinísticos usam essa
estrutura, verificam associação/linhas no painel lateral e largura móvel nas
aparências Normal e CleanPNCP; APIs locais interceptadas, sem tocar o app aberto.

Validação: suíte frontend completa com 391 testes passou; após o último ajuste
textual do aviso de truncamento, os 44 testes de PreviewPanel passaram novamente.
Os dois novos testes Playwright passaram. Build passou; lint passou com avisos
preexistentes. Sem alteração backend, não houve nova rodada backend. O seletor
Editais/Atas compartilha provisoriamente o token de 13 px das abas internas;
ver ressalva PENDENTE no caderno (nesta branch estava em 12 px, não maior).

O usuário dispensou revisão por subagentes para esta mudança pequena e autorizou
organizar commits, publicar no GitHub, integrar à main e remover a branch da
feature. O app do outro worktree e o P2 de coalescência de foco abaixo continuam
fora deste escopo.

## P1 da revisão cumulativa: recursos independentes mantêm sua tentativa — 2026-11-02

O usuário aprovou corrigir o P1 de Spec e o mesmo defeito reportado como P2 de
Standards: o corte de `919a1f2` podia pular documentos saudáveis ao observar duas
falhas em outras abas. A heurística foi removida. A montagem passa à descoberta
de arquivos os resultados tipados já obtidos para a mesma contratação, incluindo
complementos de atas. O reaproveitamento por recurso/entidade evita duplicação na
requisição, mas recursos ainda não tentados continuam sendo adquiridos; outra
requisição pode retentar as falhas normalmente. ADR-003, spec, observabilidade e
caderno substituem explicitamente a regra anterior.

Validação desta correção: 296 testes backend relevantes passaram (60 de Dossier,
arquivos/atas e 236 de aquisição, consumidores, downloads, PNCP, hidratação e
arquitetura), além de compileall e diff-check. A regressão foi reproduzida antes
do ajuste: três combinações de falhas faziam documentos saudáveis desaparecerem.
Os testes também cobrem complementos sem duplicação, reaproveitamento de stale
com erro, nova tentativa em outra requisição e rejeição de resultado de outra
contratação. Não houve nova validação visual nem atualização do app aberto.

Em 2026-11-02 o usuário autorizou consolidar as alterações pendentes em um commit
descritivo e publicar em `codex/hydration-active-candidate`, preservando os três
commits PNCP já publicados. Integração em main, deploy e teste manual do app não
fazem parte desta publicação. Os dois revisores 6.1 Sol High avaliaram o conjunto
cumulativo antes desta correção; os 296 testes acima validam o ajuste posterior.
O P2 independente da coalescência de foco (abrir A, trocar para B e fechar B enquanto
a gravação de A está pendente) continua aberto; não foi incluído nesta correção.

## Card aberto: prioridade de hidratação e recuperação ao retornar — 2026-11-02

Implementação isolada em `codex/hydration-active-candidate`, base `919a1f2`.
O coordenador prefere o candidato aberto durante o drain e cede sua preferência
especial após a primeira unidade prioritária falhar; as falhas permanecem adiadas
na sessão e os demais candidatos continuam pela seleção normal. Foco é atualizado
por rota local autorizada, sem wake nem limpeza global de adiamentos.

O frontend mantém a leitura foreground ao abrir/trocar. Retornar à janela agrupa
foco/visibilidade e retenta somente o card aberto com erro e sem leitura já em
andamento. Fechamento/troca cancela a retomada pendente; gravações de foco são
serializadas e agrupadas. Nenhum timer periódico foi acrescentado: um card imóvel
não detecta sozinho a recuperação do PNCP após idle. ADR-003, spec modular,
inventário, observabilidade e caderno acompanham a entrega nesta branch.

As correções PNCP anteriores (`984f912`, `13adc72`, `919a1f2`) já compõem main;
os relatos de ausência de integração na seção anterior abaixo são históricos.
Esta nova mudança é entregue em branch própria, sem atualização do app aberto
nem deploy Railway. Preservar as alterações locais de documentação na main e
o trabalho não relacionado no worktree `home-intake-docs-statistics`.

## PNCP: indisponibilidade não é ausência — 2026-11-02

Correção em `codex/fix-pncp-outage-semantics`, baseada no HEAD `347001d` do
worktree que serve localhost:5173. O teste reproduziu timeout na rota preferida
seguido de 404 no fallback como `empty` persistido; agora esse caminho preserva
`failed` e volta a consultar após recuperação. A causa HTTP específica da queda
de 2026-11-01 não é recuperável pelos consoles/histórico enviados pelo usuário.

Todos os métodos de coleção deixam de ocultar falhas de transporte/payload;
downloads preservam falhas entre rotas; busca rejeita envelopes de erro HTTP 200.
Vazios canônicos expiram em cinco minutos (dados não vazios mantêm o TTL existente),
sem apagar registros. Estados de falha no detalhe mostram quantidade indisponível
e permitem tentar novamente. Quedas podem durar horas; TTL não é prazo de recuperação.
Contrato e testes: [PNCP observability](../architecture/pncp_observability.md).

Preservar as mudanças locais ainda sem commit no Dossier, ferramentas documentais,
testes e CSS do worktree `home-intake-docs-statistics`; elas não pertencem a este fix.
Não houve integração em main nem deploy Railway.

Validação final: 296 testes backend, 70 frontend, build, lint e compileall passaram.
Na composição com as alterações documentais locais preexistentes, 196 testes de
integração passaram. Revisões de padrões e requisitos encontraram casos adicionais
(fila sem término por expiração, paginação incompleta, timeout no corpo de download,
ZIP parcial e retry em duas requisições), reproduzidos antes das correções e cobertos
por regressões. No mesmo banco local, o candidato 795 passou de `empty`/0 para
`fresh`/50 itens, confirmado via backend, proxy de localhost:5173 e cache persistido.
Não interpretar 50 como total do edital: corresponde à primeira página atual do
endpoint de itens. Não houve mudança da política de paginação de itens neste fix.
## Indicador de detalhes aprovado — 2026-11-03

Por autorização do usuário, publicar em `codex/home-intake-docs-statistics` o
ajuste já aprovado: microbarra discreta no card Normal, sem fundo azul; no
CleanPNCP, somente o texto “Detalhes abertos”, sem microbarra nem fundo azul.
Multisseleção Ctrl mantém sua aparência verde. Validação: 24 testes do card,
7 testes de navegador isolados e build passaram. Esta publicação não inclui
as correções documentais/PNCP locais nem integra em main.
Ver [nota de integração do indicador](2026-11-03-approved-detail-indicator-handoff.md).

## Exceção visual explícita para detalhes CleanPNCP — 2026-11-01

Pedido posterior do usuário estende apenas três características ao CleanPNCP:
abas Itens/Documentos/Atas/Contratos com o fundo, nomes e contadores de 13 px do
Normal (incluindo a divisória fina sem sombra dupla); fonte do app no contexto
lateral, inclusive título e valores; bordas superior e inferior de 1 px no painel
lateral CleanPNCP. As regras de cards, seleção e união card/detalhe continuam
independentes. Esta exceção substitui apenas a afirmação abaixo de que fonte e abas
permaneceriam exclusivas do Normal. Aceite visual continua pendente; sem backend,
publicação ou deploy.

Validação: 16 E2Es de aparência e 16 E2Es de altura/rolagem passaram com todas as
APIs interceptadas; 35 testes PreviewPanel passaram, assim como build e lint do
teste. A regressão Firefox a 125% verifica espessura integrada da divisória:
o recorte arredondado Clean pode suavizar um traço de 1 px CSS em dois pixels
físicos, sem representar duas bordas. Normal conserva a asserção de pixel único.

## Fonte lateral e divisória interna do Normal — 2026-11-01

Correções exclusivamente em `workspace-normal.css`; CleanPNCP permanece independente.
O contexto lateral é um botão que conservava Arial do navegador, mesmo dentro do
painel Raleway. Agora recebe explicitamente `--font-sans`, inclusive título,
órgão, local e valores. A regressão reproduziu Arial antes e Raleway depois.

A linha entre abas e cabeçalho dos itens era uma sombra interna, não uma borda.
Reprodução com os dados locais dos Editais 0063/2026 e 90318/2025 do Notebook,
somente por GET e renderização interceptada: Firefox com escala 125% pintava
respectivamente duas e uma linhas de pixels, conforme a posição fracionária.
Uma borda absoluta de 1px substitui a sombra no Normal sem mudar a altura das abas,
sem alterar o sublinhado ativo e sem tocar bordas externas ou seleção Ctrl.
Após a correção, a mesma captura dos dois editais tem uma linha de pixels em ambos.

27 regressões de navegador passaram: medem a fonte e os pixels da divisória em detalhe abaixo
e lateral (Firefox 125%), além de preservar aparência, altura e rolagem nos dois
modos. Para executá-las, instalar também `npx playwright install firefox`.
Build passou com o aviso preexistente de chunk grande; lint do teste passou.
Comparação com o baseline CleanPNCP em 1440/390/320px passou. Aceite visual pendente;
sem alteração backend, publicação ou deploy.

## Retorno ao card pelo título lateral — 2026-11-01

O clique no contexto/título do detalhe lateral também acionava a tabela legada de
itens do card: `revealCandidate` sempre preenchia `expandedCandidateId`. O teste de
navegador reproduziu a duplicação mantendo o painel em `side`, descartando troca de
layout como causa. O título lateral agora solicita apenas localizar/rolar ao card,
sem expansão de itens, mantendo o detalhe lateral aberto. Os demais chamadores
conservam o comportamento anterior por padrão. Por instrução explícita posterior
do usuário, a correção comportamental vale para Normal **e** CleanPNCP; não altera
suas aparências independentes.

Regressões cobrem o clique real nos dois modos com APIs integralmente interceptadas,
além de preservar o detalhe e o destino de rolagem no store. Validação desta rodada:
81 testes focados, 24 E2Es de aparência/rolagem, build e lint dos arquivos alterados.
Aceite visual continua pendente; sem alteração backend ou deploy.

## Ajuste exclusivo da aparência Normal — 2026-10-31

O usuário determinou que Normal e CleanPNCP têm aparências independentes: alterações
visuais de uma não devem alcançar a outra sem autorização explícita. As regras desta
rodada ficam em `frontend/src/styles/workspace-normal.css`, sob o seletor
`[data-appearance='normal']`. Nenhuma regra visual de CleanPNCP foi alterada.

No Normal, as quatro abas de detalhes usam fundo #f8fafc, texto #475569 e fontes de
13 px nos nomes e contadores, como o cabeçalho da tabela de itens. Em mobile os
contadores ficam abaixo dos nomes dentro da mesma linha de 44 px. Card e detalhe
abaixo formam um contorno contínuo, sem a antiga margem de 8 px; o vínculo explícito
evita unir o detalhe fora do filtro a outro card. A disposição lateral continua separada.
O estado aberto conserva ARIA/controles, mas perde fundo/borda azuis e badge no Normal.
Multisseleção Ctrl conserva o fundo e a borda verdes. A sombra externa foi removida
dos cards Normal sem multisseleção: ela escurecia o fundo entre os cards e desaparecia
ao aplicar o estilo verde, explicando a diferença relatada.

Verificação: 48 testes de componentes, 22 E2Es interceptados de aparência/rolagem e
build passaram. O harness `.scratch/normal-workspace-appearance.mjs` reproduziu a
separação e as fontes antigas antes da mudança e passou depois; a comparação dos
estilos computados de CleanPNCP em 1440/390/320 px ficou idêntica ao baseline anterior.
Aceite visual do usuário segue pendente. Não houve alteração backend ou deploy nesta rodada.

## Integração da branch filha e bugs da validação — 2026-10-17

Por autorização explícita, `codex/home-intake-docs-statistics` foi integrada em
`codex/ux-integration-172`, com os sete commits até 0770257 e preservando as correções
locais antes não commitadas. Esta decisão supersede os avisos de isolamento abaixo.
Não integrar em main antes do aceite do usuário.

O problema de interpretação do PDF é acompanhado na #177: CATMAT confundido com
base oficial de custos e omissão de características explícitas. A correção de prompt
e validação já está no merge; o resultado do segundo smoke real não foi recuperado,
portanto não representa validação integral do caso.

Correções da rodada: desmontar Workspace/painéis antigos durante carga; invalidar
detalhe anterior ao trocar identidade; painéis somente por ativação, 360 ms; barra
mobile com 48 px, busca expansível por foco e filtros no menu; recolhimento libera
48 px completos; fundo Normal uniforme #eef2f5. Harness
`.scratch/workspace-reported-bugs.mjs` reproduziu a barra de 92 px e a cor divergente
antes das mudanças e passou após a correção em 1440/390/320 px. O harness de paridade
também passou nos dois estilos e projeções, sem overflow. Suíte frontend inicial:
Validação final: 370 testes frontend, 29 E2Es de detalhes/rolagem/motion com APIs
interceptadas e 34 testes backend focados (PNCP/acquisition) passaram; build/lint
passaram com os avisos preexistentes. As quatro abas cabem desde 320 px, em linhas
fixas de 36 px no desktop e 44 px com toque. No mobile, utilitários ocupam uma linha
própria, sem comprimir os nomes; a tabela mantém rolagem horizontal. O detalhe abaixo
deixa wheel/gesto vertical alcançar a lista. O lateral fixo encaminha wheel no limite
do conteúdo. Movimento reduzido e animações existentes continuam verificados.

O 204 persistente foi reproduzido com o transporte anterior e erros de acquisition
armazenados. Com a implementação corrigida, reabrir detalhes substitui o erro por
`empty`, inclusive após recriar a acquisition. Testes preservam falhas reais
403/500/timeout/payload inválido. Nenhuma migração ou limpeza de dados foi necessária.
O processo local anterior não tinha reload e ainda executava a versão antiga.

## Correção de classificação CATMAT na preparação — 2026-10-17

O PDF de reprodução 42/2025 contém nove páginas e uma linha de banco estofado,
UN, quantidade 1, CATMAT 616604. A extração e o binding existentes entregam as nove
páginas ao agente, sem corte (28.475 caracteres de contexto). O defeito era semântico:
o prompt e a spec falavam genericamente em código oficial, e o schema aceitava
CATMAT/CATSER como sistema de custos. Até fixtures antigas reproduziam essa confusão.
Conforme ADR-013, a preparação agora rejeita catálogos em base_oficial com orientação
de reparo ao agente, preserva o código em especificacao e mantém o item pesquisável.
O prompt esclarece a reconstrução de colunas de tabelas. Fixtures de exceção usam
SINAPI; regressões cobrem rejeição de catálogos e reparo pelo protocolo AGY no mesmo turno.
O primeiro smoke no DEV, sem texto adicional, concluiu em 147 s e devolveu o item
incluído, UN, quantidade 1 e CATMAT separado, mas omitiu a medida de 95 cm e a cor preta.
O prompt passou a exigir conferência das especificações explícitas antes da publicação.
O leitor compartilhado e o Maestro não foram alterados.

## Direção atual de integração e envio de anexos — 2026-10-17

Após aceite do usuário, integrar `codex/home-intake-docs-statistics` em
`codex/ux-integration-172`, e depois em `main`. A branch filha foi rebaseada sobre
`ebdb99e` da #172; ao integrar, consolidar os registros deste handoff preservando
as entregas de ambos os recortes e suas evidências. As notas de isolamento abaixo
descrevem a separação original do trabalho.

Anexar seleciona os arquivos localmente; o envio começa ao escolher o modo e clicar
em **Criar Workspace** (ou **Tentar interpretar novamente** em uma preparação existente).
O relato de espera foi confirmado pelo usuário como anterior a esse clique.
O estado agora diz **Anexado · envio ainda não iniciado**, com orientação junto à ação.
Os 25 testes da Home passaram, incluindo anexar antes da escolha do modo e enviar
o arquivo até a revisão pelo botão correto. A interpretação continua explícita.

## Início e Configurações — correção do tema em 2026-10-17

O usuário encontrou diferenças ainda presentes fora do Workspace: cabeçalho antigo,
fundo da Home mais claro e quatro Workspaces recentes por linha. O cabeçalho de 44px,
marca LICITA.IA e navegação plana do protótipo agora são compartilhados nas telas.
Home usa o fundo #eef2f5 e a mesma largura/margens do protótipo, três cards por linha
no desktop e uma coluna até 760px. Configurações usa o mesmo fundo #eef2f5 da Home.
No mobile, os controles de navegação permanecem visíveis com alvos de 44px; a rota
atual também é indicada por aria-current. As preferências e seus accents azuis continuam.

O menu superior é compartilhado também no Workspace, incluindo altura, marca e
ícones responsivos. “Workspace Ativo” permanece visível nas três telas sempre que
currentWorkspace existe; somente a abertura sem Workspace omite esse destino.
Conferido com APIs interceptadas nas três telas em sete larguras (320–1440px),
sem botões cortados; os quatro testes de navegação do App também passaram.

A branch codex/ux-integration-172 já foi publicada no GitHub. Uploads e estatísticas
foram inicialmente separados na branch filha e fork 01a149f2-ad7e-7fc2-b35c-4fe3a8e65325;
agora estão reunidos conforme o registro atual acima. As verificações usam fixtures/API interceptada, sem
alterar Workspaces reais. Há screenshots e harness local .scratch/home-config-parity.mjs
comparando Início/Configurações com os protótipos entre 320 e 1440px; o harness anterior
do Workspace também passou. Build e regressões focadas passaram; aceite visual pendente.

## Continuação funcional da Início + estatísticas — 2026-10-17

Branch: `codex/home-intake-docs-statistics` no worktree
`C:\Users\gusta\.codex\worktrees\home-intake-docs-statistics\inteligencia_licitacoes_ia`.
Os commits `97166aa` e `f1b3949` entregam, respectivamente, estatísticas visíveis de
Pesquisa de Preços e a entrada real por documentos na Home. A continuação local adiciona
drag-and-drop ao mesmo caminho de upload usado pelo botão **Anexar**, sem segundo pipeline.

A Home aceita múltiplos arquivos, mostra estado individual, cobertura parcial e falha
parcial sem apagar as demais fontes, permite retry/remoção e invalida/reinterpreta a
proposta quando as fontes mudam. A confirmação permanece bloqueada enquanto houver fonte
não pronta. Em Preços, o painel estatístico resume somente a lista visível de Editais:
amostra, média, mediana, mínimo e máximo; prefere homologado, usa estimado quando necessário
e exclui sigilosos/sem valor. É uma heurística operacional da lista visível, não uma
declaração de comparabilidade. Atas não reutilizam o valor da contratação-pai para fabricar
estatística. Benchmarking continua sem conteúdo inventado onde o backend ainda não existe.
As seções históricas abaixo que registram upload desabilitado ou estatísticas em placeholder
descrevem checkpoints anteriores e não o estado desta branch.

Fechamento local do recorte: controles de arquivo em mobile usam alvos de pelo menos 44 px;
o painel estatístico ganhou o mini-mapa simples de distribuição; e a amostra passa a seguir
os Editais realmente renderizados quando **Recém-adicionados** é ligado ou desligado, sem
duplicar estado de domínio. Validação: 364/364 testes frontend, build e diff-check passaram;
lint terminou apenas com avisos preexistentes. Nenhum push/deploy foi feito e o aceite visual
do usuário continua pendente.

## Correção de fidelidade visual do Workspace — 2026-10-17

A avaliação do usuário encontrou divergência significativa entre o Workspace React
e o protótipo aprovado. A correção local reproduz o cabeçalho contextual e barra
compacta, cards Normal/CleanPNCP, menus de ações secundárias, painéis e detalhes
abaixo/lateral, Editais/Atas e mobile. Foram removidas as sobrescritas globais que
transformavam ações compactas em formulários grandes. A aparência dos cards não
troca a shell compartilhada. Preservados Maestro, seleção, favoritos, paginação,
troca de capacidade no mesmo Workspace e animações.

Cards/shell foram finalizados por agentes Sol após duas tentativas Web; o trabalho
parcial Web do detalhe foi preservado e concluído por substituto Sol. Todos os
resultados foram consumidos; nenhum desses executores permanece pendente.

Verificações: 350/350 testes frontend, 13/13 E2Es de Workspace/motion com APIs
interceptadas, build, lint e diff-check passaram. Harness visual local em
`.scratch/workspace-parity.mjs` compara com o protótipo e verifica larguras entre
320 e 1440px, modos/projeções, ações compactas e detalhe lateral mínimo de 560px.
Ver [auditoria](../roadmap/workspace_visual_parity_audit_2026-10-17.md).
Os protótipos e alterações anteriores foram preservados. Sem push/deploy nem
alteração de banco/credenciais. Aceite visual do usuário ainda está pendente.
App de desenvolvimento: `http://127.0.0.1:5173/`; backend existente em 8000 foi
preservado. Conteúdo de estatísticas, itens estruturados e perguntas de Benchmarking
sem backend continua vazio/identificado, conforme a direção aprovada.

## Status atual da integração UX #172

### Reincidência da preparação — diagnóstico de streaming em 2026-10-17

A tentativa real mais recente falhou no Router com `TimeoutError` em 31,05 s,
e a trajetória AGY terminou com erro de saída vazia. O retry pré-saída anterior
não cobria respostas já iniciadas. Um teste determinístico reproduziu corte de
uma resposta que continuava enviando reasoning antes de vencer cada intervalo.
O prazo de `astream_raw` agora mede inatividade desde o último delta útil
(texto, reasoning visível ou tool call), em vez de limitar a duração total.
Chunks vazios não renovam o prazo; silêncio real continua expirando e, após
saída parcial, não há retry/fallback que repita conteúdo silenciosamente.
É correção do transporte compartilhado, sem alterar persona/tools do Maestro
ou parâmetros/credenciais dos provedores. Testes cobrem progresso prolongado,
silêncio após saída e keepalives vazios. Passaram 72 testes de preparação e
23 de retry/bridge (95 totais), compileall e diff-check. Três preparações reais
consecutivas de `Notebook` terminaram com um item e `completed`, em 96,3 s,
100,5 s e 130,5 s. Uma chamada individual do provedor concluiu em 40,72 s,
confirmando progresso além do antigo corte. A latência continua alta e este smoke
não comprova criação de Workspace/descoberta PNCP nem garante disponibilidade
futura do provider. API, Vite e túnel DEV foram reiniciados; proxy do frontend
respondeu 200. Nenhum push/deploy ou mudança no banco/credenciais de configuração.

### Correção local do Início durante validação visual — 2026-10-17

O caso real texto `Notebook` → Pesquisa de Preços → interpretar reproduziu falha do
agente preparatório. O schema da ferramenta `publicar_proposta` era exposto pelo SDK
como objeto genérico; agora usa o JSON Schema de `EntryProposal`. As ferramentas de
fontes também têm schemas explícitos e toleram metadados de apresentação do harness.
Itens reais sem unidade permanecem na proposta com `unidade=null` para revisão humana;
uma proposta de Preços sem nenhum item é rejeitada com instrução de correção ao agente.
Timeout de streaming antes de qualquer saída agora respeita o retry configurado. Após
saída, mantém-se a falha sem repetir silenciosamente o conteúdo.

Validação: **72 testes de preparação + 11 de retry passaram**, além de compileall e
diff-check. Após a última correção, três preparações reais consecutivas de `Notebook`
chegaram a `proposal`/`completed`, com item e unidade ausente explícita; as duas últimas
levaram 65,8 e 45,4 segundos. A API local usou configuração/credencial e PostgreSQL do
DEV por túnel, sem criar Workspace nem disparar descoberta PNCP. O sucesso de três
tentativas não garante disponibilidade do provider: timeout após início de saída ainda
pode falhar. O carregamento lento da lista de LLMs foi corrigido na rodada abaixo.
O processo local está com `E2E_TEST_MODE=1`, portanto não comprova scheduler/discovery
real. Nenhum push/deploy; aceite visual e validação completa de criação continuam pendentes.

### Lista de LLMs — correção local de latência

A tela aguardava `Promise.all` de configuração e telemetria antes de mostrar os
provedores. A configuração agora aparece assim que chega; erro/demora de telemetria
não bloqueia a lista. Uso, limites e última chamada são lidos em três consultas
agrupadas para todos os modelos, preservando contagens/intervalos e o circuito existente.
O teste regressivo de telemetria pendente falhou antes da correção e passou depois.
Passaram 12 testes de Configurações, 4 backend de status/agrupamento, build,
compileall e diff-check. Medição na API local com PostgreSQL DEV via túnel:
antes configuração 1.128 ms/status 7.149 ms; depois configuração 887 ms,
status inicial 4.327 ms e seguinte 1.236 ms. A primeira leitura ainda inicializa
o circuito; a lista já não aguarda essa operação. Backend local reiniciado com a
correção; sem deploy, alterações de credenciais ou configuração de recursos.

A auditoria de prontidão e o inventário de fontes continuam sendo a base de produto:
[parecer](../roadmap/ux_integration_readiness_audit_2026-10-15.md) e
[fontes](../roadmap/ux_prototype_source_manifest_2026-10-15.md). A direção consolidada
está em [`ux_master_plan.md`](../roadmap/ux_master_plan.md): integrar as telas/estados
aprovados e motion de Início, Configurações e Workspace; a Home real aceita texto, e
estados sem backend usam shells honestas.

## Estado atual #172 — 2026-10-16

Branch local: `codex/ux-integration-172` no worktree
`C:\Users\gusta\.codex\worktrees\ux-integration-172\inteligencia_licitacoes_ia`.
O backend #174 já está em `main` pelo PR #176; a branch foi reconciliada em `a3dbbc4`.
Fatias integradas/commitadas incluem motion de Configurações (`34bc70d`), shell de
Workspace (`607c79f`), avisos globais (`e7430a5`), Maestro real (`0d37b07`) e detalhe/
seleção de candidatos (`22f1021`), além dos commits anteriores de navegação e aviso.
Início e o evento de falha de hidratação da contratação-pai foram integrados no commit
`848d222`. A Home conecta preparar, iterar, revisar e confirmar com as APIs #174; upload
permanece deliberadamente desabilitado. Pesquisa de Preços e Benchmarking usam um
Workspace, e os painéis sem backend funcional seguem vazios/identificados.

Verificações desta rodada: **326/326 testes frontend**, `npm run build`, lint
e `git diff --check` passaram. O lint terminou com avisos preexistentes (incluindo
dependências de efeito em `ReportModal.jsx`); nenhum novo aviso veio dos testes de motion. O build mantém apenas o aviso existente de
chunk JS acima de 500 kB. Chromium executou E2E contra uma instância isolada da API
real #174, SQLite descartável e agente/waker determinísticos: Pesquisa de Preços
interpretou, iterou, salvou edição manual de item e criou/abriu Workspace; Benchmarking
aceitou pergunta opcional editada, salvou a proposta e criou/abriu Workspace. Ambos
usaram descoberta fake, sem chamar AGY/provider ou PNCP real. As revisões e Workspaces
Preços/Benchmarking não tiveram overflow horizontal nos viewports 1440, 1080, 760, 540,
390 e 320 px. Não alterei nem reiniciei o servidor do usuário em `127.0.0.1:8000` ou o
Vite existente em `127.0.0.1:5173`; o primeiro não anuncia a rota #174 no OpenAPI.

Playwright também passou os **5 cenários E2E de Configurações** na branch isolada, com
API simulada: desktop/RouterLLM, carregamento, falha recuperável, mobile a 390/320 px e
`prefers-reduced-motion`. O teste não chama nem salva configurações reais de providers.
Um cenário E2E isolado cobre a saída animada do diálogo de confirmação de custo oficial
na Home: cancelar preserva o item fora da cesta, o diálogo expõe fase de saída e fecha sem
backend externo. Testes unitários cobrem também Escape, o fechamento imediato sob
movimento reduzido e o bypass da View Transition sem impedir a troca de tela. O `ReportModal`
do Workspace também mantém o diálogo durante a animação de saída e fecha imediatamente
sob movimento reduzido; há teste unitário do ciclo. Esse escopo é parcial: não substitui a
auditoria visual e acessível de cada diálogo/painel do Workspace. O painel de detalhe do
candidato também aguarda a saída antes de limpar a seleção, restaura o foco e fecha sem
espera com movimento reduzido; testes unitários cobrem Escape, botão e preservação do estado,
e um E2E Chromium isolado confirma as animações CSS de entrada e saída no Workspace. O menu Ações do
Workspace também fecha com saída animada em Escape/seleção/clique externo, retorna foco ao
acionador e respeita movimento reduzido; E2E verifica animação ativa e foco. Os painéis
laterais mantêm conteúdo durante a saída e fecham imediatamente com `prefers-reduced-motion`;
três testes unitários e um E2E Chromium isolado cobrem o trilho lateral. Os 20 E2Es
Chromium locais cobrem Configurações, Home e Workspace: diálogo de custo, detalhe, menu
Ações, trilho lateral, aviso global, troca animada Preços ↔ Benchmarking preservando
fila/detalhe, projeção Ata canônica, responsividade e multisseleção; usam APIs simuladas
e não tomam portas/servidores locais do usuário. Os 326 testes frontend incluem casos de
seleção, Ctrl/Cmd, toque longo e cancelamento. Alvos touch da seleção/painel foram medidos
≥44 px nos viewports 390/320 px.

O E2E também descobriu e corrigiu uma incompatibilidade: o snapshot da API inclui
`version` dentro do objeto proposal, e a revisão humana reenviava esse metadado como se
fosse parte do schema de domínio; a API rejeitava a edição com 422. `persistDraft` agora
remove o campo de transporte antes de enviar, mantendo `expected_version` no envelope.
Uma regressão cobre o caso; o fluxo foi confirmado por E2E nos dois modos. A base usada
foi SQLite temporário; não houve validação PostgreSQL real, teste com AGY/PNCP reais ou
upload (deliberadamente desabilitado na Home).

O checklist de motion marca implementação parcial como `[~]`, nunca como aceita: o
usuário ainda precisa ver/aprovar cada efeito e variante. O E2E fecha a lacuna técnica
do fluxo Home → revisão → Workspace com backend compatível, mas ainda faltam smoke do
Maestro com sessão real, browser abrangente de menus/teclado/toque/estados assíncronos,
revisão visual e correções que ela solicitar. Todos os protótipos e artefatos `.scratch`
foram preservados.

**Revisão cumulativa concluída:** os findings de Spec e Standards considerados concretos
foram corrigidos. As últimas correções estão em `f26f776` (casos de aplicação de Entry
Preparation e autorização) e `e6b6049` (lifecycle/autorização da descoberta inicial,
status do Workspace atrás do Workspace Core e proteção contra lease stale). Nesta retomada,
18 regressões focadas passaram: 13 de autorização/seams da preparação e descoberta, 4 de
corridas da Entry Preparation e 1 da fronteira de reasoning do AGY. `compileall`, Alembic
head único `f175b2c3d4e5`, `git diff --check`, build e lint também passaram.

A suíte completa backend executou todos os demais casos com **1.154 passed, 10 skipped**.
Há uma flake preexistente em `test_router_retry_policy.py`: a rodada xdist teve 1 falha
por timeout em `test_invoke_one_router_attempt_makes_one_provider_request`, e a rodada
serial teve 1 falha de socket/timeout em
`test_no_fallback_respects_configured_retry_bound`. Nem `RouterLLM` nem esse arquivo de
teste foram alterados pela #172. O segundo caso foi repetido 10 vezes isoladamente e
alternou entre 6 passes e 4 falhas idênticas, confirmando instabilidade do harness
LiteLLM/HTTP local no Windows em vez de regressão desta integração.

O estado técnico da #172 está pronto para a **validação visual do usuário**. PostgreSQL,
provider/PNCP reais e Maestro com sessão real não foram reexercitados nesta rodada local;
os protótipos e artefatos `.scratch` continuam preservados. O aceite visual segue
explicitamente pendente e é o próximo gate.

## Registro histórico — #161/#162 (#173)

`updated`: 2026-10-12; este estado foi concluído pelo merge subsequente do PR #173.

#161 is closed with implementation e977ee4 and recorded validation limits. #162 is
now authorized/in execution on codex/workspace-browser-162 with the approved UX
reference 34804be; Stage 1 and cumulative acceptance/reviews are not declared complete.
Resume this work from [workspace_browser_editais_atas_spec.md](../architecture/workspace_browser_editais_atas_spec.md)
and the current #162 tracker. Before Stage 2, reconcile/include the completed scheduler
line ecbb11d (#170) and efd0a07 (#171), under closed parent #169. Do not restore the
permanent daemon or reconstruct foreground admission. Branch delivery is distinct
from merge/deployment status.

#162 plans partial coverage of #134 (browser/text search), #107 (metadata UX) and
#141 (explicit references). Their residual scopes stay open; #130 still owns remote
expansion and #168 the general cold-start/request/SSE/passive-traffic policy.
#127 stays completed under textual map #98: reuse the one Candidate Dossier.
The historical Wave 2 implementation record below is preserved.

`updated`: 2026-10-12

This is the sole authoritative Wave 2 handoff. Older case-by-case handoffs were consolidated here and removed after the `dev -> main` integration.

## #174 — Home intake backend, Etapa 1

Em 2026-10-12, a Etapa 1 da #174 foi implementada no branch
`codex/issue-174-home-intake`, a partir de `bb0f8c2510c31b453c8b0bbcaf4c839021861766`.
O recorte concluído é somente preparação/interpretação transitória antes do Workspace:

- sessão process-local com ID aleatório, token em `X-Preparation-Token`, expiração e
  limpeza de temporários no shutdown;
- upload multipart limitado a 25 MiB por arquivo, 100 MiB por sessão e 20 arquivos,
  com caminho interno gerado, nome externo sanitizado, detecção por conteúdo e rejeição
  explícita de formatos não suportados/OOXML;
- reuso de `pdf_extraction` e das funções atuais de seleção/cobertura de `full_context`,
  preservando o limite de 100 páginas e 100 mil caracteres e expondo aviso real quando
  a cobertura é parcial;
- agente AGY preparatório separado do Maestro, em `CREATE_ONLY`, sem subagentes,
  persona/skills/tools de Workspace, PNCP ou Research Referential; as únicas tools são
  listar fontes, ler fonte e publicar proposta;
- proposta Pydantic `schema_version=1` para Pesquisa de Preços e Benchmarking, com
  quantidade nullable, unidade obrigatória para item incluído em Preços, ausência de
  itens em Benchmarking, referências de fonte validadas e reparo no mesmo turno após
  rejeição estruturada de `publicar_proposta`;
- nenhum Workspace, candidato sintético, chamada PNCP, rev-1, confirmação ou estado de
  discovery é criado nesta etapa. RESUME, edição/retry/remoção, confirmação e descoberta
  permanecem para as Etapas 2 e 3.

Validação local verificada: os 24 testes focais de
`backend/tests/test_entry_preparations_174.py` passaram em três partições
(`10 + 5 + 9`); 4 regressões de fronteira/continuação AGY passaram;
`python -m compileall` passou; `git diff --check` passou. O ambiente local não possui
`pytest-xdist`, por isso a suíte focal foi particionada sem instalar dependência nova.

Limitação deliberadamente mantida conforme a spec: o binding pré-Workspace consegue
reusar o extrator e a seleção/cobertura de `ler_documento`, mas o verificador estrutural
de legibilidade desse tool está hoje fechado dentro do fluxo vinculado a
Workspace/candidato. Reutilizá-lo exigiria criar identidade sintética ou refatorar o
leitor compartilhado. A Etapa 1 não faz isso: ausência de texto extraído vira fonte
`failed`, enquanto casos de texto curto seguem a capacidade atual do extrator e sua
cobertura. Containers também conservam a cobertura que o extrator atual consegue
reportar, inclusive totais desconhecidos. Melhorar esses limites pertence à trilha
documental, sem ampliar a #174.

## #174 — Home intake backend, Etapa 2

Em 2026-10-12, a Etapa 2 da #174 foi implementada no mesmo branch
`codex/issue-174-home-intake`, sobre a Etapa 1. O recorte continua estritamente
pré-Workspace e adiciona somente a iteração da conversa preparatória:

- o primeiro turno permanece `CREATE_ONLY`; turnos seguintes usam `RESUME` com o
  `sdk_conversation_id` já pertencente à preparação e o mesmo `save_dir` transitório;
- uma retomada que devolva outro `conversation_id` é tratada como falha recuperável,
  sem aceitar recriação silenciosa da conversa;
- cada novo turno recebe a proposta validada atual e a orientação adicional do usuário
  no contexto; uma nova proposta só substitui a anterior depois de publicação válida;
- publicação inválida continua retornando ao agente erro estruturado de schema/domínio/
  referências, permitindo correção e nova publicação dentro do mesmo turno;
- falha no RESUME conserva proposta e versão anteriores, libera a sessão e não tenta
  fallback para uma nova conversa; token e isolamento process-local permanecem os da
  Etapa 1;
- não foi criado histórico durável de drafts/recovery, Workspace, Research Referential,
  candidato, chamada PNCP ou qualquer parte da Etapa 3.

Validação local verificada após a Etapa 2: **29 testes** de
`backend/tests/test_entry_preparations_174.py` passaram; **8 testes** de regressão do
contrato/continuidade AGY passaram (`PersistentLocalOpenAIAgentConfig`, persistência de
identidade, validação de conversation ID e harness empacotado); `python -m compileall -q
backend/app backend/tests` passou; `git diff --check` passou sem erro de whitespace.

## #174 — Home intake backend, Etapa 3

Em 2026-10-12, a Etapa 3 da #174 foi concluída no mesmo branch
`codex/issue-174-home-intake`, sobre as Etapas 1 e 2. O recorte implementado começa
somente após confirmação explícita da preparação e transforma o snapshot validado em
estado durável de Workspace:

- a confirmação revalida o proposal JSON atual, rejeita sessão ocupada/stale, fonte
  falha, proposta ausente/inválida e Pesquisa de Preços sem item incluído; Benchmarking
  continua exigindo objeto, sem itens e com intenção inicial opcional;
- `Idempotency-Key`, token, comando e snapshot são persistidos por hash em recibo
  durável; replay devolve o mesmo Workspace/rev-1 mesmo após descarte da preparação e
  duas chaves para a mesma preparação não criam Workspaces duplicados;
- uma transação cria o Workspace real, `display_title` opcional, configuração canônica,
  primeiro Research Referential `rev-1`, manifest final das fontes e o plano da
  descoberta inicial; falha intermediária faz rollback e remove cópias finais parciais;
- fontes confirmadas são copiadas para armazenamento definitivo com nome gerado e hash
  verificado; manifest preserva `source_id`, nome, hash, tipo, tamanho, cobertura,
  warning e caminho relativo, sem transportar caminho temporário privado;
- Pesquisa ampla confirma `tipo_busca=ambos`; economicidade de atas confirma somente
  `atas` vigentes. Quantidade/total ausentes não são inventados e unidade permanece
  obrigatória para item de preço incluído;
- a descoberta PNCP pós-commit mantém estado durável `pending/running/complete/failed`,
  cursor por fonte/termo/página, orçamento de 200 hits brutos por fonte e lease; Editais
  precedem Atas, cada cursor consome exatamente uma página bruta do PNCP, inclusive
  itens descartados pelo parser, lotes persistidos preservam deduplicação/ordem e falha
  mantém parcial;
- retry explícito reutiliza o mesmo Workspace e referencial, recomeça do cursor
  persistido e volta a `pending`; GET expõe progresso/erro público real e volta a acordar
  trabalho `pending/running` ao reabrir, permitindo recuperar lease expirado sem polling
  permanente. O kickoff após confirmação e retry é acordado em background e testes usam
  gateways/wakers fake, sem chamadas PNCP externas;
- `GET /entry-reference` projeta a base tipada da revisão ativa com manifest final e
  `GET /entry-sources/{source_id}` serve somente o original apontado pelo manifest,
  validando confinamento do caminho e SHA-256 antes da resposta;
- limpeza transitória pós-commit é best-effort; falha não desfaz o Workspace e um replay
  posterior tenta a limpeza novamente sem criar nova revisão.

Validação local verificada da Etapa 3: **46 testes focais** passaram
(`test_entry_preparations_174.py`, `test_entry_discovery_174.py` e
`test_entry_workspace_api_174.py`); **90 regressões** relacionadas a Workspace Core,
referencial/decisões, Procurement e endpoints passaram, com 5 skips preexistentes;
`python -m compileall -q app tests`, `git diff --check` e `alembic heads` passaram,
mantendo `f174a1b2c3d4` como único head.

### #174 — correções de Spec aceitas após revisão

Ainda em 2026-10-12, quatro achados de Spec aceitos foram corrigidos no branch
`codex/issue-174-home-intake`, sem ampliar o escopo da issue. Os commits funcionais são
`d2dfbfb` e `a5b229d`:

- foram adicionados os contratos HTTP faltantes de PATCH da preparação, remoção/retry
  de fonte, PUT humano da proposta e abandono da preparação, todos sob o token da sessão
  e com bloqueio de versão/turno quando aplicável;
- alteração material de texto/modo e upload de nova fonte invalidam a proposta atual;
  remoção invalida somente a proposta afetada e preserva as demais fontes; retry atua
  somente sobre fonte `failed`;
- confirmação excepcional de item com base oficial continua proibida à publicação do
  agente, mas o PUT humano pode registrá-la explicitamente sob `expected_version`; a
  confirmação posterior revalida esse JSON já autorizado pelo usuário;
- abandono durante turno ativo cancela o trabalho antes da limpeza; a janela entre a
  reivindicação do turno e o início do SSE também é protegida, impedindo que o agente
  execute depois de a sessão ter sido abandonada;
- a descoberta inicial agora diferencia página PNCP realmente vazia de página com hits
  brutos em que nenhum registro pôde ser parseado. O segundo caso termina publicamente
  em `failed`, preservando o vazio legítimo como `complete`; `ingestion.py` e seus
  callers compartilhados não foram alterados.

Validação local após essas correções: **55 testes focais** passaram nos três arquivos
da #174; **86 regressões** focadas em ingestion, Procurement e Workspace passaram, com
5 skips preexistentes; `python -m compileall -q app tests`, `git diff --check` e
`alembic heads` passaram, mantendo `f174a1b2c3d4` como único head. Nenhuma
issue remota, PR, push, merge, Railway, dado ou segredo foi alterado nesta etapa.

### #174 — P2 da re-review Spec: preservar exceção humana no turno AGY

Em 2026-10-12, o P2 da re-review Spec foi corrigido no branch
`codex/issue-174-home-intake`. O PUT humano continua sendo o único caminho que cria
`confirmacao_excepcional=true`; em turnos AGY posteriores, a publicação pode preservar
essa exceção somente quando `item_key` e a base oficial completa
`(sistema, codigo, source_ref)` coincidirem exatamente com uma autorização já presente
no JSON atual. Item novo ou alteração de `codigo`/`source_ref` recebe
`invalid_proposal`, e o snapshot humano anterior permanece atual para correção pelo
agente. `allow_exception_confirmation` não foi relaxado globalmente.

Validação local desta correção: **59 testes focais** da #174 passaram; **73 regressões**
relacionadas a ingestion, Procurement, Workspace, decisões e Pesquisa de Preços
passaram; `python -m compileall -q app tests`, `git diff --check` e `alembic heads`
passaram, mantendo `f174a1b2c3d4` como único head.

## Resume here

For current work, read this handoff first and then follow only the canonical references it names. Historical plans, philosophy notes, research records and old unchecked checklists do not define the current implementation order.

The accepted #94 plan is now captured in:

- [`deep_analysis_investigation.md`](../architecture/deep_analysis_investigation.md) — complete high-level behavior;
- [`deep_analysis_investigation_engineering_spec.md`](../architecture/deep_analysis_investigation_engineering_spec.md) — settled medium-level engineering contract;
- [`deep_analysis_investigation_tickets.md`](../architecture/deep_analysis_investigation_tickets.md) — executable seven-ticket tracer-bullet order;
- [ADR-006](../adr/ADR-006-subagent-architecture.md) — adaptive, resumable/replaceable child trajectories under one Maestro;
- [ADR-016](../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md) — Workspace-first adaptive UX, safe activity and steering;
- [`maestro_workspace_intelligence.md`](../architecture/maestro_workspace_intelligence.md) — canonical integration with Referential, Dossier, ledgers, HITL and memory;
- [`CONTEXT.md`](../../CONTEXT.md) — canonical terminology;
- [`procurement_product_notebook.md`](../roadmap/procurement_product_notebook.md) — dated practitioner knowledge and explicitly deferred questions.

Do not reconstruct #94 from the July/August Deep Analysis drafts, the NotebookLM philosophy proposal, `PROJECT.md`, or the historical `planned_features.md` checklist.

**Recovery checkpoint cleared (2026-09-12):** after an automatic context compaction
exposed that some accepted high-level nuances were no longer active in reasoning, the
original planning conversation was recovered from `conversa_planejamento.txt` and
reconciled into `deep_analysis_investigation.md`. The user accepted that parent plan
and two logic scenarios covering adaptive 200-candidate breadth/selective depth and
incremental Workspace growth. The engineering spec then passed the Ask Matt
`/to-spec` + `/to-tickets` readiness gate: user stories and traceability were made
explicit, and the implementation trail was resized from five overloaded slices to
seven agent-sized tracer bullets. The high-level spec remains the mandatory parent;
#147 may now start from the audited trail.

## Current repository state

- **Serverless hydration trail #169–#171 (2026-09-28):** #169 is the parent
  specification. #170 is committed as `ecbb11d` on
  `codex/serverless-hydration-169-171` with the validated `wake -> drain -> idle`
  background coordinator. #171 is implemented in the dedicated worktree/branch
  `codex/issue-171-foreground-priority`, based on `ecbb11d`: foreground Procurement
  admission now pauses subsequent background resource starts while preserving
  already-running I/O, and `/api/hydration/wake` plus `/api/hydration/status`
  expose only bounded acknowledgement/lifecycle/session fields. The full backend
  suite is green locally (954 passed, 10 skipped); `pytest-xdist` is declared but
  unavailable in this environment, so that run was serial. Independent
  Spec/Standards review and final integration are still pending. Keep this trail
  separate from `main` until that review closes.

- The accepted #94 high-level architecture/UX pass, recovery and scenario decisions
  are committed on `codex/issue-94-engineering-spec`; throwaway prototype sources are
  preserved separately on `codex/issue-94-scenario-prototype` (`713c206`, `eb983a0`).
- The current engineering/audit pass is on `codex/issue-94-engineering-spec`; preserve the untracked raw `prompt agy.txt` reference capture and `.codex-remote-attachments/`.
- PR #114 integrated Wave 2 into `main`.
- PR #124 integrated the modular backend refactor (#115-#122).
- PR #125 fixed the remaining cross-platform CI blocker from #108; #108 is closed.
- PR #140 integrated the canonical Candidate Dossier (#127), implemented in `e7a362c` and merged through `53cfec5`.
- PR #142 integrated the ConfigPage visual refresh (#138), implemented in `cf60f82`.
- PR #144 integrated the synthetic AGY provider compatibility probe (#109), with the follow-up pacing correction from #145 in `e287167`.
- PR #143 integrated structured PNCP observability (#136) in `65b0d325`.
- The mobile experience (#137) was integrated directly from `d23b104` through merge `4601195`.
- PR #154 integrated Investigation continuity across conversation deletion (#152).
- PR #155 integrated focused adaptive Investigation reads and child trajectories (#148).
- PR #156 integrated durable active-turn steering (#149).
- The cumulative base used for #151 contains the completed #153 wide-investigation
  behavior and #150 Research Artifact/trajectory UX.
- #151 is implemented and validated in the dedicated
  `codex/issue-151-consolidation` branch. The independent review corrections are
  applied and final validation is green; integration/CI remain the closing gate. It
  removes the superseded parallel Deep Analysis transport, consolidates product evals
  and normalizes provider launch attribution.
- #97 is now the only remaining Railway DEV runtime cutover proof for #94 after #151
  is reviewed and integrated.
- New work should start from current `main`; the Candidate Dossier follow-up is complete and its dedicated branch is no longer needed.

Wave 2 is already contained in `main`. There is no pending Wave 2 merge.

## Final Wave 2 status

The Wave 2 behavior release gate is complete. The user manually reran the complete in-scope Railway DEV matrix against the final audited product and reported every in-scope case green:

- cases 1–10: green;
- cases 13–19: green;
- cases 11–12: deliberately deferred Deep Analysis scope.

The final isolated Chromium validator run for cases 16–19 was GitHub Actions run `34078545038`; all four passed against Railway DEV.

Issues already closed after stabilization include #84, #87, #88, #95, #99, #110, #127, #136, and #137. #138 is also complete and closed after PR #142.

## Current next order

The post-refactor decision supersedes the earlier sequencing recorded in this handoff:

1. **Candidate Dossier is complete**, with the canonical focused candidate record and bounded projections consumed by `Focus Packet` and `obter_detalhes_candidato` integrated in PR #140.
2. **#94 is the active feature; its high-level plan and post-recovery engineering audit are accepted.** Deep Analysis is an adaptive investigation intent coordinated through a durable `Investigation`; Maestro remains the sole root and evidence remains application-owned.
3. **#151 is review-ready.** The cumulative #147/#152/#148/#149/#153/#150 behavior is
   exercised as one Investigation product path; fixed Deep Analysis endpoints/stream
   transport are gone, product evidence evals hard-fail unsafe provenance, and public
   provider launch attribution is normalized even when AGY omits accepted launches
   from its ordinary step stream.
4. **#97 is the only remaining #94 runtime gate:** final end-to-end Railway DEV
   validation/cutover after #151 review/integration. It is not a second Deep Analysis
   implementation issue. RAG (#62), NotebookLM (#63) and external long-research
   harnesses remain replaceable future strategies unless separately selected by evals.

Backlog cleanup completed with this planning pass: #64 (old Document Intelligence PRD), #101 (parallel durable intent model) and #132 (ad-hoc investigation map) are superseded by #94; #62/#63/#100 are no longer `ready-for-agent`; old Benchmarking/ETP issues #5–#7 retain product ideas but must be re-specified against the current canonical architecture before implementation.

#108 is complete and closed after PR #125.

Future/planned reasoning work remains separate: #111 (provider-aware reasoning effort) and #112 (multiple interleaved reasoning spans preserved across tools/reload). The synthetic provider compatibility probe (#109) is complete.

## Settled behavior contract

1. HITL resumes the same live turn. The agent may answer a checkpoint, reason, call a real tool, ask a distinct checkpoint, and continue to one terminal response.
2. Replaying the exact same HITL question/options in that turn reuses the accepted answer and does not open another modal. A genuinely different question creates a new checkpoint.
3. Required HITL paths include simple question -> final answer, question A -> real tool -> distinct question B -> final answer, and exact replay of question A without another modal.
4. Two real calls to the same tool execute twice and create two distinct, ordered, canonical activity entries.
5. Public activity exposes canonical names and safe child identity only; it must not leak raw provider/tool payloads, secrets, private trajectory IDs, conversation IDs, parent-turn internals, checkpoint internals, or hidden chain-of-thought.
6. Same-conversation overlap produces a local conflict while the first stream continues; other conversations/workspaces remain independent.
7. Cancellation persists as `Stopped`, freezes text and elapsed time, survives reload, and creates no empty assistant bubble.
8. Reload preserves selected conversation, message/activity attribution, terminal state, timer state, and retry behavior.
9. Loops, `error in input stream`, empty completed turns, durable duplicate answers, shared-session DB errors, stale timers, and cross-conversation/workspace contamination are regressions.

The fixed welcome message is not a durable assistant answer and must be excluded from duplication oracles.

## Validation evidence retained

Final Wave-focused validation before integration:

- backend Wave-focused suite: `137 passed, 5 skipped`;
- frontend unit suite: `140 passed` across 18 files;
- frontend production build: passed;
- frontend lint: zero errors;
- `git diff --check`: clean;
- user manual Railway DEV matrix: cases 1–10 and 13–19 green.

The Vitest configuration was tightened so plain `npm test` no longer discovers Playwright E2E files under `frontend/e2e/`.

Integration CI was compared against the old `main` baseline rather than pretending pre-existing failures were introduced by Wave 2:

- old `main` backend CI: `15 failed, 608 passed, 6 skipped`;
- PR #114 backend CI after the two test-only fixes: `13 failed, 703 passed, 6 skipped`;
- frontend CI and Docker image build passed;
- post-merge `main` frontend passed; backend still failed on the same baseline cross-platform/test-environment categories, so the deploy job was skipped.

Those baseline CI failures were tracked by #108. The final remaining `AGY_STORAGE_DIR` portability failure was fixed by PR #125, and #108 is closed.

### #151 Investigation consolidation validation (2026-09-15)

The final #151 worktree validation is green and deliberately offline except for the
future #97 Railway DEV gate:

- consolidated backend Investigation/runtime/security/evidence/scope matrix, using
  the project venv and `pytest -n 4 --dist=worksteal` across the 21 canonical files
  listed in the engineering spec: **271 passed, 5 skipped, 29 warnings in 102.54s**;
- additional consolidation/module-boundary regression set
  (`test_analysis_stream.py`, `test_issue_97_legacy_paths.py`,
  `test_backend_modular_refactor_122.py`, `test_prompt_modularity.py`, and
  `test_investigation_product_evals_151.py`): **30 passed, 12 warnings**;
- isolated runtime regression for the configurable focused child budget:
  **1 passed**;
- frontend `npm test -- --maxWorkers=4`: **21 files, 163 tests passed**;
- frontend `npm run build`: passed; Vite reports only the existing >500 kB bundle
  advisory;
- frontend `npm run lint`: exit 0 with warnings only; the #151-created dead
  `emitClientToolCall` compatibility helper was removed before this final run;
- backend `python -m compileall -q -j 4 backend/app backend/tests`: passed;
- `git diff --check HEAD`: passed clean (only Git's configured LF->CRLF notices were
  emitted; no whitespace errors).

Provider limitation retained in the contract: pinned AGY `0.1.8` can accept
`START_SUBAGENT` at the public hook boundary without emitting that launch in the
ordinary provider step stream, and it exposes no application-level addressable
"send to child trajectory X" operation. The application records each accepted public
launch and materializes one synthetic application-attributed child only when the
provider stream fails to supply a matching child; private provider IDs never become
canonical provenance. Checkpoint-seeded successors remain the recovery path when
direct provider continuity is unavailable.

The #151 eval seam also makes unsupported/misattributed evidence a hard failure and
forbids pre-#100 Benchmarking synthesis from fabricating canonical admitted evidence
or Findings. Strategy provenance remains governed by ADR-006: materially adapted
ReSum/DeerFlow/Hermes/Step-DeepResearch methods retain licenses/notices and use a
distinct internal strategy identity when changed.

## Railway evidence and constraints

Historical Wave 2 Railway DEV project/environment:

- project `supportive-delight`: `7c3d5110-4b24-46f5-b80f-dcefd175b915`;
- environment `dev`: `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`;
- backend service: `a0583175-4721-4642-b1b8-c3b0213e602b`;
- frontend service: `fa18b42a-addf-4e80-a680-7fded595f652`;
- public DEV frontend: `https://frontend-dev-5151.up.railway.app/`.

The original final gate checkpoint had backend deployment `9c1f7c34-cac6-4b1a-8927-f30f8e13f67f` in `SUCCESS` on `e7a2dcc`, with frontend deployment `a4b29b64-4e6e-45a5-b375-9f3a67dcbc00` also `SUCCESS`.

Wave 2 deploys were produced by normal GitHub branch pushes and Railway automatic redeploys. No `railway up`, `railway redeploy`, or `railway restart` was used for the stabilization corrections.

## Consolidated engineering history worth retaining

### Case 10 — checkpoint replay/hydration regression

The backend had already completed the HITL turn, but the frontend adapter reapplied a historical checkpoint when later SSE text arrived. That changed local status back to `checkpoint`, reopened a generic modal, and reload could restore an already-answered checkpoint.

The fix resolved only the accepted checkpoint activity, resumed the local turn, and restored checkpoints on hydration only when their durable turn still had `waiting_for_input`. The resulting Railway case 10 passed, including modal closure after reload.

### Cases 11–12 — document tools and Deep Analysis lessons

Historical document-tool defects found while probing Deep Analysis included:

- RouterLLM fallbacks calling nonexistent `.chat()` instead of `.invoke()` / `AIMessage.content`;
- `ItensList` fallback validation omitting required `resumo_contextual`;
- missing `CandidateDecisionState` import in referential revision resolution;
- `ler_documento(estrategia="auto")` selecting an unimplemented RAG path for PDFs over 20 pages instead of the existing bounded full-context path.

The focused document-tool correction had `59 passed` at its checkpoint and was later incorporated into the Wave development history.

Deep Analysis testing also established several architectural constraints that remain relevant for #94:

- AGY remains owner of orchestration; do not recreate a second top-level deep-analysis orchestrator.
- Parent/child attribution must use public hooks/trajectory identity rather than private SDK transcripts.
- `start_subagent` can be accepted by a public hook even when the launch is absent from the normal received-step stream; child attribution therefore cannot depend only on that stream event.
- Frontend activity identity must include trajectory/child attribution so parent and child updates sharing a step name do not overwrite each other.
- A green UI/termination test does not prove document-analysis quality. One historical case 11 run completed with a visible child and persisted output while the model's candidate/file claims were still not independently validated. #94 must test attribution and behavior separately from substantive analysis quality.
- Model rejection via a hook does not remove a tool from the model's available menu. For direct Deep Analysis commands, the parent tool surface was narrowed so document work belongs to the child while the same AGY/RouterLLM loop remains in control.

Cases 11–12 were intentionally removed from the Wave 2 release gate and are the historical basis for #94 rather than unfinished Wave 2 blockers.

### PNCP items/cache regression diagnosis

A historical regression analysis found two backend failure modes worth keeping as regression knowledge:

1. PNCP metadata may return `itens` as a HATEOAS URL/object rather than `List[dict]`. Treating that link as item data caused Pydantic validation failure, prevented `metadata_json` from being cached, and made reopening candidate details look like repeated slow refetching.
2. Estimated-value calculation treated `meta_obj.itens` elements as objects although they are dictionaries, causing attribute access errors.

When this area is changed again, tests should cover HATEOAS `itens`, actual item enrichment, persisted metadata cache, and dictionary-based estimated-value calculation. Do not blindly reapply the old proposed patch without checking the current code first.

### File-format/runtime caution

`frontend/entrypoint.sh` must remain LF-only. CRLF previously produced `BACKEND_PORT: bad variable name` in Railway.

## Current future queue

- #94 — implementation is complete through the review-ready #151 consolidation; close
  only after #151 receives commit/test/review evidence.
- #97 — the only remaining runtime proof: end-to-end Railway DEV
  verification/cutover after #151 integration, not a competing implementation track.
- #111 — provider-aware reasoning effort / thinking level.
- #112 — preserve independently expandable reasoning spans interleaved with tool calls and reload.

Wave 2 itself is complete and merged. Future work should start from current `main`, not from the historical Wave 2 worktrees or deleted case handoffs.

