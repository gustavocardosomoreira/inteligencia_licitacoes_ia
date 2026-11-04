import { test, expect } from '@playwright/test';

const initial = {
  schema_version: 1, modo_operacao: 'pesquisa_precos', titulo_workspace: 'Notebooks',
  objeto: 'Notebooks para a equipe', fontes: [], termos_busca: ['notebook corporativo'],
  itens: [{ item_key: 'notebook', numero: 1, descricao: 'Notebook corporativo',
    unidade: 'UN', quantidade: null, source_refs: [], incluir_na_pesquisa: true,
    confirmacao_excepcional: false, base_oficial: null }],
  lacunas: [], intencao_inicial: null,
};

for (const width of [320, 1440]) {
  test(`edited object can be reinterpreted after a blocked confirmation at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    // All API traffic is intercepted; no user Workspace, LLM or PNCP is touched.
    await page.route('**/api/**', route => route.fulfill({ json: [] }));
    await page.route('**/api/entry-preparations', route => route.fulfill({ status: 201,
      json: { preparation_id: 'issue-180', version: 1, token: 'fixture-only-token' } }));
    const turns = [];
    let rejectedSave = false;
    await page.route('**/api/entry-preparations/issue-180/proposal', route => {
      rejectedSave = true;
      return route.fulfill({ status: 422, json: { detail: {
        code: 'stale_search_terms', message: 'Revise os termos após alterar o objeto.',
      } } });
    });
    await page.route('**/api/entry-preparations/issue-180/turns', route => {
      const input = route.request().postDataJSON();
      turns.push(input);
      const version = turns.length + 1;
      const proposal = turns.length === 1 ? initial : {
        ...input.proposal, termos_busca: ['notebook 32 GB'],
      };
      return route.fulfill({ contentType: 'text/event-stream', body:
        `event: proposal\ndata: ${JSON.stringify({ version, proposal: { ...proposal, version } })}\n\n`
        + `event: terminal\ndata: ${JSON.stringify({ status: 'completed', version })}\n\n`,
      });
    });
    await page.goto('/');
    await page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).fill('Notebooks');
    await page.getByRole('radio', { name: 'Pesquisa de Preços' }).click();
    await page.getByRole('button', { name: 'Criar Workspace' }).click();
    await expect(page.getByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeVisible();
    await page.getByRole('button', { name: 'Editar', exact: true }).click();
    const editedObject = 'Notebooks com 32 GB de memória para a equipe';
    await page.getByRole('textbox', { name: 'Objeto', exact: true }).fill(editedObject);
    await page.getByRole('button', { name: 'Concluir edição' }).click();
    await page.getByRole('button', { name: 'Confirmar pesquisa ampla' }).click();
    await expect(page.locator('.home-inline-error')).toContainText('Revise os termos');
    expect(rejectedSave).toBe(true);
    const instruction = page.getByRole('textbox', { name: 'Pedir um ajuste à preparação (opcional)' });
    if (width === 1440) {
      await instruction.fill('Atualize os termos conforme minha edição');
      await page.getByRole('button', { name: 'Pedir ajuste', exact: true }).click();
    } else {
      await expect(instruction).toHaveValue('');
      await page.getByRole('button', { name: 'Reinterpretar alterações' }).click();
    }
    await expect(page.getByRole('button', { name: 'Reinterpretar alterações' })).toHaveCount(0);
    await expect(page.getByText(editedObject, { exact: true })).toBeVisible();
    await expect(page.locator('.home-inline-error')).toHaveCount(0);
    expect(turns).toHaveLength(2);
    expect(turns[1].expected_version).toBe(2);
    expect(turns[1].proposal.objeto).toBe(editedObject);
    expect(turns[1].proposal.version).toBeUndefined();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
