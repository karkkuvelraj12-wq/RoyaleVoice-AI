
const CARD_CATALOG = {
  Valkyrie: { cost: 4, aliases: ['valkyrie', 'valk'], color: '#f0a66a', glyph: 'V' },
  Fireball: { cost: 4, aliases: ['fireball', 'fire ball'], color: '#ffb455', glyph: 'F' },
  Knight: { cost: 3, aliases: ['knight', 'night'], color: '#b2c5d7', glyph: 'K' },
  Archers: { cost: 3, aliases: ['archers', 'archer'], color: '#dca9df', glyph: 'A' },
  'Mini P.E.K.K.A.': { cost: 4, aliases: ['mini pekka', 'mini p\\.?e\\.?k\\.?k\\.?a'], color: '#729ed9', glyph: 'P' },
  Minions: { cost: 3, aliases: ['minions', 'minion'], color: '#658bd8', glyph: 'M' },
  Arrows: { cost: 3, aliases: ['arrows', 'arrow'], color: '#d1b58b', glyph: 'AR' },
  Giant: { cost: 5, aliases: ['giant'], color: '#e8a060', glyph: 'G' },
  Musketeer: { cost: 4, aliases: ['musketeer'], color: '#b88bd9', glyph: 'MU' }
};

const LOCATIONS = { 'left bridge': [100, 235], 'right bridge': [340, 235], middle: [220, 295], left: [100, 295], right: [340, 295], back: [220, 365] };

// Demo parser only. The offline natural-language engine belongs to M1.
function parseDemoCommand(text) {
  if (!text.trim()) throw new Error('Type a command first.');
  if (/\b(don['’]?t|do not|cancel|stop|not|never)\b/i.test(text)) throw new Error('No action taken. The demo does not interpret negative commands.');
  const parts = text.toLowerCase().replace(/[.!?]+$/g, '').split(/\s*(?:,?\s*\bthen\b|\band\s+then\b|\band\b|;)\s*/).filter(Boolean);
  return parts.map(part => {
    const matches = Object.entries(CARD_CATALOG).filter(([, card]) => card.aliases.some(alias => new RegExp(`\\b${alias}\\b`).test(part)));
    if (matches.length !== 1) throw new Error('Use one card per command: Valkyrie, Fireball, Knight, or Archers.');
    const normalized = part.replace(/\b(center|centre|mid)\b/g, 'middle').replace(/\bbehind\b/g, 'back');
    const candidates = Object.keys(LOCATIONS).filter(location => new RegExp(`\\b${location}\\b`).test(normalized));
    const locations = candidates.filter(location => !candidates.some(other => other !== location && other.includes(location)));
    if (locations.length !== 1) throw new Error('Choose one location: middle, left, right, back, left bridge, or right bridge.');
    return { card: matches[0][0], location: locations[0], action: 'deploy' };
  });
}
function validateCommands(commands) {
  if (!Array.isArray(commands) || !commands.length || commands.length > 20) throw new Error('Expected 1–20 ordered command objects.');
  return commands.map(command => {
    if (!command || command.action !== 'deploy' || !CARD_CATALOG[command.card] || !LOCATIONS[command.location]) throw new Error('Unsupported command. Check card, location, and action fields.');
    return { card: command.card, location: command.location, action: 'deploy' };
  });
}
if (typeof module !== 'undefined') module.exports = { parseDemoCommand, validateCommands };

if (typeof document !== 'undefined') {
  const $ = selector => document.querySelector(selector);
  const state = { elixir: 10, hand: ["Valkyrie","Fireball","Knight","Archers"], actions: [], queue: [], count: 0, socket: null, listening: false, running: false, generation: 0 };
  let toastTimer;
  const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)');
  let decorativeMotion = true;
  try { decorativeMotion = localStorage.getItem('royalevoice-motion') !== 'off'; } catch { /* Storage may be disabled. */ }
  const motionEnabled = () => decorativeMotion && !motionPreference.matches;
  function syncMotion() {
    const enabled = motionEnabled();
    document.documentElement.dataset.motion = enabled ? 'on' : 'off';
    $('#motion-toggle').textContent = enabled ? 'Motion on' : 'Motion off';
    $('#motion-toggle').setAttribute('aria-pressed', String(enabled));
    $('#motion-toggle').disabled = motionPreference.matches;
    $('#motion-toggle').title = motionPreference.matches ? 'Reduced motion follows your system preference' : 'Toggle decorative animations';
    if (!enabled) document.getAnimations().forEach(animation => animation.cancel());
  }
  function animateFeedback(node, frames, options = {}) {
    if (motionEnabled()) node.animate(frames, { duration: 450, easing: 'ease-out', ...options });
  }
  $('#motion-toggle').onclick = () => {
    decorativeMotion = !decorativeMotion;
    try { localStorage.setItem('royalevoice-motion', decorativeMotion ? 'on' : 'off'); } catch { /* Use session preference. */ }
    syncMotion();
  };
  motionPreference.addEventListener('change', syncMotion);
  syncMotion();
  function notify(message) { $('#toast').textContent = message; $('#toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').classList.remove('visible'), 4200); }
  function element(tag, className, text) { const node = document.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; }
  function portrait(card) {
    const drawings = {
      Valkyrie: '<path d="M9 61Q4 24 18 17Q29 3 42 19L49 62" fill="#d88145"/><path d="M12 65V49q17-13 34 0v16" fill="#6d8f85"/><ellipse cx="29" cy="32" rx="13" ry="17" fill="#f1c39a"/><path d="M14 26Q14 9 31 12q16 1 15 21L30 20l-16 9" fill="#f5a35b"/><path d="M22 33h3m9 0h3" stroke="#513b36" stroke-width="3"/><path d="M26 42h8" stroke="#a16b55" stroke-width="2"/>',
      Fireball: '<path d="M29 4q-9 16-3 23Q12 21 12 39q-8-3-6 10Q9 67 29 66q24-1 24-22Q51 31 41 22q4 17-4 15Q40 19 29 4" fill="#ee713c"/><path d="M29 25q-11 18-7 23-8-6-9 2 0 14 16 15 17-1 16-15-1-11-9-16 3 14-3 14 3-11-4-23" fill="#ffc358"/><path d="M29 45q-12 17 1 18 13-1-1-18" fill="#fff2a2"/>',
      Knight: '<path d="M9 66V52q20-14 40 0v14" fill="#6e8aa5"/><ellipse cx="29" cy="34" rx="14" ry="19" fill="#e9c7a3"/><path d="M13 31q-2-23 16-23t17 23Z" fill="#b9c9cf"/><path d="M13 26h33v8H13Z" fill="#7c949f"/><path d="M27 8h5v20h-5" fill="#e1e5df"/><path d="M18 44q11-15 22 0l-4 8-7-4-7 4Z" fill="#ad7f47"/><path d="M20 35h4m10 0h4" stroke="#3d4147" stroke-width="3"/>',
      Archers: '<path d="M8 63 11 26Q14 9 29 10q18 0 19 18l2 35" fill="#c075b3"/><path d="M11 66V50q18-11 36 0v16" fill="#74a177"/><ellipse cx="29" cy="32" rx="13" ry="17" fill="#edc6b0"/><path d="M14 27q-2-18 16-17 19 3 16 23L33 20 14 30" fill="#dda0cb"/><path d="M21 34h3m11 0h3" stroke="#594354" stroke-width="3"/><path d="M4 22q17 18 0 39" fill="none" stroke="#d4b97c" stroke-width="3"/><path d="M4 22v39" stroke="#e8d8b5" stroke-width="1"/>'
    };
    return `<svg viewBox="0 0 58 70" aria-hidden="true">${drawings[card] || ''}</svg>`;
  }
  function renderHand() {
    const previousElixir = Number($('#elixir-value').textContent);
    $('#hand').replaceChildren();
    state.hand.forEach(name => {
      const card = CARD_CATALOG[name]; const node = element('button', `card${card && card.cost > state.elixir ? ' unavailable' : ''}`);
      node.type = 'button'; node.setAttribute('aria-label', `Use ${name}${card ? `, ${card.cost} elixir` : ''}`);
      node.dataset.card = name;
      node.onclick = () => { $('#command').value = `Drop ${name} in the middle`; $('#command').dispatchEvent(new Event('input')); $('#command').focus(); };
      const art = element('div', 'card-art');
      if (card) { art.innerHTML = portrait(name); art.append(element('span', 'card-cost', card.cost)); }
      else art.append(element('span', '', '?'));
      node.append(art, element('span', 'card-name', name)); $('#hand').append(node);
    });
    $('#elixir-value').textContent = state.elixir;
    $('#elixir-bar').replaceChildren(...Array.from({ length: 10 }, (_, i) => element('span', `elixir-segment${i < state.elixir ? ' filled' : ''}`)));
    if (previousElixir !== state.elixir) {
      animateFeedback($('#elixir-value'), [{ color: '#fff', textShadow: '0 0 18px #d4b1f7', transform: 'scale(1.22)' }, { color: '#d4b1f7', textShadow: '0 0 0 transparent', transform: 'scale(1)' }]);
      $('#elixir-bar').querySelectorAll('.elixir-segment').forEach((segment, index) => {
        const changed = index >= Math.min(previousElixir, state.elixir) && index < Math.max(previousElixir, state.elixir);
        if (changed) animateFeedback(segment, [{ opacity: .3, transform: 'scaleY(.5)' }, { opacity: 1, transform: 'scaleY(1)' }], { delay: index * 25 });
      });
    }
  }
  function renderQueue() {
    $('#queue-count').textContent = state.queue.filter(item => item.status === 'queued' || item.status === 'deploying').length;
    const queue = $('#queue'); queue.replaceChildren();
    if (!state.queue.length) { const empty = element('div', 'empty-queue'); empty.append(element('span', '', '≋'), element('p', '', 'Ready when you are.'), element('small', '', 'Your next commands will appear here.')); queue.append(empty); return; }
    state.queue.forEach((item, i) => { const row = element('div', `queue-item ${item.status}`); const info = element('div'); info.append(element('strong', '', `${item.card} · ${item.location}`), element('small', '', item.status)); row.append(element('span', 'queue-number', String(i + 1).padStart(2, '0')), info); queue.append(row); });
  }
  function activityRow(action) {
    const row = element('div', 'activity-row'); const info = element('div');
    info.append(element('strong', '', `${action.card} · ${action.location}`), element('small', '', action.message));
    const time = element('time', '', new Date(action.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    row.append(element('span', `activity-check${action.status === 'success' ? '' : ' failed'}`, action.status === 'success' ? '✓' : '!'), info, element('span', 'activity-state', action.source === 'simulator' ? 'Simulator' : 'Backend'), time); return row;
  }
  function renderActivity() {
    const previousCount = Number($('#action-count').textContent);
    for (const [selector, actions] of [['#activity', state.actions.slice(0, 3)], ['#full-history', state.actions]]) {
      $(selector).replaceChildren(...(actions.length ? actions.map(activityRow) : [element('div', 'activity-empty', 'Your session starts here. Try your first command above.')]));
    }
    $('#action-count').textContent = state.count;
    if (state.count > previousCount) {
      animateFeedback($('#action-count'), [{ transform: 'translateY(-7px)', opacity: .3 }, { transform: 'translateY(0)', opacity: 1 }]);
      const latest = $('#activity .activity-row');
      if (latest) animateFeedback(latest, [{ transform: 'translateX(-12px)', opacity: .2, backgroundColor: '#b6ef9718' }, { transform: 'translateX(0)', opacity: 1, backgroundColor: 'transparent' }]);
    }
  }
  function deploymentEffects(group, command, x, y) {
    if (!motionEnabled()) return;
    const ns = 'http://www.w3.org/2000/svg';
    const anchor = document.createElementNS(ns, 'g'); anchor.setAttribute('transform', `translate(${x} ${y})`);
    anchor.setAttribute('aria-hidden', 'true'); anchor.style.pointerEvents = 'none';
    const effect = document.createElementNS(ns, 'g'); effect.classList.add('deploy-effect', command.card.toLowerCase());
    const shape = (tag, attributes) => { const node = document.createElementNS(ns, tag); Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value)); effect.append(node); return node; };
    shape('circle', { r: 19, fill: 'none', stroke: CARD_CATALOG[command.card].color, 'stroke-width': 3, class: 'impact-ring' });
    if (command.card === 'Fireball') {
      shape('path', { d: 'M-12-26 0 2 9-13', fill: '#ffcd70', opacity: '.7', class: 'fire-trail' });
      shape('circle', { r: 9, fill: '#ffbe5f', class: 'fire-projectile' });
      for (let i = 0; i < 8; i++) { const angle = i * Math.PI / 4; shape('circle', { cx: 0, cy: 0, r: 2, fill: '#ffd396', class: 'impact-spark', style: `--spark-x:${Math.cos(angle) * 39}px;--spark-y:${Math.sin(angle) * 39}px` }); }
    } else if (command.card === 'Valkyrie') {
      shape('path', { d: 'M-28 0A28 28 0 0 1 0-28M28 0A28 28 0 0 1 0 28', fill: 'none', stroke: '#f0a66a', 'stroke-width': 4, class: 'axe-sweep' });
    } else if (command.card === 'Knight') {
      shape('path', { d: 'M0-27 20-18V0Q17 18 0 28-17 18-20 0V-18Z', fill: '#b2c5d720', stroke: '#d1e4f4', 'stroke-width': 2, class: 'shield-impact' });
    } else if (command.card === 'Archers') {
      for (const offset of [-12, 0, 12]) shape('path', { d: `M${offset - 18} -23l18 23m-8-2 8 2-1-8`, fill: 'none', stroke: '#e8c3eb', 'stroke-width': 2, class: 'arrow-volley', style: `animation-delay:${(offset + 12) * 5}ms` });
    }
    anchor.append(effect); group.append(anchor);
    setTimeout(() => anchor.remove(), 1400);
  }
  function addDeployment(command) {
    const ns = 'http://www.w3.org/2000/svg'; const [x, y] = LOCATIONS[command.location]; const group = document.createElementNS(ns, 'g');
    const circle = document.createElementNS(ns, 'circle');
    for (const [key, value] of Object.entries({ cx: x, cy: y, r: 18, fill: '#193f31', stroke: '#a1f1c9', 'stroke-width': 2 })) circle.setAttribute(key, value);
    const text = document.createElementNS(ns, 'text');
    for (const [key, value] of Object.entries({ x, y: y + 4, fill: '#c6f5dd', 'font-size': 12, 'font-family': 'sans-serif', 'text-anchor': 'middle' })) text.setAttribute(key, value);
    text.textContent = CARD_CATALOG[command.card].glyph;
    const title = document.createElementNS(ns, 'title'); title.textContent = `${command.card} at ${command.location}`;
    group.classList.add('deployment-marker'); group.append(title, circle, text); $('#deployments').append(group);
    deploymentEffects(group, command, x, y);
    if ($('#deployments').children.length > 8) $('#deployments').firstChild.remove();
  }
  async function submitCommands(input) {
    const commands = validateCommands(input);
    if (state.socket?.readyState === 1) {
    if (state.running) return;

    state.running = true;

    state.socket.send(JSON.stringify({
        type: 'commands',
        commands: commands,
        state: {
            elixir: state.elixir,
            hand: [...state.hand]
        }
    }));

    return;
}
    if (state.running) throw new Error('Wait for the current command queue to finish.');
    const generation = state.generation; state.running = true;
    state.queue = commands.map(command => ({ ...command, status: 'queued' })); renderQueue();
    try {
      for (const item of state.queue) {
        if (generation !== state.generation) return;
        item.status = 'deploying'; renderQueue(); const started = performance.now();
        // Deliberate preview pacing; this measurement is not Vosk or device latency.
        await new Promise(resolve => setTimeout(resolve, 400));
        if (generation !== state.generation) return;
        let message, status = 'success';
        if (!state.hand.includes(item.card)) { status = 'failed'; message = 'Card is not in the current hand.'; }
        else if (state.elixir < CARD_CATALOG[item.card].cost) { status = 'failed'; message = 'Not enough elixir. Refill to try again.'; }
        else { state.elixir -= CARD_CATALOG[item.card].cost; state.count++; addDeployment(item); message = `Deployed in local simulator · ${CARD_CATALOG[item.card].cost} elixir`; }
        item.status = status === 'success' ? 'deployed' : 'failed';
        const latency = Math.round(performance.now() - started);
        state.actions.unshift({ card: item.card, location: item.location, status, message, latency_ms: latency, timestamp: new Date().toISOString(), source: 'simulator' });
        $('#latency').replaceChildren(document.createTextNode(`${latency} `), element('em', '', 'ms'));
        renderHand(); renderQueue(); renderActivity();
        const activeCard = Array.from($('#hand').children).find(card => card.dataset.card === item.card);
        if (activeCard && status === 'success') animateFeedback(activeCard, [{ transform: 'translateY(0)', filter: 'brightness(1)' }, { transform: 'translateY(-9px)', filter: 'brightness(1.5)' }, { transform: 'translateY(0)', filter: 'brightness(1)' }]);
      }
    } finally { if (generation === state.generation) state.running = false; }
  }
  function updateVision(data) {
    if (!data || !Number.isInteger(data.elixir) || data.elixir < 0 || data.elixir > 10 || !Array.isArray(data.hand) || data.hand.length !== 4 || !data.hand.every(card => typeof card === 'string' && card.length <= 60)) throw new Error('Vision requires elixir 0–10 and four card names.');
    state.elixir = data.elixir; state.hand = [...data.hand]; $('#hand-source').textContent = 'Latest M2 vision snapshot'; renderHand();
  }
  function ingestAction(data) {
    if (Number.isFinite(data.latency_ms)) document.getElementById('latency').textContent = data.latency_ms.toFixed(3) + ' ms';

    if (!data || typeof data.card !== 'string' || !['success', 'failed', 'error'].includes(data.status)) throw new Error('Invalid action_result message.');
    if (data.status === 'success') {
    state.count++;

    if (CARD_CATALOG[data.card] && LOCATIONS[data.location]) {
        addDeployment({
            card: data.card,
            location: data.location,
            action: 'deploy'
        });
    }
}
    state.actions.unshift({ card: data.card, location: typeof data.location === 'string' ? data.location : 'unspecified location', status: data.status, message: typeof data.message === 'string' ? data.message : 'M3 reported this result', latency_ms: Number.isFinite(data.latency_ms) ? data.latency_ms : null, timestamp: new Date().toISOString(), source: 'backend' }); renderActivity();
  }
  function setListening(listening) {
    state.listening = listening; $('#listen-status').textContent = listening ? 'LISTENING' : 'STANDBY';
    $('.voice-visual').classList.toggle('listening', listening); $('#mic-button').setAttribute('aria-pressed', String(listening));
    $('#mic-heading').textContent = listening ? 'Listening for your move…' : 'Make your next move.';
    $('#mic-hint').textContent = listening ? 'Capture requested from M1. Speak a card and location.' : state.socket?.readyState === 1 ? 'Bridge connected. Tap the microphone to request voice capture.' : 'Connect M1 to enable offline voice control. Or type a command below to try the simulator.';
  }
  function openDialog(id, view) { $(id).showModal(); document.querySelectorAll('.nav').forEach(button => button.classList.toggle('active', button.dataset.view === view)); }
  document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => {
    if (button.dataset.view === 'settings') openDialog('#settings-dialog', 'settings');
    else if (button.dataset.view === 'history') openDialog('#history-dialog', 'history');
    else { document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close()); window.scrollTo({ top: 0, behavior: 'smooth' }); }
  }));
  document.querySelectorAll('dialog').forEach(dialog => {
    dialog.querySelector('.close-button').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => document.querySelectorAll('.nav').forEach(button => button.classList.toggle('active', button.dataset.view === 'dashboard')));
  });
  $('#settings-shortcut').onclick = () => openDialog('#settings-dialog', 'settings');
  $('#view-history').onclick = () => openDialog('#history-dialog', 'history');
  $('#command-form').addEventListener('submit', async event => { event.preventDefault(); try { await submitCommands(parseDemoCommand($('#command').value)); } catch (error) { notify(error.message); } });
  $('#command').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); $('#command-form').requestSubmit(); } });
  $('#command').addEventListener('input', () => {
    const preview = $('#command-preview'); preview.replaceChildren();
    if (!$('#command').value.trim()) { preview.append(element('span', 'preview-dot'), document.createTextNode('Card + location. We’ll take it from there.')); return; }
    try { parseDemoCommand($('#command').value).forEach(command => preview.append(element('span', 'command-token', command.card), element('span', 'location-token', command.location))); }
    catch { preview.append(document.createTextNode('Try a card name and one arena location.')); }
  });
  document.querySelectorAll('[data-command]').forEach(button => button.addEventListener('click', () => { $('#command').value = button.dataset.command; $('#command').dispatchEvent(new Event('input')); $('#command').focus(); }));
  $('#run-demo').onclick = () => { $('#command').value = 'Drop Valkyrie in the middle, then Fireball the right bridge.'; $('#command').dispatchEvent(new Event('input')); $('#command-form').requestSubmit(); };
  $('#refill').onclick = () => { state.elixir = 10; $('#hand-source').textContent = 'Demo hand · manual refill'; renderHand(); notify('Simulator elixir refilled.'); };
  $('#reset').onclick = () => { state.generation++; state.running = false; state.elixir = 10; state.hand = ["Valkyrie","Fireball","Knight","Archers"]; state.count = 0; state.queue = []; state.actions = []; $('#deployments').replaceChildren(); $('#latency').innerHTML = '— <em>ms</em>'; $('#command').value = ''; $('#command').dispatchEvent(new Event('input')); $('#hand-source').textContent = 'Demo hand · manual refill'; renderHand(); renderQueue(); renderActivity(); notify('Simulator session reset.'); };
  $('#mic-button').onclick = () => {
    if (state.socket?.readyState !== 1) { openDialog('#settings-dialog', 'settings'); $('#connection-message').textContent = 'Connect the M1 bridge before requesting microphone capture.'; return; }
    state.socket.send(JSON.stringify({ type: state.listening ? 'stop_listening' : 'start_listening' })); setListening(!state.listening);
  };
  $('#connect').onclick = () => {
    if (state.socket && (state.socket.readyState === 0 || state.socket.readyState === 1)) { state.socket.close(); return; }
    let url;
    try { url = new URL($('#bridge-url').value); if (!['ws:', 'wss:'].includes(url.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) throw new Error(); }
    catch { $('#connection-message').textContent = 'Use a local ws:// or wss:// bridge URL.'; return; }
    const socket = new WebSocket(url.href); state.socket = socket;
    $('#connection-message').textContent = 'Connecting…'; $('#connect').textContent = 'Cancel connection';
    const timeout = setTimeout(() => { if (socket.readyState === 0) socket.close(); }, 5000);
    socket.onopen = () => { clearTimeout(timeout); $('#voice-status').textContent = 'Bridge connected'; $('#voice-note').textContent = 'Module readiness depends on backend'; $('#connection-message').textContent = 'Connected. Incoming voice commands run only in the simulator.'; $('#connect').textContent = 'Disconnect bridge'; setListening(false); notify('Local module bridge connected.'); };
    socket.onerror = () => { $('#connection-message').textContent = 'Connection failed. Start your local bridge and check the port.'; };
    socket.onclose = () => { clearTimeout(timeout); if (state.socket !== socket) return; state.socket = null; $('#voice-status').textContent = 'Not connected'; $('#connect').textContent = 'Connect bridge'; $('#voice-note').textContent = 'Vosk · offline ready interface'; $('#connection-message').textContent = 'Disconnected. Start the bridge before reconnecting.'; setListening(false); };
    socket.onmessage = async event => {
      try {
        const message = JSON.parse(event.data);
        if (message.type === 'vision') updateVision(message.data);
        else if (message.type === 'voice') { if (typeof message.transcript === 'string') $('#command').value = message.transcript; await submitCommands(message.commands); }
        else if (message.type === 'action_result') ingestAction(message.data);
        else throw new Error('Unknown bridge event type.');
      } catch (error) { notify(`Bridge: ${error.message}`); }
    };
  };
  $('#export').onclick = () => { const blob = new Blob([JSON.stringify({ mode: 'simulator', actions: state.actions }, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob); const link = element('a'); link.href = url; link.download = 'royalevoice-session.json'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); };
  window.RoyaleVoice = Object.freeze({ submitCommands, updateVision, ingestAction, getState: () => JSON.parse(JSON.stringify({ elixir: state.elixir, hand: state.hand, actions: state.actions, count: state.count })) });
  renderHand(); renderQueue(); renderActivity();
}
