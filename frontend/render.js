(function (root, factory) {
  const catalogMod = typeof require === 'function'
    ? require('./catalog.js')
    : (root.RoyaleVoiceModules && root.RoyaleVoiceModules.catalog);
  const exported = factory(catalogMod);
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  root.RoyaleVoiceModules = root.RoyaleVoiceModules || {};
  root.RoyaleVoiceModules.render = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function ({ CARD_CATALOG, LOCATIONS }) {
  function createRenderer(doc, $, state) {
    function element(tag, className, text) {
      const node = doc.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    }

    function createSvgPortrait(card) {
      const ns = 'http://www.w3.org/2000/svg';
      const svg = doc.createElementNS(ns, 'svg');
      svg.setAttribute('viewBox', '0 0 58 70');
      svg.setAttribute('aria-hidden', 'true');
      const spec = CARD_CATALOG[card];
      const color = spec ? spec.color : '#8391a1';
      const glyph = spec ? spec.glyph : '?';

      const bg = doc.createElementNS(ns, 'circle');
      bg.setAttribute('cx', '29');
      bg.setAttribute('cy', '34');
      bg.setAttribute('r', '22');
      bg.setAttribute('fill', color);
      bg.setAttribute('opacity', '0.28');

      const ring = doc.createElementNS(ns, 'circle');
      ring.setAttribute('cx', '29');
      ring.setAttribute('cy', '34');
      ring.setAttribute('r', '18');
      ring.setAttribute('fill', 'none');
      ring.setAttribute('stroke', color);
      ring.setAttribute('stroke-width', '2.5');

      const label = doc.createElementNS(ns, 'text');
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
          $('#command').dispatchEvent(new doc.defaultView.Event('input'));
          $('#command').focus();
        };

        const art = element('div', 'card-art');
        art.append(createSvgPortrait(name));
        if (card) art.append(element('span', 'card-cost', String(card.cost)));
        if (confPct !== null && name !== 'Unknown') art.append(element('span', 'card-conf', `${confPct}%`));

        const statusText = name === 'Unknown' ? 'Unrecognized' : grayed ? 'Low elixir / grayed' : 'Ready';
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
      const group = doc.createElementNS(ns, 'g');
      const circle = doc.createElementNS(ns, 'circle');
      for (const [key, value] of Object.entries({ cx: x, cy: y, r: 18, fill: '#193f31', stroke: '#a1f1c9', 'stroke-width': 2 })) {
        circle.setAttribute(key, String(value));
      }
      const text = doc.createElementNS(ns, 'text');
      for (const [key, value] of Object.entries({ x, y: y + 4, fill: '#c6f5dd', 'font-size': 12, 'font-family': 'sans-serif', 'text-anchor': 'middle' })) {
        text.setAttribute(key, String(value));
      }
      text.textContent = CARD_CATALOG[command.card]?.glyph || '?';
      const title = doc.createElementNS(ns, 'title');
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

    return {
      element,
      renderHand,
      renderQueue,
      renderActivity,
      addDeployment,
      setChipState,
      setListening
    };
  }

  return { createRenderer };
}));
