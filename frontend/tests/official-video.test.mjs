import assert from 'node:assert/strict';
import { test } from 'node:test';
import { officialVideosForDeck } from '../src/lib/sceneMedia.ts';

test('official trailer cues bind only to the exact selected word and valid media times', () => {
  const spoken = { word: '甲', start: 3.4, end: 6.1, kind: 'spoken' };
  const screen = { word: '甲', start: 0, end: 1, kind: 'onscreen' };
  const cue = { word: '甲', start: 11, end: 13 };
  const invalid = [
    null, {}, { ...cue, word: '甲板' }, { ...cue, start: -1 }, { ...cue, start: '9' },
    { ...cue, end: cue.start }, { ...cue, end: 2 }, { ...cue, end: Infinity },
    { ...cue, end: Number.MAX_SAFE_INTEGER + 1 }, { ...cue, kind: 'maybe' },
  ];
  const deck = { is_public: true, meta: { official_videos: [{
    title: 'Fixture trailer', youtube_id: 'a1B2c3D4e5F', source_url: 'https://example.org/film',
    cues: [spoken, screen, cue, { ...screen }, ...invalid],
  }] } };
  const cues = officialVideosForDeck(deck, '甲')[0].cues;
  assert.deepEqual(cues, [{ ...spoken, start: 3, end: 7 }, screen, cue]);
  for (const word of [undefined, '', '甲虫']) {
    const videos = officialVideosForDeck(deck, word);
    assert.equal(videos.length, 1);
    assert.equal(videos[0].cues?.length ?? 0, 0);
  }
});
