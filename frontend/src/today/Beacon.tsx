import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Compass,
  Lightbulb,
  MoonStar,
  RotateCcw,
  Star,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, errorMessage, request } from '../lib/api';
import type { Lang, Word } from '../lib/api';
import { audio } from '../lib/audio';
import { reviewExample } from '../lib/sceneMedia';
import { useLoad } from '../lib/ui';
import { SpeakButton } from '../components/SpeakButton';
import { DictionaryCredit } from '../components/DictionaryCredit';
import { ErrorNotice, Loading } from '../components/Ui';
import { cue, enableSound } from '../arcade/sound';
import './beacon.css';

interface Prompt {
  id: number;
  lang: Lang;
  meaning_zh: string;
  last_day: string;
  revision: number;
  hint: string | null;
  result: 'known' | 'missed' | 'helped' | null;
  fixed: boolean;
  answer: Word | null;
}
interface Board {
  day: string;
  warmup: boolean;
  items: Prompt[];
  week: { day: string; known: number; total: number }[];
}
type Action = 'answer' | 'hint' | 'skip';
const lit = (item: Prompt) => item.fixed || item.result === 'known';
const label = (item: Prompt) =>
  item.fixed ? '已补练' : item.result === 'known' ? '独立答对' : item.result === 'helped' ? '提示后答对' : '待补练';
const endpoint = '/review/beacon';

function Weekly({ board }: { board: Board }) {
  const total = board.week.reduce((n, w) => n + w.total, 0);
  const correct = board.week.reduce((n, w) => n + w.known, 0);
  return (
    <aside className="beacon-week">
      <h2>
        <MoonStar size={20} /> 近七天回想
      </h2>
      <strong>{total ? `${correct} / ${total}` : '等待第一次挑战'}</strong>
      <p>{total ? '不看提示，第一次就写对的词' : '隔天再试，看看你还能想起多少。'}</p>
      <ol>
        {board.week.map((day, i) => (
          <li key={day.day} title={day.day + ' · 独立答对 ' + day.known + ' / ' + day.total}>
            <span>{day.total ? day.known + '/' + day.total : '–'}</span>
            <div>
              <i style={{ height: day.total ? (day.known / day.total) * 100 + '%' : '0%' }} />
            </div>
            <small>{i === 6 ? '今天' : day.day.slice(5).replace('-', '/')}</small>
          </li>
        ))}
      </ol>
      <div className="beacon-rule">
        <h3>怎样点亮灯塔？</h3>
        <p>每天最多 5 题，优先回想昨天的词。自己写对点亮一颗星，看过提示或答错的词可以补练。</p>
        <p>补练保留首次成绩。灯塔不会改变原来的复习时间。</p>
      </div>
    </aside>
  );
}

function Report({ board, retry }: { board: Board; retry: () => void }) {
  const known = board.items.filter((c) => c.result === 'known').length;
  const left = board.items.filter((c) => !lit(c)).length;
  const fixed = board.items.some((c) => c.fixed);
  return (
    <section className="beacon-report">
      <div className="section-row">
        <div>
          <h2>{left ? '今天的战报' : fixed ? '补练完成，灯塔亮了！' : '全部点亮！'}</h2>
          <p>{board.warmup ? '当日热身不计入隔天成绩' : '首次独立答对'}</p>
        </div>
        <strong className="beacon-score">
          {known} / {board.items.length}
        </strong>
      </div>
      {board.items.map(
        (item) =>
          item.answer && (
            <div className="signal-word" key={item.id}>
              <SpeakButton text={item.answer.text} lang={item.lang} reading={item.answer.reading} />
              <div>
                <strong lang={item.lang}>{item.answer.text}</strong>
                <p>{item.meaning_zh}</p>
                {item.answer.dictionary_credit && <DictionaryCredit credit={item.answer.dictionary_credit} />}
              </div>
              <small data-lit={lit(item)}>{label(item)}</small>
            </div>
          ),
      )}
      {left ? (
        <button className="trip-start" onClick={retry}>
          <RotateCcw size={17} />
          补练 {left} 词
        </button>
      ) : (
        <a href="#today" className="trip-start">
          继续今日学习
          <ArrowRight size={18} />
        </a>
      )}
    </section>
  );
}

function Signal({ initial, owner, reload }: { initial: Board; owner: number; reload: () => void }) {
  const [board, setBoard] = useState(initial);
  const [sound, setSound] = useState(true);
  const [queue, setQueue] = useState(() => initial.items.filter((c) => !c.result).map((c) => c.id));
  const [draft, setDraft] = useState('');
  const [feedback, setFeedback] = useState<'first' | 'retry' | null>(null);
  const [failure, setFailure] = useState<{ message: string; conflict: boolean }>();
  const [busy, setBusy] = useState(false);
  const pending = useRef('');
  const locked = useRef(false);
  const mounted = useRef(true);
  const field = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLElement>(null);
  const current = board.items.find((c) => c.id === queue[0]);
  const word = current?.answer;
  const example = word && reviewExample(word.examples);
  const repairing = !!current?.result && !feedback;
  const litCount = board.items.filter(lit).length;
  const complete = !!board.items.length && litCount === board.items.length;
  const elapsed = current ? (Date.parse(board.day) - Date.parse(current.last_day)) / 86400000 : 0;

  useEffect(() => {
    window.scrollTo(0, 0);
    mounted.current = true;
    return () => {
      mounted.current = false;
      audio.stop();
    };
  }, []);

  async function save(body: string) {
    if (locked.current || !current) return;
    locked.current = true;
    setBusy(true);
    setFailure(undefined);
    pending.current = body;
    try {
      const next = await request<Board>(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body,
        signal: AbortSignal.timeout(18000),
      });
      if (!mounted.current) return;
      const updated = next.items.find((c) => c.id === current.id);
      if (!updated) {
        reload();
        return;
      }
      pending.current = '';
      setBoard(next);
      if (updated.result) {
        setFeedback(repairing ? 'retry' : 'first');
        if (sound)
          cue(
            lit(updated)
              ? next.items.every(lit)
                ? 'reward'
                : 'correct'
              : updated.result === 'helped'
                ? 'open'
                : 'wrong',
          );
      }
    } catch (e) {
      if (mounted.current)
        setFailure({
          message: errorMessage(e),
          conflict: e instanceof ApiError && [401, 403, 409, 422].includes(e.status),
        });
    } finally {
      locked.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  function send(action: Action) {
    if (!current || locked.current || failure || feedback) return;
    audio.stop();
    if (sound) enableSound();
    if (repairing && action === 'skip') {
      setFeedback('retry');
      return;
    }
    const request_id = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-');
    void save(
      JSON.stringify({
        request_id,
        expected_user_id: owner,
        day: board.day,
        word_id: current.id,
        revision: current.revision,
        action,
        answer: action === 'answer' ? draft : '',
      }),
    );
  }
  function advance(ids: number[]) {
    audio.stop();
    setFeedback(null);
    setDraft('');
    setQueue(ids);
    if (ids.length) requestAnimationFrame(() => field.current?.focus({ preventScroll: true }));
    if (panel.current && panel.current.getBoundingClientRect().top < 0) window.scrollTo(0, 0);
  }
  const disabled = busy || !!failure;
  return (
    <section className="trip beacon" aria-label="记忆灯塔" ref={panel}>
      <div className="section-row">
        <a className="trip-link" href="#today">
          <ArrowLeft size={17} />
          返回今日学习
        </a>
        <button className="trip-link" onClick={() => setSound(!sound)} aria-pressed={sound} aria-label="挑战音效">
          {sound ? <Volume2 size={17} /> : <VolumeX size={17} />}音效{sound ? '开' : '关'}
        </button>
      </div>
      <div className="beacon-layout">
        <div className="beacon-game">
          <div className="beacon-sky" data-glow={litCount > 0} data-complete={complete}>
            <i className="beacon-light" aria-hidden="true" />
            <div>
              <small>
                <Compass size={16} /> {board.warmup ? '当日热身' : '隔天挑战'} ·{' '}
                {board.day.slice(5).replace('-', ' / ')}
              </small>
              <h1>记忆灯塔</h1>
              {board.items.length > 0 && (
                <div className="signal-stars" aria-label={`点亮 ${litCount} / ${board.items.length} 颗星`}>
                  {board.items.map((c) => (
                    <Star key={c.id} data-lit={lit(c)} fill={lit(c) ? 'currentColor' : 'none'} />
                  ))}
                </div>
              )}
            </div>
          </div>
          {!board.items.length ? (
            <div className="beacon-empty">
              <h2>从第一张词卡出发</h2>
              <p>先给一个词评分，就能回来热身。隔天再来挑战自己的记忆。</p>
              <a href="#today" className="trip-start">
                去学单词 <ArrowRight size={17} />
              </a>
            </div>
          ) : !current ? (
            <Report board={board} retry={() => advance(board.items.filter((c) => !lit(c)).map((c) => c.id))} />
          ) : (
            <div className="beacon-round">
              <div className="section-row">
                <span>
                  {current.lang === 'ja' ? '日语' : '英语'} ·{' '}
                  {elapsed === 0 ? '今天练过' : elapsed === 1 ? '昨天练过' : `${elapsed} 天前练过`}
                </span>
                <span>
                  {repairing
                    ? '补练中'
                    : feedback
                      ? '本题结果'
                      : `第 ${board.items.length - queue.length + 1} / ${board.items.length} 题`}
                </span>
              </div>
              <h2>{current.meaning_zh}</h2>
              {feedback && word ? (
                <div className="signal-feedback">
                  <div className="signal-answer" data-lit={lit(current)}>
                    <span role="status">
                      {lit(current) ? <Check size={18} /> : <Lightbulb size={18} />}{' '}
                      {feedback === 'retry' && !lit(current) ? '这次还没想起来' : label(current)}
                    </span>
                    <div className="inline-wrap">
                      <strong lang={current.lang}>{word.text}</strong>
                      <SpeakButton text={word.text} lang={word.lang} reading={word.reading} />
                    </div>
                    {word.reading && <p>{word.reading}</p>}
                    {!lit(current) && draft && (feedback === 'retry' || current.result === 'missed') && (
                      <p>你写的是「{draft}」</p>
                    )}
                  </div>
                  {example && (
                    <div className="signal-example">
                      <div>
                        <p lang={current.lang}>{example.sentence}</p>
                        <small>{example.translation_zh}</small>
                      </div>
                      <SpeakButton
                        text={example.sentence}
                        lang={current.lang}
                        url={example.audio_url}
                        label="听完整例句"
                      />
                    </div>
                  )}
                  {word.dictionary_credit && <DictionaryCredit credit={word.dictionary_credit} />}
                  <button className="trip-start" onClick={() => advance(queue.slice(1))}>
                    {queue.length === 1 ? '查看战报' : '下一题'} <ChevronRight size={17} />
                  </button>
                </div>
              ) : (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (draft.trim()) send('answer');
                  }}
                >
                  {current.hint && !repairing && <p className="beacon-hint">{current.hint}</p>}
                  <input
                    ref={field}
                    aria-label="写出原词"
                    className="field"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    lang={current.lang}
                    maxLength={400}
                    autoComplete="off"
                    spellCheck={false}
                    autoCorrect="off"
                    autoCapitalize="none"
                    readOnly={disabled}
                    placeholder={current.lang === 'ja' ? '输入日文原词或假名' : '输入英文单词或短语'}
                  />
                  <div className="signal-actions">
                    {!repairing && !current.hint && (
                      <button className="trip-link" type="button" onClick={() => send('hint')} disabled={disabled}>
                        <Lightbulb size={16} />
                        看提示
                      </button>
                    )}
                    <button className="trip-link" type="button" onClick={() => send('skip')} disabled={disabled}>
                      想不起来
                    </button>
                    <button className="trip-start" disabled={disabled || !draft.trim()}>
                      {busy ? '保存中…' : '确认答案'}
                      <ArrowRight size={17} />
                    </button>
                  </div>
                  {failure && (
                    <ErrorNotice
                      message={failure.message}
                      retry={failure.conflict ? reload : () => void save(pending.current)}
                    />
                  )}
                </form>
              )}
            </div>
          )}
        </div>
        <Weekly board={board} />
      </div>
    </section>
  );
}

export default function Beacon({ owner }: { owner: number }) {
  const load = useCallback(
    (signal: AbortSignal) => request<Board>(endpoint + '?expected_user_id=' + owner, { signal }),
    [owner],
  );
  const state = useLoad(load);
  if (state.error) return <ErrorNotice message={state.error} retry={state.retry} />;
  return state.data ? (
    <Signal initial={state.data} owner={owner} reload={state.retry} />
  ) : (
    <Loading label="正在整理回想词汇…" />
  );
}
