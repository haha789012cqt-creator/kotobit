import type { Deck, Example } from './api';

export function videoExamplesFirst(examples: Example[]) {
  return [...examples.filter(example => example.video_url), ...examples.filter(example => !example.video_url)];
}

export function sceneClipDecks(decks: Deck[]) {
  return decks.filter(deck => deck.word_count > 0 && (deck.id === 'en-scene-clips' || deck.id === 'ja-scene-clips'));
}

export function animeVideoDecks(decks: Deck[]) {
  return decks.filter(deck => deck.is_public && deck.category === 'anime' && deck.word_count > 0
    && (deck.meta?.has_local_video === true || officialVideosForDeck(deck).length > 0));
}

export function attributionUrl(value: unknown): string | undefined {
  if (typeof value !== 'string') return;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password) return url.href;
  } catch { /* Optional metadata from an imported pack. */ }
}

export interface OfficialCue {
  word: string;
  start: number;
  end: number;
  kind?: 'spoken' | 'onscreen';
}

interface OfficialVideo {
  title: string;
  youtube_id: string;
  source_url: string;
  cues?: OfficialCue[];
}

function cuesForWord(entries: Deck['meta'][string] | undefined, word?: string): OfficialCue[] {
  if (!word || !Array.isArray(entries)) return [];
  const cues: OfficialCue[] = [];
  const seen = new Set<string>();
  for (const entry of entries) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry) || entry.word !== word) continue;
    const { start, end, kind } = entry;
    if (typeof start !== 'number' || typeof end !== 'number' || !Number.isFinite(start) || !Number.isFinite(end)
        || start < 0 || end <= start || end > Number.MAX_SAFE_INTEGER) continue;
    if (kind !== undefined && kind !== 'spoken' && kind !== 'onscreen') continue;
    const first = Math.floor(start);
    const last = Math.ceil(end);
    const key = `${first}/${last}/${kind ?? ''}`;
    if (seen.has(key)) continue;
    seen.add(key);
    cues.push({ word, start: first, end: last, ...(kind ? { kind } : {}) });
  }
  return cues;
}

export function officialVideosForDeck(deck: Deck, word?: string): OfficialVideo[] {
  const entries = deck.meta?.official_videos;
  if (!deck.is_public || !Array.isArray(entries)) return [];
  const videos: OfficialVideo[] = [];
  const seen = new Set<string>();
  for (const entry of entries) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) continue;
    const { title, youtube_id, source_url } = entry;
    if (typeof title !== 'string' || !title.trim() || typeof youtube_id !== 'string'
        || !/^[A-Za-z0-9_-]{11}$/.test(youtube_id) || seen.has(youtube_id)) continue;
    const source = attributionUrl(source_url);
    if (source) {
      seen.add(youtube_id);
      const cues = cuesForWord(entry.cues, word);
      const video: OfficialVideo = { title: title.trim(), youtube_id, source_url: source };
      if (cues.length) video.cues = cues;
      videos.push(video);
    }
  }
  return videos;
}
