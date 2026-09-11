# Probe de compatibilidade AGY por provider

A tela **Configurações → RouterLLM** oferece, em cada provider, a ação
**Testar compatibilidade AGY**. O teste rápido executa uma rodada; **Bateria
5x** repete cinco rodadas independentes para observar confiabilidade.

Cada rodada é efêmera e usa o harness real do `google-antigravity`, o bridge
OpenAI-compatible privado e o `RouterLLM`. O RouterLLM recebe somente a
configuração do provider selecionado, com `forced_model` e `no_fallback`; não
há troca silenciosa para outro provider.

O fluxo sintético é fixo:

1. o modelo chama `agy_probe_codigo`, que retorna `codigo=7319`;
2. depois do resultado, o modelo toma uma nova decisão e chama
   `agy_probe_confirmar` com exatamente `codigo=7319`;
3. a segunda ferramenta retorna `resultado=OK-7319`;
4. o modelo encerra com a resposta pública exata `OK-7319`.

O resultado informa por rodada e no agregado conectividade, primeira tool
call, validade dos argumentos, continuação após o primeiro tool result,
segunda tool call e resposta terminal. Também informa número de chamadas LLM,
duração e contagens de tokens quando o SDK/provider as disponibiliza. Falhas
são separadas em conectividade, tool A ausente, argumentos inválidos, falha de
continuação, tool B ausente, ordem incorreta, loop sem término e resposta
terminal incorreta. Cinco sucessos em cinco produzem **Compatível**; cinco
falhas conclusivas produzem **Incompatível**; a presença de sucessos e falhas
conclusivas produz **Instável**. Se uma rodada não puder ser observada de forma
justa por rate limit ou circuit breaker e a evidência restante não demonstrar
instabilidade, a bateria é marcada **Inconclusiva**. Rodadas inconclusivas não
são tratadas como falha de compatibilidade do loop.

O probe comprova que aquele provider, com a configuração atual, consegue
sustentar o protocolo mínimo exigido pelo loop AGY: tool call em streaming,
execução local, consumo do tool result, nova decisão e encerramento terminal.
Ele não avalia qualidade de análise documental, Deep Analysis, RAG,
NotebookLM, ferramentas de domínio, HITL, subagentes, reload, cancelamento ou
concorrência.

O probe não cria workspace, pesquisa, conversa de produto ou artefato e usa
armazenamento temporário descartável do AGY. Ele respeita circuit breaker,
rate limit e timeouts existentes. As chamadas são espaçadas com base no RPM
configurado para o modelo, com margem adicional e intervalo mínimo de 3
segundos; a bateria aplica o mesmo espaçamento entre rodadas. Retries internos
do RouterLLM ficam desabilitados apenas durante o probe, para que uma decisão
do AGY corresponda a uma única tentativa do RouterLLM ao provider e um erro
transitório não gere rajadas ocultas. Cada rodada tem limite explícito de
chamadas LLM, tokens de saída por chamada e duração total; o orçamento de tempo
inclui esse pacing deliberado. Exceder o limite do loop continua sendo
reportado como falha limitada. A resposta HTTP contém somente metadados seguros de
diagnóstico: credenciais, headers, payloads privados, argumentos brutos e
raciocínio oculto não fazem parte do contrato público.

O endpoint usado pela interface é
`POST /api/config/llm/{provider_id}/agy-probe`, com corpo `{"rounds": 1}` ou
`{"rounds": 5}`. O teste simples existente em `POST /api/llm/test` continua
independente e serve apenas para validar uma chamada curta do RouterLLM.
