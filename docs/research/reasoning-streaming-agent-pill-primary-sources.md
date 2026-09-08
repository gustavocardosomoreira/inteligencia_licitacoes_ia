# Reasoning streaming no pill do agente — achados em fontes primárias

Data da pesquisa: 2026-09-08

## Escopo e conclusão

O runtime deste repositório usa **`google-antigravity==0.1.8`** e instancia o agente por `LocalOpenAIAgentConfig`, apontado para o bridge OpenAI-compatible privado do `RouterLLM`. Para um sidecar/pill de atividade, a interface segura e estável já existente é o fluxo público da aplicação: **`THOUGHT` para reasoning visível, `TOOL_CALL` para início de ferramenta e `TOOL_RESULT` para conclusão/erro**. O pill não deve interpretar nem exibir `reasoning_details` estruturado.

Há dois caminhos para um `THOUGHT` chegar à aplicação:

1. **AGY nativo:** um `StepType.THINKING` com `thinking_delta`/`thinking`, ou um `Thought` no `ChatResponse`.
2. **Fallback OpenRouter do repo:** quando o harness OpenAI-compatible do AGY 0.1.x não transforma extensões do provedor em `thinking_delta`, o bridge captura reasoning visível em tempo real e o readapta para o mesmo `agy_types.Thought`. Se reasoning nativo do AGY aparecer, ele vence e o fallback é desligado.

Isso permite ao sidecar consumir um único contrato de aplicação sem conhecer OpenRouter, LiteLLM ou formatos privados do provedor.

## 1. AGY efetivamente usado no repositório

Evidência local:

- `backend/requirements.txt` fixa `google-antigravity==0.1.8` e também contém `litellm>=1.40.0`.
- `backend/app/services/maestro_agent.py:17` importa `Agent`, `LocalOpenAIAgentConfig` e `CapabilitiesConfig` de `google.antigravity`.
- `backend/app/services/maestro_agent.py:71` consulta em runtime `package_version("google-antigravity")`.
- `backend/app/services/maestro_agent.py:381` especializa `LocalOpenAIAgentConfig` para preservar a configuração de continuação de sessão usada pela aplicação.

Fontes primárias da versão exata:

- PyPI `google-antigravity` 0.1.8: https://pypi.org/project/google-antigravity/0.1.8/
- tag oficial `v0.1.8`: https://github.com/google-antigravity/antigravity-sdk-python/tree/v0.1.8
- changelog oficial: https://github.com/google-antigravity/antigravity-sdk-python/blob/v0.1.8/google/antigravity/CHANGELOG.md
- tipos públicos da versão: https://github.com/google-antigravity/antigravity-sdk-python/blob/v0.1.8/google/antigravity/types.py
- documentação de `Conversation` da versão: https://github.com/google-antigravity/antigravity-sdk-python/blob/v0.1.8/google/antigravity/conversation/README.md
- configuração OpenAI-compatible da versão: https://github.com/google-antigravity/antigravity-sdk-python/blob/v0.1.8/google/antigravity/connections/local/local_openai_connection_config.py
- conversão de eventos/steps da versão: https://github.com/google-antigravity/antigravity-sdk-python/blob/v0.1.8/google/antigravity/connections/local/event_processor.py

O tag `v0.1.8` resolve para o commit `7ff4dfa874cf6b17397d7d6b6619a266b7530033`. O PyPI registra a release em 23/07/2026 e publica wheels com o runtime compilado; a própria documentação alerta que clonar o GitHub não substitui a instalação do wheel.

### Eventos/deltas que o AGY 0.1.8 realmente define

Em `types.py` do tag `v0.1.8`, `StepType` contém:

- `TEXT_RESPONSE`
- `TOOL_CALL`
- `SYSTEM_MESSAGE`
- `COMPACTION`
- `FINISH`
- `THINKING`
- `UNKNOWN`

`Step` contém, entre outros, `content`, `content_delta`, `thinking`, `thinking_delta`, `tool_calls` e `usage_metadata`. `UsageMetadata` inclui `thoughts_token_count`.

Na API semântica de alto nível, `StreamChunk` tem subclasses `Thought` e `Text`; `ChatResponse` oferece cursores independentes para `.chunks`, `.thoughts` e `.tool_calls`. A documentação oficial de `Conversation` mostra tanto o fluxo de baixo nível `send()` + `receive_steps()` quanto `response.thoughts` para streaming de reasoning em UI.

O `event_processor.py` de `v0.1.8` converte `thinking` em `StepType.THINKING`, preenche `thinking_delta`, converte `text_delta` em `content_delta` e emite `TOOL_CALL`. Ele também contém a proteção contra duplicação de tool calls de ferramentas locais entre `StepUpdate` e o evento websocket de tool call.

## 2. O contrato que este repo projeta para a UI

`backend/app/services/maestro_agent.py` reduz os objetos do SDK para eventos públicos:

| Origem AGY | Evento público | Conteúdo relevante ao pill |
| --- | --- | --- |
| `Thought` / step `THINKING` | `THOUGHT` | texto de reasoning visível |
| `Text` / `TEXT_RESPONSE` | `MESSAGE` | delta ou snapshot de resposta |
| `ToolCall` / `TOOL_CALL` ativo | `TOOL_CALL` | `tool_name`, `call_id` |
| tool step `DONE`/`ERROR`/`CANCELED` ou `ToolResult` | `TOOL_RESULT` | `tool_name`, `call_id`, status |
| `FINISH`, `SYSTEM_MESSAGE`, `COMPACTION` | `PIPELINE_STEP` | progresso/conclusão genérica |
| erro/cancelamento | `ERROR` | erro público sanitizado |

Referências locais principais: `backend/app/services/maestro_agent.py:616`, `backend/app/services/maestro_agent.py:690`, `backend/app/services/maestro_agent.py:875`, `backend/app/services/maestro_agent.py:1074` e `backend/app/services/maestro_agent.py:1222`.

Argumentos de ferramenta são deliberadamente omitidos do evento público, e eventos SDK desconhecidos têm o conteúdo privado omitido. Esse limite é adequado ao pill: exibir estado/atividade, não payloads privados.

## 3. OpenRouter: reasoning no Chat Completions usado por este repo

Fontes oficiais consultadas:

- Reasoning Tokens: https://openrouter.ai/docs/guides/best-practices/reasoning-tokens
- Client Tools / Tool Calling: https://openrouter.ai/docs/guides/features/tool-calling
- Usage Accounting: https://openrouter.ai/docs/cookbook/administration/usage-accounting
- API de Chat Completions: https://openrouter.ai/docs/api/api-reference/chat/send-chat-completion-request

### Campos que podem existir

Para reasoning, OpenRouter documenta:

- não-streaming: `choices[].message.reasoning_details`;
- streaming: `choices[].delta.reasoning_details`;
- `message.reasoning` como texto simples e `reasoning_content` como alias compatível;
- itens estruturados de `reasoning_details` dos tipos `reasoning.text`, `reasoning.summary` e `reasoning.encrypted`.

Em streaming, cada chunk de `reasoning_details` é enviado quando fica disponível, cada array pode conter um ou mais objetos, e a sequência completa é obtida **concatenando os chunks na ordem recebida**.

Para ferramentas, o stream Chat Completions pode conter `choices[0].delta.tool_calls`. O exemplo oficial acumula os tool-call deltas e só processa a ferramenta quando chega `finish_reason: "tool_calls"`; `finish_reason: "stop"` indica conclusão normal. `parallel_tool_calls` é `true` por padrão para a maioria dos modelos, portanto um mesmo model call pode produzir mais de uma chamada.

### Reasoning + tool calling

OpenRouter explica que um modelo, ao pedir uma ferramenta, pausa a construção da resposta; após o cliente devolver o resultado, o modelo continua a resposta em uma nova chamada da API. Para modelos que retornam reasoning estruturado, o cliente deve reenviar o **bloco completo de `reasoning_details` na mesma ordem, sem rearranjar nem modificar**, junto à mensagem assistant que contém o tool call.

Isso é especialmente importante para reasoning intercalado: a documentação descreve o ciclo conceitual `reasoning -> tool call -> tool result -> reasoning -> próximo tool call`. Trata-se de uma sequência do **loop agêntico entre requisições**, e não de uma promessa de que um único SSE terá sempre exatamente essa ordem ou todos esses tipos.

## 4. Como o bridge atual preserva esses dados

`backend/app/llm/router_bridge.py` normaliza os chunks do provedor para o contrato OpenAI-compatible do AGY:

- `_delta_from_chunk()` preserva `content`, reasoning visível achatado em `reasoning_content`, `reasoning_details`, `tool_calls` e `role` (`router_bridge.py:206`).
- `write_stream()` encaminha cada payload SSE imediatamente (`router_bridge.py:563`).
- quando existe `reasoning_content`, o bridge o publica em tempo real para um listener privado (`router_bridge.py:589-592`); o runtime o transforma em `agy_types.Thought`.
- `reasoning_details` é agregado separadamente e associado aos IDs de tool call (`router_bridge.py:593-598`).
- `prepare_continuation_messages()` restaura esses blocos na mensagem assistant de continuação caso o harness do AGY os tenha descartado (`router_bridge.py:429`).

Portanto há uma distinção intencional:

- **reasoning visível** -> pode virar `THOUGHT` e alimentar o pill;
- **`reasoning_details` estruturado** -> estado privado de protocolo para continuidade/tool-calling; não deve ser exibido.

O runtime ainda mantém um fallback de boundary. Se não houve reasoning AGY nativo, ele associa o trace capturado ao `TOOL_CALL` pelo `call_id` (ou ao `TEXT_RESPONSE` quando não há tool call) e **insere os `THOUGHT`s antes do evento tool/text correspondente**. Se chegar um step `THINKING` nativo, `native_reasoning_seen` desativa o fallback do bridge para evitar duplicação.

No caminho ao vivo, `receive_steps_with_live_reasoning()` faz merge do stream de steps do AGY e da fila de reasoning do bridge por primeiro evento disponível. Logo o sidecar deve preservar a ordem de chegada e não assumir uma relação 1:1 entre um delta de reasoning e um step AGY. A garantia útil do fallback por boundary é mais simples: o reasoning recuperado daquela model call é projetado antes do tool/text ao qual foi associado.

## 5. Fallback de provedor e limites importantes

### OpenRouter/modelo

- Reasoning só é exibível se o modelo/provedor o retornar. A documentação cita explicitamente modelos de reasoning que não devolvem seus tokens de reasoning.
- `reasoning.exclude: true` permite ao modelo raciocinar internamente sem devolver reasoning. Portanto **ausência de `THOUGHT` não significa ausência de reasoning**.
- `GET /api/v1/models` pode expor um objeto `reasoning` com `supported_efforts`, `default_effort`, `default_enabled`, `supports_max_tokens` e `mandatory`; modelos sem reasoning e routers dinâmicos `openrouter/auto` e `openrouter/free` omitem esse objeto.
- Tool calling também é capacidade por modelo; a documentação orienta filtrar modelos por `supported_parameters=tools`.
- Reasoning tokens contam como output e são cobrados. `usage.completion_tokens_details.reasoning_tokens` pode informar a contagem quando aplicável.
- Em respostas streaming, OpenRouter documenta `usage` na **última mensagem SSE**. `usage: {include:true}` e `stream_options: {include_usage:true}` estão hoje depreciados e não têm efeito no OpenRouter; usage é incluído automaticamente.

### RouterLLM do repo

`backend/app/llm/router.py:771` implementa `astream_raw()` com fallback entre provedores. Reasoning, conteúdo ou fragmento de tool call contam como `emitted_output` (`router.py:894-902`). Depois que qualquer output foi emitido, uma falha de streaming é propagada em vez de trocar silenciosamente de provedor (`router.py:921` e `router.py:927`). Para o pill isso evita concatenar, no mesmo stream já iniciado, reasoning de dois provedores diferentes.

### AGY

O SDK 0.1.8 oferece tanto steps (`THINKING`, `TOOL_CALL`, etc.) quanto streams semânticos (`Thought`, `ToolCall`). O repo prefere steps por precisar de trajetória/atribuição e usa o bridge somente como compatibilidade quando o reasoning OpenRouter não chega como `thinking_delta`.

## 6. Ordem prática que o sidecar pode assumir

Para a implementação do pill, a máquina de estados pode se basear nestas fronteiras observáveis:

1. zero ou mais `THOUGHT` enquanto a model call raciocina;
2. zero ou mais `TOOL_CALL` quando a resposta da model call termina pedindo ferramentas — potencialmente múltiplos em paralelo;
3. `TOOL_RESULT` para cada ferramenta;
4. nova model call, que pode voltar a produzir `THOUGHT` e novas ferramentas;
5. `MESSAGE`/`FINISH` quando o agente chega à resposta final.

Essa sequência descreve o loop, mas o sidecar deve tolerar:

- nenhum `THOUGHT`;
- vários deltas `THOUGHT` antes de um tool call;
- reasoning recuperado exatamente no boundary e projetado imediatamente antes de `TOOL_CALL` ou `MESSAGE`;
- múltiplos tool calls da mesma model call;
- reasoning depois de um `TOOL_RESULT`, pois isso já pertence à próxima model call;
- erro/cancelamento em qualquer estágio.

O pill não deve depender da chegada de `usage` para decidir que reasoning terminou; o sinal operacional é a transição do fluxo do agente (`TOOL_CALL`, `MESSAGE`, `FINISH`, erro/cancelamento), enquanto usage é contabilidade.

## 7. Eventos do OpenRouter Agent SDK que **não** pertencem ao caminho atual

O OpenRouter Agent SDK possui outra superfície de streaming, documentada em https://openrouter.ai/docs/agent-sdk/call-model/streaming, com eventos como `response.reasoning.delta`, `response.output_text.delta`, `response.function_call_arguments.delta`, `response.completed`, `tool.preliminary_result` e `tool.result`.

Esses nomes **não devem ser implementados como se fossem eventos do runtime atual**. O repo não usa `@openrouter/agent`; ele recebe Chat Completions/SSE OpenAI-compatible via RouterLLM/LiteLLM -> bridge -> AGY. Eles só se tornam relevantes em uma futura migração para a superfície Agent SDK do OpenRouter.

## 8. LiteLLM

Não foi necessário usar documentação externa do LiteLLM como fonte normativa. O pacote participa do `RouterLLM` e transporta chunks do provedor, mas os contratos relevantes para este sidecar são definidos por:

1. AGY 0.1.8, na borda do agente;
2. OpenRouter, na borda do provedor;
3. o bridge e a projeção `AgentEvent` deste próprio repositório.

Isso evita atribuir garantias de ordering ou reasoning ao LiteLLM que as fontes primárias do AGY/OpenRouter não prometem.
