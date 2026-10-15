// Capture the real dashboard with a disposable example project; no real agent runs.
// Requires frontend dependencies, a built frontend, the backend venv, Chrome and FFmpeg.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const net = require('node:net');
const { spawn, execFile } = require('node:child_process');
const { promisify } = require('node:util');
const { chromium } = require('../frontend/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const exec = promisify(execFile);
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  await fs.mkdir(path.join(root, '.local'), { recursive: true });
  const scratch = await fs.mkdtemp(path.join(root, '.local', 'readme-capture-'));
  const project = path.join(scratch, 'Sample dashboard');
  await fs.mkdir(path.join(project, 'src'), { recursive: true });
  await fs.writeFile(path.join(project, 'src/data.ts'), 'export const title = "My dashboard";\n');
  await fs.writeFile(path.join(project, 'src/app.ts'), "import { title } from './data';\nexport const heading = title;\n");
  await fs.writeFile(path.join(project, 'README.md'), '# Example project for the CodeWatch walkthrough\n');
  const probe = net.createServer();
  await new Promise(resolve => probe.listen(0, '127.0.0.1', resolve));
  const port = probe.address().port;
  await new Promise(resolve => probe.close(resolve));
  const base = `http://127.0.0.1:${port}`;
  const python = path.join(root, process.platform === 'win32' ? 'backend/.venv/Scripts/python.exe' : 'backend/.venv/bin/python');
  const server = spawn(python, ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, CODEWATCH_ALLOWED_ORIGINS: base },
  });
  let serverOutput = '';
  server.stdout.on('data', chunk => { serverOutput += chunk; });
  server.stderr.on('data', chunk => { serverOutput += chunk; });
  let browser;
  try {
    let ready = false;
    for (let attempt = 0; attempt < 80; attempt++) {
      if (server.exitCode !== null) throw new Error(`Capture backend exited: ${serverOutput}`);
      try { if ((await fetch(base + '/health')).ok) { ready = true; break; } } catch {}
      await delay(250);
    }
    assert.ok(ready, 'Capture backend did not start');
    const post = async (route, data) => {
      const response = await fetch(base + route, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
      assert.ok(response.ok, `${route}: ${await response.clone().text()}`);
      return response.json();
    };
    await post('/api/watch', { path: project, agentName: 'Walkthrough example' });
    const { session } = await (await fetch(base + '/api/session')).json();
    const runId = session.runId;
    browser = await chromium.launch({ channel: 'chrome', headless: true });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1100 }, deviceScaleFactor: 1 });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base);
    await page.getByTestId('activity-flow').waitFor();
    await page.evaluate(() => document.fonts.ready);
    const media = path.join(root, 'docs/media');
    await fs.mkdir(media, { recursive: true });
    const encode = async (name, count) => {
      const input = path.join(scratch, `${name}-%02d.png`);
      const output = path.join(media, name + '.gif');
      await exec('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', '-framerate', '1/2', '-i', input,
        '-vf', 'split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5',
        '-loop', '0', output], { windowsHide: true });
      console.log(`${name}.gif: ${count} real UI frames, ${(await fs.stat(output)).size} bytes`);
    };
    const capture = async (name, index, locator) => {
      await locator.evaluate(element => element.scrollIntoView({ block: 'start' }));
      await delay(400);
      const box = await locator.boundingBox();
      assert.ok(box && box.width > 100);
      // Same viewport dimensions for every frame; dynamic panels stay unclipped.
      await page.screenshot({ path: path.join(scratch, `${name}-${String(index).padStart(2, '0')}.png`), animations: 'disabled' });
    };
    const report = (stage, message, paths = ['src/app.ts']) => post('/api/agent/progress', { runId, agentName: 'Walkthrough example', stage, message, paths });
    const flow = page.getByTestId('activity-flow');
    await report('PLANNING', 'Plan a clearer heading for the dashboard.');
    await page.getByTestId('flow-current-report').filter({ hasText: 'Plan a clearer heading' }).waitFor();
    await capture('work-flow', 0, flow);
    await report('IMPLEMENTING', 'Connect the page heading to the shared data file.', ['src/app.ts', 'src/data.ts']);
    await fs.writeFile(path.join(project, 'src/data.ts'), 'export const title = "Welcome to your dashboard";\n');
    await page.locator('.file-row').filter({ hasText: 'data.ts' }).waitFor();
    await page.getByTestId('flow-current-report').filter({ hasText: 'Connect the page heading' }).waitFor();
    await capture('work-flow', 1, flow);
    await report('VALIDATING', 'Check the heading and its file connection.');
    await page.getByTestId('flow-current-report').filter({ hasText: 'Check the heading' }).waitFor();
    await capture('work-flow', 2, flow);
    await post('/api/agent/complete', { runId, agentName: 'Walkthrough example', message: 'Example finished: the dashboard heading is connected.' });
    await page.getByTestId('completion-notice').waitFor();
    await capture('work-flow', 3, flow);
    await page.locator('.flow-step').filter({ hasText: 'Connect the page heading' }).click();
    await page.getByTestId('flow-step-details').waitFor();
    await capture('work-flow', 4, flow);
    await encode('work-flow', 5);

    const map = page.locator('#architecture');
    await capture('file-connections', 0, map);
    await page.getByLabel('Search architecture').fill('app.ts');
    await capture('file-connections', 1, map);
    await page.getByRole('button', { name: 'Open connections for src/app.ts', exact: true }).click();
    await page.getByTestId('map-file-details').waitFor();
    await capture('file-connections', 2, map);
    await page.getByRole('button', { name: 'Show connection diagram', exact: true }).click();
    await page.getByTestId('file-connections-diagram').waitFor();
    await page.locator('.react-flow__edge').waitFor();
    await capture('file-connections', 3, map);
    await encode('file-connections', 4);

    await page.getByRole('button', { name: /Connect your AI/ }).click();
    // Only capture the explanation panel, not generated machine-specific commands.
    const explanation = page.locator('.integration-explanation');
    const mode = page.getByLabel('Reporting mode', { exact: true });
    await mode.selectOption('light');
    await delay(400);
    const modeFrame = async index => {
      await explanation.screenshot({ path: path.join(scratch, `reporting-modes-${String(index).padStart(2, '0')}.png`), animations: 'disabled' });
    };
    await modeFrame(0);
    await mode.selectOption('detailed');
    await page.getByRole('status').filter({ hasText: 'Saved.' }).waitFor();
    await modeFrame(1);
    await mode.selectOption('light');
    await page.getByRole('status').filter({ hasText: 'Saved.' }).waitFor();
    await modeFrame(2);
    // Normalize different explanation heights before the palette/encoding pass.
    const modeSizes = await Promise.all([0, 1, 2].map(async index => {
      const png = await fs.readFile(path.join(scratch, `reporting-modes-${String(index).padStart(2, '0')}.png`));
      return { width: png.readUInt32BE(16), height: png.readUInt32BE(20) };
    }));
    const modeWidth = Math.max(...modeSizes.map(size => size.width));
    const modeHeight = Math.max(...modeSizes.map(size => size.height));
    await exec('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', '-framerate', '1/2',
      '-i', path.join(scratch, 'reporting-modes-%02d.png'),
      '-vf', `pad=${modeWidth}:${modeHeight}:0:0:color=0x111914,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer:bayer_scale=5`,
      '-loop', '0', path.join(media, 'reporting-modes.gif')], { windowsHide: true });
    assert.deepEqual(errors, [], 'Dashboard browser errors');
    await post('/api/watch/stop', { runId });
    console.log(JSON.stringify({ ok: true, scratch, captured: ['work-flow.gif', 'file-connections.gif', 'reporting-modes.gif'] }));
  } finally {
    if (browser) await browser.close();
    // Own source server only; it has no helper processes. Keep scratch frames for review.
    if (server.exitCode === null) {
      server.kill();
      await new Promise(resolve => server.once('exit', resolve));
    }
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
