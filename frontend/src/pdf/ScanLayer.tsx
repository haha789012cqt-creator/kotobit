import { useRef, useState } from 'react';
import type { PointerEvent, RefObject } from 'react';
import type { Block, PageInfo, Rect } from './layout';

export interface ScanRegion {
  block: Block;
  crop: Blob;
}

function cropCanvas(canvas: HTMLCanvasElement, rect: Rect, info: PageInfo) {
  const { left, top, right, bottom } = rect;
  const x = canvas.width / info.width,
    y = canvas.height / info.height;
  const output = document.createElement('canvas');
  const w = (right - left) * x,
    h = (bottom - top) * y;
  const scale = Math.min(1, 1500 / Math.max(w, h));
  output.width = Math.max(1, Math.floor(w * scale));
  output.height = Math.max(1, Math.floor(h * scale));
  const ctx = output.getContext('2d');
  if (!ctx) throw new Error('此浏览器无法获取选区。');
  ctx.drawImage(canvas, left * x, top * y, w, h, 0, 0, output.width, output.height);
  return new Promise<Blob | null>((resolve) => output.toBlob(resolve, 'image/jpeg', 0.91));
}

export function ScanLayer({
  canvas,
  info,
  page,
  finish,
  fail,
}: {
  canvas: RefObject<HTMLCanvasElement | null>;
  info: PageInfo;
  page: number;
  finish: (region: ScanRegion) => void;
  fail: (message: string) => void;
}) {
  const [area, setArea] = useState<Rect>();
  const start = useRef<{ x: number; y: number; id: number } | null>(null);
  function point(e: PointerEvent<HTMLDivElement>) {
    const bounds = e.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - bounds.left) / bounds.width)) * info.width,
      y: Math.max(0, Math.min(1, (e.clientY - bounds.top) / bounds.height)) * info.height,
    };
  }
  function box(e: PointerEvent<HTMLDivElement>) {
    if (!start.current || start.current.id !== e.pointerId) return;
    const a = start.current,
      b = point(e);
    return {
      left: Math.min(a.x, b.x),
      top: Math.min(a.y, b.y),
      right: Math.max(a.x, b.x),
      bottom: Math.max(a.y, b.y),
    };
  }
  async function end(e: PointerEvent<HTMLDivElement>) {
    const rect = box(e);
    if (!rect || !canvas.current) return;
    start.current = null;
    setArea(undefined);
    const { left, right, top, bottom } = rect;
    const w = right - left,
      h = bottom - top;
    if (w < 18 || h < 10) {
      fail('请拖动框选完整文字，选区不能太小。');
      return;
    }
    if (
      info.blocks.some(
        (b) =>
          b.cover && left < b.cover.right && right > b.cover.left && top < b.cover.bottom && bottom > b.cover.top,
      )
    ) {
      fail('请勿与之前的选区重叠。');
      return;
    }
    try {
      const crop = await cropCanvas(canvas.current, rect, info);
      if (!crop) throw new Error();
      const size = Math.min(18, (h - 3) / 1.12);
      finish({
        crop,
        block: {
          id: page + '-region-' + crypto.getRandomValues(new Uint32Array(2)).join('-'),
          page,
          index: -1,
          objects: [],
          text: '',
          color: [22, 32, 47, 255],
          bold: false,
          base: top + size,
          lastBase: top + size,
          left: left + 2,
          top: top + 1.5,
          end: right - 2,
          bottom: bottom - 1.5,
          maxWidth: w - 4,
          maxHeight: h - 3,
          size,
          cover: rect,
        },
      });
    } catch {
      fail('未能读取选区，请重新框选。');
    }
  }
  return (
    <div
      className="pdf-crop-layer"
      onPointerDown={(e) => {
        if (!e.isPrimary || e.button !== 0) return;
        start.current = { ...point(e), id: e.pointerId };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (start.current) setArea(box(e));
      }}
      onPointerUp={end}
      onPointerCancel={() => {
        start.current = null;
        setArea(undefined);
      }}
    >
      {area && (
        <i
          style={{
            left: (area.left / info.width) * 100 + '%',
            top: (area.top / info.height) * 100 + '%',
            width: ((area.right - area.left) / info.width) * 100 + '%',
            height: ((area.bottom - area.top) / info.height) * 100 + '%',
          }}
        />
      )}
    </div>
  );
}
