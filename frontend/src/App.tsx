import { BookOpen, Home, BookOpenText, ChevronDown, Gamepad2, Headphones, Layers3, Lock, LogOut, RefreshCw, RotateCcw, ShieldCheck, SlidersHorizontal, Sparkles } from 'lucide-react';
import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ApiError, auth, decks, health, tts } from './lib/api';
import type { Lang, PermissionKey, UserMe } from './lib/api';
import { audio } from './lib/audio';
import type { PlaybackRate } from './lib/audio';
import { AppContext, loadSettings, saveSettings, useAudio } from './lib/settings';
import type { PracticeStart, ReadingPreset, Settings, StudyTranslationDraft } from './lib/settings';
import { useLoad } from './lib/ui';
import { ErrorNotice, Loading } from './components/Ui';
import AuthView from './views/AuthView';
const VocabView = lazy(() => import('./views/VocabView'));
const TodayView = lazy(() => import('./views/TodayView'));

const ReviewView = lazy(() => import('./views/ReviewView'));
const ArcadeView = lazy(() => import('./views/ArcadeView'));
const ReadingView = lazy(() => import('./views/ReadingView'));
const WorkbenchView = lazy(() => import('./views/WorkbenchView'));
const PacksView = lazy(() => import('./views/PacksView'));
const AdminView = lazy(() => import('./views/AdminView'));

type Page = 'today' | 'vocab' | 'review' | 'arcade' | 'reading' | 'workbench' | 'packs' | 'admin';
const compactLabels: Record<Page, string> = {
  today: '今日', vocab: '词汇', review: '复习', arcade: '游戏厅', reading: '阅读', workbench: '翻译', packs: '词库', admin: '管理',
};

const allNav = [
  { id: 'today' as const, label: '今日学习', icon: Home, View: TodayView, check: (has: (p: PermissionKey) => boolean) => has('review.use') && has('vocab.read') },
  { id: 'vocab' as const, label: '词汇训练', icon: BookOpen, View: VocabView, check: (has: (p: PermissionKey) => boolean) => has('vocab.read') },
  { id: 'review' as const, label: '刷题复习', icon: RotateCcw, View: ReviewView, check: (has: (p: PermissionKey) => boolean) => has('review.use') },
  { id: 'arcade' as const, label: '游戏厅', icon: Gamepad2, View: ArcadeView, check: (has: (p: PermissionKey) => boolean) => has('vocab.read') },
  { id: 'reading' as const, label: '阅读理解', icon: BookOpenText, View: ReadingView, check: (has: (p: PermissionKey) => boolean) => has('vocab.read') },
  {
    id: 'workbench' as const,
    label: 'AI 工作台',
    icon: Sparkles,
    View: WorkbenchView,
    check: (has: (p: PermissionKey) => boolean) => has('ai.translate') || has('ai.vision') || has('ai.correct'),
  },
  {
    id: 'packs' as const,
    label: '词库管理',
    icon: Layers3,
    View: PacksView,
    check: (has: (p: PermissionKey) => boolean) => has('vocab.read') || has('packs.import'),
  },
  { id: 'admin' as const, label: '管理后台', icon: ShieldCheck, View: AdminView, check: (has: (p: PermissionKey) => boolean) => has('admin.access') },
];

const hashPage = (hash: string): Page | null => allNav.find(item => `#${item.id}` === hash.split('?')[0])?.id ?? null;
const rates = [0.75, 1, 1.25] as const;
const voiceNames: Record<string, string> = {
  'en-US-AriaNeural': 'Aria · 美式英语',
  'en-US-GuyNeural': 'Guy · 美式英语',
  'en-GB-SoniaNeural': 'Sonia · 英式英语',
  'en-GB-RyanNeural': 'Ryan · 英式英语',
  'ja-JP-NanamiNeural': 'Nanami · 日语',
  'ja-JP-KeitaNeural': 'Keita · 日语',
};

function Preferences({ settings, onChange, canReadVocab }: { settings: Settings; onChange: (settings: Settings) => void; canReadVocab: boolean }) {
  const [open, setOpen] = useState(false);
  const loadVoices = useCallback((signal: AbortSignal) => (canReadVocab ? tts.voices(signal) : Promise.resolve({ en: [], ja: [] })), [canReadVocab]);
  const voices = useLoad(loadVoices);

  useEffect(() => {
    if (!open) return;
    function close(event: KeyboardEvent) { if (event.key === 'Escape') setOpen(false); }
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open]);

  function setSpeed(rate: PlaybackRate) { audio.setRate(rate); onChange({ ...settings, rate }); }

  return (
    <div className="preferences">
      <div className="speed-control segments compact" aria-label="播放速度">
        {rates.map(rate => <button key={rate} aria-pressed={settings.rate === rate} onClick={() => setSpeed(rate)}>{rate}x</button>)}
      </div>
      <button className="btn prefs-trigger" aria-expanded={open} aria-controls="speech-preferences" onClick={() => setOpen(!open)}>
        <SlidersHorizontal size={15} /><span>朗读设置</span><ChevronDown size={13} />
      </button>
      {open && (
        <>
          <button className="prefs-dismiss" aria-label="关闭朗读设置" onClick={() => setOpen(false)} tabIndex={-1} />
          <div className="card prefs-panel form-stack" id="speech-preferences">
            <div className="section-row"><div className="inline-wrap"><Headphones size={16} /><strong>朗读与注音</strong></div></div>
            <div className="segments panel-speed" aria-label="设置播放速度">
              {rates.map(rate => <button key={rate} aria-pressed={settings.rate === rate} onClick={() => setSpeed(rate)}>{rate}x</button>)}
            </div>
            {(['en', 'ja'] as const).map((lang: Lang) => (
              <label key={lang}>
                {lang === 'en' ? '英语' : '日语'}语音
                <select
                  value={settings.voices[lang]}
                  onChange={event => { audio.stop(); onChange({ ...settings, voices: { ...settings.voices, [lang]: event.target.value } }); }}
                >
                  <option value="">系统默认</option>
                  {[...new Set([...(voices.data?.[lang] ?? []), settings.voices[lang]].filter(Boolean))].map(voice => (
                    <option value={voice} key={voice}>{voiceNames[voice] ?? voice}</option>
                  ))}
                </select>
              </label>
            ))}
            <label className="switch-label">
              <input type="checkbox" checked={settings.furigana} onChange={event => onChange({ ...settings, furigana: event.target.checked })} />
              <span className="switch-track" />日语假名注音（Furigana）
            </label>
          </div>
        </>
      )}
    </div>
  );
}

function PlaybackFeedback() {
  const { error } = useAudio();
  return error ? (
    <div className="audio-toast notice error-notice" role="alert">
      <Headphones size={16} /><span>{error}</span><button className="btn small" onClick={audio.stop}>关闭</button>
    </div>
  ) : null;
}

class ViewBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    return this.state.failed
      ? <ErrorNotice message="页面未能加载。可以先使用其他功能，或联网后重试。" retry={() => window.location.reload()} />
      : this.props.children;
  }
}

function NoAccessNotice({ user, onRefresh, onLogout }: { user: UserMe; onRefresh: () => void; onLogout: () => Promise<void> }) {
  return (
    <section className="card pending-access">
      <div className="pending-icon"><Lock size={26} /></div>
      <p className="eyebrow">ACCOUNT READY</p>
      <h2>账号已登录，等待管理员开通权限</h2>
      <p className="muted">
        当前账号 <strong>{user.phone}</strong>（角色：<strong>{user.role_name}</strong>）暂未分配功能权限。
        请联系管理员在后台为您勾选可用模块与 AI 额度后，点击下方按钮立即刷新生效。
      </p>
      <div className="inline-wrap">
        <button className="btn primary" onClick={onRefresh}><RefreshCw size={15} />刷新权限状态</button>
        <button className="btn" onClick={() => void onLogout()}><LogOut size={15} />退出登录</button>
      </div>
    </section>
  );
}

export function App() {
  const [user, setUser] = useState<UserMe | null | undefined>(undefined);
  const [hash, setHash] = useState(() => window.location.hash);
  const requestedPage = hashPage(hash);
  const [settings, setSettings] = useState(loadSettings);
  const [saved, setSaved] = useState<ReadonlySet<string>>(() => new Set());
  const [readingPreset, setReadingPreset] = useState<{ owner: number; draft: ReadingPreset }>();
  const [practice, setPractice] = useState<{ owner: number; start: PracticeStart }>();
  const [handoff, setHandoff] = useState<{ owner: number; draft: StudyTranslationDraft }>();
  const status = useLoad(health);
  const [profileUnavailable, setProfileUnavailable] = useState(false);
  const [logoutState, setLogoutState] = useState<'idle' | 'pending' | 'failed'>('idle');
  const profileRequest = useRef<AbortController | null>(null);

  const loadUser = useCallback(async () => {
    profileRequest.current?.abort();
    const controller = new AbortController();
    profileRequest.current = controller;
    setProfileUnavailable(false);
    try {
      const me = await auth.me(controller.signal);
      if (!controller.signal.aborted) {
        setUser(me);
        setHandoff(old => old?.owner === me.id ? old : undefined);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        audio.stop();
        setUser(null);
        setHandoff(undefined);
        setSaved(new Set());
      } else {
        setProfileUnavailable(true);
      }
    }
  }, []);

  useEffect(() => {
    void loadUser();
    return () => profileRequest.current?.abort();
  }, [loadUser]);

  const hasPerm = useCallback(
    (perm: PermissionKey) => Boolean(user && (user.role_id === 'admin' || user.permissions.includes(perm))),
    [user],
  );

  const canReadVocab = hasPerm('vocab.read');
  const loadDecks = useCallback(
    (signal: AbortSignal) => (user && canReadVocab ? decks.list(signal) : Promise.resolve([])),
    [user, canReadVocab],
  );
  const catalog = useLoad(loadDecks);

  const visibleNav = useMemo(() => allNav.filter(item => item.check(hasPerm)), [hasPerm]);

  useEffect(() => {
    function onNavigation(event: HashChangeEvent) {
      if (hashPage(window.location.hash) !== 'reading') setReadingPreset(undefined);
      if (hashPage(window.location.hash) !== 'review') setPractice(undefined);
      audio.stop();
      setHash(window.location.hash);
      if (hashPage(window.location.hash) !== 'workbench') setHandoff(undefined);
      if (hashPage(new URL(event.oldURL || location.href).hash) !== hashPage(window.location.hash)) window.scrollTo(0, 0);
    }
    window.addEventListener('hashchange', onNavigation);
    return () => window.removeEventListener('hashchange', onNavigation);
  }, []);

  const logout = useCallback(async () => {
    audio.stop();
    if (logoutState === 'pending') return;
    setLogoutState('pending');
    try {
      await auth.logout();
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        setLogoutState('failed');
        return;
      }
    }
    setLogoutState('idle');
    profileRequest.current?.abort();
    setProfileUnavailable(false);
    setUser(null);
    setHandoff(undefined);
    setSaved(new Set());
  }, [logoutState]);

  useEffect(() => { setPractice(undefined); setReadingPreset(undefined); }, [user?.id]);

  if (user === undefined) {
    return (
      <div className="auth-shell">
        <div className="card" style={{ padding: 28, width: 'min(360px, 90vw)' }}>
          {profileUnavailable
            ? <ErrorNotice message="暂时无法确认登录状态。" retry={() => void loadUser()} />
            : <Loading label="正在连接 Kotobit…" />}
        </div>
      </div>
    );
  }

  if (user === null) {
    return (
      <AuthView
        onAuthenticated={me => {
          profileRequest.current?.abort();
          setLogoutState('idle');
          setProfileUnavailable(false);
          window.scrollTo(0, 0);
          setUser(me);
          setHandoff(undefined);
          setSaved(new Set());
          const allowed = allNav.filter(item => item.check(perm => me.role_id === 'admin' || me.permissions.includes(perm)));
          if (!allowed.some(item => item.id === hashPage(window.location.hash))) {
            window.location.hash = allowed.length ? `#${allowed[0].id}` : '';
          }
        }}
      />
    );
  }

  const activeNav = visibleNav.find(item => item.id === requestedPage) ?? visibleNav[0];
  const activePageId = activeNav?.id;

  const navigation = (className: string) => (
    <nav className={className} aria-label="主导航">
      {visibleNav.map(({ id, label, icon: Icon }) => (
        <a
          key={id}
          href={`#${id}`}
          aria-label={label}
          data-short={compactLabels[id]}
          className={id === 'admin' ? 'nav-admin' : undefined}
          aria-current={activePageId === id ? 'page' : undefined}
        >
          <Icon size={17} /><span>{label}</span>
        </a>
      ))}
    </nav>
  );

  const quotaLabel = user.daily_ai_quota < 0 ? 'AI 不限' : `AI ${user.ai_used_today}/${user.daily_ai_quota}`;

  return (
    <AppContext.Provider
      value={{
        settings,
        health: status.data,
        user,
        hasPerm,
        readingPreset: readingPreset?.owner === user.id && hasPerm('ai.story') ? readingPreset.draft : undefined,
        openReading: draft => {
          if (!hasPerm('ai.story') || !hasPerm('vocab.read')) return;
          setReadingPreset({ owner:user.id, draft });
          window.location.hash = '#reading';
        },
        consumeReading: () => setReadingPreset(undefined),
        practiceStart: practice?.owner === user.id ? practice.start : undefined,
        openPractice: start => {
          if (!hasPerm('review.use')) return;
          setPractice({ owner: user.id, start });
          window.location.hash = '#review';
        },
        consumePractice: () => setPractice(undefined),
        studyTranslation: handoff?.owner === user.id && hasPerm('ai.translate') ? handoff.draft : undefined,
        openStudyTranslation: draft => {
          if (!hasPerm('ai.translate')) return;
          audio.stop();
          setHandoff({ owner: user.id, draft });
          window.location.hash = '#workbench';
        },
        consumeStudyTranslation: draft => setHandoff(old => old?.draft === draft ? undefined : old),
        refreshUser: () => { void loadUser(); },
        logout,
        decks: catalog.data,
        decksError: canReadVocab ? catalog.error : undefined,
        refreshCatalog: catalog.refresh,
        saved,
        markSaved: key => setSaved(items => new Set([...items, key])),
      }}
    >
      <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>
        跳到主要内容
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <a href={visibleNav[0] ? `#${visibleNav[0].id}` : '#'} className="brand">
            <span className="brand-icon"><img src="/bit.svg" alt="" width="36" height="36" /></span>
            <span>Kotobit<small>言葉 × Bit</small></span>
          </a>

          {visibleNav.length > 0 && navigation('desktop-nav')}

          <div className="topbar-right">
            {canReadVocab && (
              <Preferences
                settings={settings}
                canReadVocab={canReadVocab}
                onChange={value => { setSettings(value); saveSettings(value); }}
              />
            )}
            <div className="account-pill" title={`${user.display_name || user.phone} · ${user.role_name}`}>
              <span className={`role-dot ${user.role_id === 'admin' ? 'is-admin' : ''}`} />
              <span className="account-name">{user.display_name || user.phone}</span>
              <span className="account-quota">{quotaLabel}</span>
              <button className="account-logout" disabled={logoutState === 'pending'} title="退出登录" aria-label="退出登录" onClick={() => void logout()}>
                <LogOut size={14} />
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="main" id="main-content"
        data-room={activePageId === 'today' || activePageId === 'arcade' ? undefined : activePageId}
        aria-label={activeNav?.label ?? 'Kotobit'} tabIndex={-1}>
        {logoutState === 'failed' && <ErrorNotice message="退出请求未确认，当前账号仍保持登录。" retry={() => void logout()} />}
        {profileUnavailable && <ErrorNotice message="暂时无法刷新账号信息。" retry={() => void loadUser()} />}
        {status.error && (
          <div className="notice config-notice health-warning" role="status">
            <span>暂时无法检查服务状态。</span>
            <button className="btn small" onClick={status.retry}>重试</button>
          </div>
        )}
        {activeNav ? (
          <ViewBoundary key={`${user.id}/${activeNav.id}`}>
            <Suspense fallback={<Loading label="正在打开页面…" />}>
              <activeNav.View key={activeNav.id} hash={hash} />
            </Suspense>
          </ViewBoundary>
        ) : (
          <NoAccessNotice user={user} onRefresh={() => void loadUser()} onLogout={logout} />
        )}
        <footer className="footer">
          <span>KOTOBIT <b>·</b> 英日双语词汇与语境训练</span>
          <span><i /> {status.data ? '服务在线' : status.error ? '连接异常' : '正在连接'} · {user.role_name}</span>
        </footer>
      </main>

      {visibleNav.length > 0 && navigation('mobile-nav')}
      <PlaybackFeedback />
    </AppContext.Provider>
  );
}
