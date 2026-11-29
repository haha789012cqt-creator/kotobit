import { CalendarDays, CheckCircle2, Clock3, Eye, Flame, Headphones, Keyboard, Layers3, RotateCcw, Sparkles } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Lang, Rating, ReviewCard } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { registerLabel, useLoad } from '../lib/ui';
import { ExampleCard } from '../components/ExampleCard';
import { SpeakButton } from '../components/SpeakButton';
import { StoryPanel, useStory } from '../components/StoryPanel';
import { Empty, ErrorNotice, LangBadge, Loading, ViewHeading } from '../components/Ui';

const ratings = [{ id: 1, name: '忘记' }, { id: 2, name: '困难' }, { id: 3, name: '记住' }, { id: 4, name: '简单' }] as const;
const metrics = [{ key: 'today_reviewed', name: '今日复习', icon: CalendarDays }, { key: 'due_count', name: '待复习', icon: Clock3 }, { key: 'mastered_count', name: '已掌握', icon: CheckCircle2 }, { key: 'streak', name: '连续天数', icon: Flame }] as const;

export default function ReviewView() {
  const app = useApp();
  const [deck, setDeck] = useState('');
  const [lang, setLang] = useState<Lang | ''>('');
  const [sessionId, setSessionId] = useState(0);
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [hint, setHint] = useState(false);
  const [blind, setBlind] = useState(false);
  const [autoPlay, setAutoPlay] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [storyLang, setStoryLang] = useState<Lang>();
  const guard = useRef(false);
  const queue = useLoad(useCallback((signal: AbortSignal) => review.queue({ deck_id: deck || undefined, lang: lang || undefined, limit: 20 }, signal), [deck, lang]));
  const stats = useLoad(review.stats);
  const story = useStory();
  const cards = queue.data ?? [];
  const card: ReviewCard | undefined = cards[index];
  const complete = !!queue.data?.length && index >= queue.data.length;
  const enCount = cards.filter(item => item.lang === 'en').length;
  const jaCount = cards.length - enCount;
  const useStoryLang = lang || storyLang || (enCount >= jaCount ? 'en' : 'ja');
  const playback = useRef(app.settings);
  useEffect(() => { playback.current = app.settings; }, [app.settings]);
  const text = card?.text;
  const cardLang = card?.lang;
  useEffect(() => {
    if (autoPlay && text && cardLang) void audio.playText(text, cardLang, { rate: playback.current.rate, voice: playback.current.voices[cardLang] || undefined });
  }, [autoPlay, text, cardLang, sessionId]);

  function resetSession() {
    audio.stop(); setIndex(0); setRevealed(false); setHint(false); setBlind(false); setError(''); setStoryLang(undefined); story.reset(); setSessionId(value => value + 1);
  }
  function reveal() { setRevealed(true); setBlind(false); }
  async function rate(rating: Rating) {
    if (!card || !revealed || guard.current) return;
    guard.current = true; setBusy(true); setError('');
    try {
      await review.submit({ word_id: card.id, rating });
      audio.stop(); setIndex(value => value + 1); setRevealed(false); setHint(false); setBlind(false); stats.refresh(); app.refreshCatalog();
    } catch (failure) { setError(errorMessage(failure)); }
    finally { guard.current = false; setBusy(false); }
  }
  useEffect(() => {
    function keyboard(event: KeyboardEvent) {
      const target = event.target;
      if (event.repeat || event.altKey || event.metaKey || event.ctrlKey || !(target instanceof HTMLElement) || target.closest('input, select, textarea, [contenteditable], dialog') || !card) return;
      if (event.code === 'Space' && !revealed && !target.closest('button, a')) { event.preventDefault(); reveal(); }
      if (revealed && /^[1-4]$/.test(event.key)) { event.preventDefault(); void rate(Number(event.key) as Rating); }
    }
    window.addEventListener('keydown', keyboard);
    return () => window.removeEventListener('keydown', keyboard);
  });
  return <div className="view-stack">
    <ViewHeading marker="02 / SPACED PRACTICE" title="间隔复习" description="在恰当的时间重温，把短期记忆变成长期记忆。" />
    {stats.error && <ErrorNotice message={stats.error} retry={stats.retry} />}
    <div className="stats-strip">{metrics.map(({ key, name, icon: Icon }) => <div className="card stat" key={key}><div className="stat-icon"><Icon size={18} /></div><div><p>{name}</p><strong>{stats.data?.[key] ?? '—'}</strong></div></div>)}</div>
    <div className="card review-filters"><div className="inline-wrap"><Layers3 size={18} /><label className="sr-only" htmlFor="review-deck">复习词库</label><select className="field" id="review-deck" value={deck} disabled={busy} onChange={event => { resetSession(); setDeck(event.target.value); }}><option value="">全部词库</option>{app.decks?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
      <label className="sr-only" htmlFor="review-language">复习语言</label><select className="field" id="review-language" value={lang} disabled={busy} onChange={event => { resetSession(); setLang(event.target.value as Lang | ''); }}><option value="">全部语言</option><option value="en">英语</option><option value="ja">日语</option></select></div>
      <label className="switch-label"><input type="checkbox" checked={autoPlay} onChange={event => setAutoPlay(event.target.checked)} /><span className="switch-track" />自动朗读</label></div>
    {app.decksError && <ErrorNotice message={app.decksError} retry={app.refreshCatalog} />}
    {queue.error ? <ErrorNotice message={queue.error} retry={queue.retry} /> : !queue.data ? <div className="card"><Loading label="正在准备复习卡片…" /></div> : complete ? <>
      <div className="card celebration"><div className="celebrate-icon"><Sparkles size={28} /></div><p className="eyebrow">SESSION COMPLETE</p><h2>这一轮复习完成！</h2><p>你刚刚复习了 {cards.length} 个词。读一段短文，试试在语境里认出它们。</p><div className="inline-wrap">
        {app.hasPerm('ai.story') && !!enCount && !!jaCount && <select className="field" value={useStoryLang} aria-label="微短文语言" onChange={event => { story.reset(); setStoryLang(event.target.value as Lang); }}><option value="en">英语</option><option value="ja">日语</option></select>}
        {app.hasPerm('ai.story') && <button className="btn primary" disabled={story.busy || app.health?.llm_configured === false} onClick={() => void story.generate(useStoryLang, async () => cards.filter(item => item.lang === useStoryLang).slice(0, 8).map(item => item.id))}><Sparkles size={16} />用刚复习的词生成微短文阅读</button>}
        <button className="btn" onClick={() => { resetSession(); queue.retry(); }}><RotateCcw size={16} />再来一轮</button></div>{app.health?.llm_configured === false && <p className="small-copy">AI 服务尚未配置，暂不能生成微短文。</p>}</div><StoryPanel key={useStoryLang} {...story} />
    </> : !card ? <div className="card"><Empty title="没有待复习的词" description="换个词库或语言试试，或者等下一批卡片到期。" action={<button className="btn" onClick={queue.retry}>刷新队列</button>} /></div> : <div className="review-stage stack" key={`${sessionId}-${card.id}`}>
      <div className="review-progress"><span>本轮进度 <b>{index + 1} / {cards.length}</b></span><progress value={index} max={cards.length} aria-label="本轮复习进度" /></div>
      <article className={`headword-card review-card word-${card.lang}`}><div className="inline-wrap"><LangBadge lang={card.lang} full /><span className="micro-label">{revealed ? 'ANSWER' : 'RECALL'}</span></div>
        <div className="headword-line"><h2 lang={card.lang}>{blind && !revealed ? <span className="muted">••••••</span> : <button onClick={() => void audio.playText(card.text, card.lang, { rate: app.settings.rate, voice: app.settings.voices[card.lang] || undefined })} title="朗读词汇">{card.text}</button>}</h2><SpeakButton text={card.text} lang={card.lang} filled /></div>
        {revealed ? <><div className="inline-wrap word-meta">{card.reading && <span lang={card.lang}>{card.reading}</span>}{card.pitch_or_pos && <span className="badge neutral">{card.pitch_or_pos}</span>}{card.register_tag && <span className="badge neutral">{registerLabel(card.register_tag)}</span>}</div><p className="word-meaning">{card.meaning_zh}</p></> : <>
          <p className="muted">{hint ? card.reading || card.pitch_or_pos || '试试先听发音，再回想词义。' : '先回想这个词的意思，再翻看答案。'}</p>
          <div className="inline-wrap review-actions"><button className="btn primary" onClick={reveal}><Eye size={17} />显示答案 <kbd>Space</kbd></button><button className="btn" aria-pressed={hint} onClick={() => { setBlind(false); setHint(!hint); }}>提示</button><button className="btn" aria-pressed={blind} onClick={() => { setBlind(!blind); setHint(false); if (!blind) void audio.playText(card.text, card.lang, { rate: app.settings.rate, voice: app.settings.voices[card.lang] || undefined }); }}><Headphones size={16} />盲听</button></div>
        </>}
      </article>
      {revealed && <><div className="rating-grid" aria-label="记忆评分">{ratings.map(({ id, name }) => <button className={`rating rate-${id}`} key={id} disabled={busy} onClick={() => void rate(id)}><span><kbd>{id}</kbd>{name}</span><small>{card.interval_previews[id]}</small></button>)}</div>
        <p className="view-footnote"><Keyboard size={16} /> 用 1–4 评分，间隔以当前卡片的预测为准。</p>{error && <ErrorNotice message={error} />}
        {!!card.examples.length && <div className="stack"><div className="section-row"><h2>语境例句</h2></div>{card.examples.map(example => <ExampleCard example={example} key={example.id} />)}</div>}
      </>}
    </div>}
  </div>;
}
