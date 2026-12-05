(function (root, factory) {
  const exported = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  root.RoyaleVoiceModules = root.RoyaleVoiceModules || {};
  root.RoyaleVoiceModules.a11y = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  function initAccessibility(doc, win, $) {
    let toastTimer;
    const motionPreference = win.matchMedia('(prefers-reduced-motion: reduce)');
    let decorativeMotion = true;
    let highContrast = false;
    let textSize = 'default';

    try {
      decorativeMotion = win.localStorage.getItem('royalevoice-motion') !== 'off';
      highContrast = win.localStorage.getItem('royalevoice-contrast') === 'high';
      textSize = win.localStorage.getItem('royalevoice-text-size') || 'default';
    } catch { /* Storage may be disabled */ }

    const motionEnabled = () => decorativeMotion && !motionPreference.matches;

    function sync() {
      const enabled = motionEnabled();
      doc.documentElement.dataset.motion = enabled ? 'on' : 'off';
      doc.documentElement.dataset.contrast = highContrast ? 'high' : 'standard';
      doc.documentElement.dataset.textSize = textSize;

      $('#motion-toggle').textContent = enabled ? 'Motion on' : 'Motion off';
      $('#motion-toggle').setAttribute('aria-pressed', String(enabled));
      $('#motion-toggle').disabled = motionPreference.matches;

      $('#contrast-toggle').textContent = highContrast ? 'Contrast: High' : 'Contrast: Std';
      $('#contrast-toggle').setAttribute('aria-pressed', String(highContrast));
      $('#text-size-select').value = textSize;

      if (!enabled && typeof doc.getAnimations === 'function') {
        doc.getAnimations().forEach(animation => animation.cancel());
      }
    }

    function notify(message, isError = false) {
      const toast = $('#toast');
      toast.textContent = message;
      toast.classList.toggle('error', Boolean(isError));
      toast.classList.add('visible');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => toast.classList.remove('visible'), 4500);
    }

    $('#motion-toggle').onclick = () => {
      decorativeMotion = !decorativeMotion;
      try { win.localStorage.setItem('royalevoice-motion', decorativeMotion ? 'on' : 'off'); } catch { /* Ignore */ }
      sync();
    };
    $('#contrast-toggle').onclick = () => {
      highContrast = !highContrast;
      try { win.localStorage.setItem('royalevoice-contrast', highContrast ? 'high' : 'standard'); } catch { /* Ignore */ }
      sync();
    };
    $('#text-size-select').onchange = event => {
      textSize = event.target.value;
      try { win.localStorage.setItem('royalevoice-text-size', textSize); } catch { /* Ignore */ }
      sync();
    };
    motionPreference.addEventListener('change', sync);
    sync();

    return { motionEnabled, notify, sync };
  }

  function setupDialogFocusManagement(doc, $) {
    let lastFocused = null;
    const focusableSelector = 'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';

    function openDialog(id, view) {
      lastFocused = doc.activeElement;
      const dialog = $(id);
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', 'open');
      doc.querySelectorAll('.nav').forEach(btn => btn.classList.toggle('active', btn.dataset.view === view));
      const first = dialog.querySelector(focusableSelector);
      if (first) first.focus();
    }

    doc.querySelectorAll('dialog').forEach(dialog => {
      dialog.addEventListener('keydown', event => {
        if (event.key !== 'Tab') return;
        const items = Array.from(dialog.querySelectorAll(focusableSelector));
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && doc.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && doc.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      });

      const closeBtn = dialog.querySelector('.close-button');
      if (closeBtn) {
        closeBtn.addEventListener('click', () => {
          if (typeof dialog.close === 'function') dialog.close();
          else dialog.removeAttribute('open');
        });
      }
      dialog.addEventListener('close', () => {
        doc.querySelectorAll('.nav').forEach(btn => btn.classList.toggle('active', btn.dataset.view === 'dashboard'));
        if (lastFocused && typeof lastFocused.focus === 'function') lastFocused.focus();
        lastFocused = null;
      });
    });

    return { openDialog };
  }

  return { initAccessibility, setupDialogFocusManagement };
}));
