import type { ExampleDisplay } from '../components/ExampleCard';

interface ShelfBookmark {
  deck: string;
  owner?: number;
  query: string;
  offset: number;
  example: number;
  word: number;
  display: ExampleDisplay;
}

export function sceneShelfBookmark(deck: string, owner?: number): ShelfBookmark | null {
  const entry = window.history.state?.sceneShelf;
  if (!entry || entry.deck !== deck || entry.owner !== owner || typeof entry.query !== 'string'
    || entry.query.length > 200 || !Number.isSafeInteger(entry.offset) || entry.offset < 0 || entry.offset % 12 !== 0
    || !Number.isSafeInteger(entry.example) || entry.example <= 0 || !Number.isSafeInteger(entry.word) || entry.word <= 0
    || !['全显', '藏中文', '盲听'].includes(entry.display?.mask) || typeof entry.display.peek !== 'boolean') return null;
  return entry;
}

export function rememberSceneWord(bookmark: ShelfBookmark, privateWord: boolean) {
  const state = window.history.state;
  try {
    window.history.replaceState({ ...state, sceneShelf: bookmark }, '');
    // Public word links create their own history entries. Private words stay off the URL.
    if (privateWord) window.history.pushState({ ...state, sceneShelf: null }, '');
  } catch { /* Restricted history must not prevent opening a word. */ }
}

export function forgetSceneWord() {
  if (!window.history.state?.sceneShelf) return;
  try { window.history.replaceState({ ...window.history.state, sceneShelf: null }, ''); }
  catch { /* Navigating the catalog also works with restricted history. */ }
}
