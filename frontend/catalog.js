(function (root, factory) {
  const exported = factory(typeof require === 'function' ? require('../shared/catalog.json') : null);
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  root.RoyaleVoiceModules = root.RoyaleVoiceModules || {};
  root.RoyaleVoiceModules.catalog = exported;
}(typeof globalThis !== 'undefined' ? globalThis : this, function (loadedCatalog) {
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

  const catalog = loadedCatalog && loadedCatalog.cards && loadedCatalog.locations ? loadedCatalog : FALLBACK_CATALOG;
  const CARD_CATALOG = { ...catalog.cards };
  const LOCATIONS = Object.fromEntries(
    Object.entries(catalog.locations).map(([name, spec]) => [name, spec.svg])
  );
  const LOCATION_ALIAS_MAP = {};
  for (const [locName, spec] of Object.entries(catalog.locations)) {
    LOCATION_ALIAS_MAP[locName.toLowerCase()] = locName;
    for (const alias of spec.aliases || []) {
      LOCATION_ALIAS_MAP[alias.toLowerCase()] = locName;
    }
  }

  function applySharedCatalog(remoteCatalog) {
    if (!remoteCatalog || !remoteCatalog.cards || !remoteCatalog.locations) return false;
    Object.assign(CARD_CATALOG, remoteCatalog.cards);
    for (const [locName, spec] of Object.entries(remoteCatalog.locations)) {
      LOCATIONS[locName] = spec.svg;
      LOCATION_ALIAS_MAP[locName.toLowerCase()] = locName;
      for (const alias of spec.aliases || []) {
        LOCATION_ALIAS_MAP[alias.toLowerCase()] = locName;
      }
    }
    return true;
  }

  return { CARD_CATALOG, LOCATIONS, LOCATION_ALIAS_MAP, applySharedCatalog };
}));
