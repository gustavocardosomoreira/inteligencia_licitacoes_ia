# Inventário de transições, animações e progresso — UX integrada

`status`: inventário inicial; referências aprovadas identificadas; implementação e aprovação visual por interação pendentes
`atualizado_em`: 2026-10-12
`tracker`: [#172](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/172)
`origem`: requisitos transferidos da #139, decisões do HUB e protótipos aprovados

## Decisão de execução — DECIDIDO

**Checkpoint 2026-10-12:** #162 integrada em main pelo PR #173. Antes de continuar
a integração, conferir a [auditoria do plano mestre](ux_master_plan_audit_2026-10-12.md).
A direção atual é Configurações → Início → Workspace compartilhado; os IDs abaixo
continuam preservados. Seu estado LISTADO/referência APROVADA não comprova integração.

A #172 acompanha a integração das telas e seu movimento na mesma entrega. Transições
entre estados/telas e animações dentro das telas são dois inventários da mesma issue.
A #139 é substituída por esse acompanhamento; seu fechamento não significa que suas
animações foram implementadas.

O gate anterior de concluir #162 foi atendido. Cada fase de Configurações, Início e Workspace
inclui comportamento, estados, transições e microinterações daquela superfície.
A validação transversal final confere consistência e cobertura, sem adiar todo motion
para um acabamento separado.

O usuário verá e aprovará/reprovará cada animação executável, uma por uma. Listar uma
interação aqui não aprova antecipadamente um efeito, duração, biblioteca ou nova feature.

## Referências já aprovadas — DECIDIDO

- **Economicidade de ata:** preservar a animação de pasta/folhas e difusão da revisão
  de preços final (antiga B). O usuário reafirmou essa preferência neste turno.
  Evidência: home-prototype.js, data-economicity-activate, e keyframes
  economicity-sheet-one / economicity-sheet-two / economicity-diffusion no CSS.
- **Rodinha girando + texto:** referência aprovada para atividade real. Já existe no
  protótipo da Home na interpretação e nos arquivos em processamento (status-spinner /
  file-state.processing). Não usar percentual fictício.
- **Aviso geral de status descendente:** barra compacta flutuante entra de cima para
  baixo, mostra texto compreensível e depois desaparece. Falha usa tons avermelhados,
  texto/ícone; a duração, saída e apresentação exata serão aprovadas visualmente.
  Aplicar também à falha de hidratação Ata → contratação-pai, mantendo o motivo e retry
  acessíveis na visão Atas depois que a barra sumir.
- **Maestro real:** preservar a interação dinâmica existente e compatibilizá-la com a
  shell aprovada. O pill stub do protótipo não define a animação do app.

## Como acompanhar cada entrada

Registrar por ID: gatilho e origem/destino; feedback imediato; proposta visual;
estado de execução real; comportamento de sucesso/falha/cancelamento quando existente;
retorno/foco/scroll; versão desktop/mobile e movimento reduzido; link para preview;
opinião do usuário; commit/PR e verificação.

Fluxo de acompanhamento: listado → proposta demonstrável → aprovação/revisão pelo
usuário → integrado e verificado. Uma referência aprovada continua pendente de
integração. Aprovação visual não comprova comportamento de backend.

## T — Transições entre estados e superfícies

| ID | Transição a demonstrar | Continuidade necessária |
| --- | --- | --- |
| T01 | Entrada → Interpretando | Mesma tarefa; texto/arquivos continuam reconhecíveis; feedback imediato no botão e no status. |
| T02 | Interpretando → Revisão de Preços ou Benchmarking | Mostrar o entendimento produzido; objeto e fontes mantêm relação com a entrada. Só revelar dados realmente recebidos. |
| T03 | Arquivo em processamento → falha parcial → corrigido/removido | Preservar entradas válidas; ação de criar continua bloqueada enquanto houver arquivo falho, conforme UX aprovada. |
| T04 | Revisão → editar entrada/objeto → reinterpretar | Conservar edições; explicar alterações materiais e regeneração de termos sem sobrescrever decisões silenciosamente. |
| T05 | Confirmar revisão → criando → Workspace | Manter confirmação visível durante a chamada; abrir browser ao sucesso e comunicar descoberta progressiva. |
| T06 | Criando → falha de criação → nova tentativa | Faixa/alerta sobre a revisão ativa; conservar conteúdo e correções nos dois modos. |
| T07 | Abrir Workspace recente → carregando → retomada | Restaurar estado útil, preferência e dados existentes; distinguir vazio real de carregamento. |
| T08 | Início ↔ Configurações ↔ Workspace e Configurações ↔ roteamento | Continuidade de cabeçalho/tema; retorno, foco e scroll coerentes; não acrescentar etapas. |
| T09 | Editais ↔ Atas | Preservar capacidade, contexto e preferências; contagens e dados correspondem à projeção escolhida. |
| T10 | Pesquisa de Preços ↔ Benchmarking | Mesmo Workspace; restauração de estado próprio. Primeira configuração da capacidade segue seu contrato existente. |
| T11 | Ata → preparando contratação-pai → Editais | Permanecer em Atas até base utilizável e página de destino disponíveis; revelar/abrir o card na posição existente. |
| T12 | Preparando contratação-pai → falha → retry | Conservar Atas e motivo recuperável; aviso geral descendente comunica a falha. |
| T13 | Card fechado ↔ detalhe aberto; trocar card aberto | Continuidade do card e detalhe abaixo/lateral; reconhecer seleção sem mudar foco do Maestro; adaptação responsiva coerente. |
| T14 | Itens ↔ Documentos ↔ Atas ↔ Contratos no detalhe | Mesma contratação; preservar cabeçalho/contexto. Ata expandida mostra seus arquivos conforme #162. |
| T15 | Abrir/recolher painéis de pesquisas, estatísticas e multisseleção | Origem visual no controle fino; transição acompanha espaço disponível; painel coletivo aparece quando a seleção justificar. |
| T16 | Pill Maestro ↔ conversa aberta/recolhida | Shell real: lateral desktop, abaixo/bottom sheet mobile; conversa, composer, leitura e retorno preservados. |
| T17 | Documento/fonte/evidência/artefato/relatório ↔ retorno | Aplicável às superfícies já previstas e disponíveis; preservar origem e posição de leitura. Links PNCP externos seguem navegação normal. |
| T18 | Primeiros candidatos → lista parcial → lista atualizada/vazia/falha | Evitar saltos de posição e scroll; identidade estável; feedback compatível com descoberta/hidratação reais. |
| T19 | Referência/item/pergunta em leitura ↔ editor → salvar/cancelar | Abrir editor próximo ao contexto; um formulário por ação; inserir linha apenas depois da confirmação válida. |
| T20 | Termos de busca/filtros/menu/opções recolhidos ↔ abertos | Expansão discreta e legível; manter a ação principal e o foco acessíveis. |

**Estado T01–T20:** LISTADO / demonstração e aprovação visual pendentes. As jornadas
funcionais já aprovadas permanecem vinculantes. Essa lista cobre situações a validar,
não exige que toda troca tenha uma animação perceptível.

## A — Animações, feedback e progresso dentro das telas

| ID | Interação/estado | Direção inicial e situação |
| --- | --- | --- |
| A01 | Atividade sem medida de progresso: interpretar, criar, carregar ou executar ação | Rodinha + texto específico; referência APROVADA. Mostrar apenas enquanto houver atividade real. |
| A02 | Arquivos: carregando → pronto/falhou; remover/retry | Spinner enquanto processa; pronto permite X; falha local compreensível e retry/remoção existentes. Suavizar entrada/saída sem alterar alturas aprovadas. |
| A03 | Status geral breve de falha/recuperação/conclusão | Barra compacta descendente + texto; padrão APROVADO para demonstração. Localização, tempo e saída aguardam aprovação visual. |
| A04 | Ativar economicidade de ata e voltar à pesquisa ampla | Pasta/folhas/difusão da revisão final; referência APROVADA. Estado final acompanha a ação real; não tornar 700 ms do demo uma espera de backend obrigatória. |
| A05 | Hover/foco/pressionado/selecionado/desabilitado em botões, toggles e opções | Reutilizar linguagem comum, com resposta discreta. Demonstrar estados antes de aprovação. |
| A06 | Favorito, seleção individual/múltipla e contador coletivo | Confirmação pontual; painel/contador acompanham seleção real; preservar distinção entre explorar, selecionar e referenciar no Maestro. |
| A07 | Tabela: adicionar, editar/salvar, remover, item fora da pesquisa | Destacar a alteração por pouco tempo; manter tabela legível e posição estável; reaproveitar modais já aprovados quando houver confirmação. |
| A08 | Atualização/hidratação de dados e entrada de candidatos | Feedback discreto na unidade afetada; preservar alturas/ordem/scroll, ausência versus inexistência e valores nullable; sem animação contínua em todos os cards. |
| A09 | Maestro: envio, atividade segura, resposta progressiva, pausa/cancelamento/decisão | Consumir estados reais do runtime; preservar leitura quando usuário está em mensagens antigas. Atividade pública e resposta final continuam distintas. |
| A10 | Configurações: seleção/preview, salvar, validação/teste de modelo e falha | Feedback junto ao controle e aviso geral quando útil; conservar valores e erros corrigíveis; sem criar controles novos. |
| A11 | Menus, tooltip/hover de CATMAT, modal e drawers | Entrada/saída coerente com origem e foco; teclado/toque; nenhuma informação obrigatória depende exclusivamente de hover. |
| A12 | Abrir documento, baixar anexos, gerar artefato/relatório; atualizar estatística disponível | Indicar atividade/progresso quando o recurso existir e o backend fornecer estado; conservar resultados anteriores úteis. Motion específico do mapa que represente transformações de domínio continua condicionado a #128/#131. |

**Estado A01/A03/A04:** referência/padrão APROVADO; execução visual e integração a validar.
**Estado A02/A05–A12:** LISTADO / proposta visual pendente. Só representar operações
existentes ou já previstas no contrato da tela integrada.

## Requisitos herdados da #139

- Fazer inventário durante a preparação/integração do frontend, cobrindo Início,
  Configurações, Workspace, chat/atividade segura, candidatos, PNCP, documentos,
  downloads e demais operações assíncronas presentes nas superfícies.
- Reutilizar componentes/tokens para duração, curva, intensidade e entrada/saída.
  Valores concretos serão escolhidos depois da demonstração inicial; evitar várias
  soluções para o mesmo tipo de estado.
- Vocabulário visual comum: aguardando, executando, concluído, falha, cancelado e
  aguardando usuário, somente quando o estado for efetivamente exposto pelo sistema.
- Progresso determinado exige medida real. Sem numerador/denominador confiáveis,
  usar atividade indeterminada. Nenhuma animação inventa conclusão ou fase da LLM.
- Movimento contínuo sinaliza atividade em curso; conclusão, seleção e confirmação
  usam feedback pontual. Não introduzir atraso artificial para terminar efeitos.
- Texto/ícone/contexto comunicam o significado além da cor ou do movimento.
- Respeitar prefers-reduced-motion, teclado, toque e leitores de tela; o aviso
  flutuante anuncia estado sem roubar foco e a falha recuperável continua acessível.
- Preservar estado e tratar cancelamento, navegação nova e respostas atrasadas. Uma
  transição antiga não pode concluir depois e puxar o usuário de volta.
- Usar as referências visuais aprovadas em Normal/CleanPNCP, abaixo/lateral,
  desktop/meia largura/mobile. Redimensionar a janela não deve gerar animações
  repetidas ou atraso na adaptação.

## Critérios de conclusão por fase da #172

- [ ] Identificar todos os IDs aplicáveis à tela entregue e registrar os adicionais descobertos.
- [ ] Demonstrar cada efeito e registrar aprovação/rejeição do usuário.
- [ ] Integrar com estado real, preservando dados, foco, scroll e recuperação.
- [ ] Validar desktop/mobile, teclado e movimento reduzido.
- [ ] Registrar commit/PR e evidência; manter pendências visuais explícitas.
- [ ] Conferir consistência transversal ao final da integração.

A #172 incorpora os requisitos aplicáveis da #139. Outras issues continuam responsáveis
pelos contratos funcionais e pela semântica de resultados; uma animação não comprova a
conclusão de #162, #100 ou de funcionalidades futuras.
