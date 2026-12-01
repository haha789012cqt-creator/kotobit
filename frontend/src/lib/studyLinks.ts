export type StudyLink = { deck: string; word?: string } | { invalid: true };

export function studyHash(deck: string, word?: string) {
  const params = new URLSearchParams({ deck });
  if (word !== undefined) params.set('word', word);
  return `#vocab?${params}`;
}

export function parseStudyLink(hash: string): StudyLink | null {
  if (!hash.startsWith('#vocab?')) return null;
  const params = new URLSearchParams(hash.slice(7));
  const deck = params.get('deck') ?? '';
  const word = params.get('word');
  if (params.getAll('deck').length !== 1 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(deck) || deck.length > 120
    || params.getAll('word').length > 1 || (word !== null && (!word.trim() || [...word].length > 200 || word.includes('\u0000')))) {
    return { invalid: true };
  }
  return word === null ? { deck } : { deck, word };
}
