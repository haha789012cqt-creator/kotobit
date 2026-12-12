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

async function dictation() {
  const path = new URL('../src/arcade/alignTranscript.ts', import.meta.url);
  assert.ok(existsSync(path), 'Missing transcript alignment');
  return import(path.href);
}

test('dictation ignores typography but does not accept a different word order', async () => {
  const { compareLine } = await dictation();
  const score = compareLine('It’s not my fault, you know.', " IT'S  not my fault YOU know！", 'en');
  assert.equal(score.distance, 0);
  assert.equal(score.total, 6);
  assert.equal(compareLine('watch out', 'out watch', 'en').distance, 2);
  assert.equal(compareLine('a red box', 'ared box', 'en').distance, 2);
  assert.equal(compareLine('これはテストです！', 'これは てすと です', 'ja').distance, 0);
  assert.equal(compareLine('電車です。', '電卓です', 'ja').distance, 1);
});

test('one extra or missed word leaves every following match intact', async () => {
  const { compareLine } = await dictation();
  const gap = compareLine('I can see the stars', 'I see a stars', 'en');
  assert.deepEqual(gap.changes, [
    { position: 2, expected: 'can', heard: '' },
    { position: 4, expected: 'the', heard: 'a' },
  ]);
  assert.equal(gap.distance, 2);
  assert.deepEqual(
    compareLine('まだです。', 'まだまだです', 'ja').changes.map((c) => c.heard),
    ['ま', 'だ'],
  );
  assert.deepEqual(
    compareLine('Wait!', 'Wait Wait!', 'en').changes.map((c) => c.expected),
    [''],
  );
  assert.equal(compareLine('今日は', '...', 'ja').distance, 3);
});
