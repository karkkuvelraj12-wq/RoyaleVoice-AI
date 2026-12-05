(function (root, factory) {
  const catalogMod = typeof require === 'function'
    ? require('./catalog.js')
    : (root.RoyaleVoiceModules && root.RoyaleVoiceModules.catalog);
  const exported = factory(catalogMod);
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  root.RoyaleVoiceModules = root.RoyaleVoiceModules || {};
  root.RoyaleVoiceModules.parser = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function ({ CARD_CATALOG, LOCATIONS, LOCATION_ALIAS_MAP }) {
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

  const SUPPORTED_BRIDGE_EVENTS = new Set([
    'status',
    'vision',
    'vision_preview',
    'voice',
    'action_result',
    'error',
    'pong'
  ]);

  function validateIncomingBridgeMessage(raw) {
    const message = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (!message || typeof message !== 'object' || !SUPPORTED_BRIDGE_EVENTS.has(message.type)) {
      throw new Error('Unsupported bridge event payload.');
    }
    return message;
  }

  return { parseDemoCommand, validateCommands, validateIncomingBridgeMessage, SUPPORTED_BRIDGE_EVENTS };
}));
