import { ArrowDown, ArrowLeft, ArrowRight, Bookmark, BookmarkCheck, BookOpen, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Headphones, Link2, Plus, RotateCcw, Search, Sparkles, Zap } from 'lucide-react';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, decks as deckApi, errorMessage, review, searchExamples, words } from '../lib/api';
import type { Category, Deck, Example, Lang, SourceType, Token, Word, WordInput, WordSummary } from '../lib/api';
import { audio } from '../lib/audio';
import { animeVideoDecks, reviewExample, videoExamplesFirst } from '../lib/sceneMedia';
import { useApp } from '../lib/settings';
import { decksForLang, findExactWord, groupDecksByCategory, registerLabel, sceneLabels, useLoad } from '../lib/ui';
import { ExampleCard } from '../components/ExampleCard';
import { HistoryButton } from '../components/WordHistory';
import { DeckPractice } from '../components/DeckPractice';
import { DictionaryCredit } from '../components/DictionaryCredit';
import { MnemonicCard } from '../components/MnemonicCard';
import { EpisodeStudy } from '../components/EpisodeStudy';
import { OfficialDeckVideos } from '../components/OfficialDeckVideos';
import { SpeakButton } from '../components/SpeakButton';
import { StoryPanel, useStory } from '../components/StoryPanel';
import { Empty, ErrorNotice, LangBadge, Loading, Modal } from '../components/Ui';
import { parseStudyLink, studyHash } from '../lib/studyLinks';
import { StudyShareButton } from '../components/StudyShareButton';
import { SceneShelf } from '../components/SceneShelf';
import { forgetSceneWord, sceneShelfBookmark } from '../lib/sceneShelfHistory';
import { VocabBanner } from '../components/VocabBanner';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel } from '../rooms/Pixel';
import { VoiceCard } from '../components/VoiceCard';
import { PrivateSeries, PrivateExcerpt, SeriesLink, usePrivateEdition, activeEdition } from '../components/PrivateSeries';
import { recordingsFor, type Recording, type RecordingScope } from '../lib/recordings';
import { WordLookupDrawer } from '../components/WordLookupDrawer';
import './card-navigation.css';

const LocalVideoStudy = lazy(() => import('../components/LocalVideoStudy'));
const pageSize = 24;
const sceneFilters = [['', '全部场景'], ['real_life', '现实'], ['drama', '影视'], ['anime', '动漫'], ['text', '文本']] as const;
const languageFilters = [['', '全部'], ['en', '英语'], ['ja', '日语']] as const;

type TurnAudio = 'off' | 'word' | 'example';
interface DeckBookmark { offset: number; wordId?: number }
interface VocabStateCache {
  lang: Lang | '';
  category: Category | '';
  deck: string;
  positions: Record<string, DeckBookmark>;
}

const positionKey = (deckId: string, lang: Lang | '') => deckId || `all:${lang || 'all'}`;
const cacheStorageKey = (userId?: number) => `kotobit:vocab_bookmark:u${userId ?? 'anon'}`;

function readVocabCache(userId?: number): VocabStateCache {
  try {
    const raw = window.localStorage.getItem(cacheStorageKey(userId));
    if (!raw) return { lang: '', category: '', deck: '', positions: {} };
    const parsed = JSON.parse(raw) as Partial<VocabStateCache>;
    const lang: Lang | '' = parsed.lang === 'en' || parsed.lang === 'ja' ? parsed.lang : '';
    const category: Category | '' = parsed.category && ['basic', 'real_life', 'anime', 'drama', 'custom'].includes(parsed.category) ? parsed.category : '';
    const deck = typeof parsed.deck === 'string' ? parsed.deck : '';
    const positions: Record<string, DeckBookmark> = {};
    if (parsed.positions && typeof parsed.positions === 'object') {
      for (const [k, v] of Object.entries(parsed.positions)) {
        if (v && typeof v === 'object' && typeof v.offset === 'number' && v.offset >= 0) {
          positions[k] = {
            offset: Math.floor(v.offset / pageSize) * pageSize,
            wordId: typeof v.wordId === 'number' && v.wordId > 0 ? v.wordId : undefined,
          };
        }
      }
    }
    return { lang, category, deck, positions };
  } catch {
    return { lang: '', category: '', deck: '', positions: {} };
  }
}

function writeVocabCache(userId: number | undefined, cache: VocabStateCache) {
  try {
    window.localStorage.setItem(cacheStorageKey(userId), JSON.stringify(cache));
  } catch { /* ignore storage quota errors */ }
}

function AddWord({ decks, defaultDeck, lang, onClose, onSaved }: { decks: Deck[]; defaultDeck: string; lang: Lang; onClose: () => void; onSaved: (word: Word) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [selectedDeck, setSelectedDeck] = useState(defaultDeck);
  const deckLang = decks.find(deck => deck.id === selectedDeck)?.lang;
  const [wordLang, setWordLang] = useState<Lang>(lang);
  const actualLang = deckLang === 'en' || deckLang === 'ja' ? deckLang : wordLang;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const get = (name: string) => String(form.get(name) ?? '').trim();
    if (!get('text') || !get('meaning_zh')) { setError('请填写词汇和中文释义。'); return; }
    setBusy(true); setError('');
    try {
      const existing = await findExactWord(actualLang, get('text'));
      if (existing?.deck_ids.includes(selectedDeck)) throw new Error('此词已在所选词库中，无需重复添加。');
      const input: WordInput = existing ?? { lang: actualLang, text: get('text'), meaning_zh: get('meaning_zh'), reading: get('reading'), pitch_or_pos: get('pitch_or_pos'), register_tag: get('register_tag'), notes: get('notes') };
      const { lang, text, meaning_zh, reading, pitch_or_pos, register_tag, notes, meaning_en, tags } = input;
      onSaved(await words.create({ lang, text, meaning_zh, reading, pitch_or_pos, register_tag, notes, meaning_en, tags, deck_id: selectedDeck }));
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }
  return <Modal title="添加生词" onClose={onClose} busy={busy}>
    <form className="form-stack" onSubmit={submit}><div className="form-row">
      <label>词库<select value={selectedDeck} onChange={event => setSelectedDeck(event.target.value)}>{decks.filter(d => d.is_public === false).map(deck => <option key={deck.id} value={deck.id}>{deck.name}</option>)}{!decks.some(d => d.is_public === false) && <option value={defaultDeck}>我的生词本</option>}</select></label>
      <label>语言<select value={actualLang} disabled={deckLang === 'en' || deckLang === 'ja'} onChange={event => setWordLang(event.target.value as Lang)}><option value="en">英语</option><option value="ja">日语</option></select></label>
    </div><label>词汇或短语<input name="text" placeholder="输入词汇或短语" required maxLength={200} /></label>
      <label>中文释义<input name="meaning_zh" placeholder="这个词是什么意思？" required maxLength={5000} /></label>
      <div className="form-row"><label>假名 / IPA<input name="reading" placeholder="选填" /></label><label>音调 / 词性<input name="pitch_or_pos" placeholder="选填" /></label></div>
      <label>语域<input name="register_tag" placeholder="如：日常、商务、礼貌" /></label><label>笔记<textarea name="notes" rows={2} placeholder="选填" /></label>
      {error && <ErrorNotice message={error} />}<div className="form-actions"><button className="btn" type="button" disabled={busy} onClick={onClose}>取消</button><button className="btn primary" disabled={busy}>{busy ? '正在保存…' : '保存词汇'}</button></div>
    </form>
  </Modal>;
}

function AddExample({ word, onAdded, close }: { word: Word; onAdded: (example: Example) => void; close: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const sentence = String(form.get('sentence')).trim();
    const translation_zh = String(form.get('translation')).trim();
    if (!sentence || !translation_zh) { setError('请填写原句和中文译文。'); return; }
    if (word.examples.some(item => item.sentence === sentence)) { setError('此词已收录相同的例句。'); return; }
    setBusy(true); setError('');
    try { onAdded(await words.addExample(word.id, { sentence, translation_zh, source_type: form.get('scene') as SourceType, source_title: String(form.get('source')).trim() })); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }
  return <form className="card form-stack form-card" onSubmit={submit}>
    <label>原句<textarea name="sentence" rows={2} required maxLength={5000} /></label><label>中文译文<textarea name="translation" rows={2} required maxLength={5000} /></label>
    <div className="form-row"><label>场景<select name="scene" defaultValue="real_life">{Object.entries(sceneLabels).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label><label>来源<input name="source" placeholder="选填" /></label></div>
    {error && <ErrorNotice message={error} />}<div className="form-actions"><button type="button" className="btn" onClick={close} disabled={busy}>取消</button><button className="btn primary" disabled={busy}>{busy ? '正在保存…' : '保存例句'}</button></div>
  </form>;
}

function WordStage({
  word, shareDeck, activeDeckId, activeOwner, preferredExample, clips, privateClipPlayer,
  onSelectWordId,
  onUpdate,
  onInspectToken,
}: {
  word: Word;
  shareDeck?: string;
  activeDeckId?: string;
  activeOwner?: number;
  preferredExample?: number;
  clips?: Recording[];
  privateClipPlayer?: React.ReactNode;
  onSelectWordId: (id: number) => void;
  onUpdate: (word: Word) => void;
  onInspectToken: (token: Token) => void;
}) {
  const { settings, user, hasPerm } = useApp();
  const canWrite = hasPerm('vocab.write');
  const canReview = hasPerm('review.use');
  const personalDeckId = user?.personal_deck_id ?? '';
  const [extra, setExtra] = useState<Example[]>([]);
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState(() => Boolean(personalDeckId && word.deck_ids.includes(personalDeckId)));
  const [mastered, setMastered] = useState(() => word.review_state.state === 2 && word.review_state.stability >= 21);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const acting = useRef(false);
  const [related, setRelated] = useState<WordSummary[]>([]);

  useEffect(() => {
    setSaved(Boolean(personalDeckId && word.deck_ids.includes(personalDeckId)));
    setMastered(word.review_state.state === 2 && word.review_state.stability >= 21);
  }, [word, personalDeckId]);

  useEffect(() => {
    const controller = new AbortController();
    words.related(word.id, 10, controller.signal).then(
      items => { if (!controller.signal.aborted) setRelated(items); },
      () => { if (!controller.signal.aborted) setRelated([]); },
    );
    return () => controller.abort();
  }, [word.id]);

  async function toggleSave() {
    if (acting.current) return;
    acting.current = true;
    setActionBusy(true); setActionError('');
    try {
      const res = saved ? await words.unsave(word.id, user?.id) : await words.save(word.id, user?.id);
      setSaved(res.saved);
      const otherDecks = word.deck_ids.filter(id => id !== personalDeckId);
      onUpdate({ ...word, deck_ids: res.saved ? [...otherDecks, personalDeckId] : otherDecks });
    } catch (failure) { setActionError(`收藏状态尚未确认。${errorMessage(failure)}`); }
    finally { acting.current = false; setActionBusy(false); }
  }

  async function toggleMaster() {
    if (acting.current || !canReview) return;
    acting.current = true;
    setActionBusy(true); setActionError('');
    try {
      const next = mastered ? await review.unmaster(word.id, user?.id) : await review.master(word.id, user?.id);
      setMastered(next.state === 2 && next.stability >= 21);
      onUpdate({ ...word, review_state: next });
    } catch (failure) { setActionError(`熟识状态尚未确认。${errorMessage(failure)}`); }
    finally { acting.current = false; setActionBusy(false); }
  }

  const items = videoExamplesFirst([...word.examples.filter(example => !extra.some(item => item.id === example.id)), ...extra], activeDeckId, preferredExample, activeOwner);
  const examFirst = !!activeDeckId && items[0]?.source_meta?.exam_deck === activeDeckId;
  const extras = <>
    <MnemonicCard word={word} />
    {!!related.length && (
      <section className="card related-card">
        <div className="section-row">
          <div className="inline-wrap"><Link2 size={15} /><strong>{word.lang === 'ja' ? '同汉字关联词' : '同词族联想词'}</strong></div>
          <span className="muted small-copy">点关联词查看释义</span>
        </div>
        <div className="related-grid">
          {related.map(item => (
            <button key={item.id} type="button" className="related-pill" onClick={() => onSelectWordId(item.id)}>
              <strong lang={item.lang}>{item.text}</strong>
              {item.reading && <small className="muted" lang={item.lang}>{item.reading}</small>}
              <span>{item.meaning_zh.slice(0, 18)}</span>
            </button>
          ))}
        </div>
      </section>
    )}
  </>;
  return <>
    <section className={`headword-card word-${word.lang}`}>
      <div className="section-row">
        <div className="inline-wrap"><LangBadge lang={word.lang} full /><span className="micro-label">HEADWORD</span></div>
        <div className="inline-wrap">
          <HistoryButton word={word}/>
          {shareDeck && word.is_public && <StudyShareButton deck={shareDeck} word={word.text} />}
          <button type="button" className={`btn small ${saved ? 'primary' : ''}`} disabled={actionBusy} onClick={() => void toggleSave()}>
            {saved ? <><BookmarkCheck size={14} />已在生词本</> : <><Bookmark size={14} />收入生词本</>}
          </button>
          {canReview && (
            <button type="button" className={`btn small ${mastered ? 'btn-mastered' : ''}`} disabled={actionBusy} onClick={() => void toggleMaster()}>
              {mastered ? <><RotateCcw size={14} />已熟识</> : <><Zap size={14} />斩词标熟</>}
            </button>
          )}
        </div>
      </div>
      {actionError && <ErrorNotice message={actionError} />}
      <div className="headword-line"><h2 lang={word.lang}><button onClick={() => void audio.playText(word.text, word.lang, { reading: word.reading, rate: settings.rate, voice: settings.voices[word.lang] || undefined })} title="朗读词汇">{word.text}</button></h2><SpeakButton text={word.text} lang={word.lang} reading={word.reading} filled /></div>
      <div className="inline-wrap word-meta">{word.reading && <span lang={word.lang} className="reading">{word.reading}</span>}{word.pitch_or_pos && <span className="badge neutral">{word.pitch_or_pos}</span>}{word.register_tag && <span className="badge neutral">{registerLabel(word.register_tag)}</span>}</div>
      <p className="word-meaning">{word.meaning_zh}</p>
      {word.dictionary_credit && <DictionaryCredit credit={word.dictionary_credit} />}
      {word.notes && <p className="word-notes">{word.notes}</p>}
    </section>
    {privateClipPlayer}
    {!!clips?.length && <VoiceCard word={word.text} clips={clips} />}
    {!examFirst && extras}
    <div className="section-row examples-heading"><div className="inline-wrap"><BookOpen size={18} /><h2>语境例句</h2><span className="badge neutral">{items.length}</span></div>{canWrite && <button className="btn small" onClick={() => setAdding(!adding)} aria-expanded={adding}><Plus size={16} />添加例句</button>}</div>
    {adding && <AddExample word={word} close={() => setAdding(false)} onAdded={example => { setExtra(items => [...items, example]); setAdding(false); }} />}
    <div className="stack">{items.map(example => <ExampleCard key={example.id} example={example} onInspectToken={onInspectToken}
      publicWord={shareDeck && word.is_public ? { deck: shareDeck, word: word.text } : undefined} />)}
      {!items.length && !adding && <div className="card"><Empty title="还没有语境例句" description="添加一个自然的句子，让这个词更好记。" /></div>}
    </div>
    {examFirst && extras}
  </>;
}

export default function VocabView({ hash = '' }: { hash?: string }) {
  const link = useMemo(() => parseStudyLink(hash), [hash]);
  const [linkResult, setLinkResult] = useState<{ hash: string; error?: string } | null>(null);
  const focusLinkedWord = useRef<number | null>(null);
  const app = useApp();
  const userId = app.user?.id;
  const deckList = useMemo(() => app.decks ?? [], [app.decks]);
  const initialCacheRef = useRef<VocabStateCache | null>(null);
  if (!initialCacheRef.current) initialCacheRef.current = readVocabCache(userId);
  const initialCache = initialCacheRef.current;
  const initialPos = initialCache.positions[positionKey(initialCache.deck, initialCache.lang)];

  const [deck, setDeck] = useState(initialCache.deck);
  const [lang, setLang] = useState<Lang | ''>(initialCache.lang);
  const [category, setCategory] = useState<Category | ''>(initialCache.category);
  const [scene, setScene] = useState<SourceType | ''>('');
  const [recordingScope, setRecordingScope] = useState<RecordingScope>();
  const [showLocalVideo, setShowLocalVideo] = useState(false);
  const [privateShelf, setPrivateShelf] = useState(() => sceneShelfBookmark(initialCache.deck, userId) ? initialCache.deck : '');
  const [privateClip, setPrivateClip] = useState<{ deck: string; word: number; example: number } | null>(null);
  const localVideoTrigger = useRef<HTMLButtonElement>(null);
  const [mode, setMode] = useState<'words' | 'examples'>('words');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(initialPos?.offset ?? 0);
  const [selected, setSelected] = useState<number | 'last' | undefined>(initialPos?.wordId);
  const shelfKey = `kotobit:shelf:v1:u${userId}`;
  const [compact, setCompact] = useState(() => {
    try { return localStorage.getItem(shelfKey) === 'folded'; } catch { return false; }
  });
  const turning = useRef(false);
  const [turnAudio, setTurnAudio] = useState<TurnAudio>('off');
  function toggleShelf() {
    try { localStorage.setItem(shelfKey, compact ? 'open' : 'folded'); } catch { /* Keep this view available. */ }
    setCompact(!compact);
  }
  const [pinned, setPinned] = useState<Word>();
  const [mobileDetail, setMobileDetail] = useState(false);
  const [adding, setAdding] = useState(false);
  const [openError, setOpenError] = useState('');
  const [opening, setOpening] = useState(false);
  const [storyLang, setStoryLang] = useState<Lang>('en');
  const [lookupToken, setLookupToken] = useState<{ lang: Lang; token: Token } | null>(null);
  const story = useStory();
  const detailRef = useRef<HTMLElement>(null);
  const listRef = useRef<HTMLElement>(null);
  const positionsRef = useRef<Record<string, DeckBookmark>>({ ...initialCache.positions });
  const [openVideoDeck, setOpenVideoDeck] = useState<string | null>(null);
  const pendingScrollIdRef = useRef<number | undefined>(initialPos?.wordId);
  const selectedDeck = deckList.find(item => item.id === deck);
  const edition = usePrivateEdition(selectedDeck);
  const focusSeason = !!(link && 'deck' in link && link.deck === deck && link.view === 'season');
  const examBook = selectedDeck?.is_public && typeof selectedDeck.meta?.exam === 'string' ? selectedDeck : undefined;
  const shelfLabel = examBook ? '插画' : '推荐';
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const tabs = tabsRef.current;
    const active = tabs?.querySelector<HTMLButtonElement>('button[aria-pressed=true]');
    if (!tabs || !active) return;
    const delta = active.getBoundingClientRect().left - tabs.getBoundingClientRect().left;
    if (delta < 0 || delta + active.offsetWidth > tabs.clientWidth) {
      tabs.scrollLeft += delta - (tabs.clientWidth - active.offsetWidth) / 2;
    }
  }, [deck, mode, selectedDeck]);
  const byWork = useMemo(() => new Map(deckList.map(book => [book.id, recordingsFor(book)])), [deckList]);
  const voices = useMemo(() => byWork.get(deck) ?? new Map<string, Recording[]>(), [byWork, deck]);
  function clipsFor(word: Word) {
    if (!word.is_public || word.lang !== 'ja') return;
    if (voices.size) return voices.get(word.text);
    // The same public word can be reached through a JLPT book or the reader's saved list.
    return word.deck_ids.flatMap(id => byWork.get(id)?.get(word.text) ?? []);
  }
  const biliCount = useMemo(() => [...voices.values()].filter(clips => clips.some(c => c.bvid)).length, [voices]);
  const seasonWords = activeEdition(selectedDeck)?.words ?? 0;
  const scope = mode === 'words' && (recordingScope === 'season' ? seasonWords : voices.size) ? recordingScope : undefined;
  const hasShelf = !!selectedDeck && (selectedDeck.meta?.has_local_video === true ||
    selectedDeck.id === 'en-scene-clips' || selectedDeck.id === 'ja-scene-clips');
  const showShelf = mode === 'words' && hasShelf && (selectedDeck?.is_public
    ? link && 'deck' in link && link.deck === deck && link.view === 'scenes' : privateShelf === deck);
  useEffect(() => {
    if (!selectedDeck || selectedDeck.is_public) return;
    function restorePrivateShelf() { setPrivateShelf(sceneShelfBookmark(deck, userId) ? deck : ''); }
    window.addEventListener('popstate', restorePrivateShelf);
    return () => window.removeEventListener('popstate', restorePrivateShelf);
  }, [selectedDeck, deck, userId]);
  const deckLang = selectedDeck?.lang;
  const activeStoryLang = lang || (deckLang === 'en' || deckLang === 'ja' ? deckLang : storyLang);
  useEffect(() => { const timer = window.setTimeout(() => setQuery(search.trim()), 220); return () => window.clearTimeout(timer); }, [search]);

  useEffect(() => {
    if (!link) {
      setLinkResult(null);
      return;
    }
    if (linkResult?.hash === hash || !app.decks) return;
    const target = 'deck' in link ? app.decks.find(item => item.id === link.deck && item.is_public) : undefined;
    if (!target || 'invalid' in link) {
      setLinkResult({ hash, error: '学习链接无效，或这本词库未公开。' });
      return;
    }
    const controller = new AbortController();
    const term = link.word;
    const linkView = link.view;
    const nextLang = target.lang === 'mixed' ? '' : target.lang;
    async function open(targetDeck: Deck) {
      try {
        const located = term ? await deckApi.wordPosition(targetDeck.id, term, nextLang || undefined, controller.signal, true) : undefined;
        if (controller.signal.aborted || window.location.hash !== hash) return;
        const bookmark = positionsRef.current[positionKey(targetDeck.id, nextLang)];
        setMode('words');
        const scoped = linkView === 'season' && activeEdition(targetDeck)?.words ? 'season'
          : (linkView === 'bili' || linkView === 'voices') && recordingsFor(targetDeck).size ? linkView : undefined;
        setRecordingScope(scoped);
        setDeck(targetDeck.id);
        setCategory(targetDeck.category);
        setLang(nextLang);
        setScene(''); setSearch(''); setQuery(''); setPinned(undefined); setOpenError('');
        setOffset(scoped ? 0 : located ? Math.floor(located.position / pageSize) * pageSize : bookmark?.offset ?? 0);
        setSelected(scoped ? undefined : located?.word_id ?? bookmark?.wordId);
        pendingScrollIdRef.current = undefined;
        focusLinkedWord.current = located?.word_id ?? null;
        setMobileDetail(Boolean(scoped || located || targetDeck.meta?.has_local_video));
        setOpenVideoDeck(!located && linkView !== 'season' && targetDeck.category === 'anime' ? targetDeck.id : null);
        setLinkResult({ hash });
      } catch (error) {
        if (!controller.signal.aborted && window.location.hash === hash) {
          setLinkResult({ hash, error: error instanceof ApiError && error.status === 404
            ? '学习链接中的词条已失效，或词条未公开。' : `学习链接暂时无法打开。${errorMessage(error)}` });
        }
      }
    }
    void open(target);
    return () => controller.abort();
  }, [link, hash, linkResult?.hash, app.decks]);

  // If saved deck no longer exists once decks load, clear deck gracefully
  useEffect(() => {
    if (!deck || !deckList.length) return;
    if (!deckList.some(d => d.id === deck)) {
      setDeck('');
      const fallback = positionsRef.current[positionKey('', lang)];
      setOffset(fallback?.offset ?? 0);
      setSelected(fallback?.wordId);
    }
  }, [deck, deckList, lang]);

  const loadWords = useCallback((signal: AbortSignal) => mode === 'words' && !showShelf
    ? words.list({ deck_id: deck || undefined, recordings: scope, lang: lang || undefined, q: query || undefined, source_type: scene || undefined, limit: pageSize, offset }, signal)
    : Promise.resolve(null), [deck, lang, mode, offset, query, scene, showShelf, scope]);
  const loadExamples = useCallback((signal: AbortSignal) => mode === 'examples' && query
    ? searchExamples({ q: query, lang: lang || undefined, source_type: scene || undefined, limit: pageSize + 1, offset }, signal)
    : Promise.resolve([]), [lang, mode, offset, query, scene]);
  const catalog = useLoad(loadWords);
  const matches = useLoad(loadExamples);
  const entries = catalog.data?.items ?? [];
  const current = pinned ?? (selected === 'last' ? entries.at(-1) : entries.find(word => word.id === selected)) ?? entries[0];
  const ordinal = current && !pinned ? entries.indexOf(current) : -1;
  const position = offset + ordinal;
  const total = catalog.data?.total ?? 0;
  const canTurn = ordinal >= 0 && mode === 'words' && !showShelf && search.trim() === query;

  const readCard = useCallback((word: Word, choice: TurnAudio) => {
    if (choice === 'off' || document.hidden) return;
    const options = { rate: app.settings.rate, voice: app.settings.voices[word.lang] || undefined };
    const preferred = link && 'deck' in link && link.word === word.text && link.deck === deck ? link.example : undefined;
    const example = choice === 'example' ? word.examples.find(e => e.id === preferred) ?? reviewExample(word.examples, selectedDeck) : undefined;
    if (example?.audio_url) void audio.playUrl(example.audio_url, options);
    else if (example) void audio.playText(example.sentence, word.lang, options);
    else void audio.playText(word.text, word.lang, { ...options, reading: word.reading });
  }, [app.settings.rate, app.settings.voices, link, deck, selectedDeck]);

  function turnCard(delta: -1 | 1) {
    const next = position + delta;
    if (!canTurn || next < 0 || next >= total || turning.current) return;
    audio.stop();
    browseManually();
    setOpenVideoDeck(null);
    setLookupToken(null);
    setPrivateClip(null);
    turning.current = true;
    if (entries[ordinal + delta]) {
      setSelected(entries[ordinal + delta].id);
    } else {
      setSelected(delta === -1 ? 'last' : undefined);
      setOffset(Math.floor(next / pageSize) * pageSize);
    }
  }
  useEffect(() => {
    if (!turning.current) return;
    if (catalog.error || (catalog.data && !current)) { turning.current = false; return; }
    // Leaving a shared word fires hashchange, which stops the old audio in App.
    if (!current || !catalog.data || hash !== window.location.hash) return;
    turning.current = false;
    readCard(current, turnAudio);
    if (selected === 'last') setSelected(current.id);
    const detail = detailRef.current;
    if (!detail) return;
    detail.focus({preventScroll:true});
    if (detail.getBoundingClientRect().top < 59 || detail.getBoundingClientRect().top > window.innerHeight / 2) {
      detail.scrollIntoView({block:'start'});
    }
    const list = listRef.current?.querySelector<HTMLElement>('.word-rows');
    const row = list?.querySelector<HTMLElement>('.word-row.selected');
    if (list && row && (row.offsetTop < list.scrollTop || row.offsetTop+row.offsetHeight > list.scrollTop+list.clientHeight)) {
      list.scrollTop = row.offsetTop - list.clientHeight/2;
    }
  }, [catalog.data, catalog.error, current, selected, hash, turnAudio, readCard]);

  const touch = useRef<{ id: number; x: number; y: number; word: number } | undefined>(undefined);
  function beginSwipe(event: React.TouchEvent) {
    touch.current = undefined;
    const target = event.target;
    if (!canTurn || !current || event.touches.length !== 1 || !(target instanceof Element)) return;
    if (!target.closest('.headword-card') || target.closest('button, a, dialog, input, select, textarea')) return;
    const point = event.touches[0];
    // Leave the edges to browser history gestures.
    if (point.clientX < 32 || point.clientX > innerWidth - 32) return;
    touch.current = { id: point.identifier, x: point.clientX, y: point.clientY, word: current.id };
  }
  function endSwipe(event: React.TouchEvent) {
    const start = touch.current;
    touch.current = undefined;
    const point = event.changedTouches[0];
    if (!start || !point || start.id !== point.identifier || start.word !== current?.id ||
        event.touches.length || window.getSelection()?.toString()) return;
    const dx = point.clientX - start.x;
    if (Math.abs(dx) >= 65 && Math.abs(dx) > 1.8 * Math.abs(point.clientY - start.y)) {
      turnCard(dx < 0 ? 1 : -1);
    }
  }

  function onCardKey(e: React.KeyboardEvent) {
    if (e.altKey || e.metaKey || e.ctrlKey || e.shiftKey || e.nativeEvent.isComposing || !canTurn) return;
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    if (e.target instanceof Element && e.target.closest('dialog,video,audio,input,textarea,select,[contenteditable=true]')) return;
    if (document.querySelector('dialog[open]')) return;
    e.preventDefault();
    turnCard(e.key === 'ArrowLeft' ? -1 : 1);
  }
  const rangeCount = mode === 'words' ? entries.length : Math.min(matches.data?.length ?? 0, pageSize);
  const hasNext = mode === 'words' ? offset + rangeCount < (catalog.data?.total ?? 0) : (matches.data?.length ?? 0) > pageSize;

  // Guard against stale offset past end of deck
  useEffect(() => {
    if (mode !== 'words' || !catalog.data) return;
    if (offset > 0 && entries.length === 0 && catalog.data.total > 0) {
      setOffset(Math.floor((catalog.data.total - 1) / pageSize) * pageSize);
    }
  }, [mode, catalog.data, entries.length, offset]);

  // Persist current deck / language / category and per-deck bookmark position
  useEffect(() => {
    if (!catalog.data || (link && (linkResult?.hash !== hash || linkResult.error))
      || mode !== 'words' || query || scene || scope || pinned) return;
    const key = positionKey(deck, lang);
    const activeWordId = current?.id ?? (typeof selected === 'number' ? selected : undefined);
    positionsRef.current = {
      ...positionsRef.current,
      [key]: { offset, wordId: activeWordId },
    };
    writeVocabCache(userId, { lang, category, deck, positions: positionsRef.current });
  }, [userId, mode, query, scene, pinned, deck, lang, category, offset, selected, current?.id, entries, catalog.data, hash, link, linkResult, scope]);

  // Smoothly scroll restored bookmark row into view once entries load
  useEffect(() => {
    const targetId = pendingScrollIdRef.current;
    if (!targetId || !entries.some(w => w.id === targetId)) return;
    pendingScrollIdRef.current = undefined;
    requestAnimationFrame(() => {
      listRef.current?.querySelector<HTMLButtonElement>('.word-row.selected')?.scrollIntoView({ block: 'nearest' });
    });
  }, [entries]);

  useEffect(() => {
    if (!current || focusLinkedWord.current !== current.id) return;
    focusLinkedWord.current = null;
    detailRef.current?.focus({ preventScroll: true });
    detailRef.current?.scrollIntoView({ block: 'start' });
  }, [current?.id, linkResult?.hash]);

  // A work selected from the banner opens its player after the catalog rows have arrived.
  useEffect(() => {
    if (!openVideoDeck || selectedDeck?.id !== openVideoDeck) return;
    const local = selectedDeck.meta?.has_local_video === true;
    if (local && !catalog.data && !catalog.error) return;
    const video = detailRef.current?.querySelector('video');
    if (local && !video && !entries.some(item => item.id === selected)) {
      const filmed = entries.find(item => item.examples.some(example => example.video_url));
      if (filmed && filmed.id !== current?.id) {
        setSelected(filmed.id);
        return;
      }
    }
    if (voices.size && !catalog.data && !catalog.error) return;
    const panel = document.getElementById('listening-tools');
    const target = (local && video) || panel || document.getElementById('official-deck-videos') || detailRef.current;
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: panel ? 'start' : 'center' });
    setOpenVideoDeck(null);
  }, [openVideoDeck, selectedDeck, selected, current?.id, entries, catalog.data, catalog.error, voices]);

  function browseManually() {
    if (window.location.hash.startsWith('#vocab?')) window.location.hash = '#vocab';
  }

  function clearDetail() { turning.current = false; browseManually(); setOpenVideoDeck(null); setSelected(undefined); setPinned(undefined); setMobileDetail(false); setOpenError(''); }
  function resetFilters() { setOffset(0); clearDetail(); }
  function restoreDeckBookmark(nextDeck: string, nextLang: Lang | '') {
    turning.current = false;
    browseManually();
    setOpenVideoDeck(null);
    const saved = positionsRef.current[positionKey(nextDeck, nextLang)];
    setPinned(undefined);
    setMobileDetail(false);
    setOpenError('');
    setOffset(saved?.offset ?? 0);
    setSelected(saved?.wordId);
    pendingScrollIdRef.current = saved?.wordId;
  }
  function showDetail() {
    setMobileDetail(true);
    requestAnimationFrame(() => { if (window.matchMedia('(max-width: 760px)').matches) { detailRef.current?.focus({ preventScroll: true }); detailRef.current?.scrollIntoView({ block: 'start' }); } });
  }
  function showList() {
    audio.stop();
    turning.current = false;
    setMobileDetail(false);
    requestAnimationFrame(() => {
      const row = listRef.current?.querySelector<HTMLButtonElement>('.word-row.selected');
      const target = row ?? listRef.current;
      target?.focus({ preventScroll: true });
      target?.scrollIntoView({ block: 'nearest' });
    });
  }
  async function openMatch(id: number) {
    browseManually();
    setRecordingScope(undefined);
    setOpening(true); setOpenError('');
    try { const word = await words.get(id); setMode('words'); setDeck(''); setSearch(''); setQuery(''); setOffset(0); setPinned(word); setSelected(id); showDetail(); }
    catch (failure) { setOpenError(errorMessage(failure)); }
    finally { setOpening(false); }
  }

  const pages = (offset > 0 || hasNext) && <div className="pagination"><button className="icon-btn" aria-label="上一页" disabled={!offset} onClick={() => { setOffset(value => Math.max(0, value - pageSize)); clearDetail(); }}><ArrowLeft size={16} /></button><span>第 {Math.floor(offset / pageSize) + 1} 页</span><button className="icon-btn" aria-label="下一页" disabled={!hasNext} onClick={() => { setOffset(value => value + pageSize); clearDetail(); }}><ArrowRight size={16} /></button></div>;

  const canWrite = app.hasPerm('vocab.write');
  const canStory = app.hasPerm('ai.story');
  const personalDeckId = app.user?.personal_deck_id ?? '';
  const langDecks = decksForLang(deckList, lang);
  const deckGroups = groupDecksByCategory(langDecks);
  const visibleDecks = category ? langDecks.filter(d => d.category === category) : langDecks;

  function changeRecordings(next?: RecordingScope) {
    audio.stop();
    setScene('');
    setRecordingScope(next);
    resetFilters();
    setMobileDetail(Boolean(next));
  }

  function openSceneDeck(item: Deck) {
    if (byWork.get(item.id)?.size) {
      const target = studyHash(item.id) + (activeEdition(item) ? '&view=season' : '&view=bili');
      if (window.location.hash !== target) window.location.hash = target;
      else setOpenVideoDeck(item.id);
      return;
    }
    setRecordingScope(undefined);
    setPrivateShelf('');
    const nextLang = item.lang === 'mixed' ? '' : item.lang;
    setMode('words');
    setSearch('');
    setQuery('');
    setScene('');
    setLang(nextLang);
    setCategory(item.category);
    setDeck(item.id);
    restoreDeckBookmark(item.id, nextLang);
    if (item.category === 'anime') {
      pendingScrollIdRef.current = undefined;
      if (item.meta.has_local_video === true) setMobileDetail(true);
      setOpenVideoDeck(item.id);
    }
    story.reset();
  }

  function selectLang(nextLang: Lang | '') {
    setRecordingScope(undefined);
    setLang(nextLang);
    const allowed = decksForLang(deckList, nextLang);
    if (category && !allowed.some(d => d.category === category)) setCategory('');
    const nextDeck = deck && allowed.some(d => d.id === deck) ? deck : '';
    setDeck(nextDeck);
    if (!query && !scene) restoreDeckBookmark(nextDeck, nextLang);
    else resetFilters();
    story.reset();
  }

  function selectCategory(nextCat: Category | '') {
    setRecordingScope(undefined);
    setCategory(nextCat);
    const nextDeck = deck && nextCat && langDecks.find(d => d.id === deck)?.category !== nextCat ? '' : deck;
    setDeck(nextDeck);
    if (!query && !scene) restoreDeckBookmark(nextDeck, lang);
    else resetFilters();
    story.reset();
  }

  function selectDeck(nextDeck: string) {
    setRecordingScope(undefined);
    setDeck(nextDeck);
    if (!query && !scene) restoreDeckBookmark(nextDeck, lang);
    else resetFilters();
    story.reset();
  }

  function selectCueWord(wordId: number, position: number) {
    setRecordingScope(undefined);
    browseManually();
    setSearch('');
    setQuery('');
    setScene('');
    setPinned(undefined);
    setOpenError('');
    setOpenVideoDeck(null);
    setSelected(wordId);
    setOffset(Math.floor(position / pageSize) * pageSize);
    setMobileDetail(true);
  }

  const previews = !showShelf && mode === 'words' && selectedDeck && <OfficialDeckVideos key={`trailers:${selectedDeck.id}`} deck={selectedDeck}
    word={current?.text} lang={lang || undefined} onPick={selectCueWord} />;
  const currentClips = current && clipsFor(current);
  const editionClips = current?.is_public && edition.byWord.get(current.text);
  return <div className="view-stack">
    {!activeEdition(selectedDeck) && <SeriesLink decks={deckList}/>}
    <div className="vocab-shelf" data-folded={compact}>
      {!compact && (examBook ? (
        <RoomHeading room="vocab" title={examBook.name.split(' · ')[0]}
          description={`${examBook.word_count} 词 · ${examBook.description.split('。')[0]}。`} />
      ) : <VocabBanner decks={deckList} activeId={mode === 'words' ? deck : ''} lang={lang}
        total={catalog.data?.total} onOpen={openSceneDeck} />)}
      {compact && <h1>{selectedDeck?.name || '词汇训练'}</h1>}
      <button type="button" className="btn small shelf-trigger" aria-expanded={!compact} onClick={toggleShelf}>
        {compact ? <>展开{shelfLabel}<ChevronDown size={14}/></> : <>收起{shelfLabel}<ChevronUp size={14}/></>}
      </button>
    </div>
    {link && linkResult?.hash === hash && linkResult.error && <ErrorNotice message={linkResult.error} retry={() => setLinkResult(null)} />}
    {app.decksError && <ErrorNotice message={app.decksError} retry={app.refreshCatalog} />}
    <section className="card filter-card" aria-label="词汇筛选">
      <div className="filter-hierarchy-top">
        <div className="inline-wrap filter-tier-group">
          <span className="filter-tier-label">语言</span>
          <div className="segments" aria-label="词汇语言">
            {languageFilters.map(([id, label]) => (
              <button key={id} aria-pressed={lang === id} onClick={() => selectLang(id)}>{label}</button>
            ))}
          </div>
          {deckGroups.length > 1 && (
            <>
              <span className="filter-tier-label">分类</span>
              <div className="segments" aria-label="词库分类">
                <button aria-pressed={category === ''} onClick={() => selectCategory('')}>全部主题</button>
                {deckGroups.map(g => (
                  <button key={g.category} aria-pressed={category === g.category} onClick={() => selectCategory(g.category)}>
                    {g.label}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
        <div className="inline-wrap">
          {app.hasPerm('vocab.read') && <button ref={localVideoTrigger} type="button" className="btn small" aria-expanded={showLocalVideo}
            aria-controls="local-video-study" onClick={() => { audio.stop(); setLookupToken(null); setShowLocalVideo(open => !open); }}>本地视频学词</button>}
          {hasShelf && selectedDeck && mode === 'words' && <button type="button" className="btn small" aria-pressed={!!showShelf}
            onClick={() => {
              audio.stop();
              if (selectedDeck.is_public) window.location.hash = studyHash(selectedDeck.id) + (showShelf ? '' : '&view=scenes');
              else {
                if (showShelf) forgetSceneWord();
                setPrivateShelf(showShelf ? '' : selectedDeck.id);
              }
            }}>{showShelf ? '返回词表' : '浏览视频片段'}</button>}
          {selectedDeck && selectedDeck.word_count > 0 && app.hasPerm('review.use') &&
            <DeckPractice key={selectedDeck.id} deck={selectedDeck} />}
          {selectedDeck && app.hasPerm('review.use') && animeVideoDecks([selectedDeck]).length > 0
            && <a className="btn small" href={`#review?mode=video&deck=${encodeURIComponent(selectedDeck.id)}`}>看片选义</a>}
          {selectedDeck?.is_public && <StudyShareButton deck={selectedDeck.id} />}
          {canWrite && <button className="btn primary" onClick={() => setAdding(true)}><Plus size={16} />添加生词</button>}
        </div>
      </div>
      <div className="filter-top">
        <div className="deck-tabs" ref={tabsRef} aria-label="该语言下的词库">
          {[{ id: '', name: lang === 'en' ? '全部英语词库' : lang === 'ja' ? '全部日语词库' : '全部词库', word_count: undefined as number | undefined }, ...visibleDecks].map(item => (
            <button key={item.id} aria-pressed={deck === item.id && mode === 'words'} disabled={mode === 'examples'} onClick={() => selectDeck(item.id)}>
              <span>{item.name}</span>
              {typeof item.word_count === 'number' && <small className="deck-count">{item.word_count}</small>}
            </button>
          ))}
        </div>
      </div>
      {!showShelf && <div className="filter-bottom">
        <div className="inline-wrap filter-options">
          <label className="sr-only" htmlFor="scene-filter">场景筛选</label>
          <select className="field" id="scene-filter" value={scene} onChange={event => { setRecordingScope(undefined); setScene(event.target.value as SourceType | ''); resetFilters(); }}>
            {sceneFilters.map(([id, label]) => <option value={id} key={id}>{label}</option>)}
          </select>
        </div>
        <div className="search-group"><label className="search-input"><Search size={17} /><input aria-label={mode === 'words' ? '搜索词汇' : '搜索例句全文'} placeholder={mode === 'words' ? '搜索词汇、读音或释义' : '输入想找的词或句子'} value={search} maxLength={200} onChange={event => { setSearch(event.target.value); resetFilters(); }} /></label>
        <button className="btn search-mode" aria-pressed={mode === 'examples'} onClick={() => { setRecordingScope(undefined); setMode(mode === 'words' ? 'examples' : 'words'); resetFilters(); }}>{mode === 'examples' ? '例句全文 ✓' : '例句全文'}</button></div>
      </div>}
    </section>
    {showLocalVideo && app.hasPerm('vocab.read') && <Suspense fallback={<Loading label="正在打开本地学习…" />}>
      <LocalVideoStudy initialLang={lang || 'ja'} onClose={() => { setShowLocalVideo(false); setLookupToken(null); localVideoTrigger.current?.focus(); }}
        onInspect={(language, token) => setLookupToken({ lang: language, token })} onDismissLookup={() => setLookupToken(null)} />
    </Suspense>}
    {!showShelf && mode === 'words' && selectedDeck?.is_public && selectedDeck.meta?.has_episode_library === true &&
      <EpisodeStudy key={`episodes:${selectedDeck.id}`} deckId={selectedDeck.id} />}
    {edition.error && <ErrorNotice message="本期放映目录暂时不可用，换片后请刷新页面。" retry={edition.retry} />}
    {edition.data && !showShelf && mode === 'words' && <PrivateSeries key={edition.data.revision}
      edition={edition.data} focus={focusSeason}/>}
    {(voices.size > 0 || seasonWords > 0) && mode === 'words' && selectedDeck ? <>
      <section id="listening-tools" className="card listen-tools" tabIndex={-1} aria-label="原声词表">
        <strong><Pixel name="ticket" size={26} />{selectedDeck.name.match(/《[^》]+》/)?.[0] ?? selectedDeck.name}</strong>
        <div className="segments" role="group" aria-label="片源筛选">
          <button aria-pressed={!scope} onClick={() => changeRecordings()}>全部 {selectedDeck.word_count}</button>
          {!!seasonWords && <button aria-pressed={scope === 'season'} onClick={() => changeRecordings('season')}>正片 {seasonWords}</button>}
          {!!voices.size && <button aria-pressed={scope === 'voices'} onClick={() => changeRecordings('voices')}>有原声 {voices.size}</button>}
          {!!biliCount && <button aria-pressed={scope === 'bili'} onClick={() => changeRecordings('bili')}>B 站 {biliCount}</button>}
        </div>
      </section>
      <details className="voice-archive" key={deck} onToggle={event => { if (!event.currentTarget.open && event.currentTarget.querySelector('iframe')) audio.stop(); }}>
        <summary><ChevronDown size={14}/>更多官方预告与画面词</summary>
        {previews}
      </details>
    </> : previews}
    {showShelf && selectedDeck ? <SceneShelf key={selectedDeck.id} deck={selectedDeck} owner={userId}
      onToken={(token, sourceLang) => setLookupToken({token, lang: sourceLang})}
      onPrivateWord={(id, pos, example) => { setPrivateShelf(''); setPrivateClip({deck, word:id, example}); selectCueWord(id, pos); }} /> : mode === 'examples' ? <section className="stack">
      <div className="section-row"><h2>例句搜索</h2><span className="muted small-copy">跨词库搜索句子、翻译和来源</span></div>
      {openError && <ErrorNotice message={openError} />}
      {!query ? <div className="card"><Empty title="搜索完整例句" description="输入一个单词、短语或场景名称。" /></div> : matches.error ? <ErrorNotice message={matches.error} retry={matches.retry} /> : !matches.data ? <div className="card"><Loading /></div> : !matches.data.length ? <div className="card"><Empty title="找不到匹配的例句" description="试试更短的关键词，或清除场景筛选。" /></div> : matches.data.slice(0, pageSize).map(example => <div className="stack match-card" key={example.id}><ExampleCard example={example} /><button className="text-btn" disabled={opening} onClick={() => void openMatch(example.word_id)}>查看所属词条 <ChevronRight size={16} /></button></div>)}{pages}
    </section> : <>
      <div className={`vocab-grid ${mobileDetail ? 'mobile-detail' : ''}`} onKeyDown={onCardKey}>
        <aside className="card word-list" aria-label="词汇列表" ref={listRef} tabIndex={-1}>
          <div className="word-list-heading">
            <div className="inline-wrap"><BookOpen size={17} /><h2>词汇列表</h2></div>
            <div className="inline-wrap">
              {offset > 0 && (
                <button type="button" className="text-btn small-copy" onClick={resetFilters}>回第 1 页</button>
              )}
              <span>{catalog.data ? `${catalog.data.total} 个词` : '—'}</span>
            </div>
          </div>
          {catalog.error ? <ErrorNotice message={catalog.error} retry={catalog.retry} /> : !catalog.data ? <Loading /> : !entries.length ? <Empty title="没有匹配的词汇" description="试试切换筛选条件，或添加一个生词。" /> : <div className="word-rows">{entries.map(word => {
            const st = word.review_state;
            const firstClip = clipsFor(word)?.[0];
            const mastery = st.state === 2 && st.stability >= 21 ? 'mastered' : st.state > 0 ? 'learning' : 'new';
            const masteryTitle = mastery === 'mastered' ? '已掌握' : mastery === 'learning' ? '学习中' : '新词';
            return <button type="button" className={`word-row ${word.id === current?.id ? 'selected' : ''}`} key={word.id} aria-pressed={word.id === current?.id} onClick={() => { browseManually(); setPinned(undefined); setSelected(word.id); showDetail(); }}>
              <span className={`mastery-dot mastery-${mastery}`} title={masteryTitle} />
              <div><div className="inline-wrap"><LangBadge lang={word.lang} /><strong lang={word.lang}>{word.text}</strong>
                {edition.byWord.has(word.text) && <small className="badge voice-badge">正片</small>}
                {firstClip && (firstClip.bvid
                  ? <small className="badge voice-badge bv">B 站</small> : <small className="badge voice-badge">原声</small>)}</div><span>{word.meaning_zh}</span></div><ChevronRight size={16} /></button>;
          })}</div>}
          {pages}
        </aside>
        <div className="vocab-work-area stack">
        <section className="detail-stage" aria-label="词汇详情" ref={detailRef} tabIndex={-1}
          onTouchStart={beginSwipe} onTouchEnd={endSwipe} onTouchCancel={() => { touch.current = undefined; }}>
          <div className="word-nav" role="group" aria-label="词卡导航">
            <button className="btn small mobile-back" aria-label="返回词汇列表" onClick={showList}><ArrowLeft size={16}/><span>词表</span></button>
            {canTurn && <>
              <span className="word-nav-index" aria-live="polite">{position+1} / {total}</span>
              <select className="turn-audio" aria-label="翻词朗读" value={turnAudio}
                title="翻词时自动朗读。没有例句时读单词。" onChange={event => {
                  const choice = event.target.value as TurnAudio;
                  audio.stop();
                  setTurnAudio(choice);
                  if (current) readCard(current, choice);
                }}>
                <option value="off">不朗读</option>
                <option value="word">读单词</option>
                <option value="example">听例句</option>
              </select>
              <button className="btn small" aria-label="上一个词" title="上一个词（←）" disabled={position<=0} onClick={()=>turnCard(-1)}>
                <ChevronLeft size={17}/><span>上一词</span>
              </button>
              <button className="btn small" aria-label="下一个词" title="下一个词（→）" disabled={position+1>=total} onClick={()=>turnCard(1)}>
                <span>下一词</span><ChevronRight size={17}/>
              </button>
            </>}
          </div>
          {current ? (
            <WordStage
              key={`${deck}-${current.id}-${scope ?? ''}`}
              clips={currentClips}
              privateClipPlayer={editionClips && <PrivateExcerpt word={current.text} points={editionClips}/>}
              word={current} activeDeckId={deck} activeOwner={selectedDeck?.is_public === false ? userId : undefined}
              preferredExample={link && 'deck' in link && link.deck === deck && link.word === current.text ? link.example :
                privateClip?.deck === deck && privateClip.word === current.id ? privateClip.example : undefined}
              shareDeck={selectedDeck ? (selectedDeck.is_public && current.deck_ids.includes(selectedDeck.id) ? selectedDeck.id : undefined)
                : deckList.find(item => item.is_public && current.deck_ids.includes(item.id))?.id}
              onUpdate={updated => {
                setPinned(previous => previous?.id === updated.id ? updated : previous);
                catalog.refresh();
                app.refreshCatalog();
              }}
              onSelectWordId={id => void openMatch(id)}
              onInspectToken={token => setLookupToken({ lang: current.lang, token })}
            />
          ) : catalog.error ? <ErrorNotice message={catalog.error} retry={catalog.retry}/> :
            !catalog.data ? <Loading label="正在翻页…"/> : <div className="card"><Empty title="选择一个词开始练习" description="点读发音，再听听它在不同场景中的用法。" /></div>}
        </section>
        {canStory && <section className="stack" aria-label="阅读微短文">
          <div className="story-callout"><div className="callout-icon"><Sparkles size={19} /></div><div><strong>把词汇串成一段故事</strong><p>从当前词库抽取最多 8 个同语言词汇，生成可点读的短文。</p></div></div>
          <div className="inline-wrap story-controls">
            {!lang && (!deckLang || deckLang === 'mixed') && <select className="field" aria-label="微短文语言" value={storyLang} onChange={event => { story.reset(); setStoryLang(event.target.value as Lang); }}><option value="en">英语</option><option value="ja">日语</option></select>}
            <button className="btn" disabled={story.busy || app.health?.llm_configured === false} onClick={() => void story.generate(activeStoryLang, async signal => (await words.list({ deck_id: deck || undefined, lang: activeStoryLang, limit: 8 }, signal)).items.map(word => word.id))}><Sparkles size={16} />用当前词库生成阅读微短文</button>
            {app.health?.llm_configured === false && <span className="muted small-copy">AI 服务尚未配置</span>}
          </div><StoryPanel key={`${deck}/${activeStoryLang}`} {...story} />
        </section>}
        </div>
      </div>
      <div className="view-footnote"><Headphones size={15} /> 点击例句中的词即可朗读。<ArrowDown size={13} /> 从「全显」逐步过渡到「盲听」。</div>
    </>}
    {adding && <AddWord decks={deckList} defaultDeck={deckList.some(d => d.id === deck && d.is_public === false) ? deck : personalDeckId} lang={lang || (deckLang === 'ja' ? 'ja' : 'en')} onClose={() => setAdding(false)} onSaved={word => {
      setRecordingScope(undefined); setAdding(false); setMode('words'); setLang(word.lang); setScene(''); setDeck(word.deck_ids.includes(deck) ? deck : ''); setSearch(''); setQuery(''); setOffset(0); setPinned(word); setSelected(word.id); app.refreshCatalog(); catalog.retry(); showDetail();
    }} />}
    {lookupToken && <WordLookupDrawer lang={lookupToken.lang} token={lookupToken.token} onClose={() => setLookupToken(null)} />}
  </div>;
}
