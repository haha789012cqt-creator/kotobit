import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import test from 'node:test';

async function radio() {
  const path = new URL('../src/arcade/playlist.ts', import.meta.url);
  assert.ok(existsSync(path), 'Missing radio playlist');
  return import(path.href);
}

test('each recording only plays once, but even shared clips keep all of their words', async () => {
  const { tracksFor } = await radio();
  const deck = [
    { id: 1, audio: 'a', saved: false },
    { id: 2, audio: 'b', saved: false },
    { id: 3, audio: 'a', saved: true },
    { id: 4, audio: 'c', saved: false },
  ];
  const result = (scope) => tracksFor(deck, scope, [3, 4]).map((group) => group.map((w) => w.id));
  assert.deepEqual(result('all'), [[1, 3], [2], [4]]);
  assert.deepEqual(result('missed'), [[3], [4]]);
  assert.deepEqual(result('saved'), [[3]]);
});

test('recording length and playback rate determine the time to repeat aloud', async () => {
  const { shadowDelay } = await radio();
  assert.equal(shadowDelay(3, 0.75), 4000);
  assert.equal(shadowDelay(0.4, 1.25), 1500);
  assert.equal(shadowDelay(NaN, 1), 3000);
  assert.equal(shadowDelay(90, 1), 15000);
});
