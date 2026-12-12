import type { QuizCard } from '../lib/api';

const dayMs = 86400000;
export function weekDates(day: string) {
  return Array.from({ length: 7 }, (_, i) =>
    new Date(Date.parse(day) - (6 - i) * dayMs).toISOString().slice(0, 10),
  );
}

export function stampIndex(day: string) {
  return (((Date.parse(day) / dayMs) % 7) + 7) % 7;
}

export function replyOptions(card: QuizCard) {
  const normalize = (text: string) => text.normalize('NFKC').trim().toLowerCase();
  const seen = new Set([normalize(card.text)]);
  const options = [card.text];
  for (const other of card.distractors) {
    if (seen.has(normalize(other.text)) || normalize(card.meaning_zh) === normalize(other.meaning_zh)) continue;
    seen.add(normalize(other.text));
    options.push(other.text);
    if (options.length === 4) break;
  }
  for (let i = options.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [options[j], options[i]] = [options[i], options[j]];
  }
  return options;
}
