import {
  ArrowLeft, AudioLines, BookOpen, BookOpenText, CheckCircle2, Clock, Eye, EyeOff,
  FileText, Film, Globe2, Headphones, Highlighter, ListChecks, LoaderCircle, MapPin, Mic, Pause,
  Play, RotateCcw, Sparkles, Trash2, Volume2, X, XCircle,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, errorMessage, nlp, reading, words } from '../lib/api';
import type {
  Lang, MasteryStatus, ReadingLength, ReadingPassageDetail, ReadingPassageSummary, ReadingQuestionType,
  ReadingSegment, ReadingSourceKind, ReadingStyle, ReadingSubmitResponse, Token,
} from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { decksForLang, groupDecksByCategory } from '../lib/ui';
import { InteractiveSentence } from '../components/InteractiveSentence';
import { SpeakButton } from '../components/SpeakButton';
import { Empty, ErrorNotice, LangBadge, Loading } from '../components/Ui';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel } from '../rooms/Pixel';
import { LessonScene, segmentBounds } from '../components/LessonScene';
import type { LessonSceneHandle } from '../components/LessonScene';
import { ReadingWordRating } from '../components/ReadingWordRating';
import { WordLookupDrawer } from '../components/WordLookupDrawer';

type DisplayMode = 'study' | 'shadow' | 'listen_only';

const styleOptions: { id: ReadingStyle; label: string; desc: string }[] = [
  { id: 'anime_dialogue', label: '动漫对话剧本', desc: '贴合剧集角色口吻，男女分角色朗读' },
  { id: 'dialogue', label: '日常情景对话', desc: '咖啡馆、职场、出行等双人真实对话' },
  { id: 'story', label: '短篇故事', desc: '把目标词串联成有情节的完整小故事' },
  { id: 'daily_article', label: '生活短文随笔', desc: '接近 JLPT / 雅思阅读风格的信息短文' },
];

const styleLabels: Record<ReadingStyle, string> = {
  anime_dialogue: '动漫对话',
  dialogue: '日常对话',
  story: '短篇故事',
  daily_article: '阅读短文',
};

const lengthOptions: { id: ReadingLength; label: string; badge: string; descJa: string; descEn: string }[] = [
  { id: 'short', label: '短篇速练', badge: '短篇', descJa: '约 200–350 字（4–6 段），15 秒快出', descEn: '约 120–180 词（4–6 段），15 秒快出' },
  { id: 'medium', label: '中篇精读', badge: '中篇', descJa: '约 480–700 字（接近 JLPT N3 阅读）', descEn: '约 260–360 词（接近高考 / 四级阅读）' },
  { id: 'long', label: '长篇深度', badge: '长篇', descJa: '约 850–1200 字（接近 JLPT N2 阅读）', descEn: '约 420–560 词（接近六级 / 考研阅读）' },
  { id: 'extra_long', label: '超长考试级', badge: '超长', descJa: '约 1200–1500 字（JLPT N1 长文/长对话）', descEn: '约 650–850 词（雅思学术 / 托福长文）' },
];

const lengthLabels: Record<ReadingLength, string> = {
  short: '短篇',
  medium: '中篇精读',
  long: '长篇深度',
  extra_long: '超长考试级',
};

const questionTypeOptions: { id: ReadingQuestionType; label: string; desc: string }[] = [
  { id: 'cloze', label: '文中完形填空', desc: '结合上下文在文中选词填空' },
  { id: 'vocab_context', label: '词义语气辨析', desc: '考目标词在当前语境的微妙含义' },
  { id: 'comprehension', label: '篇章理解选择', desc: '细节推理、原因或主旨 4 选 1' },
  { id: 'true_false', label: '细节正误判断', desc: '判断陈述是否符合文意（极适合盲听）' },
];

const questionTypeLabels: Record<ReadingQuestionType, string> = {
  cloze: '完形填空',
  vocab_context: '词义辨析',
  comprehension: '篇章理解',
  true_false: '正误判断',
};

const difficultiesByLang: Record<Lang, { id: string; label: string }[]> = {
  ja: [
    { id: 'N5', label: 'N5 轻松入门' },
    { id: 'N4-N3', label: 'N4–N3 日常进阶' },
    { id: 'N2', label: 'N2 地道原味' },
  ],
  en: [
    { id: 'beginner', label: 'A2–B1 日常基础' },
    { id: 'intermediate', label: 'B1–B2 流利进阶' },
    { id: 'advanced', label: 'B2–C1 地道影视' },
  ],
};

function voiceForSegment(lang: Lang, gender: 'female' | 'male', userVoice: string): string {
  if (lang === 'ja') return gender === 'male' ? 'ja-JP-KeitaNeural' : 'ja-JP-NanamiNeural';
  if (gender === 'male') return 'en-US-GuyNeural';
  return userVoice || 'en-US-AriaNeural';
}

function formatDate(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function PassageReader({
  passage,
  onBack,
  onUpdated,
  onDeleted,
}: {
  passage: ReadingPassageDetail;
  onBack: () => void;
  onUpdated: (updated: ReadingPassageDetail) => void;
  onDeleted: (id: number) => void;
}) {
  const { settings, user, hasPerm } = useApp();
  const [displayMode, setDisplayMode] = useState<DisplayMode>(passage.episode_window ? 'listen_only' : 'study');
  const [showTranslation, setShowTranslation] = useState(false);
  const [highlightTargets, setHighlightTargets] = useState(true);
  const [showMastery, setShowMastery] = useState(true);
  const [slowShadow, setSlowShadow] = useState(false);
  const [masteryMap, setMasteryMap] = useState<Record<string, MasteryStatus>>({});
  const [lookupToken, setLookupToken] = useState<Token | null>(null);
  const [genQBusy, setGenQBusy] = useState(false);
  const [genQError, setGenQError] = useState('');

  // Full-passage sequential audio playback
  const [playingAll, setPlayingAll] = useState(false);
  const [activeSegIdx, setActiveSegIdx] = useState<number | null>(null);
  const [evidenceSegIdx, setEvidenceSegIdx] = useState<number | null>(null);
  const readGeneration = useRef(0);
  const scenePlayer = useRef<LessonSceneHandle>(null);
  const [sceneAvailable, setSceneAvailable] = useState(false);
  const [originalLine, setOriginalLine] = useState<number | null>(null);
  const sceneWindow = passage.source_kind === 'curated' ? passage.episode_window : null;
  const segRefs = useRef<Record<number, HTMLElement | null>>({});

  // Quiz state
  const [answers, setAnswers] = useState<Record<string, number>>(passage.last_answers ?? {});
  const [grade, setGrade] = useState<ReadingSubmitResponse | null>(() => {
    if (passage.last_answers && passage.last_score !== null && passage.last_total !== null) {
      return {
        passage_id: passage.id,
        score: passage.last_score,
        total: passage.last_total,
        results: passage.questions.map(q => {
          const chosen = passage.last_answers?.[q.id] ?? null;
          return {
            question_id: q.id,
            chosen_index: chosen,
            correct_index: q.answer_index,
            is_correct: chosen === q.answer_index,
            explanation_zh: q.explanation_zh,
          };
        }),
      };
    }
    return null;
  });
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [newQuestions, setNewQuestions] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  const isDialogue = passage.style === 'dialogue' || passage.style === 'anime_dialogue';
  const effectiveRate = displayMode === 'shadow' && slowShadow ? 0.75 : settings.rate;

  const stopReading = useCallback(() => {
    readGeneration.current += 1;
    setPlayingAll(false);
    setActiveSegIdx(null);
    audio.stop();
  }, []);

  const stopAll = useCallback(() => {
    scenePlayer.current?.close();
    stopReading();
  }, [stopReading]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') stopAll(); };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      readGeneration.current += 1;
      audio.stop();
    };
  }, [stopAll]);

  // Fetch local 60k-catalog mastery statuses for all unique words/lemmas in the passage
  useEffect(() => {
    const controller = new AbortController();
    async function loadMastery() {
      try {
        const joined = passage.segments.map(s => s.text).join('\n').slice(0, 4800);
        const { tokens } = await nlp.analyzeText(joined, passage.lang);
        if (controller.signal.aborted) return;
        const terms = new Set<string>();
        for (const t of tokens) {
          if (!t.is_word) continue;
          const surface = passage.lang === 'en' ? t.surface.toLowerCase() : t.surface;
          const lemma = passage.lang === 'en' ? (t.lemma || '').toLowerCase() : t.lemma;
          if (surface.length >= (passage.lang === 'en' ? 2 : 1)) terms.add(surface);
          if (lemma && lemma !== surface) terms.add(lemma);
          if (terms.size >= 380) break;
        }
        if (!terms.size) return;
        const res = await words.masteryBatch({ lang: passage.lang, terms: [...terms] }, controller.signal);
        if (!controller.signal.aborted) setMasteryMap(res.statuses);
      } catch { /* non-blocking enhancement */ }
    }
    void loadMastery();
    return () => controller.abort();
  }, [passage.id, passage.lang, passage.segments]);

  const masterySummary = useMemo(() => {
    const vals = Object.values(masteryMap);
    if (!vals.length) return null;
    const mastered = vals.filter(v => v === 'mastered').length;
    const learning = vals.filter(v => v === 'learning').length;
    const pct = Math.round(((mastered + learning * 0.5) / vals.length) * 100);
    return { total: vals.length, mastered, learning, pct };
  }, [masteryMap]);

  async function handleGenerateQuestionsForCustom() {
    if (genQBusy) return;
    setGenQBusy(true);
    setGenQError('');
    try {
      const updated = await reading.generateQuestions(passage.id, {
        question_types: ['cloze', 'vocab_context', 'comprehension', 'true_false'],
        question_count: 5,
      });
      onUpdated(updated);
    } catch (failure) {
      setGenQError(errorMessage(failure));
    } finally {
      setGenQBusy(false);
    }
  }

  const waitUntilAudioIdle = () => new Promise<void>(resolve => {
    const check = () => {
      const snap = audio.getSnapshot();
      if (!snap.currentlyPlayingKey && !snap.loadingKey) {
        unsub();
        resolve();
      }
    };
    const unsub = audio.subscribe(check);
    check();
  });

  async function playFromSegment(startIndex: number) {
    stopAll();
    const generation = readGeneration.current;
    setPlayingAll(true);
    for (let i = startIndex; i < passage.segments.length; i++) {
      if (readGeneration.current !== generation) break;
      const seg = passage.segments[i];
      setActiveSegIdx(i);
      if (displayMode !== 'listen_only') {
        segRefs.current[i]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
      const voice = voiceForSegment(passage.lang, seg.voice_gender, settings.voices[passage.lang]);
      await audio.playText(seg.text, passage.lang, { rate: effectiveRate, voice, key: `reading-seg-${passage.id}-${i}` });
      if (readGeneration.current !== generation) break;
      await waitUntilAudioIdle();
      if (readGeneration.current !== generation) break;
      await new Promise(r => window.setTimeout(r, displayMode === 'shadow' ? 1100 : 450));
    }
    if (readGeneration.current === generation) {
      setPlayingAll(false);
      setActiveSegIdx(null);
    }
  }

  function playSingleSegment(seg: ReadingSegment) {
    const speak = () => {
      stopReading();
      const generation = readGeneration.current;
      setActiveSegIdx(seg.index);
      const voice = voiceForSegment(passage.lang, seg.voice_gender, settings.voices[passage.lang]);
      void audio.playText(seg.text, passage.lang, { rate: effectiveRate, voice, key: `reading-seg-${passage.id}-${seg.index}` })
        .then(async () => {
          if (readGeneration.current !== generation) return;
          await waitUntilAudioIdle();
          if (readGeneration.current === generation) setActiveSegIdx(null);
        });
    };
    const bounds = segmentBounds(seg, sceneWindow);
    if (bounds && scenePlayer.current?.playLine({ bounds, lineIndex: seg.index, rate: effectiveRate, fallback: speak,
      finished: () => setActiveSegIdx(current => current === seg.index ? null : current) })) {
      setActiveSegIdx(seg.index);
      return;
    }
    scenePlayer.current?.close();
    speak();
  }
  const viewPicture = <button type="button" className="text-btn small-copy" onClick={() => scenePlayer.current?.focusPlayer()}>
    <Film size={14} />查看画面
  </button>;

  async function submitQuiz() {
    setSubmitting(true);
    setSubmitError('');
    try {
      const res = await reading.submit(passage.id, answers, passage.quiz_revision);
      setGrade(res);
      onUpdated({ ...passage, last_answers: answers, last_score: res.score, last_total: res.total });
    } catch (failure) {
      setNewQuestions(failure instanceof ApiError && failure.status === 409);
      setSubmitError(errorMessage(failure));
    } finally {
      setSubmitting(false);
    }
  }

  async function reloadQuestions() {
    setSubmitting(true);
    try { onUpdated(await reading.get(passage.id)); }
    catch (error) { setSubmitError(errorMessage(error)); }
    finally { setSubmitting(false); }
  }

  async function togglePublic() {
    setActionBusy(true);
    try {
      const updated = await reading.patch(passage.id, { is_public: !passage.is_public });
      onUpdated(updated);
    } finally {
      setActionBusy(false);
    }
  }

  async function handleDelete() {
    setActionBusy(true);
    try {
      await reading.remove(passage.id);
      stopAll();
      onDeleted(passage.id);
    } finally {
      setActionBusy(false);
    }
  }

  const targetTexts = useMemo(() => new Set(passage.target_words.map(w => w.text)), [passage.target_words]);
  const isOwner = passage.user_id === user?.id;
  const isAdmin = hasPerm('admin.access');
  const answeredCount = Object.keys(answers).length;

  function locateSegment(segIdx: number | null) {
    if (segIdx === null || segIdx < 0 || segIdx >= passage.segments.length) return;
    if (displayMode === 'listen_only') setDisplayMode('study');
    setEvidenceSegIdx(segIdx);
    const segment = passage.segments.find(item => item.index === segIdx);
    if (grade && sceneWindow && segment) playSingleSegment(segment);
    requestAnimationFrame(() => {
      segRefs.current[segIdx]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  }

  return (
    <div className="view-stack">
      <div className="reading-top-bar">
        <button type="button" className="btn small" onClick={() => { stopAll(); onBack(); }}>
          <ArrowLeft size={15} />返回阅读文库
        </button>
        <div className="inline-wrap">
          <LangBadge lang={passage.lang} full />
          {passage.source_kind === 'curated'
            ? <span className="badge badge-curated"><Globe2 size={11} />{passage.source_label || '精选真题'}</span>
            : passage.source_kind === 'custom'
              ? <span className="badge scene-real_life"><FileText size={11} />{passage.source_label || '自定义文本'}</span>
              : <span className="badge badge-ai"><Sparkles size={11} />AI 生成</span>}
          <span className={`badge ${passage.style === 'anime_dialogue' ? 'scene-anime' : 'neutral'}`}>{styleLabels[passage.style]}</span>
          {passage.length && <span className={`badge ${passage.length === 'extra_long' ? 'badge-extra' : passage.length === 'long' ? 'lang-en' : 'neutral'}`}>{lengthLabels[passage.length]}</span>}
          {masterySummary && (
            <span className="badge scene-real_life" title={`已掌握 ${masterySummary.mastered} · 学习中 ${masterySummary.learning} / 共识别 ${masterySummary.total} 词`}>
              本篇掌握度 {masterySummary.pct}%
            </span>
          )}
          {passage.deck_name && <span className="badge neutral">{passage.deck_name}</span>}
          <span className="badge neutral">{passage.difficulty}</span>
        </div>
        <div className="inline-wrap reading-top-actions">
          {isAdmin && (
            <button type="button" className="btn small" disabled={actionBusy} onClick={() => void togglePublic()}>
              <Globe2 size={14} />{passage.is_public ? '取消公开' : '公开给全站'}
            </button>
          )}
          {(isOwner || isAdmin) && (
            <button type="button" className="btn small delete-btn" disabled={actionBusy} onClick={() => void handleDelete()}>
              <Trash2 size={14} />删除
            </button>
          )}
        </div>
      </div>

      {sceneWindow && <LessonScene key={passage.id} ref={scenePlayer} deckId={passage.deck_id} window={sceneWindow}
        stopReading={stopReading} onAvailable={setSceneAvailable} onLineSelected={setOriginalLine} />}

      {/* Audio & Display Mode Control Ribbon */}
      <section className="card reading-ribbon">
        <div className="reading-ribbon-left">
          <button
            type="button"
            className="btn primary reading-play-all"
            onClick={() => { if (playingAll) stopAll(); else void playFromSegment(activeSegIdx ?? 0); }}
          >
            {playingAll ? <><Pause size={16} />暂停整文朗读</> : <><Play size={16} />整文连续朗读</>}
          </button>
          <div className="segments" aria-label="阅读模式">
            <button type="button" aria-pressed={displayMode === 'study'} onClick={() => setDisplayMode('study')}>
              <BookOpen size={13} /> 精读对照
            </button>
            <button type="button" aria-pressed={displayMode === 'shadow'} onClick={() => setDisplayMode('shadow')}>
              <Mic size={13} /> 看着跟读
            </button>
            <button type="button" aria-pressed={displayMode === 'listen_only'} onClick={() => setDisplayMode('listen_only')}>
              <Headphones size={13} /> 纯听力盲听
            </button>
          </div>
        </div>

        <div className="inline-wrap">
          {displayMode === 'shadow' && (
            <button type="button" className="btn small" aria-pressed={slowShadow} onClick={() => setSlowShadow(v => !v)}>
              0.75x 慢速跟读
            </button>
          )}
          {displayMode !== 'listen_only' && (
            <>
              <button type="button" className="btn small" aria-pressed={showMastery} onClick={() => setShowMastery(v => !v)}>
                生词高亮
              </button>
              <button type="button" className="btn small" aria-pressed={highlightTargets} onClick={() => setHighlightTargets(v => !v)}>
                <Highlighter size={14} />目标词提示
              </button>
              <button type="button" className="btn small" aria-pressed={showTranslation} onClick={() => setShowTranslation(v => !v)}>
                {showTranslation ? <><EyeOff size={14} />隐藏译文</> : <><Eye size={14} />中文译文</>}
              </button>
            </>
          )}
        </div>
      </section>

      {/* Dual-column Reading + Quiz Stage */}
      <div className="reading-grid">
        {/* Left: Text / Dialogue / Blind-Listening Stage */}
        <section className={`card reading-stage mode-${displayMode}`}>
          <header className="reading-article-head">
            <Pixel name="book" size={30} />
            <h2 lang={passage.lang}>{passage.title}</h2>
            {(showTranslation || displayMode !== 'listen_only') && passage.title_zh && (
              <p className="muted">{passage.title_zh}</p>
            )}
          </header>

          {displayMode === 'listen_only' ? (
            <div className="blind-listen-stage">
              <button
                type="button"
                className={`listen-orb ${playingAll ? 'is-playing' : ''}`}
                onClick={() => { if (playingAll) stopAll(); else void playFromSegment(0); }}
                aria-label={playingAll ? '暂停整文朗读' : '连续朗读全文'}
              >
                {playingAll ? <AudioLines size={34} /> : <Volume2 size={34} />}
              </button>
              <h3>纯听力盲听模式</h3>
              <p className="muted">
                {sceneAvailable ? '可以先播放本幕原声，再点下方的句子编号重听。' : '可以先连续朗读一遍，再逐句听。'}
                答完题后，揭晓原文与译文核对。
              </p>
              {activeSegIdx !== null && (
                <span className="badge lang-en">正在播放第 {activeSegIdx + 1} / {passage.segments.length} 句…</span>
              )}
              <div className="blind-seg-pills">
                {passage.segments.map(seg => (
                  <button
                    key={seg.index}
                    type="button"
                    className={`btn small ${activeSegIdx === seg.index ? 'primary' : ''}`}
                    onClick={() => playSingleSegment(seg)}
                  >
                    第 {seg.index + 1} 句
                  </button>
                ))}
              </div>
              {originalLine !== null && viewPicture}
              <button type="button" className="btn" onClick={() => { setDisplayMode('study'); setShowTranslation(true); }}>
                <Eye size={15} />揭晓原文与译文
              </button>
            </div>
          ) : (
            <div className={`reading-segments ${isDialogue ? 'is-dialogue' : 'is-prose'}`}>
              {passage.segments.map(seg => {
                const isActive = activeSegIdx === seg.index;
                const hasOriginal = sceneAvailable && Boolean(segmentBounds(seg, sceneWindow));
                const isEvidence = evidenceSegIdx === seg.index;
                const matchedTargets = highlightTargets
                  ? [...targetTexts].filter(w => seg.text.toLowerCase().includes(w.toLowerCase()))
                  : [];

                return (
                  <article
                    key={seg.index}
                    ref={el => { segRefs.current[seg.index] = el; }}
                    className={`reading-seg ${isActive ? 'is-active' : ''} ${isEvidence ? 'is-evidence' : ''} ${seg.voice_gender === 'male' ? 'voice-male' : 'voice-female'}`}
                  >
                    <div className="seg-top">
                      <div className="inline-wrap">
                        <span className="seg-index">#{seg.index + 1}</span>
                        {seg.speaker && (
                          <span className={`speaker-pill ${seg.voice_gender === 'male' ? 'speaker-m' : 'speaker-f'}`}>
                            {seg.speaker}
                          </span>
                        )}
                        {matchedTargets.map(w => (
                          <span key={w} className="target-hint-pill" lang={passage.lang}>{w}</span>
                        ))}
                      </div>
                      <div className="inline-wrap">
                        {originalLine === seg.index && viewPicture}
                        <button type="button" className={hasOriginal ? 'btn small' : 'icon-btn'}
                          title={hasOriginal ? '播放本句原声' : '朗读本句'}
                          aria-label={hasOriginal ? `播放第 ${seg.index + 1} 句原声` : `朗读第 ${seg.index + 1} 句`}
                          onClick={() => playSingleSegment(seg)}>
                          {hasOriginal ? <><Play size={14} />原声</> : <Volume2 size={15} />}
                        </button>
                      </div>
                    </div>
                    <InteractiveSentence
                      text={seg.text}
                      lang={passage.lang}
                      showFurigana={displayMode === 'shadow' ? true : settings.furigana}
                      className={`reading-seg-text ${displayMode === 'shadow' ? 'shadow-text' : ''}`}
                      masteryMap={showMastery ? masteryMap : undefined}
                      onInspectToken={setLookupToken}
                    />
                    {showTranslation && seg.translation_zh && (
                      <p className="translation-line">{seg.translation_zh}</p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Right: Multi-Type Quiz Pane */}
        <aside className="card reading-quiz-pane stack" aria-label="随堂理解练习">
          <div className="section-row reading-quiz-head">
            <div className="inline-wrap">
              <ListChecks size={18} />
              <h2>理解与完形测验</h2>
            </div>
            <span className="badge neutral">{answeredCount} / {passage.questions.length} 已作答</span>
          </div>

          {grade && (
            <div className={`score-banner ${grade.score === grade.total ? 'is-perfect' : ''}`}>
              <div>
                <strong>本次得分：{grade.score} / {grade.total}（{Math.round((grade.score / Math.max(1, grade.total)) * 100)}%）</strong>
                <p className="small-copy">可点击下方每题的「定位原文」核对依据句，或重做一遍。</p>
              </div>
              <button
                type="button"
                className="btn small"
                onClick={() => { setGrade(null); setAnswers({}); setEvidenceSegIdx(null); }}
              >
                <RotateCcw size={13} />重做
              </button>
            </div>
          )}

          {!passage.questions.length ? (
            <div className="custom-quiz-empty stack">
              <p className="muted small-copy">
                这篇是自定义导入的精读文章，目前尚未生成配套测验题。你可以先点击左侧正文任意词查词典、收生词、整文跟读，或随时让 AI 为本文出一套阅读理解题。
              </p>
              {genQError && <ErrorNotice message={genQError} />}
              {hasPerm('ai.story') && (isOwner || isAdmin) && (
                <button
                  type="button"
                  className="btn primary"
                  disabled={genQBusy}
                  onClick={() => void handleGenerateQuestionsForCustom()}
                >
                  {genQBusy ? <><LoaderCircle size={15} className="spinner" />正在为本文出题…</> : <><Sparkles size={15} />让 AI 为本文生成 5 道测验题</>}
                </button>
              )}
            </div>
          ) : (
            <>
              <div className="stack">
                {passage.questions.map((q, qIdx) => {
              const res = grade?.results.find(r => r.question_id === q.id);
              const chosen = answers[q.id];
              return (
                <div className="reading-q-card" key={q.id}>
                  <div className="section-row">
                    <div className="inline-wrap">
                      <span className="q-num">Q{qIdx + 1}</span>
                      <span className={`badge ${q.type === 'cloze' ? 'scene-anime' : q.type === 'vocab_context' ? 'lang-ja' : 'lang-en'}`}>
                        {questionTypeLabels[q.type]}
                      </span>
                      {q.target_word && grade && <span className="badge neutral" lang={passage.lang}>{q.target_word}</span>}
                    </div>
                    {q.segment_index !== null && (!sceneWindow || grade) && (
                      <button
                        type="button"
                        className="text-btn small-copy"
                        onClick={() => locateSegment(q.segment_index)}
                      >
                        <MapPin size={12} />定位第 {q.segment_index + 1} 句
                      </button>
                    )}
                  </div>

                  <p className="reading-q-prompt">{q.prompt}</p>

                  <div className={`reading-q-options ${q.type === 'true_false' ? 'two-col' : ''}`}>
                    {q.options.map((opt, optIdx) => {
                      let cls = '';
                      if (res) {
                        if (optIdx === res.correct_index) cls = 'is-correct';
                        else if (optIdx === res.chosen_index) cls = 'is-wrong';
                        else cls = 'is-dim';
                      } else if (chosen === optIdx) {
                        cls = 'is-selected';
                      }
                      return (
                        <button
                          key={optIdx}
                          type="button"
                          disabled={Boolean(grade)}
                          className={`reading-opt ${cls}`}
                          onClick={() => setAnswers(prev => ({ ...prev, [q.id]: optIdx }))}
                        >
                          <span className="opt-letter">{String.fromCharCode(65 + optIdx)}</span>
                          <span>{opt}</span>
                        </button>
                      );
                    })}
                  </div>

                  {res && (
                    <div className={`reading-explain ${res.is_correct ? 'is-ok' : 'is-bad'}`}>
                      {res.is_correct ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                      <span>{res.explanation_zh}</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {submitError && <ErrorNotice message={submitError} />}
          {newQuestions && <button type="button" className="btn" disabled={submitting} onClick={() => void reloadQuestions()}>载入新版题目</button>}

          {!grade && (
            <button
              type="button"
              className="btn primary"
              disabled={submitting || newQuestions || answeredCount === 0}
              onClick={() => void submitQuiz()}
            >
              {submitting ? '正在判分…' : `提交答卷（已选 ${answeredCount}/${passage.questions.length} 题）`}
            </button>
          )}
            </>
          )}
        </aside>
      </div>

      {/* Bottom Target Vocabulary Recap & FSRS Sync */}
      {!!passage.target_words.length && (
        <section className="card target-recap stack">
          <div className="section-row">
            <div className="inline-wrap">
              <Sparkles size={17} />
              <h3>本篇涵盖的核心词汇（{passage.target_words.length} 词）</h3>
            </div>
            <span className="muted small-copy">点词朗读，也可直接同步到你的 FSRS 复习进度</span>
          </div>
          <div className="target-word-grid">
            {passage.target_words.map(w => {
              return (
                <div className="target-word-chip" key={w.word_id}>
                  <div className="section-row">
                    <div className="inline-wrap">
                      <strong lang={passage.lang}>{w.text}</strong>
                      {w.reading && <span className="muted small-copy" lang={passage.lang}>{w.reading}</span>}
                    </div>
                    <SpeakButton text={w.text} lang={passage.lang} reading={w.reading} />
                  </div>
                  <p className="muted small-copy">{w.meaning_zh}</p>
                  {user && hasPerm('review.use') && <ReadingWordRating key={`${user.id}/${passage.id}/${w.word_id}`}
                    owner={user.id} passageId={passage.id} wordId={w.word_id} />}
                </div>
              );
            })}
          </div>
        </section>
      )}
      <WordLookupDrawer
        lang={passage.lang}
        token={lookupToken}
        onClose={() => setLookupToken(null)}
        onMasteryChanged={(terms, status) => {
          setMasteryMap(prev => {
            const next = { ...prev };
            for (const t of terms) {
              const key = passage.lang === 'en' ? t.toLowerCase() : t;
              next[key] = status;
            }
            return next;
          });
        }}
      />
    </div>
  );
}

export default function ReadingView() {
  const { decks, health, user, hasPerm, refreshUser, readingPreset, consumeReading } = useApp();
  const deckList = decks ?? [];
  const canGenerate = hasPerm('ai.story');
  const isAdmin = hasPerm('admin.access');

  const entryParams = new URLSearchParams(window.location.hash.split('?')[1]);
  const videoLibrary = entryParams.get('source') === 'video' || entryParams.has('lesson');
  const [subTab, setSubTab] = useState<'generate' | 'import' | 'library'>(() => (canGenerate && !videoLibrary ? 'generate' : 'library'));
  const [activePassage, setActivePassage] = useState<ReadingPassageDetail | null>(null);

  // Optional preset words handed over from Mistake Book
  const [mistakePreset, setMistakePreset] = useState<{ lang: Lang; word_ids: number[]; words: string[] } | null>(null);

  // Custom Paste & Read form state
  const [importLang, setImportLang] = useState<Lang>('en');
  const [importTitle, setImportTitle] = useState('');
  const [importSourceLabel, setImportSourceLabel] = useState('');
  const [importText, setImportText] = useState('');
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState('');

  // Generator controls (strict Level 1 Lang -> Level 2 matching decks!)
  const [lang, setLang] = useState<Lang>('ja');
  const [deckId, setDeckId] = useState<string>('');
  const [selectionMode, setSelectionMode] = useState<'smart' | 'deck_random' | 'range'>('smart');
  const [wordCount, setWordCount] = useState<6 | 8 | 10 | 12>(8);
  const [rangeStart, setRangeStart] = useState('1');
  const [rangeEnd, setRangeEnd] = useState('50');
  const [style, setStyle] = useState<ReadingStyle>('anime_dialogue');
  const [length, setLength] = useState<ReadingLength>('medium');
  const [difficulty, setDifficulty] = useState('N4-N3');
  const [topic, setTopic] = useState('');
  const [qTypes, setQTypes] = useState<ReadingQuestionType[]>(['cloze', 'vocab_context', 'comprehension', 'true_false']);
  const [qCount, setQCount] = useState<4 | 5 | 6 | 8>(5);
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState('');

  // Library state
  const [libLang, setLibLang] = useState<Lang | ''>('');
  const [libSource, setLibSource] = useState<ReadingSourceKind | 'video' | ''>(videoLibrary ? 'video' : '');
  const [libScope, setLibScope] = useState<'all' | 'mine' | 'public' | 'studied'>('all');
  const [library, setLibrary] = useState<ReadingPassageSummary[]>([]);
  const [libTotal, setLibTotal] = useState(0);
  const [libLoading, setLibLoading] = useState(true);
  const [libError, setLibError] = useState('');
  const [openingId, setOpeningId] = useState<number | null>(null);

  const libraryRequest = useRef<AbortController | null>(null);
  const passageRequest = useRef<AbortController | null>(null);
  const linkedLesson = useRef(false);

  const matchingDecks = useMemo(() => decksForLang(deckList, lang), [deckList, lang]);

  const loadLibrary = useCallback(async () => {
    libraryRequest.current?.abort();
    const request = new AbortController();
    libraryRequest.current = request;
    setLibLoading(true);
    setLibError('');
    try {
      const page = await reading.list({
        lang: libLang || undefined,
        scope: libScope,
        source_kind: libSource === 'video' ? 'curated' : libSource || undefined,
        video_only: libSource === 'video' || undefined,
        limit: 40,
      }, request.signal);
      if (request.signal.aborted) return;
      setLibrary(page.items);
      setLibTotal(page.total);
    } catch (failure) {
      if (!request.signal.aborted) setLibError(errorMessage(failure));
    } finally {
      if (!request.signal.aborted) setLibLoading(false);
    }
  }, [libLang, libScope, libSource]);

  useEffect(() => { void loadLibrary(); return () => libraryRequest.current?.abort(); }, [loadLibrary]);

  useEffect(() => {
    // Previous releases used a shared storage key, which has no safe account association.
    try { sessionStorage.removeItem('kotobit_reading_mistake_words'); } catch { /* Storage is optional. */ }
    if (!readingPreset || !canGenerate) return;
    consumeReading();
    setMistakePreset(readingPreset);
    setLang(readingPreset.lang);
    setDeckId('');
    setDifficulty(readingPreset.lang === 'ja' ? 'N4-N3' : 'intermediate');
    setStyle(readingPreset.lang === 'ja' ? 'anime_dialogue' : 'dialogue');
    setSubTab('generate');
  }, [readingPreset, canGenerate]);

  function handleLangChange(nextLang: Lang) {
    if (mistakePreset && nextLang !== mistakePreset.lang) setMistakePreset(null);
    setLang(nextLang);
    const allowed = decksForLang(deckList, nextLang);
    if (deckId && !allowed.some(d => d.id === deckId)) setDeckId('');
    setDifficulty(nextLang === 'ja' ? 'N4-N3' : 'intermediate');
    setStyle(nextLang === 'ja' ? 'anime_dialogue' : 'dialogue');
  }

  function handleDeckChange(nextDeckId: string) {
    if (nextDeckId) setMistakePreset(null);
    setDeckId(nextDeckId);
    const chosen = deckList.find(d => d.id === nextDeckId);
    if (chosen?.category === 'anime') setStyle('anime_dialogue');
  }

  function toggleQType(t: ReadingQuestionType) {
    setQTypes(prev => {
      if (prev.includes(t)) return prev.length > 1 ? prev.filter(x => x !== t) : prev;
      return [...prev, t];
    });
  }

  async function handleGenerate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canGenerate || generating) return;
    setGenerating(true);
    setGenError('');
    try {
      const start0 = Math.max(0, (Number(rangeStart) || 1) - 1);
      const end0 = Math.max(start0 + wordCount, Number(rangeEnd) || 50);
      const created = await reading.generate({
        lang,
        deck_id: mistakePreset ? null : (deckId || null),
        selection_mode: mistakePreset ? 'custom' : selectionMode,
        word_count: mistakePreset ? mistakePreset.word_ids.length : wordCount,
        word_ids: mistakePreset ? mistakePreset.word_ids : undefined,
        range_start: start0,
        range_end: end0,
        style,
        length,
        difficulty,
        topic: topic.trim(),
        question_types: qTypes,
        question_count: qCount,
      });
      setMistakePreset(null);
      refreshUser();
      void loadLibrary();
      setActivePassage(created);
    } catch (failure) {
      setGenError(errorMessage(failure));
      refreshUser();
    } finally {
      setGenerating(false);
    }
  }

  async function handleImportCustomText(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (importing || !importTitle.trim() || importText.trim().length < 20) return;
    setImporting(true);
    setImportError('');
    try {
      const created = await reading.importText({
        lang: importLang,
        title: importTitle.trim(),
        text: importText.trim(),
        source_label: importSourceLabel.trim() || '自定义精读',
        style: 'daily_article',
      });
      setImportTitle('');
      setImportSourceLabel('');
      setImportText('');
      void loadLibrary();
      setActivePassage(created);
    } catch (failure) {
      setImportError(errorMessage(failure));
    } finally {
      setImporting(false);
    }
  }

  const openPassage = useCallback(async (id: number) => {
    passageRequest.current?.abort();
    const request = new AbortController();
    passageRequest.current = request;
    setOpeningId(id);
    setLibError('');
    try {
      const detail = await reading.get(id, request.signal);
      if (request.signal.aborted) return;
      setActivePassage(detail);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (failure) {
      if (!request.signal.aborted) setLibError(errorMessage(failure));
    } finally {
      if (!request.signal.aborted) setOpeningId(null);
    }
  }, []);

  useEffect(() => {
    function followLesson() {
      if (window.location.hash.split('?')[0] !== '#reading') return;
      const params = new URLSearchParams(window.location.hash.split('?')[1]);
      const id = params.get('lesson');
      if (id && /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id))) {
        linkedLesson.current = true;
        setSubTab('library'); setLibSource('video');
        void openPassage(Number(id));
      } else if (linkedLesson.current || params.get('source') === 'video') {
        linkedLesson.current = false;
        passageRequest.current?.abort();
        setActivePassage(null); setOpeningId(null); setSubTab('library');
        if (params.get('source') === 'video') setLibSource('video');
      }
    }
    followLesson();
    window.addEventListener('hashchange', followLesson);
    return () => { window.removeEventListener('hashchange', followLesson); passageRequest.current?.abort(); };
  }, [openPassage]);

  if (activePassage) {
    return (
      <PassageReader
        key={`${activePassage.id}:${activePassage.quiz_revision ?? 1}`} passage={activePassage}
        onBack={() => {
          if (linkedLesson.current) window.location.hash = 'reading?source=video';
          setActivePassage(null); void loadLibrary();
        }}
        onUpdated={updated => {
          setActivePassage(updated);
          setLibrary(prev => prev.map(item => (item.id === updated.id ? { ...item, ...updated } : item)));
        }}
        onDeleted={deletedId => {
          setActivePassage(null);
          setLibrary(prev => prev.filter(item => item.id !== deletedId));
          setLibTotal(n => Math.max(0, n - 1));
        }}
      />
    );
  }

  const quotaExhausted = user ? user.daily_ai_quota >= 0 && user.ai_used_today >= user.daily_ai_quota : false;
  const llmDisabled = health?.llm_configured === false;

  return (
    <div className="view-stack">
      <RoomHeading room="reading"
        title="阅读理解"
        description="选一篇喜欢的故事，慢慢读，跟着听。"
      />

      <div className="card work-tabs">
        {canGenerate && (
          <button className="btn" aria-label="现场生成阅读" aria-pressed={subTab === 'generate'} onClick={() => setSubTab('generate')}>
            <Sparkles size={16} />生成阅读
          </button>
        )}
        <button className="btn" aria-label="导入外部文本精读" aria-pressed={subTab === 'import'} onClick={() => setSubTab('import')}>
          <FileText size={16} />导入精读
        </button>
        <button className="btn" aria-label={`历史阅读文库 (${libTotal})`} aria-pressed={subTab === 'library'} onClick={() => setSubTab('library')}>
          <Clock size={16} /><span>阅读文库 ({libTotal})</span>
        </button>
      </div>

      {subTab === 'import' ? (
        <form className="card reading-gen-card stack" onSubmit={handleImportCustomText}>
          <div className="section-row">
            <div>
              <strong>粘贴任意外刊、轻小说或字幕进行精读与听读</strong>
              <p className="muted small-copy">导入后可逐句朗读、查看日语假名、点词查释义和收生词。导入不消耗 AI 额度，可在阅读时按需生成题目。</p>
            </div>
          </div>
          <div className="launchpad-filters">
            <label className="compact-field">
              <span>文章语言</span>
              <div className="segments">
                <button type="button" aria-pressed={importLang === 'en'} onClick={() => setImportLang('en')}>英语 EN</button>
                <button type="button" aria-pressed={importLang === 'ja'} onClick={() => setImportLang('ja')}>日语 JA</button>
              </div>
            </label>
            <label className="compact-field">
              <span>文章标题</span>
              <input
                className="field"
                required
                maxLength={120}
                value={importTitle}
                onChange={e => setImportTitle(e.target.value)}
                placeholder={importLang === 'ja' ? '例如：NHK 每日新闻 / 轻小说第 1 章' : '例如：The Economist — AI & Productivity'}
              />
            </label>
            <label className="compact-field">
              <span>来源标签（选填）</span>
              <input
                className="field"
                maxLength={40}
                value={importSourceLabel}
                onChange={e => setImportSourceLabel(e.target.value)}
                placeholder="例如：外刊精读 / 轻小说"
              />
            </label>
          </div>
          <label className="compact-field">
            <span>正文内容（20 – 12,000 字符，按空行或换行自动分句分段）</span>
            <textarea
              className="field"
              rows={10}
              required
              minLength={20}
              maxLength={12000}
              value={importText}
              onChange={e => setImportText(e.target.value)}
              placeholder={importLang === 'ja' ? '在此粘贴日语文章、新闻或动漫台词…' : 'Paste any English article, essay, or transcript here...'}
            />
          </label>
          {importError && <ErrorNotice message={importError} />}
          <div className="launchpad-cta">
            <span className="muted small-copy">导入后仅保存在你自己的个人文库中，随时可听读与收生词。</span>
            <button className="btn primary launch-btn" disabled={importing || importText.trim().length < 20 || !importTitle.trim()}>
              {importing ? <><LoaderCircle size={17} className="spinner" />正在解析文本…</> : <><FileText size={17} />开始精读与听读</>}
            </button>
          </div>
        </form>
      ) : subTab === 'generate' && canGenerate ? (
        <form className="card reading-gen-card stack" onSubmit={handleGenerate}>
          {mistakePreset && (
            <div className="mistake-preset-banner">
              <div>
                <strong>已从顽固错题本载入 {mistakePreset.word_ids.length} 个错词</strong>
                <div className="inline-wrap" style={{ marginTop: 6 }}>
                  {mistakePreset.words.map(w => <span key={w} className="target-hint-pill" lang={mistakePreset.lang}>{w}</span>)}
                </div>
              </div>
              <button type="button" className="icon-btn" title="取消错词锁定" onClick={() => setMistakePreset(null)}>
                <X size={16} />
              </button>
            </div>
          )}
          <div className="gen-section">
            <p className="field-caption"><span className="step-no">1</span>语言与词库</p>
            <div className="launchpad-filters">
              <label className="compact-field">
                <span>目标语言</span>
                <div className="segments">
                  <button type="button" aria-pressed={lang === 'ja'} onClick={() => handleLangChange('ja')}>日语 JA</button>
                  <button type="button" aria-pressed={lang === 'en'} onClick={() => handleLangChange('en')}>英语 EN</button>
                </div>
              </label>

              <label className="compact-field">
                <span>词汇来源（仅显示{lang === 'ja' ? '日语' : '英语'}词库）</span>
                <select className="field" value={deckId} onChange={e => handleDeckChange(e.target.value)} disabled={generating}>
                  <option value="">全部{lang === 'ja' ? '日语' : '英语'}词库</option>
                  {groupDecksByCategory(matchingDecks).map(g => (
                    <optgroup key={g.category} label={g.label}>
                      {g.decks.map(d => (
                        <option key={d.id} value={d.id}>{d.name}（{d.word_count} 词）</option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </label>

              <label className="compact-field">
                <span>难度档位</span>
                <select className="field" value={difficulty} onChange={e => setDifficulty(e.target.value)} disabled={generating}>
                  {difficultiesByLang[lang].map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
              </label>
            </div>
          </div>

          <div className="gen-section">
            <p className="field-caption"><span className="step-no">2</span>选词方式与数量</p>
            <div className="inline-wrap gen-row-spaced">
              <div className="segments">
                <button type="button" aria-pressed={selectionMode === 'smart'} onClick={() => setSelectionMode('smart')}>智能选词<span className="pick-note">（优先复习和错词）</span></button>
                <button type="button" aria-pressed={selectionMode === 'deck_random'} onClick={() => setSelectionMode('deck_random')}>随机抽词</button>
                <button type="button" aria-pressed={selectionMode === 'range'} onClick={() => setSelectionMode('range')}>指定范围</button>
              </div>
              <div className="segments">
                {([6, 8, 10, 12] as const).map(n => (
                  <button key={n} type="button" aria-pressed={wordCount === n} onClick={() => setWordCount(n)}>{n} 个词</button>
                ))}
              </div>
            </div>
            {selectionMode === 'range' && (
              <div className="inline-wrap range-inputs">
                <span className="small-copy muted">从词库第</span>
                <input className="field range-num" type="number" min={1} value={rangeStart} onChange={e => setRangeStart(e.target.value)} />
                <span className="small-copy muted">到第</span>
                <input className="field range-num" type="number" min={2} value={rangeEnd} onChange={e => setRangeEnd(e.target.value)} />
                <span className="small-copy muted">词范围内抽取</span>
              </div>
            )}
          </div>

          <div className="gen-section">
            <p className="field-caption"><span className="step-no">3</span>篇幅、文体与主题</p>
            <div className="length-grid">
              {lengthOptions.map(opt => (
                <button
                  key={opt.id}
                  type="button"
                  className={`mode-card length-card ${length === opt.id ? 'selected' : ''}`}
                  aria-pressed={length === opt.id}
                  onClick={() => setLength(opt.id)}
                >
                  <div className="section-row">
                    <strong>{opt.label}</strong>
                    <span className={`badge ${opt.id === 'long' ? 'lang-en' : 'neutral'}`}>{opt.badge}</span>
                  </div>
                  <p>{lang === 'ja' ? opt.descJa : opt.descEn}</p>
                </button>
              ))}
            </div>
            <div className="style-grid" style={{ marginTop: 10 }}>
              {styleOptions.map(opt => (
                <button
                  key={opt.id}
                  type="button"
                  className={`mode-card ${style === opt.id ? 'selected' : ''}`}
                  aria-pressed={style === opt.id}
                  onClick={() => setStyle(opt.id)}
                >
                  <strong><Pixel name={opt.id === 'anime_dialogue' ? 'blossom' : opt.id === 'dialogue' ? 'cup' : opt.id === 'story' ? 'book' : 'pencil'}/>{opt.label}</strong>
                  <p>{opt.desc}</p>
                </button>
              ))}
            </div>
            <label className="compact-field" style={{ marginTop: 10 }}>
              <span>自定义具体主题（选填，留空由 AI 按所选词库自动发挥）</span>
              <input
                className="field"
                value={topic}
                maxLength={120}
                onChange={e => setTopic(e.target.value)}
                placeholder={lang === 'ja' ? '例如：芙莉莲与菲伦在雨天的旅馆聊过去 / 东京便利店买早餐' : '例如：周一团队站会讨论上线延期 / 在纽约咖啡馆偶遇老朋友'}
                disabled={generating}
              />
            </label>
          </div>

          <div className="gen-section">
            <div className="section-row">
              <p className="field-caption" style={{ margin: 0 }}><span className="step-no">4</span>题型与题量</p>
              <div className="segments">
                {([4, 5, 6, 8] as const).map(n => (
                  <button key={n} type="button" aria-pressed={qCount === n} onClick={() => setQCount(n)}>{n} 道题</button>
                ))}
              </div>
            </div>
            <div className="perm-list" style={{ marginTop: 8 }}>
              {questionTypeOptions.map(opt => {
                const checked = qTypes.includes(opt.id);
                return (
                  <label className={`perm-chip ${checked ? 'checked' : ''}`} key={opt.id}>
                    <input type="checkbox" checked={checked} onChange={() => toggleQType(opt.id)} />
                    <span className="perm-box">{checked && '✓'}</span>
                    <span className="perm-text">
                      <strong>{opt.label}</strong>
                      <small>{opt.desc}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          {llmDisabled && <ErrorNotice message="AI 服务尚未配置，暂不能现场生成，可切换至「阅读文库」阅读已有范文。" />}
          {quotaExhausted && <ErrorNotice message="今日 AI 额度已用完，可前往「阅读文库」免费重听、重做历史文章。" />}
          {genError && <ErrorNotice message={genError} />}

          <div className="launchpad-cta">
            <span className="muted small-copy">生成完成后自动存入你的个人阅读文库，支持反复整文听读、盲听和刷题。</span>
            <button className="btn primary launch-btn" disabled={generating || llmDisabled || quotaExhausted}>
              {generating ? <><LoaderCircle size={17} className="spinner" />{length === 'short' ? '正在创作文章与题目（约 15–20 秒）…' : length === 'extra_long' ? '正在精编超长考试级文章与题目（约 50–75 秒）…' : '正在两阶段精编长文与题目（约 30–45 秒）…'}</> : <><Sparkles size={17} />生成专属阅读理解</>}
            </button>
          </div>
        </form>
      ) : (
        <section className="stack">
          <div className="card library-toolbar">
            <div className="inline-wrap">
              <div className="segments" aria-label="文章来源筛选">
                <button type="button" aria-pressed={libSource === ''} onClick={() => setLibSource('')}>全部来源</button>
                <button type="button" aria-pressed={libSource === 'video'} onClick={() => setLibSource('video')}>动漫原声</button>
                <button type="button" aria-pressed={libSource === 'curated'} onClick={() => setLibSource('curated')}>精选文库（真题·原著）</button>
                <button type="button" aria-pressed={libSource === 'custom'} onClick={() => setLibSource('custom')}>自定义导入</button>
                <button type="button" aria-pressed={libSource === 'ai'} onClick={() => setLibSource('ai')}>AI 生成</button>
              </div>
              <div className="segments" aria-label="文章语言筛选">
                <button type="button" aria-pressed={libLang === ''} onClick={() => setLibLang('')}>全部语言</button>
                <button type="button" aria-pressed={libLang === 'ja'} onClick={() => setLibLang('ja')}>日语 JA</button>
                <button type="button" aria-pressed={libLang === 'en'} onClick={() => setLibLang('en')}>英语 EN</button>
              </div>
            </div>
            <div className="segments" aria-label="可见范围筛选">
              <button type="button" aria-pressed={libScope === 'all'} onClick={() => setLibScope('all')}>全部可见</button>
              <button type="button" aria-pressed={libScope === 'studied'} onClick={() => setLibScope('studied')}>我做过的</button>
              <button type="button" aria-pressed={libScope === 'mine'} onClick={() => setLibScope('mine')}>我生成的</button>
              <button type="button" aria-pressed={libScope === 'public'} onClick={() => setLibScope('public')}>公开可见</button>
            </div>
          </div>

          {libError ? (
            <ErrorNotice message={libError} retry={() => void loadLibrary()} />
          ) : libLoading ? (
            <div className="card"><Loading label="加载阅读文库…" /></div>
          ) : !library.length ? (
            <div className="card">
              <Empty
                title="还没有阅读文章"
                description={canGenerate ? '到「生成阅读」里选一本词书，生成一段对话或短文。' : '管理员暂未发布全站精选范文，或联系管理员开通阅读生成权限。'}
                action={canGenerate ? <button className="btn primary" onClick={() => setSubTab('generate')}><Sparkles size={15} />立即生成第一篇</button> : undefined}
              />
            </div>
          ) : (
            <div className="reading-library-grid">
              {library.map(item => (
                <article
                  key={item.id}
                  className="card library-card"
                  onClick={() => void openPassage(item.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); void openPassage(item.id); } }}
                >
                  <div className="section-row">
                    <div className="inline-wrap">
                      <LangBadge lang={item.lang} />
                      {item.source_kind === 'curated'
                        ? <span className="badge badge-curated"><Globe2 size={11} />{item.source_label || '精选真题'}</span>
                        : item.source_kind === 'custom'
                          ? <span className="badge scene-real_life"><FileText size={11} />{item.source_label || '自定义文本'}</span>
                          : <span className="badge badge-ai"><Sparkles size={11} />AI 生成</span>}
                      <span className={`badge ${item.style === 'anime_dialogue' ? 'scene-anime' : 'neutral'}`}>{styleLabels[item.style]}</span>
                      {item.length && <span className={`badge ${item.length === 'extra_long' ? 'badge-extra' : item.length === 'long' ? 'lang-en' : 'neutral'}`}>{lengthLabels[item.length]}</span>}
                    </div>
                    <span className={`badge ${item.last_score !== null ? (item.last_score === item.last_total ? 'scene-real_life' : 'lang-en') : 'neutral'}`}>
                      {item.last_score !== null ? `${item.last_score}/${item.last_total} 分` : `${item.question_count} 题未做`}
                    </span>
                  </div>

                  <h3 lang={item.lang}>{item.title}</h3>
                  {item.title_zh && <p className="muted small-copy">{item.title_zh}</p>}

                  <div className="inline-wrap library-words">
                    {(item.target_words ?? []).slice(0, 6).map(w => (
                      <span key={w.word_id} className="target-hint-pill" lang={item.lang}>{w.text}</span>
                    ))}
                    {(item.target_words?.length ?? 0) > 6 && <span className="muted small-copy">+{(item.target_words?.length ?? 0) - 6}</span>}
                  </div>

                  <div className="section-row library-foot">
                    <span className="muted small-copy">{item.deck_name || '综合词库'} · {formatDate(item.created_at)}</span>
                    <span className="text-btn small-copy">
                      {openingId === item.id ? '正在打开…' : <><BookOpenText size={13} /> 进入阅读</>}
                    </span>
                  </div>
                  {(isAdmin || item.user_id === user?.id) && <span className="sr-only">可管理</span>}
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
