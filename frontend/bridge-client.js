(function (root, factory) {
  const parserMod = typeof require === 'function'
    ? require('./parser.js')
    : (root.RoyaleVoiceModules && root.RoyaleVoiceModules.parser);
  const exported = factory(parserMod);
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  root.RoyaleVoiceModules = root.RoyaleVoiceModules || {};
  root.RoyaleVoiceModules.bridgeClient = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function ({ validateIncomingBridgeMessage }) {
  function createBridgeClient({ doc, win, $, state, renderer, notify, handlers }) {
    function syncMicDropdown(voice) {
      if (!Array.isArray(voice.microphones)) return;
      const sel = $('#mic-select');
      const currentVal = sel.value;
      sel.replaceChildren(renderer.element('option', '', 'System default compatible mic'));
      sel.firstChild.value = '';
      voice.microphones.forEach(mic => {
        const opt = renderer.element('option', '', `[${mic.index}] ${mic.name}${mic.is_default ? ' (Default)' : ''}`);
        opt.value = String(mic.index);
        sel.append(opt);
      });
      if (voice.device !== null && voice.device !== undefined) sel.value = String(voice.device);
      else if (currentVal) sel.value = currentVal;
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

      renderer.setChipState('#health-bridge', 'ok', '#bridge-conn-text', 'Connected (Localhost)');
      const voice = data.voice || {};
      renderer.setListening(Boolean(voice.listening));
      renderer.setChipState(
        '#health-m1',
        voice.last_error ? 'err' : (voice.listening ? 'ok' : 'warn'),
        '#m1-status-text',
        voice.last_error ? 'Mic Error' : (voice.listening ? `Listening (${voice.model})` : `Ready (${voice.model})`)
      );
      renderer.setChipState(
        '#health-m2',
        state.screenValid ? 'ok' : 'warn',
        '#m2-status-text',
        state.screenValid ? state.perceptionMode : 'Non-battle screen'
      );
      renderer.setChipState(
        '#health-m3',
        state.emergencyStopped ? 'err' : 'ok',
        '#m3-status-text',
        state.emergencyStopped ? 'EMERGENCY STOP' : `Ready (${state.executionMode})`
      );

      syncMicDropdown(voice);
      if (voice.model) $('#model-select').value = voice.model;
      if (typeof voice.min_confidence === 'number') $('#confidence-input').value = String(voice.min_confidence);
      if (typeof voice.tts_enabled === 'boolean') $('#tts-toggle').checked = voice.tts_enabled;

      const metrics = data.metrics || {};
      if (Number.isFinite(metrics.speech_latency_ms)) {
        $('#latency-speech').replaceChildren(doc.createTextNode(`${metrics.speech_latency_ms} `), renderer.element('em', '', 'ms'));
      }
      const cap = Number.isFinite(metrics.capture_latency_ms) ? metrics.capture_latency_ms : '—';
      const inf = Number.isFinite(metrics.inference_latency_ms) ? metrics.inference_latency_ms : '—';
      $('#latency-vision').replaceChildren(doc.createTextNode(`${cap} / ${inf} `), renderer.element('em', '', 'ms'));
      if (Number.isFinite(metrics.controller_latency_ms)) {
        const countSpan = renderer.element('span', '', String(state.count));
        countSpan.id = 'action-count';
        $('#latency-controller').replaceChildren(
          doc.createTextNode(`${metrics.controller_latency_ms} `),
          renderer.element('em', '', 'ms · '),
          countSpan
        );
      }
    }

    function connect() {
      clearTimeout(state.reconnectTimer);
      let url;
      try {
        url = new URL($('#bridge-url').value);
        if (!['ws:', 'wss:'].includes(url.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) {
          throw new Error('Invalid localhost URL');
        }
      } catch {
        $('#connection-message').textContent = 'Use a localhost ws:// or wss:// bridge URL.';
        return;
      }

      const WebSocketImpl = win.WebSocket || globalThis.WebSocket;
      const socket = new WebSocketImpl(url.href);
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
        renderer.setChipState('#health-bridge', 'err', '#bridge-conn-text', 'Connection failed');
      };

      socket.onclose = () => {
        clearTimeout(timeout);
        if (state.socket !== socket) return;
        state.socket = null;
        state.running = false;
        renderer.setListening(false);
        $('#connect').textContent = 'Connect bridge';
        renderer.setChipState('#health-bridge', 'warn', '#bridge-conn-text', 'Disconnected');
        renderer.setChipState('#health-m1', '', '#m1-status-text', 'Offline');

        if (!state.manualDisconnect && $('#auto-reconnect').checked) {
          const delayMs = Math.min(15000, 1000 * Math.pow(2, state.reconnectAttempts));
          state.reconnectAttempts++;
          $('#connection-message').textContent = `Disconnected. Reconnecting in ${Math.round(delayMs / 1000)}s…`;
          state.reconnectTimer = setTimeout(connect, delayMs);
        } else {
          $('#connection-message').textContent = 'Disconnected from local bridge.';
        }
      };

      socket.onmessage = async event => {
        try {
          const message = validateIncomingBridgeMessage(event.data);
          if (message.type === 'status') updateStatusFromBridge(message.data);
          else if (message.type === 'vision' || message.type === 'vision_preview') handlers.updateVision(message.data);
          else if (message.type === 'voice') await handlers.handleVoiceEvent(message);
          else if (message.type === 'action_result') handlers.ingestAction(message.data);
          else if (message.type === 'error') {
            state.running = false;
            notify(message.message || 'Bridge rejected request.', true);
          }
        } catch (error) {
          notify(`Bridge: ${error.message}`, true);
        }
      };
    }

    function disconnect() {
      state.manualDisconnect = true;
      clearTimeout(state.reconnectTimer);
      if (state.socket) state.socket.close();
    }

    return { connect, disconnect, updateStatusFromBridge };
  }

  return { createBridgeClient };
}));
