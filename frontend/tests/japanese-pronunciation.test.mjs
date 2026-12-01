import assert from 'node:assert/strict';
import { test } from 'node:test';
import { audio, textKey, urlKey } from '../src/lib/audio.ts';

test('word synthesis and button state distinguish Japanese homographs and reuse the selected reading', async () => {
  const sent = [], media = [];
  globalThis.Audio = class {
    constructor(url) { this.url=url; media.push(this); }
    async play() {} pause() { this.paused=true; } removeAttribute() {} load() {}
  };
  globalThis.window = {};
  globalThis.fetch = async (_, options) => {
    const body = JSON.parse(options.body); sent.push(body.text);
    return Response.json({ audio_url: `/local/${body.text}.mp3`, voice:'ja-JP-NanamiNeural' });
  };
  const word = '人気';
  assert.equal(textKey('市場','ja',undefined,' ｲﾁﾊﾞ '),textKey('市場','ja',undefined,'イチバ'));
  await audio.playText(word, 'ja', {reading:'ひとけ'});
  assert.equal(audio.getSnapshot().currentlyPlayingKey,textKey(word,'ja',undefined,'ひとけ'));
  assert.notEqual(textKey(word,'ja',undefined,'ひとけ'),textKey(word,'ja',undefined,'にんき'));
  await audio.playText(word, 'ja', {reading:'にんき'});
  await audio.playText(word, 'ja', {reading:'ひとけ'});
  assert.deepEqual(sent,['ひとけ','にんき']);
  assert.deepEqual(media.map(x=>x.url),['/local/ひとけ.mp3','/local/にんき.mp3','/local/ひとけ.mp3']);
  await audio.playUrl('/original.mp3',{reading:'ひとけ'});
  assert.equal(audio.getSnapshot().currentlyPlayingKey,urlKey('/original.mp3'));
  assert.equal(sent.length,2);
  audio.stop();
});

test('only a single kana reading is used; legacy words, sentences and English IPA use their source', async () => {
  const utterances = [], payloads = [];
  globalThis.window = {speechSynthesis:{getVoices:()=>[],speak:u=>utterances.push(u.text),cancel(){}}};
  globalThis.SpeechSynthesisUtterance = class {constructor(text){this.text=text;}};
  globalThis.fetch = async (_, options) => {
    payloads.push(JSON.parse(options.body).text);
    return Response.json({detail:'offline'}, {status:503});
  };
  for (const [source, lang, reading, expected] of [
    ['市場','ja','しじょう','しじょう'],['市場','ja','  ｲﾁﾊﾞ  ','イチバ'],
    ['明日','ja',undefined,'明日'],['言葉','ja','ことば（名詞）','言葉'],
    ['人影','ja','hitokage','人影'],['早口','ja','はやくち / はやぐち','早口'],
    ['空','ja','ー','空'],['初日です。','ja',undefined,'初日です。'],
    ['read','en','/riːd/','read'],['rear','en','リア','rear'],
  ]) {
    await audio.playText(source, lang, {reading});
    assert.equal(payloads.at(-1),expected);
    assert.equal(utterances.at(-1),expected);
    audio.stop();
  }
});
