import type { Lang, Rating } from './api';

export type PracticeMode = 'mix' | 'listen' | 'cloze' | 'type' | 'flashcard' | 'playlist' | 'video';
export type CardKind = 'listen' | 'cloze' | 'type' | 'flashcard' | 'video';
export interface RoundSlot { id: number; kind: CardKind; retry: boolean }
export interface ReviewRound {
  id: string; owner: number; version: number;
  mode: Exclude<PracticeMode, 'playlist'>; deck: string; lang: Lang | ''; limit: 5 | 10 | 15 | 20; plan: boolean; dueOnly?: boolean;
  ids: number[]; remaining: RoundSlot[];
  done: number; firstPassTotal: number; firstPassCorrect: number; streak: number; best: number; retries: number;
  cardState?: { shownAt: number; hints: number; flipped: boolean };
  pending: { action: 'grade'; rating: Rating } | { action: 'master' } | null;
}

export const roundKey = (owner: number) => `kotobit:review:v1:u${owner}`;
const cardKinds = ['listen', 'cloze', 'type', 'flashcard', 'video'];

export function newRound(
  owner: number, mode: ReviewRound['mode'], deck: string, lang: Lang | '', limit: ReviewRound['limit'],
  plan: boolean, remaining: RoundSlot[],
): ReviewRound {
  const id = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-');
  return { id, owner, version: 0, mode, deck, lang, limit, plan, ids: remaining.map(s => s.id), remaining,
    done: 0, firstPassTotal: 0, firstPassCorrect: 0, streak: 0, best: 0, retries: 0, pending: null };
}

export function finishQuestion(round: ReviewRound, rating: Rating): ReviewRound {
  const [item, ...remaining] = round.remaining;
  const wrong = rating === 1;
  if (wrong) remaining.push({ id: item.id, kind: item.kind === 'type' ? 'listen' : item.kind, retry: true });
  const streak = wrong ? 0 : round.streak + 1;
  return { ...round, version: round.version + 1, remaining, done: round.done + 1, pending: null, cardState: undefined,
    firstPassTotal: round.firstPassTotal + Number(!item.retry),
    firstPassCorrect: round.firstPassCorrect + Number(!item.retry && rating >= 3),
    streak, best: Math.max(round.best, streak), retries: round.retries + Number(wrong) };
}

function decode(raw: string | null, owner: number): ReviewRound | null {
  if (!raw || raw.length > 24_000) return null;
  let r: ReviewRound;
  try { r = JSON.parse(raw); } catch { return null; }
  const integer = (n: unknown) => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
  if (!r || r.owner !== owner || typeof r.id !== 'string' || !/^[a-zA-Z0-9-]{1,48}$/.test(r.id)
    || !['mix', ...cardKinds].includes(r.mode) || typeof r.deck !== 'string' || r.deck.length > 120
    || !['', 'ja', 'en'].includes(r.lang) || ![5,10,15,20].includes(r.limit) || typeof r.plan !== 'boolean' || (r.dueOnly !== undefined && typeof r.dueOnly !== 'boolean')
    || !Array.isArray(r.ids) || !r.ids.length || r.ids.length > 30 || !r.ids.every(id => integer(id) && id > 0)
    || new Set(r.ids).size !== r.ids.length || !Array.isArray(r.remaining) || !r.remaining.length || r.remaining.length > r.ids.length
    || !r.remaining.every(s => s && r.ids.includes(s.id) && cardKinds.includes(s.kind) && typeof s.retry === 'boolean')
    || ![r.version, r.done, r.firstPassTotal, r.firstPassCorrect, r.streak, r.best, r.retries].every(integer)
    || r.firstPassCorrect > r.firstPassTotal || r.firstPassTotal > r.ids.length || r.streak > r.best
    || r.done + r.remaining.length !== r.ids.length + r.retries
    || (r.cardState !== undefined && (!r.cardState || !integer(r.cardState.shownAt) || !integer(r.cardState.hints) || typeof r.cardState.flipped !== 'boolean'))
    || (r.pending !== null && !(r.pending?.action === 'master' || (r.pending?.action === 'grade' && [1,2,3,4].includes(r.pending.rating))))) return null;
  return r;
}

export function readRound(owner: number): ReviewRound | null {
  try { return decode(localStorage.getItem(roundKey(owner)), owner); } catch { return null; }
}

export function writeRound(owner: number, next: ReviewRound | null, expected: ReviewRound | null): 'ok' | 'changed' | 'unavailable' {
  const key = roundKey(owner);
  let before: string | null = null;
  try {
    before = localStorage.getItem(key);
    const previous = decode(before, owner);
    if (previous?.id !== expected?.id || previous?.version !== expected?.version) return 'changed';
    if (next?.remaining.length) localStorage.setItem(key, JSON.stringify(next));
    else localStorage.removeItem(key);
    return 'ok';
  } catch {
    // The old copy would otherwise look resumable even after this tab moved on without persistence.
    try { if (before !== null && localStorage.getItem(key) === before) localStorage.removeItem(key); } catch { /* Unavailable. */ }
    return 'unavailable';
  }
}
