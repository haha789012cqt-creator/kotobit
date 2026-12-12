export interface Rect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
export interface Run {
  index: number;
  text: string;
  left: number;
  end: number;
  base: number;
  size: number;
  color: [number, number, number, number];
  bold: boolean;
}
interface Line extends Run {
  objects: number[];
  lastBase: number;
}
export interface Block extends Line {
  cover?: Rect;
  page: number;
  id: string;
  top: number;
  bottom: number;
  maxWidth: number;
  maxHeight: number;
}
export interface PageInfo {
  scanned?: boolean;
  width: number;
  height: number;
  blocks: Block[];
  skipped: number;
  rotated: boolean;
}
export type Changes = Record<string, string>;
export interface Fit {
  lines: string[];
  size: number;
}

const latinWord = /[a-z0-9]$/i;
function join(a: string, b: string, space: boolean, newLine = false) {
  if (/[a-z]-$/i.test(a) && /^[a-z]/.test(b)) return (newLine ? a.slice(0, -1) : a) + b;
  return a.trimEnd() + (space || /\s$/.test(a) || /^\s/.test(b) ? ' ' : '') + b.trimStart();
}
function automatic(text: string) {
  return /\p{L}/u.test(text) && !/^(?:https?:\/\/|www\.)\S+$|^\S+@\S+\.\S+$/i.test(text);
}

// Coordinates here are points from the visible page's top left, never screen pixels.
export function groupRuns(page: number, width: number, height: number, input: Run[], obstacles: Rect[]): Block[] {
  const rows: Line[][] = [];
  for (const run of [...input].sort((a, b) => a.base - b.base || a.left - b.left)) {
    const prev = rows.at(-1);
    const line = { ...run, objects: [run.index], lastBase: run.base };
    if (!prev || Math.abs(prev[0].base - run.base) > Math.min(run.size, prev[0].size) * 0.2) rows.push([line]);
    else prev.push(line);
  }
  const horizontal = rows.map((row) => {
    const cells: Line[] = [];
    for (const run of row.sort((a, b) => a.left - b.left)) {
      const prev = cells.at(-1);
      const gap = prev ? run.left - prev.end : 0;
      const size = prev ? Math.min(prev.size, run.size) : run.size;
      const punctuation = prev && /[。！？、，：；「」『』]$/.test(prev.text);
      if (
        prev &&
        gap >= -size * 0.3 &&
        gap <= size * (punctuation ? 0.95 : 0.68) &&
        Math.abs(prev.size - run.size) < size * 0.22 &&
        !obstacles.some((r) => r.left >= prev.end && r.right <= run.left && r.top < run.base && r.bottom > run.base)
      ) {
        prev.text = join(prev.text, run.text, !punctuation && gap > size * 0.14);
        prev.end = Math.max(prev.end, run.end);
        prev.objects.push(...run.objects);
      } else cells.push(run);
    }
    return cells;
  });

  // Merge wrapped lines only at the same indentation and style. Never span separate cells in a row.
  const grouped: Line[] = [];
  for (let i = 0; i < horizontal.length; i++) {
    const row = horizontal[i];
    for (const line of row) {
      const prev = grouped.at(-1);
      const step = prev ? (line.base - prev.lastBase) / prev.size : 0;
      if (
        prev &&
        row.length === 1 &&
        horizontal[i - 1].length === 1 &&
        automatic(line.text.trim()) &&
        automatic(prev.text.trim()) &&
        step >= 0.9 &&
        step <= 1.6 &&
        Math.abs(prev.left - line.left) < line.size * 0.65 &&
        Math.abs(prev.size - line.size) < line.size * 0.1 &&
        prev.color.join() === line.color.join() &&
        prev.bold === line.bold &&
        prev.text.length + line.text.length < 1800 &&
        !/^[•●▪◆✓*]|^\d+[.)、]\s/u.test(line.text.trim()) &&
        !/[。！？.!?：:]\s*$/.test(prev.text) &&
        !obstacles.some(
          (r) => r.left < prev.end && r.right > prev.left && r.top >= prev.lastBase && r.bottom <= line.base,
        )
      ) {
        prev.text = join(
          prev.text,
          line.text,
          latinWord.test(prev.text.trimEnd()) || /^[A-Za-z]/.test(line.text),
          true,
        );
        prev.objects.push(...line.objects);
        prev.end = Math.max(prev.end, line.end);
        prev.lastBase = line.base;
      } else grouped.push(line);
    }
  }

  const areas = grouped.map((r) => ({
    left: r.left,
    top: Math.max(0, r.base - 0.9 * r.size),
    right: r.end,
    bottom: Math.min(height, r.lastBase + 0.24 * r.size),
  }));
  const barriers = [...areas, ...obstacles];
  return grouped.flatMap((line, i) => {
    const text = line.text.trim();
    if (!automatic(text)) return [];
    const { left, top, right, bottom } = areas[i];
    const margin = Math.min(3, line.size * 0.2);
    // First constrain the width by page edges, neighboring text and table rules.
    let stop = Math.min(
      width - 2,
      Math.max(right + line.size, left + (right - left) * (line.size >= 17 ? 2.1 : 1.65), left + line.size * 7),
    );
    for (const box of barriers) {
      if (box === areas[i] || box.top >= bottom - margin || box.bottom <= top + margin) continue;
      if (box.left >= right - 0.01) stop = Math.min(stop, box.left - margin);
      if (box.left <= left && box.right >= right && box.right < width) stop = Math.min(stop, box.right - margin);
    }
    let floor = Math.min(height - 1, bottom + line.size * 2.4);
    for (const box of barriers) {
      if (box === areas[i] || box.right <= left || box.left >= stop) continue;
      if (box.top >= bottom - margin) floor = Math.min(floor, box.top - margin);
      if (box.top <= top && box.bottom >= bottom) floor = Math.min(floor, box.bottom - margin);
    }
    return [
      {
        ...line,
        text,
        page,
        top,
        bottom,
        id: page + '-' + line.index,
        maxWidth: Math.max(0.1, stop - left),
        maxHeight: Math.max(0.1, floor - top),
      },
    ];
  });
}

export function fit(
  text: string,
  area: Pick<Block, 'size' | 'maxWidth' | 'maxHeight'>,
  width: (s: string) => number,
): Fit | null {
  const tokens = text.trim().match(/[A-Za-zÀ-ÿ0-9_]+(?:['’-][A-Za-zÀ-ÿ0-9_]+)*|[^\S\n]+|\n|./gu) ?? [];
  if (!tokens.length) return null;
  const min = Math.min(area.size, Math.max(6.5, area.size * 0.56));
  // Width is measured in ems in the actual embedded face. Reserve the descender and interline gap.
  for (let n = 0; n <= 22; n++) {
    const size = area.size - ((area.size - min) * n) / 22;
    const max = area.maxWidth / size;
    const limit = Math.floor((area.maxHeight / size + 0.13) / 1.22);
    if (limit < 1) continue;
    const lines: string[] = [];
    let line = '',
      used = 0;
    function flush() {
      lines.push(line.trimEnd());
      line = '';
      used = 0;
    }
    for (const token of tokens) {
      if (lines.length > limit) break;
      if (token === '\n') {
        flush();
        continue;
      }
      if (!line && !token.trim()) continue;
      const unit = width(token);
      if (used + unit > max && line) flush();
      if (!line && !token.trim()) continue;
      if (unit <= max) {
        line += token;
        used += unit;
        continue;
      }
      for (const letter of token) {
        const em = width(letter);
        if (used + em > max && line) flush();
        line += letter;
        used += em;
      }
    }
    if (line) flush();
    if (lines.length && lines.length <= limit && lines.every((row) => width(row) <= max)) return { size, lines };
  }
  return null;
}

export function parseRange(value: string, count: number): number[] {
  const pages = new Set<number>();
  for (const part of (value.trim() || '1-' + count).split(/[,，]/)) {
    const match = part.trim().match(/^(\d+)(?:\s*[-–]\s*(\d+))?$/);
    const from = Number(match?.[1]),
      to = Number(match?.[2] ?? match?.[1]);
    if (!match || from < 1 || from > to || to > count)
      throw new Error('页码超出范围或格式有误，请填写 1、3-5 这样的页码，用逗号分隔。');
    for (let i = from; i <= to; i++) pages.add(i);
  }
  return [...pages].sort((a, b) => a - b);
}

export function batches<T extends { text: string }>(blocks: T[]): T[][] {
  const result: T[][] = [];
  let used = 0;
  for (const block of blocks) {
    const size = Array.from(block.text).length;
    if (size > 2800) throw new Error('有单段超过 2800 字，请跳过该段或手动填写译文。');
    if (!result.length || result.at(-1)!.length >= 24 || used + size > 2800) {
      result.push([]);
      used = 0;
    }
    result.at(-1)!.push(block);
    used += size;
  }
  return result;
}
