import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { test } from 'node:test';

async function load(name) {
  const path = new URL(`../src/lib/${name}.ts`, import.meta.url);
  assert.ok(existsSync(path), `${name} implementation is missing`);
  return import(path.href);
}

test('API uses the backend query and multipart field names, and handles 204', async () => {
  const { words, searchExamples, packs, review, ai } = await load('api');
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([url, options]);
    return options.method === 'DELETE' ? new Response(null, { status: 204 }) : Response.json({});
  };
  await words.list({ deck_id: 'ja-core', lang: 'ja', source_type: 'anime', limit: 20 });
  await searchExamples({ q: '大丈夫 & OK' });
  await review.submit({ word_id: 8, rating: 4 });
  await ai.microStory({ word_ids: [8], lang: 'ja' });
  await packs.importPack(new File(['{}'], 'deck.json'));
  assert.equal(await words.delete(8), undefined);
  assert.equal(calls[0][0], '/api/words?deck_id=ja-core&lang=ja&source_type=anime&limit=20');
  assert.equal(new URL(calls[1][0], 'http://test').searchParams.get('q'), '大丈夫 & OK');
  assert.deepEqual(JSON.parse(calls[2][1].body), { word_id: 8, rating: 4 });
  assert.deepEqual(JSON.parse(calls[3][1].body), { word_ids: [8], lang: 'ja' });
  assert.equal(calls[4][1].body.get('file').name, 'deck.json');
  assert.equal(packs.exportPack('ja-core'), '/api/packs/export/ja-core');
});

test('NLP shares in-flight requests and allows retry after a failure', async () => {
  const { nlp } = await load('api');
  let calls = 0;
  globalThis.fetch = async () => ++calls === 1 ? Response.json({ detail: 'Unavailable' }, { status: 502 }) : Response.json({ tokens: [] });
  await assert.rejects(nlp.analyzeText('hello', 'en'), { status: 502 });
  await Promise.all([nlp.analyzeText('hello', 'en'), nlp.analyzeText('hello', 'en')]);
  await nlp.analyzeText('hello', 'en');
  assert.equal(calls, 2);
});

test('audio cancels stale playback and reuses cached URLs with new settings', async () => {
  const { audio, textKey } = await load('audio');
  const created = [];
  globalThis.Audio = class {
    constructor(url) { this.url = url; created.push(this); }
    async play() { this.paused = false; }
    pause() { this.paused = true; }
    removeAttribute() {}
    load() {}
  };
  globalThis.window = {};
  let release;
  let calls = 0;
  globalThis.fetch = async (_, options) => {
    calls++;
    const { text } = JSON.parse(options.body);
    if (text === 'slow') await new Promise((resolve) => { release = resolve; });
    return Response.json({ audio_url: `/media/${text}.mp3`, voice: 'voice', cached: false });
  };
  const slow = audio.playText('slow', 'en');
  assert.equal(audio.getSnapshot().loadingKey, textKey('slow', 'en'));
  await audio.playText('fast', 'en');
  release();
  await slow;
  assert.deepEqual(created.map(item => item.url), ['/media/fast.mp3']);
  await audio.playText('fast', 'en', { rate: 1.25, loop: true });
  assert.equal(calls, 2);
  assert.equal(created[0].paused, true);
  assert.equal(created[1].playbackRate, 1.25);
  assert.equal(created[1].loop, true);
  audio.stop();
  assert.equal(audio.getSnapshot().currentlyPlayingKey, null);
});

for (const status of [502, 507]) {
  test(`TTS ${status} uses browser speech and stops its loop on cancel`, async () => {
    const { audio, textKey } = await load('audio');
    const utterances = [];
    let canceled = 0;
    globalThis.window = { speechSynthesis: {
      getVoices: () => [], speak: utterance => utterances.push(utterance), cancel: () => { canceled++; },
    } };
    globalThis.SpeechSynthesisUtterance = class {
      constructor(text) { this.text = text; }
    };
    globalThis.fetch = async () => Response.json({ detail: 'Speech synthesis is unavailable' }, { status });
    await audio.playText('大丈夫', 'ja', { voice: 'ja-JP-KeitaNeural', rate: 0.75, loop: true });
    assert.equal(audio.getSnapshot().currentlyPlayingKey, textKey('大丈夫', 'ja', 'ja-JP-KeitaNeural'));
    assert.equal(utterances[0].lang, 'ja-JP');
    assert.equal(utterances[0].rate, 0.75);
    utterances[0].onend();
    assert.equal(utterances.length, 2);
    audio.stop();
    utterances[1].onend();
    assert.equal(canceled, 1);
    assert.equal(utterances.length, 2);
  });
}

test('image translation uploads JPEG with its longest side capped at 1280px and a 320px thumbnail', async () => {
  const { ai } = await load('api');
  const sizes = [];
  globalThis.Image = class {
    naturalWidth = 1440;
    naturalHeight = 2560;
    async decode() {}
  };
  globalThis.document = { createElement: () => ({
    getContext: () => ({ fillRect() {}, drawImage() {} }),
    toBlob(callback, type) { sizes.push([this.width, this.height]); callback(new Blob(['image'], { type })); },
  }) };
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/ai/translate-image');
    assert.equal(options.body.get('image').type, 'image/jpeg');
    assert.equal(options.body.get('thumbnail').type, 'image/jpeg');
    assert.equal(options.body.get('target_lang'), 'ja');
    return Response.json({ detected_lang: 'en' });
  };
  assert.deepEqual(await ai.translateImage(new File(['image'], 'portrait.png', { type: 'image/png' }), 'ja'), { detected_lang: 'en' });
  assert.deepEqual(sizes, [[720, 1280], [180, 320]]);
});

test('video examples precede text examples while keeping the original order of each group', async () => {
  const { videoExamplesFirst } = await load('sceneMedia');
  const examples = [{ id: 1 }, { id: 2, video_url: '/media/a.mp4' }, { id: 3, video_url: null }, { id: 4, video_url: '/media/b.mp4' }];
  assert.deepEqual(videoExamplesFirst(examples).map(e => e.id), [2, 4, 1, 3]);
  assert.deepEqual(examples.map(e => e.id), [1, 2, 3, 4]);
});

test('scene deck shortcuts match available nonempty scene decks', async () => {
  const { sceneClipDecks } = await load('sceneMedia');
  const decks = [{ id: 'en-scene-clips', word_count: 2 }, { id: 'ja-scene-clips', word_count: 0 }, { id: 'other', word_count: 10 }];
  assert.deepEqual(sceneClipDecks(decks), [decks[0]]);
  assert.deepEqual(sceneClipDecks([]), []);
});

test('attribution opens only absolute HTTPS links without embedded credentials', async () => {
  const { attributionUrl } = await load('sceneMedia');
  assert.equal(attributionUrl('https://creativecommons.org/licenses/by/4.0/'), 'https://creativecommons.org/licenses/by/4.0/');
  for (const input of [null, 17, {}, '//other.com/asset', 'not a URL', 'http://example.org', 'javascript:alert(0)', 'https://u:p@example.org/']) {
    assert.equal(attributionUrl(input), undefined);
  }
});

test('native scene playback interrupts audio, other clips and pending speech', async () => {
  const { audio } = await load('audio');
  let resolveSynthesis;
  let signal;
  globalThis.fetch = (_, options) => {
    signal = options.signal;
    return new Promise(resolve => { resolveSynthesis = resolve; });
  };
  const rendered = [];
  globalThis.Audio = class {
    constructor(url) { this.url = url; rendered.push(this); }
    async play() { this.paused = false; }
    pause() { this.paused = true; }
    removeAttribute() {}
    load() {}
  };
  const clip = () => ({ paused: false, playbackRate: 1, pause() { this.paused = true; } });
  const first = clip();
  const second = clip();
  assert.equal(typeof audio.startVideo, 'function', 'the audio coordinator should accept native video playback');
  const synthesis = audio.playText('pending scene sentence', 'en');
  audio.startVideo(first, 0.75);
  assert.equal(signal.aborted, true);
  resolveSynthesis(Response.json({ audio_url: '/media/canceled.mp3' }));
  await synthesis;
  assert.equal(rendered.length, 0);
  assert.equal(first.playbackRate, 0.75);
  audio.startVideo(second, 1);
  assert.equal(first.paused, true);
  audio.releaseVideo(first);
  audio.setRate(1.25);
  assert.equal(second.playbackRate, 1.25);
  await audio.playUrl('/media/scene-word.mp3');
  assert.equal(second.paused, true);
  const third = clip();
  audio.startVideo(third, 1);
  assert.equal(rendered[0].paused, true);
  audio.stop();
  assert.equal(third.paused, true);
});

test('official trailers need a public deck, a valid YouTube ID, a title and an HTTPS release page', async () => {
  const { officialVideosForDeck } = await load('sceneMedia');
  assert.equal(typeof officialVideosForDeck, 'function');
  const valid = { title: ' 主预告片 1 ', youtube_id: 'SSePdGrgYLA', source_url: 'https://nama-anaru.com/news/?article_id=71068' };
  const deck = { is_public: true, meta: { official_videos: [valid, { ...valid }, null, 3,
    { ...valid, youtube_id: '/embed/id00' }, { ...valid, youtube_id: 'nHiaLaCVxmg&autoplay=1' },
    { ...valid, title: '' }, { ...valid, source_url: 'javascript:void(0)' },
    { ...valid, title: '预告片 2', youtube_id: 'nHiaLaCVxmg' }] } };
  assert.deepEqual(officialVideosForDeck(deck), [
    { title: '主预告片 1', youtube_id: 'SSePdGrgYLA', source_url: valid.source_url },
    { title: '预告片 2', youtube_id: 'nHiaLaCVxmg', source_url: valid.source_url },
  ]);
  assert.deepEqual(officialVideosForDeck({ ...deck, is_public: false }), []);
  assert.deepEqual(officialVideosForDeck({ meta: deck.meta }), []);
  assert.deepEqual(officialVideosForDeck({ is_public: true, meta: { official_videos: 'invalid' } }), []);
});

test('keyed review requests keep their original payload and abort stalled network reads', async () => {
  const { review } = await load('api');
  const requests = [];
  globalThis.fetch = async (_url, options) => { requests.push(options); return Response.json({}); };
  const grade = { word_id: 9, rating: 3, request_id: 'same-answer' };
  await review.submit(grade);
  await review.submit(grade);
  assert.deepEqual(requests.map(request => JSON.parse(request.body)), [grade, grade]);
  for (const request of requests) assert.ok(request.signal instanceof AbortSignal);
});
