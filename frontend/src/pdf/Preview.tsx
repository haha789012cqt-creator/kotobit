import { ScanLayer } from './ScanLayer';
import type { ScanRegion } from './ScanLayer';
import { Scan, ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ErrorNotice, Loading } from '../components/Ui';
import { errorMessage } from '../lib/api';
import type { PageInfo } from './layout';
import type { Edit } from './protocol';
import type { PdfClient } from './client';

export function Preview({
  client,
  info,
  page,
  count,
  edit,
  active,
  focus,
  move,
  canCrop,
  add,
}: {
  client: PdfClient;
  info: PageInfo;
  page: number;
  count: number;
  edit: Edit;
  canCrop: boolean;
  add: (region: ScanRegion) => void;
  active?: string;
  focus: (id: string) => void;
  move: (page: number) => void;
}) {
  const [translated, setTranslated] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [warning, setWarning] = useState('');
  useEffect(() => {
    setSelecting(false);
    setWarning('');
  }, [page, translated]);
  const [zoom, setZoom] = useState(false);
  const [error, setError] = useState('');
  const [scaled, setScaled] = useState(0);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(true);
  const [painted, setPainted] = useState(false);
  const preview = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const change = translated ? edit : null;
  useEffect(() => {
    let canceled = false;
    setBusy(true);
    setError('');
    setPainted(false);
    const timer = window.setTimeout(
      async () => {
        try {
          const result = await client.run({
            kind: 'preview',
            page,
            target: change?.target ?? 'zh',
            regions: change?.regions,
            changes: change?.changes ?? {},
          });
          if (canceled || !canvas.current) return;
          const dest = canvas.current;
          dest.width = result.width;
          dest.height = result.height;
          const ctx = dest.getContext('2d');
          if (!ctx) throw new Error('此浏览器不支持页面预览。');
          ctx.putImageData(new ImageData(result.rgba, result.width, result.height), 0, 0);
          setScaled(result.scaled.length);
          setPainted(!!change);
        } catch (e) {
          if (!canceled) setError(errorMessage(e));
        } finally {
          if (!canceled) setBusy(false);
        }
      },
      change ? 330 : 0,
    );
    return () => {
      canceled = true;
      window.clearTimeout(timer);
    };
  }, [client, page, change, revision]);
  return (
    <div className="pdf-preview" ref={preview}>
      <div className="pdf-bar">
        <div className="segments compact">
          <button aria-pressed={!translated} onClick={() => setTranslated(false)}>
            原版
          </button>
          <button aria-pressed={translated} onClick={() => setTranslated(true)}>
            译文预览
          </button>
        </div>
        <button className="icon-btn" aria-label={zoom ? '适应页面' : '放大页面'} onClick={() => setZoom(!zoom)}>
          {zoom ? <ZoomOut size={16} /> : <ZoomIn size={16} />}
        </button>
      </div>
      {canCrop && !translated && (
        <div className="pdf-crop-bar">
          <button
            className="btn small"
            disabled={busy || !!error}
            aria-pressed={selecting}
            onClick={() => {
              // Reveal the drawing surface without resetting a zoomed page's own scroll position.
              if (!selecting) preview.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
              setSelecting(!selecting);
              setWarning('');
            }}
          >
            <Scan size={16} />
            {selecting ? '取消框选' : '框选文字'}
          </button>
          <small>{selecting ? '在页面上拖动框选一句话。' : '扫描页可逐块添加译文。'}</small>
        </div>
      )}
      {warning && (
        <p role="alert" className="pdf-warning">
          {warning}
        </p>
      )}
      <div className="pdf-paper" data-zoom={zoom}>
        <div
          className="pdf-sheet"
          data-translated={painted}
          style={{ aspectRatio: info.width + '/' + info.height }}
        >
          <canvas
            ref={canvas}
            role="img"
            aria-label={`PDF 第 ${page} 页`}
            style={{ visibility: busy || error ? 'hidden' : 'visible' }}
          />
          {!busy &&
            !error &&
            !translated &&
            info.blocks.map((b, index) => (
              <button
                key={b.id}
                className="pdf-position"
                aria-label={`定位第 ${index + 1} 段`}
                aria-pressed={b.id === active}
                style={{
                  left: (b.left / info.width) * 100 + '%',
                  top: (b.top / info.height) * 100 + '%',
                  width: ((b.end - b.left) / info.width) * 100 + '%',
                  height: ((b.bottom - b.top) / info.height) * 100 + '%',
                }}
                onClick={() => focus(b.id)}
              />
            ))}
          {selecting && canCrop && !translated && !busy && !error && (
            <ScanLayer
              canvas={canvas}
              page={page}
              info={info}
              fail={setWarning}
              finish={(area) => {
                setSelecting(false);
                setWarning('');
                add(area);
              }}
            />
          )}
        </div>
        {busy && <Loading label={translated ? '正在排版并嵌入字体…' : '正在绘制原页…'} />}
        {error && <ErrorNotice message={error} retry={() => setRevision((r) => r + 1)} />}
      </div>
      <div className="pdf-page-nav">
        <button className="icon-btn" aria-label="上一页" disabled={page === 1} onClick={() => move(page - 1)}>
          <ChevronLeft size={17} />
        </button>
        <select aria-label="查看页码" value={page} onChange={(e) => move(Number(e.target.value))}>
          {Array.from({ length: count }, (_, i) => (
            <option value={i + 1} key={i}>
              {i + 1} / {count}
            </option>
          ))}
        </select>
        <button className="icon-btn" aria-label="下一页" disabled={page === count} onClick={() => move(page + 1)}>
          <ChevronRight size={17} />
        </button>
      </div>
      <p className="pdf-tip">
        {translated
          ? scaled
            ? `本页有 ${scaled} 段已缩小字号，建议放大核对。`
            : '请核对译文、表格和插图的位置。'
          : '点原文中的蓝框，跳到对应的段落。'}
      </p>
    </div>
  );
}
