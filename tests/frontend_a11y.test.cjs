const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');
const axe = require('axe-core');

const ROOT = path.join(__dirname, '..');

function loadDashboardDom() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
  const css = fs.readFileSync(path.join(ROOT, 'styles.css'), 'utf8');
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1:5173/',
    pretendToBeVisual: true
  });
  const { window } = dom;
  const { document } = window;

  // Inject CSS for computed-style / axe checks
  const styleEl = document.createElement('style');
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  window.matchMedia = () => ({
    matches: false,
    addEventListener: () => {}
  });
  window.scrollTo = () => {};
  window.fetch = () => Promise.resolve({ ok: false });

  // Polyfill dialog.showModal / close in jsdom
  window.HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute('open', '');
  };
  window.HTMLDialogElement.prototype.close = function () {
    this.removeAttribute('open');
    this.dispatchEvent(new window.Event('close'));
  };

  const catalog = require('../frontend/catalog.js');
  const parser = require('../frontend/parser.js');
  const a11y = require('../frontend/a11y.js');
  const render = require('../frontend/render.js');
  const bridgeClient = require('../frontend/bridge-client.js');
  const app = require('../app.js');

  window.RoyaleVoiceModules = { catalog, parser, a11y, render, bridgeClient };
  const api = app.bootDashboard(document, window);
  return { dom, window, document, api };
}

test('dashboard passes automated axe-core WCAG 2.2 AA audit with zero violations', async () => {
  const { window, document } = loadDashboardDom();
  const results = await axe.run(document.documentElement, {
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'] },
    rules: {
      // jsdom does not render layout/fonts for pixel color-contrast computation
      'color-contrast': { enabled: false }
    }
  });
  assert.equal(
    results.violations.length,
    0,
    `Accessibility violations found: ${JSON.stringify(results.violations.map(v => v.id))}`
  );
  window.close();
});

test('interactive dashboard executes commands, emergency stop, a11y settings, and dialog focus', async () => {
  const { window, document, api } = loadDashboardDom();

  // 1. Accessibility settings update document dataset & ARIA state
  document.getElementById('contrast-toggle').click();
  assert.equal(document.documentElement.dataset.contrast, 'high');
  assert.equal(document.getElementById('contrast-toggle').getAttribute('aria-pressed'), 'true');

  document.getElementById('motion-toggle').click();
  assert.equal(document.documentElement.dataset.motion, 'off');

  const textSelect = document.getElementById('text-size-select');
  textSelect.value = 'large';
  textSelect.dispatchEvent(new window.Event('change'));
  assert.equal(document.documentElement.dataset.textSize, 'large');

  // 2. Dialog focus management & restoration
  const shortcutBtn = document.getElementById('settings-shortcut');
  shortcutBtn.focus();
  shortcutBtn.click();
  const dialog = document.getElementById('settings-dialog');
  assert.ok(dialog.hasAttribute('open'));
  assert.notEqual(document.activeElement, shortcutBtn);
  dialog.querySelector('.close-button').click();
  assert.ok(!dialog.hasAttribute('open'));
  assert.equal(document.activeElement, shortcutBtn);

  // 3. Submit ordered commands in local simulator
  await api.submitCommands([
    { card: 'Valkyrie', location: 'middle', action: 'deploy' },
    { card: 'Fireball', location: 'right bridge', action: 'deploy' }
  ]);
  let st = api.getState();
  assert.equal(st.elixir, 2);
  assert.equal(st.count, 2);
  assert.equal(document.getElementById('deployments').children.length, 2);

  // 4. Emergency stop blocks further commands until resumed
  document.getElementById('emergency-stop').click();
  assert.equal(api.getState().emergencyStopped, true);
  await assert.rejects(() => api.submitCommands([{ card: 'Knight', location: 'middle', action: 'deploy' }]));
  document.getElementById('emergency-stop').click();
  assert.equal(api.getState().emergencyStopped, false);

  // 5. Bridge vision + action_result events update UI cleanly without XSS
  api.updateVision({
    elixir: 8,
    hand: ['Giant', 'Knight', 'Mini P.E.K.K.A.', 'Fireball'],
    valid: true,
    screen_type: 'battle',
    source: 'reference',
    card_details: [{ slot: 1, card: 'Giant', confidence: 0.96, grayed_out: false }]
  });
  assert.equal(api.getState().elixir, 8);
  assert.equal(document.querySelector('.card-conf').textContent, '96%');

  api.ingestAction({
    card: 'Knight',
    location: 'middle',
    status: 'success',
    message: 'Executed by M3 (simulator)',
    latency_ms: 0.25
  });
  assert.equal(api.getState().count, 3);

  window.close();
});

test('bridge parser validates all supported protocol events cleanly', () => {
  const { validateIncomingBridgeMessage, SUPPORTED_BRIDGE_EVENTS } = require('../frontend/parser.js');
  for (const type of SUPPORTED_BRIDGE_EVENTS) {
    assert.equal(validateIncomingBridgeMessage(JSON.stringify({ type })).type, type);
  }
  assert.throws(() => validateIncomingBridgeMessage(JSON.stringify({ type: 'unknown_evt' })));
});
