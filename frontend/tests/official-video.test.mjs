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

test('the trailer word index includes each documented term once across official videos', async () => {
  const { officialCueWords } = await import('../src/lib/sceneMedia.ts');
  assert.equal(typeof officialCueWords, 'function');
  const v = {title: 'Fixture', youtube_id: 'a1B2c3D4e5F', source_url: 'https://example.org/work',
    cues: [{word: '甲', start: 0, end: 1}, {word: '乙', start: 1, end: 2, kind: 'onscreen'},
      {word: '', start: 0, end: 1}, {word: '无效时间', start: -1, end: 1}]};
  const deck = {is_public:true, meta:{official_videos:[v,{...v, youtube_id:'g1H2i3J4k5L', cues:[
    {word:'甲', start:8, end:10}, {word:'丙', start:2, end:5}]}]}};
  const videos = officialVideosForDeck(deck, { allWords: true });
  assert.deepEqual(officialCueWords(videos), ['甲','乙','丙']);
});

test('only show episode previews that contain the selected vocabulary until expanded', async () => {
  const { officialVideosForDeck, previewsForWord } = await import('../src/lib/sceneMedia.ts');
  const trailers = [
    { title: '主预告', youtube_id: 'a1B2c3D4e5F', source_url: 'https://example.org/main' },
    { title: '第 5 集', episode: 5, youtube_id: 'g1H2i3J4k5L', source_url: 'https://example.org/5',
      cues: [{ word: '生徒会', start: 12, end: 15, kind: 'spoken' }] },
    { title: '第 6 集', episode: 6, youtube_id: 'h1H2i3J4k5L', source_url: 'https://example.org/6',
      cues: [{ word: '議題', start: 8, end: 12, kind: 'spoken' }] },
  ];
  const videos = officialVideosForDeck({is_public: true, meta: {official_videos: trailers}}, {allWords: true});
  assert.deepEqual(previewsForWord(videos, '生徒会').map(v => v.title), ['主预告', '第 5 集']);
  assert.deepEqual(previewsForWord(videos, '').map(v => v.title), ['主预告']);
});

test('anime cards distinguish the work soundtrack, added narration and thematic practice', async () => {
  const { animeExampleLabel } = await import('../src/lib/sceneMedia.ts');
  const card = (meta, video_url = null, source_type = 'anime') => ({source_type, source_meta: meta, video_url});
  assert.equal(animeExampleLabel(card({context_style:'dialogue_passage'})), '作品主题例句');
  assert.equal(animeExampleLabel(card({context_style:'original_learning_example'})), '原创学习例句');
  assert.equal(animeExampleLabel(card({audio_source:'作品日语原声'}, '/media/example.mp4')), '动画原声');
  assert.equal(animeExampleLabel(card({audio_source:'原创日语合成旁白，原片无声'}, '/media/example.mp4')), '动画画面 · 合成旁白');
  assert.equal(animeExampleLabel(card({context_style:'dialogue_passage'}, null, 'real_life')), undefined);
});

test('character profile terms lead to their own preview without becoming timed dialogue', async () => {
  const {officialVideosForDeck, previewsForWord, officialCueWords} = await import('../src/lib/sceneMedia.ts');
  const deck = {is_public:true, meta:{official_videos:[{title:'角色预告 · 水之江梅', youtube_id:'uhVuFcGyh9E',
    source_url:'https://nama-anaru.com/news/?article_id=70765', group:'character', profile_words:['書記','書記','',9,'国語'] }]}};
  const videos = officialVideosForDeck(deck,{allWords:true});
  assert.deepEqual(videos[0].profile_words, ['書記','国語']);
  assert.deepEqual(previewsForWord(videos,'数学'), []);
  assert.equal(previewsForWord(videos,'書記')[0].youtube_id, 'uhVuFcGyh9E');
  assert.deepEqual(officialCueWords(videos), []);
});

test('same-work videos are first and a linked clip is selected only from that work', async () => {
  const {videoExamplesFirst} = await import('../src/lib/sceneMedia.ts');
  const examples = [ {id:1}, {id:2,video_url:'/media/clips/other/media/scene.mp4'},
    {id:3,video_url:'/media/clips/target/media/first.mp4'}, {id:4,video_url:'/media/clips/target/media/second.mp4'} ];
  assert.deepEqual(videoExamplesFirst(examples,'target',4).map(x=>x.id),[4,3,2,1]);
  assert.deepEqual(videoExamplesFirst(examples,'target',2).map(x=>x.id),[3,4,2,1]);
});

test('a private deck prefers its owner-scoped clip, never another account path', async () => {
  const {videoExamplesFirst} = await import('../src/lib/sceneMedia.ts');
  const rows=[{id:1,video_url:'/media/private-clips/8/my-film/share.mp4'},
    {id:2,video_url:'/media/private-clips/7/my-film/a.mp4'}, {id:3,video_url:'/media/private-clips/7/my-film/b.mp4'}];
  assert.deepEqual(videoExamplesFirst(rows,'my-film',3,7).map(x=>x.id),[3,2,1]);
});
