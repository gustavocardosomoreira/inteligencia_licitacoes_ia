# Maestro — plano e estado atuais

Atualizado: 2026-11-15. Branch: `codex/issue-188-research-resumption`.
Meta ativa: lifecycle técnico concluído; as correções estruturais de efetividade
aprovadas estão implementadas localmente. Próxima etapa é validar a pesquisa real em
DEV contra o padrão ouro antes de encerrar a #188.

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
  e `git diff --check` passaram. Revisão final sem nova lacuna material.
- Implementação publicada em `dev` no commit `120e108`; backend/frontend Railway
  ficaram `SUCCESS`. Validação real com Nemotron: conversa
  `77f02606-c345-4387-9c2b-1bfb00085941`, turno
  `85f499077a704d5698ea520443689602`. A queda do SSE não cancelou o turno; cinco
  sínteses rejeitadas não satisfizeram a obrigação; a síntese seguinte foi aceita;
  raiz + seis filhos terminaram `completed`; resposta raiz durável foi reidratada
  pelo backend após a desconexão. Aceite técnico do lifecycle concluído.
- Correções locais de efetividade em 2026-11-15: `target_direct_observations=5` voltou
  a ser apenas meta de coleta e não corta a população estatística; Findings que
  dependem de comparabilidade agora rejeitam assessments de `reference_target_key`
  diferentes. Nenhuma regra de cutoff, ordem de ferramentas ou seleção automática de
  fontes foi adicionada ao Maestro.
- O harness orienta respostas multi-item a registrar cada conclusão comparativa ou
  estatística como achado separado do respectivo alvo, sem restringir a apresentação
  final do Maestro. O caso complementar foi coberto: mistura de alvos no mesmo achado
  é rejeitada, enquanto achados separados de alvos distintos coexistem normalmente.
- TDD/regressão dessas correções: suíte dirigida 138/138 e suíte backend completa
  `1590 passed, 11 skipped`. Ainda não houve push/deploy desta alteração.
- Correção adicional aprovada em 2026-11-15: a meta de 5 também deixou de ser cutoff
  da própria busca. `buscar_evidencias_preco` executa somente a base escolhida pelo
  Maestro (`homologated` por padrão; `estimated` somente por escolha explícita),
  portanto uma busca homologada vazia não dispara troca automática de estratégia.
- O receipt durável não declara mais “mercado homologado esgotado”. Ele registra os
  fatos `homologated_search_performed` e `estimated_search_performed`. A rota
  estimada exige ao menos uma expansão homologada real anterior para o mesmo
  alvo/revisão; estimados entram na estatística viva somente depois que o Maestro
  executa explicitamente essa rota. Migração preserva os fatos dos receipts legados.
- Regressão focal dessa separação: 141 testes de preço/domínio passaram, 1 skip;
  teste de migração ida/volta também passou. Suíte backend completa: `1591 passed,
  12 skipped`.

## Ambiente e próximo aceite

Railway `supportive-delight`, DEV `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`.
Backend/frontend seguem branch GitHub `dev`; banco/configuração preservados.
Somente Nemotron permitido no app; modelos OpenAI proibidos. Main/produção intocáveis.

Workspace elevadores: `2abb1452-09d0-47f7-8758-fc05f9ecd2a3`.
Heartbeat permanece PAUSADO por pedido do usuário; não reativar automaticamente.

#188 continua OPEN até separar o aceite técnico do aceite de efetividade. Completed
sozinho não é aceite de qualidade. A missão posterior
é comparar efetividade com o [padrão ouro do ChatGPT](https://chatgpt.com/share/6af6e742-2504-83e8-8d6b-2bb2b0b3df50):
sete referências para elevador similar de 600/630 kg, incluindo peças e base mensal auditável.
Histórico anterior do handoff permanece no Git, versão `32f1f52`; não é plano ativo.
