import {
  AlertTriangle, ArrowLeft, ArrowRight, BarChart3, CheckCircle2, Eye, Flame,
  HelpCircle, Keyboard, NotebookPen, ListMusic, Pause, Play, Repeat,
  RotateCcw, Shuffle, SkipBack, SkipForward, Sparkles, Trophy, Volume2, XCircle, Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, errorMessage, review } from '../lib/api';
import type { Deck, Lang, QuizCard, Rating } from '../lib/api';
import { audio } from '../lib/audio';
import { finishQuestion, newRound, readRound, roundKey, writeRound } from '../lib/reviewResume';
import type { CardKind, PracticeMode, ReviewRound } from '../lib/reviewResume';
import { animeVideoDecks, originalDialogueLabel, reviewExample } from '../lib/sceneMedia';
import { HistoryButton, Notebook } from '../components/WordHistory';
import { RoundRecap } from '../components/RoundRecap';
import './practice.css';
import { VideoQuestion } from '../components/VideoQuestion';
import { useApp, useAudio } from '../lib/settings';
import { decksForLang, groupDecksByCategory, registerLabel, useLoad } from '../lib/ui';
import { InteractiveSentence } from '../components/InteractiveSentence';
import { MnemonicCard } from '../components/MnemonicCard';
import { SpeakButton } from '../components/SpeakButton';
import { StoryPanel, useStory } from '../components/StoryPanel';
import { MistakeBookPanel } from '../components/MistakeBook';
import { AnalyticsPanel, StudyPlanBanner } from '../components/StudyInsights';
import { Empty, ErrorNotice, LangBadge } from '../components/Ui';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel, type Motif } from '../rooms/Pixel';

interface SessionItem {
  key: string;
  card: QuizCard;
  kind: CardKind;
  isRetry: boolean;
}

interface GradeAttempt {
  requestId: string;
  rating: Rating;
  status: 'waiting' | 'saving' | 'saved' | 'advanced';
}

const modeOptions: { id: PracticeMode; name: string; desc: string; icon: Motif; badge?: string }[] = [
  { id: 'mix', name: '混合闯关', desc: '自动混排听音、语境填空与拼写，记忆最牢', icon: 'star', badge: '推荐' },
  { id: 'video', name: '看片选义', desc: '看本作动画片段，选择词义', icon: 'ticket' },
  { id: 'listen', name: '听音选义', desc: '先听地道发音再选释义，训练听力反射', icon: 'phones' },
  { id: 'cloze', name: '语境填空', desc: '用动漫/生活例句挖空 4 选 1，练实战语感', icon: 'book' },
  { id: 'type', name: '拼写听写', desc: '看释义听发音，输入英文或日语假名', icon: 'pencil' },
  { id: 'flashcard', name: '极简闪卡', desc: '居中专注快刷，Space 翻面 + 1–4 评分', icon: 'notes' },
  { id: 'playlist', name: '磨耳朵连播', desc: '单词与例句连续播放，退出后从头开始', icon: 'cup' },
];

const ratings: { id: Rating; name: string }[] = [
  { id: 1, name: '忘记' },
  { id: 2, name: '困难' },
  { id: 3, name: '记住' },
  { id: 4, name: '简单' },
];

function escapeRegex(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function buildClozeParts(card: QuizCard): { before: string; match: string; after: string; translation: string; source: string; full: string } | null {
  const ex = card.examples[0];
  if (!ex) return null;
  const sent = ex.sentence;
  const head = card.text.trim();
  if (!head) return null;

  let m: RegExpMatchArray | null = null;
  if (card.lang === 'en') {
    const exact = new RegExp(`\\b${escapeRegex(head)}(?:s|es|ed|d|ing)?\\b`, 'i');
    m = sent.match(exact);
    if (!m && head.length >= 5) {
      const stem = head.endsWith('e') ? head.slice(0, -1) : head;
      m = sent.match(new RegExp(`\\b${escapeRegex(stem)}[a-z]{0,4}\\b`, 'i'));
    }
  } else {
    m = sent.match(new RegExp(escapeRegex(head)));
    if (!m && head.length >= 2) {
      // Match Japanese verb/i-adj stem (drop last kana)
      const stem = head.slice(0, -1);
      m = sent.match(new RegExp(`${escapeRegex(stem)}[ぁ-ゖ]{0,3}`));
    }
  }
  if (!m || m.index === undefined) return null;
  return {
    before: sent.slice(0, m.index),
    match: m[0],
    after: sent.slice(m.index + m[0].length),
    translation: ex.translation_zh,
    source: ex.source_title,
    full: sent,
  };
}

function resolveKind(mode: PracticeMode, card: QuizCard, index: number): CardKind {
  const hasCloze = Boolean(buildClozeParts(card)) && card.distractors.length >= 2;
  const hasChoices = card.distractors.length >= 2;
  if (mode === 'flashcard') return 'flashcard';
  if (mode === 'type') return 'type';
  if (mode === 'video') return card.distractors.length ? 'video' : 'flashcard';
  if (mode === 'cloze') return hasCloze ? 'cloze' : hasChoices ? 'listen' : 'flashcard';
  if (mode === 'listen') return hasChoices ? 'listen' : 'flashcard';
  // Smart mix: rotate across listen -> cloze -> type
  const cycle: CardKind[] = ['listen', 'cloze', 'listen', 'cloze', 'type'];
  const pick = cycle[index % cycle.length];
  if (pick === 'cloze' && !hasCloze) return hasChoices ? 'listen' : 'type';
  if (pick === 'listen' && !hasChoices) return 'type';
  return pick;
}

function deterministicShuffle<T>(items: T[], seed: number): T[] {
  const arr = [...items];
  let s = (seed * 9301 + 49297) % 233280;
  for (let i = arr.length - 1; i > 0; i--) {
    s = (s * 9301 + 49297) % 233280;
    const j = s % (i + 1);
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function typingTarget(card: QuizCard) {
  return card.lang === 'ja' && card.reading ? card.reading : card.text;
}

function normalizeAnswer(value: string, lang: Lang) {
  const cleaned = value.trim().replace(/\s+/g, ' ');
  return lang === 'en' ? cleaned.toLowerCase() : cleaned;
}

function PlaylistStage({ cards, deck, onExit }: { cards: QuizCard[]; deck?: Deck; onExit: () => void }) {
  const { settings } = useApp();
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [loopDeck, setLoopDeck] = useState(true);
  const [showTranslation, setShowTranslation] = useState(true);
  const [phase, setPhase] = useState<'word' | 'example' | 'pause'>('word');
  const timerRef = useRef<number | null>(null);
  const cancelRef = useRef(false);

  const index = (position % cards.length + cards.length) % cards.length;
  const card = cards[index];
  const example = card && reviewExample(card.examples, deck);
  const recordingLabel = example && originalDialogueLabel(example);

  useEffect(() => {
    cancelRef.current = false;
    if (!playing || !card) {
      audio.stop();
      return;
    }

    let active = true;
    const clearTimer = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
    const wait = (ms: number) => new Promise<void>(resolve => {
      clearTimer();
      timerRef.current = window.setTimeout(() => { timerRef.current = null; resolve(); }, ms);
    });
    const waitUntilAudioIdle = () => new Promise<void>(resolve => {
      const check = () => {
        const snap = audio.getSnapshot();
        if (!snap.currentlyPlayingKey && !snap.loadingKey) {
          unsub();
          resolve();
        }
      };
      const unsub = audio.subscribe(check);
      // Safety check after microtask in case it already finished
      window.setTimeout(check, 60);
    });

    async function runCard() {
      if (!active || !card) return;
      setPhase('word');
      await audio.playText(card.text, card.lang, { reading: card.reading, rate: settings.rate, voice: settings.voices[card.lang] || undefined });
      await waitUntilAudioIdle();
      if (!active || cancelRef.current) return;

      if (example) {
        setPhase('pause');
        await wait(750);
        if (!active || cancelRef.current) return;
        setPhase('example');
        if (example.audio_url) {
          await audio.playUrl(example.audio_url, { rate: settings.rate });
        } else {
          await audio.playText(example.sentence, card.lang, { rate: settings.rate, voice: settings.voices[card.lang] || undefined });
        }
        await waitUntilAudioIdle();
        if (!active || cancelRef.current) return;
      }

      setPhase('pause');
      await wait(1250);
      if (!active || cancelRef.current) return;

      if (index + 1 < cards.length || loopDeck) {
        setPosition(p => p + 1);
      } else {
        setPlaying(false);
      }
    }

    void runCard();
    return () => {
      active = false;
      cancelRef.current = true;
      clearTimer();
      audio.stop();
    };
  }, [position, index, playing, loopDeck, card, example, settings.rate, settings.voices, cards.length]);

  if (!card) return null;

  return (
    <div className="practice-shell">
      <div className="practice-hud">
        <button type="button" className="btn small" onClick={() => { audio.stop(); onExit(); }}>
          <ArrowLeft size={15} />返回模式选择
        </button>
        <div className="hud-progress">
          <span>磨耳朵连播 <b>{index + 1} / {cards.length}</b></span>
          <progress value={index + 1} max={cards.length} />
        </div>
        <span className="badge lang-en"><ListMusic size={12} /> {playing
          ? phase === 'word' ? '正在读词' : phase === 'example' ? '正在播放例句' : '切换中'
          : '已暂停'}</span>
      </div>

      <article className={`card practice-card playlist-card word-${card.lang}`}>
        <div className="section-row">
          <div className="inline-wrap">
            <LangBadge lang={card.lang} full />
            {card.pitch_or_pos && <span className="badge neutral">{card.pitch_or_pos}</span>}
            {card.register_tag && <span className="badge neutral">{registerLabel(card.register_tag)}</span>}
          </div>
          <label className="switch-label small-copy">
            <input type="checkbox" checked={showTranslation} onChange={e => setShowTranslation(e.target.checked)} />
            <span className="switch-track" />显示中文
          </label>
        </div>

        <div className="playlist-hero">
          <h2 lang={card.lang}>{card.text}</h2>
          {card.reading && <p className="playlist-reading" lang={card.lang}>{card.reading}</p>}
          {showTranslation && <p className="playlist-meaning">{card.meaning_zh}</p>}
        </div>

        {example && (
          <div className={`playlist-example ${phase === 'example' ? 'is-speaking' : ''}`}>
            {recordingLabel && <p className="muted small-copy">{recordingLabel} · {example.source_title}</p>}
            <InteractiveSentence text={example.sentence} lang={card.lang} className="example-sentence" />
            {showTranslation && <p className="translation-line">{example.translation_zh}</p>}
          </div>
        )}

        <div className="playlist-controls">
          <button type="button" className="icon-btn" aria-label="上一词" onClick={() => setPosition(p => p - 1)}>
            <SkipBack size={18} />
          </button>
          <button type="button" className="btn primary playlist-play-btn" onClick={() => setPlaying(p => !p)}>
            {playing ? <><Pause size={18} />暂停连播</> : <><Play size={18} />继续连播</>}
          </button>
          <button type="button" className="icon-btn" aria-label="下一词" onClick={() => setPosition(p => p + 1)}>
            <SkipForward size={18} />
          </button>
          <button type="button" className="btn small" aria-pressed={loopDeck} onClick={() => setLoopDeck(v => !v)}>
            <Repeat size={14} />循环本组
          </button>
        </div>
      </article>
    </div>
  );
}

function PostcardReceipt({ owner }: { owner: number }) {
  const load = useCallback((signal: AbortSignal) => review.journal(owner, signal), [owner]);
  const { data } = useLoad(load);
  const ready = data && data.week[6] >= 5;
  return <a className="btn primary" href={ready ? '#today?postcard=' + data.study_date : '#today'}>
    {ready ? '查看今日明信片' : data ? `回到今日学习 · 还差 ${5 - data.week[6]} 词收信` : '回到今日学习'} <ArrowRight size={16} />
  </a>;
}

type ReviewTab = 'practice' | 'mistakes' | 'analytics' | 'notes';

export default function ReviewView({ hash }: { hash: string }) {
  const { user } = useApp();
  const tab = new URLSearchParams(hash.split('?')[1]).get('tab');
  const subTab = tab === 'mistakes' || tab === 'notes' || tab === 'analytics' ? tab : 'practice';
  return user ? <ReviewPractice key={user.id} owner={user.id} subTab={subTab} /> : null;
}

function setSubTab(tab: ReviewTab) {
  window.location.hash = tab === 'practice' ? '#review' : '#review?tab=' + tab;
}

function ReviewPractice({ owner, subTab }: { owner: number; subTab: ReviewTab }) {
  const app = useApp();
  const audioSnap = useAudio();
  const [deck, setDeck] = useState(() => app.practiceStart && 'deck' in app.practiceStart ? app.practiceStart.deck : '');
  const [lang, setLang] = useState<Lang | ''>('');
  const [start] = useState(app.practiceStart);
  const [limit, setLimit] = useState<ReviewRound['limit']>(start ? 5 : 15);
  const [mode, setMode] = useState<PracticeMode>(start ? 'flashcard' : 'mix');

  const [active, setActive] = useState(false);
  const [loadingQuiz, setLoadingQuiz] = useState(false);
  const [planSession, setPlanSession] = useState(false);
  const [loadError, setLoadError] = useState('');

  const [rawCards, setRawCards] = useState<QuizCard[]>([]);
  const [queue, setQueue] = useState<SessionItem[]>([]);
  const [cursor, setCursor] = useState(0);
  const [round, setRound] = useState<ReviewRound | null>(() => readRound(owner));
  const latest = useRef(round);
  const [resumeOffset, setResumeOffset] = useState(0);
  const [storageUnavailable, setStorageUnavailable] = useState(false);
  const noStorage = useRef(false);
  const mounted = useRef(false);
  const loadingSequence = useRef(0);
  const firstPassTotal = round?.firstPassTotal ?? 0, firstPassCorrect = round?.firstPassCorrect ?? 0;
  const maxStreak = round?.best ?? 0, streak = round?.streak ?? 0, retryCount = round?.retries ?? 0;

  // Per-card interaction state
  const [answered, setAnswered] = useState<null | { correct: boolean; picked?: string }>(null);
  const [revealed, setRevealed] = useState(false);
  const [showContextHint, setShowContextHint] = useState(false);
  const [typed, setTyped] = useState('');
  const [typeHintLen, setTypeHintLen] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<{ message: string; retryGrade: boolean } | null>(null);
  const [answerConfirmed, setAnswerConfirmed] = useState(false);
  const gradeRef = useRef<GradeAttempt | null>(null);
  const [storyLang, setStoryLang] = useState<Lang>('ja');

  const cardShownAt = useRef<number>(Date.now());
  const typeInputRef = useRef<HTMLInputElement>(null);
  const story = useStory();

  const stats = useLoad(review.stats);
  const works = useMemo(() => animeVideoDecks(app.decks ?? []), [app.decks]);
  const link = new URLSearchParams(window.location.hash.split('?')[1]);
  const linkedDeck = link.get('mode') === 'video' ? link.get('deck') : null;
  const appliedLink = useRef<string | null>(null);
  useEffect(() => {
    if (!linkedDeck) { appliedLink.current = null; return; }
    if (appliedLink.current === linkedDeck) return;
    const work = works.find(item => item.id === linkedDeck);
    if (work) {
      appliedLink.current = linkedDeck;
      gradeRef.current = null;
      setActive(false);
      setDeck(work.id);
      setLang(work.lang === 'mixed' ? '' : work.lang);
      setMode('video');
    }
  }, [linkedDeck, works]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; gradeRef.current = null; };
  }, []);

  useEffect(() => {
    if (!start) return;
    app.consumePractice();
    // Never replace a checkpoint (including an unacknowledged grade) on a shortcut.
    if (latest.current?.remaining.length) void resumeSession();
    else if (start.kind === 'deck') void startSession();
    else if (start.kind === 'due') void startSession({ dueOnly: true });
    else if (start.kind !== 'resume') void startSession(start.kind === 'daily' ? { dailyPlan: true } : { recovery: true });
  }, [start]);

  useEffect(() => {
    if (subTab === 'practice') return;
    loadingSequence.current++;
    setLoadingQuiz(false);
    if (active) exitSession();
  }, [subTab]);

  function acceptExternal() {
    const saved = readRound(owner);
    latest.current = saved;
    setRound(saved);
    gradeRef.current = null;
    audio.stop();
    setActive(false);
    setLoadError('这轮练习已在其他页面更新，请从大厅继续。');
  }

  useEffect(() => {
    function changed(event: StorageEvent) {
      if (event.key !== roundKey(owner) && event.key !== null) return;
      const saved = readRound(owner);
      if (saved?.id === latest.current?.id && saved?.version === latest.current?.version) return;
      if (active && mode !== 'playlist') acceptExternal();
      else { latest.current = saved; setRound(saved); }
    }
    window.addEventListener('storage', changed);
    return () => window.removeEventListener('storage', changed);
  }, [owner, active, mode]);

  function remember(next: ReviewRound | null): boolean {
    if (!mounted.current) return false;
    const previous = latest.current?.remaining.length ? latest.current : null;
    if (!noStorage.current) {
      const status = writeRound(owner, next, previous);
      if (status === 'changed') { acceptExternal(); return false; }
      if (status === 'unavailable') { noStorage.current = true; setStorageUnavailable(true); }
    }
    latest.current = next;
    setRound(next);
    return true;
  }

  function chooseMode(next: PracticeMode) {
    if (next === 'video' && !works.some(item => item.id === deck)) {
      const work = works.find(item => item.lang === lang) ?? works[0];
      if (!work) return;
      setDeck(work.id);
      setLang(work.lang === 'mixed' ? '' : work.lang);
    }
    setMode(next);
  }

  const currentItem = queue[cursor];
  const card = currentItem?.card;
  const complete = active && mode !== 'playlist' && rawCards.length > 0 && cursor >= queue.length;

  const speakWord = useCallback((c: QuizCard) => {
    void audio.playText(c.text, c.lang, {
      reading: c.reading, rate: app.settings.rate,
      voice: app.settings.voices[c.lang] || undefined,
    });
  }, [app.settings.rate, app.settings.voices]);

  const speakExample = useCallback((c: QuizCard) => {
    const ex = c.examples[0];
    if (!ex) { speakWord(c); return; }
    if (ex.audio_url) {
      void audio.playUrl(ex.audio_url, { rate: app.settings.rate });
    } else {
      void audio.playText(ex.sentence, c.lang, {
        rate: app.settings.rate,
        voice: app.settings.voices[c.lang] || undefined,
      });
    }
  }, [app.settings.rate, app.settings.voices, speakWord]);

  async function startSession(override?: { dailyPlan?: boolean; wordIds?: number[]; recovery?: boolean; dueOnly?: boolean }) {
    audio.stop();
    story.reset();
    const sequence = ++loadingSequence.current;
    setLoadingQuiz(true);
    setLoadError('');
    try {
      const dailyPlan = Boolean(override?.dailyPlan);
      const ids = override?.recovery ? (await review.journal(owner)).recovery_ids : override?.wordIds;
      if (!mounted.current || sequence !== loadingSequence.current) return;
      if (override?.recovery && !ids?.length) {
        setLoadError('游戏错词已练过或还没到复习时间。');
        return;
      }
      const params = dailyPlan
        ? { daily_plan: true, limit }
        : ids?.length
          ? { word_ids: ids.join(',') }
          : { deck_id: deck || undefined, lang: lang || undefined, limit, due_only: override?.dueOnly, video_only: mode === 'video' ? true : undefined };
      const cards = await review.quiz({ ...params, expected_user_id: owner });
      if (!mounted.current || sequence !== loadingSequence.current) return;
      if (!cards.length) {
        setLoadError(override?.dueOnly ? '目前已没有到期词，可以稍后再来。' : dailyPlan ? '今天的计划里暂时没有待学词。你可以在下方自由练习。' : mode === 'video'
          ? '这部作品目前没有到期或未学的视频词。可换一部作品继续。' : '当前筛选条件下没有可练习的词汇，试试换一个词库或语言。');
        return;
      }
      setPlanSession(dailyPlan);
      const sessionMode = (dailyPlan && mode === 'playlist') || (override && mode === 'video') ? 'mix' : mode;
      setMode(sessionMode);
      setRawCards(cards);
      const items: SessionItem[] = cards.map((c, idx) => ({
        key: `init-${c.id}-${idx}`,
        card: c,
        kind: resolveKind(sessionMode, c, idx),
        isRetry: false,
      }));
      if (sessionMode !== 'playlist') {
        const fresh = newRound(owner, sessionMode, params.deck_id ?? '', lang, limit, dailyPlan,
          items.map(item => ({ id: item.card.id, kind: item.kind, retry: false })));
        if (override?.dueOnly) fresh.dueOnly = true;
        if (!remember(fresh)) return;
      }
      setQueue(items);
      setCursor(0);
      setResumeOffset(0);
      setAnswered(null);
      setRevealed(false);
      setShowContextHint(false);
      setTyped('');
      setTypeHintLen(0);
      setSubmitError(null);
      cardShownAt.current = Date.now();
      setActive(true);
    } catch (failure) {
      if (mounted.current && sequence === loadingSequence.current) setLoadError(errorMessage(failure));
    } finally {
      if (mounted.current && sequence === loadingSequence.current) setLoadingQuiz(false);
    }
  }

  async function resumeSession() {
    const saved = latest.current;
    if (!saved?.remaining.length || loadingQuiz) return;
    const sequence = ++loadingSequence.current;
    setLoadingQuiz(true); setLoadError('');
    try {
      const cards = await review.quiz({ resume: true, expected_user_id: owner, word_ids: saved.ids.join(','),
        deck_id: saved.deck || undefined, video_only: saved.mode === 'video' || undefined });
      if (!mounted.current || sequence !== loadingSequence.current || latest.current !== saved) return;
      const byId = new Map(cards.map(c => [c.id, c]));
      if (saved.ids.some(id => !byId.has(id))) {
        setLoadError('这轮的词条、词库或视频已移除，或当前账号已无权读取。请放弃本轮或重新开始练习。');
        return;
      }
      let restored = saved;
      if (saved.pending?.action === 'master') {
        // Master has no request receipt. Reconcile its current server state without repeating the write.
        const state = byId.get(saved.remaining[0].id)!.review_state;
        restored = state.state === 2 && state.stability === 3650 ? finishQuestion(saved, 4)
          : { ...saved, version: saved.version + 1, pending: null };
        if (!remember(restored)) return;
      }
      if (restored.remaining.some(slot => slot.kind === 'cloze' && !buildClozeParts(byId.get(slot.id)!))) {
        setLoadError('本轮填空题的例句已变更，无法恢复原题。请放弃本轮或重新开始练习。');
        return;
      }
      const items = restored.remaining.map((slot, index) => ({
        key: `restored-${restored.done + index}-${slot.id}`, card: byId.get(slot.id)!, kind: slot.kind, isRetry: slot.retry,
      }));
      audio.stop(); story.reset();
      appliedLink.current = linkedDeck;
      setDeck(restored.deck); setLang(restored.lang); setLimit(restored.limit); setMode(restored.mode);
      setPlanSession(restored.plan); setRawCards(restored.ids.map(id => byId.get(id)!));
      setQueue(items); setCursor(0); setResumeOffset(restored.done); setActive(true);
    } catch (failure) {
      if (mounted.current && sequence === loadingSequence.current) setLoadError(
        failure instanceof ApiError && (failure.status === 404 || failure.status === 403)
          ? '当前无法访问本轮词库或视频。已确认的评分仍保留，可以放弃本轮或稍后重试。' : errorMessage(failure),
      );
    } finally {
      if (mounted.current && sequence === loadingSequence.current) setLoadingQuiz(false);
    }
  }

  function exitSession() {
    gradeRef.current = null;
    audio.stop();
    setActive(false);
    stats.refresh();
    app.refreshCatalog();
  }

  // Auto-play audio on card change for listen/type modes
  useEffect(() => {
    if (!active || mode === 'playlist' || !currentItem || !card) return;
    cardShownAt.current = Date.now();
    gradeRef.current = null;
    setSubmitting(false);
    setAnswerConfirmed(false);
    setAnswered(null);
    setRevealed(false);
    setShowContextHint(false);
    setTyped('');
    setTypeHintLen(0);
    setSubmitError(null);
    const saved = latest.current;
    if (saved?.pending?.action === 'grade' && saved.remaining[0]?.id === card.id) {
      const rating = saved.pending.rating;
      gradeRef.current = { requestId: `${saved.id}-${saved.done}`, rating, status: 'waiting' };
      if (currentItem.kind !== 'flashcard') setAnswered({ correct: rating >= 3 });
      setRevealed(true);
      setSubmitError({ message: '上次评分的回执未确认。重试会核对同一次评分。', retryGrade: true });
      return () => { gradeRef.current = null; };
    }
    if (saved && saved.remaining[0]?.id === card.id) {
      const details = saved.cardState ?? { shownAt: Date.now(), hints: 0, flipped: false };
      if (!saved.cardState && !remember({ ...saved, version: saved.version + 1, cardState: details })) return;
      cardShownAt.current = details.shownAt;
      setRevealed(currentItem.kind === 'flashcard' && details.flipped);
      setShowContextHint(['flashcard', 'cloze'].includes(currentItem.kind) && details.hints > 0);
      if (currentItem.kind === 'type' && details.hints) {
        setTypeHintLen(details.hints);
        setTyped(typingTarget(card).slice(0, details.hints));
      }
    }
    if (currentItem.kind === 'listen' || currentItem.kind === 'type') {
      speakWord(card);
    }
    if (currentItem.kind === 'type') {
      requestAnimationFrame(() => typeInputRef.current?.focus());
    }
    return () => { gradeRef.current = null; };
  }, [active, mode, cursor, currentItem?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const cloze = useMemo(() => (card ? buildClozeParts(card) : null), [card]);

  const choices = useMemo(() => {
    if (!card || !currentItem) return [];
    const chooseMeaning = currentItem.kind === 'listen' || currentItem.kind === 'video';
    const correctOption = {
      id: `correct-${card.id}`,
      isCorrect: true,
      label: chooseMeaning ? card.meaning_zh : card.text,
      sub: chooseMeaning ? '' : card.reading,
    };
    const distractors = card.distractors.slice(0, 3).map(d => ({
      id: `dist-${d.word_id}`,
      isCorrect: false,
      label: chooseMeaning ? d.meaning_zh : d.text,
      sub: chooseMeaning ? '' : d.reading,
    }));
    return deterministicShuffle([correctOption, ...distractors], card.id + (resumeOffset + cursor) * 17);
  }, [card, currentItem, cursor, resumeOffset]);

  function goNext() {
    const grade = gradeRef.current;
    if (grade?.status !== 'saved') return;
    grade.status = 'advanced';
    audio.stop();
    setCursor(c => c + 1);
  }

  async function saveGrade(grade: GradeAttempt) {
    if (!card || !currentItem || grade !== gradeRef.current || grade.status !== 'waiting') return;
    const saved = latest.current;
    if (!saved || saved.remaining[0]?.id !== card.id || saved.pending?.action !== 'grade') return;
    grade.status = 'saving';
    setSubmitting(true);
    setSubmitError(null);
    const firstPass = !currentItem.isRetry;
    const flashcard = currentItem.kind === 'flashcard';
    try {
      if (firstPass || flashcard) {
        const state = await review.submit({ word_id: card.id, rating: grade.rating, request_id: grade.requestId, expected_user_id: owner });
        if (gradeRef.current === grade && state.due_at) {
          setRawCards(cards => cards.map(c => c.id === card.id ? { ...c, review_state: state } : c));
        }
      }
    } catch (failure) {
      if (grade === gradeRef.current) {
        grade.status = 'waiting';
        setSubmitting(false);
        const detail = failure instanceof DOMException && failure.name === 'TimeoutError'
          ? '连接超时。' : errorMessage(failure);
        setSubmitError({ message: `评分尚未确认，可重试保存。${detail}`, retryGrade: true });
      }
      return;
    }
    if (grade !== gradeRef.current || latest.current !== saved || !remember(finishQuestion(saved, grade.rating))) return;
    grade.status = 'saved';
    if (grade.rating === 1) {
      setQueue(prev => [...prev, { key: `retry-${card.id}-${prev.length}`, card,
        kind: currentItem.kind === 'type' ? 'listen' : currentItem.kind, isRetry: true }]);
    }
    setSubmitting(false);
    setAnswerConfirmed(true);
    if (flashcard) goNext();
  }

  function startGrade(rating: Rating) {
    if (gradeRef.current || submitting) return;
    const saved = latest.current;
    if (!saved || saved.pending || saved.remaining[0]?.id !== card?.id) return;
    const requestId = `${saved.id}-${saved.done}`;
    if (!remember({ ...saved, version: saved.version + 1, pending: { action: 'grade', rating } })) return;
    const grade: GradeAttempt = { requestId, rating, status: 'waiting' };
    gradeRef.current = grade;
    void saveGrade(grade);
  }

  function recordOutcome(isCorrect: boolean, usedHint: boolean, picked?: string) {
    if (!card || !currentItem || answered || gradeRef.current || submitting) return;
    setAnswered({ correct: isCorrect, picked });
    setRevealed(true);
    if (isCorrect && currentItem.kind === 'cloze') speakExample(card);
    else speakWord(card);
    const elapsedSec = (Date.now() - cardShownAt.current) / 1000;
    startGrade(!isCorrect ? 1 : !usedHint && elapsedSec < 4.5 ? 4 : 3);
  }

  async function zapMasterCurrent() {
    const saved = latest.current;
    if (!card || !currentItem || submitting || gradeRef.current || !saved || saved.pending) return;
    const pending: ReviewRound = { ...saved, version: saved.version + 1, pending: { action: 'master' } };
    if (!remember(pending)) return;
    setSubmitting(true); setSubmitError(null);
    try {
      const state = await review.master(card.id, owner);
      if (!mounted.current || latest.current !== pending || !remember(finishQuestion(pending, 4))) return;
      setRawCards(cards => cards.map(c => c.id === card.id ? { ...c, review_state: state } : c));
      audio.stop();
      setCursor(c => c + 1);
    } catch (failure) {
      if (mounted.current && latest.current === pending) {
        exitSession();
        setLoadError(`${errorMessage(failure)} 上次斩词尚未确认，点击继续以核对服务器上的熟识状态。`);
      }
    } finally {
      if (mounted.current) setSubmitting(false);
    }
  }

  function rememberCard(patch: { hints?: number; flipped?: boolean }) {
    const saved = latest.current;
    if (!saved?.cardState || saved.pending || saved.remaining[0]?.id !== card?.id) return false;
    return remember({ ...saved, version: saved.version + 1, cardState: { ...saved.cardState, ...patch } });
  }

  function flipCard() {
    if (card && rememberCard({ flipped: true })) { setRevealed(true); speakWord(card); }
  }

  function handleTypingSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!card || answered || !typed.trim()) return;
    const normInput = normalizeAnswer(typed, card.lang);
    const normHead = normalizeAnswer(card.text, card.lang);
    const normRead = card.reading ? normalizeAnswer(card.reading, card.lang) : '';
    const isCorrect = normInput === normHead || (card.lang === 'ja' && Boolean(normRead) && normInput === normRead);
    void recordOutcome(isCorrect, typeHintLen > 0, typed.trim());
  }

  // Keyboard shortcuts
  useEffect(() => {
    if (!active || mode === 'playlist' || complete || !currentItem || !card) return;
    function onKey(event: KeyboardEvent) {
      if (document.querySelector('dialog[open]')) return;
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      const inInput = event.target instanceof HTMLElement && event.target.closest('input, textarea, select');
      if (!inInput && (event.key === 'r' || event.key === 'R')) {
        event.preventDefault();
        if (currentItem!.kind === 'cloze') speakExample(card!);
        else speakWord(card!);
        return;
      }
      if (!inInput && (event.key === 'k' || event.key === 'K')) {
        event.preventDefault();
        void zapMasterCurrent();
        return;
      }
      if (currentItem!.kind === 'flashcard') {
        if (inInput) return;
        if (event.code === 'Space' && !revealed) {
          event.preventDefault();
          flipCard();
        } else if (revealed && /^[1-4]$/.test(event.key)) {
          event.preventDefault();
          startGrade(Number(event.key) as Rating);
        }
        return;
      }
      if (answered) {
        if (!answerConfirmed) return;
        if ((event.key === 'Enter' || event.code === 'Space') && !inInput) {
          event.preventDefault();
          goNext();
        }
        return;
      }
      if ((currentItem.kind === 'listen' || currentItem.kind === 'cloze' || currentItem.kind === 'video') && !inInput && /^[1-4]$/.test(event.key)) {
        const opt = choices[Number(event.key) - 1];
        if (opt) {
          event.preventDefault();
          void recordOutcome(opt.isCorrect, showContextHint, opt.id);
        }
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  // Mode: Audio Playlist
  if (active && mode === 'playlist') {
    return <PlaylistStage cards={rawCards} deck={app.decks?.find(item => item.id === deck)} onExit={exitSession} />;
  }

  if (start && loadingQuiz && !active) return <p className="notice" role="status">正在准备词卡…</p>;

  // Session Celebration
  if (complete) {
    const accuracy = firstPassTotal ? Math.round((firstPassCorrect / firstPassTotal) * 100) : 100;
    const enCount = rawCards.filter(c => c.lang === 'en').length;
    const jaCount = rawCards.filter(c => c.lang === 'ja').length;
    const effectiveStoryLang: Lang = enCount && jaCount ? storyLang : (jaCount ? 'ja' : 'en');
    return (
      <div className="practice-shell">
        <div className="card celebration practice-celebration">
          <div className="arrival-art" aria-hidden="true" />
          <div className="celebrate-icon"><Trophy size={27} /></div>

          <h2>太棒了！本轮 {rawCards.length} 词训练完成</h2>
          <p className="muted">已根据这轮的记忆评分安排下次复习。</p>

          {app.hasPerm('vocab.read') && <PostcardReceipt owner={owner} />}
          <div className="celebration-metrics">
            <div><strong>{accuracy}%</strong><span>首次正确率</span></div>
            <div><strong>{maxStreak}</strong><span>最高连对</span></div>
            <div><strong>{retryCount}</strong><span>错题回炉已攻克</span></div>
          </div>

          <div className="inline-wrap">
            {app.hasPerm('ai.story') && !!enCount && !!jaCount && (
              <select className="field" value={effectiveStoryLang} onChange={e => { story.reset(); setStoryLang(e.target.value as Lang); }}>
                <option value="ja">日语短文</option>
                <option value="en">英语短文</option>
              </select>
            )}
            {app.hasPerm('ai.story') && (
              <button
                className="btn primary"
                disabled={story.busy || app.health?.llm_configured === false}
                onClick={() => void story.generate(effectiveStoryLang, async () => rawCards.filter(c => c.lang === effectiveStoryLang).slice(0, 8).map(c => c.id))}
              >
                <Sparkles size={16} />用刚练的词生成 AI 微短文
              </button>
            )}
            {!planSession && <button className="btn" disabled={loadingQuiz}
              onClick={() => void startSession(round?.dueOnly ? { dueOnly: true } : undefined)}>
              <RotateCcw size={15} />{loadingQuiz ? '正在出题…' : '再来一轮'}
            </button>}
            <button className="btn" disabled={loadingQuiz} onClick={exitSession}>{planSession ? '查看今日计划' : '返回训练大厅'}</button>
          </div>
          {loadError && <p className="notice" role="status">{loadError}</p>}
        </div>
        <RoundRecap cards={rawCards} />
        <StoryPanel key={effectiveStoryLang} {...story} />
      </div>
    );
  }

  // Active Distraction-Free Practice Stage
  if (active && currentItem && card) {
    const activeDeck = app.decks?.find(item => item.id === round?.deck);
    const primaryExample = currentItem.kind === 'cloze' || currentItem.kind === 'video'
      ? card.examples[0] : reviewExample(card.examples, activeDeck);
    const recordingLabel = primaryExample && originalDialogueLabel(primaryExample);
    const contextAudio = primaryExample && <SpeakButton text={primaryExample.sentence} lang={card.lang}
      url={primaryExample.audio_url} label={recordingLabel ? `听${recordingLabel}例句` : '听完整例句'} showLabel playIcon />;
    const kindLabel: Record<CardKind, string> = { listen: '听音选义', cloze: '语境填空', type: '拼写听写', flashcard: '极简闪卡', video: '看片选义' };
    const isPlayingAudio = Boolean(audioSnap.currentlyPlayingKey || audioSnap.loadingKey);

    return (
      <div className="practice-shell">
        <div className="practice-hud">
          <button type="button" className="btn small" title="退出到大厅，保留本轮进度" onClick={exitSession}><ArrowLeft size={15} />退出</button>
          <div className="hud-progress">
            <span>第 <b>{resumeOffset + Math.min(cursor + 1, queue.length)}</b> / {resumeOffset + queue.length} 题</span>
            <progress aria-label="本轮进度" value={resumeOffset + cursor} max={resumeOffset + queue.length} />
          </div>
          <div className="hud-badges">
            {streak >= 2 && <span className="badge streak-badge"><Flame size={12} /> {streak} 连对</span>}
            {currentItem.isRetry && <span className="badge scene-drama">错题回炉</span>}
            <span className="badge neutral">{kindLabel[currentItem.kind]}</span>
            <button
              type="button"
              className="btn small"
              disabled={submitting || Boolean(answered) || submitError?.retryGrade}
              title="标记为已完全熟悉，不再推送（快捷键 K）"
              onClick={() => void zapMasterCurrent()}
            >
              <Zap size={13} /> 斩词 <kbd>K</kbd>
            </button>
          </div>
        </div>

        {storageUnavailable && <p role="status" className="muted small-copy">浏览器未允许保存本轮进度，刷新后需要重新开始。</p>}
        <article className={`card practice-card word-${card.lang}`}>
          {/* Question Prompt */}
          {currentItem.kind === 'video' && <VideoQuestion key={currentItem.key} card={card} deckId={deck}
            work={works.find(item => item.id === deck)?.name} />}
          {currentItem.kind === 'listen' && (
            <div className="quiz-prompt quiz-listen">
              <LangBadge lang={card.lang} full />
              <button
                type="button"
                className={`listen-orb ${isPlayingAudio ? 'is-playing' : ''}`}
                onClick={() => speakWord(card)}
                aria-label="播放发音"
              >
                <Volume2 size={32} />
              </button>
              <p className="muted">听发音，选出最贴切的中文释义（点圆圈重听）</p>
              {contextAudio}
            </div>
          )}

          {currentItem.kind === 'cloze' && cloze && (
            <div className="quiz-prompt quiz-cloze">
              <div className="inline-wrap">
                <LangBadge lang={card.lang} full />
                {cloze.source && <span className="badge neutral">{cloze.source}</span>}
              </div>
              <p className="cloze-sentence" lang={card.lang}>
                {cloze.before}
                <span className={`cloze-blank ${answered ? (answered.correct ? 'is-ok' : 'is-bad') : ''}`}>
                  {answered ? cloze.match : '______'}
                </span>
                {cloze.after}
              </p>
              {showContextHint || answered ? (
                <p className="muted cloze-zh">{cloze.translation}</p>
              ) : (
                <button type="button" className="text-btn small-copy" onClick={() => { if (rememberCard({ hints: 1 })) setShowContextHint(true); }}>
                  <HelpCircle size={13} /> 需要提示？查看中文意思
                </button>
              )}
            </div>
          )}

          {currentItem.kind === 'type' && (
            <div className="quiz-prompt quiz-type">
              <div className="inline-wrap">
                <LangBadge lang={card.lang} full />
                {card.pitch_or_pos && <span className="badge neutral">{card.pitch_or_pos}</span>}
                <SpeakButton text={card.text} lang={card.lang} reading={card.reading} label="重听发音" showLabel filled />
                {recordingLabel && contextAudio}
              </div>
              <h2 className="type-meaning">{card.meaning_zh}</h2>
              {cloze && (
                <p className="muted small-copy" lang={card.lang}>
                  例句提示：{cloze.before} <u>____</u> {cloze.after}
                </p>
              )}
              <form className="type-form" onSubmit={handleTypingSubmit}>
                <input
                  ref={typeInputRef}
                  className={`type-input ${answered ? (answered.correct ? 'is-ok' : 'is-bad') : ''}`}
                  value={typed}
                  disabled={Boolean(answered)}
                  onChange={e => setTyped(e.target.value)}
                  placeholder={card.lang === 'ja' ? '输入日语汉字或平假名…' : '输入英文拼写…'}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                />
                {!answered && (
                  <div className="inline-wrap type-actions">
                    <button
                      type="button"
                      className="btn small"
                      onClick={() => {
                        const targetStr = typingTarget(card);
                        const nextLen = Math.min(targetStr.length, typeHintLen + 1);
                        if (!rememberCard({ hints: nextLen })) return;
                        setTypeHintLen(nextLen);
                        setTyped(targetStr.slice(0, nextLen));
                        typeInputRef.current?.focus();
                      }}
                    >
                      <HelpCircle size={14} />提示一字
                    </button>
                    <button type="button" className="btn small" onClick={() => void recordOutcome(false, true, '')}>
                      不会，看答案
                    </button>
                    <button className="btn primary" disabled={!typed.trim()}>确认答案</button>
                  </div>
                )}
              </form>
            </div>
          )}

          {currentItem.kind === 'flashcard' && (
            <div className="quiz-prompt quiz-flashcard">
              <div className="inline-wrap">
                <LangBadge lang={card.lang} full />
                {card.pitch_or_pos && <span className="badge neutral">{card.pitch_or_pos}</span>}
              </div>
              <div className="headword-line flashcard-headword">
                <h2 lang={card.lang}>
                  <button onClick={() => speakWord(card)}>{card.text}</button>
                </h2>
                <SpeakButton text={card.text} lang={card.lang} reading={card.reading} filled />
              </div>
              {!revealed ? (
                <div className="flashcard-front-actions">
                  <p className="muted">先回想读音和意思</p>
                  {primaryExample && (showContextHint
                    ? <div className="flash-hint" lang={card.lang}><span>{primaryExample.sentence}</span>{contextAudio}</div>
                    : <button className="text-btn" onClick={() => {
                        if (rememberCard({ hints: 1 })) setShowContextHint(true);
                      }}><HelpCircle size={15} />看看例句</button>)}
                  <button type="button" className="btn primary" onClick={flipCard}>
                    <Eye size={16} />翻看答案 <kbd>Space</kbd>
                  </button>
                </div>
              ) : (
                <div className="flashcard-back stack">
                  {card.reading && <p className="playlist-reading" lang={card.lang}>{card.reading}</p>}
                  <p className="word-meaning">{card.meaning_zh}</p>
                </div>
              )}
            </div>
          )}

          {/* Multiple-choice questions */}
          {(currentItem.kind === 'listen' || currentItem.kind === 'cloze' || currentItem.kind === 'video') && (
            <div className="choice-grid" role="group" aria-label="选项">
              {choices.map((opt, idx) => {
                let stateClass = '';
                if (answered) {
                  if (opt.isCorrect) stateClass = 'is-correct';
                  else if (answered.picked === opt.id) stateClass = 'is-wrong';
                  else stateClass = 'is-dim';
                }
                return (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={Boolean(answered)}
                    className={`choice-btn ${stateClass}`}
                    onClick={() => void recordOutcome(opt.isCorrect, showContextHint, opt.id)}
                  >
                    <kbd>{idx + 1}</kbd>
                    <div className="choice-copy">
                      <strong lang={currentItem.kind === 'cloze' ? card.lang : 'zh'}>{opt.label}</strong>
                      {opt.sub && app.settings.furigana && <small lang={card.lang}>{opt.sub}</small>}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {submitError && <ErrorNotice message={submitError.message} retry={submitError.retryGrade ? () => {
            const grade = gradeRef.current;
            if (grade) void saveGrade(grade);
          } : undefined} />}

          {/* Answer Reveal Strip & Mnemonic (inside same centered card!) */}
          {(answered || (currentItem.kind === 'flashcard' && revealed)) && (
            <div className="reveal-drawer stack">
              {answered && (
                <div className={`feedback-strip ${answered.correct ? 'is-ok' : 'is-bad'}`}>
                  {answered.correct ? <CheckCircle2 size={18} /> : <XCircle size={18} />}
                  <div>
                    <strong>{answered.correct ? '答对了！' : '记错了。'}{answerConfirmed && (answered.correct ? (currentItem.isRetry ? '本次回炉已完成' : '已记录 FSRS 进度') : '已加入本轮末尾错题回炉')}</strong>
                    <p className="small-copy">
                      <span lang={card.lang} className="feedback-word">{card.text}</span>
                      {card.reading && <> · <span lang={card.lang}>{card.reading}</span></>}
                      <> · {card.meaning_zh}</>
                    </p>
                  </div>
                  <SpeakButton text={card.text} lang={card.lang} reading={card.reading} filled />
                </div>
              )}

              {primaryExample && (
                <div className="compact-example">
                  <div className="section-row">
                    <span className="badge neutral">{currentItem.kind === 'video' && card.video_cue ? '词条用法例句' :
                      <>{recordingLabel && `${recordingLabel} · `}{primaryExample.source_title || '核心例句'}</>}</span>
                    <SpeakButton text={primaryExample.sentence} lang={card.lang} url={primaryExample.audio_url} />
                  </div>
                  <InteractiveSentence text={primaryExample.sentence} lang={card.lang} className="example-sentence" />
                  <p className="translation-line">{primaryExample.translation_zh}</p>
                </div>
              )}

              <div className="inline-wrap"><HistoryButton word={card}/></div>
              <MnemonicCard word={card} compact />

              {submitting && <p role="status" className="muted small-copy">正在保存评分…</p>}

              {currentItem.kind === 'flashcard' ? (
                <div className="rating-grid" aria-label="记忆评分">
                  {ratings.map(({ id, name }) => (
                    <button className={`rating rate-${id}`} key={id} disabled={submitting || submitError?.retryGrade} onClick={() => startGrade(id)}>
                      <span><kbd>{id}</kbd>{name}</span>
                      <small>{card.interval_previews[id]}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="practice-next-row">
                  {answerConfirmed && <span className="muted small-copy"><Keyboard size={13} /> 按 Enter 或 Space 继续</span>}
                  <button type="button" className="btn primary" disabled={!answerConfirmed} onClick={goNext}>
                    {cursor + 1 >= queue.length ? '完成本轮' : '下一题'} <ArrowRight size={16} />
                  </button>
                </div>
              )}
            </div>
          )}
        </article>
      </div>
    );
  }

  // Launchpad View (Clean, inviting setup before entering focused practice)
  return (
    <div className="view-stack">
      <RoomHeading room="review"
        title={subTab === 'notes' ? '我的笔记' : subTab === 'mistakes' ? '我的错题本' : subTab === 'analytics' ? '学习进度' : '刷题与间隔复习'}
        description={subTab === 'notes' ? '写下自己的记法，随时回来翻一翻。' : subTab === 'mistakes' ? '遮住释义想一想，挑出想再练的词。' :
          subTab === 'analytics' ? '回顾近 90 天的练习，看看每本词书学到了哪里。' :
          '先复习到期词，再用喜欢的题型学新词。'}
      />

      <div className="card work-tabs practice-tabs">
        <button type="button" className="btn" aria-pressed={subTab === 'practice'} onClick={() => setSubTab('practice')}>
          <Shuffle size={15} />今日计划
        </button>
        <button type="button" className="btn" aria-pressed={subTab === 'mistakes'} onClick={() => setSubTab('mistakes')}>
          <AlertTriangle size={15} />顽固错题本
        </button>
        <button type="button" className="btn" aria-pressed={subTab === 'notes'} onClick={() => setSubTab('notes')}>
          <NotebookPen size={15} />我的笔记
        </button>
        <button type="button" className="btn" aria-pressed={subTab === 'analytics'} onClick={() => setSubTab('analytics')}>
          <BarChart3 size={15} />学习进度
        </button>
      </div>

      {subTab === 'notes' ? <Notebook/> : subTab === 'mistakes' ? (
        <MistakeBookPanel
          hasRound={!!round?.remaining.length}
          onResume={() => { setSubTab('practice'); void resumeSession(); }}
          onMastered={() => { stats.refresh(); app.refreshCatalog(); }}
          onStartMistakeDrill={ids => { setSubTab('practice'); void startSession({ wordIds: ids }); }}
        />
      ) : subTab === 'analytics' ? (
        <AnalyticsPanel />
      ) : (
        <>
          {round?.remaining.length ? <section className="card form-card" aria-label="上次练习">
            <h2>上次练习</h2>
            <p>{modeOptions.find(o => o.id === round.mode)?.name} · 已完成 {round.done} 题 · 剩余 {round.remaining.length} 题</p>
            {round.pending && <p className="muted small-copy">有一次操作等待确认，继续后可核对。</p>}
            <div className="inline-wrap"><button type="button" className="btn primary" disabled={loadingQuiz} onClick={() => void resumeSession()}>继续上次练习</button>
              <button type="button" className="btn small" disabled={loadingQuiz} onClick={() => { if (remember(null)) setLoadError(''); }}>放弃本轮</button></div>
            <p className="muted small-copy">开始新的评分练习会替换此记录，已保存的复习评分会保留。</p>
            {loadError && <ErrorNotice message={loadError} />}
          </section> : null}
          <StudyPlanBanner
            decks={app.decks ?? []}
            loadingQuiz={loadingQuiz}
            onStartPlan={() => void startSession({ dailyPlan: true })}
          />

          <div className="launchpad-stats">
        <div className="mini-stat"><span><Pixel name="pencil" />今日已练</span><strong>{stats.data?.today_reviewed ?? '—'}</strong></div>
        <div className="mini-stat"><span><Pixel name="clock" />待复习</span><strong>{stats.data?.due_count ?? '—'}</strong></div>
        <div className="mini-stat"><span><Pixel name="star" />已掌握</span><strong>{stats.data?.mastered_count ?? '—'}</strong></div>
        <div className="mini-stat accent"><span><Pixel name="heart" />连续天数</span><strong>{stats.data?.streak ?? '—'}</strong></div>
      </div>

      <section className="card launchpad-card stack">
        <div className="launchpad-filters">
          <label className="compact-field">
            <span>第 1 步 · 选择语言</span>
            <div className="segments">
              {([['', '全部'], ['ja', '日语 JA'], ['en', '英语 EN']] as const).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={lang === id}
                  onClick={() => {
                    setLang(id);
                    const allowed = decksForLang(app.decks ?? [], id);
                    if (deck && !allowed.some(d => d.id === deck)) { setDeck(''); if (mode === 'video') setMode('mix'); }
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </label>
          <label className="compact-field">
            <span>第 2 步 · 选择对应词库</span>
            <select className="field" value={deck} onChange={e => {
              setDeck(e.target.value);
              if (mode === 'video' && !works.some(item => item.id === e.target.value)) setMode('mix');
            }}>
              <option value="">{lang === 'ja' ? '全部日语词库' : lang === 'en' ? '全部英语词库' : '全部可用词库'}</option>
              {groupDecksByCategory(decksForLang(app.decks ?? [], lang)).map(g => (
                <optgroup key={g.category} label={g.label}>
                  {g.decks.map(d => <option key={d.id} value={d.id}>{d.name}（{d.word_count} 词）</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          <label className="compact-field">
            <span>本轮词量</span>
            <div className="segments">
              {([5, 10, 15, 20] as const).map(n => (
                <button key={n} type="button" aria-pressed={limit === n} onClick={() => setLimit(n)}>{n} 词</button>
              ))}
            </div>
          </label>
        </div>

        <div>
          <p className="field-caption">选择训练模式</p>
          <div className="mode-grid">
            {modeOptions.filter(opt => opt.id !== 'video' || works.length > 0).map(opt => {
              const selected = mode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  className={`mode-card ${selected ? 'selected' : ''}`}
                  aria-pressed={selected}
                  onClick={() => chooseMode(opt.id)}
                >
                  <div className="section-row">
                    <span className="mode-icon"><Pixel name={opt.icon} size={30} /></span>
                    {opt.badge && <span className="badge lang-en">{opt.badge}</span>}
                  </div>
                  <strong>{opt.name}</strong>
                  <p>{opt.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        {loadError && !round?.remaining.length && <ErrorNotice message={loadError} />}

        <div className="launchpad-cta">
          <span className="muted small-copy">
            {mode === 'playlist'
              ? '自动连续朗读当前分组单词与例句，支持循环播放。'
              : '答错的词会在本轮末尾自动回炉重考，并自动更新 FSRS 下次复习时间。'}
          </span>
          <button type="button" className="btn primary launch-btn" disabled={loadingQuiz} onClick={() => void startSession()}>
            {loadingQuiz ? '正在出题…' : mode === 'video' ? '开始看片选义' : `开始本轮 ${limit} 词训练`} <ArrowRight size={17} />
          </button>
        </div>
      </section>

      {stats.error && <ErrorNotice message={stats.error} retry={stats.retry} />}
      {!app.decks?.length && !app.decksError && <Empty title="暂无词库" description="等待管理员导入词库或在词库页添加生词。" />}
        </>
      )}
    </div>
  );
}
