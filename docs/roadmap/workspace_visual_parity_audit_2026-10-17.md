# Workspace — correção de fidelidade visual, 2026-10-17

Registro de implementação da #172. O protótipo aprovado continua sendo a fonte
visual; este documento registra divergências e evidências, sem redefinir produto.

## Diagnóstico reproduzido

O harness `.scratch/workspace-parity.mjs` renderiza o aplicativo React com APIs
interceptadas e dados de teste, sem criar ou alterar Workspaces reais. A primeira
execução confirmou coluna de ações de 220px no CleanPNCP desktop e coluna ocupando
toda a largura abaixo de 900px. Screenshots locais documentam o contraste com o
protótipo; a barra de ferramentas chegava a 126px a 390/320px.

| Superfície | Divergência encontrada | Direção de correção |
| --- | --- | --- |
| Cabeçalho | Título em barra separada, navegação redundante | Contexto do Workspace no cabeçalho aprovado |
| Barras | Três níveis e seletor de capacidade grande | Composição compacta de Editais/Atas, busca, filtros e capacidade |
| Cards | Estilos inline sobrepunham aparência; decisões e análise ocupavam resumo | Portar resumo e ações finais do protótipo; ações secundárias em menu |
| Normal/CleanPNCP | Mudança de tema da shell junto com aparência do card | Shell compartilhada; moldura/densidade próprias dos cards |
| Painéis | Espinhas de 30px com rótulos verticais e geometria diferente | Espinhas discretas e geometria aprovada, preservando hover e fixação |
| Detalhe | Lateral de 360–420px e abas com outra linguagem | Largura e abas aprovadas; contexto clicável com valores reais |
| Mobile | CSS global forçava formulários de ações abaixo de 900px | Composição própria até 560px, sem sobrescritas genéricas conflitantes |
| Benchmarking | Shell e leitor com outra hierarquia | Mesma shell; conteúdo sem backend permanece explicitamente indisponível |

## Critério de conclusão

### Resultado final da implementação e verificação

Correção local concluída para avaliação do usuário. Foram portadas as barras,
resumos e ações dos cards, shell compartilhada, painéis e detalhe. A leitura da
cascade final corrigiu também a escala do título para 14px, a orientação do
chevron e a faixa de seleção de 3px no CleanPNCP. O painel tem cabeçalho de 14px
e texto auxiliar de 12px; dados indisponíveis não geram métricas fictícias.

- 350/350 testes frontend passaram; 13/13 E2Es Workspace/motion passaram.
- Build, lint e diff-check passaram; permanecem avisos prévios do lint/bundle.
- Harness final passou: ações 116px desktop/44px mobile, barras desktop 48px,
  sem controles recortados e sem overflow nos viewports medidos.
- Detalhe de Edital abaixo associado ao card; lateral de 560px em 1440px.
- Ambos os painéis abrem (340/300px incluindo espinha), com teclado e motion.
- Arquivos de Ata e contratação vinculada verificados nas duas aparências,
  abaixo/lateral (560px), além de reflow em 320px.
- Editais/Atas e Preços/Benchmarking verificados com APIs interceptadas.
- Screenshots finais em `.scratch/workspace-*.png`; protótipos preservados.

O primeiro teste E2E ainda procurava o título redundante no detalhe e o botão
de Workspace já ativo; os seletores foram adaptados à nova composição, mantendo
as asserções de identidade do candidato, animações, foco e navegação. A regressão
real de animação/fechamento causada pela primeira portabilidade do detalhe foi
corrigida e ganhou cobertura. O arquivo de Ata recebeu estilos privados para que
o conteúdo aberto também compartilhe o visual aprovado, não apenas seu resumo.

Não houve nova validação de criação/descoberta/LLM real nem mudança de backend.
O aceite estético final pertence ao usuário e permanece pendente.

Verificação intermediária com as alterações dos agentes ainda em andamento:
ações dos cards passaram a 116px no desktop e 44px no mobile; a barra desktop
passou a 48px. As projeções de Editais/Atas e as capacidades Preços/Benchmarking
renderizaram sem overflow de página em 1440/760/390/320px. Isso não encerra o
aceite: a verificação mais estrita do detalhe lateral ainda falhou, medindo 500px
em vez dos 560px mínimos aprovados. O componente de detalhe segue em implementação.
O cabeçalho compartilhado passou em três testes focais, incluindo navegação para
Configurações sem manter um título de Workspace fora de contexto.

Conferir Normal/CleanPNCP, Editais/Atas, Preços/Benchmarking, detalhes abaixo/lateral,
menus, painéis e larguras 1440/900/760/540/390/320. Preservar seleção, favoritos,
paginação, navegação e motion/reduced-motion. Rodar testes frontend, build e lint.
Aceite visual do usuário permanece pendente após a entrega local.

O total de 60 editais relatado não é explicado por um limite fixo de 60: a descoberta
tem orçamento de 200 hits por fonte e a paginação local usa 50 registros. A origem
exata daquele total exige inspeção da execução real e não é comprovada por esta
auditoria visual.
