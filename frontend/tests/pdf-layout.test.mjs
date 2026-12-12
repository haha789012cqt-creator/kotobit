import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';

async function load() {
  const path = new URL('../src/pdf/layout.ts', import.meta.url);
  assert.ok(existsSync(path), 'PDF text grouping, fitting and batching must be available');
  return import(path.href);
}
const piece = (index, text, left, end, base, size = 12) => ({
  index,
  text,
  left,
  end,
  base,
  size,
  bold: false,
  color: [20, 30, 40, 255],
});
test('rebuilds fragmented words and paragraphs without joining table columns or page numbers', async () => {
  const { groupRuns } = await load();
  const page = groupRuns(
    1,
    500,
    600,
    [
      piece(2, 'here.', 32, 90, 85),
      piece(0, 'Begin', 32, 66, 70),
      piece(1, 'right', 69, 97, 70),
      piece(3, 'Label', 32, 70, 125),
      piece(4, 'Value', 167, 210, 125),
      piece(5, '1', 230, 235, 560),
    ],
    [{ left: 24, top: 103, right: 135, bottom: 136 }],
  );
  assert.deepEqual(
    page.map((b) => b.text),
    ['Begin right here.', 'Label', 'Value'],
  );
  assert.deepEqual(page[0].objects, [0, 1, 2]);
  assert.ok(page[1].left + page[1].maxWidth <= 135);
  assert.equal(page[1].page, 1);
});
test('does not join different columns, URLs or different sizes, or add spaces inside Japanese', async () => {
  const { groupRuns } = await load();
  const page = groupRuns(
    2,
    500,
    600,
    [
      piece(1, '東京', 30, 54, 90),
      piece(2, '駅', 54, 66, 90),
      piece(3, 'https://example.com', 30, 175, 112),
      piece(4, 'Title', 30, 150, 160, 24),
      piece(5, 'Body', 30, 65, 180),
    ],
    [],
  );
  assert.deepEqual(
    page.map((b) => b.text),
    ['東京駅', 'Title', 'Body'],
  );
  assert.equal(new Set(page.map((b) => b.id)).size, page.length);
});
test('fits CJK and Latin, retaining all content and refusing overflow instead of clipping', async () => {
  const { fit } = await load();
  const width = (text) => [...text].reduce((n, c) => n + (c.charCodeAt(0) > 127 ? 1 : 0.54), 0);
  const area = { size: 12, maxWidth: 110, maxHeight: 40 };
  const fitted = fit('在海边散步，可以看见灯塔。', area, width);
  assert.equal(fitted.lines.join(''), '在海边散步，可以看见灯塔。');
  assert.ok(fitted.lines.length >= 2 && fitted.size <= 12);
  assert.ok(fitted.lines.every((row) => width(row) * fitted.size <= area.maxWidth));
  const latin = fit('Look at the stars above the bay.', area, width);
  assert.equal(latin.lines.join(' '), 'Look at the stars above the bay.');
  assert.equal(fit('太长'.repeat(150), area, width), null);
});
test('validates ranges and keeps only pending text in bounded batches without splitting a block', async () => {
  const { parseRange, batches } = await load();
  assert.deepEqual(parseRange('3, 1-2，2', 4), [1, 2, 3]);
  assert.deepEqual(parseRange('', 3), [1, 2, 3]);
  for (const invalid of ['0', '2-1', '1-5', '1.5', 'a', '1,,3']) assert.throws(() => parseRange(invalid, 4));
  const blocks = Array.from({ length: 30 }, (_, i) => ({ id: String(i), text: i === 0 ? 'x'.repeat(2799) : 'ab' }));
  const parts = batches(blocks);
  assert.deepEqual(
    parts.map((b) => b.length),
    [1, 24, 5],
  );
  assert.deepEqual(parts.flat(), blocks);
  assert.throws(() => batches([{ id: 'huge', text: 'x'.repeat(2801) }]));
});

test('Chrome printing uses the full CJK comma advance, not only its visible ink', async () => {
  const { groupRuns } = await load();
  const blocks = groupRuns(
    1,
    612,
    792,
    [
      piece(1, '报告', 150, 171, 120, 10.6),
      piece(2, '，', 172, 175, 120, 10.6),
      piece(3, '请查收。', 182.7, 221, 120, 10.6),
    ],
    [],
  );
  assert.deepEqual(
    blocks.map((b) => b.text),
    ['报告，请查收。'],
  );
});

test('titles can use clear space but not an adjacent image, avoiding an orphan final word', async () => {
  const { groupRuns, fit } = await load();
  const run = piece(0, '在海边看星星', 30, 185, 60, 26);
  const [title] = groupRuns(1, 500, 620, [run], []);
  const [limited] = groupRuns(1, 500, 620, [run], [{ left: 275, top: 11, right: 480, bottom: 180 }]);
  assert.ok(limited.left + limited.maxWidth <= 275);
  const layout = fit('Stargazing by the sea', title, (s) => s.length * 0.5);
  assert.equal(layout.lines.length, 1);
});

test('Latin hyphenated words keep hyphens except when crossing a line break', async () => {
  const { groupRuns } = await load();
  const [title] = groupRuns(1, 490, 650, [piece(0, 'coast-', 30, 70, 88), piece(1, 'to-coast', 73, 120, 88)], []);
  assert.equal(title.text, 'coast-to-coast');
});
