import {
  ArrowRight,
  Check,
  Download,
  FileText,
  Info,
  LoaderCircle,
  Pause,
  PencilLine,
  RotateCcw,
  UploadCloud,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { errorMessage, request } from '../lib/api';
import type { TargetLang, TranslationStyle } from '../lib/api';
import { useApp } from '../lib/settings';
import { ErrorNotice, Loading } from '../components/Ui';
import { PdfClient, PdfError } from './client';
import { batches, parseRange } from './layout';
import type { Block, Changes, PageInfo } from './layout';
import type { ScanRegion } from './ScanLayer';
import { Preview } from './Preview';
import './pdf.css';

type Drafts = Partial<Record<TargetLang, Changes>>;
interface DocumentState {
  name: string;
  pages: PageInfo[];
  client: PdfClient;
}
const labels = { zh: '中文', en: '英语', ja: '日语' };
const empty: Changes = {};

function saveDownload(file: Uint8Array<ArrayBuffer>, name: string) {
  const url = URL.createObjectURL(new Blob([file], { type: 'application/pdf' }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export default function PdfLab({ disabled }: { disabled: boolean }) {
  const [doc, setDoc] = useState<DocumentState>();
  const [error, setError] = useState('');
  const [opening, setOpening] = useState(false);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const active = useRef<PdfClient | undefined>(undefined);
  useEffect(
    () => () => {
      active.current?.close();
      active.current = undefined;
    },
    [],
  );
  function remove() {
    active.current?.close();
    active.current = undefined;
    setDoc(undefined);
    setOpening(false);
    setError('');
  }
  async function open(file: File) {
    remove();
    if (file.size > 30 * 1024 * 1024 || !file.size) {
      setError('请选择 30 MB 以内的非空 PDF。');
      return;
    }
    setOpening(true);
    let client: PdfClient | undefined;
    try {
      client = new PdfClient();
      active.current = client;
      const result = await client.run({ kind: 'open', file: await file.arrayBuffer() });
      if (active.current === client) setDoc({ name: file.name, pages: result.pages, client });
    } catch (e) {
      if (active.current === client) {
        client?.close();
        setError(errorMessage(e));
      }
    } finally {
      if (active.current === client) setOpening(false);
    }
  }
  async function sample() {
    setOpening(true);
    setError('');
    try {
      const response = await fetch('/kotobit-sample.pdf');
      if (!response.ok) throw new Error();
      await open(new File([await response.blob()], '观星指南.pdf', { type: 'application/pdf' }));
    } catch {
      setError('无法获取示例 PDF，请检查网络。');
      setOpening(false);
    }
  }
  return (
    <section className="pdf-lab" aria-label="PDF 翻译">
      <input
        ref={input}
        type="file"
        accept=".pdf,application/pdf"
        aria-label="选择 PDF 文件"
        className="sr-only"
        disabled={opening || !!doc?.pages.some((p) => p.blocks.length || p.scanned)}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = '';
          if (file) void open(file);
        }}
      />
      {error && <ErrorNotice message={error} />}
      {opening ? (
        <div className="card pdf-opening">
          <Loading label="正在本机读取 PDF，首次使用会下载排版引擎…" />
          <button className="btn small" onClick={remove}>
            取消
          </button>
        </div>
      ) : doc ? (
        <Workspace doc={doc} remove={remove} disabled={disabled} />
      ) : (
        <div className="pdf-welcome card">
          <div
            className="pdf-drop"
            data-over={drag}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              const file = e.dataTransfer.files[0];
              if (file) void open(file);
            }}
          >
            <div className="pdf-pair" aria-hidden="true">
              <span>
                En
                <i />
                <i />
                <i />
              </span>
              <span>
                译<i />
                <i />
                <i />
              </span>
            </div>
            <h2>把译文放回原来的位置</h2>
            <p>拖入一份可选中文字的 PDF，或从设备选择。</p>
            <button className="btn primary" onClick={() => input.current?.click()}>
              <UploadCloud size={17} />
              选择 PDF
            </button>
            <small>最多 30 MB · 150 页 · 中文 / 英语 / 日语</small>
            <button className="text-btn pdf-sample" onClick={sample}>
              试用示例 PDF <ArrowRight size={14} />
            </button>
          </div>
          <div className="pdf-intro">
            <h3>从原稿到译本</h3>
            <p>
              <b>01</b>
              <span>
                <strong>在本机识别文字</strong>保留页面、插图和底色，选择要翻译的页码。
              </span>
            </p>
            <p>
              <b>02</b>
              <span>
                <strong>翻译并校对</strong>可改写任意一段，或勾选保留原文。
              </span>
            </p>
            <p>
              <b>03</b>
              <span>
                <strong>导出新 PDF</strong>对照预览后下载，原文件保持不变。
              </span>
            </p>
            <small>
              纯图片扫描页可框选翻译。竖排和复杂图表可能无法替换。加密文件、表单和已签名文档请使用普通副本。
            </small>
          </div>
        </div>
      )}
      <p className="pdf-privacy">
        <Info size={15} />
        <span>
          PDF
          文件留在当前浏览器。翻译只发送所选文字和术语提示。识别扫描页时只发送你框选的图片。两者都不写入翻译历史。
          {!doc && location.protocol === 'http:' ? '当前是 HTTP 连接，请勿发送敏感内容。' : ''}{' '}
          手动校对和导出不消耗额度。
        </span>
      </p>
    </section>
  );
}

function Workspace({ doc, remove, disabled }: { doc: DocumentState; remove: () => void; disabled: boolean }) {
  const { user, refreshUser, hasPerm } = useApp();
  const [range, setRange] = useState('');
  const [target, setTarget] = useState<TargetLang>('zh');
  const [style, setStyle] = useState<TranslationStyle>('natural');
  const [context, setContext] = useState('');
  const [page, setPage] = useState(1);
  const [drafts, setDrafts] = useState<Drafts>({});
  const [retain, setRetain] = useState<Set<string>>(() => new Set());
  const [active, setActive] = useState<string>();
  const [running, setRunning] = useState<'translate' | 'save' | 'vision'>();
  const [regions, setRegions] = useState<ScanRegion[]>([]);
  const [error, setError] = useState('');
  const [invalidBlock, setInvalidBlock] = useState<string>();
  const [message, setMessage] = useState('');
  const [compare, setCompare] = useState(false);
  const [partial, setPartial] = useState(false);
  const [pausing, setPausing] = useState(false);
  const pause = useRef(false);
  const translating = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const changes = drafts[target] ?? empty;
  const dirty = Object.values(drafts).some((d) => Object.values(d).some((v) => v.trim()));
  const pages = useMemo(
    () =>
      doc.pages.map((item, i) =>
        item.scanned
          ? { ...item, blocks: regions.filter((r) => r.block.page === i + 1).map((r) => r.block) }
          : item,
      ),
    [doc, regions],
  );
  const canScan = pages.some((p) => p.scanned);
  const hasText = doc.pages.some((p) => p.blocks.length > 0);
  const info = pages[page - 1];
  const all = useMemo(() => pages.flatMap((item) => item.blocks), [pages]);
  const unknown = pages.filter((p) => !p.blocks.length && !p.scanned).length;
  const limited = pages.filter((p) => p.blocks.length && p.skipped).length;
  const selection = useMemo(() => {
    try {
      const list = parseRange(range, pages.length);
      const blocks = list.flatMap((n) => pages[n - 1].blocks).filter((b) => !retain.has(b.id));
      const pending = blocks.filter((b) => !b.cover && !changes[b.id]?.trim());
      const output = Object.fromEntries(
        blocks.filter((b) => changes[b.id]?.trim()).map((b) => [b.id, changes[b.id]]),
      );
      let parts: Block[][] = [];
      let batchError = '';
      try {
        parts = batches(pending);
      } catch (e) {
        batchError = errorMessage(e);
      }
      return { list, pending, parts, output, batchError, invalid: '' };
    } catch (e) {
      return { list: [], pending: [], parts: [], output: {}, batchError: '', invalid: errorMessage(e) };
    }
  }, [range, pages, retain, changes]);
  const { parts, output, pending } = selection;
  const edit = useMemo(
    () => ({ changes: output, target, regions: regions.map((r) => r.block) }),
    [output, target, regions],
  );
  const done = Object.keys(output).length;
  const selected = selection.list.includes(page);
  const busy = !!running;
  const quota = user && user.daily_ai_quota >= 0 ? Math.max(0, user.daily_ai_quota - user.ai_used_today) : Infinity;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      translating.current?.abort();
    };
  }, []);
  useEffect(() => {
    if (!dirty) return;
    function warn(e: BeforeUnloadEvent) {
      e.preventDefault();
      e.returnValue = '';
    }
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function clearStatus() {
    setError('');
    setMessage('');
    setInvalidBlock(undefined);
  }
  function move(next: number) {
    setPage(next);
    setActive(undefined);
  }
  function focus(id: string) {
    const block = all.find((b) => b.id === id);
    if (!block) return;
    setPage(block.page);
    setActive(id);
    requestAnimationFrame(() => {
      const field = document.getElementById('pdf-' + id);
      field?.scrollIntoView({ block: 'center' });
      field?.focus({ preventScroll: true });
    });
  }
  function put(patch: Changes) {
    setDrafts((old) => ({ ...old, [target]: { ...old[target], ...patch } }));
  }

  async function translate() {
    if (!user || busy || disabled || !parts.length || translating.current) return;
    const controller = new AbortController();
    translating.current = controller;
    pause.current = false;
    setPausing(false);
    setPartial(false);
    clearStatus();
    setRunning('translate');
    let complete = 0;
    try {
      for (const [i, blocks] of parts.entries()) {
        if (pause.current || i >= quota) break;
        setMessage(`正在翻译第 ${i + 1} / ${parts.length} 批 · 已完成 ${complete} 段`);
        const response = await request<{ translations: string[] }>('/ai/translate-document', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            expected_user_id: user.id,
            target_lang: target,
            style,
            context: context.trim(),
            segments: blocks.map((b) => b.text),
          }),
          signal: controller.signal,
        });
        if (!mounted.current || controller.signal.aborted) return;
        const translated = response.translations;
        if (
          !Array.isArray(translated) ||
          blocks.length !== translated.length ||
          translated.some((t) => typeof t !== 'string' || !t.trim())
        )
          throw new Error('收到的译文不完整，已保留之前完成的段落。');
        put(Object.fromEntries(blocks.map((b, index) => [b.id, translated[index]])));
        complete += blocks.length;
      }
      if (!mounted.current) return;
      setPartial(complete !== pending.length);
      setMessage(
        complete === pending.length
          ? `本次翻译完成，共 ${complete} 段。点「译文预览」核对版面。`
          : `${pause.current ? '已暂停' : '今日额度已用完'}，保留了已完成的 ${complete} 段译文。`,
      );
    } catch (e) {
      if (mounted.current) {
        setPartial(complete > 0);
        setMessage('');
        setError(errorMessage(e) + ' 已完成的译文保留在本页，继续时只处理未填的段落。');
      }
    } finally {
      translating.current = null;
      if (mounted.current) {
        setRunning(undefined);
        refreshUser();
      }
    }
  }

  function addRegion(region: ScanRegion) {
    setRegions((old) => [...old, region]);
    setActive(region.block.id);
    clearStatus();
    requestAnimationFrame(() =>
      document.getElementById('pdf-' + region.block.id)?.scrollIntoView({ block: 'center' }),
    );
  }
  function removeRegion(id: string) {
    setRegions((old) => old.filter((r) => r.block.id !== id));
    setDrafts((old) =>
      Object.fromEntries(
        Object.entries(old).map(([lang, draft]) => {
          const next = { ...draft };
          delete next[id];
          return [lang, next];
        }),
      ),
    );
    clearStatus();
  }
  async function recognize(block: Block) {
    const area = regions.find((r) => r.block.id === block.id);
    if (!area || !user || busy || disabled || translating.current) return;
    clearStatus();
    setRunning('vision');
    const controller = new AbortController();
    translating.current = controller;
    try {
      const body = new FormData();
      body.append('image', area.crop, 'region.jpg');
      body.append('expected_user_id', String(user.id));
      body.append('target_lang', target);
      const result = await request<{ translation: string; original_text: string }>('/ai/translate-document-image', {
        method: 'POST',
        body,
        signal: controller.signal,
      });
      if (!mounted.current) return;
      setRegions((old) =>
        old.map((r) => (r.block.id === block.id ? { ...r, block: { ...block, text: result.original_text } } : r)),
      );
      put({ [block.id]: result.translation });
      setMessage('识别完成，请核对译文和选区位置。');
    } catch (e) {
      if (mounted.current) setError(errorMessage(e));
    } finally {
      translating.current = null;
      if (mounted.current) {
        setRunning(undefined);
        refreshUser();
      }
    }
  }

  async function download() {
    if (busy || !done) return;
    clearStatus();
    setRunning('save');
    try {
      const result = await doc.client.run({ kind: 'save', compare, ...edit });
      if (!mounted.current) return;
      saveDownload(
        result.file,
        doc.name.replace(/\.pdf$/i, '') + '-' + target + (compare ? '-parallel' : '') + '.pdf',
      );
      setMessage(
        `已生成译本，共 ${result.pages} 页。${result.scaled.length ? '其中 ' + result.scaled.length + ' 段自动缩小了字号。' : ''}`,
      );
    } catch (e) {
      if (!mounted.current) return;
      setError(errorMessage(e));
      if (e instanceof PdfError && e.block) {
        setInvalidBlock(e.block);
        focus(e.block);
      }
    } finally {
      if (mounted.current) setRunning(undefined);
    }
  }
  return (
    <>
      <div className="pdf-controls card">
        <div className="pdf-file">
          <FileText size={23} />
          <div>
            <strong>{doc.name}</strong>
            <small>
              {pages.length} 页 · {all.length} 段可编辑文字
            </small>
          </div>
          <button
            className="btn small"
            disabled={busy}
            onClick={() => {
              if (!dirty || window.confirm('移除文件会清除所有未下载的校对内容，确定移除吗？')) remove();
            }}
          >
            <X size={14} />
            移除文件
          </button>
        </div>
        {hasText || canScan ? (
          <>
            <div className="pdf-settings">
              <label>
                译为
                <select
                  className="field"
                  aria-label="PDF 目标语言"
                  value={target}
                  disabled={busy}
                  onChange={(e) => {
                    setTarget(e.target.value as TargetLang);
                    setPartial(false);
                    clearStatus();
                  }}
                >
                  {(['zh', 'ja', 'en'] as const).map((key) => (
                    <option key={key} value={key}>
                      {labels[key]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                翻译页码
                <input
                  className="field"
                  aria-label="翻译页码"
                  placeholder="全部，如 1,3-5"
                  disabled={busy}
                  value={range}
                  maxLength={500}
                  onChange={(e) => {
                    setRange(e.target.value);
                    clearStatus();
                  }}
                />
              </label>
              <label>
                翻译偏好
                <select
                  className="field"
                  aria-label="PDF 翻译偏好"
                  value={style}
                  disabled={busy}
                  onChange={(e) => setStyle(e.target.value as TranslationStyle)}
                >
                  <option value="natural">自然表达</option>
                  <option value="literal">贴近原文</option>
                </select>
              </label>
              <label>
                术语与语境（选填）
                <input
                  className="field"
                  placeholder="例如 Polaris 统一译为北极星"
                  value={context}
                  maxLength={800}
                  disabled={busy}
                  onChange={(e) => setContext(e.target.value)}
                />
              </label>
            </div>
            {location.protocol === 'http:' && (
              <p className="pdf-tip">当前连接未加密。请勿发送敏感内容，手动编辑可在本地完成。</p>
            )}
            <div className="pdf-actions">
              <span>
                已填 {done} 段 · 待译文字 {pending.length} 段
                <small>
                  文本预计消耗 {parts.length} 次额度{quota < parts.length ? `，本次最多处理 ${quota} 批` : ''}
                </small>
              </span>
              {hasText &&
                (running === 'translate' ? (
                  <button
                    className="btn"
                    disabled={pausing}
                    onClick={() => {
                      pause.current = true;
                      setPausing(true);
                    }}
                  >
                    <Pause size={15} />
                    {pausing ? '完成本批后暂停' : '暂停翻译'}
                  </button>
                ) : (
                  <button className="btn primary" disabled={disabled || busy || !parts.length} onClick={translate}>
                    {partial && parts.length ? '继续翻译' : '开始翻译 PDF'}
                    <ArrowRight size={16} />
                  </button>
                ))}
              <label className="pdf-dual">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={compare}
                  onChange={(e) => {
                    setCompare(e.target.checked);
                    clearStatus();
                  }}
                />
                原译对照
              </label>
              <button className="btn pdf-export" disabled={busy || !done} onClick={download}>
                {running === 'save' ? (
                  <>
                    <LoaderCircle size={15} className="spinner" />
                    生成中…
                  </>
                ) : (
                  <>
                    <Download size={16} />
                    {compare ? '导出对照 PDF' : '导出译文 PDF'}
                  </>
                )}
              </button>
            </div>
            <p className="pdf-tip">
              {compare
                ? '修改过的页面按原页、译页依次排列，未改动的页只保留一份。'
                : '导出全部页面，只替换所选页中已填写的段落。'}
              清空译文可重新翻译。离开工作台前请先下载。
            </p>
            {canScan && (
              <p className="pdf-warning">
                包含纯图片扫描页。请在原版上框选文字并输入译文
                {hasPerm('ai.vision') ? '，或点「识别并翻译选区」发送截图，每个选区消耗 1 次额度' : ''}
                。扫描页会用白底译文覆盖所选区域，底层图片仍在，请勿用于隐私遮盖。
              </p>
            )}
            {selection.invalid || selection.batchError ? (
              <ErrorNotice message={selection.invalid || selection.batchError} />
            ) : null}
            {(unknown > 0 || limited > 0) && (
              <p className="pdf-warning">
                {unknown > 0 && `${unknown} 页没有可替换的文字，会保留原页。`}
                {limited > 0 && `${limited} 页可能包含无法替换的图形文字或特殊排版，请核对预览。`}
              </p>
            )}
          </>
        ) : (
          <p className="pdf-warning">
            没有可替换的文字。扫描件、竖排或轮廓字无法原位换字。可以使用「截图翻译」识别页面图片。
          </p>
        )}
        {message && (
          <p role="status" className="pdf-message">
            {message}
          </p>
        )}
        {error && <ErrorNotice message={error} />}
      </div>
      <div className="pdf-desk">
        <Preview
          client={doc.client}
          info={info}
          page={page}
          count={pages.length}
          edit={edit}
          active={active}
          move={move}
          focus={focus}
          canCrop={!!info.scanned && selected && !busy && regions.length < 100}
          add={addRegion}
        />
        <div className="pdf-editor card">
          <div className="pdf-bar">
            <h3>
              <PencilLine size={17} />第 {page} 页 · 逐段校对
            </h3>
            <small>{info.blocks.length} 段</small>
          </div>
          {!info.blocks.length ? (
            <p className="pdf-warning">
              {info.rotated
                ? '页面已旋转，保留原页。'
                : info.scanned
                  ? '请在原版预览上框选文字。'
                  : '这一页没有可替换的文字。'}
            </p>
          ) : !selected ? (
            <p className="pdf-warning">这一页不在当前翻译范围内，将保留原页。</p>
          ) : null}
          <div className="pdf-blocks">
            {info.blocks.map((block, i) => {
              const original = retain.has(block.id),
                value = changes[block.id] ?? '';
              return (
                <article key={block.id} data-active={active === block.id} onClick={() => setActive(block.id)}>
                  <div className="pdf-bar">
                    <b>
                      {String(i + 1).padStart(2, '0')}
                      {value.trim() && !original && <Check size={14} />}
                    </b>
                    <label>
                      <input
                        type="checkbox"
                        checked={original}
                        disabled={busy || !selected}
                        onChange={(e) => {
                          const next = new Set(retain);
                          if (e.target.checked) next.add(block.id);
                          else next.delete(block.id);
                          setRetain(next);
                          clearStatus();
                        }}
                      />
                      保留原文
                    </label>
                  </div>
                  {block.cover && (
                    <div className="inline-wrap">
                      {hasPerm('ai.vision') && !value.trim() && !original && selected && (
                        <button className="btn small" disabled={busy || disabled} onClick={() => recognize(block)}>
                          {running === 'vision' ? '识别中…' : '识别并翻译选区'}
                        </button>
                      )}
                      <button
                        className="text-btn small-copy"
                        disabled={busy}
                        onClick={() => removeRegion(block.id)}
                      >
                        移除选区
                      </button>
                    </div>
                  )}
                  {block.id === invalidBlock && error && <p className="pdf-warning">{error}</p>}
                  <p>{block.text || '手动框选的图片区域'}</p>
                  {!original && selected && (
                    <>
                      <textarea
                        id={'pdf-' + block.id}
                        aria-label={`第 ${page} 页第 ${i + 1} 段译文`}
                        rows={Math.min(7, Math.max(2, Math.ceil(value.length / 38)))}
                        placeholder="等待翻译，也可以直接输入…"
                        readOnly={busy}
                        lang={target}
                        maxLength={8000}
                        value={value}
                        onFocus={() => setActive(block.id)}
                        onChange={(e) => {
                          put({ [block.id]: e.target.value });
                          clearStatus();
                        }}
                      />
                      {value && (
                        <button
                          className="text-btn small-copy"
                          disabled={busy}
                          onClick={() => {
                            put({ [block.id]: '' });
                            clearStatus();
                          }}
                        >
                          <RotateCcw size={12} />
                          清空译文
                        </button>
                      )}
                    </>
                  )}
                </article>
              );
            })}
          </div>
        </div>
      </div>
    </>
  );
}
