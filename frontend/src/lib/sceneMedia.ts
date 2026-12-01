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
