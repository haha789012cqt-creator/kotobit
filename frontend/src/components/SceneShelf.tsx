import { ArrowLeft, ArrowRight, Film, Headphones, Search } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { decks, errorMessage } from '../lib/api';
import type { Deck, Lang, SceneTerm, Token } from '../lib/api';
import { audio } from '../lib/audio';
import { studyHash } from '../lib/studyLinks';
import { rememberSceneWord, sceneShelfBookmark } from '../lib/sceneShelfHistory';
import { useLoad } from '../lib/ui';
import { ExampleCard } from './ExampleCard';
import type { ExampleDisplay } from './ExampleCard';
import { Empty, ErrorNotice, Loading } from './Ui';
import './SceneShelf.css';

export function SceneShelf({ deck, owner, onToken, onPrivateWord }: {
  deck: Deck; owner?: number; onToken: (token: Token, lang: Lang) => void; onPrivateWord: (id: number, position: number, exampleId: number) => void;
}) {
  const [bookmark] = useState(() => sceneShelfBookmark(deck.id, owner));
  const [search, setSearch] = useState(bookmark?.query ?? '');
  const [q, setQ] = useState(search);
  const [offset, setOffset] = useState(bookmark?.offset ?? 0);
  const [chosen, setChosen] = useState<number | null>(bookmark?.example ?? null);
  const [display, setDisplay] = useState<ExampleDisplay>(bookmark?.display ?? { mask: '藏中文', peek: false });
  const [jumpError, setJumpError] = useState('');
  const shelf = useRef<HTMLElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (bookmark) return;
    const frame = requestAnimationFrame(() => {
      shelf.current?.focus({preventScroll:true});
      shelf.current?.scrollIntoView({block:'start'});
    });
    return () => cancelAnimationFrame(frame);
  }, [bookmark]);
  const restoreWord = useRef(bookmark?.word);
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
  useEffect(() => {
    if (!page.data) return;
    if (offset > 0 && offset >= page.data.total) {
      setOffset(Math.max(0, Math.floor((page.data.total - 1) / 12) * 12));
      setChosen(null);
      return;
    }
    if (!restoreWord.current) return;
    const target = detail.current?.querySelector<HTMLElement>(`[data-scene-word="${restoreWord.current}"]`) ?? shelf.current;
    restoreWord.current = undefined;
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: 'center' });
  }, [page.data, offset]);

  function choose(id: number) {
    lookup.current?.abort();
    audio.stop();
    if (id !== chosen) setDisplay(previous => ({ ...previous, peek: false }));
    setChosen(id);
    requestAnimationFrame(() => { detail.current?.focus({preventScroll:true}); detail.current?.scrollIntoView({block:'nearest'}); });
  }
  function rememberWord(term: SceneTerm) {
    if (chosen !== null) rememberSceneWord({ deck: deck.id, owner, query: q, offset, example: chosen, word: term.word_id, display }, !deck.is_public);
  }
  async function openPrivateWord(term: SceneTerm) {
    lookup.current?.abort();
    setJumpError('');
    const controller = new AbortController();
    lookup.current = controller;
    try {
      const target = await decks.wordPosition(deck.id, term.text, undefined, controller.signal);
      if (!controller.signal.aborted) {
        rememberWord(term);
        onPrivateWord(target.word_id, target.position, term.example_id);
      }
    } catch (error) { if (!controller.signal.aborted) setJumpError(errorMessage(error)); }
  }
  function turnPage(next: number) {
    lookup.current?.abort(); audio.stop(); setChosen(null); setOffset(next); setJumpError('');
    shelf.current?.focus({preventScroll:true});
    shelf.current?.scrollIntoView({block:'start'});
  }
  return <section className="card scene-shelf stack" ref={shelf} tabIndex={-1} aria-label="本作片段索引">
    <div className="section-row scene-shelf-bar">
      <h2>本作片段{page.data && <small>{page.data.total} 段</small>}</h2>
      <button type="button" className={display.mask === '盲听' ? 'btn primary small' : 'btn small'} aria-pressed={display.mask === '盲听'}
        onClick={() => setDisplay({ mask: display.mask === '盲听' ? '藏中文' : '盲听', peek: false })}>
        <Headphones size={15} />盲听选片
      </button>
      <label className="search-input"><Search size={16} /><input aria-label="搜索本作片段" value={search} maxLength={200}
        onChange={event => setSearch(event.target.value)} placeholder="搜台词、译文或词头" /></label>
    </div>
    {page.error ? <ErrorNotice message={page.error} retry={page.retry} /> : !page.data ? <Loading /> : <>
      {active && <div className="scene-shelf-preview" ref={detail} tabIndex={-1} aria-label="所选片段">
        <ExampleCard key={active.example.id} example={active.example} display={display} onDisplayChange={setDisplay}
          onInspectToken={token => onToken(token, active.example.lang)} />
        <div className="inline-wrap">{(display.mask !== '盲听' || display.peek) && <><strong>本段词条</strong>{active.words.map(term => deck.is_public
          ? <a key={term.word_id} data-scene-word={term.word_id} className="btn small" lang={active.example.lang}
              href={studyHash(deck.id, term.text, term.example_id)} onClick={() => rememberWord(term)}>{term.text}</a>
          : <button key={term.word_id} data-scene-word={term.word_id} type="button" className="btn small" onClick={() => void openPrivateWord(term)}>{term.text}</button>)}</>}
          <button className="text-btn" type="button" onClick={() => {
            const trigger = shelf.current?.querySelector<HTMLButtonElement>('.scene-tile[aria-pressed=true]');
            lookup.current?.abort(); audio.stop(); setChosen(null);
            trigger?.focus({preventScroll:true}); trigger?.scrollIntoView({block:'nearest'});
          }}>收起播放区</button>
        </div>
        {jumpError && <ErrorNotice message={jumpError} />}
      </div>}
      {page.data.items.length ? <div className="scene-tiles">{page.data.items.map(({example, words}, index) => {
        const hidden = display.mask === '盲听' && !(chosen === example.id && display.peek);
        const number = offset + index + 1;
        return <button key={example.id} type="button" className="scene-tile" aria-pressed={chosen === example.id}
          aria-label={hidden ? `打开片段 ${number}` : `打开片段：${example.sentence}`} onClick={() => choose(example.id)}>
          <span className="scene-thumb">{hidden ? <Headphones size={25} /> : example.image_url ? <img src={example.image_url} alt="" loading="lazy" /> : <Film size={25} />}
            {!!example.duration_ms && <small>{Math.ceil(example.duration_ms / 1000)} 秒</small>}
          </span>
          {hidden ? <strong>片段 {number}</strong> : <><strong lang={example.lang}>{example.sentence}</strong>
            <span lang={example.lang}>{words.map(term => term.text).join(' · ')}</span></>}
        </button>;
      })}</div> : <Empty title={q ? '没有匹配的片段' : '这本词库暂未收录本站视频'} />}
      {page.data.total > 12 && <div className="pagination">
        <button className="icon-btn" aria-label="上一页片段" disabled={offset === 0} onClick={() => turnPage(Math.max(0,offset - 12))}><ArrowLeft size={16} /></button>
        <span>第 {Math.floor(offset / 12) + 1} / {Math.ceil(page.data.total / 12)} 页</span>
        <button className="icon-btn" aria-label="下一页片段" disabled={offset + 12 >= page.data.total} onClick={() => turnPage(offset + 12)}><ArrowRight size={16} /></button>
      </div>}
    </>}
  </section>;
}
