import type { Lang } from '../lib/api';

interface Change {
  position: number;
  expected: string;
  heard: string;
}

function parts(value: string, lang: Lang) {
  const line = value.normalize('NFKC');
  const units =
    lang === 'ja'
      ? line.match(/[\p{L}\p{M}\p{N}]/gu)
      : line.match(/[\p{L}\p{M}\p{N}]+(?:['’][\p{L}\p{M}\p{N}]+)*/gu);
  return (units ?? []).map((raw) => {
    const lower = raw.toLowerCase().replace(/['’]/g, '');
    const key = lang === 'ja' ? lower.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 96)) : lower;
    return { raw, key };
  });
}

// Align complete replies, so a skipped word doesn't turn the rest of a line into errors.
export function compareLine(transcript: string, draft: string, lang: Lang) {
  const reference = parts(transcript, lang);
  const reply = parts(draft, lang);
  const rows = reference.length,
    cols = reply.length;
  const costs = Array.from({ length: rows + 1 }, () => new Uint16Array(cols + 1));
  for (let j = 1; j <= cols; j++) costs[0][j] = j;
  for (let i = 1; i <= rows; i++) {
    costs[i][0] = i;
    for (let j = 1; j <= cols; j++) {
      costs[i][j] =
        reference[i - 1].key === reply[j - 1].key
          ? costs[i - 1][j - 1]
          : 1 + Math.min(costs[i - 1][j], costs[i][j - 1], costs[i - 1][j - 1]);
    }
  }

  const changes: Change[] = [];
  let i = rows,
    j = cols;
  while (i || j) {
    if (i && j && reference[i - 1].key === reply[j - 1].key) {
      i--;
      j--;
    } else if (i && j && costs[i][j] === costs[i - 1][j - 1] + 1) {
      changes.push({ position: i, expected: reference[--i].raw, heard: reply[--j].raw });
    } else if (i && costs[i][j] === costs[i - 1][j] + 1) {
      changes.push({ position: i, expected: reference[--i].raw, heard: '' });
    } else {
      changes.push({ position: i + 1, expected: '', heard: reply[--j].raw });
    }
  }
  return { changes: changes.reverse(), total: rows, distance: costs[rows][cols] };
}
