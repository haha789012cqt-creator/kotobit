import type { Deck, Example } from './api';

export function videoExamplesFirst(examples: Example[]) {
  return [...examples.filter(example => example.video_url), ...examples.filter(example => !example.video_url)];
}

export function sceneClipDecks(decks: Deck[]) {
  return decks.filter(deck => deck.word_count > 0 && (deck.id === 'en-scene-clips' || deck.id === 'ja-scene-clips'));
}

export function attributionUrl(value: unknown): string | undefined {
  if (typeof value !== 'string') return;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password) return url.href;
  } catch { /* Optional metadata from an imported pack. */ }
}

interface OfficialVideo {
  title: string;
  youtube_id: string;
  source_url: string;
}

export function officialVideosForDeck(deck: Deck): OfficialVideo[] {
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
      videos.push({ title: title.trim(), youtube_id, source_url: source });
    }
  }
  return videos;
}
