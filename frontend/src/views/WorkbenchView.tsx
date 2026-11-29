import { ArrowRight, CheckCircle2, ChevronRight, Clipboard, ImagePlus, Languages, MessageSquareText, ScanLine, Sparkles, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ai, errorMessage } from '../lib/api';
import type { Context, Correction, ImageTranslation, Lang, TargetLang, Translation, VocabItem } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { asLang } from '../lib/ui';
import { InteractiveSentence } from '../components/InteractiveSentence';
import { SpeakButton } from '../components/SpeakButton';
import { Empty, ErrorNotice, Loading, ViewHeading } from '../components/Ui';
import { VocabSaveCard } from '../components/VocabSaveCard';

const tabs = [
  { id: 'translate', label: '文本翻译', icon: Languages, perm: 'ai.translate' as const },
  { id: 'image', label: '截图翻译', icon: ScanLine, perm: 'ai.vision' as const },
  { id: 'correct', label: '表达纠错', icon: MessageSquareText, perm: 'ai.correct' as const },
] as const;
type Tab = typeof tabs[number]['id'];

function useTask<Result>() {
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
    setBusy(true); setData(undefined); setError('');
    try {
      const result = await work(controller.signal);
      if (!controller.signal.aborted) { setData(result); refreshUser(); }
    } catch (failure) {
      if (!controller.signal.aborted) { setError(errorMessage(failure)); refreshUser(); }
    } finally { if (running.current === controller) { running.current = null; setBusy(false); } }
  }
  return { data, busy, error, run, clear: () => { setData(undefined); setError(''); } };
}

function TargetSelect({ value, onChange, disabled }: { value: TargetLang; onChange: (value: TargetLang) => void; disabled: boolean }) {
  return <label>目标语言<select value={value} onChange={event => onChange(event.target.value as TargetLang)} disabled={disabled}><option value="zh">中文</option><option value="en">英语</option><option value="ja">日语</option></select></label>;
}

function TextOutput({ title, text, lang, label = '播放全文' }: { title: string; text: string; lang?: Lang; label?: string }) {
  return <section className="result-block"><div className="section-row"><h3>{title}</h3>{lang && text && <SpeakButton text={text} lang={lang} label={label} showLabel />}</div>
    {text ? lang ? <InteractiveSentence text={text} lang={lang} /> : <p className="preserve-lines">{text}</p> : <p className="muted">没有可显示的文字。</p>}</section>;
}

function TranslationDetails({ notes, vocab }: { notes: string; vocab: VocabItem[] }) {
  return <>{notes && <section className="result-block"><h3>用法说明</h3><p className="muted preserve-lines">{notes}</p></section>}
    {!!vocab.length && <section className="result-block"><h3>值得收藏的词</h3><div className="stack">{vocab.map((item, index) => <VocabSaveCard key={`${item.lang}/${item.text}/${index}`} item={item} />)}</div></section>}</>;
}

function Workspace({ form, busy, error, result, loading, placeholder }: { form: ReactNode; busy: boolean; error: string; result?: ReactNode; loading: string; placeholder: string }) {
  return <div className="work-grid"><div className="card work-form">{form}</div><div className="card work-result" aria-live="polite">
    <div className="section-row work-result-heading"><div className="inline-wrap"><Sparkles size={18} /><h2>结果</h2></div></div>
    {busy ? <Loading label={loading} /> : error ? <ErrorNotice message={error} /> : result || <Empty title="结果会显示在这里" description={placeholder} />}
  </div></div>;
}

function TextTranslation({ disabled }: { disabled: boolean }) {
  const [text, setText] = useState('');
  const [target, setTarget] = useState<TargetLang>('zh');
  const task = useTask<Translation>();
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); if (!disabled && text.trim()) void task.run(signal => ai.translate({ text: text.trim(), target_lang: target, include_vocab: true }, signal)); }
  return <Workspace {...task} loading="正在翻译并提取词汇…" placeholder="翻译完成后，可以点读英日文本并收藏生词。"
    form={<form className="form-stack" onSubmit={submit}><h2>翻译一段文字</h2><p className="muted">除了译文，还会提取值得记住的表达。</p>
      <label>原文<textarea rows={9} value={text} maxLength={5000} onChange={event => setText(event.target.value)} placeholder="在这里输入或粘贴原文…" required disabled={task.busy} /></label>
      <div className="form-row work-bottom"><TargetSelect value={target} onChange={setTarget} disabled={task.busy} /><button className="btn primary" disabled={disabled || task.busy || !text.trim()}>开始翻译 <ArrowRight size={16} /></button></div></form>}
    result={task.data && <><TextOutput title="译文" text={task.data.translation} lang={asLang(task.data.target_lang)} /><TranslationDetails notes={task.data.notes} vocab={task.data.vocab} /></>} />;
}

function ScreenshotTranslation({ disabled, active }: { disabled: boolean; active: boolean }) {
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState('');
  const [dragging, setDragging] = useState(false);
  const [target, setTarget] = useState<TargetLang>('zh');
  const [outputLang, setOutputLang] = useState<TargetLang>('zh');
  const [fileError, setFileError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const task = useTask<ImageTranslation>();
  const { busy } = task;

  function accept(image: File) {
    setFileError('');
    if (!image.size || (!image.type.startsWith('image/') && !/\.(png|jpe?g|webp|gif)$/i.test(image.name))) { setFileError('请选择一张非空的图片。'); return; }
    task.clear(); setFile(image);
  }
  useEffect(() => {
    if (!active || busy) return;
    function paste(event: ClipboardEvent) {
      const item = Array.from(event.clipboardData?.items ?? []).find(entry => entry.kind === 'file' && entry.type.startsWith('image/'));
      const image = item?.getAsFile() ?? Array.from(event.clipboardData?.files ?? []).find(entry => entry.type.startsWith('image/'));
      if (image) { event.preventDefault(); accept(image); }
    }
    window.addEventListener('paste', paste);
    return () => window.removeEventListener('paste', paste);
  });
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (file && !busy && !disabled) { setOutputLang(target); void task.run(signal => ai.translateImage(file, target, signal)); }
  }
  return <Workspace {...task} loading="正在识别截图并翻译…" placeholder="识别的原文、译文和生词会分开展示。"
    form={<form className="form-stack" onSubmit={submit}><h2>翻译一张截图</h2><p className="muted">选择文件、拖入图片，或用 <kbd>⌘ / Ctrl + V</kbd> 直接粘贴。</p>
      <input ref={input} className="sr-only" type="file" accept="image/png,image/jpeg,image/webp,image/gif" aria-label="选择截图" tabIndex={-1} disabled={busy} onChange={event => { const image = event.target.files?.[0]; if (image) accept(image); event.target.value = ''; }} />
      <div className={`drop-zone ${dragging ? 'dragging' : ''}`} onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }} onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }} onDrop={event => { event.preventDefault(); setDragging(false); if (event.dataTransfer.files[0] && !busy) accept(event.dataTransfer.files[0]); }}>
        {file && preview ? <><img className="upload-preview" src={preview} alt="待翻译截图预览" onError={() => { setFileError('无法预览此图片，请换一种格式。'); setFile(undefined); setPreview(''); }} /><div className="inline-wrap"><span className="muted small-copy image-name">{file.name}</span><button type="button" className="icon-btn" disabled={busy} aria-label="移除截图" onClick={() => { setFile(undefined); setPreview(''); task.clear(); }}><X size={16} /></button></div></>
          : <><div className="empty-icon"><ImagePlus size={23} /></div><strong>将图片拖到这里</strong><p className="muted small-copy"><Clipboard size={13} /> 也可以直接从剪贴板粘贴</p></>}
        <button type="button" className="btn small" onClick={() => input.current?.click()} disabled={busy}>{file ? '更换图片' : '选择图片'}</button>
      </div><p className="muted small-copy">上传前在本机缩放，最长边不超过 1280 像素。</p>{fileError && <ErrorNotice message={fileError} />}
      <div className="form-row work-bottom"><TargetSelect value={target} onChange={setTarget} disabled={busy} /><button className="btn primary" disabled={disabled || busy || !file}>识别并翻译 <ArrowRight size={16} /></button></div></form>}
    result={task.data && <><TextOutput title="识别原文" text={task.data.original_text} lang={asLang(task.data.detected_lang)} label="播放原文" />
      <TextOutput title="译文" text={task.data.translation} lang={outputLang === 'zh' ? undefined : outputLang} /><TranslationDetails notes={task.data.notes} vocab={task.data.vocab} /></>} />;
}

function ExpressionCorrection({ disabled }: { disabled: boolean }) {
  const [text, setText] = useState('');
  const [lang, setLang] = useState<Lang>('en');
  const [submittedLang, setSubmittedLang] = useState<Lang>('en');
  const [context, setContext] = useState<Context>('daily');
  const task = useTask<Correction>();
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); if (!disabled && text.trim()) { setSubmittedLang(lang); void task.run(signal => ai.correct({ text: text.trim(), lang, context }, signal)); } }
  return <Workspace {...task} loading="正在检查表达是否自然…" placeholder="查看修改理由，以及不同语气下的地道说法。"
    form={<form className="form-stack" onSubmit={submit}><h2>让表达更自然</h2><p className="muted">输入一句想说的话，看看在这个情境下怎么说更合适。</p>
      <div className="form-row"><label>语言<select value={lang} onChange={event => setLang(event.target.value as Lang)} disabled={task.busy}><option value="en">英语</option><option value="ja">日语</option></select></label>
        <label>使用场合<select value={context} onChange={event => setContext(event.target.value as Context)} disabled={task.busy}><option value="daily">日常口语</option><option value="business">商务正式</option><option value="casual">轻松随意</option></select></label></div>
      <label>待检查的表达<textarea rows={7} value={text} maxLength={5000} onChange={event => setText(event.target.value)} placeholder={lang === 'en' ? '例如：I look forward to meet you.' : '例如：昨日、友達に会うました。'} required disabled={task.busy} /></label>
      <div className="form-actions"><button className="btn primary" disabled={disabled || task.busy || !text.trim()}>检查表达 <ArrowRight size={16} /></button></div></form>}
    result={task.data && <><div className="result-block"><span className={`badge ${task.data.is_natural ? 'scene-real_life' : 'scene-drama'}`}>{task.data.is_natural && <CheckCircle2 size={14} />}{task.data.is_natural ? '原句表达自然' : '建议调整'}</span></div>
      <TextOutput title="推荐表达" text={task.data.corrected} lang={submittedLang} />{task.data.summary && <section className="result-block"><h3>点评</h3><p className="muted preserve-lines">{task.data.summary}</p></section>}
      {!!task.data.issues.length && <section className="result-block"><h3>逐项修改</h3><ul className="fix-list">{task.data.issues.map((issue, index) => <li key={index}><div className="inline-wrap"><del lang={submittedLang}>{issue.original_part}</del><ChevronRight size={16} /><strong lang={submittedLang}>{issue.corrected_part}</strong></div><p>{issue.reason}</p></li>)}</ul></section>}
      {!!task.data.alternatives.length && <section className="result-block"><h3>其他地道说法</h3>{task.data.alternatives.map((item, index) => <div className="alternative" key={index}><div className="section-row"><span className="badge neutral">{item.style}</span><SpeakButton text={item.sentence} lang={submittedLang} /></div><InteractiveSentence lang={submittedLang} text={item.sentence} /><p>{item.translation_zh}</p></div>)}</section>}</>} />;
}

export default function WorkbenchView() {
  const { health, user, hasPerm } = useApp();
  const allowedTabs = tabs.filter(item => hasPerm(item.perm));
  const [tab, setTab] = useState<Tab>(() => allowedTabs[0]?.id ?? 'translate');
  const activeTab = allowedTabs.some(item => item.id === tab) ? tab : (allowedTabs[0]?.id ?? 'translate');
  const llmDisabled = health?.llm_configured === false;
  const quotaExhausted = user ? user.daily_ai_quota >= 0 && user.ai_used_today >= user.daily_ai_quota : false;
  const quotaBadge = user
    ? user.daily_ai_quota < 0
      ? '今日额度：不限'
      : `今日额度：${user.ai_used_today} / ${user.daily_ai_quota}`
    : '';
  return <div className="view-stack">
    <ViewHeading
      marker="03 / LANGUAGE LAB"
      title="AI 工作台"
      description="读懂文字和截图，把想说的话说得更自然。"
      action={quotaBadge ? <span className={`badge quota-pill ${quotaExhausted ? 'scene-drama' : 'lang-en'}`}>{quotaBadge}</span> : undefined}
    />
    {llmDisabled && <div className="notice config-notice" role="status"><Sparkles size={18} /><div><strong>AI 服务尚未配置</strong><p>请在服务端配置模型地址和密钥。词汇训练、点读和复习仍可使用。</p></div></div>}
    {quotaExhausted && <div className="notice config-notice" role="status"><Sparkles size={18} /><div><strong>今日 AI 额度已用完</strong><p>当前账号今日 AI 调用次数已达上限，明天自动重置，或联系管理员调整额度。</p></div></div>}
    <div className="card work-tabs" aria-label="工作台功能">{allowedTabs.map(({ id, label, icon: Icon }) => <button className="btn" key={id} aria-pressed={activeTab === id} onClick={() => { if (activeTab !== id) audio.stop(); setTab(id); }}><Icon size={16} />{label}</button>)}</div>
    {hasPerm('ai.translate') && <div hidden={activeTab !== 'translate'}><TextTranslation disabled={llmDisabled || quotaExhausted} /></div>}
    {hasPerm('ai.vision') && <div hidden={activeTab !== 'image'}><ScreenshotTranslation active={activeTab === 'image'} disabled={llmDisabled || quotaExhausted} /></div>}
    {hasPerm('ai.correct') && <div hidden={activeTab !== 'correct'}><ExpressionCorrection disabled={llmDisabled || quotaExhausted} /></div>}
  </div>;
}
