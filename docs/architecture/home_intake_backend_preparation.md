# Backend da Início — preparação de contrato

`status`: SUPERSEDED como plano executável; histórico da preparação/decisões
`updated`: 2026-10-12
`tracking`: [#174](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/174), filha de backend da #172

**Fonte atual:** [home_intake_backend_spec.md](home_intake_backend_spec.md), consolidada
em 2026-10-12 e ready-for-agent. Os gates de engenharia abaixo registram o que havia
para fechar durante a preparação; não continuam abertos e não revogam a spec atual.
Não iniciar frontend ou interpretar ready-for-agent como implementação concluída.

## Decisão atual e objetivo

O usuário antecipou este backend à integração de Configurações. O objetivo é
possibilitar a jornada já aprovada, não redesenhar a Início nem criar uma segunda
orquestração de pesquisa: texto/múltiplos arquivos → interpretação corrigível →
confirmação → Workspace com a base correta e descoberta inicial observável.

Este arquivo não é uma spec executável. As propostas de interface e os gates abaixo
precisam ser resolvidos antes de aplicar ready-for-agent e iniciar TDD.

## Correção de direção — DECIDIDO pelo usuário em 2026-10-12

A Início usa um agente de preparação próprio via AGY SDK, separado do Maestro.
O agente lê múltiplos arquivos, cruza informações e pode fazer várias chamadas e
uso de ferramentas antes de apresentar uma sugestão final em JSON estruturado.
Correções, novos materiais e pedidos de revisão continuam na mesma conversa, com
histórico. Não limitar o trabalho a uma única chamada LLM nem reconstruir seu loop
fora do AGY. A inferência reutiliza o bridge/RouterLLM existente.

Manter somente a proposta JSON atual e o histórico de trabalho do agente. Se for
útil persistir esse JSON por seu baixo custo, atualizar um único estado corrente;
não criar uma coleção de rascunhos, revisões referenciais ou arquivos/checkpoints de
retomada próprios. A preparação pode ser transitória: recuperar após reinício,
troca de dispositivo ou abandono não é requisito MVP. Arquivos temporários de
trabalho e o armazenamento que o SDK use para o histórico não equivalem a implantar
um sistema de recuperação durável da preparação.

Todas as iterações acontecem antes de existir Research Referential confirmado.
Somente a aprovação final cria o Workspace e sua rev-01 com a base validada.
Reutilizar ReferentialRevisionService nesse momento, não como mecanismo da conversa
preparatória. A conversa deve ser descartada somente após criação bem-sucedida,
preservando a base e as fontes finais. Falha de criação não apaga a conversa necessária
ao retry. Não transferir esse histórico para a conversa do Maestro.

Rev-01 → rev-02 é a revisão posterior de um objeto já confirmado no Workspace.
Existe infraestrutura de dados, mas sua tela/fluxo UX não foi definido por esta
entrega e permanece fora de escopo. Não projetar o editor dessa revisão por inferência.

## Investigação de tracker e código

- #172 contém as telas, estados e transições, mas não um contrato de intake backend.
- #104, fechada e filha de #98, entregou revisões imutáveis do Research Referential.
  Reutilizar esse mecanismo somente na confirmação final, não reabrir a issue nem
  implementar um segundo referencial ou usá-lo para iterar a preparação.
  Seu texto original menciona TR/múltiplas fontes; o fluxo pré-Workspace não está
  demonstrado pelo caminho de criação atual.
- #7 descreve perguntas proativas e cruzamento com conhecimento empírico. Não é esta
  entrada. #100 conserva o backend de evidência/acompanhamento de Benchmarking.
- A criação atual recebe descrição/critérios/fonte, confirma rev-1 e espera a descoberta
  PNCP antes de retornar. Não recebe arquivos de entrada, rascunho revisado ou modo
  inicial explicitamente nessa chamada. O modo inicial atual é Pesquisa de Preços.
- AGY + bridge/RouterLLM serão reutilizados para um agente próprio de preparação,
  com histórico, instruções de extração e ferramentas limitadas aos arquivos de entrada.
  Não é um turno do Maestro nem uma Investigation de candidatos. O probe de providers
  já demonstra agente AGY isolado, tools/instruções próprias e workspaces vazios;
  isso não comprova que o fluxo multi-turno de intake já esteja implementado.
- Há extração PDF/OCR e arquivos comprimidos com PDFs. Isso não comprova leitura de
  DOCX ou XLSX; reconhecimento de extensão e exportação Excel não são importação.
- Procurement já entrega descoberta/canonicalização; Workspace Core já tem criação
  local, revisões e população. O scheduler entregue coordena hidratação; não assumir
  que já executa um job de descoberta inicial e não restaurar o daemon antigo.

Fontes: HomePage, workspaceStore, CreateWorkspaceRequest, WorkspaceLifecycleCases,
ReferentialRevisionService, WorkspaceCoreService, ProcurementDiscovery, RouterLLM,
pdf_extraction; ADR-009, ADR-010, ADR-014; ux_master_plan, especialmente §2.

## Comportamentos que a UX já decidiu

1. A tarefa é escolhida explicitamente: Pesquisa de Preços ou Benchmarking, sem default.
2. Texto e arquivos são complementares. Nada cria Workspace ou busca PNCP antes da
   confirmação humana da base. A interpretação anterior é rascunho, não rev-1.
3. O agente pode iterar internamente e com o usuário; o backend valida o JSON de saída
   e conserva somente a proposta atual, sem versionar rascunhos. Pesquisa de Preços
   devolve objeto e itens com identificação, descrição, unidade e
   quantidade revisáveis. Ausência/conflito não autoriza inventar unidade/quantidade.
   Preservar a relação dos itens com suas fontes e distinguir correção do usuário.
4. Códigos de sistemas oficiais encontrados nas fontes permanecem identificados com
   base e código reais. Itens assim ficam fora da pesquisa comum por padrão. Inclusão
   excepcional requer a confirmação já aprovada; não atribuir código por suposição
   nem executar validação jurídica externa nova nesta fatia.
5. Benchmarking confirma objeto/fontes. Pergunta ou objetivo é intenção opcional,
   editável/removível; sua ausência não bloqueia. Não criar Findings, respostas,
   metodologia obrigatória ou Research Question confirmada silenciosamente.
6. Termos de busca são revisáveis e derivados do objeto, não da pergunta. Edição da
   matéria-prima pode exigir nova interpretação; não sobrescrever correções humanas
   nem confirmar uma resposta atrasada baseada numa entrada antiga.
7. Falha por arquivo preserva texto e outros arquivos; bloquear avanço até retry
   bem-sucedido ou remoção. Nada de continuar silenciosamente sem a fonte falha.
8. Na revisão de Preços, pesquisa ampla começa em Editais + Atas. Economicidade de
   atas é a ação alternativa exclusiva de Preços e mantém os itens, restringindo a
   pesquisa inicial a atas vigentes. Isso não demonstra economicidade automaticamente.
9. A confirmação final cria a única rev-01 com base validada, modo inicial e fontes.
   O número de mensagens/iterações da preparação não gera rev-02. Retry ou
   duplo envio não podem criar dois Workspaces nem duas campanhas iniciais.
10. O Workspace deve abrir sem esperar toda a descoberta. Vazio inicial, aquisição
    em andamento, zero resultados e falha são diferentes. Retry de descoberta não
    perde a base confirmada nem recria o Workspace.
11. Fontes originais necessárias ao trabalho posterior são vinculadas ao Workspace na
    confirmação, com identidade/proveniência, sem inventar origem PNCP para upload.
    Essa retenção das fontes da base confirmada é diferente de salvar arquivos de
    retomada ou um acervo de rascunhos pré-Workspace.
12. O fluxo antigo permanece utilizável enquanto a nova Início não estiver integrada;
    não consumir a entrada atual como se ela contivesse os novos dados estruturados.

## Interface de teste aprovada — 2026-10-12

Uma interface de aplicação para iniciar/continuar a conversa de preparação,
obter a proposta JSON atual e confirmar a base, antes do Workspace. HTTP e o futuro
frontend consomem essa mesma interface; o agente AGY, os extratores e o transporte
PNCP têm adapters determinísticos nos testes, sem acoplar testes aos detalhes privados.

Testar o percurso externo completo com DB local e adapters determinísticos:

entrada → agente lê/cruza arquivos → JSON atual → usuário corrige/itera na mesma
conversa → confirmação → um Workspace, uma rev-01,
fontes e itens preservados → candidatos visíveis nas projeções existentes.

Oráculos: nenhuma busca antes de confirmar; interpretação nunca vira decisão
automática; histórico da preparação permite continuidade entre mensagens e não
se mistura ao Maestro; muitas iterações não criam revisões referenciais; tentativa
repetida devolve o mesmo Workspace; resposta antiga não vence
uma edição nova; arquivo falho bloqueia; erro de criação mantém revisão; falha da
descoberta é recuperável e não falsifica zero resultados. Não testar atributos privados
nem assumir verde end-to-end a partir de um teste do prompt sozinho.

## Fatias candidatas, ainda não tickets

1. Preparação e fontes: texto, arquivos temporários acessíveis por ferramentas,
   leitura real, estado por arquivo, identificação/proveniência e erros preservados
   durante a sessão. Sem recuperação durável própria ou arquivos de retomada.
2. Interpretação e revisão: agente AGY próprio multi-turno, ferramentas de leitura,
   cross-check, histórico e saída JSON atual validada para os dois modos; correções,
   exclusões de base oficial e termos vinculados à entrada atual.
3. Confirmação e abertura: criar rev-01 com a proposta final aprovada, modo/fontes iniciais,
   idempotência e descoberta progressiva com candidatos canônicos e retry.

Cada fatia segue TDD, commit e revisão. Não publicar fatias como prontas antes de
resolver o contrato completo, nem alterar aqui a UI aprovada para caber no backend.

## Decisões reais de produto — FECHADAS em 2026-10-12

1. **Campos ausentes em Preços — DECIDIDO:** unidade obrigatória para confirmar
   cada item incluído; quantidade opcional com ausência explícita. Nunca inferir
   quantidade 1 nem calcular total enquanto a quantidade estiver ausente. Isso não
   bloqueia pesquisa de preço unitário quando a unidade foi confirmada.
2. **Histórico após sucesso — DECIDIDO:** descartar a conversa preparatória somente
   após criação confirmada, preservando JSON/base/fontes finais. Falha de criação
   conserva o trabalho da preparação para retry. A proposta de retenção oculta foi
   rejeitada em favor desse descarte no MVP.

O usuário aprovou ambas as recomendações (Q1 e Q2). Não há pergunta de produto
aberta nesta fronteira. O restante abaixo é fechamento técnico pela implementação/spec, não um questionário
de arquitetura ao usuário.

## Fechamento técnico antes de implementação

- A interface/oráculos de teste acima foram aprovados; não pedir aprovação novamente.
- Fechar formatos MVP e limites transparentes de bytes/páginas/texto. Proposta inicial:
  PDF, DOCX e XLSX, além de texto; não prometer OCR ou documentos enormes integralmente
  processados quando houver truncamento. CSV/ZIP/outros exigem decisão explícita.
- Fixar a sessão AGY independente do Workspace: ferramentas e instruções próprias,
  continuidade entre iterações e JSON único validado. Sem Workspace fictício, persona
  do Maestro, segundo loop de agente ou banco de rascunhos. Delimitar temporários
  acessíveis à sessão e transferência das fontes na confirmação; não implementar
  retomada após reinício como gate. Não apagar dados existentes.
- Aplicar a política de fim de vida da conversa escolhida acima. A criação não
  depende de publicar essa conversa no Workspace.
- Fixar schema da base revisada e como itens estáveis aparecem aos consumidores atuais
  (incluindo item_key), sem uma lista paralela desconectada da rev-1.
- Fechar geração/executabilidade de termos e orçamento inicial: há corte atual de
  termos complementares e a UI não deve prometer centenas de buscas. Confirmar muitos
  itens não dispara automaticamente uma busca por item. #130 conserva expansão remota.
- Fixar a execução/recovery da descoberta fora da chamada de criação, reutilizando
  Procurement e o lifecycle existente onde aplicável; sem task que só exista na RAM,
  sem transação aberta durante LLM/PNCP e sem polling permanente em idle.
- Consolidar a spec e a issue dedicada ligada à #172, reaproveitando #104/#98. Só então
  ready-for-agent, decomposição em tracer bullets se necessária e implement.

## Fora de escopo

Integração visual/motion (#172); cálculo do mapa estatístico e escolha automática de
CATMAT/CATSER (#128/#129); expansão remota (#130); frontend cold-start/SSE geral (#168);
ledger/evidence de Benchmarking (#100); aprendizado/memória (#126); RAG/NotebookLM;
novo login/tenant; mudanças de configuração, recursos ou deploy Railway; recuperação
durável da preparação entre reinícios; múltiplos rascunhos persistidos; UX de revisão
referencial posterior rev-01 → rev-02.

## Continuidade

A sequência anterior de Configurações primeiro está supersedida. Esta preparação
não afirma que o backend da Início resolverá os painéis de estatística ou de perguntas.
O frontend antigo permanecer temporariamente ativo não prova compatibilidade integral
com o Workspace final: a evidência isolada existente comprova apenas o navegador base.
