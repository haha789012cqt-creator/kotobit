import { createContext, useContext, useSyncExternalStore } from 'react';
import type { Deck, Health, Lang, PermissionKey, UserMe } from './api';
import { audio } from './audio';
import type { PlaybackRate } from './audio';

export interface Settings { rate: PlaybackRate; furigana: boolean; voices: Record<Lang, string> }
const settingsKey = 'kotobit:settings:v1';
const defaults: Settings = { rate: 1, furigana: true, voices: { en: '', ja: '' } };
export function loadSettings(): Settings {
  try {
    const raw = JSON.parse(localStorage.getItem(settingsKey) ?? 'null') as Partial<Settings> | null;
    const rate = raw?.rate;
    return {
      rate: rate === 0.75 || rate === 1.25 ? rate : 1,
      furigana: raw?.furigana !== false,
      voices: {
        en: typeof raw?.voices?.en === 'string' ? raw.voices.en : '',
        ja: typeof raw?.voices?.ja === 'string' ? raw.voices.ja : '',
      },
    };
  } catch { return defaults; }
}
export function saveSettings(settings: Settings) {
  try { localStorage.setItem(settingsKey, JSON.stringify(settings)); } catch { return; }
}

export interface StudyTranslationDraft {
  text: string;
  context: string;
  origin: { deck?: string; word?: string };
  recording?: { url: string; lang: Lang };
}

export type PracticeStart = { kind: 'daily' | 'resume' | 'recovery' } | { kind: 'deck' | 'due'; deck: string };
export interface ReadingPreset {lang: Lang; word_ids: number[]; words: string[]}
export interface AppData {
  readingPreset?: ReadingPreset;
  openReading: (preset: ReadingPreset) => void;
  consumeReading: () => void;
  practiceStart?: PracticeStart;
  openPractice: (start: PracticeStart) => void;
  consumePractice: () => void;
  studyTranslation?: StudyTranslationDraft;
  openStudyTranslation: (draft: StudyTranslationDraft) => void;
  consumeStudyTranslation: (draft: StudyTranslationDraft) => void;
  settings: Settings;
  health?: Health;
  user?: UserMe;
  hasPerm: (perm: PermissionKey) => boolean;
  refreshUser: () => void;
  logout: () => Promise<void>;
  decks?: Deck[];
  decksError?: string;
  refreshCatalog: () => void;
  saved: ReadonlySet<string>;
  markSaved: (key: string) => void;
}
export const AppContext = createContext<AppData>({
  openReading() {}, consumeReading() {},
  openPractice() {}, consumePractice() {},
  settings: defaults,
  openStudyTranslation() {},
  consumeStudyTranslation() {},
  hasPerm: () => false,
  refreshUser() {},
  async logout() {},
  refreshCatalog() {},
  saved: new Set(),
  markSaved() {},
});
export const useApp = () => useContext(AppContext);
export const useAudio = () => useSyncExternalStore(audio.subscribe, audio.getSnapshot);
