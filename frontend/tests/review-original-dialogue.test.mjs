import assert from 'node:assert/strict';
import { test } from 'node:test';
import * as media from '../src/lib/sceneMedia.ts';

const film = {
  lang: 'en', sentence: 'Watch out!', source_type: 'drama', source_title: 'Elephants Dream · Blender Foundation',
  audio_url: '/media/clips/en-scene-clips/media/watch-out.mp3',
  source_meta: { source_url: 'https://orange.blender.org/blog/creative-commons-license-2/' },
};
const anime = {
  lang: 'ja', sentence: 'お電話です。', source_type: 'anime', source_title: '《こうしす！》第2话',
  audio_url: '/media/clips/anime-kosys/media/kosys-2-002.mp3',
  source_meta: { source_url: 'https://www.youtube.com/watch?v=zNln_gebc68', audio_source: '作品日语原声' },
};
const typed = { sentence: 'A different example.', audio_url: null, source_meta: {} };

test('recognize the original local film recordings and reject narration or unverified sources', () => {
  assert.equal(typeof media.originalDialogueLabel, 'function');
  assert.equal(media.originalDialogueLabel(film), '电影原声');
  assert.equal(media.originalDialogueLabel(anime), '动画原声');
  for (const e of [
    { ...anime, audio_url: null }, { ...anime, source_meta: { ...anime.source_meta, audio_source: '原创日语合成旁白' } },
    { ...anime, audio_url: '/media/private-clips/4/anime-kosys/media/kosys-2-002.mp3' },
    { ...anime, audio_url: '/media/clips/anime-kosys/media/../../other/file.mp3' },
    { ...film, source_title: 'Some other film' }, { ...film, source_meta: { source_url: 'https://example.org' } },
    { ...film, source_meta: { ...film.source_meta, audio_source: '英文合成旁白' } }, typed,
  ]) assert.equal(media.originalDialogueLabel(e), undefined);
});

test('review examples prefer recorded dialogue and keep film-specific decks within their work', () => {
  assert.equal(typeof media.reviewExample, 'function');
  assert.equal(media.reviewExample([typed, film]), film);
  assert.equal(media.reviewExample([typed, film], {id:'en-core', category:'exam'}), film);
  assert.equal(media.reviewExample([film, typed, anime], {id:'anime-kosys', category:'anime'}), anime);
  assert.equal(media.reviewExample([film, typed], {id:'anime-other', category:'anime'}), typed);
  const narration = { ...anime, audio_url:'/media/clips/anime-taro-train/media/taro.mp3',
    source_meta:{audio_source:'原创日语合成旁白'} };
  assert.equal(media.reviewExample([typed, anime, narration], {id:'anime-taro-train', category:'anime'}), narration);
  const privateLine = { ...narration, audio_url:'/media/private-clips/8/my-show/media/line.mp3' };
  assert.equal(media.reviewExample([typed, privateLine], {id:'my-show', category:'anime'}), privateLine);
  const filmOnly = { ...typed, video_url:'/media/clips/my-show/scene.mp4' };
  assert.equal(media.reviewExample([typed, filmOnly], {id:'my-show', category:'anime'}), filmOnly);
  const ownRecording = { ...typed, audio_url:'/media/clips/my-course/scene.mp3' };
  assert.equal(media.reviewExample([film, ownRecording], {id:'my-course', category:'basic'}), ownRecording);
  assert.equal(media.reviewExample([typed]), typed);
  assert.equal(media.reviewExample([], undefined), undefined);
});
