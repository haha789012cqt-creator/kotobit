import type { Clip } from './model';

export function shuffle<T>(items: T[], random = Math.random) {
  const copy = items.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

export function unique(cards: Clip[], field: 'audio' | 'meaning' | 'zh') {
  const seen = new Set<string>();
  return cards.filter((card) => {
    if (seen.has(card[field])) return false;
    seen.add(card[field]);
    return true;
  });
}
export function dailyCards(cards: Clip[], day: string) {
  let seed = Number(day.replaceAll('-', ''));
  const random = () => {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  return unique(unique(shuffle(cards, random), 'audio'), 'zh').slice(0, 5);
}
export function choices(cards: Clip[], word: Clip, field: 'zh' | 'meaning') {
  const pool = shuffle(cards.filter((c) => c.audio !== word.audio && c[field] !== word[field]));
  return shuffle([word, ...unique(pool, field).slice(0, 3)]);
}
