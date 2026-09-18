import { test, expect } from '@playwright/test';
import {
  assistantMessages,
  assertRailwayLiveness,
  assertRailwayPreflight,
  createConversation,
  deleteConversation,
  expandedActivityByPill,
  expectNoLargeRepeatedBlock,
  getConversationHistory,
  getTurnProjection,
  liveAgentTimeout,
  openConversation,
  reasoningPills,
  reloadConversation,
  selectConversation,
  sendAndWait,
  sendMessage,
  userMessages,
  waitForActiveTurn,
  waitForAssistantCompletion,
  waitForStoppedTurn,
  workspaceId,
} from './support/railway-fixture.js';

const PRIVATE_PUBLIC_PATTERN = /api[_-]?key|authorization|bearer\s+|sdk_conversation_id|provider_(?:call|conversation|trajectory)_id|raw_(?:arguments|result)|parent_trajectory_id/i;

function markNotExercised(testInfo, reason) {
  testInfo.annotations.push({ type: 'NÃO EXERCITADO', description: reason });
}

function assertPublicSafe(value) {
  expect(JSON.stringify(value)).not.toMatch(PRIVATE_PUBLIC_PATTERN);
}

async function getWithTransportRetry(request, url, attempts = 3) {
  let lastError;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return await request.get(url);
    } catch (error) {
      lastError = error;
      if (attempt + 1 >= attempts) throw error;
      await new Promise((resolve) => setTimeout(resolve, 250 * (attempt + 1)));
    }
  }
  throw lastError;
}

async function listInvestigations(request) {
  const response = await getWithTransportRetry(
    request,
    `/api/workspace/${workspaceId}/investigations`,
  );
  expect(response.ok(), await response.text()).toBeTruthy();
  const body = await response.json();
  expect(Array.isArray(body)).toBeTruthy();
  return body;
}

async function candidateFixture(request, minimumFiles = 0) {
  const response = await request.get(`/api/workspace/${workspaceId}/candidates?limit=50`);
  expect(response.ok(), await response.text()).toBeTruthy();
  const candidates = await response.json();
  expect(Array.isArray(candidates)).toBeTruthy();
  expect(candidates.length, 'O workspace E2E precisa ter ao menos um candidato real.').toBeGreaterThan(0);

  let fallback = null;
  for (const candidate of candidates.slice(0, 20)) {
    const id = candidate.id ?? candidate.candidate_id;
    if (id == null) continue;
    const detailResponse = await request.get(
      `/api/workspace/${workspaceId}/candidate/${id}?fetch_files=true`,
    );
    if (!detailResponse.ok()) continue;
    const detail = await detailResponse.json();
    const fixture = { candidate, detail, id, files: detail.arquivos || [] };
    fallback ||= fixture;
    if (fixture.files.length >= minimumFiles) return fixture;
  }
  return minimumFiles === 0 ? fallback : null;
}

function candidateLabel(fixture) {
  const value = fixture?.detail || fixture?.candidate || {};
  return value.objeto_compra
    || value.titulo
    || value.title
    || value.descricao
    || value.numero_controle_pncp
    || `candidato ${fixture?.id}`;
}

async function validateObservedPills(page, allowedTurnIds) {
  const pills = reasoningPills(page);
  const ids = [];
  for (let index = 0; index < await pills.count(); index += 1) {
    const pill = pills.nth(index);
    const turnId = await pill.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();
    expect(allowedTurnIds).toContain(turnId);
    expect((await pill.innerText()).trim()).not.toBe('');
    ids.push(turnId);
  }
  expect(new Set(ids).size).toBe(ids.length);
  return ids;
}

async function waitForHitlOrTerminal(page, previousAssistantCount) {
  const modal = page.getByTestId('agy-question-modal-overlay');
  let observed = 'active';
  await expect.poll(async () => {
    if (await modal.isVisible().catch(() => false)) {
      observed = 'hitl';
      return observed;
    }
    const messages = assistantMessages(page);
    if (await messages.count() > previousAssistantCount) {
      const status = await messages.nth(previousAssistantCount).getAttribute('data-message-status');
      if (status === 'complete') observed = 'complete';
    }
    return observed;
  }, { timeout: liveAgentTimeout }).not.toBe('active');
  return observed;
}

async function answerVisibleHitl(page, optionIndex = 0) {
  const modal = page.getByTestId('agy-question-modal-overlay');
  await expect(modal).toBeVisible({ timeout: liveAgentTimeout });
  const question = (await modal.innerText()).trim();
  const options = modal.getByRole('radio');
  const count = await options.count();
  expect(count).toBeGreaterThan(0);
  expect(count).toBeLessThanOrEqual(3);
  await options.nth(Math.min(optionIndex, count - 1)).check();
  const responsePromise = page.waitForResponse((response) =>
    response.request().method() === 'POST'
      && /\/turns\/[^/]+\/input$/.test(new URL(response.url()).pathname),
  );
  await modal.getByRole('button', { name: 'Confirmar Decisão' }).click();
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  await expect(modal).toBeHidden({ timeout: 10_000 });
  return { question, body: await response.json() };
}

async function waitUntilNoActiveTurn(request, conversationId) {
  await expect.poll(async () => {
    const projection = await getTurnProjection(request, conversationId);
    return (projection.turns || []).some((turn) =>
      ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status));
  }, { timeout: liveAgentTimeout }).toBeFalsy();
}

test.describe('@live Railway Wave 2 — matriz canônica L-00..L-19', () => {
  let conversation = null;
  let preflightPassed = false;
  let environmentAbortReason = null;
  let consecutiveLivenessFailures = 0;
  let hitlWasExercised = false;
  let retentionProbe = null;

  test.beforeEach(async ({ page, request }, testInfo) => {
    if (testInfo.title.startsWith('L-00')) return;
    if (!preflightPassed) {
      await assertRailwayPreflight(page, request);
      preflightPassed = true;
    }
    test.skip(Boolean(environmentAbortReason), environmentAbortReason || 'Ambiente live perdido');

    try {
      await assertRailwayLiveness(request);
      consecutiveLivenessFailures = 0;
    } catch (error) {
      consecutiveLivenessFailures += 1;
      testInfo.annotations.push({ type: 'AMBIENTE', description: String(error?.message || error) });
      if (String(error?.message || error).includes('E2E_SHA_CHANGED') || consecutiveLivenessFailures >= 3) {
        environmentAbortReason = 'Ambiente Railway DEV perdeu liveness ou mudou de SHA.';
      }
      throw error;
    }

    conversation = await createConversation(request, `E2E ${testInfo.title.slice(0, 42)}`);
    await openConversation(page, conversation);
  });

  test.afterEach(async ({ request }, testInfo) => {
    if (testInfo.title.startsWith('L-00')) return;
    if (conversation?.id) await deleteConversation(request, conversation.id);
    conversation = null;
  });

  test('L-00 preflight/liveness DEV, SHA, APIs, workspace e cleanup', async ({ page, request }) => {
    await assertRailwayPreflight(page, request);
    preflightPassed = true;
  });

  test('L-01 bootstrap e hard refresh mantêm conversa e composer utilizáveis', async ({ page }) => {
    await reloadConversation(page, conversation);
    await expect(page.getByTestId('workspace-shell')).toBeVisible();
    await expect(page.getByTestId('active-chat-window')).toBeVisible();
    await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
  });

  test('L-02 mensagem simples conclui, persiste e não duplica após reload', async ({ page }) => {
    const assistant = await sendAndWait(page, conversation.id, 'oi');
    await expect(userMessages(page)).toHaveCount(1);
    await expect(userMessages(page).first()).toHaveText(/^oi$/i);
    await expect(assistant).not.toHaveText(/^oioi/i);
    expectNoLargeRepeatedBlock(await assistant.innerText());
    const turnId = await assistant.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();

    await reloadConversation(page, conversation);
    await expect(userMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page).first()).toHaveAttribute('data-turn-id', turnId);
    expectNoLargeRepeatedBlock(await assistantMessages(page).first().innerText());
  });

  test('L-03 dois turnos isolam mensagens e qualquer activity realmente observada', async ({ page }) => {
    const first = await sendAndWait(
      page,
      conversation.id,
      'Se for útil, consulte os candidatos deste workspace e responda em uma frase.',
    );
    const second = await sendAndWait(
      page,
      conversation.id,
      'Responda em uma frase curta confirmando que recebeu esta segunda mensagem.',
    );
    await expect(userMessages(page)).toHaveCount(2);
    await expect(assistantMessages(page)).toHaveCount(2);
    const turnIds = [await first.getAttribute('data-turn-id'), await second.getAttribute('data-turn-id')];
    expect(turnIds[0]).not.toBe(turnIds[1]);
    const before = await validateObservedPills(page, turnIds);
    await reloadConversation(page, conversation);
    await expect(userMessages(page)).toHaveCount(2);
    await expect(assistantMessages(page)).toHaveCount(2);
    expect(await validateObservedPills(page, turnIds)).toEqual(before);
  });

  test('L-04 duas conversas não misturam mensagens, turns ou activity', async ({ page, request }) => {
    const first = await sendAndWait(page, conversation.id, 'Responda em uma frase contendo o marcador CONVERSA A.');
    const firstTurnId = await first.getAttribute('data-turn-id');
    const secondConversation = await createConversation(request, 'E2E L-04 conversa B');
    try {
      await reloadConversation(page, conversation);
      await selectConversation(page, secondConversation);
      const second = await sendAndWait(page, secondConversation.id, 'Responda em uma frase contendo o marcador CONVERSA B.');
      expect(await second.getAttribute('data-turn-id')).not.toBe(firstTurnId);
      await selectConversation(page, conversation);
      await expect(page.getByRole('log')).not.toContainText('CONVERSA B');
      await reloadConversation(page, conversation);
      await expect(assistantMessages(page)).toHaveCount(1);
      await expect(assistantMessages(page).first()).toHaveAttribute('data-turn-id', firstTurnId);
      await expect(page.getByRole('log')).not.toContainText('CONVERSA B');
    } finally {
      await deleteConversation(request, secondConversation.id);
    }
  });

  test('L-05 cancelamento no primeiro estado ativo termina em stopped sem exigir reasoning', async ({ page }) => {
    await sendMessage(page, 'Faça uma análise suficientemente longa para permitir interrupção antes da conclusão.');
    await expect(page.getByTestId('chat-stop')).toBeVisible({ timeout: liveAgentTimeout });
    const active = await waitForActiveTurn(page.request, conversation.id);
    await page.getByTestId('chat-stop').click();
    await waitForStoppedTurn(page, conversation.id, active.id);
    expect((await assistantMessages(page).allTextContents()).every((text) => text.trim().length > 0)).toBeTruthy();
    const stopped = await getTurnProjection(page.request, conversation.id, active.id);
    const before = JSON.stringify(stopped.activity || []);
    await page.waitForTimeout(1_000);
    const after = await getTurnProjection(page.request, conversation.id, active.id);
    expect(JSON.stringify(after.activity || [])).toBe(before);
    await reloadConversation(page, conversation);
    expect((await getTurnProjection(page.request, conversation.id, active.id)).turns[0]?.outcome_status).toBe('stopped');
  });

  test('L-06 cancelamento após texto congela conteúdo, persiste e permite retry', async ({ page }) => {
    await sendMessage(page, 'Escreva uma resposta longa, com muitos parágrafos curtos, para que eu possa interromper durante o texto.');
    const assistant = assistantMessages(page).last();
    await expect.poll(async () => (await assistant.innerText()).trim().length, { timeout: liveAgentTimeout }).toBeGreaterThan(0);
    const active = await waitForActiveTurn(page.request, conversation.id);
    await page.getByTestId('chat-stop').click();
    await waitForStoppedTurn(page, conversation.id, active.id);
    const frozenText = await assistant.innerText();
    await page.waitForTimeout(1_500);
    await expect(assistant).toHaveText(frozenText);
    await reloadConversation(page, conversation);
    if (await assistantMessages(page).count()) await expect(assistantMessages(page).last()).toHaveText(frozenText);
    const retry = await sendAndWait(page, conversation.id, 'Responda somente RETRY OK.');
    await expect(retry).toContainText(/RETRY OK/i);
  });

  test('L-07 tool/activity é condicional, mas qualquer atividade pública é segura', async ({ page }, testInfo) => {
    const assistant = await sendAndWait(page, conversation.id, 'Para responder, consulte uma ferramenta do workspace se isso realmente ajudar e resuma o resultado.');
    const turnId = await assistant.getAttribute('data-turn-id');
    const projection = await getTurnProjection(page.request, conversation.id, turnId);
    assertPublicSafe(projection.activity || []);
    const tools = (projection.activity || []).filter((row) => row.event_type === 'tool');
    if (tools.length === 0) {
      markNotExercised(testInfo, 'A LLM concluiu sem tool; o branch de tool não foi exercitado.');
      return;
    }
    expect(tools.every((row) => row.metadata?.tool_name)).toBeTruthy();
    const sequences = tools.map((row) => row.sequence).filter((value) => Number.isFinite(value));
    expect(sequences).toEqual([...sequences].sort((a, b) => a - b));
    assertPublicSafe(await expandedActivityByPill(page));
  });

  test('L-08 HITL simples é validado somente se a trajetória realmente abrir checkpoint', async ({ page }, testInfo) => {
    const previous = await assistantMessages(page).count();
    await sendMessage(page, 'Avalie o workspace. Se houver uma decisão material que realmente precise de mim, faça uma pergunta HITL com até três opções; caso contrário, conclua normalmente.');
    const state = await waitForHitlOrTerminal(page, previous);
    if (state === 'complete') {
      await waitForAssistantCompletion(page, conversation.id, previous);
      markNotExercised(testInfo, 'A LLM não precisou de HITL nesta trajetória.');
      return;
    }
    const active = await waitForActiveTurn(page.request, conversation.id);
    const accepted = await answerVisibleHitl(page, 0);
    expect(accepted.body).toMatchObject({ status: 'accepted', turn_id: active.id });
    const assistant = await waitForAssistantCompletion(page, conversation.id, previous);
    await expect(assistant).toHaveAttribute('data-turn-id', active.id);
    hitlWasExercised = true;
    await reloadConversation(page, conversation);
    await expect(page.getByTestId('agy-question-modal-overlay')).toBeHidden();
  });

  test('L-09 HITL replay/multi-etapas valida apenas a sequência realmente alcançada', async ({ page }, testInfo) => {
    if (!hitlWasExercised) {
      markNotExercised(testInfo, 'L-08 não exerceu HITL; o precondition de L-09 não foi alcançado.');
      return;
    }
    const previous = await assistantMessages(page).count();
    await sendMessage(page, 'Faça uma análise em etapas. Quando uma decisão material for necessária, use HITL; se outra decisão realmente distinta surgir depois, pode perguntar novamente. Não force ferramentas desnecessárias.');
    const answeredQuestions = [];
    for (let guard = 0; guard < 4; guard += 1) {
      const state = await waitForHitlOrTerminal(page, previous);
      if (state === 'complete') break;
      answeredQuestions.push((await answerVisibleHitl(page, guard % 2)).question);
    }
    await waitForAssistantCompletion(page, conversation.id, previous);
    const turnId = await assistantMessages(page).nth(previous).getAttribute('data-turn-id');
    const projection = await getTurnProjection(page.request, conversation.id, turnId);
    const checkpoints = (projection.activity || []).filter((row) => row.event_type === 'checkpoint');
    expect(checkpoints.length).toBe(answeredQuestions.length);
    const ids = checkpoints.map((row) => row.step_id || row.id).filter(Boolean);
    expect(new Set(ids).size).toBe(ids.length);
    assertPublicSafe(projection);
  });

  test('L-10 Deep Analysis limitada termina uma vez, persiste e aceita zero child', async ({ page, request }) => {
    const fixture = await candidateFixture(request, 0);
    expect(fixture).toBeTruthy();
    const beforeIds = new Set((await listInvestigations(request)).map((item) => item.id));
    const assistant = await sendAndWait(page, conversation.id, `Faça uma checagem profunda mas limitada do candidato ${fixture.id} (${candidateLabel(fixture)}). Responda só ao que puder sustentar nas fontes disponíveis, indicando fonte e limitações; não é obrigatório criar trajetória filha.`);
    expectNoLargeRepeatedBlock(await assistant.innerText());
    const turnId = await assistant.getAttribute('data-turn-id');
    expect((await getTurnProjection(page.request, conversation.id, turnId)).turns[0]?.outcome_status).toBe('completed');
    const children = page.getByTestId('subagent-trajectory');
    for (let index = 0; index < await children.count(); index += 1) await expect(children.nth(index)).toHaveAttribute('data-attribution', 'verified');
    (await listInvestigations(request)).filter((item) => !beforeIds.has(item.id)).forEach(assertPublicSafe);
    await reloadConversation(page, conversation);
    await expect(assistantMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page).first()).toHaveAttribute('data-turn-id', turnId);
  });

  test('L-11 Deep Analysis multidocumento é finita sem exigir child, tool ou fan-out', async ({ page, request }, testInfo) => {
    const fixture = await candidateFixture(request, 2);
    if (!fixture) {
      markNotExercised(testInfo, 'Nenhum candidato do fixture possui ao menos dois anexos conhecidos.');
      return;
    }
    const assistant = await sendAndWait(page, conversation.id, `Faça uma investigação profunda do candidato ${fixture.id} (${candidateLabel(fixture)}) reconciliando pelo menos dois documentos disponíveis. Dê uma única síntese final, fontes, cobertura e limitações. Escolha livremente a melhor trajetória; child/fan-out não são obrigatórios.`);
    expectNoLargeRepeatedBlock(await assistant.innerText());
    const turnId = await assistant.getAttribute('data-turn-id');
    const projection = await getTurnProjection(page.request, conversation.id, turnId);
    expect(projection.turns[0]?.outcome_status).toBe('completed');
    assertPublicSafe(projection);
    await reloadConversation(page, conversation);
    await expect(assistantMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page).first()).toHaveAttribute('data-turn-id', turnId);
  });

  test('L-12 atribuição de child é verificada somente quando launch realmente ocorre', async ({ page, request }, testInfo) => {
    const fixture = await candidateFixture(request, 0);
    const assistant = await sendAndWait(page, conversation.id, `Analise profundamente o candidato ${fixture.id} (${candidateLabel(fixture)}). Se sua melhor estratégia justificar uma trajetória filha, use-a; caso contrário conclua diretamente.`);
    const turnId = await assistant.getAttribute('data-turn-id');
    const pills = reasoningPills(page);
    for (let index = 0; index < await pills.count(); index += 1) {
      const button = pills.nth(index).getByRole('button').first();
      if (await button.isVisible()) await button.click();
    }
    const trajectories = page.getByTestId('subagent-trajectory');
    if (await trajectories.count() === 0) {
      markNotExercised(testInfo, 'A trajetória escolhida pelo Maestro não lançou child.');
      return;
    }
    for (let index = 0; index < await trajectories.count(); index += 1) {
      const child = trajectories.nth(index);
      await expect(child).toHaveAttribute('data-attribution', 'verified');
      assertPublicSafe(await child.innerText());
    }
    expect((await getTurnProjection(page.request, conversation.id, turnId)).turns[0]?.outcome_status).toBe('completed');
  });

  test('L-13 segundo root real recebe 409 sem corromper o root ativo', async ({ page, browser }) => {
    const secondPage = await browser.newPage();
    try {
      await openConversation(secondPage, conversation);
      await sendMessage(page, 'Faça uma tarefa longa o bastante para permanecer ativa por alguns instantes.');
      const active = await waitForActiveTurn(page.request, conversation.id);
      const response = await secondPage.request.post(`/api/workspace/${workspaceId}/chat/stream`, {
        data: { message: 'SEGUNDO ROOT CONCORRENTE E2E', show_reasoning: false, client_message_id: `e2e-root-${Date.now()}`, conversation_id: conversation.id },
        headers: { Accept: 'text/event-stream' },
        timeout: 30_000,
      });
      expect(response.status()).toBe(409);
      expect((await getTurnProjection(page.request, conversation.id, active.id)).turns[0]?.outcome_status).toMatch(/running|awaiting_input|waiting_for_input/);
      await page.getByTestId('chat-stop').click();
      await waitForStoppedTurn(page, conversation.id, active.id);
      const retry = await sendAndWait(secondPage, conversation.id, 'Responda somente OK após o conflito.');
      await expect(retry).toContainText(/OK/i);
    } finally {
      await secondPage.close();
    }
  });

  test('L-14 composer do root ativo envia steering, não um root concorrente', async ({ page }) => {
    await sendMessage(page, 'Faça uma análise longa e cuidadosa do workspace antes de concluir.');
    const active = await waitForActiveTurn(page.request, conversation.id);
    await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
    const responses = [];
    const onResponse = (response) => {
      const path = new URL(response.url()).pathname;
      if (/\/steering$/.test(path) || /\/chat\/stream$/.test(path)) responses.push({ path, status: response.status() });
    };
    page.on('response', onResponse);
    await sendMessage(page, 'Priorize primeiro os riscos mais relevantes.');
    await sendMessage(page, 'Inclua também uma nota curta sobre limitações.');
    await expect(userMessages(page)).toHaveCount(3);
    await waitUntilNoActiveTurn(page.request, conversation.id);
    page.off('response', onResponse);
    expect(responses.some((item) => /\/steering$/.test(item.path))).toBeTruthy();
    expect(responses.every((item) => item.status !== 409)).toBeTruthy();
    const history = await getConversationHistory(page.request, conversation.id);
    const userTexts = (history.messages || []).filter((item) => item.role === 'user').map((item) => JSON.stringify(item.content));
    expect(userTexts.some((text) => text.includes('Priorize primeiro'))).toBeTruthy();
    expect(userTexts.some((text) => text.includes('Inclua também'))).toBeTruthy();
    assertPublicSafe(await getTurnProjection(page.request, conversation.id, active.id));
  });

  test('L-15 outra conversa conclui enquanto a primeira permanece ativa', async ({ page, request, browser }) => {
    const secondConversation = await createConversation(request, 'E2E L-15 conversa B');
    const secondPage = await browser.newPage();
    const secondRootResponses = [];
    const secondRootFailures = [];
    secondPage.on('response', (response) => {
      if (response.request().method() === 'POST' && /\/chat\/stream$/.test(new URL(response.url()).pathname)) {
        secondRootResponses.push(response.status());
      }
    });
    secondPage.on('requestfailed', (request) => {
      if (request.method() === 'POST' && /\/chat\/stream$/.test(new URL(request.url()).pathname)) {
        secondRootFailures.push(request.failure()?.errorText || 'request failed');
      }
    });
    try {
      await openConversation(secondPage, secondConversation);
      await sendMessage(page, 'Faça uma análise longa desta conversa antes de responder.');
      const activeA = await waitForActiveTurn(page.request, conversation.id);
      const previousB = await assistantMessages(secondPage).count();
      await sendMessage(secondPage, 'Responda em uma frase contendo B LIVRE.');
      await expect.poll(
        () => secondRootResponses.length + secondRootFailures.length,
        { timeout: 30_000 },
      ).toBeGreaterThan(0);
      expect(secondRootFailures, `Falha de rede no root da conversa B: ${secondRootFailures.join('; ')}`).toEqual([]);
      expect(secondRootResponses.at(-1)).toBe(200);
      const assistantB = await waitForAssistantCompletion(secondPage, secondConversation.id, previousB);
      const turnB = await assistantB.getAttribute('data-turn-id');
      expect(turnB).not.toBe(activeA.id);
      const projectionB = await getTurnProjection(secondPage.request, secondConversation.id, turnB);
      expect(projectionB.turns[0]?.outcome_status).toBe('completed');
      const projectionA = await getTurnProjection(page.request, conversation.id, activeA.id);
      if (['running', 'awaiting_input', 'waiting_for_input'].includes(projectionA.turns[0]?.outcome_status)) {
        await page.getByTestId('chat-stop').click();
        await waitForStoppedTurn(page, conversation.id, activeA.id);
      }
    } finally {
      await secondPage.close();
      await deleteConversation(request, secondConversation.id);
    }
  });

  test('L-16 timer de activity congela após terminal e retry continua funcional', async ({ page }, testInfo) => {
    const assistant = await sendAndWait(page, conversation.id, 'Consulte uma ferramenta do workspace se for útil e responda de forma breve.');
    const turnId = await assistant.getAttribute('data-turn-id');
    const pill = page.locator(`[data-testid="reasoning-pill"][data-turn-id="${turnId}"]`).first();
    if (await pill.count() === 0) {
      markNotExercised(testInfo, 'O turno não produziu activity pública; branch do timer não foi exercitado.');
    } else {
      const label = pill.getByRole('button').first().locator('.reasoning-accordion__label');
      const frozen = await label.innerText();
      expect(frozen).toMatch(/Trabalhou por \d/i);
      await page.waitForTimeout(2_000);
      await expect(label).toHaveText(frozen);
      await reloadConversation(page, conversation);
      const reloaded = page.locator(`[data-testid="reasoning-pill"][data-turn-id="${turnId}"]`).first();
      const reloadedLabel = reloaded.getByRole('button').first().locator('.reasoning-accordion__label');
      await expect(reloadedLabel).toHaveText(/Trabalhou por \d/i);
      const reloadedFrozen = await reloadedLabel.innerText();
      await page.waitForTimeout(2_000);
      await expect(reloadedLabel).toHaveText(reloadedFrozen);
    }
    const retry = await sendAndWait(page, conversation.id, 'Responda somente RETRY OK.');
    await expect(retry).toContainText(/RETRY OK/i);
  });

  test('L-17 artifact/provenance público é coerente quando a trajetória cria artifact', async ({ page, request }, testInfo) => {
    test.setTimeout(Math.max(600_000, liveAgentTimeout * 2));
    const fixture = await candidateFixture(request, 0);
    const beforeIds = new Set((await listInvestigations(request)).map((item) => item.id));
    const assistant = await sendAndWait(
      page,
      conversation.id,
      `Faça análise profunda exclusivamente do documento do candidato ${fixture.id} (${candidateLabel(fixture)}): verifique apenas se há preços efetivos ou se é uma pesquisa/convite sem resultado. Cite a fonte documental, explicite a limitação e não amplie a análise para outros candidatos.`,
    );
    expectNoLargeRepeatedBlock(await assistant.innerText());
    const created = (await listInvestigations(request)).filter((item) => !beforeIds.has(item.id));
    if (created.length === 0) {
      markNotExercised(testInfo, 'A trajetória concluiu sem criar Investigation/artifact.');
      return;
    }
    let exercised = false;
    for (const investigation of created) {
      const response = await getWithTransportRetry(
        request,
        `/api/workspace/${workspaceId}/investigations/${investigation.id}/artifact`,
      );
      if (response.status() === 404) continue;
      expect(response.ok(), await response.text()).toBeTruthy();
      const artifact = await response.json();
      exercised = true;
      expect(artifact.question).toBeTruthy();
      expect(Array.isArray(artifact.sources)).toBeTruthy();
      expect(Array.isArray(artifact.conclusions)).toBeTruthy();
      expect(Array.isArray(artifact.limitations)).toBeTruthy();
      const admittedIds = new Set((artifact.admitted_evidence || []).map((item) => item.id));
      for (const conclusion of artifact.conclusions) {
        for (const evidenceId of conclusion.evidence_ids || []) expect(admittedIds.has(evidenceId)).toBeTruthy();
      }
      assertPublicSafe(artifact);
      retentionProbe ||= {
        sourceConversationId: conversation.id,
        investigationId: investigation.id,
        selectedScopeId: artifact.selected_scope_id,
      };
    }
    if (!exercised) markNotExercised(testInfo, 'Investigation criada sem Research Artifact projetável nesta trajetória.');
  });

  test('L-18 exclusão da conversa preserva Investigation/artifact quando existentes', async ({ request }, testInfo) => {
    if (!retentionProbe) {
      markNotExercised(testInfo, 'L-17 não produziu Research Artifact nesta execução; retention não foi exercitado.');
      return;
    }

    const conversationsResponse = await getWithTransportRetry(
      request,
      `/api/workspace/${workspaceId}/conversations`,
    );
    expect(conversationsResponse.ok(), await conversationsResponse.text()).toBeTruthy();
    const conversations = await conversationsResponse.json();
    expect(conversations.some((item) => item.id === retentionProbe.sourceConversationId)).toBeFalsy();

    expect(
      (await listInvestigations(request)).some((item) => item.id === retentionProbe.investigationId),
    ).toBeTruthy();
    const artifactAfterResponse = await getWithTransportRetry(
      request,
      `/api/workspace/${workspaceId}/investigations/${retentionProbe.investigationId}/artifact`,
    );
    expect(artifactAfterResponse.ok(), await artifactAfterResponse.text()).toBeTruthy();
    const artifactAfter = await artifactAfterResponse.json();
    expect(artifactAfter.investigation_id).toBe(retentionProbe.investigationId);
    expect(artifactAfter.selected_scope_id).toBe(retentionProbe.selectedScopeId);
    assertPublicSafe(artifactAfter);
  });

  test('L-19 inspeção pública continua segura e utilizável em desktop e mobile', async ({ page, request }, testInfo) => {
    const candidateSearch = page.getByRole('textbox', { name: 'Buscar candidatos por título, órgão, PNCP ou UF' });
    expect(await candidateSearch.count()).toBeGreaterThan(0);
    await page.getByRole('button', { name: 'Abrir investigações' }).click();
    await expect(page.getByTestId('investigation-index-panel')).toBeVisible();
    assertPublicSafe(await page.getByTestId('investigation-index-panel').innerText());
    await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
    const investigations = await listInvestigations(request);
    const artifactButton = page.getByRole('button', { name: /Abrir Research Artifact:/i }).first();
    if (investigations.length > 0 && await artifactButton.count()) {
      await artifactButton.click();
      await expect(page.getByTestId('research-artifact-panel')).toBeVisible();
      assertPublicSafe(await page.getByTestId('research-artifact-panel').innerText());
    } else {
      markNotExercised(testInfo, 'Não havia artifact disponível para inspeção nesta execução.');
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId('active-chat-window')).toBeVisible();
    await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
    if (await page.getByTestId('research-artifact-panel').count()) {
      await expect(page.getByTestId('research-artifact-panel')).toBeVisible();
    } else {
      await expect(page.getByTestId('investigation-index-panel')).toBeVisible();
    }
  });
});
