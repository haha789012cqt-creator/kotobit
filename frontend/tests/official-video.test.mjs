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

test('anime discovery shows public works with a local clip or a usable official video', async () => {
  const { animeVideoDecks } = await import('../src/lib/sceneMedia.ts');
  assert.equal(typeof animeVideoDecks, 'function');
  const common = { lang: 'ja', category: 'anime', is_public: true, word_count: 3 };
  const trailer = { title: '预告', youtube_id: 'a1B2c3D4e5F', source_url: 'https://example.org/film' };
  const official = { ...common, id: 'trailer', meta: { official_videos: [trailer] } };
  const local = { ...common, id: 'clip', meta: { has_local_video: true } };
  const invalid = [
    { ...local, is_public: false }, { ...local, category: 'real_life' }, { ...local, word_count: 0 },
    { ...local, meta: { has_local_video: 'true' } }, { ...local, meta: {} },
    { ...official, meta: { official_videos: [{ ...trailer, youtube_id: 'invalid' }] } },
  ];
  assert.deepEqual(animeVideoDecks([official, ...invalid, local]), [official, local]);
  assert.deepEqual(animeVideoDecks(invalid), []);
});
