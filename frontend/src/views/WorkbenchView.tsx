import { ArrowRight, CheckCircle2, ChevronRight, Clipboard, Clock, FileText, ImagePlus, Languages, MessageSquareText, MousePointerClick, ScanLine, Search, Sparkles, Star, Trash2, X } from 'lucide-react';
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import type { ClipboardEvent as ReactClipboardEvent, FormEvent, ReactNode } from 'react';
import { ai, errorMessage } from '../lib/api';
import type { AiHistoryItem, AiHistoryKind, Context, Correction, ImageTranslation, Lang, TargetLang, Translation, TranslationOptions, TranslationStyle, VocabItem } from '../lib/api';
import { audio, urlKey } from '../lib/audio';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { asLang, useLoad } from '../lib/ui';
import { TranslationComparison } from '../components/TranslationComparison';
import { InteractiveSentence } from '../components/InteractiveSentence';
import { SpeakButton } from '../components/SpeakButton';
import { Empty, ErrorNotice, Loading } from '../components/Ui';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel } from '../rooms/Pixel';
import { VocabSaveCard } from '../components/VocabSaveCard';

const PdfLab = lazy(() => import('../pdf/PdfLab'));

const tabs = [
  { id: 'translate', label: '文本翻译', icon: Languages, perm: 'ai.translate' as const },
  { id: 'pdf', label: 'PDF 翻译', icon: FileText, perm: 'ai.translate' as const },
  { id: 'image', label: '截图翻译', icon: ScanLine, perm: 'ai.vision' as const },
  { id: 'correct', label: '表达纠错', icon: MessageSquareText, perm: 'ai.correct' as const },
] as const;
type Tab = typeof tabs[number]['id'];

const kindMeta: Record<AiHistoryKind, { label: string; cls: string }> = {
  translate: { label: '文本翻译', cls: 'lang-en' },
  image: { label: '截图翻译', cls: 'scene-anime' },
  correct: { label: '表达纠错', cls: 'scene-real_life' },
};

interface TaskProps {
  disabled: boolean;
  recalled?: AiHistoryItem;
  onStarted: () => void;
  onCompleted: () => void;
}

function useTask<Result>(onStarted: () => void, onCompleted: () => void) {
  const { refreshUser } = useApp();
  const [data, setData] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => { running.current?.abort(); }, []);
  async function run(work: (signal: AbortSignal) => Promise<Result>) {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    onStarted();
    setBusy(true); setData(undefined); setError('');
    try {
      const result = await work(controller.signal);
      if (!controller.signal.aborted) {
        setData(result);
        refreshUser();
        onCompleted();
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(errorMessage(failure));
        refreshUser();
      }
    } finally {
      if (running.current === controller) { running.current = null; setBusy(false); }
    }
  }
  const restore = useCallback((value?: Result) => {
    running.current?.abort();
    running.current = null;
    setBusy(false);
    setError('');
    setData(value);
  }, []);
  return { data, restore, busy, error, run };
}

function TargetSelect({ value, onChange, disabled }: { value: TargetLang; onChange: (value: TargetLang) => void; disabled: boolean }) {
  return (
    <label>
      目标语言
      <select value={value} onChange={event => onChange(event.target.value as TargetLang)} disabled={disabled}>
        <option value="zh">中文</option>
        <option value="en">英语</option>
        <option value="ja">日语</option>
      </select>
    </label>
  );
}

function TextOutput({ title, text, lang, label = '播放全文' }: { title: string; text: string; lang?: Lang; label?: string }) {
  return (
    <section className="result-block">
      <div className="section-row">
        <h3>{title}</h3>
        {lang && text && <SpeakButton text={text} lang={lang} label={label} showLabel />}
      </div>
      {text ? (lang ? <InteractiveSentence text={text} lang={lang} /> : <p className="preserve-lines">{text}</p>) : <p className="muted">没有可显示的文字。</p>}
    </section>
  );
}

function TranslationDetails({ notes, vocab }: { notes: string; vocab: VocabItem[] }) {
  const { hasPerm } = useApp();
  return (
    <>
      {notes && <section className="result-block"><h3>用法说明</h3><p className="muted preserve-lines">{notes}</p></section>}
      {!!vocab.length && (
        <section className="result-block">
          <h3>值得收藏的词</h3>
          <div className="stack">{vocab.map((item, index) => hasPerm('vocab.read')
            ? <VocabSaveCard key={index} item={item} />
            : <p key={index}><strong lang={item.lang}>{item.text}</strong> · {item.meaning_zh}</p>)}</div>
        </section>
      )}
    </>
  );
}

function Workspace({ form, busy, error, result, loading, placeholder }: { form: ReactNode; busy: boolean; error: string; result?: ReactNode; loading: string; placeholder: string }) {
  return (
    <div className="work-grid">
      <div className="card work-form">{form}</div>
      <div className="card work-result" aria-live="polite">
        <div className="section-row work-result-heading"><div className="inline-wrap"><Pixel name="letter" size={24}/><h2>结果</h2></div></div>
        {busy ? <Loading label={loading} /> : error ? <ErrorNotice message={error} /> : result || <Empty title="结果会显示在这里" description={placeholder} />}
      </div>
    </div>
  );
}

const translationStyles = { natural: '自然表达', literal: '贴近原文' } satisfies Record<TranslationStyle, string>;

function TextTranslation({ disabled, recalled, onStarted, onCompleted }: TaskProps) {
  const { user, hasPerm, studyTranslation, consumeStudyTranslation } = useApp();
  const [draft, setDraft] = useState(studyTranslation);
  const origin = draft?.origin;
  const [text, setText] = useState(studyTranslation?.text ?? '');
  const [target, setTarget] = useState<TargetLang>('zh');
  const [context, setContext] = useState(studyTranslation?.context ?? '');
  const [style, setStyle] = useState<TranslationStyle>('natural');
  const task = useTask<Translation & { source: string; options?: TranslationOptions }>(onStarted, onCompleted);
  const matchingRecording = (source: string) =>
    hasPerm('vocab.read') && draft?.text.trim() === source.trim() ? draft.recording : undefined;
  const recording = matchingRecording(text);

  useEffect(() => {
    if (studyTranslation) consumeStudyTranslation(studyTranslation);
  }, [studyTranslation, consumeStudyTranslation]);

  useEffect(() => {
    if (recalled && recalled.kind === 'translate') {
      setDraft(undefined);
      setText(recalled.input_text);
      if (recalled.target_lang === 'zh' || recalled.target_lang === 'en' || recalled.target_lang === 'ja') {
        setTarget(recalled.target_lang);
      }
      const options = recalled.translation_options;
      setContext(options?.context ?? '');
      setStyle(options?.style ?? 'natural');
      task.restore({ ...(recalled.result as Translation), source: recalled.input_text, options });
    }
  }, [recalled, task.restore]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const source = text.trim();
    if (!disabled && source) {
      const options = { context: context.trim(), style };
      void task.run(async signal => {
        const translated = await ai.translate({ text: source, target_lang: target, include_vocab: true, expected_user_id: user?.id, ...options }, signal);
        return { ...translated, source, options };
      });
    }
  }
  return (
    <Workspace
      {...task}
      loading="正在翻译并提取词汇…"
      placeholder="翻译完成后，可以点读英日文本并收藏生词。"
      form={
        <form className="form-stack" onSubmit={submit}>
          <div className="section-row"><h2><Pixel name="pencil"/>翻译一段文字</h2>
            {origin && hasPerm('vocab.read') && <a className="text-btn small-copy" href={origin.deck ? studyHash(origin.deck, origin.word) : '#vocab'}>
              {origin.word ? '返回词卡' : origin.deck ? '返回本作词库' : '返回词汇列表'}
            </a>}
          </div>
          <p className="muted">自动提取实用表达，译文会存入历史记录。</p>
          <label>
            原文
            <textarea rows={6} value={text} maxLength={5000} onChange={event => {
              const next = event.target.value;
              if (recording && !matchingRecording(next)) {
                const key = urlKey(recording.url);
                const { currentlyPlayingKey, loadingKey } = audio.getSnapshot();
                if (currentlyPlayingKey === key || loadingKey === key) audio.stop();
              }
              setText(next);
            }} placeholder="在这里输入或粘贴原文…" required disabled={task.busy} />
          </label>
          {recording && <div className="inline-wrap"><SpeakButton text={text} lang={recording.lang} url={recording.url}
            label="听原句原声" showLabel playIcon /></div>}
          <label>
            语境（选填）
            <textarea rows={2} value={context} maxLength={800} onChange={event => setContext(event.target.value)}
              placeholder="例如：学妹在社团会议上对学姐说这句话。" disabled={task.busy} />
          </label>
          <div className="form-row">
            <TargetSelect value={target} onChange={setTarget} disabled={task.busy} />
            <label>
              翻译偏好
              <select value={style} onChange={event => setStyle(event.target.value as TranslationStyle)} disabled={task.busy}>
                <option value="natural">{translationStyles.natural}</option>
                <option value="literal">{translationStyles.literal}</option>
              </select>
            </label>
          </div>
          <div className="form-actions">
            <button className="btn primary" disabled={disabled || task.busy || !text.trim()}>开始翻译 <ArrowRight size={16} /></button>
          </div>
        </form>
      }
      result={task.data && (
        <>
          <TranslationComparison key={JSON.stringify([task.data.source, task.data.translation])} source={task.data.source}
            sourceLang={asLang(task.data.source_lang)} translation={task.data.translation} targetLang={asLang(task.data.target_lang)}
            recording={matchingRecording(task.data.source)} />
          {task.data.options && <section className="result-block" aria-label="本次翻译设置">
            <div className="inline-wrap"><h3>本次翻译设置</h3><span className="badge neutral">{translationStyles[task.data.options.style]}</span></div>
            {task.data.options.context && <p className="muted preserve-lines">语境 · {task.data.options.context}</p>}
          </section>}
          <TranslationDetails notes={task.data.notes} vocab={task.data.vocab} />
        </>
      )}
    />
  );
}

function extractImageFromClipboard(data: DataTransfer | null): File | null {
  if (!data) return null;
  const item = Array.from(data.items ?? []).find(entry => entry.kind === 'file' && entry.type.startsWith('image/'));
  return item?.getAsFile() ?? Array.from(data.files ?? []).find(entry => entry.type.startsWith('image/')) ?? null;
}

function ScreenshotTranslation({ disabled, recalled, onStarted, onCompleted, active }: TaskProps & { active: boolean }) {
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState('');
  const [dragging, setDragging] = useState(false);
  const [target, setTarget] = useState<TargetLang>('zh');
  const [outputLang, setOutputLang] = useState<TargetLang>('zh');
  const [autoRun, setAutoRun] = useState(true);
  const [fileError, setFileError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const pasteBox = useRef<HTMLDivElement>(null);
  const task = useTask<ImageTranslation>(onStarted, onCompleted);
  const { busy } = task;

  useEffect(() => {
    if (recalled && recalled.kind === 'image') {
      setFile(undefined);
      setFileError('');
      setDragging(false);
      setPreview(recalled.thumbnail_url ?? '');
      if (recalled.target_lang === 'zh' || recalled.target_lang === 'en' || recalled.target_lang === 'ja') {
        setTarget(recalled.target_lang);
        setOutputLang(recalled.target_lang);
      }
      task.restore(recalled.result as ImageTranslation);
    }
  }, [recalled, task.restore]);

  const accept = useCallback((image: File, triggerAuto = false) => {
    setFileError('');
    if (!image.size || (!image.type.startsWith('image/') && !/\.(png|jpe?g|webp|gif)$/i.test(image.name))) {
      setFileError('请选择一张非空的图片（支持 PNG、JPEG、WebP、GIF）。');
      return;
    }
    onStarted();
    task.restore();
    setFile(image);
    if (triggerAuto && autoRun && !disabled) {
      setOutputLang(target);
      void task.run(signal => ai.translateImage(image, target, signal));
    }
  }, [autoRun, disabled, target, task, onStarted]);

  useEffect(() => {
    if (!active || busy) return;
    function onWindowPaste(event: ClipboardEvent) {
      if (pasteBox.current && pasteBox.current.contains(event.target as Node | null)) return;
      const image = extractImageFromClipboard(event.clipboardData);
      if (image) {
        event.preventDefault();
        accept(image, true);
      }
    }
    window.addEventListener('paste', onWindowPaste);
    return () => window.removeEventListener('paste', onWindowPaste);
  }, [active, busy, accept]);

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function handleEditablePaste(event: ReactClipboardEvent<HTMLDivElement>) {
    event.preventDefault();
    if (pasteBox.current) pasteBox.current.innerHTML = '';
    if (busy) return;
    const image = extractImageFromClipboard(event.clipboardData);
    if (image) {
      accept(image, true);
    } else {
      setFileError('剪贴板里没有检测到图片，请先截图后再右键粘贴。');
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (file && !busy && !disabled) {
      setOutputLang(target);
      void task.run(signal => ai.translateImage(file, target, signal));
    }
  }

  return (
    <Workspace
      {...task}
      loading="正在识别截图文字并翻译…"
      placeholder="识别出的原文、译文和生词会分开展示，点词即可朗读。"
      form={
        <form className="form-stack" onSubmit={submit}>
          <div className="section-row">
            <div>
              <h2><Pixel name="ticket"/>翻译一张截图</h2>
              <p className="muted">支持<strong>右键直接粘贴</strong>、快捷键 <kbd>⌘ / Ctrl + V</kbd>、拖拽或选图。</p>
            </div>
          </div>

          <input
            ref={input}
            className="sr-only"
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            aria-label="选择截图"
            tabIndex={-1}
            disabled={busy}
            onChange={event => {
              const image = event.target.files?.[0];
              if (image) accept(image, false);
              event.target.value = '';
            }}
          />

          {/* Native right-click paste surface (contentEditable works even on HTTP!) */}
          <div className="paste-zone-wrap">
            <div
              ref={pasteBox}
              className="paste-editable"
              contentEditable={!busy}
              suppressContentEditableWarning
              role="textbox"
              aria-label="右键粘贴截图区域"
              data-placeholder="点这里，右键「粘贴」截图 或 按 ⌘/Ctrl + V"
              onPaste={handleEditablePaste}
              onInput={() => { if (pasteBox.current) pasteBox.current.innerHTML = ''; }}
            />
            <span className="paste-hint-icon" aria-hidden="true"><MousePointerClick size={16} /></span>
          </div>

          <div
            className={`drop-zone ${dragging ? 'dragging' : ''}`}
            onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
            onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }}
            onDrop={event => { event.preventDefault(); setDragging(false); if (event.dataTransfer.files[0] && !busy) accept(event.dataTransfer.files[0], false); }}
          >
            {preview ? (
              <>
                <img
                  className="upload-preview"
                  src={preview}
                  alt="待翻译截图预览"
                  onError={() => { setFileError('无法预览此图片，请换一种格式。'); setFile(undefined); setPreview(''); }}
                />
                <div className="inline-wrap">
                  <span className="muted small-copy image-name">{file ? file.name : '来自历史记录缩略图'}</span>
                  <button type="button" className="icon-btn" disabled={busy} aria-label="移除截图" onClick={() => { setFile(undefined); setPreview(''); onStarted(); task.restore(); }}>
                    <X size={16} />
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="empty-icon"><ImagePlus size={22} /></div>
                <strong>也可以将图片拖到这里</strong>
                <p className="muted small-copy"><Clipboard size={13} /> 上传前会在本机自动压缩（≤ 1280px），更快更省流量</p>
              </>
            )}
            <button type="button" className="btn small" onClick={() => input.current?.click()} disabled={busy}>
              {preview ? '更换图片' : '从本地选择图片'}
            </button>
          </div>

          <label className="switch-label">
            <input type="checkbox" checked={autoRun} onChange={e => setAutoRun(e.target.checked)} />
            <span className="switch-track" />
            粘贴截图后自动开始识别翻译
          </label>

          {fileError && <ErrorNotice message={fileError} />}

          <div className="form-row work-bottom">
            <TargetSelect value={target} onChange={setTarget} disabled={busy} />
            <button className="btn primary" disabled={disabled || busy || !file}>识别并翻译 <ArrowRight size={16} /></button>
          </div>
        </form>
      }
      result={task.data && (
        <>
          <TranslationComparison key={JSON.stringify([task.data.original_text, task.data.translation])} image source={task.data.original_text}
            sourceLang={asLang(task.data.detected_lang)} translation={task.data.translation} targetLang={asLang(outputLang)} />
          <TranslationDetails notes={task.data.notes} vocab={task.data.vocab} />
        </>
      )}
    />
  );
}

function ExpressionCorrection({ disabled, recalled, onStarted, onCompleted }: TaskProps) {
  const [text, setText] = useState('');
  const [lang, setLang] = useState<Lang>('en');
  const [submittedLang, setSubmittedLang] = useState<Lang>('en');
  const [context, setContext] = useState<Context>('daily');
  const task = useTask<Correction>(onStarted, onCompleted);

  useEffect(() => {
    if (recalled && recalled.kind === 'correct') {
      setText(recalled.input_text);
      if (recalled.target_lang === 'en' || recalled.target_lang === 'ja') {
        setLang(recalled.target_lang);
        setSubmittedLang(recalled.target_lang);
      }
      task.restore(recalled.result as Correction);
    }
  }, [recalled, task.restore]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!disabled && text.trim()) {
      setSubmittedLang(lang);
      void task.run(signal => ai.correct({ text: text.trim(), lang, context }, signal));
    }
  }

  return (
    <Workspace
      {...task}
      loading="正在检查表达是否自然…"
      placeholder="查看修改理由，以及不同语气下的地道说法。"
      form={
        <form className="form-stack" onSubmit={submit}>
          <h2><Pixel name="blossom"/>让表达更自然</h2>
          <p className="muted">输入一句想说的话，看看在这个情境下怎么说更合适。</p>
          <div className="form-row">
            <label>
              语言
              <select value={lang} onChange={event => setLang(event.target.value as Lang)} disabled={task.busy}>
                <option value="en">英语</option>
                <option value="ja">日语</option>
              </select>
            </label>
            <label>
              使用场合
              <select value={context} onChange={event => setContext(event.target.value as Context)} disabled={task.busy}>
                <option value="daily">日常口语</option>
                <option value="business">商务正式</option>
                <option value="casual">轻松随意</option>
              </select>
            </label>
          </div>
          <label>
            待检查的表达
            <textarea rows={7} value={text} maxLength={5000} onChange={event => setText(event.target.value)} placeholder={lang === 'en' ? '例如：I look forward to meet you.' : '例如：昨日、友達に会うました。'} required disabled={task.busy} />
          </label>
          <div className="form-actions">
            <button className="btn primary" disabled={disabled || task.busy || !text.trim()}>检查表达 <ArrowRight size={16} /></button>
          </div>
        </form>
      }
      result={task.data && (
        <>
          <div className="result-block">
            <span className={`badge ${task.data.is_natural ? 'scene-real_life' : 'scene-drama'}`}>
              {task.data.is_natural && <CheckCircle2 size={14} />}
              {task.data.is_natural ? '原句表达自然' : '建议调整'}
            </span>
          </div>
          <TextOutput title="推荐表达" text={task.data.corrected} lang={submittedLang} />
          {task.data.summary && <section className="result-block"><h3>点评</h3><p className="muted preserve-lines">{task.data.summary}</p></section>}
          {!!task.data.issues.length && (
            <section className="result-block">
              <h3>逐项修改</h3>
              <ul className="fix-list">
                {task.data.issues.map((issue, index) => (
                  <li key={index}>
                    <div className="inline-wrap"><del lang={submittedLang}>{issue.original_part}</del><ChevronRight size={16} /><strong lang={submittedLang}>{issue.corrected_part}</strong></div>
                    <p>{issue.reason}</p>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!!task.data.alternatives.length && (
            <section className="result-block">
              <h3>其他地道说法</h3>
              {task.data.alternatives.map((item, index) => (
                <div className="alternative" key={index}>
                  <div className="section-row"><span className="badge neutral">{item.style}</span><SpeakButton text={item.sentence} lang={submittedLang} /></div>
                  <InteractiveSentence lang={submittedLang} text={item.sentence} />
                  <p>{item.translation_zh}</p>
                </div>
              ))}
            </section>
          )}
        </>
      )}
    />
  );
}

function previewResultText(item: AiHistoryItem): string {
  if (item.kind === 'correct') return (item.result as Correction).corrected || '';
  return (item.result as Translation | ImageTranslation).translation || '';
}

function formatShortTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function HistoryPanel({
  refreshTick,
  selectedId,
  onSelect,
}: {
  refreshTick: number;
  selectedId?: number;
  onSelect: (item: AiHistoryItem) => void;
}) {
  const [filterKind, setFilterKind] = useState<AiHistoryKind | ''>('');
  const [starredOnly, setStarredOnly] = useState(false);
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [actionError, setActionError] = useState('');

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  const load = useCallback((signal: AbortSignal) => ai.history.list({
    kind: filterKind || undefined, starred: starredOnly || undefined, q: query || undefined, limit: 40,
  }, signal), [filterKind, starredOnly, query, refreshTick]);
  const history = useLoad(load);
  const items = history.data?.items ?? [];
  const total = history.data?.total ?? 0;

  async function updateHistory(action: () => Promise<unknown>) {
    setActionError('');
    try {
      await action();
      history.refresh();
    } catch (failure) {
      setActionError(errorMessage(failure));
    }
  }

  return (
    <section className="card history-section stack" aria-label="AI 翻译历史记录">
      <div className="section-row history-header">
        <div className="inline-wrap">
          <Clock size={18} />
          <h2>最近记录</h2>
          <span className="badge neutral">{total} 条</span>
          <span className="muted small-copy">点开即回显译文与生词，不重复扣额度</span>
        </div>
        {total > 0 && (
          <button type="button" className="btn small" onClick={() => void updateHistory(() => ai.history.clear(false))}>
            <Trash2 size={14} />清空未星标
          </button>
        )}
      </div>

      <div className="history-toolbar">
        <div className="segments">
          <button type="button" aria-pressed={!filterKind && !starredOnly} onClick={() => { setFilterKind(''); setStarredOnly(false); }}>全部</button>
          <button type="button" aria-pressed={filterKind === 'translate'} onClick={() => { setFilterKind('translate'); setStarredOnly(false); }}>文本</button>
          <button type="button" aria-pressed={filterKind === 'image'} onClick={() => { setFilterKind('image'); setStarredOnly(false); }}>截图</button>
          <button type="button" aria-pressed={filterKind === 'correct'} onClick={() => { setFilterKind('correct'); setStarredOnly(false); }}>纠错</button>
          <button type="button" aria-pressed={starredOnly} onClick={() => { setFilterKind(''); setStarredOnly(true); }}>已星标</button>
        </div>
        <label className="search-input history-search">
          <Search size={15} />
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="搜索历史原文或译文…" />
        </label>
      </div>

      {actionError && <ErrorNotice message={actionError} />}
      {history.error ? (
        <ErrorNotice message={history.error} retry={history.retry} />
      ) : !history.data ? (
        <Loading label="加载历史记录…" />
      ) : !items.length ? (
        <Empty title="还没有历史记录" description="使用上方的文本翻译、截图翻译或表达纠错后，记录会自动保存在你的个人账号下。" />
      ) : (
        <div className="history-grid">
          {items.map(item => {
            const meta = kindMeta[item.kind];
            return (
              <div
                key={item.id}
                className={`history-card ${selectedId === item.id ? 'selected' : ''}`}
                onClick={() => onSelect(item)}
                role="button"
                tabIndex={0}
                onKeyDown={e => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect(item); } }}
              >
                <div className="history-card-top">
                  <span className={`badge ${meta.cls}`}>{meta.label}</span>
                  <span className="muted small-copy">{formatShortTime(item.created_at)}</span>
                  <div className="history-card-actions" onClick={e => e.stopPropagation()}>
                    <button
                      type="button"
                      className={`icon-btn star-btn ${item.starred ? 'is-starred' : ''}`}
                      title={item.starred ? '取消星标' : '星标保存'}
                      onClick={() => void updateHistory(() => ai.history.star(item.id, !item.starred))}
                    >
                      <Star size={14} fill={item.starred ? 'currentColor' : 'none'} />
                    </button>
                    <button
                      type="button"
                      className="icon-btn delete-btn"
                      title="删除记录"
                      onClick={() => void updateHistory(() => ai.history.remove(item.id))}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                <div className="history-card-body">
                  {item.thumbnail_url && <img className="history-thumb" src={item.thumbnail_url} alt="历史截图缩略图" loading="lazy" />}
                  <div className="history-copy">
                    <strong className="history-input">{item.input_text || '（无识别文本）'}</strong>
                    <p className="muted small-copy history-output">{previewResultText(item)}</p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default function WorkbenchView({hash}: {hash:string}) {
  const { health, user, hasPerm } = useApp();
  const allowedTabs = tabs.filter(item => hasPerm(item.perm));
  const wantsPdf = new URLSearchParams(hash.split('?')[1]).get('tab') === 'pdf' && hasPerm('ai.translate');
  const [tab, setTab] = useState<Tab>(() => wantsPdf ? 'pdf' : allowedTabs[0]?.id ?? 'translate');
  const [visitedPdf, setVisitedPdf] = useState(wantsPdf);
  useEffect(() => {
    if (wantsPdf) { setVisitedPdf(true); setTab('pdf'); }
  }, [wantsPdf]);
  const [historyTick, setHistoryTick] = useState(0);
  const [recalled, setRecalled] = useState<AiHistoryItem>();
  const activeTab = recalled?.kind === tab || allowedTabs.some(item => item.id === tab) ? tab : (allowedTabs[0]?.id ?? 'translate');
  const llmDisabled = health?.llm_configured === false;
  const quotaExhausted = user ? user.daily_ai_quota >= 0 && user.ai_used_today >= user.daily_ai_quota : false;
  const quotaBadge = user
    ? user.daily_ai_quota < 0
      ? '今日额度：不限'
      : `今日额度：${user.ai_used_today} / ${user.daily_ai_quota}`
    : '';

  const clearSelection = useCallback(() => setRecalled(undefined), []);
  const bumpHistory = useCallback(() => setHistoryTick(t => t + 1), []);

  function handleSelectHistory(item: AiHistoryItem) {
    audio.stop();
    setTab(item.kind);
    setRecalled({ ...item });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  return (
    <div className="view-stack">
      <RoomHeading room="workbench"
        title="AI 工作台"
        description="翻译文字、截图和 PDF，校对英日语表达。"
        action={quotaBadge ? <span className={`badge quota-pill ${quotaExhausted ? 'scene-drama' : 'lang-en'}`}>{quotaBadge}</span> : undefined}
      />
      {llmDisabled && <div className="notice config-notice" role="status"><Sparkles size={18} /><div><strong>AI 服务尚未配置</strong><p>请在服务端配置模型地址和密钥。词汇训练、点读和复习仍可使用。</p></div></div>}
      {quotaExhausted && <div className="notice config-notice" role="status"><Sparkles size={18} /><div><strong>今日 AI 额度已用完</strong><p>当前账号今日 AI 调用次数已达上限，明天自动重置，或联系管理员调整额度。</p></div></div>}

      <div className="card work-tabs" aria-label="工作台功能">
        {allowedTabs.map(({ id, label, icon: Icon }) => (
          <button className="btn" key={id} aria-pressed={activeTab === id} onClick={() => { if (activeTab !== id) audio.stop(); if (id === 'pdf') setVisitedPdf(true); setTab(id); }}>
            <Icon size={16} />{label}
          </button>
        ))}
      </div>

      {visitedPdf && hasPerm('ai.translate') && <div hidden={activeTab !== 'pdf'}>
        <Suspense fallback={<Loading label="正在打开 PDF 工作台…"/>}>
          <PdfLab disabled={llmDisabled || quotaExhausted}/>
        </Suspense>
      </div>}
      {(hasPerm('ai.translate') || recalled?.kind === 'translate') && <div hidden={activeTab !== 'translate'}><TextTranslation disabled={!hasPerm('ai.translate') || llmDisabled || quotaExhausted} recalled={recalled} onStarted={clearSelection} onCompleted={bumpHistory} /></div>}
      {(hasPerm('ai.vision') || recalled?.kind === 'image') && <div hidden={activeTab !== 'image'}><ScreenshotTranslation active={activeTab === 'image'} disabled={!hasPerm('ai.vision') || llmDisabled || quotaExhausted} recalled={recalled} onStarted={clearSelection} onCompleted={bumpHistory} /></div>}
      {(hasPerm('ai.correct') || recalled?.kind === 'correct') && <div hidden={activeTab !== 'correct'}><ExpressionCorrection disabled={!hasPerm('ai.correct') || llmDisabled || quotaExhausted} recalled={recalled} onStarted={clearSelection} onCompleted={bumpHistory} /></div>}

      {activeTab !== 'pdf' && <HistoryPanel refreshTick={historyTick} selectedId={recalled?.kind === activeTab ? recalled.id : undefined} onSelect={handleSelectHistory} />}
    </div>
  );
}
