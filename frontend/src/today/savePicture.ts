import type { Postcard, QuizCard } from '../lib/api';
import { scenery } from './scenery';

export async function savePicture(card: Postcard, words: QuizCard[]) {
  const place = scenery(card.day);
  const image = new Image();
  image.src = place.image;
  await image.decode();
  const canvas = document.createElement('canvas');
  canvas.width = 1200;
  canvas.height = 1120;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas unavailable');
  const navy = '#19294b';
  ctx.fillStyle = '#fffaf0';
  ctx.fillRect(0, 0, 1200, 1120);
  for (let i = 0; i < 32; i++) {
    ctx.fillStyle = i % 2 === 0 ? '#5280b5' : '#e65a4d';
    ctx.fillRect(14 + 37 * i, 0, 23, 9);
    ctx.fillRect(14 + 37 * i, 1111, 23, 9);
  }
  const line = (value: string, x: number, y: number, size: number, width: number, color = navy, weight = 600) => {
    ctx.fillStyle = color;
    ctx.font = weight + ' ' + size + 'px "PingFang SC", "Microsoft YaHei", sans-serif';
    const raw = value.replace(/\s+/g, ' ');
    let text = Array.from(raw).slice(0, 80).join('');
    if (ctx.measureText(text).width > width || text !== raw) {
      const parts = Array.from(text);
      while (parts.length && ctx.measureText(parts.join('') + '…').width > width) parts.pop();
      text = parts.join('') + '…';
    }
    ctx.fillText(text, x, y);
  };
  line('Kotobit   /   旅行邮局', 52, 82, 35, 645);
  line(card.day.replaceAll('-', ' . '), 885, 82, 32, 270);
  const h = image.height / place.rows;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(image, 0, h * place.side + 2, image.width, h - 4, 52, 118, 1096, 360);
  line(place.name, 52, 559, 46, 384);
  line(place.line, 392, 554, 27, 765, '#526078', 500);
  words.forEach((word, i) => {
    const y = 657 + 83 * i;
    ctx.fillStyle = '#ddd8cb';
    ctx.fillRect(52, y - 53, 1096, 2);
    line('0' + (i + 1), 52, y, 25, 55, '#bb5340');
    line(word.text, 122, y, 36, 431);
    // Keep personal identifiers, source excerpts and dictionary translations off the exported card.
    line(word.dictionary_credit ? word.reading : word.meaning_zh, 584, y, 29, 560, '#3c5065', 500);
  });
  line('K O T O B I T     •     ' + card.count + ' 词的旅行', 52, 1071, 23, 760, '#607183');
  line('POSTCARD', 990, 1071, 23, 182, '#bb5340');
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'));
  if (!blob) throw new Error('Export unavailable');
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'Kotobit-' + card.day + '.png';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
}
