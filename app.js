const FALLBACK_CATALOG = {
  cards: {
    Knight: { cost: 3, aliases: ['knight', 'night'], color: '#b2c5d7', glyph: 'K' },
    Archers: { cost: 3, aliases: ['archers', 'archer'], color: '#dca9df', glyph: 'A' },
    Giant: { cost: 5, aliases: ['giant', 'gaint'], color: '#e8a060', glyph: 'G' },
    Fireball: { cost: 4, aliases: ['fireball', 'fire ball'], color: '#ffb455', glyph: 'F' },
    Valkyrie: { cost: 4, aliases: ['valkyrie', 'valk', 'valkery', 'valkary'], color: '#f0a66a', glyph: 'V' },
    'Mini P.E.K.K.A.': { cost: 4, aliases: ['mini pekka', 'mini pecka', 'mini p e k k a', 'mini p.e.k.k.a', 'mini p.e.k.k.a.', 'minipekka'], color: '#729ed9', glyph: 'P' },
    Musketeer: { cost: 4, aliases: ['musketeer', 'musket'], color: '#b88bd9', glyph: 'MU' },
    Arrows: { cost: 3, aliases: ['arrows', 'arrow'], color: '#d1b58b', glyph: 'AR' },
    Minions: { cost: 3, aliases: ['minions', 'minion'], color: '#658bd8', glyph: 'M' }
  },
  locations: {
    'left bridge': { svg: [100, 235], aliases: ['left bridge', 'bridge left'] },
    'right bridge': { svg: [340, 235], aliases: ['right bridge', 'bridge right'] },
    middle: { svg: [220, 295], aliases: ['middle', 'center', 'centre', 'mid'] },
    left: { svg: [100, 295], aliases: ['left', 'left lane', 'left side'] },
    right: { svg: [340, 295], aliases: ['right', 'right lane', 'right side'] },
    back: { svg: [220, 365], aliases: ['back', 'behind', 'back middle', 'back center'] },
    'back left': { svg: [100, 365], aliases: ['back left', 'backside left', 'lower left'] },
    'back right': { svg: [340, 365], aliases: ['back right', 'backside right', 'lower right'] }
  }
};

let SHARED_CATALOG = FALLBACK_CATALOG;
if (typeof require === 'function' && typeof module !== 'undefined') {
  try {
    SHARED_CATALOG = require('./shared/catalog.json');
  } catch {
    SHARED_CATALOG = FALLBACK_CATALOG;
  }
}

const CARD_CATALOG = SHARED_CATALOG.cards;
const LOCATIONS = Object.fromEntries(
  Object.entries(SHARED_CATALOG.locations).map(([name, spec]) => [name, spec.svg])
);
const LOCATION_ALIAS_MAP = {};
for (const [locName, spec] of Object.entries(SHARED_CATALOG.locations)) {
  LOCATION_ALIAS_MAP[locName.toLowerCase()] = locName;
  for (const alias of spec.aliases || []) {
    LOCATION_ALIAS_MAP[alias.toLowerCase()] = locName;
  }
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function parseDemoCommand(text) {
  if (typeof text !== 'string' || !text.trim()) throw new Error('Type a command first.');
  if (/\b(don['’]?t|do not|cancel|abort|stop|not|never)\b/i.test(text)) {
    throw new Error('Negative or cancel command rejected. No action taken.');
  }
  if (/\b(or|maybe|either)\b/i.test(text)) {
    throw new Error('Ambiguous command rejected. Choose one card and one location.');
  }

  const normalizedText = text
    .toLowerCase()
    .replace(/[.!?]+$/g, '')
    .replace(/\b(center|centre|mid)\b/g, 'middle')
    .replace(/\bbehind\b/g, 'back');

  const parts = normalizedText
    .split(/\s*(?:,?\s*\band\s+then\b|\bfollowed\s+by\b|,?\s*\bthen\b|\band\b|,|;)\s*/)
    .filter(Boolean);

  if (!parts.length) throw new Error('Type a command first.');

  return parts.map(part => {
    const cleanPart = part.replace(/[^\w\s]/g, ' ').replace(/\s+/g, ' ').trim();
    const matchedCards = Object.entries(CARD_CATALOG).filter(([name, card]) => {
      const names = [name.toLowerCase(), ...(card.aliases || [])].map(a =>
        a.replace(/[^\w\s]/g, ' ').replace(/\s+/g, ' ').trim()
      );
      return names.some(alias => new RegExp(`(^|\\s)${escapeRegExp(alias)}(\\s|$)`).test(cleanPart));
    });
    if (matchedCards.length !== 1) {
      throw new Error('Use one supported card per command (e.g. Knight, Valkyrie, Fireball, Archers).');
    }

    if (/\bleft\b/.test(cleanPart) && /\bright\b/.test(cleanPart)) {
      throw new Error('Conflicting left and right locations rejected.');
    }

    const rawLocs = Object.keys(LOCATION_ALIAS_MAP).filter(alias =>
      new RegExp(`(^|\\s)${escapeRegExp(alias)}(\\s|$)`).test(cleanPart)
    );
    const canonicalLocs = [...new Set(
      rawLocs
        .filter(alias => !rawLocs.some(other => other !== alias && other.includes(alias)))
        .map(alias => LOCATION_ALIAS_MAP[alias])
    )];

    if (canonicalLocs.length !== 1) {
      throw new Error('Choose one arena location: middle, left, right, back, back left, back right, left bridge, or right bridge.');
    }
    return { card: matchedCards[0][0], location: canonicalLocs[0], action: 'deploy' };
  });
}

function validateCommands(commands) {
  if (!Array.isArray(commands) || !commands.length || commands.length > 20) {
    throw new Error('Expected 1–20 ordered command objects.');
  }
  return commands.map(command => {
    if (!command || command.action !== 'deploy' || !CARD_CATALOG[command.card] || !LOCATIONS[command.location]) {
      throw new Error('Unsupported command. Check card, location, and action fields.');
    }
    return { card: command.card, location: command.location, action: 'deploy' };
  });
}

if (typeof module !== 'undefined') {
  module.exports = { parseDemoCommand, validateCommands, CARD_CATALOG, LOCATIONS };
}

if (typeof document !== 'undefined') {
  const $ = selector => document.querySelector(selector);
  const state = {
    elixir: 10,
    hand: ['Valkyrie', 'Fireball', 'Knight', 'Archers'],
    cardDetails: [],
    actions: [],
    queue: [],
    count: 0,
    socket: null,
    listening: false,
    running: false,
    emergencyStopped: false,
    generation: 0,
    manualDisconnect: false,
    reconnectAttempts: 0,
    reconnectTimer: null,
    perceptionMode: 'demo',
    executionMode: 'simulator',
    screenValid: true
  };

  let toastTimer;
  const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)');
  let decorativeMotion = true;
  let highContrast = false;
  let textSize = 'default';

  try {
    decorativeMotion = localStorage.getItem('royalevoice-motion') !== 'off';
    highContrast = localStorage.getItem('royalevoice-contrast') === 'high';
    textSize = localStorage.getItem('royalevoice-text-size') || 'default';
  } catch { /* Storage may be disabled. */ }

  const motionEnabled = () => decorativeMotion && !motionPreference.matches;

  function syncAccessibility() {
    const enabled = motionEnabled();
    document.documentElement.dataset.motion = enabled ? 'on' : 'off';
    document.documentElement.dataset.contrast = highContrast ? 'high' : 'standard';
    document.documentElement.dataset.textSize = textSize;

    $('#motion-toggle').textContent = enabled ? 'Motion on' : 'Motion off';
    $('#motion-toggle').setAttribute('aria-pressed', String(enabled));
    $('#motion-toggle').disabled = motionPreference.matches;

    $('#contrast-toggle').textContent = highContrast ? 'Contrast: High' : 'Contrast: Std';
    $('#contrast-toggle').setAttribute('aria-pressed', String(highContrast));
    $('#text-size-select').value = textSize;

    if (!enabled && typeof document.getAnimations === 'function') {
      document.getAnimations().forEach(animation => animation.cancel());
    }
  }

  $('#motion-toggle').onclick = () => {
    decorativeMotion = !decorativeMotion;
    try { localStorage.setItem('royalevoice-motion', decorativeMotion ? 'on' : 'off'); } catch { /* Ignore */ }
    syncAccessibility();
  };
  $('#contrast-toggle').onclick = () => {
    highContrast = !highContrast;
    try { localStorage.setItem('royalevoice-contrast', highContrast ? 'high' : 'standard'); } catch { /* Ignore */ }
    syncAccessibility();
  };
  $('#text-size-select').onchange = event => {
    textSize = event.target.value;
    try { localStorage.setItem('royalevoice-text-size', textSize); } catch { /* Ignore */ }
    syncAccessibility();
  };
  motionPreference.addEventListener('change', syncAccessibility);
  syncAccessibility();

  function notify(message, isError = false) {
    const toast = $('#toast');
    toast.textContent = message;
    toast.classList.toggle('error', Boolean(isError));
    toast.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('visible'), 4500);
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function createSvgPortrait(card) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 58 70');
    svg.setAttribute('aria-hidden', 'true');

    const spec = CARD_CATALOG[card];
    const color = spec ? spec.color : '#8391a1';
    const glyph = spec ? spec.glyph : '?';

    const bg = document.createElementNS(ns, 'circle');
    bg.setAttribute('cx', '29');
    bg.setAttribute('cy', '34');
    bg.setAttribute('r', '22');
    bg.setAttribute('fill', color);
    bg.setAttribute('opacity', '0.28');

    const ring = document.createElementNS(ns, 'circle');
    ring.setAttribute('cx', '29');
    ring.setAttribute('cy', '34');
    ring.setAttribute('r', '18');
    ring.setAttribute('fill', 'none');
    ring.setAttribute('stroke', color);
    ring.setAttribute('stroke-width', '2.5');

    const label = document.createElementNS(ns, 'text');
    label.setAttribute('x', '29');
    label.setAttribute('y', '40');
    label.setAttribute('text-anchor', 'middle');
    label.setAttribute('fill', '#f4f8fc');
    label.setAttribute('font-size', glyph.length > 1 ? '14' : '18');
    label.setAttribute('font-weight', '700');
    label.setAttribute('font-family', 'sans-serif');
    label.textContent = glyph;

    svg.append(bg, ring, label);
    return svg;
  }

  function renderHand() {
    $('#hand').replaceChildren();
    state.hand.forEach((name, idx) => {
      const card = CARD_CATALOG[name];
      const detail = state.cardDetails[idx];
      const grayed = (card && card.cost > state.elixir) || Boolean(detail && detail.grayed_out);
      const node = element('button', `card${grayed ? ' unavailable' : ''}`);
      node.type = 'button';
      const confPct = detail && Number.isFinite(detail.confidence) ? Math.round(detail.confidence * 100) : null;
      node.setAttribute(
        'aria-label',
        `Select ${name}${card ? `, ${card.cost} elixir` : ''}${confPct !== null ? `, confidence ${confPct}%` : ''}${grayed ? ', unavailable' : ''}`
      );
      node.dataset.card = name;
      node.onclick = () => {
        if (name === 'Unknown') return;
        $('#command').value = `Drop ${name} in the middle`;
        $('#command').dispatchEvent(new Event('input'));
        $('#command').focus();
      };

      const art = element('div', 'card-art');
      art.append(createSvgPortrait(name));
      if (card) art.append(element('span', 'card-cost', String(card.cost)));
      if (confPct !== null && name !== 'Unknown') {
        art.append(element('span', 'card-conf', `${confPct}%`));
      }

      const statusText = name === 'Unknown'
        ? 'Unrecognized'
        : grayed
          ? 'Low elixir / grayed'
          : 'Ready';

      node.append(art, element('span', 'card-name', name), element('span', 'card-status-tag', statusText));
      $('#hand').append(node);
    });

    $('#elixir-value').textContent = String(state.elixir);
    const bar = $('#elixir-bar');
    bar.setAttribute('aria-valuenow', String(state.elixir));
    bar.replaceChildren(
      ...Array.from({ length: 10 }, (_, i) => element('span', `elixir-segment${i < state.elixir ? ' filled' : ''}`))
    );
  }

  function renderQueue() {
    $('#queue-count').textContent = String(
      state.queue.filter(item => item.status === 'queued' || item.status === 'deploying').length
    );
    const queue = $('#queue');
    queue.replaceChildren();
    if (!state.queue.length) {
      const empty = element('div', 'empty-queue');
      empty.append(element('span', '', '≋'), element('p', '', 'Ready when you are.'), element('small', '', 'Your next commands will appear here.'));
      queue.append(empty);
      return;
    }
    state.queue.forEach((item, i) => {
      const row = element('div', `queue-item ${item.status}`);
      const info = element('div');
      info.append(element('strong', '', `${item.card} · ${item.location}`), element('small', '', item.status));
      row.append(element('span', 'queue-number', String(i + 1).padStart(2, '0')), info);
      queue.append(row);
    });
  }

  function activityRow(action) {
    const row = element('div', 'activity-row');
    const info = element('div');
    info.append(element('strong', '', `${action.card} · ${action.location}`), element('small', '', action.message));
    const time = element('time', '', new Date(action.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    const sourceLabel = action.source === 'simulator' ? 'Simulator' : (action.mode === 'authorized_adb' ? 'Authorized Device' : 'M3 Simulator');
    row.append(
      element('span', `activity-check${action.status === 'success' ? '' : ' failed'}`, action.status === 'success' ? '✓ OK' : '! ERR'),
      info,
      element('span', 'activity-state', sourceLabel),
      time
    );
    return row;
  }

  function renderActivity() {
    for (const [selector, actions] of [['#activity', state.actions.slice(0, 4)], ['#full-history', state.actions]]) {
      $(selector).replaceChildren(
        ...(actions.length ? actions.map(activityRow) : [element('div', 'activity-empty', 'Your session starts here. Try your first command above.')])
      );
    }
    $('#action-count').textContent = String(state.count);
  }

  function addDeployment(command) {
    const ns = 'http://www.w3.org/2000/svg';
    const coords = LOCATIONS[command.location];
    if (!coords) return;
    const [x, y] = coords;
    const group = document.createElementNS(ns, 'g');
    const circle = document.createElementNS(ns, 'circle');
    for (const [key, value] of Object.entries({ cx: x, cy: y, r: 18, fill: '#193f31', stroke: '#a1f1c9', 'stroke-width': 2 })) {
      circle.setAttribute(key, String(value));
    }
    const text = document.createElementNS(ns, 'text');
    for (const [key, value] of Object.entries({ x, y: y + 4, fill: '#c6f5dd', 'font-size': 12, 'font-family': 'sans-serif', 'text-anchor': 'middle' })) {
      text.setAttribute(key, String(value));
    }
    text.textContent = CARD_CATALOG[command.card]?.glyph || '?';
    const title = document.createElementNS(ns, 'title');
    title.textContent = `${command.card} at ${command.location}`;
    group.classList.add('deployment-marker');
    group.append(title, circle, text);
    $('#deployments').append(group);
    if ($('#deployments').children.length > 8) $('#deployments').firstChild.remove();
  }

  function setChipState(selector, stateClass, textSelector, text) {
    const chip = $(selector);
    chip.classList.remove('ok', 'warn', 'err');
    if (stateClass) chip.classList.add(stateClass);
    $(textSelector).textContent = text;
  }

  function updateStatusFromBridge(data) {
    if (!data) return;
    state.emergencyStopped = Boolean(data.emergency_stopped);
    state.perceptionMode = data.perception_mode || 'reference_image';
    state.executionMode = data.execution_mode || 'simulator';

    const stopBtn = $('#emergency-stop');
    stopBtn.classList.toggle('active', state.emergencyStopped);
    stopBtn.setAttribute('aria-pressed', String(state.emergencyStopped));
    stopBtn.textContent = state.emergencyStopped ? '▶ Resume controller' : '■ Emergency stop';

    const execLabel = state.executionMode === 'authorized_adb' ? 'AUTHORIZED DEVICE' : 'SIMULATOR ONLY';
    $('#execution-badge-text').textContent = execLabel;
    $('#controller-status-pill').textContent = `${state.emergencyStopped ? 'EMERGENCY STOP' : (data.controller_status || 'IDLE').toUpperCase()} · ${execLabel}`;
    $('#arena-mode-label').textContent = state.executionMode === 'authorized_adb' ? 'DEVICE LINKED' : 'SIMULATED';
    $('#perception-pill').textContent = state.perceptionMode.startsWith('live')
      ? `Perception: ${state.perceptionMode} (Read-Only)`
      : 'Perception: M2 Reference';
    $('#mode-tag').textContent = state.executionMode === 'authorized_adb' ? 'AUTHORIZED TEST DEVICE' : 'LOCAL SIMULATOR';
    $('#refresh-vision').hidden = false;

    setChipState('#health-bridge', 'ok', '#bridge-conn-text', 'Connected (Localhost)');
    const voice = data.voice || {};
    setListening(Boolean(voice.listening));
    setChipState(
      '#health-m1',
      voice.last_error ? 'err' : (voice.listening ? 'ok' : 'warn'),
      '#m1-status-text',
      voice.last_error ? 'Mic Error' : (voice.listening ? `Listening (${voice.model})` : `Ready (${voice.model})`)
    );
    setChipState(
      '#health-m2',
      state.screenValid ? 'ok' : 'warn',
      '#m2-status-text',
      state.screenValid ? state.perceptionMode : 'Non-battle screen'
    );
    setChipState(
      '#health-m3',
      state.emergencyStopped ? 'err' : 'ok',
      '#m3-status-text',
      state.emergencyStopped ? 'EMERGENCY STOP' : `Ready (${state.executionMode})`
    );

    if (Array.isArray(voice.microphones)) {
      const sel = $('#mic-select');
      const currentVal = sel.value;
      sel.replaceChildren(element('option', '', 'System default compatible mic'));
      sel.firstChild.value = '';
      voice.microphones.forEach(mic => {
        const opt = element('option', '', `[${mic.index}] ${mic.name}${mic.is_default ? ' (Default)' : ''}`);
        opt.value = String(mic.index);
        sel.append(opt);
      });
      if (voice.device !== null && voice.device !== undefined) sel.value = String(voice.device);
      else if (currentVal) sel.value = currentVal;
    }
    if (voice.model) $('#model-select').value = voice.model;
    if (typeof voice.min_confidence === 'number') $('#confidence-input').value = String(voice.min_confidence);
    if (typeof voice.tts_enabled === 'boolean') $('#tts-toggle').checked = voice.tts_enabled;

    const metrics = data.metrics || {};
    if (Number.isFinite(metrics.speech_latency_ms)) {
      $('#latency-speech').replaceChildren(document.createTextNode(`${metrics.speech_latency_ms} `), element('em', '', 'ms'));
    }
    const cap = Number.isFinite(metrics.capture_latency_ms) ? metrics.capture_latency_ms : '—';
    const inf = Number.isFinite(metrics.inference_latency_ms) ? metrics.inference_latency_ms : '—';
    $('#latency-vision').replaceChildren(document.createTextNode(`${cap} / ${inf} `), element('em', '', 'ms'));
    if (Number.isFinite(metrics.controller_latency_ms)) {
      $('#latency-controller').replaceChildren(
        document.createTextNode(`${metrics.controller_latency_ms} `),
        element('em', '', 'ms · '),
        element('span', '', String(state.count))
      );
      $('#latency-controller').lastChild.id = 'action-count';
    }
  }

  async function submitCommands(input) {
    if (state.emergencyStopped) throw new Error('Emergency stop is active. Resume before deploying.');
    const commands = validateCommands(input);

    if (state.socket?.readyState === 1) {
      if (state.running) return;
      state.running = true;
      state.queue = commands.map(command => ({ ...command, status: 'queued' }));
      renderQueue();
      state.socket.send(JSON.stringify({
        type: 'commands',
        commands,
        state: { elixir: state.elixir, hand: [...state.hand] }
      }));
      return;
    }

    if (state.running) throw new Error('Wait for the current command queue to finish.');
    const generation = state.generation;
    state.running = true;
    state.queue = commands.map(command => ({ ...command, status: 'queued' }));
    renderQueue();

    try {
      for (const item of state.queue) {
        if (generation !== state.generation || state.emergencyStopped) return;
        item.status = 'deploying';
        renderQueue();
        const started = performance.now();
        await new Promise(resolve => setTimeout(resolve, 250));
        if (generation !== state.generation || state.emergencyStopped) return;

        let message;
        let status = 'success';
        if (!state.hand.includes(item.card)) {
          status = 'failed';
          message = 'Card is not in the current hand.';
        } else if (state.elixir < CARD_CATALOG[item.card].cost) {
          status = 'failed';
          message = 'Not enough elixir. Refill to try again.';
        } else {
          state.elixir -= CARD_CATALOG[item.card].cost;
          state.count++;
          addDeployment(item);
          message = `Deployed in browser simulator · ${CARD_CATALOG[item.card].cost} elixir`;
        }

        item.status = status === 'success' ? 'deployed' : 'failed';
        const latency = Math.round(performance.now() - started);
        state.actions.unshift({
          card: item.card,
          location: item.location,
          status,
          message,
          latency_ms: latency,
          timestamp: new Date().toISOString(),
          source: 'simulator'
        });
        renderHand();
        renderQueue();
        renderActivity();
        if (status === 'failed') {
          notify(message, true);
          break;
        }
      }
    } finally {
      if (generation === state.generation) state.running = false;
    }
  }

  function updateVision(data) {
    if (!data || !Number.isInteger(data.elixir) || data.elixir < 0 || data.elixir > 10 || !Array.isArray(data.hand) || data.hand.length !== 4) {
      throw new Error('Vision requires elixir 0–10 and four card names.');
    }
    state.screenValid = data.valid !== false;
    state.elixir = data.elixir;
    state.hand = [...data.hand];
    state.cardDetails = Array.isArray(data.card_details) ? data.card_details : [];

    const src = data.source ? `M2 ${data.source}` : 'M2 vision snapshot';
    $('#hand-source').textContent = state.screenValid
      ? `${src} · ${data.screen_type || 'battle'}`
      : `Blocked (${data.screen_type || 'invalid'})`;
    $('#screen-state-badge').textContent = state.screenValid ? 'Battle verified' : `Non-battle: ${data.screen_type}`;
    renderHand();
  }

  function ingestAction(data) {
    state.running = false;
    if (!data || typeof data.card !== 'string' || !['success', 'failed', 'error'].includes(data.status)) {
      throw new Error('Invalid action_result message.');
    }
    if (data.status === 'success') {
      state.count++;
      if (CARD_CATALOG[data.card] && LOCATIONS[data.location]) {
        addDeployment({ card: data.card, location: data.location, action: 'deploy' });
      }
      const nextQueued = state.queue.find(q => q.card === data.card && q.status === 'queued');
      if (nextQueued) nextQueued.status = 'deployed';
      notify(`Deployed ${data.card} at ${data.location}.`);
    } else {
      const nextQueued = state.queue.find(q => q.status === 'queued');
      if (nextQueued) nextQueued.status = 'failed';
      notify(data.message || 'Deployment failed.', true);
    }

    state.actions.unshift({
      card: data.card,
      location: typeof data.location === 'string' ? data.location : 'unspecified location',
      status: data.status,
      mode: data.mode || state.executionMode,
      message: typeof data.message === 'string' ? data.message : 'M3 reported this result',
      latency_ms: Number.isFinite(data.latency_ms) ? data.latency_ms : null,
      timestamp: new Date().toISOString(),
      source: 'backend'
    });
    renderQueue();
    renderActivity();
  }

  function setListening(listening) {
    state.listening = listening;
    $('#listen-status').textContent = listening ? 'LISTENING' : 'STANDBY';
    $('.voice-visual').classList.toggle('listening', listening);
    $('#mic-button').setAttribute('aria-pressed', String(listening));
    $('#mic-caption').textContent = listening ? 'LISTENING · TAP TO PAUSE' : 'TAP TO CONNECT YOUR VOICE';
    $('#mic-heading').textContent = listening ? 'Listening for your move…' : 'Make your next move.';
    $('#mic-hint').textContent = listening
      ? 'Offline Faster-Whisper active. Speak a card and location.'
      : state.socket?.readyState === 1
        ? 'Bridge connected. Tap the microphone to start hands-free capture.'
        : 'Connect the local bridge for Faster-Whisper offline speech recognition.';
  }

  function openDialog(id, view) {
    $(id).showModal();
    document.querySelectorAll('.nav').forEach(button => button.classList.toggle('active', button.dataset.view === view));
  }

  document.querySelectorAll('[data-view]').forEach(button =>
    button.addEventListener('click', () => {
      if (button.dataset.view === 'settings') openDialog('#settings-dialog', 'settings');
      else if (button.dataset.view === 'history') openDialog('#history-dialog', 'history');
      else {
        document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
        window.scrollTo({ top: 0, behavior: motionEnabled() ? 'smooth' : 'auto' });
      }
    })
  );

  document.querySelectorAll('dialog').forEach(dialog => {
    dialog.querySelector('.close-button').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () =>
      document.querySelectorAll('.nav').forEach(button => button.classList.toggle('active', button.dataset.view === 'dashboard'))
    );
  });

  $('#settings-shortcut').onclick = () => openDialog('#settings-dialog', 'settings');
  $('#view-history').onclick = () => openDialog('#history-dialog', 'history');

  $('#command-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      const text = $('#command').value;
      $('#transcript-text').textContent = text;
      $('#transcript-confidence').textContent = 'Typed input';
      await submitCommands(parseDemoCommand(text));
    } catch (error) {
      notify(error.message, true);
    }
  });

  $('#command').addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      $('#command-form').requestSubmit();
    }
  });

  $('#command').addEventListener('input', () => {
    const preview = $('#command-preview');
    preview.replaceChildren();
    if (!$('#command').value.trim()) {
      preview.append(element('span', 'preview-dot'), document.createTextNode('Card + location. We’ll validate before deployment.'));
      return;
    }
    try {
      parseDemoCommand($('#command').value).forEach(command =>
        preview.append(element('span', 'command-token', command.card), element('span', 'location-token', command.location))
      );
    } catch {
      preview.append(document.createTextNode('Try a supported card name and one arena location.'));
    }
  });

  document.querySelectorAll('[data-command]').forEach(button =>
    button.addEventListener('click', () => {
      $('#command').value = button.dataset.command;
      $('#command').dispatchEvent(new Event('input'));
      $('#command').focus();
    })
  );

  $('#run-demo').onclick = () => {
    $('#command').value = 'Drop Valkyrie in the middle, then Fireball the right bridge.';
    $('#command').dispatchEvent(new Event('input'));
    $('#command-form').requestSubmit();
  };

  $('#refill').onclick = () => {
    state.elixir = 10;
    $('#hand-source').textContent = 'Demo hand · manual refill';
    renderHand();
    notify('Simulator elixir refilled.');
  };

  $('#refresh-vision').onclick = () => {
    if (state.socket?.readyState === 1) {
      state.socket.send(JSON.stringify({ type: 'refresh_vision' }));
    }
  };

  $('#emergency-stop').onclick = () => {
    if (state.socket?.readyState === 1) {
      state.socket.send(JSON.stringify({ type: state.emergencyStopped ? 'resume' : 'emergency_stop' }));
      return;
    }
    state.emergencyStopped = !state.emergencyStopped;
    state.running = false;
    state.generation++;
    $('#emergency-stop').classList.toggle('active', state.emergencyStopped);
    $('#emergency-stop').setAttribute('aria-pressed', String(state.emergencyStopped));
    $('#emergency-stop').textContent = state.emergencyStopped ? '▶ Resume controller' : '■ Emergency stop';
    setChipState('#health-m3', state.emergencyStopped ? 'err' : 'ok', '#m3-status-text', state.emergencyStopped ? 'EMERGENCY STOP' : 'Ready · Simulator');
    notify(state.emergencyStopped ? 'Emergency stop activated.' : 'Controller resumed.', state.emergencyStopped);
  };

  $('#reset').onclick = () => {
    state.generation++;
    state.running = false;
    state.elixir = 10;
    state.hand = ['Valkyrie', 'Fireball', 'Knight', 'Archers'];
    state.cardDetails = [];
    state.count = 0;
    state.queue = [];
    state.actions = [];
    $('#deployments').replaceChildren();
    $('#command').value = '';
    $('#command').dispatchEvent(new Event('input'));
    $('#transcript-text').textContent = 'Waiting for spoken or typed command…';
    $('#transcript-confidence').textContent = 'No voice input yet';
    $('#hand-source').textContent = 'Demo hand · simulator refill';
    renderHand();
    renderQueue();
    renderActivity();
    notify('Simulator session reset.');
  };

  $('#mic-button').onclick = () => {
    if (state.socket?.readyState !== 1) {
      openDialog('#settings-dialog', 'settings');
      $('#connection-message').textContent = 'Connect the local bridge before requesting microphone capture.';
      return;
    }
    state.socket.send(JSON.stringify({ type: state.listening ? 'stop_listening' : 'start_listening' }));
  };

  $('#apply-voice-config').onclick = () => {
    if (state.socket?.readyState !== 1) {
      notify('Connect bridge before applying M1 settings.', true);
      return;
    }
    const devVal = $('#mic-select').value;
    state.socket.send(JSON.stringify({
      type: 'set_config',
      model: $('#model-select').value,
      device: devVal === '' ? null : Number(devVal),
      min_confidence: Number($('#confidence-input').value),
      tts_enabled: $('#tts-toggle').checked
    }));
    notify('Updated M1 voice configuration.');
  };

  function connectBridge() {
    clearTimeout(state.reconnectTimer);
    let url;
    try {
      url = new URL($('#bridge-url').value);
      if (!['ws:', 'wss:'].includes(url.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) {
        throw new Error();
      }
    } catch {
      $('#connection-message').textContent = 'Use a localhost ws:// or wss:// bridge URL.';
      return;
    }

    const socket = new WebSocket(url.href);
    state.socket = socket;
    state.manualDisconnect = false;
    $('#connection-message').textContent = 'Connecting…';
    $('#connect').textContent = 'Cancel connection';

    const timeout = setTimeout(() => {
      if (socket.readyState === 0) socket.close();
    }, 5000);

    socket.onopen = () => {
      clearTimeout(timeout);
      state.reconnectAttempts = 0;
      $('#connection-message').textContent = 'Connected to local bridge.';
      $('#connect').textContent = 'Disconnect bridge';
      notify('Local module bridge connected.');
    };

    socket.onerror = () => {
      $('#connection-message').textContent = 'Connection failed. Start python bridge.py and check the port.';
      setChipState('#health-bridge', 'err', '#bridge-conn-text', 'Connection failed');
    };

    socket.onclose = () => {
      clearTimeout(timeout);
      if (state.socket !== socket) return;
      state.socket = null;
      state.running = false;
      setListening(false);
      $('#connect').textContent = 'Connect bridge';
      setChipState('#health-bridge', 'warn', '#bridge-conn-text', 'Disconnected');
      setChipState('#health-m1', '', '#m1-status-text', 'Offline');

      if (!state.manualDisconnect && $('#auto-reconnect').checked) {
        const delayMs = Math.min(15000, 1000 * Math.pow(2, state.reconnectAttempts));
        state.reconnectAttempts++;
        $('#connection-message').textContent = `Disconnected. Reconnecting in ${Math.round(delayMs / 1000)}s…`;
        state.reconnectTimer = setTimeout(connectBridge, delayMs);
      } else {
        $('#connection-message').textContent = 'Disconnected from local bridge.';
      }
    };

    socket.onmessage = async event => {
      try {
        const message = JSON.parse(event.data);
        if (message.type === 'status') {
          updateStatusFromBridge(message.data);
        } else if (message.type === 'vision' || message.type === 'vision_preview') {
          updateVision(message.data);
        } else if (message.type === 'voice') {
          if (typeof message.transcript === 'string' && message.transcript) {
            $('#transcript-text').textContent = message.transcript;
            $('#command').value = message.transcript;
            const conf = Number.isFinite(message.confidence) ? `${Math.round(message.confidence * 100)}% conf` : '';
            $('#transcript-confidence').textContent = message.rejected_reason
              ? `${conf} · Rejected: ${message.rejected_reason}`
              : `${conf} · Validated`;
          }
          if (Array.isArray(message.commands) && message.commands.length > 0) {
            await submitCommands(message.commands);
          } else if (message.rejected_reason) {
            notify(message.rejected_reason, true);
          }
        } else if (message.type === 'action_result') {
          ingestAction(message.data);
        } else if (message.type === 'error') {
          state.running = false;
          notify(message.message || 'Bridge rejected request.', true);
        }
      } catch (error) {
        notify(`Bridge: ${error.message}`, true);
      }
    };
  }

  $('#connect').onclick = () => {
    if (state.socket && (state.socket.readyState === 0 || state.socket.readyState === 1)) {
      state.manualDisconnect = true;
      clearTimeout(state.reconnectTimer);
      state.socket.close();
      return;
    }
    connectBridge();
  };

  $('#export').onclick = () => {
    const blob = new Blob([JSON.stringify({ mode: state.executionMode, actions: state.actions }, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = element('a');
    link.href = url;
    link.download = 'royalevoice-session.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  // Load shared/catalog.json dynamically in browser if served
  if (typeof fetch === 'function') {
    fetch('/shared/catalog.json')
      .then(res => (res.ok ? res.json() : null))
      .then(catalog => {
        if (catalog && catalog.cards && catalog.locations) {
          SHARED_CATALOG = catalog;
        }
      })
      .catch(() => { /* Keep embedded fallback */ });
  }

  window.RoyaleVoice = Object.freeze({
    submitCommands,
    updateVision,
    ingestAction,
    getState: () => JSON.parse(JSON.stringify({
      elixir: state.elixir,
      hand: state.hand,
      actions: state.actions,
      count: state.count,
      emergencyStopped: state.emergencyStopped
    }))
  });

  renderHand();
  renderQueue();
  renderActivity();
}
