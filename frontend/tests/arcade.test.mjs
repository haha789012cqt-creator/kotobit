import test from 'node:test';
import assert from 'node:assert/strict';
import { rank } from '../src/arcade/model.ts';
import { dailyCards, choices } from '../src/arcade/practice.ts';

const cards = Array.from({ length: 24 }, (_, i) => ({
  id: i,
  text: 'word ' + i,
  audio: 'recording ' + (i % 14),
  meaning: 'meaning ' + i,
  zh: 'line ' + (i % 14),
}));

test('each level starts at zero and later ranks take 100 XP', () => {
  const limits = [0, 30, 80, 150, 240];
  assert.deepEqual(rank(30, limits), { level: 2, progress: 0, goal: 50 });
  assert.deepEqual(rank(368, limits), { level: 6, progress: 28, goal: 100 });
});
test('daily listening rotates on the study date without duplicate clips', () => {
  const day = dailyCards(cards, '2026-12-12');
  assert.deepEqual(day, dailyCards(cards, '2026-12-12'));
  assert.equal(new Set(day.map((card) => card.audio)).size, 5);
  assert.notDeepEqual(day, dailyCards(cards, '2026-12-13'));
  for (const word of day) {
    const opts = choices(cards, word, 'zh');
    assert.equal(opts.length, 4);
    assert.ok(opts.includes(word));
    assert.equal(new Set(opts.map((card) => card.zh)).size, 4);
  }
});
