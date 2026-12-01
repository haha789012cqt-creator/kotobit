export interface LocalCue { start: number; end: number; text: string }
export interface LocalSubtitles { cues: LocalCue[]; maxEnd: number[]; skipped: number }

export function decodeSubtitles(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let encoding = 'utf-8';
  if (bytes[0] === 0xfe && bytes[1] === 0xff) encoding = 'utf-16be';
  if (bytes[0] === 0xff && bytes[1] === 0xfe) encoding = 'utf-16le';
  try { return new TextDecoder(encoding, { fatal: true }).decode(bytes); }
  catch { throw new Error('无法识别字幕编码，请转存为 UTF-8 或带 BOM 的 UTF-16。'); }
}

function seconds(value: string): number {
  const match = /^(?:(\d+):)?([0-5]\d):([0-5]\d)[.,](\d{1,3})$/.exec(value);
  if (!match) return NaN;
  return Number(match[1] ?? 0) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(`0.${match[4]}`);
}

const escapes: Record<string, string> = { amp: '&', lt: '<', gt: '>', nbsp: '\u00a0', lrm: '\u200e', rlm: '\u200f' };

function plainCue(text: string) {
  return text
    .replace(/<rt(?:\s[^>]*)?>[^<]*<\/rt>/gi, '')
    .replace(/<\/?(?:b|i|u|ruby|rt|c(?:\.[^\s<>]+)*|v(?:\s[^<>]*)?|lang(?:\s[^<>]*)?)>|<\d{2}(?::\d{2}){1,2}\.\d{3}>/gi, '')
    .replace(/&(amp|lt|gt|nbsp|lrm|rlm);/g, (_, code: string) => escapes[code])
    .trim();
}

export function parseSubtitles(input: string): LocalSubtitles {
  const cues: LocalCue[] = [];
  let skipped = 0;
  const blocks = input.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim().split(/\n[ \t]*\n/);
  for (const block of blocks) {
    const lines = block.trim().split('\n');
    if (!lines[0] || /^(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)/.test(lines[0])) continue;
    const index = lines[0].includes('-->') ? 0 : 1;
    const times = /^\s*(\S+)\s+-->\s+(\S+)(?:\s+.*)?$/.exec(lines[index] ?? '');
    if (!times) { skipped++; continue; }
    const start = seconds(times[1]), end = seconds(times[2]);
    const text = plainCue(lines.slice(index + 1).join('\n'));
    if (!text || !Number.isSafeInteger(Math.round(end * 1000)) || !(start < end)) { skipped++; continue; }
    cues.push({ start, end, text });
  }
  if (!cues.length) throw new Error('没有找到有效的字幕时间段，请选择带时间码的 SRT 或 WebVTT 文件。');
  cues.sort((a, b) => a.start - b.start);
  let end = 0;
  return { cues, maxEnd: cues.map(cue => (end = Math.max(end, cue.end))), skipped };
}

export function subtitlePosition(track: LocalSubtitles, time: number): { active: number[]; next: number } {
  let low = 0, high = track.cues.length;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (track.cues[mid].start <= time) low = mid + 1;
    else high = mid;
  }
  const active: number[] = [];
  // A longer earlier cue may still be visible after a short overlapping cue ends.
  for (let i = low - 1; i >= 0 && track.maxEnd[i] > time; i--) {
    if (track.cues[i].end > time) active.push(i);
  }
  return { active: active.reverse(), next: low };
}

function vttTime(seconds: number) {
  const ms = Math.round(seconds * 1000);
  const parts = [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60];
  return parts.map(part => String(part).padStart(2, '0')).join(':') + '.' + String(ms % 1000).padStart(3, '0');
}

export function toWebVtt(cues: LocalCue[]): string {
  return 'WEBVTT\n\n' + cues.map(cue => {
    const text = cue.text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
    return `${vttTime(cue.start)} --> ${vttTime(cue.end)}\n${text}\n`;
  }).join('\n');
}
