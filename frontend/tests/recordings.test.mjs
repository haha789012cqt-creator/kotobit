import test from 'node:test';
import assert from 'node:assert/strict';
import { mediaUrls, recordingsFor } from '../src/lib/recordings.ts';
import { parseStudyLink } from '../src/lib/studyLinks.ts';

const base = { title: '旅途', kind: 'spoken', start: 4, end: 9, source_url: 'https://example.com/' };
const bilibili = { ...base, bvid: 'BV17F4m157Kg' };
const yt = { ...base, youtube_id: 'tR8YH0G67Rk' };

test('Bilibili first, no arbitrary iframe hosts or non-spoken matches', () => {
  const deck = {
    name: '《作品》精选词库',
    category: 'anime',
    is_public: true,
    meta: { recordings: { 旅: [yt, null, bilibili, { ...bilibili, kind: 'onscreen' }, { ...yt, start: -1 }] } },
  };
  const clips = recordingsFor(deck).get('旅');
  assert.equal(clips.length, 2);
  assert.equal(clips[0].work, '《作品》');
  const player = new URL(mediaUrls(clips[0]).frame);
  assert.equal(player.origin, 'https://player.bilibili.com');
  assert.equal(player.searchParams.get('t'), '4');
  assert.equal(player.searchParams.get('bvid'), bilibili.bvid);
  assert.equal(new URL(mediaUrls(clips[1]).frame).searchParams.get('end'), '9');
  assert.equal(recordingsFor({ ...deck, is_public: false }).size, 0);
  assert.equal(mediaUrls({ ...base, bvid: 'BV12&foo=bar' }), undefined);
  assert.equal(mediaUrls({ ...base, youtube_id: 'example.org/' }), undefined);
  assert.equal(mediaUrls({ ...bilibili, end: 3 }), undefined);
});

test('recording filters never reinterpret word or scene links', () => {
  for (const view of ['scenes', 'voices', 'bili']) {
    assert.deepEqual(parseStudyLink('#vocab?deck=work&view=' + view), { deck: 'work', view });
    assert.deepEqual(parseStudyLink('#vocab?deck=work&word=旅&view=' + view), { invalid: true });
  }
  assert.deepEqual(parseStudyLink('#vocab?deck=work&view=bili&view=voices'), { invalid: true });
});
