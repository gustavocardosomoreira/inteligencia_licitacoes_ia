# Railway Wave 2 E2E

Esta suíte cobre a camada Railway live da matriz canônica da issue 97: `L-00`
a `L-19`. Ela complementa os 20 contratos backend (`B-01`–`B-20`) e os 16
contratos adapter/UI (`U-01`–`U-16`), totalizando 56 cenários planejados.

Os casos live validam contratos públicos e não tentam obrigar a LLM a escolher
uma trajetória específica. Reasoning, tool, HITL, child/fan-out e artifact são
adaptativos: quando um branch não ocorre, o teste registra `NÃO EXERCITADO` e
continua validando os invariantes obrigatórios. Cardinalidades e topologias
exatas pertencem às fixtures determinísticas B/U.

## Pré-requisito

Use um workspace descartável que esteja entre os 20 mais recentes da Railway.
Os testes criam e removem conversas duráveis nesse workspace; não escrevem
diretamente no banco. O texto da necessidade deve conter `[E2E]` (ou o valor
de `E2E_WORKSPACE_MARKER`), e a execução exige autorização explícita porque
análises profundas podem persistir pesquisa no nível do workspace.

```powershell
cd frontend
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_BACKEND_HEALTH_VIA_RAILWAY='1' # backend DEV é privado; usa Railway SSH read-only
$env:E2E_WORKSPACE_ID='<uuid-do-workspace-descartável>'
$env:E2E_WORKSPACE_MARKER='[E2E]'
$env:E2E_EXPECTED_SHA='<sha-do-deploy-dev>'
$env:E2E_RAILWAY_ENVIRONMENT_ID='f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
npm run test:e2e:railway
```

`L-00` é obrigatório e roda antes dos cenários funcionais. Ele confirma Railway
DEV, health/backend, SHA, proxy `/api/config/llm`, workspace/marcador, leitura de
chat/activity, criação+remoção exata de uma conversa efêmera e shell/composer.
Se falhar, os demais casos ficam `ABORTADO NO PREFLIGHT`. Mudança de SHA durante
a matriz também interrompe a execução subsequente; três falhas consecutivas de
liveness fazem o mesmo.

Se o backend ganhar um endpoint público de health, `E2E_BACKEND_HEALTH_URL` pode
ser usado no lugar de `E2E_BACKEND_HEALTH_VIA_RAILWAY=1`. O fallback por SSH só
consulta `/health` no serviço `backend` do projeto DEV conhecido e não altera o
serviço.

Variáveis opcionais:

- `E2E_AGENT_TIMEOUT_MS`: espera máxima por uma execução real do agente
  (padrão: 240000 ms).
- `E2E_KEEP_CONVERSATIONS=1`: preserva as conversas criadas para inspeção.

Para executar um caso isolado:

```powershell
npx playwright test e2e/railway-wave2.spec.js --project=railway-chromium --grep "L-02"
```

Falhas guardam screenshot, vídeo e trace em
`frontend/test-results/e2e-artifacts`. A suíte tem um worker para reduzir
disputas pelo lease do agente, mas os casos são independentes: uma falha não
impede os testes seguintes.

O helper de conclusão não usa o estado do composer como oráculo, porque o
composer permanece habilitado durante um root ativo para steering. Um turno só é
considerado concluído quando a mensagem está `complete` no DOM, a projeção do
turno está `completed` e o histórico durável contém a assistant correspondente ao
mesmo `turn_id`. Cancelamentos usam o estado terminal `stopped` separadamente.
