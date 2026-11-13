# AGY 0.1.8 → 0.1.23: atualização isolada e replay

Data: 2026-11-11. Registro de evidência, não spec normativa.
Escopo: primeira etapa do diagnóstico solicitado pelo usuário. A falha de produto
continua sendo o Maestro não concluir a Pesquisa de Preços.

## Base e isolamento

- Branch `codex/upgrade-agy-sdk`, baseada no commit exato observado no DEV:
  `a72bfa6bac54f6e7bcacfd384bba8c0d386c10ad`.
- SDK instalado em ambiente Python separado. Ambiente anterior permanece em 0.1.8.
- Pin do backend atualizado para 0.1.23; payloads, orçamento de 50 mil do Maestro
  e preparação, orçamento de 4 mil do probe e configuração de providers preservados.
- Sem merge, push ou deploy. DEV observado continua em 0.1.8. Nenhuma chamada a
  modelo externo, alteração de credenciais ou mutação de workspace nesta etapa.

Versão atual conferida no [PyPI oficial](https://pypi.org/project/google-antigravity/).
Mudanças de API conferidas no
[changelog oficial](https://github.com/Google-Antigravity/antigravity-sdk-python/blob/main/google/antigravity/CHANGELOG.md)
e no pacote instalado: `CompactionConfig`, continuação nativa, comportamento
interativo e alias `INVOKE_SUBAGENT`.

## Replay que distingue as hipóteses

Origem: workspace da água `dcb58914-ea71-4b22-86f9-c4a6b0672db7`, turno
`5a46b3d44dab47b098648f6642a7ff5d`, SDK ID `6b491361646832ae90c177c97d6de2c8`.
Captura saneada e replay ficam em `.scratch/agy-upgrade/replay/`, privados e fora
do commit. Contêm instruções, schemas e resultados de ferramentas; não contêm
credenciais nem raciocínio do modelo. Não reproduzem o tempo completo do incidente.

Mesma entrada: 187.827 caracteres de sistema, 25 schemas e cinco resultados de
ferramentas, somando 225.855 caracteres serializados. Caracteres não são tokens.
`CustomSystemInstructions(text=...)` substitui exatamente o sistema capturado,
evitando acrescentar novamente as instruções padrão do SDK.

O servidor determinístico devolve as cinco chamadas capturadas e uma resposta
`REPLAY_OK`; a assertiva exige resposta terminal e as cinco execuções. Na execução
direta só SDK e HTTP local participam; a comparação `app` inclui `RouterLLMBridge`
com inferência falsa. Não há consulta a fornecedor nem comprovação de preços reais.

| SDK / transporte | Limite | Resultado |
| --- | ---: | --- |
| 0.1.8 / direto, sumarizador imediato | 50.000 | PASS no diagnóstico anterior |
| 0.1.8 / direto, sumarizador com atraso de 12 s | 50.000 | `trajectory converted to zero chat messages`, reproduzido duas vezes |
| 0.1.23 / direto, mesma carga e controle de atraso | 50.000 | FAIL explícito de limite, reproduzido duas vezes |
| 0.1.23 / direto, só limite alterado | 100.000 | PASS, três requests e cinco execuções |
| 0.1.23 / ponte do app, mesma carga | 100.000 | PASS, três requests e cinco execuções |

O controle de atraso só afeta requests internos sem ferramentas; não deve ser
interpretado como atraso efetivamente exercido se a versão nova não os emite.
O replay 0.1.23 produziu três requests com ferramentas, sem request desse tipo.

Comandos do ambiente isolado (PowerShell, a partir do worktree):

```powershell
$sdkPython = '.scratch/agy-upgrade/venv/Scripts/python.exe'
$replay = '.scratch/agy-upgrade/replay/latest_replay.py'
& $sdkPython $replay --capture water --transport direct --summary-delay 12 --compaction-threshold 50000
& $sdkPython $replay --capture water --transport direct --summary-delay 12 --compaction-threshold 100000
& $sdkPython $replay --capture water --transport app --summary-delay 12 --compaction-threshold 100000
```

Saída relevante, sem dados privados:

```text
50k: FAIL agent max token limit error: could not convert a single message before hitting truncation
Total attempted tokens: ~75601 (max_token_limit 50000)
Base context: ~75370 (instructions: ~63240, tool definitions: ~12130)
Most recent step (checkpoint): ~231
100k: PASS 3 model_requests 5 tool_executions
```

Conclusão limitada: atualizar o SDK sozinho não torna verde o replay com o teto
atual. A versão nova apresenta um limite explícito que inclui a base fixa; resumir
histórico não faz essa base desaparecer. O controle de 100 mil passou sem reduzir
o payload. Não prova que 100 mil seja a política correta para todos os modelos,
nem identifica todos os fatores do incidente no Linux/DEV.

## Compatibilidade do aplicativo

- `PersistentLocalOpenAIAgentConfig` agora delega construção ao SDK. A cópia manual
  do construtor 0.1.8 foi removida: o SDK 0.1.23 já encaminha continuação e novos campos.
- Orçamentos migram para `CompactionConfig` sem mudar os valores.
- Turnos com `ASK_QUESTION` pedem `AgentBehavior.INTERACTIVE`; sem isso, os testes
  reais do SDK deixavam de abrir checkpoints.
- Uso do nome canônico `INVOKE_SUBAGENT`, preservando as regras de delegação.
- A versão nova também emite thinking nativo. A publicação existente pela ponte
  conserva a barreira antes da execução de ferramentas; o adaptador escolhe uma
  fonte enquanto essa publicação está ativa e ignora snapshots repetidos sem delta.
  Observação de conclusão de ferramentas permanece coberta pelo contrato existente.
- O teste de isolamento de sessões de pai/filho usava `salvar_analise`, excluída
  da lista de ferramentas do filho. Em 0.1.8 ainda conseguia executá-la; em
  0.1.23 o filho não a recebeu. O fixture passou a usar `ler_documento`, ferramenta admitida,
  mantendo a transação concorrente e as assertivas de isolamento. Não se ampliou a
  lista de ferramentas do produto para satisfazer o teste.

Retomada entre versões: um processo 0.1.8 gravou uma conversa sintética; outro,
0.1.23, abriu o mesmo ID/storage em `RESUME`. O servidor verificou a presença do
turno anterior e da resposta anterior. PASS. Esse controle cobre texto persistido;
não prova migração de todas as trajetórias/formatos históricos de ferramentas.

## Validação e próxima decisão

Passaram 264 testes distintos: bateria de 119 de SDK/harness/ponte/probe/fronteira,
144 de preparação/investigações e um caso adicional de thinking nativo sem texto
da ponte. Rechecagens focadas e `pip check` do ambiente isolado também passaram.
Comparação dos pacotes resolvidos com o ambiente anterior confirmou que só o SDK
mudou entre dependências de execução (a versão da ferramenta `pip` é diferente).
O conjunto
inclui harness nativo, ponte, ferramentas, HITL, subagentes, persistência, probe,
preparação e fronteira agnóstica do agente. São controles locais com inferência
determinística, não pesquisas completas no Railway.

A falha do replay original com 50 mil permanece conhecida e intencionalmente
separada desta atualização. Antes de publicar e repetir a pesquisa real, avaliar
o orçamento/carga como próxima variável e a disponibilidade de autenticação dos
providers armazenados. Não renovar credenciais nem alterar modelos automaticamente.
