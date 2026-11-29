import { AudioLines, BookOpen, ChevronDown, Headphones, Layers3, RotateCcw, SlidersHorizontal, Sparkles } from 'lucide-react';
import { lazy, Suspense, useEffect, useState } from 'react';
import { decks, health, tts } from './lib/api';
import type { Lang } from './lib/api';
import { audio } from './lib/audio';
import type { PlaybackRate } from './lib/audio';
import { AppContext, loadSettings, saveSettings, useAudio } from './lib/settings';
import type { Settings } from './lib/settings';
import { useLoad } from './lib/ui';
import { Loading } from './components/Ui';
import VocabView from './views/VocabView';

const ReviewView = lazy(() => import('./views/ReviewView'));
const WorkbenchView = lazy(() => import('./views/WorkbenchView'));
const PacksView = lazy(() => import('./views/PacksView'));

const nav = [
  { id: 'vocab', label: '词汇训练', icon: BookOpen, View: VocabView },
  { id: 'review', label: '间隔复习', icon: RotateCcw, View: ReviewView },
  { id: 'workbench', label: 'AI 工作台', icon: Sparkles, View: WorkbenchView },
  { id: 'packs', label: '词库与扩展', icon: Layers3, View: PacksView },
] as const;
type Page = typeof nav[number]['id'];
const pageFromHash = (): Page => nav.find(item => `#${item.id}` === window.location.hash)?.id ?? 'vocab';
const rates = [0.75, 1, 1.25] as const;
const voiceNames: Record<string, string> = { 'en-US-AriaNeural': 'Aria · 美式英语', 'en-US-GuyNeural': 'Guy · 美式英语', 'en-GB-SoniaNeural': 'Sonia · 英式英语', 'en-GB-RyanNeural': 'Ryan · 英式英语', 'ja-JP-NanamiNeural': 'Nanami · 日语', 'ja-JP-KeitaNeural': 'Keita · 日语' };

function Preferences({ settings, onChange }: { settings: Settings; onChange: (settings: Settings) => void }) {
  const [open, setOpen] = useState(false);
  const voices = useLoad(tts.voices);
  useEffect(() => {
    if (!open) return;
    function close(event: KeyboardEvent) { if (event.key === 'Escape') setOpen(false); }
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open]);
  function setSpeed(rate: PlaybackRate) { audio.setRate(rate); onChange({ ...settings, rate }); }
  return <div className="preferences"><div className="speed-control segments compact" aria-label="播放速度">{rates.map(rate => <button key={rate} aria-pressed={settings.rate === rate} onClick={() => setSpeed(rate)}>{rate}x</button>)}</div>
    <button className="btn prefs-trigger" aria-expanded={open} aria-controls="speech-preferences" onClick={() => setOpen(!open)}><SlidersHorizontal size={16} /><span>朗读设置</span><ChevronDown size={13} /></button>
    {open && <><button className="prefs-dismiss" aria-label="关闭朗读设置" onClick={() => setOpen(false)} tabIndex={-1} /><div className="card prefs-panel form-stack" id="speech-preferences">
      <div className="section-row"><div className="inline-wrap"><Headphones size={17} /><strong>朗读设置</strong></div></div>
      <div className="segments panel-speed" aria-label="设置播放速度">{rates.map(rate => <button key={rate} aria-pressed={settings.rate === rate} onClick={() => setSpeed(rate)}>{rate}x</button>)}</div>
      {(['en', 'ja'] as const).map((lang: Lang) => <label key={lang}>{lang === 'en' ? '英语' : '日语'}语音<select value={settings.voices[lang]} onChange={event => { audio.stop(); onChange({ ...settings, voices: { ...settings.voices, [lang]: event.target.value } }); }}><option value="">系统默认</option>
        {[...new Set([...(voices.data?.[lang] ?? []), settings.voices[lang]].filter(Boolean))].map(voice => <option value={voice} key={voice}>{voiceNames[voice] ?? voice}</option>)}</select></label>)}
      {voices.error && <button className="text-btn small-copy" onClick={voices.retry}>语音列表加载失败，点此重试</button>}
      <label className="switch-label"><input type="checkbox" checked={settings.furigana} onChange={event => onChange({ ...settings, furigana: event.target.checked })} /><span className="switch-track" />假名注音</label>
    </div></>}
  </div>;
}

function PlaybackFeedback() {
  const { error } = useAudio();
  return error ? <div className="audio-toast notice error-notice" role="alert"><Headphones size={16} /><span>{error}</span><button className="btn small" onClick={audio.stop}>关闭</button></div> : null;
}

export function App() {
  const [page, setPage] = useState(pageFromHash);
  const [settings, setSettings] = useState(loadSettings);
  const [saved, setSaved] = useState<ReadonlySet<string>>(() => new Set());
  const status = useLoad(health);
  const catalog = useLoad(decks.list);
  useEffect(() => {
    function onNavigation() { audio.stop(); setPage(pageFromHash()); window.scrollTo(0, 0); }
    window.addEventListener('hashchange', onNavigation);
    return () => window.removeEventListener('hashchange', onNavigation);
  }, []);
  const { View, label } = nav.find(item => item.id === page) ?? nav[0];
  const navigation = (className: string) => <nav className={className} aria-label="主导航">{nav.map(({ id, label, icon: Icon }) => <a key={id} href={`#${id}`} aria-current={page === id ? 'page' : undefined}><Icon size={18} /><span>{label}</span></a>)}</nav>;
  return <AppContext.Provider value={{ settings, health: status.data, decks: catalog.data, decksError: catalog.error, refreshCatalog: catalog.refresh, saved, markSaved: key => setSaved(items => new Set([...items, key])) }}>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>跳到主要内容</a>
    <header className="topbar"><div className="topbar-inner"><a href="#vocab" className="brand"><span className="brand-icon"><AudioLines size={21} strokeWidth={2.3} /></span><span>Kotobit<small> 英日语境训练</small></span></a>
      {navigation('desktop-nav')}<Preferences settings={settings} onChange={value => { setSettings(value); saveSettings(value); }} /></div></header>
    <main className="main" id="main-content" aria-label={label} tabIndex={-1}>
      {status.error && <div className="notice config-notice health-warning" role="status"><span>暂时无法检查服务状态。</span><button className="btn small" onClick={status.retry}>重试</button></div>}
      <Suspense fallback={<Loading label="正在打开页面…" />}><View key={page} /></Suspense>
      <footer className="footer"><span>KOTOBIT <b>·</b> 英日双语词汇与语境训练</span><span><i /> {status.data ? '服务在线' : status.error ? '连接异常' : '正在连接'}</span></footer>
    </main>
    {navigation('mobile-nav')}<PlaybackFeedback />
  </AppContext.Provider>;
}
