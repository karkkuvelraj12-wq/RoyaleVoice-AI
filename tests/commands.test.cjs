const { test } = require('node:test');
const assert = require('node:assert/strict');
const { parseDemoCommand, validateCommands, CARD_CATALOG, LOCATIONS } = require('../app.js');

test('all canonical cards and arena locations parse cleanly', () => {
  for (const card of Object.keys(CARD_CATALOG)) {
    for (const loc of Object.keys(LOCATIONS)) {
      assert.deepEqual(parseDemoCommand(`Drop ${card} ${loc}`), [
        { card, location: loc, action: 'deploy' }
      ]);
    }
  }
});

test('example preserves order and shared command shape', () => {
  assert.deepEqual(parseDemoCommand('Drop Valkyrie in the middle, then Fireball the right bridge.'), [
    { card: 'Valkyrie', location: 'middle', action: 'deploy' },
    { card: 'Fireball', location: 'right bridge', action: 'deploy' }
  ]);
});

test('recognition aliases and center location are accepted', () => {
  assert.deepEqual(parseDemoCommand('Put night in the center'), [
    { card: 'Knight', location: 'middle', action: 'deploy' }
  ]);
  assert.deepEqual(parseDemoCommand('Mini pekka behind'), [
    { card: 'Mini P.E.K.K.A.', location: 'back', action: 'deploy' }
  ]);
});

test('ambiguous, conflicting, and negative instructions do not deploy', () => {
  for (const text of [
    'Do not drop Knight in the middle',
    'Knight left or right',
    'Knight left right',
    'Valkyrie Knight middle',
    'Fireball',
    ''
  ]) {
    assert.throws(() => parseDemoCommand(text));
  }
});

test('validates incoming integration payloads before execution', () => {
  for (const data of [
    null,
    {},
    [],
    [{ card: 'Knight', location: 'anywhere', action: 'deploy' }],
    [{ card: 'Knight', location: 'middle', action: 'delete' }]
  ]) {
    assert.throws(() => validateCommands(data));
  }
  assert.deepEqual(
    validateCommands([{ card: 'Knight', location: 'middle', action: 'deploy', extra: 'ignored' }]),
    [{ card: 'Knight', location: 'middle', action: 'deploy' }]
  );
});
