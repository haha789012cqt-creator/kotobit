import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';

async function journal() {
  const path = new URL('../src/today/travel.ts', import.meta.url);
  assert.ok(fs.existsSync(path), 'Missing island schedule');
  return import(path.href);
}

test('the same seven islands are available across a year boundary and device time zones', async () => {
  const { stampIndex, weekDates } = await journal();
  const days = weekDates('2027-01-02');
  assert.equal(days[0], '2026-12-27');
  assert.equal(days[6], '2027-01-02');
  assert.equal(new Set(days.map(stampIndex)).size, 7);
  assert.equal(stampIndex(days[0]), stampIndex('2027-01-03'));
});

test('reply choices have unique answers and no ambiguous homographs', async () => {
  const { replyOptions } = await journal();
  const card = {
    id: 1,
    text: 'On',
    meaning_zh: '开始',
    distractors: [
      { text: 'on', meaning_zh: '继续' },
      { text: 'start', meaning_zh: '开始 ' },
      { text: 'close', meaning_zh: '关' },
      { text: 'close', meaning_zh: '关闭' },
      { text: 'after', meaning_zh: '之后' },
    ],
  };
  assert.deepEqual(replyOptions(card).sort(), ['On', 'after', 'close']);
  assert.deepEqual(replyOptions({ ...card, distractors: [] }), ['On']);
});
