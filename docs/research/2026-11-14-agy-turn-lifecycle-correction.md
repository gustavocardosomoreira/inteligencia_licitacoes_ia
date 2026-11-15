# Correção de ciclo do turno e autoria da resposta

Base: `32f1f52`, branch `codex/issue-188-research-resumption`. Continuação da #188.
Escopo aprovado pelo usuário em 2026-11-14; meta ativa desta conversa.

## Resultado exigido

O AGY conduz a execução. O app consome integralmente seus eventos, persiste os
resultados de domínio e projeta atividade/resposta sem inferir término a partir
de uma mensagem intermediária. A queda do navegador não cria uma resposta do
assistente nem encerra o turno remoto.

## Implementação e limites

1. Só decidir continuação por obrigações depois do esgotamento do stream do SDK.
   Publicar ferramentas/resultados e conclusão principal na ordem correta.
2. Preservar steering, HITL e recuperação de falhas técnicas reais. Não cancelar
   uma execução já ociosa para enviar uma continuação.
3. A obrigação de síntese exige confirmação de checkpoint canônico pelo callback
   da operação de domínio; chamada proposta/tentada ou resultado rejeitado não
   demonstra persistência. Síntese vazia admitida continua sendo um resultado válido.
4. Backend é autor da resposta durável. Erro de transporte do browser é estado de
   conexão, não texto do assistente. Preservar saída parcial útil quando houver
   interrupção/falha, além da saída concluída; manter navegação e cancelamento.

Não mudar política de amostra, fases da busca, contratos de autorização, biblioteca
de agente, credenciais, banco, produção ou main. Não remover adaptações privadas
do SDK por associação. Não usar modelos OpenAI no app. Mudança material adicional
exige proposta ao usuário antes da execução.

## Critérios de verificação

- Texto + ferramenta na mesma resposta preserva chamada/resultado sem novo turno.
- Verificação em mais de uma ferramenta, pelo SDK real e provider local determinístico.
- Síntese rejeitada não satisfaz obrigação; gravação canônica confirmada satisfaz.
- Nenhum completed principal antecede o fim do stream e as gravações exigidas.
- Steering, respostas HITL, recuperação e cancelamento mantêm regressões verdes.
- Desconexão da UI preserva resposta/execução do backend e não salva erro como resposta.
- Testes das áreas, suíte completa, build/lint e revisão Standards + Spec.
- Validação Railway DEV com Nemotron; término técnico não fecha o aceite de qualidade
  da #188 sem evidência substantiva.

## Evidência de diagnóstico

- Reprodução original: SDK executou `ler_documento`, mas eventos públicos omitiram
  a chamada; runtime enviou continuação prematura. Teste falhou antes da correção.
- Após aguardar fim do stream: reprodução e steering, 12 testes passaram.
- Segunda reprodução: ferramenta devolveu rejeição, e runtime encerrou após uma
  tentativa; teste esperava nova tentativa com confirmação canônica e falhou.
- Síntese rejeitada por retorno/exceção, checkpoint de turno anterior e consumo
  íntegro do SDK: 43 testes focados passaram após preservar erro de stream vazio.
- Frontend completo inicial: 444 testes passaram; build/lint também passaram.
- Revisão Standards: zero achados. Revisão Spec: quatro P2 no contrato de resposta
  (atribuição de filhos, checkpoint HITL confundido com término, rota sem streaming
  sem persistência e recuperação do histórico após desconexão). Correções em curso.
- Regressão adicional das duas rotas HTTP: oito casos ficaram red (snapshot,
  texto de filho misturado, saída perdida); oito green após a correção do backend.
- Primeira revisão final: Standards sem violação e uma duplicação de fechamento de
  turno; Spec apontou três lacunas (saída parcial após falha de síntese, reconciliação
  sem primeiro SSE e cancelamento confirmado). As quatro foram corrigidas com
  regressões específicas; o fechamento HTTP agora é compartilhado.
- Regressão final de trajetória: saída `child` durante falha de síntese não pode
  substituir nem limpar a resposta parcial da trajetória principal. O teste ficou
  vermelho antes da correção e verde depois; o buffer de fallback agora é exclusivo
  da resposta raiz.
- Validação local final: backend `1589 passed, 11 skipped`; frontend `465 passed`;
  conjunto focal backend `153 passed, 5 skipped`; adapter `82 passed`; build e lint
  concluíram com sucesso (warnings preexistentes); `git diff --check` passou.
  Revisão final do diff não encontrou nova lacuna nos critérios acima.
- Railway DEV validado em 2026-11-15 no commit `120e108`, deployments backend
  `abed32d8-1076-464a-b704-dba759986866` e frontend
  `727bcef8-1683-480a-ac33-0a70cbae49c0`, somente com Nemotron habilitado.
  Conversa `77f02606-c345-4387-9c2b-1bfb00085941`, turno raiz
  `85f499077a704d5698ea520443689602`: a conexão SSE caiu durante a execução e o
  turno remoto continuou; cinco gravações de síntese foram rejeitadas antes de uma
  gravação aceita; o turno e seis trajetórias filhas terminaram `completed`.
  Após a desconexão, `GET /chat` reidratou a resposta raiz durável (2728 caracteres)
  pelo mesmo `turn_id`, sem transformar o erro de transporte em texto do assistente.
  Isso fecha o aceite técnico desta correção. A comparabilidade/qualidade das sete
  referências produzidas continua sendo um aceite de efetividade separado.

Inventário mais amplo e exclusões em
[agy-responsibility-audit](2026-11-14-agy-responsibility-audit.md).
