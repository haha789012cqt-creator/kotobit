import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { parseSubtitles } from '../src/lib/localSubtitles.ts';

function checkEpisode(episode, tracks) {
  const clocks = {};
  for (const [field, vtt] of Object.entries(tracks)) {
    const label = episode.id + ' ' + field;
    assert.match(vtt, /^\uFEFF?WEBVTT(?:[ \t\r\n]|$)/, label + ': missing WebVTT header');
    const { cues, skipped } = parseSubtitles(vtt);
    assert.equal(skipped, 0, label + ': parser skipped a cue');
    clocks[field] = cues.map(({ start, end }) => {
      const ms = [Math.round(start * 1000), Math.round(end * 1000)];
      assert.ok(0 <= ms[0] && ms[0] < ms[1] && ms[1] <= episode.duration_ms,
        label + ': cue outside duration at ' + ms.join('–') + ' ms');
      return ms;
    });
    if (field === 'captions') {
      const expected = [...episode.cues].sort((a, b) => a.start_ms - b.start_ms);
      assert.deepEqual(cues.map((cue, i) => [...clocks[field][i], cue.text]),
        expected.map(cue => [cue.start_ms, cue.end_ms, cue.sentence + '\n' + cue.translation_zh]),
        label + ': subtitle and manifest study cues differ');
    }
  }
  assert.ok(clocks.captions, episode.id + ': missing study track');
  if (clocks.japanese_captions && clocks.chinese_captions) {
    assert.deepEqual(clocks.japanese_captions, clocks.chinese_captions,
      episode.id + ': paired tracks have different timelines');
  }
}

const timing = '00:00:01.010 --> 00:00:04.002';
const study = 'WEBVTT\n\n' + timing + '\nおはよう。\n早上好。\n';
const ja = 'WEBVTT\n\n' + timing + '\nおはよう。\n\n00:00:02.000 --> 00:00:03.000\nどうも。\n';
const zh = ja.replace('おはよう。', '早上好。').replace('どうも。', '你好。');
const episode = {
  id: 'greetings', duration_ms: 4200,
  cues: [{ start_ms: 1010, end_ms: 4002, sentence: 'おはよう。', translation_zh: '早上好。' }],
};

test('episode audit detects stale translations, shifted clocks and silently skipped cues', () => {
  assert.throws(() => checkEpisode(episode, { captions: study.replace('早上好。', '再见。') }), /study cues/);
  assert.throws(() => checkEpisode(episode, { captions: study.replace('01.010', '01.000') }), /study cues/);
  assert.throws(() => checkEpisode(episode, { captions: study + '\nbroken block\n' }), /skipped/);
  assert.throws(() => checkEpisode(episode, { captions: study, japanese_captions: ja.replace('04.002', '05.200') }), /duration/);
});

test('paired subtitle tracks can overlap but must keep matching cue times', () => {
  checkEpisode(episode, { captions: study, japanese_captions: ja, chinese_captions: zh });
  assert.throws(() => checkEpisode(episode, {
    captions: study, japanese_captions: ja, chinese_captions: zh.replace('02.000', '02.001'),
  }), /paired tracks/);
});

test('published episode subtitles agree with the learning windows and each other', async () => {
  const root = new URL('../../packs/series/', import.meta.url);
  let count = 0;
  for (const folder of await readdir(root, { withFileTypes: true })) {
    if (!folder.isDirectory()) continue;
    const series = new URL(folder.name + '/', root);
    const episodes = JSON.parse(await readFile(new URL('episodes.json', series), 'utf8'));
    for (const episode of episodes) {
      const tracks = {};
      for (const field of ['captions', 'japanese_captions', 'chinese_captions']) {
        if (episode[field]) tracks[field] = await readFile(new URL(episode[field], series), 'utf8');
      }
      checkEpisode(episode, tracks);
      count++;
    }
  }
  assert.ok(count > 0, 'No published episodes found');
});
