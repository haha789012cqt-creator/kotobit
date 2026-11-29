import { BookOpen, Eye, EyeOff, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ai, errorMessage } from '../lib/api';
import type { Lang, MicroStory } from '../lib/api';
import { useApp } from '../lib/settings';
import { InteractiveSentence } from './InteractiveSentence';
import { SpeakButton } from './SpeakButton';
import { ErrorNotice, LangBadge, Loading } from './Ui';

export function useStory() {
  const { refreshUser } = useApp();
  const [result, setResult] = useState<MicroStory>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => { running.current?.abort(); }, []);
  function reset() { running.current?.abort(); running.current = null; setResult(undefined); setError(''); setBusy(false); }
  async function generate(lang: Lang, pick: (signal: AbortSignal) => Promise<number[]>) {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(true); setError(''); setResult(undefined);
    try {
      const word_ids = await pick(controller.signal);
      if (controller.signal.aborted) return;
      if (!word_ids.length) throw new Error('没有可用词汇，请选择另一个词库或语言。');
      const story = await ai.microStory({ lang, word_ids }, controller.signal);
      if (!controller.signal.aborted) { setResult(story); refreshUser(); }
    } catch (failure) { if (!controller.signal.aborted) setError(errorMessage(failure)); }
    finally { if (running.current === controller) { running.current = null; setBusy(false); } }
  }
  return { result, busy, error, generate, reset };
}

export function StoryPanel({ result, busy, error }: { result?: MicroStory; busy: boolean; error: string }) {
  const { settings } = useApp();
  const [showTranslation, setShowTranslation] = useState(false);
  const chapter = useRef<HTMLElement>(null);
  useEffect(() => { if (result) chapter.current?.scrollIntoView({ block: 'nearest' }); }, [result]);
  if (error) return <ErrorNotice message={error} />;
  if (busy) return <div className="card"><Loading label="正在用这些词写微短文…" /></div>;
  if (!result) return null;
  return <section className="card story-panel" ref={chapter}>
    <p className="eyebrow"><Sparkles size={15} /> AI 微短文</p>
    <div className="section-row"><div className="inline-wrap"><LangBadge lang={result.lang} /><h2 lang={result.lang}>{result.title}</h2></div><SpeakButton text={result.story} lang={result.lang} label="朗读全文" showLabel /></div>
    <InteractiveSentence text={result.story} lang={result.lang} showFurigana={settings.furigana} className="story-passage" />
    <button className="btn small" onClick={() => setShowTranslation(!showTranslation)}>{showTranslation ? <EyeOff size={16} /> : <Eye size={16} />}{showTranslation ? '隐藏中文' : '查看中文'}</button>
    {showTranslation && <p className="story-translation">{result.translation_zh}</p>}
    {!!result.used_words.length && <div className="inline-wrap story-words"><BookOpen size={15} />{result.used_words.map((word, index) => <span className={`badge lang-${result.lang}`} key={`${word}-${index}`}>{word}</span>)}</div>}
  </section>;
}
