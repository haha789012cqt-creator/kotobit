import { ArrowLeft, ArrowRight, Film, Search } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { decks, errorMessage } from '../lib/api';
import type { Deck, Lang, SceneTerm, Token } from '../lib/api';
import { audio } from '../lib/audio';
import { studyHash } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import { ExampleCard } from './ExampleCard';
import { Empty, ErrorNotice, Loading } from './Ui';
import './SceneShelf.css';

export function SceneShelf({ deck, onToken, onPrivateWord }: {
  deck: Deck; onToken: (token: Token, lang: Lang) => void; onPrivateWord: (id: number, position: number, exampleId: number) => void;
}) {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [chosen, setChosen] = useState<number | null>(null);
  const [jumpError, setJumpError] = useState('');
  const shelf = useRef<HTMLElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      shelf.current?.focus({preventScroll:true});
      shelf.current?.scrollIntoView({block:'start'});
    });
    return () => cancelAnimationFrame(frame);
  }, [deck.id]);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const lookup = useRef<AbortController | null>(null);
  useEffect(() => {
    const next = search.trim();
    if (next === q) return;
    const timer = window.setTimeout(() => {
      audio.stop(); lookup.current?.abort(); setQ(next); setOffset(0); setChosen(null); setJumpError('');
    }, 210);
    return () => clearTimeout(timer);
  }, [search, q]);
  useEffect(() => () => lookup.current?.abort(), []);
  const load = useCallback((signal: AbortSignal) => decks.scenes(deck.id, q, offset, signal), [deck.id, q, offset]);
  const page = useLoad(load);
  const active = page.data?.items.find(item => item.example.id === chosen);
  function choose(id: number, button: HTMLButtonElement) {
    trigger.current = button;
    audio.stop();
    setChosen(id);
    requestAnimationFrame(() => { detail.current?.focus({preventScroll:true}); detail.current?.scrollIntoView({block:'nearest'}); });
  }
  async function openPrivateWord(term: SceneTerm) {
    lookup.current?.abort();
    setJumpError('');
    const controller = new AbortController();
    lookup.current = controller;
    try {
      const target = await decks.wordPosition(deck.id, term.text, undefined, controller.signal);
      if (!controller.signal.aborted) onPrivateWord(target.word_id, target.position, term.example_id);
    } catch (error) { if (!controller.signal.aborted) setJumpError(errorMessage(error)); }
  }
  function turnPage(next: number) {
    audio.stop(); setChosen(null); setOffset(next);
    shelf.current?.focus({preventScroll:true});
    shelf.current?.scrollIntoView({block:'start'});
  }
  return <section className="card scene-shelf stack" ref={shelf} tabIndex={-1} aria-label="本作片段索引">
    <div className="section-row scene-shelf-bar">
      <h2>本作片段{page.data && <small>{page.data.total} 段</small>}</h2>
      <label className="search-input"><Search size={16} /><input aria-label="搜索本作片段" value={search} maxLength={200}
        onChange={event => setSearch(event.target.value)} placeholder="搜台词、译文或词头" /></label>
    </div>
    {page.error ? <ErrorNotice message={page.error} retry={page.retry} /> : !page.data ? <Loading /> : <>
      {active && <div className="scene-shelf-preview" ref={detail} tabIndex={-1} aria-label="所选片段">
        <ExampleCard key={active.example.id} example={active.example} initialMask="藏中文"
          onInspectToken={token => onToken(token, active.example.lang)} />
        <div className="inline-wrap"><strong>本段词条</strong>{active.words.map(term => deck.is_public
          ? <a key={term.word_id} className="btn small" lang={active.example.lang} href={studyHash(deck.id, term.text, term.example_id)}>{term.text}</a>
          : <button key={term.word_id} type="button" className="btn small" onClick={() => void openPrivateWord(term)}>{term.text}</button>)}
          <button className="text-btn" type="button" onClick={() => { audio.stop(); setChosen(null); requestAnimationFrame(() => { trigger.current?.focus({preventScroll:true}); trigger.current?.scrollIntoView({block:'nearest'}); }); }}>收起播放区</button>
        </div>
        {jumpError && <ErrorNotice message={jumpError} />}
      </div>}
      {page.data.items.length ? <div className="scene-tiles">{page.data.items.map(({example, words}) =>
        <button key={example.id} type="button" className="scene-tile" aria-pressed={chosen === example.id}
          aria-label={`打开片段：${example.sentence}`} onClick={event => choose(example.id, event.currentTarget)}>
          <span className="scene-thumb">{example.image_url ? <img src={example.image_url} alt="" loading="lazy" /> : <Film size={25} />}
            {!!example.duration_ms && <small>{Math.ceil(example.duration_ms / 1000)} 秒</small>}
          </span>
          <strong lang={example.lang}>{example.sentence}</strong>
          <span lang={example.lang}>{words.map(term => term.text).join(' · ')}</span>
        </button>)}</div> : <Empty title={q ? '没有匹配的片段' : '这本词库暂未收录本站视频'} />}
      {page.data.total > 12 && <div className="pagination">
        <button className="icon-btn" aria-label="上一页片段" disabled={offset === 0} onClick={() => turnPage(Math.max(0,offset - 12))}><ArrowLeft size={16} /></button>
        <span>第 {Math.floor(offset / 12) + 1} / {Math.ceil(page.data.total / 12)} 页</span>
        <button className="icon-btn" aria-label="下一页片段" disabled={offset + 12 >= page.data.total} onClick={() => turnPage(offset + 12)}><ArrowRight size={16} /></button>
      </div>}
    </>}
  </section>;
}
