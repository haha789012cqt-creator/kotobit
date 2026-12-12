export type StudyLink =
  { deck: string; word?: string; example?: number; view?: 'scenes' | 'voices' | 'bili' | 'season' } | { invalid: true };

export function studyHash(deck: string, word?: string, example?: number) {
  const params = new URLSearchParams({ deck });
  if (word !== undefined) params.set('word', word);
  if (word !== undefined && example !== undefined) params.set('example', String(example));
  return `#vocab?${params}`;
}

export function parseStudyLink(hash: string): StudyLink | null {
  if (!hash.startsWith('#vocab?')) return null;
  const params = new URLSearchParams(hash.slice(7));
  const deck = params.get('deck') ?? '';
  const word = params.get('word');
  const example = params.get('example');
  const view = params.get('view');
  if (
    params.getAll('deck').length !== 1 ||
    !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(deck) ||
    deck.length > 120 ||
    params.getAll('view').length > 1 ||
    (view !== null && ((view !== 'scenes' && view !== 'voices' && view !== 'bili' && view !== 'season') || word !== null)) ||
    params.getAll('example').length > 1 ||
    (example !== null && (!word || !/^[1-9]\d*$/.test(example) || !Number.isSafeInteger(Number(example)))) ||
    params.getAll('word').length > 1 ||
    (word !== null && (!word.trim() || [...word].length > 200 || word.includes('\u0000')))
  ) {
    return { invalid: true };
  }
  return word === null
    ? view !== null
      ? { deck, view }
      : { deck }
    : { deck, word, ...(example === null ? {} : { example: Number(example) }) };
}
