import type { Clip } from './model';

export type Scope = 'all' | 'saved' | 'missed';

export function tracksFor(deck: Clip[], scope: Scope, missed: number[]) {
  const mistakes = new Set(missed);
  const byClip = new Map<string, Clip[]>();
  for (const word of deck) {
    if (scope === 'saved' && !word.saved) continue;
    if (scope === 'missed' && !mistakes.has(word.id)) continue;
    const track = byClip.get(word.audio);
    if (track) track.push(word);
    else byClip.set(word.audio, [word]);
  }
  return Array.from(byClip.values());
}

export function shadowDelay(seconds: number, rate: number) {
  if (!Number.isFinite(seconds)) return 3000;
  return Math.max(1500, Math.min(15000, Math.round((seconds * 1000) / rate)));
}
