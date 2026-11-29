import { useEffect, useState } from 'react';
import { errorMessage, words } from './api';
import type { Category, Deck, DeckLang, Lang, SourceType } from './api';

export function decksForLang(decks: Deck[], lang: Lang | ''): Deck[] {
  if (!lang) return decks;
  return decks.filter(deck => deck.lang === lang || deck.lang === 'mixed');
}

export const languageLabels = { en: '英语', ja: '日语', mixed: '英日双语', zh: '中文' } satisfies Record<DeckLang | 'zh', string>;
export const sceneLabels: Record<SourceType, string> = { real_life: '现实场景', drama: '影视剧', anime: '动漫', ai: 'AI', text: '文本' };
export const categoryLabels: Record<Category, string> = { basic: '基础词库', custom: '自建词库', anime: '动漫', drama: '影视剧', real_life: '现实场景' };
const registers: Record<string, string> = { daily: '日常', casual: '随意', polite: '礼貌', formal: '正式', anime: '动漫', business: '商务', slang: '俚语', written: '书面', spoken: '口语' };
export const registerLabel = (value: string) => registers[value.toLowerCase()] ?? value;
export const asLang = (value: string): Lang | undefined => {
  const base = value.trim().toLowerCase().split(/[-_]/)[0];
  if (['en', 'english', '英语', '英文'].includes(base)) return 'en';
  if (['ja', 'japanese', '日语', '日文'].includes(base)) return 'ja';
};

type LoadState<T> = { key: unknown; data?: T; error?: string };
export function useLoad<T>(loader: (signal: AbortSignal) => Promise<T>) {
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState<LoadState<T>>({ key: null });
  useEffect(() => {
    const controller = new AbortController();
    loader(controller.signal).then(
      data => { if (!controller.signal.aborted) setState({ key: loader, data }); },
      error => { if (!controller.signal.aborted) setState({ key: loader, error: errorMessage(error) }); },
    );
    return () => controller.abort();
  }, [loader, revision]);
  return { data: state.key === loader ? state.data : undefined, error: state.key === loader ? state.error : undefined,
    refresh: () => setRevision(value => value + 1),
    retry: () => { setState({ key: null }); setRevision(value => value + 1); } };
}

export async function findExactWord(lang: Lang, text: string) {
  const needle = text.trim();
  const limit = 100;
  let offset = 0;
  while (true) {
    const page = await words.list({ lang, q: needle, limit, offset });
    const match = page.items.find(item => item.text === needle);
    offset += page.items.length;
    if (match || offset >= page.total || !page.items.length) return match;
  }
}
