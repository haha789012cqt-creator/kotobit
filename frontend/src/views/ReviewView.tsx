import {
  AlertTriangle, ArrowLeft, ArrowRight, BarChart3, BookOpenCheck, CheckCircle2, Eye, Flame, Headphones,
  Film, HelpCircle, Keyboard, Layers3, ListMusic, Pause, PenLine, Play, Repeat,
  RotateCcw, Shuffle, SkipBack, SkipForward, Sparkles, Trophy, Volume2, XCircle, Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Lang, QuizCard, Rating } from '../lib/api';
import { audio } from '../lib/audio';
import { animeVideoDecks } from '../lib/sceneMedia';
import { VideoQuestion } from '../components/VideoQuestion';
import { useApp, useAudio } from '../lib/settings';
import { decksForLang, groupDecksByCategory, registerLabel, useLoad } from '../lib/ui';
import { InteractiveSentence } from '../components/InteractiveSentence';
import { MnemonicCard } from '../components/MnemonicCard';
import { SpeakButton } from '../components/SpeakButton';
import { StoryPanel, useStory } from '../components/StoryPanel';
import { AnalyticsPanel, MistakeBookPanel, StudyPlanBanner } from '../components/StudyInsights';
import { Empty, ErrorNotice, LangBadge, ViewHeading } from '../components/Ui';

type PracticeMode = 'mix' | 'listen' | 'cloze' | 'type' | 'flashcard' | 'playlist' | 'video';
type CardKind = 'listen' | 'cloze' | 'type' | 'flashcard' | 'video';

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

const modeOptions: { id: PracticeMode; name: string; desc: string; icon: typeof Shuffle; badge?: string }[] = [
  { id: 'mix', name: '混合闯关', desc: '自动混排听音、语境填空与拼写，记忆最牢', icon: Shuffle, badge: '推荐' },
  { id: 'video', name: '看片选义', desc: '看本作动画片段，选择词义', icon: Film },
  { id: 'listen', name: '听音选义', desc: '先听地道发音再选释义，训练听力反射', icon: Headphones },
  { id: 'cloze', name: '语境填空', desc: '用动漫/生活例句挖空 4 选 1，练实战语感', icon: BookOpenCheck },
  { id: 'type', name: '拼写听写', desc: '看释义听发音，输入英文或日语假名', icon: PenLine },
  { id: 'flashcard', name: '极简闪卡', desc: '居中专注快刷，Space 翻面 + 1–4 评分', icon: Layers3 },
  { id: 'playlist', name: '磨耳朵连播', desc: '单词 + 例句自动连续轮播，解放双手', icon: ListMusic },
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

function normalizeAnswer(value: string, lang: Lang) {
  const cleaned = value.trim().replace(/\s+/g, ' ');
  return lang === 'en' ? cleaned.toLowerCase() : cleaned;
}

function PlaylistStage({ cards, onExit }: { cards: QuizCard[]; onExit: () => void }) {
  const { settings } = useApp();
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [loopDeck, setLoopDeck] = useState(true);
  const [showTranslation, setShowTranslation] = useState(true);
  const [phase, setPhase] = useState<'word' | 'example' | 'pause'>('word');
  const timerRef = useRef<number | null>(null);
  const cancelRef = useRef(false);

  const card = cards[index];
  const example = card?.examples[0];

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
      await audio.playText(card.text, card.lang, { rate: settings.rate, voice: settings.voices[card.lang] || undefined });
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

      if (index + 1 < cards.length) {
        setIndex(i => i + 1);
      } else if (loopDeck) {
        setIndex(0);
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
  }, [index, playing, loopDeck, card, example, settings.rate, settings.voices, cards.length]);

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
        <span className="badge lang-en"><ListMusic size={12} /> {phase === 'word' ? '正在读词' : phase === 'example' ? '正在读例句' : '切换中'}</span>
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
            <InteractiveSentence text={example.sentence} lang={card.lang} className="example-sentence" />
            {showTranslation && <p className="translation-line">{example.translation_zh}</p>}
          </div>
        )}

        <div className="playlist-controls">
          <button type="button" className="icon-btn" aria-label="上一词" onClick={() => setIndex(i => (i - 1 + cards.length) % cards.length)}>
            <SkipBack size={18} />
          </button>
          <button type="button" className="btn primary playlist-play-btn" onClick={() => setPlaying(p => !p)}>
            {playing ? <><Pause size={18} />暂停连播</> : <><Play size={18} />继续连播</>}
          </button>
          <button type="button" className="icon-btn" aria-label="下一词" onClick={() => setIndex(i => (i + 1) % cards.length)}>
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

export default function ReviewView() {
  const app = useApp();
  const audioSnap = useAudio();
  const [subTab, setSubTab] = useState<'practice' | 'mistakes' | 'analytics'>('practice');
  const [deck, setDeck] = useState('');
  const [lang, setLang] = useState<Lang | ''>('');
  const [limit, setLimit] = useState<10 | 15 | 20>(15);
  const [mode, setMode] = useState<PracticeMode>('mix');

  const [active, setActive] = useState(false);
  const [loadingQuiz, setLoadingQuiz] = useState(false);
  const [planSession, setPlanSession] = useState(false);
  const [loadError, setLoadError] = useState('');

  const [rawCards, setRawCards] = useState<QuizCard[]>([]);
  const [queue, setQueue] = useState<SessionItem[]>([]);
  const [cursor, setCursor] = useState(0);
  const [streak, setStreak] = useState(0);
  const [maxStreak, setMaxStreak] = useState(0);
  const [firstPassCorrect, setFirstPassCorrect] = useState(0);
  const [firstPassTotal, setFirstPassTotal] = useState(0);
  const [retryCount, setRetryCount] = useState(0);

  // Per-card interaction state
  const [answered, setAnswered] = useState<null | { correct: boolean; picked?: string }>(null);
  const [revealed, setRevealed] = useState(false);
  const [showClozeHint, setShowClozeHint] = useState(false);
  const [typed, setTyped] = useState('');
  const [typeHintLen, setTypeHintLen] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<{ message: string; retryGrade: boolean } | null>(null);
  const [answerConfirmed, setAnswerConfirmed] = useState(false);
  const gradeRef = useRef<GradeAttempt | null>(null);
  const [storyLang, setStoryLang] = useState<Lang>('ja');

  const cardShownAt = useRef<number>(Date.now());
  const submittedIds = useRef<Set<number>>(new Set());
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
  const complete = active && mode !== 'playlist' && queue.length > 0 && cursor >= queue.length;

  const speakWord = useCallback((c: QuizCard) => {
    void audio.playText(c.text, c.lang, {
      rate: app.settings.rate,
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

  async function startSession(override?: { dailyPlan?: boolean; wordIds?: number[] }) {
    audio.stop();
    story.reset();
    setLoadingQuiz(true);
    setLoadError('');
    try {
      const dailyPlan = Boolean(override?.dailyPlan);
      const params = dailyPlan
        ? { daily_plan: true, limit }
        : override?.wordIds?.length
          ? { word_ids: override.wordIds.join(',') }
          : { deck_id: deck || undefined, lang: lang || undefined, limit, video_only: mode === 'video' ? true : undefined };
      const cards = await review.quiz(params);
      if (!cards.length) {
        setLoadError(dailyPlan ? '今天的计划里暂时没有待学词。你可以在下方自由练习。' : mode === 'video'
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
      setQueue(items);
      setCursor(0);
      setStreak(0);
      setMaxStreak(0);
      setFirstPassCorrect(0);
      setFirstPassTotal(0);
      setRetryCount(0);
      submittedIds.current = new Set();
      setAnswered(null);
      setRevealed(false);
      setShowClozeHint(false);
      setTyped('');
      setTypeHintLen(0);
      setSubmitError(null);
      cardShownAt.current = Date.now();
      setActive(true);
    } catch (failure) {
      setLoadError(errorMessage(failure));
    } finally {
      setLoadingQuiz(false);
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
    setShowClozeHint(false);
    setTyped('');
    setTypeHintLen(0);
    setSubmitError(null);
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
    return deterministicShuffle([correctOption, ...distractors], card.id + cursor * 17);
  }, [card, currentItem, cursor]);

  function goNext() {
    const grade = gradeRef.current;
    if (grade?.status !== 'saved') return;
    grade.status = 'advanced';
    audio.stop();
    setCursor(c => c + 1);
  }

  async function saveGrade(grade: GradeAttempt) {
    if (!card || !currentItem || grade !== gradeRef.current || grade.status !== 'waiting') return;
    grade.status = 'saving';
    setSubmitting(true);
    setSubmitError(null);
    const firstPass = !currentItem.isRetry && !submittedIds.current.has(card.id);
    const flashcard = currentItem.kind === 'flashcard';
    try {
      if (firstPass || flashcard) {
        await review.submit({ word_id: card.id, rating: grade.rating, request_id: grade.requestId });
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
    if (grade !== gradeRef.current) return;
    grade.status = 'saved';
    if (firstPass) {
      submittedIds.current.add(card.id);
      setFirstPassTotal(n => n + 1);
      if (grade.rating >= 3) setFirstPassCorrect(n => n + 1);
    }
    if (grade.rating === 1) {
      setStreak(0);
      setQueue(prev => [...prev, { key: `retry-${card.id}-${prev.length}`, card,
        kind: currentItem.kind === 'type' ? 'listen' : currentItem.kind, isRetry: true }]);
      setRetryCount(n => n + 1);
    } else {
      setStreak(streak + 1);
      setMaxStreak(best => Math.max(best, streak + 1));
    }
    setSubmitting(false);
    setAnswerConfirmed(true);
    if (flashcard) goNext();
  }

  function startGrade(rating: Rating) {
    if (gradeRef.current || submitting) return;
    // getRandomValues also works on a self-hosted HTTP origin.
    const requestId = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-');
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

  const zapMasterCurrent = useCallback(async () => {
    if (!card || !currentItem || submitting || gradeRef.current) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      await review.master(card.id);
      if (!currentItem.isRetry && !submittedIds.current.has(card.id)) {
        submittedIds.current.add(card.id);
        setFirstPassTotal(n => n + 1);
        setFirstPassCorrect(n => n + 1);
      }
      setStreak(s => {
        const next = s + 1;
        setMaxStreak(m => Math.max(m, next));
        return next;
      });
      audio.stop();
      setCursor(c => c + 1);
    } catch (failure) {
      setSubmitError({ message: errorMessage(failure), retryGrade: false });
    } finally {
      setSubmitting(false);
    }
  }, [card, currentItem, submitting]);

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
          setRevealed(true);
          speakWord(card);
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
          void recordOutcome(opt.isCorrect, showClozeHint, opt.id);
        }
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  // Mode: Audio Playlist
  if (active && mode === 'playlist') {
    return <PlaylistStage cards={rawCards} onExit={exitSession} />;
  }

  // Session Celebration
  if (complete) {
    const accuracy = firstPassTotal ? Math.round((firstPassCorrect / firstPassTotal) * 100) : 100;
    const enCount = rawCards.filter(c => c.lang === 'en').length;
    const jaCount = rawCards.filter(c => c.lang === 'ja').length;
    const effectiveStoryLang: Lang = enCount && jaCount ? storyLang : (jaCount ? 'ja' : 'en');
    return (
      <div className="practice-shell">
        <div className="card celebration practice-celebration">
          <div className="celebrate-icon"><Trophy size={30} /></div>
          <p className="eyebrow">SESSION COMPLETE</p>
          <h2>太棒了！本轮 {rawCards.length} 词训练完成</h2>
          <p className="muted">FSRS 记忆曲线已自动为你更新下次复习时间。</p>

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
            {!planSession && <button className="btn" onClick={() => void startSession()}><RotateCcw size={15} />再来一轮</button>}
            <button className="btn" onClick={exitSession}>{planSession ? '查看今日计划' : '返回训练大厅'}</button>
          </div>
        </div>
        <StoryPanel key={effectiveStoryLang} {...story} />
      </div>
    );
  }

  // Active Distraction-Free Practice Stage
  if (active && currentItem && card) {
    const primaryExample = card.examples[0];
    const kindLabel: Record<CardKind, string> = { listen: '听音选义', cloze: '语境填空', type: '拼写听写', flashcard: '极简闪卡', video: '看片选义' };
    const isPlayingAudio = Boolean(audioSnap.currentlyPlayingKey || audioSnap.loadingKey);

    return (
      <div className="practice-shell">
        <div className="practice-hud">
          <button type="button" className="btn small" onClick={exitSession}><ArrowLeft size={15} />退出</button>
          <div className="hud-progress">
            <span>第 <b>{Math.min(cursor + 1, queue.length)}</b> / {queue.length} 题</span>
            <progress value={cursor} max={queue.length} />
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
              {primaryExample && (
                <button type="button" className="text-btn small-copy" onClick={() => speakExample(card)}>
                  <Headphones size={13} /> 听一句完整例句找语感
                </button>
              )}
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
              {showClozeHint || answered ? (
                <p className="muted cloze-zh">{cloze.translation}</p>
              ) : (
                <button type="button" className="text-btn small-copy" onClick={() => setShowClozeHint(true)}>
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
                <SpeakButton text={card.text} lang={card.lang} label="重听发音" showLabel filled />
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
                        const targetStr = card.lang === 'ja' && card.reading ? card.reading : card.text;
                        const nextLen = Math.min(targetStr.length, typeHintLen + 1);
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
                <SpeakButton text={card.text} lang={card.lang} filled />
              </div>
              {!revealed ? (
                <div className="flashcard-front-actions">
                  <p className="muted">先在脑中回想读音与意思，再点击翻面</p>
                  <button type="button" className="btn primary" onClick={() => { setRevealed(true); speakWord(card); }}>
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
                    onClick={() => void recordOutcome(opt.isCorrect, showClozeHint, opt.id)}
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
                  <SpeakButton text={card.text} lang={card.lang} filled />
                </div>
              )}

              {primaryExample && (
                <div className="compact-example">
                  <div className="section-row">
                    <span className="badge neutral">{currentItem.kind === 'video' && card.video_cue ? '词条用法例句' : primaryExample.source_title || '核心例句'}</span>
                    <SpeakButton text={primaryExample.sentence} lang={card.lang} url={primaryExample.audio_url} />
                  </div>
                  <InteractiveSentence text={primaryExample.sentence} lang={card.lang} className="example-sentence" />
                  <p className="translation-line">{primaryExample.translation_zh}</p>
                </div>
              )}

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
      <ViewHeading
        marker="02 / PRACTICE STUDIO"
        title="刷题与间隔复习"
        description="用听音选义、语境填空、听写与磨耳朵连播把词汇真正刻进长期记忆，自动联动 FSRS 曲线。"
      />

      <div className="card work-tabs">
        <button type="button" className="btn" aria-pressed={subTab === 'practice'} onClick={() => setSubTab('practice')}>
          <Shuffle size={15} />今日计划与刷题
        </button>
        <button type="button" className="btn" aria-pressed={subTab === 'mistakes'} onClick={() => setSubTab('mistakes')}>
          <AlertTriangle size={15} />顽固错题本
        </button>
        <button type="button" className="btn" aria-pressed={subTab === 'analytics'} onClick={() => setSubTab('analytics')}>
          <BarChart3 size={15} />90 天热力图与进度
        </button>
      </div>

      {subTab === 'mistakes' ? (
        <MistakeBookPanel
          decks={app.decks ?? []}
          canGenerateReading={app.hasPerm('ai.story')}
          onStartMistakeDrill={ids => { setSubTab('practice'); void startSession({ wordIds: ids }); }}
        />
      ) : subTab === 'analytics' ? (
        <AnalyticsPanel />
      ) : (
        <>
          <StudyPlanBanner
            decks={app.decks ?? []}
            loadingQuiz={loadingQuiz}
            onStartPlan={() => void startSession({ dailyPlan: true })}
          />

          <div className="launchpad-stats">
        <div className="mini-stat"><span>今日已练</span><strong>{stats.data?.today_reviewed ?? '—'}</strong></div>
        <div className="mini-stat"><span>待复习</span><strong>{stats.data?.due_count ?? '—'}</strong></div>
        <div className="mini-stat"><span>已掌握</span><strong>{stats.data?.mastered_count ?? '—'}</strong></div>
        <div className="mini-stat accent"><span>连续天数</span><strong>{stats.data?.streak ?? '—'}</strong></div>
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
              {([10, 15, 20] as const).map(n => (
                <button key={n} type="button" aria-pressed={limit === n} onClick={() => setLimit(n)}>{n} 词</button>
              ))}
            </div>
          </label>
        </div>

        <div>
          <p className="field-caption">选择训练模式</p>
          <div className="mode-grid">
            {modeOptions.filter(opt => opt.id !== 'video' || works.length > 0).map(opt => {
              const Icon = opt.icon;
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
                    <span className="mode-icon"><Icon size={19} /></span>
                    {opt.badge && <span className="badge lang-en">{opt.badge}</span>}
                  </div>
                  <strong>{opt.name}</strong>
                  <p>{opt.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        {loadError && <ErrorNotice message={loadError} />}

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
