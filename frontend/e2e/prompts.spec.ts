import { expect, test } from '@playwright/test';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const API = 'http://127.0.0.1:8000';

test('send a prompt, let a waiting agent take it, and read its answer', async ({ page, request }) => {
  const project = mkdtempSync(join(tmpdir(), 'codewatch-prompts-'));
  writeFileSync(join(project, 'app.py'), 'value = 1\n');
  try {
    await request.post(`${API}/api/prompts/listening`, { data: { minutes: 10 } });
    const { runId } = await (await request.post(`${API}/api/watch`, { data: { path: project } })).json();
    const agent = { runId, agentName: 'Codex' };
    await page.goto('/');
    await page.getByRole('button', { name: /skip/i }).click({ timeout: 3000 }).catch(() => undefined);
    const panel = page.locator('#prompts');
    const box = panel.getByLabel('Prompt for your AI');
    await expect(panel.getByRole('status')).toContainText('No AI is listening yet');

    // Not picked up yet: it can still be cancelled.
    await box.fill('Wrong idea');
    await box.press('Enter');
    await expect(box).toHaveValue('');
    await expect(panel.getByText('Waiting for your AI')).toBeVisible();
    await panel.getByRole('button', { name: 'Cancel' }).click();
    await expect(panel.getByText('Cancelled', { exact: false })).toBeVisible();

    const wait = request.post(`${API}/api/agent/prompts/wait`, { data: { ...agent, seconds: 10 } });
    await expect(panel.getByRole('status')).toContainText('Codex is listening');
    await box.fill('Add a dark theme');
    await box.press('Shift+Enter');
    await box.pressSequentially('Keep it simple');
    await page.screenshot({ path: 'test-results/prompt-listening.png' });
    await panel.getByRole('button', { name: 'Send', exact: true }).click();
    expect((await (await wait).json()).ready).toBe(true);
    const { prompts } = await (await request.post(`${API}/api/agent/prompts/claim`, { data: agent })).json();
    expect(prompts.map((prompt: { text: string }) => prompt.text)).toEqual(['Add a dark theme\nKeep it simple']);
    await expect(panel.getByText('Your AI has it')).toBeVisible();
    await expect(panel.getByRole('status')).toContainText('Codex is working');

    await request.post(`${API}/api/agent/complete`, { data: { ...agent, message: 'Added a dark theme with a toggle in the header.' } });
    await expect(panel.locator('.prompt-reply')).toContainText('Added a dark theme');
    await panel.screenshot({ path: 'test-results/prompt-answered.png' });

    await page.reload();
    await expect(panel.locator('.prompt-reply')).toContainText('Added a dark theme');
    await panel.getByLabel('Keep listening for').selectOption('0');
    await expect(panel.getByRole('status')).toContainText('Listening is off');
    await page.setViewportSize({ width: 390, height: 800 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await panel.screenshot({ path: 'test-results/prompt-mobile.png' });
  } finally {
    await request.post(`${API}/api/prompts/listening`, { data: { minutes: 10 } });
    rmSync(project, { recursive: true, force: true });
  }
});
