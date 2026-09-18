import { expect, test } from '@playwright/test';
import { waitForRenderedAssistantCompletion } from '../support/railway-fixture.js';

test('terminal waiter ignores an enabled composer while assistant is still in progress', async ({ page }) => {
  await page.setContent(`
    <div
      data-testid="chat-message"
      data-message-role="assistant"
      data-message-status="in_progress"
      data-turn-id="turn-fixture"
    >Resposta parcial</div>
    <textarea data-testid="chat-composer-input"></textarea>
  `);

  let settled = false;
  const waiting = waitForRenderedAssistantCompletion(page).then((message) => {
    settled = true;
    return message;
  });

  await page.waitForTimeout(100);
  expect(settled).toBeFalsy();

  await page.locator('[data-testid="chat-message"]').evaluate((node) => {
    node.dataset.messageStatus = 'complete';
  });

  const message = await waiting;
  await expect(message).toHaveAttribute('data-message-status', 'complete');
  expect(settled).toBeTruthy();
});
