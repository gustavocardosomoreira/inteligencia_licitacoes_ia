# Railway Wave 2 E2E

Esta suíte Playwright automatiza, na mesma ordem e pelos contratos públicos do
app, os 14 testes manuais de conversa, atividade, interrupção, checkpoint,
análise profunda e concorrência.

## Pré-requisito

Use um workspace descartável que esteja entre os 20 mais recentes da Railway.
Os testes criam e removem conversas duráveis nesse workspace; não escrevem
diretamente no banco. O texto da necessidade deve conter `[E2E]` (ou o valor
de `E2E_WORKSPACE_MARKER`), e a execução exige autorização explícita porque
análises profundas podem persistir pesquisa no nível do workspace.

```powershell
cd frontend
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='<uuid-do-workspace-descartável>'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
npm run test:e2e:railway
```

Variáveis opcionais:

- `E2E_AGENT_TIMEOUT_MS`: espera máxima por uma execução real do agente
  (padrão: 240000 ms).
- `E2E_WORKSPACE_MARKER`: marcador obrigatório no objeto do workspace
  (padrão: `[E2E]`).
- `E2E_KEEP_CONVERSATIONS=1`: preserva as conversas criadas para inspeção.

Para executar um caso isolado:

```powershell
npx playwright test --project=railway-chromium --grep "2\. oi produz"
```

Falhas guardam screenshot, vídeo e trace em
`frontend/test-results/e2e-artifacts`. A suíte tem um worker para reduzir
disputas pelo lease do agente, mas os casos são independentes: uma falha não
impede os testes seguintes.

Os cenários 10–13 dependem de comportamento real do agente (checkpoint,
trajetória filha e turno sem atividade). Eles falham, em vez de se auto-pular,
quando o comportamento solicitado não acontece; isso torna visíveis as mesmas
regressões observadas manualmente.
