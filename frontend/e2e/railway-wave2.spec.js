import { test, expect } from '@playwright/test';
import {
  assistantMessages,
  createConversation,
  deleteConversation,
  expandedActivityByPill,
  expectNoLargeRepeatedBlock,
  hardReload,
  liveAgentTimeout,
  openConversation,
  openWorkspace,
  reloadConversation,
  reasoningPills,
  selectConversation,
  sendAndWait,
  sendMessage,
  userMessages,
  waitForAssistantCompletion,
  workspaceId,
} from './support/railway-fixture.js';

async function getTurnProjection(page, conversationId, turnId) {
  const response = await page.request.get(
    `/api/workspace/${workspaceId}/activity?conversation_id=${conversationId}&turn_id=${turnId}`,
  );
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

async function answerPendingHitl(page, expectedQuestion, optionIndex = 0) {
  const modal = page.getByTestId('agy-question-modal-overlay');
  await expect(modal).toBeVisible({ timeout: liveAgentTimeout });
  await expect(modal).toContainText(expectedQuestion);
  const options = modal.getByRole('radio');
  expect(await options.count()).toBeGreaterThan(optionIndex);
  await options.nth(optionIndex).check();
  const responsePromise = page.waitForResponse((response) =>
    response.request().method() === 'POST'
      && /\/turns\/[^/]+\/input$/.test(new URL(response.url()).pathname),
  );
  await modal.getByRole('button', { name: 'Confirmar Decisão' }).click();
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  const body = await response.json();
  await expect(modal).toBeHidden({ timeout: 10_000 });
  return body;
}

test.describe('Railway Wave 2 — roteiro manual automatizado', () => {
  let conversation;

  test.beforeEach(async ({ page, request }, testInfo) => {
    conversation = await createConversation(request, `E2E ${testInfo.title.slice(0, 30)}`);
    await openConversation(page, conversation);
  });

  test.afterEach(async ({ request }) => {
    await deleteConversation(request, conversation?.id);
  });

  test('1. carregamento e hard refresh mantêm a conversa principal utilizável', async ({ page }) => {
    await reloadConversation(page, conversation);
    await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
  });

  test('2. oi produz uma única mensagem por papel, sem eco nem resposta duplicada', async ({ page }) => {
    const assistant = await sendAndWait(page, 'oi');

    await expect(userMessages(page)).toHaveCount(1);
    await expect(userMessages(page).first()).toHaveText(/^oi$/i);
    // A natural "Oi!" greeting is valid. Reject the observed user-message echo
    // ("oiOi...") rather than every assistant response that starts with oi.
    await expect(assistant).not.toHaveText(/^oioi/i);
    expectNoLargeRepeatedBlock(await assistant.innerText());

    await reloadConversation(page, conversation);
    await expect(userMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page)).toHaveCount(1);
    expectNoLargeRepeatedBlock(await assistantMessages(page).first().innerText());
  });

  test('3. duas mensagens consecutivas recebem pills próprios e não herdados', async ({ page }) => {
    await sendAndWait(page, 'Use uma ferramenta para listar os candidatos e responda em uma frase com a quantidade encontrada.');
    await sendAndWait(page, 'Sem consultar ferramentas, responda somente: SEGUNDO TURNO');

    await expect(userMessages(page)).toHaveCount(2);
    await expect(assistantMessages(page)).toHaveCount(2);
    const pillCount = await reasoningPills(page).count();
    expect(pillCount).toBeGreaterThan(0);
    expect(pillCount).toBeLessThanOrEqual(2);
    const turnIds = await reasoningPills(page).evaluateAll((nodes) =>
      nodes.map((node) => node.dataset.turnId).filter(Boolean),
    );
    expect(new Set(turnIds).size).toBe(turnIds.length);
    const assistantTurnIds = await assistantMessages(page).evaluateAll((nodes) =>
      nodes.map((node) => node.dataset.turnId).filter(Boolean),
    );
    expect(turnIds.every((turnId) => assistantTurnIds.includes(turnId))).toBeTruthy();
  });

  test('4. mensagens, respostas e pills persistem sem misturar conversas', async ({ page, request }) => {
    await sendAndWait(page, 'Use uma ferramenta para listar candidatos e depois responda somente: conversa A');
    const second = await createConversation(request, 'E2E conversa B');
    try {
      // The second conversation is created out-of-band by the API fixture;
      // refresh the browser-owned list before selecting it.
      await reloadConversation(page, conversation);
      await selectConversation(page, second);
      await sendAndWait(page, 'Responda somente: conversa B');
      await selectConversation(page, conversation);
      await expect(userMessages(page)).toContainText([
        'Use uma ferramenta para listar candidatos e depois responda somente: conversa A',
      ]);
      await expect(page.getByRole('log')).not.toContainText('Responda somente: conversa B');

      await reloadConversation(page, conversation);
      await expect(userMessages(page)).toHaveCount(1);
      await expect(assistantMessages(page)).toHaveCount(1);
      await expect(reasoningPills(page)).toHaveCount(1);
      await expect(page.getByRole('log')).not.toContainText('Responda somente: conversa B');
    } finally {
      await deleteConversation(request, second.id);
    }
  });

  test('5. Interromper durante pensamento encerra e marca o turno', async ({ page }) => {
    await sendMessage(page, 'Faça uma pesquisa longa usando ferramentas e explique cada etapa antes da resposta.');
    await expect(page.getByTestId('chat-stop')).toBeVisible({ timeout: liveAgentTimeout });
    await expect(reasoningPills(page).last()).toBeVisible({ timeout: liveAgentTimeout });
    await expect(reasoningPills(page).last()).toHaveAttribute('data-streaming', 'true');
    await page.getByTestId('chat-stop').click();
    await expect(page.getByTestId('chat-stop')).toBeHidden({ timeout: 30_000 });
    await expect(page.getByRole('log')).toContainText(/interromp|stopped|parado/i);
    await expect(reasoningPills(page).last()).toContainText(/Stopped/i);
    const visibleAssistantText = await assistantMessages(page).allTextContents();
    expect(visibleAssistantText.every((text) => text.trim().length > 0)).toBeTruthy();
  });

  test('6. Interromper durante streaming impede texto posterior', async ({ page }) => {
    await sendMessage(page, 'Escreva uma resposta longa, com pelo menos vinte parágrafos curtos.');
    const assistant = assistantMessages(page).last();
    await expect.poll(async () => (await assistant.innerText()).length, {
      timeout: liveAgentTimeout,
    }).toBeGreaterThan(60);
    await expect(assistant).toHaveAttribute('data-message-status', 'in_progress');
    await expect(reasoningPills(page)).toHaveCount(0);
    await page.getByTestId('chat-stop').click();
    const stoppedText = await assistant.innerText();
    await page.waitForTimeout(10_000);
    await expect(assistant).toHaveText(stoppedText);
    await reloadConversation(page, conversation);
    await expect(assistantMessages(page).last()).toHaveText(stoppedText);
  });

  test('7. interrupção e pill persistem após reload', async ({ page }) => {
    await sendMessage(page, 'Faça uma análise longa usando ferramentas; não conclua imediatamente.');
    await expect(page.getByTestId('chat-stop')).toBeVisible({ timeout: liveAgentTimeout });
    await expect(reasoningPills(page).last()).toBeVisible({ timeout: liveAgentTimeout });
    await expect(reasoningPills(page).last()).toHaveAttribute('data-streaming', 'true');
    await page.getByTestId('chat-stop').click();
    await expect(reasoningPills(page).last()).toContainText(/Stopped/i, { timeout: 30_000 });

    await reloadConversation(page, conversation);
    await expect(page.getByRole('log')).toContainText(/interromp|stopped|parado/i);
    await expect(reasoningPills(page)).toHaveCount(1);
    await expect(reasoningPills(page).first()).toContainText(/Stopped/i);
  });

  test('8. atividade aparece em tempo real sem payload privado', async ({ page }) => {
    await sendMessage(page, 'Use uma ferramenta para listar candidatos e depois resuma o resultado.');
    const pill = reasoningPills(page).last();
    await expect(pill).toBeVisible({ timeout: liveAgentTimeout });
    await pill.getByRole('button').first().click();
    await expect(pill.locator('[data-tool-name]').first()).toBeVisible({ timeout: liveAgentTimeout });
    await waitForAssistantCompletion(page, 0);
    const visibleActivity = await pill.innerText();
    expect(visibleActivity).not.toMatch(/api[_-]?key|authorization|bearer\s+|trajectory_id|conversation_id|workspace_id|parent_turn_id|checkpoint_id|\{\s*"|[a-z_][a-z0-9_]*\s*=\s*\S+/i);
    expect(visibleActivity).not.toMatch(/\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b/i);
  });

  test('9. três turnos preservam os pills produzidos e suas atividades após reload', async ({ page }) => {
    for (const prompt of [
      'Use uma ferramenta para listar candidatos agora e resuma o resultado em uma frase.',
      'Use novamente uma ferramenta para listar candidatos agora e responda em uma frase com a quantidade encontrada.',
      'Faça uma nova chamada de ferramenta para listar candidatos agora e resuma o resultado em uma frase.',
    ]) {
      await sendAndWait(page, prompt);
    }
    const pillCount = await reasoningPills(page).count();
    expect(pillCount).toBeGreaterThan(0);
    expect(pillCount).toBeLessThanOrEqual(3);
    const before = await reasoningPills(page).evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(new Set(before).size).toBe(before.length);
    const activityBefore = await expandedActivityByPill(page);
    expect(activityBefore.every((group) => group.length > 0)).toBeTruthy();

    await reloadConversation(page, conversation);
    await expect(reasoningPills(page)).toHaveCount(pillCount);
    const after = await reasoningPills(page).evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(after).toEqual(before);
    expect(await expandedActivityByPill(page)).toEqual(activityBefore);
  });

  test('10. checkpoint oferece até três opções, retoma o mesmo turno e persiste', async ({ page }) => {
    await sendMessage(page, 'Use a pergunta ao usuário exatamente uma vez: pergunte "Qual prioridade?" com as opções "Rapidez" e "Precisão". Depois da escolha, responda somente DECISÃO REGISTRADA, sem usar ferramentas nem fazer outra pergunta.');
    await expect(page.getByText('Decisão Pendente (HITL)')).toBeVisible({ timeout: liveAgentTimeout });
    const modal = page.getByTestId('agy-question-modal-overlay');
    const turnId = await reasoningPills(page).last().getAttribute('data-turn-id');
    if (!(await modal.isVisible())) {
      await page.getByText('Responder Pergunta').click();
    }
    await expect(modal).toBeVisible();
    const options = modal.getByRole('radio');
    expect(await options.count()).toBeGreaterThan(0);
    expect(await options.count()).toBeLessThanOrEqual(3);
    await options.first().check();
    const chosenLabel = await options.first().evaluate(
      (node) => node.closest('label')?.innerText || '',
    );
    const inputResponsePromise = page.waitForResponse((response) =>
      response.request().method() === 'POST' && /\/turns\/[^/]+\/input$/.test(new URL(response.url()).pathname),
    );
    await modal.getByRole('button', { name: 'Confirmar Decisão' }).click();
    await expect(modal).toBeHidden({ timeout: 10_000 });
    const inputResponse = await inputResponsePromise;
    expect(inputResponse.status()).toBe(200);
    expect(await inputResponse.json()).toMatchObject({ status: 'accepted', turn_id: turnId });
    await waitForAssistantCompletion(page, 0);
    await expect(modal).toBeHidden();
    await expect(reasoningPills(page).last()).toHaveAttribute('data-turn-id', turnId);

    await reloadConversation(page, conversation);
    await expect(modal).toBeHidden();
    await expect(reasoningPills(page).last()).toHaveAttribute('data-turn-id', turnId);
    await expect(reasoningPills(page).last()).toContainText(/Trabalhou|Stopped/i);
    const activityResponse = await page.request.get(
      `/api/workspace/${workspaceId}/activity?conversation_id=${conversation.id}&turn_id=${turnId}`,
    );
    expect(activityResponse.ok()).toBeTruthy();
    const projection = await activityResponse.json();
    expect(projection.turns[0]).toMatchObject({ id: turnId, outcome_status: 'completed' });
    expect(chosenLabel.trim()).not.toBe('');
  });

  test('11. análise profunda termina uma vez, não entra em loop e persiste', async ({ page }) => {
    const assistant = await sendAndWait(
      page,
      'Faça análise profunda de um candidato promissor nesta conversa e apresente o resultado final com citações.',
    );
    await expect(assistant).not.toHaveText(/^\s*$/);
    const pill = reasoningPills(page).last();
    await pill.getByRole('button').first().click();
    const toolLabels = await pill.locator('[data-tool-name="ler_documento"]').count();
    expect(toolLabels).toBeGreaterThan(0);
    expect(toolLabels, 'ler_documento entrou em loop').toBeLessThanOrEqual(8);
    await expect(pill.getByTestId('subagent-trajectory').first()).toBeVisible();

    const renderedAnswer = (await assistant.innerText()).trim();
    const turnId = await pill.getAttribute('data-turn-id');
    const persisted = await page.request.get(
      `/api/workspace/${workspaceId}/conversations/${conversation.id}/chat`,
    );
    expect(persisted.ok()).toBeTruthy();
    const history = await persisted.json();
    const persistedAssistant = [...history.messages].reverse().find((message) => message.role === 'assistant');
    expect(persistedAssistant?.content.trim()).not.toBe('');
    expect(persistedAssistant?.turn_id).toBe(turnId);
    // The API stores Markdown; compare the user's rendered answer across a
    // reload instead of comparing Markdown source with its plain-text DOM.
    await reloadConversation(page, conversation);
    await expect(assistantMessages(page)).toHaveCount(1);
    expect((await assistantMessages(page).first().innerText()).trim()).toBe(renderedAnswer);
    const reloadedPill = reasoningPills(page).last();
    await expect(reloadedPill).toHaveAttribute('data-turn-id', turnId);
    await expect(reloadedPill.getByTestId('subagent-trajectory').first()).toBeVisible();
  });

  test('12. relação pai/filho só aparece quando verificada', async ({ page }) => {
    await sendAndWait(page, 'Faça análise profunda de um candidato e mostre o progresso da trajetória filha.');
    const trajectories = page.getByTestId('subagent-trajectory');
    expect(await trajectories.count()).toBeGreaterThan(0);
    for (let index = 0; index < await trajectories.count(); index += 1) {
      await expect(trajectories.nth(index)).toHaveAttribute('data-attribution', 'verified');
      await expect(trajectories.nth(index)).not.toContainText(/undefined|null|sdk|trajectory[_-]?id/i);
    }
    await expect(page.getByRole('log')).not.toContainText(/parent_trajectory_id|parent_turn_id|sdk_conversation_id/i);
  });

  test('13. turno sem atividade não cria pill vazio ou herdado', async ({ page }) => {
    await sendAndWait(page, 'Responda somente SIM, sem usar ferramentas nem explicar o raciocínio.');
    await expect(userMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page)).toHaveCount(1);
    await expect(reasoningPills(page)).toHaveCount(0);
  });

  test('14. envio concorrente resulta em erro seguro e não quebra a conversa', async ({ page, browser }) => {
    const secondPage = await browser.newPage();
    try {
      await openConversation(secondPage, conversation);
      await sendMessage(page, 'Execute uma tarefa longa usando várias ferramentas.');
      await expect(page.getByTestId('chat-stop')).toBeVisible({ timeout: liveAgentTimeout });
      await sendMessage(secondPage, 'Esta mensagem é concorrente.');
      await expect(secondPage.getByRole('log')).toContainText(/Erro.*409|execução.*andamento|aguarde/i, {
        timeout: 60_000,
      });
      await expect(secondPage.getByTestId('active-chat-window')).toBeVisible();
      await page.getByTestId('chat-stop').click();
      await expect(page.getByTestId('chat-stop')).toBeHidden({ timeout: 30_000 });
      await sendAndWait(secondPage, 'Responda somente OK.');
      await expect(assistantMessages(secondPage).last()).toContainText(/OK/i);
    } finally {
      await secondPage.close();
    }
  });

  test('15. HITL multi-etapas continua no mesmo turno através de ferramenta e segunda pergunta', async ({ page }) => {
    await sendMessage(
      page,
      'No MESMO TURNO, siga exatamente esta sequência: (1) use a interface HITL para perguntar "Qual prioridade?" com as opções "Rapidez" e "Precisão"; (2) depois da minha escolha, chame listar_candidatos exatamente uma vez; (3) depois pergunte via HITL "Qual formato?" com as opções "Curto" e "Detalhado"; (4) depois da segunda escolha, responda somente FLUXO CONCLUÍDO. Não faça outras perguntas nem use outra ferramenta.',
    );
    const pill = reasoningPills(page).last();
    await expect(pill).toBeVisible({ timeout: liveAgentTimeout });
    const turnId = await pill.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();

    const first = await answerPendingHitl(page, 'Qual prioridade?', 0);
    expect(first).toMatchObject({ status: 'accepted', turn_id: turnId });
    const second = await answerPendingHitl(page, 'Qual formato?', 1);
    expect(second).toMatchObject({ status: 'accepted', turn_id: turnId });

    const assistant = await waitForAssistantCompletion(page, 0);
    await expect(assistant).toHaveText(/^\s*FLUXO CONCLUÍDO\s*$/i);
    await expect(reasoningPills(page).last()).toHaveAttribute('data-turn-id', turnId);

    const before = await getTurnProjection(page, conversation.id, turnId);
    expect(before.turns).toHaveLength(1);
    expect(before.turns[0]).toMatchObject({ id: turnId, outcome_status: 'completed' });
    expect(before.activity.filter((row) => row.event_type === 'checkpoint')).toHaveLength(2);
    const tools = before.activity.filter((row) => row.event_type === 'tool');
    expect(tools).toHaveLength(1);
    expect(tools[0]).toMatchObject({ status: 'completed', metadata: { tool_name: 'listar_candidatos' } });

    await reloadConversation(page, conversation);
    await expect(assistantMessages(page)).toHaveCount(1);
    await expect(assistantMessages(page).first()).toHaveText(/^\s*FLUXO CONCLUÍDO\s*$/i);
    await expect(reasoningPills(page).last()).toHaveAttribute('data-turn-id', turnId);
    expect(await getTurnProjection(page, conversation.id, turnId)).toEqual(before);
  });

  test('16. replay HITL idêntico reutiliza a resposta sem abrir um segundo checkpoint', async ({ page }) => {
    await sendMessage(
      page,
      'No mesmo turno: primeiro use HITL para perguntar exatamente "Qual prioridade?" com as opções "Rapidez" e "Precisão". Depois que eu responder, faça uma SEGUNDA chamada a ask_question com EXATAMENTE a mesma pergunta e as mesmas opções. A segunda chamada deve reutilizar a decisão já aceita, sem pedir nova entrada. Em seguida responda somente REPLAY OK.',
    );
    const pill = reasoningPills(page).last();
    await expect(pill).toBeVisible({ timeout: liveAgentTimeout });
    const turnId = await pill.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();

    const accepted = await answerPendingHitl(page, 'Qual prioridade?', 0);
    expect(accepted).toMatchObject({ status: 'accepted', turn_id: turnId });
    const assistant = await waitForAssistantCompletion(page, 0);
    await expect(assistant).toHaveText(/^\s*REPLAY OK\s*$/i);
    await expect(page.getByTestId('agy-question-modal-overlay')).toBeHidden();

    const projection = await getTurnProjection(page, conversation.id, turnId);
    expect(projection.turns[0]).toMatchObject({ id: turnId, outcome_status: 'completed' });
    expect(projection.activity.filter((row) => row.event_type === 'checkpoint')).toHaveLength(1);
    await reloadConversation(page, conversation);
    await expect(page.getByTestId('agy-question-modal-overlay')).toBeHidden();
    await expect(assistantMessages(page).first()).toHaveText(/^\s*REPLAY OK\s*$/i);
  });

  test('17. duas chamadas reais de listar_candidatos geram duas atividades canônicas distintas', async ({ page }) => {
    const assistant = await sendAndWait(
      page,
      'Chame a ferramenta listar_candidatos EXATAMENTE DUAS VEZES neste turno, em duas chamadas reais e separadas, mesmo que a segunda pareça redundante. Não use nenhuma outra ferramenta. Somente depois das duas respostas da ferramenta, responda somente DUAS CHAMADAS.',
    );
    await expect(assistant).toHaveAttribute('data-message-status', 'complete');
    const pill = reasoningPills(page).last();
    const turnId = await pill.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();

    const before = await getTurnProjection(page, conversation.id, turnId);
    const tools = before.activity.filter((row) => row.event_type === 'tool');
    expect(tools).toHaveLength(2);
    expect(tools.map((row) => row.metadata?.tool_name)).toEqual([
      'listar_candidatos',
      'listar_candidatos',
    ]);
    expect(tools.map((row) => row.status)).toEqual(['completed', 'completed']);
    expect(new Set(tools.map((row) => row.step_id)).size).toBe(2);
    expect(tools[0].sequence).toBeLessThan(tools[1].sequence);
    const serialized = JSON.stringify(before);
    expect(serialized).not.toMatch(/provider|call[_-]?id|api[_-]?key|authorization|bearer\s+|trajectory_id|workspace_id|\{\s*"arguments"/i);
    expect(before.activity.some((row) => row.metadata?.tool_name === 'ferramenta')).toBeFalsy();

    const visibleBefore = await expandedActivityByPill(page);
    expect(visibleBefore.flat().filter((text) => /listar_candidatos/i.test(text))).toHaveLength(2);
    await reloadConversation(page, conversation);
    expect(await getTurnProjection(page, conversation.id, turnId)).toEqual(before);
    expect(await expandedActivityByPill(page)).toEqual(visibleBefore);
  });

  test('18. conversa B executa enquanto conversa A mantém o mesmo stream aguardando HITL', async ({ page, request, browser }) => {
    const second = await createConversation(request, 'E2E concorrência conversa B');
    const secondPage = await browser.newPage();
    try {
      await openConversation(secondPage, second);
      await sendMessage(
        page,
        'Use HITL exatamente uma vez para perguntar "Manter A aberta?" com as opções "Sim" e "Não". Depois da resposta, responda somente A CONCLUÍDA.',
      );
      const modalA = page.getByTestId('agy-question-modal-overlay');
      await expect(modalA).toBeVisible({ timeout: liveAgentTimeout });
      await expect(modalA).toContainText('Manter A aberta?');
      const turnA = await reasoningPills(page).last().getAttribute('data-turn-id');
      expect(turnA).toBeTruthy();

      const assistantB = await sendAndWait(secondPage, 'Responda somente B LIVRE, sem ferramentas nem HITL.');
      await expect(assistantB).toHaveAttribute('data-message-status', 'complete');
      await expect(assistantB).not.toHaveText(/^\s*$/);
      await expect(assistantB).not.toContainText(/Manter A aberta\?|A CONCLUÍDA/i);
      await expect(secondPage.getByTestId('agy-question-modal-overlay')).toBeHidden();
      const turnB = await assistantB.getAttribute('data-turn-id');
      expect(turnB).toBeTruthy();
      expect(turnB).not.toBe(turnA);
      const projectionB = await getTurnProjection(secondPage, second.id, turnB);
      expect(projectionB.turns).toHaveLength(1);
      expect(projectionB.turns[0]).toMatchObject({ id: turnB, outcome_status: 'completed' });
      expect(projectionB.activity.filter((row) => row.event_type === 'checkpoint')).toHaveLength(0);
      expect(projectionB.activity.filter((row) => row.event_type === 'tool')).toHaveLength(0);
      await expect(modalA).toBeVisible();
      const projectionAWaiting = await getTurnProjection(page, conversation.id, turnA);
      expect(projectionAWaiting.turns[0]?.outcome_status).toMatch(/awaiting_input|waiting_for_input/);

      const accepted = await answerPendingHitl(page, 'Manter A aberta?', 0);
      expect(accepted).toMatchObject({ status: 'accepted', turn_id: turnA });
      const assistantA = await waitForAssistantCompletion(page, 0);
      await expect(assistantA).toHaveText(/^\s*A CONCLUÍDA\s*$/i);
      expect((await getTurnProjection(page, conversation.id, turnA)).turns[0]).toMatchObject({
        id: turnA,
        outcome_status: 'completed',
      });
      await reloadConversation(secondPage, second);
      await expect(assistantMessages(secondPage)).toHaveCount(1);
      await expect(assistantMessages(secondPage).first()).toHaveAttribute('data-turn-id', turnB);
      await expect(assistantMessages(secondPage).first()).not.toHaveText(/^\s*$/);
      await expect(secondPage.getByRole('log')).not.toContainText(/Manter A aberta\?|A CONCLUÍDA/i);
      expect(await getTurnProjection(secondPage, second.id, turnB)).toEqual(projectionB);
    } finally {
      await secondPage.close();
      await deleteConversation(request, second.id);
    }
  });

  test('19. timer congela após conclusão e novo turno funciona após reload', async ({ page }) => {
    await sendAndWait(page, 'Use listar_candidatos exatamente uma vez e depois responda somente PRIMEIRO OK.');
    const pill = reasoningPills(page).last();
    const turnId = await pill.getAttribute('data-turn-id');
    expect(turnId).toBeTruthy();
    const trigger = pill.getByRole('button').first();
    const statusLabel = trigger.locator('.reasoning-accordion__label');
    const frozenLabel = await statusLabel.innerText();
    expect(frozenLabel).toMatch(/Trabalhou por \d/);
    const before = await getTurnProjection(page, conversation.id, turnId);
    await page.waitForTimeout(3_000);
    await expect(statusLabel).toHaveText(frozenLabel);

    await reloadConversation(page, conversation);
    await expect(
      reasoningPills(page).last().getByRole('button').first().locator('.reasoning-accordion__label'),
    ).toHaveText(frozenLabel);
    expect(await getTurnProjection(page, conversation.id, turnId)).toEqual(before);

    const retry = await sendAndWait(page, 'Responda somente RETRY OK, sem ferramentas nem HITL.');
    await expect(retry).toHaveText(/^\s*RETRY OK\s*$/i);
    await expect(assistantMessages(page)).toHaveCount(2);
  });
});
