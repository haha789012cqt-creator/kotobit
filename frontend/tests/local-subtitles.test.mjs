import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { test } from 'node:test';

async function subtitles() {
  const path = new URL('../src/lib/localSubtitles.ts', import.meta.url);
  assert.ok(existsSync(path), 'local subtitle reader is missing');
  return import(path.href);
}

test('reads BOM, SRT numbers, WebVTT settings, notes and multiline text safely', async () => {
  const { parseSubtitles } = await subtitles();
  const srt = '\uFEFF1\r\n00:00:01,000 --> 00:00:03,500\r\n一行\r\n二行\r\n\r\n2\r\n00:00:02,000 --> 00:00:02,900\r\n重なり';
  assert.deepEqual(parseSubtitles(srt).cues.map(({start,end,text}) => [start,end,text]), [[1,3.5,'一行\n二行'],[2,2.9,'重なり']]);
  const vtt = 'WEBVTT\n\nNOTE caption notes\n00:00.000 --> 00:04.000\nIgnore\n\nSTYLE\n::cue {color:red}\n\nid-v1\n00:03.000 --> 00:05.120 align:start\n<v Speaker><i>Tea &amp; rice</i></v>\n&lt;3';
  assert.equal(parseSubtitles(vtt).cues[0].text, 'Tea & rice\n<3');
});

test('skips malformed timings, sorts valid cues and resolves nested overlaps and gaps', async () => {
  const { parseSubtitles, subtitlePosition } = await subtitles();
  const data = ['3\n00:00:05,000 --> 00:00:06,000\nC','1\n00:00:01,000 --> 00:00:04,000\nA',
    '2\n00:00:02,000 --> 00:00:03,000\nB','4\n00:01:70,000 --> 00:01:71,000\nBad',
    '5\n00:00:11,000 --> 00:00:10,000\nBad'].join('\n\n');
  const track = parseSubtitles(data);
  assert.equal(track.skipped, 2);
  for (const [time, active, next] of [[0,[],0],[2,[0,1],2],[3,[0],2],[4,[],2],[6,[],3]]) {
    assert.deepEqual(subtitlePosition(track, time), { active, next });
  }
  assert.throws(() => parseSubtitles('nonsense'));
});

test('decodes UTF-8 and BOM-tagged UTF-16 and reports unsupported encoded input', async () => {
  const { decodeSubtitles } = await subtitles();
  assert.equal(decodeSubtitles(new TextEncoder().encode('日本語').buffer), '日本語');
  assert.equal(decodeSubtitles(Uint8Array.from([0xfe,0xff,0x30,0x42]).buffer), 'あ');
  assert.equal(decodeSubtitles(Uint8Array.from([0xff,0xfe,0x42,0x30]).buffer), 'あ');
  assert.throws(() => decodeSubtitles(Uint8Array.from([0xff,0xee]).buffer), /UTF/);
});

test('native fullscreen captions escape literal markup and preserve millisecond timing', async () => {
  const { parseSubtitles, toWebVtt } = await subtitles();
  const { cues } = parseSubtitles('1\n01:02:03,045 --> 01:02:04,120\n<img src=private> & tea');
  assert.match(toWebVtt(cues), /01:02:03\.045 --> 01:02:04\.120\n&lt;img src=private&gt; &amp; tea/);
  assert.deepEqual(parseSubtitles(toWebVtt(cues)).cues, cues);
});

test('finds cues in a full-length 20,000-line subtitle file', async () => {
  const { parseSubtitles, subtitlePosition } = await subtitles();
  const stamp = n => [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60].map(x => String(x).padStart(2,'0')).join(':') + '.000';
  const input = Array.from({length: 20000}, (_, i) => `${stamp(i)} --> ${stamp(i+1)}\nline ${i}`).join('\n\n');
  const track = parseSubtitles(input);
  assert.equal(track.cues.length,20000);
  assert.deepEqual(subtitlePosition(track, 18999.5), {active:[18999],next:19000});
});
