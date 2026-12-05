(function (root, factory) {
  const modules = typeof require === 'function'
    ? {
        catalog: require('./frontend/catalog.js'),
        parser: require('./frontend/parser.js'),
        a11y: require('./frontend/a11y.js'),
        render: require('./frontend/render.js'),
        bridgeClient: require('./frontend/bridge-client.js')
      }
    : (root.RoyaleVoiceModules || {});
  const exported = factory(modules);
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function (modules) {
  const { CARD_CATALOG, LOCATIONS, applySharedCatalog } = modules.catalog;
  const { parseDemoCommand, validateCommands } = modules.parser;

  function bootDashboard(doc = document, win = window) {
    const $ = selector => doc.querySelector(selector);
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

    const { motionEnabled, notify } = modules.a11y.initAccessibility(doc, win, $);
    const { openDialog } = modules.a11y.setupDialogFocusManagement(doc, $);
    const renderer = modules.render.createRenderer(doc, $, state);

    async function submitCommands(input) {
      if (state.emergencyStopped) throw new Error('Emergency stop is active. Resume before deploying.');
      const commands = validateCommands(input);

      if (state.socket?.readyState === 1) {
        if (state.running) return;
        state.running = true;
        state.queue = commands.map(command => ({ ...command, status: 'queued' }));
        renderer.renderQueue();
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
      renderer.renderQueue();

      try {
        for (const item of state.queue) {
          if (generation !== state.generation || state.emergencyStopped) return;
          item.status = 'deploying';
          renderer.renderQueue();
          const started = win.performance.now();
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
            renderer.addDeployment(item);
            message = `Deployed in browser simulator · ${CARD_CATALOG[item.card].cost} elixir`;
          }

          item.status = status === 'success' ? 'deployed' : 'failed';
          state.actions.unshift({
            card: item.card,
            location: item.location,
            status,
            message,
            latency_ms: Math.round(win.performance.now() - started),
            timestamp: new Date().toISOString(),
            source: 'simulator'
          });
          renderer.renderHand();
          renderer.renderQueue();
          renderer.renderActivity();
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
      renderer.renderHand();
    }

    function ingestAction(data) {
      state.running = false;
      if (!data || typeof data.card !== 'string' || !['success', 'failed', 'error'].includes(data.status)) {
        throw new Error('Invalid action_result message.');
      }
      if (data.status === 'success') {
        state.count++;
        if (CARD_CATALOG[data.card] && LOCATIONS[data.location]) {
          renderer.addDeployment({ card: data.card, location: data.location, action: 'deploy' });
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
      renderer.renderQueue();
      renderer.renderActivity();
    }

    async function handleVoiceEvent(message) {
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
    }

    const bridge = modules.bridgeClient.createBridgeClient({
      doc,
      win,
      $,
      state,
      renderer,
      notify,
      handlers: { updateVision, ingestAction, handleVoiceEvent }
    });

    doc.querySelectorAll('[data-view]').forEach(button =>
      button.addEventListener('click', () => {
        if (button.dataset.view === 'settings') openDialog('#settings-dialog', 'settings');
        else if (button.dataset.view === 'history') openDialog('#history-dialog', 'history');
        else {
          doc.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
          if (typeof win.scrollTo === 'function') {
            win.scrollTo({ top: 0, behavior: motionEnabled() ? 'smooth' : 'auto' });
          }
        }
      })
    );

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
        preview.append(renderer.element('span', 'preview-dot'), doc.createTextNode('Card + location. We’ll validate before deployment.'));
        return;
      }
      try {
        parseDemoCommand($('#command').value).forEach(command =>
          preview.append(renderer.element('span', 'command-token', command.card), renderer.element('span', 'location-token', command.location))
        );
      } catch {
        preview.append(doc.createTextNode('Try a supported card name and one arena location.'));
      }
    });

    doc.querySelectorAll('[data-command]').forEach(button =>
      button.addEventListener('click', () => {
        $('#command').value = button.dataset.command;
        $('#command').dispatchEvent(new win.Event('input'));
        $('#command').focus();
      })
    );

    $('#run-demo').onclick = () => {
      $('#command').value = 'Drop Valkyrie in the middle, then Fireball the right bridge.';
      $('#command').dispatchEvent(new win.Event('input'));
      $('#command-form').requestSubmit();
    };

    $('#refill').onclick = () => {
      state.elixir = 10;
      $('#hand-source').textContent = 'Demo hand · manual refill';
      renderer.renderHand();
      notify('Simulator elixir refilled.');
    };

    $('#refresh-vision').onclick = () => {
      if (state.socket?.readyState === 1) state.socket.send(JSON.stringify({ type: 'refresh_vision' }));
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
      renderer.setChipState('#health-m3', state.emergencyStopped ? 'err' : 'ok', '#m3-status-text', state.emergencyStopped ? 'EMERGENCY STOP' : 'Ready · Simulator');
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
      $('#command').dispatchEvent(new win.Event('input'));
      $('#transcript-text').textContent = 'Waiting for spoken or typed command…';
      $('#transcript-confidence').textContent = 'No voice input yet';
      $('#hand-source').textContent = 'Demo hand · simulator refill';
      renderer.renderHand();
      renderer.renderQueue();
      renderer.renderActivity();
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

    $('#connect').onclick = () => {
      if (state.socket && (state.socket.readyState === 0 || state.socket.readyState === 1)) {
        bridge.disconnect();
        return;
      }
      bridge.connect();
    };

    $('#export').onclick = () => {
      const blob = new win.Blob([JSON.stringify({ mode: state.executionMode, actions: state.actions }, null, 2)], { type: 'application/json' });
      const url = win.URL.createObjectURL(blob);
      const link = renderer.element('a');
      link.href = url;
      link.download = 'royalevoice-session.json';
      link.click();
      setTimeout(() => win.URL.revokeObjectURL(url), 1000);
    };

    if (typeof win.fetch === 'function') {
      win.fetch('/shared/catalog.json')
        .then(res => (res.ok ? res.json() : null))
        .then(catalog => {
          if (applySharedCatalog(catalog)) renderer.renderHand();
        })
        .catch(() => { /* Keep embedded fallback */ });
    }

    const api = Object.freeze({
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
    win.RoyaleVoice = api;

    renderer.renderHand();
    renderer.renderQueue();
    renderer.renderActivity();
    return api;
  }

  if (typeof document !== 'undefined' && typeof window !== 'undefined' && typeof module === 'undefined') {
    bootDashboard(document, window);
  }

  return { parseDemoCommand, validateCommands, CARD_CATALOG, LOCATIONS, bootDashboard };
}));
