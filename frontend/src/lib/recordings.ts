import type { Deck, QuizVideoCue } from './api';

export type Recording = QuizVideoCue & { hint?: string; work: string };
export type RecordingScope = 'bili' | 'voices' | 'season';

export function mediaUrls(clip: QuizVideoCue) {
  if (
    !Number.isSafeInteger(clip.start) ||
    !Number.isSafeInteger(clip.end) ||
    clip.start < 0 ||
    clip.end <= clip.start
  )
    return;
  if (clip.bvid && /^BV[A-Za-z0-9]{10}$/.test(clip.bvid)) {
    return {
      platform: 'B 站',
      frame: `https://player.bilibili.com/player.html?isOutside=true&bvid=${clip.bvid}&p=1&t=${clip.start}&danmaku=0&autoplay=1&muted=0`,
      watch: `https://www.bilibili.com/video/${clip.bvid}/?t=${clip.start}`,
    };
  }
  if (clip.youtube_id && /^[A-Za-z0-9_-]{11}$/.test(clip.youtube_id)) {
    return {
      platform: 'YouTube',
      frame: `https://www.youtube-nocookie.com/embed/${clip.youtube_id}?autoplay=1&playsinline=1&start=${clip.start}&end=${clip.end}`,
      watch: `https://www.youtube.com/watch?v=${clip.youtube_id}&t=${clip.start}s`,
    };
  }
}

// Index only the public work that owns the dialogue. User notes and private decks stay local to their owners.
export function recordingsFor(deck?: Deck) {
  const result = new Map<string, Recording[]>();
  const entries = deck?.meta?.recordings;
  if (
    !deck?.is_public ||
    deck.category !== 'anime' ||
    !entries ||
    typeof entries !== 'object' ||
    Array.isArray(entries)
  )
    return result;
  const work = deck.name.match(/《[^》]+》/)?.[0] ?? deck.name;
  for (const [term, list] of Object.entries(entries)) {
    if (!Array.isArray(list)) continue;
    const choices: Recording[] = [];
    for (const value of list) {
      if (!value || typeof value !== 'object' || Array.isArray(value)) continue;
      const { start, end, kind, title, hint, bvid, youtube_id, source_url } = value;
      if (
        kind !== 'spoken' ||
        typeof start !== 'number' ||
        typeof end !== 'number' ||
        typeof title !== 'string' ||
        typeof source_url !== 'string'
      )
        continue;
      const clip: Recording = {
        start,
        end,
        kind,
        work,
        title,
        source_url,
        hint: typeof hint === 'string' ? hint : undefined,
        bvid: typeof bvid === 'string' ? bvid : undefined,
        youtube_id: typeof youtube_id === 'string' ? youtube_id : undefined,
      };
      if (mediaUrls(clip)) choices.push(clip);
    }
    if (choices.length)
      result.set(
        term,
        choices.sort((a, b) => Number(!!b.bvid) - Number(!!a.bvid)),
      );
  }
  return result;
}

export function videoTime(seconds: number) {
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}
