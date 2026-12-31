import { expect, test } from '@playwright/test';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';

const API = 'http://127.0.0.1:8000';

test('find an earlier session, read it, watch its project again, and delete it', async ({ page, request }) => {
  const [first, second] = [1, 2].map(() => mkdtempSync(join(tmpdir(), 'codewatch-history-')));
  writeFileSync(join(first, 'cart.py'), 'value = 1\n');
  writeFileSync(join(second, 'app.py'), 'value = 1\n');
  try {
    await request.post(`${API}/api/history/clear`, { data: {} });
    const { runId } = await (await request.post(`${API}/api/watch`, { data: { path: first } })).json();
    const agent = { runId, agentName: 'Codex' };
    await request.post(`${API}/api/prompts`, { data: { runId, text: 'Add a cart' } });
    await request.post(`${API}/api/agent/prompts/claim`, { data: agent });
    await request.post(`${API}/api/agent/progress`, { data: { ...agent, stage: 'IMPLEMENTING', message: 'Writing the cart', paths: ['cart.py'] } });
    await request.post(`${API}/api/agent/test`, { data: { ...agent, name: 'cart total', status: 'passed' } });
    await request.post(`${API}/api/agent/complete`, { data: { ...agent, message: 'The cart works.' } });
    await request.post(`${API}/api/prompts`, { data: { runId, text: 'Then add coupons' } });
    await request.post(`${API}/api/watch`, { data: { path: second } });

    await page.goto('/');
    await page.getByRole('button', { name: /skip/i }).click({ timeout: 3000 }).catch(() => undefined);
    const panel = page.locator('#history');
    await expect(panel).toContainText('1 session saved on this computer');
    await panel.getByRole('button', { name: /Earlier sessions/ }).click();
    const row = panel.getByRole('button', { name: new RegExp(`^${basename(first)}`) });
    await expect(row).toContainText('2 prompts · 1/1 tests passed');
    await panel.screenshot({ path: 'test-results/history-list.png' });
    await row.click();

    const banner = page.getByRole('region', { name: 'Saved session' });
    await expect(banner).toContainText('Nothing here is live');
    await expect(page.locator('#prompts .prompt-reply')).toContainText('The cart works.');
    await expect(page.locator('#prompts')).toContainText('Never picked up');
    await expect(page.getByLabel('Prompt for your AI')).toHaveCount(0);
    await expect(page.locator('#tests')).toContainText('cart total');
    await expect(page.locator('#architecture')).toContainText(basename(first));
    await page.screenshot({ path: 'test-results/history-open.png' });
    // Live changes keep arriving behind it and must not leak into the saved session.
    writeFileSync(join(second, 'later.py'), 'value = 2\n');
    await page.waitForTimeout(1500);
    await expect(page.locator('#files')).not.toContainText('later.py');
    await banner.getByRole('button', { name: 'Back to live' }).click();
    await expect(page.locator('#files')).toContainText('later.py');

    await panel.getByRole('button', { name: /Earlier sessions/ }).click();
    await panel.getByRole('button', { name: new RegExp(`^${basename(first)}`) }).click();
    await banner.getByRole('button', { name: 'Watch this project again' }).click();
    await expect(page.locator('#project-path')).toHaveValue(new RegExp(basename(first)));
    await expect(page.getByText('Watching project')).toBeVisible();

    await panel.getByRole('button', { name: /Earlier sessions/ }).click();
    await expect(panel.locator('.history-list li')).toHaveCount(2);
    await page.setViewportSize({ width: 390, height: 800 });
    await panel.getByRole('button', { name: new RegExp(`^Delete ${basename(first)}`) }).click();
    await panel.screenshot({ path: 'test-results/history-mobile.png' });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await panel.getByRole('button', { name: 'Delete', exact: true }).click();
    await expect(panel.locator('.history-list li')).toHaveCount(1);
    await panel.getByLabel('Save sessions on this computer').uncheck();
    await expect.poll(async () => (await (await request.get(`${API}/api/history`)).json()).saving).toBe(false);
  } finally {
    await request.post(`${API}/api/history/saving`, { data: { saving: true } });
    for (const folder of [first, second]) rmSync(folder, { recursive: true, force: true });
  }
});
