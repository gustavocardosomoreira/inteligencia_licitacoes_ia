# Extração com LLM, agente principal, subagentes e MCP — pesquisa

Consulta: **2026-11-12**. Somente fontes primárias oficiais. Evidência para
comparação; não é decisão arquitetural nem plano de implementação. Não foram
executados modelos, pesquisas de preços ou alterações no Railway nesta etapa.

## Pergunta e alcance

O usuário propôs ferramentas de fonte/registro mais simples e decisão pelo
próprio Maestro entre interpretar uma fonte e delegar a um subagente. A pesquisa
compara padrões documentados; não mede qual arquitetura predomina no mercado
nem demonstra que trocar o dono da inferência resolveria os casos do projeto.

## Padrões documentados

| Padrão | Benefício e custo a considerar |
| --- | --- |
| Chamada LLM encapsulada em uma ferramenta | Serve a uma tarefa delimitada, com entrada/saída previsíveis. Restringe o contexto e concentra o prompt, mas introduz inferência, latência e falhas próprias. Um workflow pode combinar chamadas LLM e verificações em código. [Anthropic](https://www.anthropic.com/research/building-effective-agents). |
| Interpretação pelo agente principal | Um único agente decide ações e utiliza ferramentas; evita adicionar especialistas antes de uma necessidade demonstrada. Toda fonte lida passa a disputar o contexto desse agente. A OpenAI recomenda começar com um agente e separar especialistas quando melhorarem isolamento, clareza ou rastreabilidade. [OpenAI](https://developers.openai.com/api/docs/guides/agents/orchestration). |
| Delegação a subagente | Oferece contexto independente, ferramentas delimitadas e instruções próprias; acrescenta execução e comunicação. O AGY documenta delegação dinâmica e subagentes estáticos. [AGY](https://antigravity.google/docs/sdk/subagents). |

Esses padrões podem ser combinados. A documentação da OpenAI expõe especialistas
como ferramentas quando o principal deve conservar a resposta final; distingue
isso de um handoff que transfere a conversa. Portanto, ferramenta e subagente
não são categorias excludentes. [Orquestração OpenAI](https://developers.openai.com/api/docs/guides/agents/orchestration).

O AGY permite que o principal decomponha a missão e crie subagentes sob demanda,
com ferramentas/contextos próprios. A documentação do Claude Agent SDK também
prevê escolha automática baseada na tarefa e na descrição do especialista; os
resultados intermediários podem ficar na conversa do filho. Isso demonstra a
viabilidade da escolha adaptativa sugerida pelo usuário, sem torná-la obrigatória
para toda extração. [AGY](https://antigravity.google/docs/sdk/subagents),
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents).

## Confiabilidade não vem do nome da abstração

Uma chamada direta e um subagente continuam usando inferência probabilística.
Structured Outputs restringe o formato, mas a própria documentação ressalva
erros de conteúdo. A checagem do schema não prova fidelidade de preço, unidade
ou citação. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

**Síntese de projeto, não resultado experimental:** separar interpretação de
admissão/persistência permite aplicar os mesmos contratos a qualquer produtor
de propostas. O agente escolhe o caminho permitido pela aplicação; código
confere escopo, tipos, regras de admissão e aritmética. Correspondência semântica
entre valor e fonte continua exigindo evidência/evals próprios. Subagentes não
consertam automaticamente indisponibilidade do provider ou contratos incorretos.

## Relação com as decisões e as falhas deste projeto

- A [ADR-005](../adr/ADR-005-deep-module-extraction-evidence-verification.md)
  prevê extração especializada com LLM. A pesquisa mostra que esse padrão é
  válido; sua existência não constitui, por si só, uma causa-raiz.
- A [ADR-006](../adr/ADR-006-subagent-architecture.md) já prevê Maestro
  escolhendo leitura delimitada ou trajetórias filhas de forma adaptativa. A
  [ADR-009](../adr/ADR-009-agy-orchestration-routerllm-inference.md) preserva AGY
  como orquestrador. Os padrões pesquisados são compatíveis com esse desenho.
- A extração atual em `backend/app/domain/tools.py` chama inferência interna
  mesmo quando o chamador já interpretou a leitura. O fallback JSON existe; a
  capacidade `with_structured_output` não está implementada no Router. Esse é
  um dado do código, não uma exigência do AGY ou do MCP.
- O [diagnóstico registrado](2026-11-12-maestro-failure-policy-and-score-contract.md)
  demonstrou deadlines locais e rejeição de `unidade: null`; não demonstrou que
  trocar por subagente elimina esses mecanismos. Uma fonte que falhou tinha
  somente 1.914 caracteres de OCR, com cabeçalhos e preços preservados.
- **Direção a discutir:** manter ferramentas de fonte e admissão reutilizáveis
  pelo Maestro e pelos filhos; usar AGY para a decisão de delegar. Uma extração
  especializada pode continuar existindo quando simplificar uma tarefa
  delimitada e demonstrar qualidade. Tornar a interpretação do principal/filho
  substituta da inferência interna obrigatória requer revisão explícita da
  ADR-005 e comparação no mesmo caso; esta nota não aprova tal alteração.
- A [issue #167](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/167)
  continua tratando evals de citações. Ela não resolve diretamente prazo de
  execução/schema nem é uma alternativa equivalente à escolha de orquestração.

## MCP como interface

As seções abaixo detalham o protocolo. MCP padroniza descoberta/invocação e
contratos, não exige uma implementação sem LLM. Sua adoção não é pré-requisito
para a separação de responsabilidades acima: o AGY aceita funções Python como
ferramentas locais, sem exigir um servidor MCP.
[Ferramentas do AGY](https://antigravity.google/docs/sdk/tools/).

## Uma tool precisa ser determinística?

**Não há essa exigência no contrato consultado.** Tools expõe nome, schemas e resultados; o client envia `tools/call` ao server. O termo “model-controlled” descreve a escolha/invocação da ferramenta, e a especificação permite outras interfaces de interação. A recomendação de ordem determinística em `tools/list` trata da ordenação do catálogo, não da repetibilidade dos resultados de execução. [Tools, versão 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/server/tools).

A visão geral descreve tools como “arbitrary code execution”. Sampling permite explicitamente comportamento agêntico: “Sampling in MCP allows servers to implement agentic behaviors”. **Inferência arquitetural:** uma tool pode encapsular chamadas LLM ou um subagente; não é obrigatório transferir toda inferência ao modelo que a invocou. Essas fontes demonstram a possibilidade, sem especificar um runtime particular de subagentes. [Visão geral](https://modelcontextprotocol.io/specification/2026-07-28), [Sampling 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling).

## Quem decide e quem solicita inferência?

| Caminho | Decisão e execução | Exigência do client MCP |
| --- | --- | --- |
| Tool comum | O host decide a invocação, possivelmente por escolha do modelo; o client envia `tools/call`; o server executa a implementação. | Consumir Tools; o server anuncia `tools`. Sampling não é requisito desse contrato. [Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools). |
| Tool com provider próprio | A implementação do server decide quando chamar o LLM e integra diretamente com a API do provider. | Não exige `sampling` para essa chamada interna: o acesso ao provider pertence à implementação do server. A alternativa direta é explicitamente reconhecida pelo MCP. [SEP-2577, seção Sampling](https://modelcontextprotocol.io/seps/2577-deprecate-roots-sampling-and-logging). |
| Tool com Sampling | O server solicita `sampling/createMessage`; o client/host controla acesso, permissões e seleção final do modelo. Preferências do server são sugestões. | Implementar e anunciar `sampling`, além de tratar o fluxo da versão usada. O server utiliza o acesso do client, sem precisar de chave própria para esse modelo. [Sampling 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling). |

O host coordena a integração LLM e as autorizações; o server permanece uma capacidade especializada. A documentação de Sampling recomenda revisão humana e possibilidade de recusa com **SHOULD**; solicitar inferência não garante autorização nem execução. [Arquitetura](https://modelcontextprotocol.io/specification/2026-07-28/architecture), [Sampling 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling).

## Capacidades e diferença entre versões

- **Sampling básico:** client declara `sampling: {}`. Em **2025-11-25**, isso ocorre no `initialize`; em **2026-07-28**, em `_meta["io.modelcontextprotocol/clientCapabilities"]` de cada request. [Sampling 2025](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling), [Sampling 2026](https://modelcontextprotocol.io/specification/2026-07-28/client/sampling).
- **Tools durante Sampling:** requer também `sampling.tools: {}`. O server não pode enviar sampling com tools sem esse suporte declarado. Isso é distinto da capacidade `tools` do server. `sampling.context` cobre a inclusão adicional de contexto; os valores `thisServer`/`allServers` estão deprecated e não são necessários ao sampling básico. [Sampling 2026, Capabilities](https://modelcontextprotocol.io/specification/2026-07-28/client/sampling).
- **Loop agêntico:** o server pode fornecer `tools`/`toolChoice`, executar os usos solicitados pelo modelo e enviar seus resultados em nova solicitação de sampling. As definições dessas tools são locais à solicitação e não precisam ser tools registradas. [Sampling 2026, Tools in Sampling e Multi-turn Tool Loop](https://modelcontextprotocol.io/specification/2026-07-28/client/sampling).
- **Transporte da solicitação:** 2025 usa request server → client. Em 2026, MRTR substitui esse mecanismo: o server devolve `InputRequiredResult.inputRequests`; o client obtém o resultado e repete a chamada com `inputResponses`. MRTR admite esse resultado somente para `tools/call`, `resources/read` e `prompts/get`; não é um canal de inferência espontânea do server. [Sampling 2025](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling), [MRTR 2026](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr).

**Estado atual verificado:** `/specification/latest/client/sampling` redirecionou para **2026-07-28**, que marca Sampling como **deprecated**. Trecho: “New implementations SHOULD NOT adopt it”. A documentação orienta integração direta com APIs de LLM. [Aviso normativo](https://modelcontextprotocol.io/specification/2026-07-28/client/sampling).

Sampling continua na especificação durante a janela de depreciação; o registro indica elegibilidade para remoção na primeira revisão publicada em/depois de **2027-07-28**, sem garantir remoção nessa data. [Registro de depreciações](https://modelcontextprotocol.io/specification/2026-07-28/deprecated). Isso não deve ser confundido com o contrato da revisão 2025, descrito acima.

## Exemplo oficial e limites

O SDK TypeScript oficial registra a tool `summarize`, descrita como “Summarize text using the host LLM”. Seu handler solicita sampling e retorna o resumo; o arquivo mostra os caminhos legado e MRTR. Demonstra inferência no processamento de uma tool **usando o modelo do host**; não demonstra um provider privado executado no server. [Código oficial, `examples/sampling/server.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/main/examples/sampling/server.ts). Link para `main`, mutável; exemplo apenas lido.

Limites da verificação MCP: capacidade definida no protocolo não comprova suporte
em um client/SDK específico, qualidade, custo ou latência. As versões públicas
atuais das documentações dos SDKs também não comprovam que cada recurso exista
na versão fixada pelo projeto. Os exemplos foram somente lidos. Esta pesquisa
não altera decisões, código ou configuração do projeto.
