# Proposta para hidratação global e abas ociosas com baixo consumo

Data: 2026-11-20. Estado: ações 1–6 da seleção eficiente implementadas e auditadas
localmente; abas ociosas e implantação/soak permanecem pendentes. O
sequenciamento e os critérios de aceite foram detalhados e substituídos pelo
[plano do hidratador mínimo](minimal_hydrator_execution_plan.md). Este documento
preserva o contexto da proposta revisada e não substitui o ADR-003.

## Objetivo e comportamento esperado

Hidratar todos os workspaces até esgotar o trabalho útil, mesmo sem usuário ativo,
com pouca CPU, memória limitada e encerramento do executor ao terminar. Abas
esquecidas, inclusive visíveis, devem parar de produzir tráfego automático.

O usuário esclareceu que a hidratação global é funcionalidade esperada. A restrição
ao workspace ativo implantada no DEV pelo commit `55d1564` não atende a esse
requisito. Substituí-la pela seleção global eficiente, preservando as otimizações
independentes de imports e threads. A economia obtida pela restrição não constitui
validação de desempenho da hidratação global.

Referências de comportamento:

- [ADR-003](../adr/ADR-003-background-scheduler-for-pncp-metadata.md).
- [Observabilidade e semântica do PNCP](pncp_observability.md).
- [Atualização progressiva do browser](workspace_browser_editais_atas_spec.md).

## Contrato da hidratação a preservar

- Um único executor segue `wake -> drain -> idle`; startup, abertura de workspace
  e commit de candidato elegível são eventos naturais de despertar.
- Candidato em foco tem preferência; depois vem o workspace ativo e, em seguida,
  os demais workspaces pela ordem global de atualização já estabelecida.
- Metadados ausentes têm a precedência existente. A seleção complementar mantém
  cobertura dinâmica 70/15/15, desempates e preferência por recursos nunca tentados.
  Uma fila FIFO simples não reproduz esse contrato.
- Preservar a economia da primeira consulta de metadados quando a descoberta de
  Edital já contém o resumo aceito; candidatos legados ou provenientes de Ata
  continuam seguindo suas regras atuais.
- Procurement permanece dono do cache, validade, compartilhamento de aquisições,
  admissão com prioridade foreground, tentativas, `Retry-After` e cooldown do PNCP.
- Preservar os intervalos de 300 ms, 5 s e 10 s. O background trata dados e listas
  de arquivos, sem baixar documentos, executar OCR ou carregar LLM.
- Falhas esgotadas ficam adiadas naquela sessão; recursos independentes continuam.
  O executor termina em `idle_complete` ou `idle_deferred`, sem loop ocioso.
- Eventos durante a última verificação de fila vazia não podem ser perdidos.
- Leituras de status não iniciam aquisições nem uma nova rodada de hidratação.

## Seleção eficiente sem uma segunda fonte de verdade

O seletor atual reconstrói candidatos e consulta os estados de cinco recursos por
candidato para escolher cada próxima unidade. As leituras individuais de cache
abrem sessões e decodificam os dados completos. Repetir isso ao longo de uma rodada
amplifica consultas, CPU e alocações. A escala desse custo precisa ser medida.

A proposta inicial é otimizar os módulos existentes:

1. Ler candidatos com projeções pequenas e paginação, sem materializar todos os
   campos ORM e seus JSONs apenas para decidir a seleção.
2. Obter estados de recursos com consultas agrupadas e projeções compactas atrás
   da interface de Procurement, mantendo a interpretação de cache nesse módulo.
   O atual `read_cached_batch` ainda chama leituras individuais em laços; seu nome
   não significa que o acesso ao banco já seja agrupado.
3. Manter um índice reconstruível de pendências e cobertura durante a rodada.
   Guardar identidades, estados e contadores, sem reter todos os corpos adquiridos.
   Limitar lotes e medir o espaço desse índice com o acervo real.
4. Atualizar as unidades afetadas por conclusão, novo candidato, mudança de foco
   ou prioridade. A seleção continua dinâmica, com as mesmas regras existentes.
5. Revalidar a aquisição selecionada pelo Procurement para aproveitar sucesso
   foreground concorrente; conferir candidato e escopo antes de aplicar a projeção.
6. Ao acabar, encerrar o executor e liberar suas estruturas. Banco e cache seguem
   como fontes de verdade; reinícios reconstroem o trabalho por essas fontes.

Auditoria de 2026-11-20 das ações 1–4: **cumpridas localmente**. Candidatos e estados
de cache são lidos em lotes limitados; o índice de sessão retém somente snapshots
compactos; seleções seguintes não repetem SQL global; e commits de candidatos
reconstroem somente o workspace afetado. Em 5.019 candidatos, o índice acrescentou
15,83 MiB e 100 seleções consumiram 0,03125 CPU-s; uma alteração em workspace com
169 candidatos releu somente 169 candidatos, sem reconstruir o corpus global.

Fechamento das ações 5–6 em 2026-11-20: a aquisição selecionada volta a passar pelo
`ProcurementAcquisition.hydrate`, que relê o cache e preserva coalescing/prioridade
foreground antes de I/O remoto. Ao terminar a rodada, o coordenador agora libera não
apenas a thread e os índices de seleção, mas também os conjuntos reconstruíveis de
recursos concluídos, adiados, excluídos e foco cedido. A regressão afetada terminou em
197 testes passando.

Não introduzir inicialmente Redis, fila persistente paralela, worker permanente
de polling ou agendamento automático de retentativas. Essas escolhas exigiriam
outra decisão, além da otimização do seletor.

## TTL e término das rodadas

Preservar os valores atuais: TTL padrão de 90 dias para sucesso não vazio e cinco
minutos para vazio válido. Recurso concluído não volta à mesma rodada por vencer
durante sua execução. Existe regressão específica em
`test_pncp_outage_semantics.py::test_expired_empties_do_not_reenter_same_scheduler_drain`.

O simples passar do tempo não inicia uma rodada. Uma nova rodada por evento natural
pode atualizar recursos vencidos e tentar recursos antes adiados. Os controles de
conclusão e adiamento são hoje da sessão em memória. Preservar uma mesma rodada
através de reinícios seria uma mudança adicional, não requisito desta otimização.

Se não houver trabalho imediatamente elegível, encerrar. Não manter consultas
periódicas ao banco para procurar mudanças de TTL ou acordar apenas para status.

## Abas esquecidas

Criar um controle compartilhado de atividade no frontend, consumido por todas as
atualizações automáticas. Não enviar heartbeat de presença ao servidor.

| Situação | Regra proposta |
| --- | --- |
| Aba visível e interação recente | Atualizar apenas os dados acompanhados pela tela. |
| Aba escondida ou navegador minimizado | Suspender leituras automáticas imediatamente. |
| Aba visível sem interação por 120 segundos | Suspender leituras automáticas; parâmetro inicial a validar. |
| Retorno à aba ou interação real | Agrupar eventos próximos e fazer uma sincronização dos dados exibidos. |
| Hidratação em `idle_complete` ou `idle_deferred` | Encerrar o acompanhamento periódico. |

Interação inclui teclado, clique/toque e rolagem. Visibilidade e atividade são
avaliadas no navegador. Ao suspender, cancelar timers, retentativas de observação
e leituras automáticas dispensáveis; não reenviar comandos na retomada. Dados
existentes permanecem na tela com indicação discreta de atualização pausada.

Aplicar o controle ao polling de `ConfigPage` (hoje a cada 15 s sem proteção de
visibilidade), `CandidateQueue` (hoje a cada 10 s durante `draining`, com proteção
de visibilidade), consultas de status e demais reconexões de observação.
Várias abas não devem multiplicar consultas equivalentes; avaliar coordenação local
entre abas, sem tráfego de presença ao backend.

Inatividade da interface não cancela a hidratação no servidor. Não abortar um
stream de execução do Maestro indiscriminadamente: revisar a relação entre conexão
e execução antes de desconectá-lo. Operação real em andamento pode manter sua
conexão até terminar; depois não deve restar conexão de status com heartbeat.

O Railway detecta ausência de tráfego de saída, inclusive respostas e tráfego
privado. Após terminar o trabalho e silenciar as abas, o sleep normalmente ocorre
em cinco a dez minutos, conforme a
[documentação de Serverless](https://docs.railway.com/deployments/serverless).

## Consumo observado e orçamento ainda não validado

As medições abaixo são do DEV com hidratação global desativada pela restrição de
escopo. Não demonstram o custo da versão global otimizada.

| Situação | Memória | CPU em relação a um núcleo |
| --- | --- | --- |
| Backend leve e acordado, sem trabalho relevante | Cerca de 108–111 MiB observados | Cerca de 0,18–0,30% observados |
| PostgreSQL no período observado | Cerca de 142 MiB | Próxima de zero |
| Servidor do frontend quando acordado | Cerca de 4 MiB | Próxima de zero |
| Backend com hidratação global otimizada | Orçamento provisório de 150–250 MiB | Meta provisória de média abaixo de 5% |

O orçamento é referência para avaliação, não previsão medida, teto configurado ou
autorização para mudar limites do Railway. Buscar resultados mais próximos do piso
observado e CPU média próxima de 1% seria melhor para execuções de vários dias;
5% é uma referência inicial de investigação, não um consumo inevitável ou desejado.

Enquanto o hidratador executar dentro do backend web, manterá acordado o processo
web completo, inclusive durante esperas de 5–10 segundos. Espera bloqueante poupa
CPU, mas não elimina sua memória residente. O volume de registros no banco não
deve produzir crescimento contínuo da memória do executor.

Imports tardios reduzem a inicialização, mas não descarregam bibliotecas depois do
uso. Se Maestro/LLM tiver sido utilizado nesse mesmo processo, a memória pode
permanecer maior enquanto a hidratação o mantiver vivo. Documentos ou respostas
volumosas podem criar picos; não prometer 111 MiB para toda a vida do processo.

## Custo por tempo acordado

Preços consultados em 2026-11-20 para containers: RAM de US$ 10 por GB/mês e CPU de
US$ 20 por vCPU/mês. Fonte: [preços do Railway](https://docs.railway.com/pricing/plans).
Para os cenários abaixo, usar mês de 30 dias e GB da cobrança; os valores são
aproximações, não conversão exata dos orçamentos em MiB.

`custo = (10 * RAM_GB + 20 * CPU_vCPU_media) * horas / 720`

| Cenário constante do backend | 24 horas | 72 horas | 30 dias |
| --- | --- | --- | --- |
| 0,15 GB e CPU média de 1% | US$ 0,057 | US$ 0,17 | US$ 1,70 |
| 0,20 GB e CPU média de 2% | US$ 0,080 | US$ 0,24 | US$ 2,40 |
| 0,25 GB e CPU média de 5% | US$ 0,117 | US$ 0,35 | US$ 3,50 |

Esses cenários incluem somente RAM e CPU do backend. Banco, volumes, egress,
outros serviços e regras de franquia/mínimo do plano são contabilizados à parte.
O PostgreSQL observado adiciona aproximadamente US$ 0,05/dia de RAM, mesmo quando
o backend dorme. Cada ponto percentual contínuo de uma vCPU equivale a cerca de
US$ 0,20 em 30 dias; 0,10 GB contínuo equivale a cerca de US$ 1,00 nesse período.

## Alternativa para avaliar se o processo web dominar o custo

Separar o runtime de hidratação do runtime web pode permitir que a API durma
enquanto um executor mais enxuto continua a aquisição, preservando seleção e
Procurement. Em 2026-11-20 o usuário permitiu planejar essa separação se a economia
total for comprovada. O plano canônico detalha a comparação Python/Go, a exceção
condicional ao ADR-014 e a coordenação necessária. Linguagem e implantação ainda
dependem dos gates; nenhuma separação foi implementada.

Executar outro processo dentro do mesmo container, mantendo a API carregada, não
elimina automaticamente o custo dela. Um segundo serviço pode duplicar memória
enquanto ambos rodam; comparar o custo total, não apenas o RSS do novo executor.
Não atribuir uma faixa de memória ao runtime separado antes de medi-lo.

## Validação antes de considerar a solução concluída

1. Exercitar todos os workspaces, foco, prioridade, cobertura 70/15/15, novos
   candidatos durante o drain e a transição final para idle.
2. Exercitar cache frio, quente, legado e vazio vencendo no meio da mesma rodada,
   falha/429, aquisição foreground concorrente e reinício do processo.
3. Medir consultas SQL e alocações de seleção com o mesmo acervo, antes/depois;
   procurar crescimento repetitivo proporcional ao acervo em cada unidade.
4. Medir CPU-segundos, memória média/p95/pico e GB-hora por trabalho concluído,
   incluindo PostgreSQL; usar a mesma carga e distinguir aquisição remota e seleção.
5. Observar hidratação sustentada com dados reais e verificar que memória estabiliza
   e CPU entre aquisições fica próxima de zero. Medir também o caso após usar Maestro.
6. Deixar abas de configurações e workspace abertas, escondidas e visíveis sem
   interação: após suspensão, não pode haver leituras automáticas recorrentes.
   Retomar sem tempestade de requisições, perda de estado ou repetição de comandos.
7. Depois de terminar o trabalho, verificar encerramento do executor e sleep real.
   A validação de desempenho em DEV não inclui mudanças em produção.
