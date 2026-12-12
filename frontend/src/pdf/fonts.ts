import { createFont } from 'fonteditor-core';
import type { TargetLang } from '../lib/api';
import sc from './fonts/sc.ttf?url';
import jp from './fonts/jp.ttf?url';
import latin from './fonts/latin.ttf?url';

const loaded = new Map<string, ArrayBuffer>();
async function fontBytes(url: string) {
  const cached = loaded.get(url);
  if (cached) return cached;
  const response = await fetch(url);
  if (!response.ok) throw new Error('字体资源没有下载完成，请检查网络后重试。');
  const raw = await response.arrayBuffer();
  loaded.set(url, raw);
  return raw;
}

// The input faces are trusted application assets. Never parse a font from the user's file here.
export async function typeset(text: string, target: TargetLang) {
  const codes = new Set([...text].filter((c) => c !== '\n').map((c) => c.codePointAt(0)!));
  const simple = [...codes].every((n) => n < 0x2500);
  const choices = simple ? [latin, sc] : target === 'ja' ? [jp, sc] : [sc, jp];
  let missing: number[] = [];
  for (const url of choices) {
    const raw = await fontBytes(url);
    const font = createFont(raw, { type: 'ttf', hinting: false, compound2simple: true, subset: [...codes] });
    const face = font.get();
    const widths = new Map<number, number>();
    for (const glyph of face.glyf) {
      if (!glyph.unicode?.length) continue;
      // A CJK glyph may have both a radical and a normal Unicode code point.
      // Only keep the requested mappings so copying from the PDF returns the original characters.
      glyph.unicode = glyph.unicode.filter((code) => codes.has(code));
      for (const code of glyph.unicode) widths.set(code, glyph.advanceWidth / face.head.unitsPerEm);
    }
    missing = [...codes].filter((code) => !widths.has(code));
    if (missing.length) continue;
    const data = new Uint8Array(font.write({ type: 'ttf', toBuffer: false, hinting: false }) as ArrayBuffer);
    function measure(value: string) {
      let length = 0;
      for (const letter of value) length += widths.get(letter.codePointAt(0)!)!;
      return length;
    }
    return { data, measure };
  }
  throw new Error('字体无法显示这些字符，请在译文中改写后重试。' + String.fromCodePoint(...missing.slice(0, 8)));
}
