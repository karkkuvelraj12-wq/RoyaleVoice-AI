const { test } = require('node:test');
const assert = require('node:assert/strict');
const { parseDemoCommand, validateCommands } = require('../app.js');
test('example preserves order and shared command shape', () => {
  assert.deepEqual(parseDemoCommand('Drop Valkyrie in the middle, then Fireball the right bridge.'), [
    { card: 'Valkyrie', location: 'middle', action: 'deploy' },
    { card: 'Fireball', location: 'right bridge', action: 'deploy' }
  ]);
});
test('recognition aliases and center location are accepted', () => {
  assert.deepEqual(parseDemoCommand('Put night in the center'), [{ card: 'Knight', location: 'middle', action: 'deploy' }]);
});
test('ambiguous and negative instructions do not deploy', () => {
  for (const text of ['Do not drop Knight in the middle', 'Knight left or right', 'Valkyrie Knight middle', 'Fireball', '']) assert.throws(() => parseDemoCommand(text));
});
test('validates incoming integration payloads before execution', () => {
  for (const data of [null, {}, [], [{ card: 'Knight', location: 'anywhere', action: 'deploy' }], [{ card: 'Knight', location: 'middle', action: 'delete' }]]) assert.throws(() => validateCommands(data));
  assert.deepEqual(validateCommands([{ card: 'Knight', location: 'middle', action: 'deploy', extra: 'ignored' }]), [{ card: 'Knight', location: 'middle', action: 'deploy' }]);
});
