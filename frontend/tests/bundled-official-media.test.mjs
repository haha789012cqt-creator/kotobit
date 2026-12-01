import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { officialVideosForDeck } from '../src/lib/sceneMedia.ts';

function linkedYouTubeId(source) {
  const url = new URL(source);
  if (url.hostname === 'youtu.be') return url.pathname.split('/')[1];
  if (!/(^|\.)youtube(?:-nocookie)?\.com$/.test(url.hostname)) return;
  if (url.pathname === '/watch') return url.searchParams.get('v');
  return /^\/(?:embed|shorts|live)\/([^/]+)/.exec(url.pathname)?.[1];
}

function checkPack({ deck, words }, episodeNumbers = new Map()) {
  const entries = deck.meta.official_videos;
  const terms = new Set(words.map(word => word.text));
  const visible = officialVideosForDeck({ ...deck, is_public: true }, { allWords: true });
  assert.ok(Array.isArray(entries), deck.id + ': official_videos must be a list');
  const seen = new Map();
  for (const [index, entry] of entries.entries()) {
    const id = entry?.youtube_id;
    const label = deck.id + ' video #' + (index + 1) + ' (' + id + ')';
    if (seen.has(id)) {
      const prior = seen.get(id);
      const conflict = prior.source_url !== entry.source_url
        || (prior.episode !== undefined && entry.episode !== undefined && prior.episode !== entry.episode);
      assert.fail(label + (conflict ? ': conflicting video' : ': duplicate video') + ' ID within this deck');
    }
    const parsed = visible.find(video => video.youtube_id === id);
    assert.ok(parsed, label + ' was filtered by the player');
    seen.set(id, entry);
    const linkedId = linkedYouTubeId(parsed.source_url);
    if (linkedId != null) assert.equal(linkedId, id, label + ': source URL identifies another video');

    if (entry.episode !== undefined) {
      assert.equal(parsed.episode, entry.episode, label + ': invalid episode');
      if (episodeNumbers.has(id)) assert.equal(parsed.episode, episodeNumbers.get(id), label + ': conflicting episode numbers');
      episodeNumbers.set(id, parsed.episode);
    }
    if (entry.group !== undefined) assert.equal(parsed.group, entry.group, label + ': invalid group');
    for (const key of ['cues', 'profile_words']) {
      if (entry[key] === undefined) continue;
      assert.ok(Array.isArray(entry[key]), label + ': ' + key + ' must be a list');
      const items = parsed[key] ?? [];
      assert.equal(items.length, entry[key].length, label + ': player filtered or merged ' + key);
      for (const item of items) {
        const word = key === 'cues' ? item.word : item;
        assert.ok(terms.has(word), label + ': ' + key + ' references missing word ' + word);
      }
    }
  }
}

const video = {
  youtube_id: 'a1B2c3D4e5F', title: 'Trailer', source_url: 'https://example.org/film',
  cues: [{ word: '議題', start: 2.5, end: 6.5, kind: 'spoken' }],
};

function fixture(official_videos, terms = ['議題']) {
  return { deck: { id: 'meeting', meta: { official_videos } }, words: terms.map(text => ({ text })) };
}

test('pack audit reports filtered entries and links that have no matching word card', () => {
  assert.throws(() => checkPack(fixture([{ ...video, youtube_id: 'bad' }])), /meeting.*video/);
  assert.throws(() => checkPack(fixture([{ ...video, cues: [{ word: '議題', start: 9, end: 3 }] }])), /cues/);
  assert.throws(() => checkPack(fixture([{ ...video, cues: [...video.cues, ...video.cues] }])), /cues/);
  assert.throws(() => checkPack(fixture([{ ...video, group: 'character', profile_words: ['書記'] }])), /書記/);
  assert.throws(() => checkPack(fixture([{ ...video, group: 'character', profile_words: ['議題', '議題'] }])), /profile_words/);
  assert.throws(() => checkPack(fixture([video], ['弁当'])), /議題/);
});

test('pack audit distinguishes ID collisions from reuse in separately curated decks', () => {
  assert.throws(() => checkPack(fixture([video, video])), /duplicate video/);
  assert.throws(() => checkPack(fixture([video, { ...video, source_url: 'https://example.org/another-film' }])), /conflicting video/);
  assert.throws(() => checkPack(fixture([{ ...video, source_url: 'https://youtu.be/x1Y2z3A4b5C' }])), /source URL/);

  const episodes = new Map();
  checkPack(fixture([{ ...video, episode: 1 }]), episodes);
  checkPack(fixture([{ ...video, title: 'Meeting vocabulary', group: 'character', cues: [], profile_words: ['書記'] }], ['書記']), episodes);
  assert.throws(() => checkPack(fixture([{ ...video, episode: 2 }]), episodes), /conflicting episode numbers/);
});

test('the player exposes the official previews and word links in the bundled JSON packs', async () => {
  const folder = new URL('../../packs/', import.meta.url);
  const episodes = new Map();
  let count = 0;
  for (const name of await readdir(folder)) {
    if (!name.endsWith('.json')) continue;
    const pack = JSON.parse(await readFile(new URL(name, folder), 'utf8'));
    if (pack.deck?.meta?.official_videos === undefined) continue;
    checkPack(pack, episodes);
    count += pack.deck.meta.official_videos.length;
  }
  assert.ok(count > 0, 'No bundled official videos found');
});
