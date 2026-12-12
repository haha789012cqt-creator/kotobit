import { init } from '@embedpdf/pdfium';
import type { WrappedPdfiumModule } from '@embedpdf/pdfium';
import wasm from '@embedpdf/pdfium/pdfium.wasm?url';
import { typeset } from './fonts';
import { fit, groupRuns } from './layout';
import type { Block, Fit, PageInfo, Rect, Run } from './layout';
import type { Edit, Operation, Result } from './protocol';

export class LayoutError extends Error {
  block: string;
  constructor(block: Block, message: string) {
    super('第 ' + block.page + ' 页有一段' + message);
    this.block = block.id;
  }
}

async function initialize() {
  const loaded = await fetch(wasm);
  if (!loaded.ok) throw new Error('无法加载 PDF 引擎，请联网后重试。');
  const lib = await init({ wasmBinary: await loaded.arrayBuffer() });
  lib.PDFiumExt_Init();
  return lib;
}

type Pdf = WrappedPdfiumModule;
function alloc(p: Pdf, count: number) {
  const ptr = p.pdfium.wasmExports.malloc(count);
  if (!ptr) throw new Error('浏览器内存不足，请拆成较小的 PDF。');
  return ptr;
}

function bytes(p: Pdf, source: Uint8Array) {
  const ptr = alloc(p, source.byteLength);
  p.pdfium.HEAPU8.set(source, ptr);
  return ptr;
}

function usePage<T>(p: Pdf, doc: number, index: number, fn: (page: number) => T) {
  const page = p.FPDF_LoadPage(doc, index);
  if (!page) throw new Error(`无法打开第 ${index + 1} 页，请检查原文件。`);
  try {
    return fn(page);
  } finally {
    p.FPDF_ClosePage(page);
  }
}

function origin(p: Pdf, page: number, tmp: number) {
  if (!p.FPDF_GetPageBoundingBox(page, tmp)) throw new Error('无法读取页面尺寸。');
  return { left: p.pdfium.HEAPF32[tmp / 4], top: p.pdfium.HEAPF32[tmp / 4 + 1] };
}

function readPage(p: Pdf, page: number, num: number, tmp: number): PageInfo {
  const width = p.FPDF_GetPageWidthF(page),
    height = p.FPDF_GetPageHeightF(page);
  if (!(width >= 10 && height >= 10 && width <= 14400 && height <= 14400))
    throw new Error(`第 ${num} 页的尺寸不支持预览。`);
  const count = p.FPDFPage_CountObjects(page);
  const rotated = p.FPDFPage_GetRotation(page) !== 0;
  if (rotated || count > 16000) return { width, height, rotated, blocks: [], skipped: Math.max(1, count) };
  const tp = p.FPDFText_LoadPage(page);
  if (!tp) return { width, height, rotated, blocks: [], skipped: 1 };
  let skipped = 0,
    hasImage = false;
  const runs: Run[] = [],
    barriers: Rect[] = [];
  const m = p.pdfium;
  try {
    const ref = origin(p, page, tmp);
    if (p.FPDFText_CountChars(tp) > 45000) throw new Error(`第 ${num} 页文字过多，请先拆分文件。`);
    for (let i = 0; i < count; i++) {
      const obj = p.FPDFPage_GetObject(page, i);
      if (!obj || !p.FPDFPageObj_GetBounds(obj, tmp, tmp + 4, tmp + 8, tmp + 12)) continue;
      const [l, b, r, t] = m.HEAPF32.subarray(tmp / 4, tmp / 4 + 4);
      const rect = { left: l - ref.left, right: r - ref.left, top: ref.top - t, bottom: ref.top - b };
      const kind = p.FPDFPageObj_GetType(obj);
      if (kind !== 1) {
        if (kind === 5) skipped++;
        if (kind === 3) hasImage = true;
        barriers.push(rect);
        continue;
      }
      if (!p.FPDFPageObj_GetMatrix(obj, tmp)) {
        skipped++;
        continue;
      }
      const [a, skewY, skewX, d, x, y] = m.HEAPF32.subarray(tmp / 4, tmp / 4 + 6);
      const mode = p.FPDFTextObj_GetTextRenderMode(obj);
      const size = p.FPDFTextObj_GetFontSize(obj, tmp) ? m.HEAPF32[tmp / 4] * Math.abs(d) : 0;
      const base = ref.top - y;
      if (
        mode < 0 ||
        mode > 2 ||
        a <= 0 ||
        d <= 0 ||
        Math.abs(skewY) > 0.01 * a ||
        Math.abs(skewX) > 0.1 * d ||
        !Number.isFinite(size) ||
        size < 2 ||
        size > 360 ||
        base < 0 ||
        base > height ||
        rect.left < -1 ||
        rect.right > width + 1
      ) {
        barriers.push(rect);
        skipped++;
        continue;
      }
      const n = p.FPDFTextObj_GetText(obj, tp, 0, 0);
      if (n < 4 || n > 32768) {
        skipped++;
        barriers.push(rect);
        continue;
      }
      const ptr = alloc(p, n);
      let text = '';
      try {
        if (p.FPDFTextObj_GetText(obj, tp, ptr, n)) text = m.UTF16ToString(ptr);
      } finally {
        m.wasmExports.free(ptr);
      }
      text = text.replace(/[\r\n\t]+/g, ' ').replace(/[\u2f00-\u2fdf\ufb00-\ufb06]/gu, (c) => c.normalize('NFKC'));
      if (!text.trim()) continue;
      if (/[\ufffd\u0000-\u001f]/.test(text)) {
        barriers.push(rect);
        skipped++;
        continue;
      }
      const font = p.FPDFTextObj_GetFont(obj);
      const nameBytes = font && p.FPDFFont_GetBaseFontName(font, tmp, 256);
      const name = nameBytes && nameBytes <= 256 ? m.UTF8ToString(tmp, nameBytes) : '';
      const bold = !!font && (p.FPDFFont_GetWeight(font) >= 600 || /bold|black|heavy/i.test(name) || mode === 2);
      const color: Run['color'] = [0, 0, 0, 255];
      if (p.FPDFPageObj_GetFillColor(obj, tmp, tmp + 4, tmp + 8, tmp + 12)) {
        for (let j = 0; j < 4; j++) color[j] = m.HEAPU32[tmp / 4 + j];
      }
      if (!color[3]) {
        skipped++;
        continue;
      }
      const left = Math.max(0, Math.abs(x - l) < size * 0.5 ? x - ref.left : rect.left);
      runs.push({ index: i, text, left, end: rect.right, base, size, color, bold });
    }
    if (runs.length > 4500) throw new Error(`第 ${num} 页的排版过于复杂，请先拆分文件。`);
    const blocks = groupRuns(num, width, height, runs, barriers);
    return { width, height, rotated, skipped, blocks, scanned: hasImage && !p.FPDFText_CountChars(tp) };
  } finally {
    p.FPDFText_ClosePage(tp);
  }
}

function render(p: Pdf, page: number): Extract<Result, { kind: 'preview' }> {
  const w = p.FPDF_GetPageWidthF(page),
    h = p.FPDF_GetPageHeightF(page);
  const zoom = Math.min(1450 / w, 2100 / h, 3);
  const width = Math.max(1, Math.round(w * zoom)),
    height = Math.max(1, Math.round(h * zoom));
  const bitmap = p.FPDFBitmap_Create(width, height, 1);
  if (!bitmap) throw new Error('无法在浏览器绘制此页。');
  try {
    p.FPDFBitmap_FillRect(bitmap, 0, 0, width, height, 0xffffffff);
    p.FPDF_RenderPageBitmap(bitmap, page, 0, 0, width, height, 0, 0x11);
    const ptr = p.FPDFBitmap_GetBuffer(bitmap);
    const rgba = new Uint8ClampedArray(p.pdfium.HEAPU8.slice(ptr, ptr + width * height * 4));
    return { kind: 'preview', width, height, rgba, scaled: [] };
  } finally {
    p.FPDFBitmap_Destroy(bitmap);
  }
}

function saveFile(p: Pdf, doc: number): Extract<Result, { kind: 'save' }> {
  const writer = p.PDFiumExt_OpenFileWriter();
  try {
    if (!writer || !p.FPDF_SaveAsCopy(doc, writer, 2)) throw new Error('无法写入新的 PDF。');
    const length = p.PDFiumExt_GetFileWriterSize(writer);
    if (!length || length > 90 * 1024 * 1024) throw new Error('文件太大，无法在浏览器中导出。');
    const ptr = alloc(p, length);
    try {
      if (p.PDFiumExt_GetFileWriterData(writer, ptr, length) !== length) throw new Error('生成的 PDF 不完整。');
      return {
        kind: 'save',
        pages: p.FPDF_GetPageCount(doc),
        file: new Uint8Array(p.pdfium.HEAPU8.slice(ptr, ptr + length)),
        scaled: [],
      };
    } finally {
      p.pdfium.wasmExports.free(ptr);
    }
  } finally {
    if (writer) p.PDFiumExt_CloseFileWriter(writer);
  }
}

function replace(
  p: Pdf,
  doc: number,
  page: number,
  face: number,
  tmp: number,
  edits: { block: Block; layout: Fit }[],
) {
  const ref = origin(p, page, tmp);
  // Capture every pointer before removals shift the indices. Never paint over the source.
  const remove = edits.flatMap(({ block }) => block.objects.map((index) => p.FPDFPage_GetObject(page, index)));
  for (const obj of remove) {
    if (!obj || p.FPDFPageObj_GetType(obj) !== 1 || !p.FPDFPage_RemoveObject(page, obj))
      throw new Error('无法安全移除这页的原文字，请保留该页。');
    p.FPDFPageObj_Destroy(obj);
  }
  for (const { block, layout } of edits) {
    if (block.cover) {
      const { left, right, top, bottom } = block.cover;
      const patch = p.FPDFPageObj_CreateNewRect(ref.left + left, ref.top - bottom, right - left, bottom - top);
      if (
        !patch ||
        !p.FPDFPageObj_SetFillColor(patch, 255, 255, 255, 255) ||
        !p.FPDFPath_SetDrawMode(patch, 2, false)
      )
        throw new Error('无法生成选区底色。');
      p.FPDFPage_InsertObject(page, patch);
    }
    for (const [row, line] of layout.lines.entries()) {
      if (!line) continue;
      const obj = p.FPDFPageObj_CreateTextObj(doc, face, layout.size);
      if (!obj) throw new Error('无法创建译文。');
      const length = 2 * (line.length + 1),
        ptr = alloc(p, length);
      try {
        p.pdfium.stringToUTF16(line, ptr, length);
        if (!p.FPDFText_SetText(obj, ptr)) throw new LayoutError(block, '无法写入，请修改译文。');
        p.FPDFPageObj_SetFillColor(obj, ...block.color);
        if (block.bold) {
          p.FPDFPageObj_SetStrokeColor(obj, ...block.color);
          p.FPDFPageObj_SetStrokeWidth(obj, 0.024 * layout.size);
          p.FPDFTextObj_SetTextRenderMode(obj, 2);
        }
        const baseline = block.top + layout.size * (0.88 + 1.22 * row);
        p.FPDFPageObj_Transform(obj, 1, 0, 0, 1, ref.left + block.left, ref.top - baseline);
        p.FPDFPage_InsertObject(page, obj);
      } catch (e) {
        p.FPDFPageObj_Destroy(obj);
        throw e;
      } finally {
        p.pdfium.wasmExports.free(ptr);
      }
    }
  }
  if (!p.FPDFPage_GenerateContent(page)) throw new Error('原页面无法重排，请保留该页。');
}

export class Engine {
  private readonly runtime = initialize();
  private source = 0;
  private length = 0;
  private pages: PageInfo[] = [];

  async execute(action: Operation): Promise<Result> {
    const p = await this.runtime;
    if (action.kind === 'open') {
      const data = new Uint8Array(action.file);
      if (data.length > 30 * 1024 * 1024 || !new TextDecoder().decode(data.subarray(0, 1024)).includes('%PDF-'))
        throw new Error('请选择小于 30 MB 的有效 PDF。');
      this.source = bytes(p, data);
      this.length = data.length;
    }
    const doc = p.FPDF_LoadMemDocument(this.source, this.length, '');
    if (!doc)
      throw new Error(
        p.FPDF_GetLastError() === 4 ? '加密 PDF 请先在本地解锁。' : '无法读取此 PDF，请确认文件未损坏。',
      );
    const tmp = alloc(p, 256);
    try {
      if (action.kind === 'open') {
        if (p.EPDF_IsEncrypted(doc)) throw new Error('加密 PDF 请先在本地解锁。');
        if (p.FPDF_GetSignatureCount(doc) > 0)
          throw new Error('这是已签名 PDF，修改会导致签名失效。请使用未签名副本。');
        if (p.FPDF_GetFormType(doc) > 0) throw new Error('交互表单无法安全替换，请使用普通 PDF 副本。');
        const count = p.FPDF_GetPageCount(doc);
        if (!count || count > 150) throw new Error('单份 PDF 支持 1–150 页，请先拆分文件。');
        let total = 0;
        for (let i = 0; i < count; i++) {
          const info = usePage(p, doc, i, (page) => readPage(p, page, i + 1, tmp));
          this.pages.push(info);
          total += info.blocks.length;
          if (total > 5000) throw new Error('可翻译文字块超过 5000 段，请拆成较小的文件。');
        }
        return { kind: 'open', pages: this.pages };
      }
      return await this.output(p, doc, tmp, action);
    } finally {
      p.pdfium.wasmExports.free(tmp);
      p.FPDF_CloseDocument(doc);
    }
  }

  private async output(
    p: Pdf,
    doc: number,
    tmp: number,
    action: Edit & ({ kind: 'save'; compare: boolean } | { kind: 'preview'; page: number }),
  ): Promise<Result> {
    const only = action.kind === 'preview' ? action.page : 0;
    const regions = (action.regions ?? []).filter(
      (b) => b.cover && this.pages[b.page - 1]?.scanned && (!only || b.page === only),
    );
    const edits = this.pages
      .flatMap((page, i) => (only && i + 1 !== only ? [] : page.blocks))
      .concat(regions)
      .filter((block) => action.changes[block.id]?.trim() && action.changes[block.id] !== block.text);
    if (!edits.length && !only) throw new Error('请先翻译或修改至少一段文字。');
    const scaled: string[] = [];
    let face = 0;
    try {
      const byPage = new Map<number, { block: Block; layout: Fit }[]>();
      if (edits.length) {
        const texts = edits.map((b) =>
          action.changes[b.id]
            .trim()
            .normalize('NFC')
            .replace(/[\t\r\u00a0]/g, ' '),
        );
        const font = await typeset(texts.join(''), action.target);
        const ptr = bytes(p, font.data);
        try {
          face = p.FPDFText_LoadFont(doc, ptr, font.data.length, 2, true);
        } finally {
          p.pdfium.wasmExports.free(ptr);
        }
        if (!face) throw new Error('字体未能嵌入，请检查译文。');
        for (const [index, block] of edits.entries()) {
          const layout = fit(texts[index], block, font.measure);
          if (!layout) throw new LayoutError(block, '译文放不下，请精简该段或保留原文。');
          if (layout.size < block.size - 0.01) scaled.push(block.id);
          if (!byPage.has(block.page)) byPage.set(block.page, []);
          byPage.get(block.page)!.push({ block, layout });
        }
      }
      for (const [page, changes] of byPage)
        usePage(p, doc, page - 1, (native) => replace(p, doc, native, face, tmp, changes));
      if (action.kind === 'save' && action.compare) {
        const original = p.FPDF_LoadMemDocument(this.source, this.length, '');
        if (!original) throw new Error('无法读取对照页。');
        try {
          // Insert original pages back-to-front. Never duplicate an unchanged page.
          for (const page of [...byPage.keys()].sort((a, b) => b - a)) {
            if (!p.FPDF_ImportPages(doc, original, String(page), page - 1))
              throw new Error('插入对照页失败，请改用译文版。');
          }
        } finally {
          p.FPDF_CloseDocument(original);
        }
      }
      const output = only ? usePage(p, doc, only - 1, (native) => render(p, native)) : saveFile(p, doc);
      output.scaled = scaled;
      return output;
    } finally {
      if (face) p.FPDFFont_Close(face);
    }
  }
}
