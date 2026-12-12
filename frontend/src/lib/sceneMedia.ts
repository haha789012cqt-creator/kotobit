import type { Deck, Example } from './api';

export function originalDialogueLabel(example: Example): '动画原声' | '电影原声' | undefined {
  if (!example.audio_url || !example.sentence.trim()) return;
  const { source_url, audio_source } = example.source_meta;
  if (example.lang === 'ja' && example.source_type === 'anime' && audio_source === '作品日语原声'
      && example.source_title.startsWith('《こうしす！》') && attributionUrl(source_url)
      && /^\/media\/clips\/anime-kosys\/media\/[\w-]+\.mp3$/.test(example.audio_url)) return '动画原声';
  if (example.lang !== 'en' || example.source_type !== 'drama' || audio_source
      || !/^\/media\/clips\/en-scene-clips\/media\/[\w-]+\.mp3$/.test(example.audio_url)) return;
  if ((example.source_title.startsWith('Tears of Steel ·') && source_url === 'https://mango.blender.org/sharing/')
      || (example.source_title.startsWith('Elephants Dream ·') && source_url === 'https://orange.blender.org/blog/creative-commons-license-2/')) {
    return '电影原声';
  }
}

export function reviewExample(examples: Example[], deck?: Pick<Deck, 'id' | 'category'>): Example | undefined {
  if (deck) {
    const belongsToDeck = (url: string | null) =>
      url?.match(/^\/media\/(?:clips|private-clips\/\d+)\/([^/]+)\//)?.[1] === deck.id;
    const own = examples.filter(example => belongsToDeck(example.audio_url) || belongsToDeck(example.video_url));
    if (own.length) return own.find(originalDialogueLabel) ?? own.find(example => example.audio_url) ?? own[0];
    const study = examples.find(example => example.source_meta?.exam_deck === deck.id);
    if (study) return study;
    if (deck.category === 'anime' || deck.id === 'en-scene-clips' || deck.id === 'ja-scene-clips') {
      return examples.find(example => !example.audio_url && !example.video_url);
    }
  }
  return examples.find(originalDialogueLabel) ?? examples[0];
}

export function videoExamplesFirst(examples: Example[], deckId?: string, preferredId?: number, ownerId?: number) {
  const root = ownerId === undefined ? 'clips' : `private-clips/${ownerId}`;
  const ownPrefix = deckId ? `/media/${root}/${deckId}/` : undefined;
  const inWork = (example: Example) => Boolean(
    (ownPrefix && example.video_url?.startsWith(ownPrefix)) ||
    (deckId && example.source_meta?.exam_deck === deckId),
  );
  const owned = examples.filter(inWork);
  return [
    ...owned.filter(example => example.id === preferredId),
    ...owned.filter(example => example.id !== preferredId),
    ...examples.filter(example => example.video_url && !inWork(example)),
    ...examples.filter(example => !example.video_url && !inWork(example)),
  ];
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
  group?: 'character';
  profile_words?: string[];
  episode?: number;
  title: string;
  youtube_id: string;
  source_url: string;
  cues?: OfficialCue[];
}

type CueSelection = string | { allWords: true };

function selectCues(entries: Deck['meta'][string] | undefined, selection?: CueSelection): OfficialCue[] {
  if (!selection || !Array.isArray(entries)) return [];
  const cues: OfficialCue[] = [];
  const seen = new Set<string>();
  for (const entry of entries) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) continue;
    const { word, start, end, kind } = entry;
    if (typeof word !== 'string' || !word.trim() || [...word].length > 200
        || (typeof selection === 'string' && word !== selection)) continue;
    if (typeof start !== 'number' || typeof end !== 'number' || !Number.isFinite(start) || !Number.isFinite(end)
        || start < 0 || end <= start || end > Number.MAX_SAFE_INTEGER) continue;
    if (kind !== undefined && kind !== 'spoken' && kind !== 'onscreen') continue;
    const first = Math.floor(start);
    const last = Math.ceil(end);
    const key = JSON.stringify([word, first, last, kind]);
    if (seen.has(key)) continue;
    seen.add(key);
    cues.push({ word, start: first, end: last, ...(kind ? { kind } : {}) });
  }
  return cues;
}

export function officialVideosForDeck(deck: Deck, selection?: CueSelection): OfficialVideo[] {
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
      const cues = selectCues(entry.cues, selection);
      const video: OfficialVideo = { title: title.trim(), youtube_id, source_url: source };
      if (entry.group === 'character') {
        video.group = 'character';
        if (Array.isArray(entry.profile_words)) {
          video.profile_words = [...new Set(entry.profile_words.filter((term): term is string =>
            typeof term === 'string' && !!term.trim() && [...term].length <= 200))];
        }
      }
      if (typeof entry.episode === 'number' && Number.isSafeInteger(entry.episode) && entry.episode > 0) video.episode = entry.episode;
      if (cues.length) video.cues = cues;
      videos.push(video);
    }
  }
  return videos;
}

export function officialCueWords(videos: OfficialVideo[]): string[] {
  return [...new Set(videos.flatMap(video => video.cues?.map(cue => cue.word) ?? []))];
}


export function previewsForWord(videos: OfficialVideo[], word?: string) {
  return videos.filter(video => (!video.episode && video.group !== 'character')
    || video.cues?.some(cue => cue.word === word) || (word && video.profile_words?.includes(word)));
}

export function animeExampleLabel(example: Example): string | undefined {
  if (example.source_type !== 'anime') return;
  const { audio_source, context_style } = example.source_meta;
  if (example.video_url) {
    if (audio_source === '作品日语原声') return '动画原声';
    if (typeof audio_source === 'string' && audio_source.includes('合成旁白')) return '动画画面 · 合成旁白';
  }
  if (context_style === 'dialogue_passage') return '作品主题例句';
  if (context_style === 'original_learning_example') return '原创学习例句';
}
