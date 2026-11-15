# Maestro — plano e estado atuais

Atualizado: 2026-11-14. Branch: `codex/issue-188-research-resumption`.
Meta ativa: corrigir controle do turno AGY e autoria/persistência da resposta.

## Escopo aprovado

1. Conclusão real pelo fim do stream, sem continuação por texto intermediário.
2. Preservar eventos, steering, HITL e recuperação de falhas técnicas reais.
3. Exigir confirmação canônica de síntese salva, não contagem de tentativas.
4. Backend como autor da resposta; desconexão da UI é estado de transporte.

Spec/aceite: [correção do ciclo do turno](../research/2026-11-14-agy-turn-lifecycle-correction.md).
Inventário/exclusões: [auditoria de responsabilidades](../research/2026-11-14-agy-responsibility-audit.md).
Não ampliar para política de amostra, fases da busca, troca do SDK ou remoção
indiscriminada dos adaptadores de compatibilidade.

## Implementação local

- Base publicada em DEV: `32f1f52`; o veto terminal da #188 já foi removido.
- Red original: SDK executava ferramenta, mas app perdia evento e enviava continuação.
- Red adicional: síntese rejeitada satisfazia obrigação por contagem de chamada.
- Correção local aguarda esgotamento do stream e usa callback canônico de checkpoint.
- `tests/test_agy_turn_completion.py`: SDK real, provider local determinístico;
  texto + ferramentas distintas, síntese rejeitada, saída parcial em falha terminal
  e isolamento entre resposta raiz e texto de trajetória filha.
- Backend é autor da resposta; desconexão, navegação e cancelamento têm regressões
  próprias no adapter. Fechamento das rotas HTTP foi consolidado.
- Validação local: backend `1589 passed, 11 skipped`; frontend `465 passed`;
  conjunto focal backend `153 passed, 5 skipped`; adapter `82 passed`; build/lint
  e `git diff --check` passaram. Revisão final sem nova lacuna material. Falta
  commit/publicação e validação Railway DEV com Nemotron.

## Ambiente e pesquisa anterior

Railway `supportive-delight`, DEV `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`.
Backend/frontend seguem branch GitHub `dev`; banco/configuração preservados.
Somente Nemotron permitido no app; modelos OpenAI proibidos. Main/produção intocáveis.

Workspace elevadores: `2abb1452-09d0-47f7-8758-fc05f9ecd2a3`.
Reteste anterior: conversa `c37d0ce9-1504-4fc3-9619-b27a6cfebc2b`, turno
`5793109786974dcda09519a11ee04ec4`. Última observação: running, sem atividade
pública após 19:00:44; UI salvou network error às 19:15:30. Não foi cancelado.
Heartbeat está PAUSADO por pedido do usuário. Conferir estado antes de publicar;
não interromper pesquisa ativa nem reativar monitoramento automaticamente.

#188 continua OPEN. Completed sozinho não é aceite de qualidade. A missão posterior
é comparar efetividade com o [padrão ouro do ChatGPT](https://chatgpt.com/share/6af6e742-2504-83e8-8d6b-2bb2b0b3df50):
sete referências para elevador similar de 600/630 kg, incluindo peças e base mensal auditável.
Histórico anterior do handoff permanece no Git, versão `32f1f52`; não é plano ativo.
