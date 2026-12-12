import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, CircleHelp, Pause, RotateCcw, Trophy, X } from 'lucide-react';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { Answers, Back, Dialog, Listening, PracticeButton, ReviewList, Sound } from './Controls';
import { modes, useArcade } from './model';
import type { Clip, GameRecord, MiniMode, PickResult } from './model';
import { choices, dailyCards, shuffle, unique } from './practice';
import { cue } from './sound';

export interface RoundSpec {
  mode: MiniMode;
  subset?: Clip[];
}
function makeGroup(deck: Clip[], spec: RoundSpec, day: string) {
  switch (spec.mode) {
    case 'listen':
      return dailyCards(deck, day);
    case 'review':
      return spec.subset ?? [];
    case 'match':
      return unique(shuffle(deck), 'meaning').slice(0, 5);
    case 'order':
      return shuffle(deck.filter((w) => w.parts.length)).slice(0, 3);
    case 'dash':
      return shuffle(deck);
  }
}
function question(deck: Clip[], word: Clip, mode: MiniMode) {
  const parts = word.parts.map((_, i) => i);
  const pieces = shuffle(parts);
  if (parts.length && pieces.every((v, i) => v === i)) pieces.push(pieces.shift()!);
  return { word, pieces, options: choices(deck, word, mode === 'dash' ? 'meaning' : 'zh') };
}
type Finish = (answers: PickResult[]) => void;
function PairBoard({ group, finish }: { group: Clip[]; finish: Finish }) {
  const { sound } = useArcade();
  const [right] = useState(() => shuffle(group));
  const [selection, setSelection] = useState<[number?, number?]>([]);
  const [moves, setMoves] = useState<PickResult[]>([]);
  const solved = new Set(moves.filter((m) => m.word === m.choice).map((m) => m.word));
  const wrong = !!selection[0] && !!selection[1];
  useEffect(() => {
    if (!wrong) return;
    const timer = setTimeout(() => setSelection([]), 680);
    return () => clearTimeout(timer);
  }, [wrong]);
  function choose(side: 0 | 1, id: number) {
    if (wrong || solved.has(id)) return;
    const next: [number?, number?] = [...selection];
    next[side] = selection[side] === id ? undefined : id;
    const [left, right] = next;
    if (!left || !right) {
      setSelection(next);
      return;
    }
    const ok = left === right;
    if (sound) cue(ok ? 'correct' : 'wrong');
    const picks = [...moves, { word: left, choice: right }];
    setMoves(picks);
    setSelection(ok ? [] : next);
    if (ok && solved.size + 1 === group.length) finish(picks);
  }
  return (
    <>
      <LevelTop
        title="找出对应的词义"
        counter={solved.size + ' / ' + group.length}
        fraction={solved.size / group.length}
      />
      <div className="field">
        <div className="match-cols">
          {[group, right].map((items, side) => (
            <div key={side}>
              {items.map((w) => {
                const done = solved.has(w.id),
                  selected = selection[side] === w.id;
                return (
                  <button
                    className={'choice-tile ' + (done ? 'solved' : selected ? (wrong ? 'wrong' : 'picked') : '')}
                    key={w.id}
                    disabled={done || wrong}
                    aria-pressed={selected}
                    onClick={() => choose(side === 0 ? 0 : 1, w.id)}
                  >
                    {done && <Check size={16} />}
                    <span lang={side === 0 ? w.lang : 'zh-CN'}>{side === 0 ? w.text : w.meaning}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </div>
        <p className="pair-status sub" role="status">
          {wrong
            ? '这一对没配上，再试一次。'
            : solved.size
              ? '配对成功！继续找下一组。'
              : '先点左边或右边都可以。'}
        </p>
      </div>
    </>
  );
}
function LevelTop({ title, counter, fraction }: { title: string; counter: string; fraction: number }) {
  return (
    <div className="level-top">
      <div className="level-inner">
        <div className="title-line">
          <strong>{title}</strong>
          <span className="count">{counter}</span>
        </div>
        <div className="progress">
          <i style={{ width: 100 * fraction + '%' }} />
        </div>
      </div>
    </div>
  );
}
function Quiz({
  spec,
  group,
  paused,
  finish,
}: {
  spec: RoundSpec;
  group: Clip[];
  paused: boolean;
  finish: Finish;
}) {
  const { deck, sound } = useArcade();
  const { settings } = useApp();
  const { mode } = spec;
  const timed = mode === 'dash',
    order = mode === 'order';
  const [turn, setTurn] = useState(() => question(deck, group[0], mode));
  const { word, pieces, options } = turn;
  const [moves, setMoves] = useState<PickResult[]>([]);
  const [selected, setSelected] = useState<Clip | null>(null);
  const [played, setPlayed] = useState<number[]>([]);
  const [time, setTime] = useState(30000);
  const done = useRef(false);
  const picked = selected?.id === word.id;
  const index = moves.length - (selected ? 1 : 0);
  const phrase = played.map((i) => word.parts[pieces[i]]).join(word.lang === 'ja' ? '' : ' ');
  function submit() {
    if (done.current) return;
    done.current = true;
    if (moves.length) finish(moves);
  }
  function next() {
    if (done.current || !selected) return;
    audio.stop();
    if (!timed && moves.length >= group.length) {
      submit();
      return;
    }
    setPlayed([]);
    setSelected(null);
    setTurn(question(deck, group[moves.length % group.length], mode));
  }
  function choose(w: Clip) {
    if (done.current || selected || paused) return;
    audio.stop();
    if (sound) cue(w.id === word.id ? 'correct' : 'wrong');
    setSelected(w);
    setMoves([...moves, { word: word.id, choice: w.id }]);
  }
  useEffect(() => {
    if (!timed && !order && !selected && !paused) void audio.playUrl(word.audio, { rate: settings.rate });
    return () => audio.stop();
  }, [word, timed, order, paused, selected, settings.rate]);
  useEffect(() => {
    if (!timed || paused) return;
    let previous = performance.now();
    const timer = setInterval(() => {
      const now = performance.now(),
        elapsed = now - previous;
      previous = now;
      setTime((last) => Math.max(0, last - elapsed));
    }, 90);
    return () => clearInterval(timer);
  }, [timed, paused]);
  useEffect(() => {
    if (!timed || paused) return;
    if (time === 0) {
      submit();
      return;
    }
    if (!selected) return;
    const timer = setTimeout(next, picked ? 330 : 760);
    return () => clearTimeout(timer);
  }, [timed, paused, time === 0, selected]);
  useEffect(() => {
    if (paused) return;
    function key(e: KeyboardEvent) {
      if (e.repeat || e.altKey || e.metaKey || e.ctrlKey || document.querySelector('dialog[open]')) return;
      if (!order && !selected && /^[1-4]$/.test(e.key)) {
        const card = options[Number(e.key) - 1];
        if (card) {
          e.preventDefault();
          choose(card);
        }
      } else if (e.code === 'Space' && !timed && !(e.target instanceof HTMLButtonElement)) {
        e.preventDefault();
        void audio.playUrl(word.audio, { rate: settings.rate });
      } else if (e.key === 'Enter' && selected && !timed && !(e.target instanceof HTMLButtonElement)) {
        e.preventDefault();
        next();
      }
    }
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });
  if (time === 0 && !moves.length) return <div className="empty">时间到，本局没有作答。</div>;
  const answer =
    selected && !timed ? (
      <Answers
        card={word}
        correct={picked}
        chosen={order ? phrase : selected.zh}
        next={next}
        label={index + 1 === group.length ? '查看战绩' : '下一题'}
      />
    ) : null;
  if (order)
    return (
      <>
        <LevelTop
          title="按顺序拼出台词"
          counter={`${index + 1} / ${group.length}`}
          fraction={moves.length / group.length}
        />
        <div className="field">
          <p className="order-zh">{word.zh}</p>
          {answer ?? (
            <>
              <div className="controls">
                <Sound card={word} />
              </div>
              <div className="sentence" aria-label="拼句区">
                {played.length ? (
                  played.map((i) => (
                    <button key={i} className="piece" onClick={() => setPlayed(played.filter((k) => k !== i))}>
                      {word.parts[pieces[i]]}
                    </button>
                  ))
                ) : (
                  <span className="sub">按顺序点击词块，拼出原句</span>
                )}
              </div>
              <div className="pieces">
                {pieces.map((part, i) => (
                  <button
                    key={i}
                    className={'piece ' + (played.includes(i) ? 'used' : '')}
                    disabled={played.includes(i)}
                    onClick={() => setPlayed([...played, i])}
                  >
                    {word.parts[part]}
                  </button>
                ))}
              </div>
              <div className="controls">
                <button className="minor" disabled={!played.length} onClick={() => setPlayed([])}>
                  <RotateCcw size={16} />
                  重排
                </button>
                <button
                  className="btn yellow"
                  disabled={played.length !== pieces.length}
                  onClick={() => choose(phrase === word.line ? word : { ...word, id: 0 })}
                >
                  检查答案 <Check size={18} />
                </button>
              </div>
            </>
          )}
        </div>
      </>
    );
  const score = moves.filter((m) => m.choice === m.word).length;
  return (
    <>
      {timed ? (
        <LevelTop
          title={'已答对 ' + score + ' 题'}
          counter={Math.ceil(time / 1000) + 's'}
          fraction={time / 30000}
        />
      ) : (
        <div className="sky ride">
          <div className="track">
            第 {index + 1} / {group.length} 题
            <ul>
              {group.map((card, i) => {
                const result = moves[i],
                  ok = result?.word === result?.choice;
                return (
                  <li key={card.id} className={result ? (ok ? 'ok' : 'no') : i === index ? 'current' : ''}>
                    {result && (ok ? <Check size={12} /> : <X size={12} />)}
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
      <div className="field">
        {timed ? (
          <h2 className="large" lang={word.lang}>
            {word.text}
          </h2>
        ) : (
          !selected && (
            <>
              <h2 className="prompt">你听到的这句是什么意思？</h2>
              <Listening card={word} />
            </>
          )
        )}
        <div className="choice-grid">
          {options.map((option, i) => {
            const correct = selected && option.id === word.id,
              wrong = selected === option && !correct;
            return (
              <button
                key={option.id}
                className={'answer ' + (correct ? 'correct' : wrong ? 'incorrect' : '')}
                disabled={!!selected || paused}
                onClick={() => choose(option)}
              >
                <span className="num">{correct ? <Check size={15} /> : wrong ? <X size={15} /> : i + 1}</span>
                {timed ? option.meaning : option.zh}
              </button>
            );
          })}
        </div>
        {answer}
        {!selected && <p className="hint">按 1–4 选择答案{!timed && '，空格键重听原声'}</p>}
      </div>
    </>
  );
}

export function Practice({ spec, covered }: { spec: RoundSpec; covered: boolean }) {
  const { deck, home, data, open, practice, play, busy, cards } = useArcade();
  const [group] = useState(() => makeGroup(deck, spec, data.profile.day));
  const [paused, pause] = useState(false);
  const [leaving, leave] = useState(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<GameRecord>();
  const [missed, setMissed] = useState<number[]>([]);
  const { mode } = spec;
  const timed = mode === 'dash';
  useEffect(() => {
    function hidden() {
      if (document.hidden && timed) pause(true);
    }
    document.addEventListener('visibilitychange', hidden);
    return () => {
      audio.stop();
      document.removeEventListener('visibilitychange', hidden);
    };
  }, [timed]);
  function finish(answers: PickResult[]) {
    if (pending) return;
    setPending(true);
    setMissed([...new Set(answers.filter((a) => a.choice !== a.word).map((a) => a.word))]);
    play({ action: 'practice', mode, answers }, (snapshot) => setResult(snapshot.profile.history[0]));
  }
  if (!group.length)
    return (
      <button className="btn" onClick={home}>
        返回游戏厅
      </button>
    );
  if (result)
    return (
      <article className="box summary">
        <div className="sky" />
        <Trophy size={48} color="#ce7e08" />
        <h1>{timed ? '时间到！' : mode === 'match' ? '配对完成！' : '到站啦！'}</h1>
        <p className="sub">
          {modes[mode]} · 答对 {result.right} / {result.total} 题
        </p>
        <div className="row-record">
          <div>
            <b>{Math.round((100 * result.right) / result.total)}%</b>
            <span>正确率</span>
          </div>
          <div>
            <b>{result.streak}</b>
            <span>最高连对</span>
          </div>
          <div>
            <b>+{result.xp}</b>
            <span>本局 XP</span>
          </div>
        </div>
        <ReviewList ids={missed} />
        <div className="controls">
          <button className="btn" onClick={home}>
            回游戏厅
          </button>
          <button className="btn yellow" onClick={() => practice(mode, spec.subset)}>
            <RotateCcw size={17} />
            再来一局
          </button>
          {missed.length > 0 && <PracticeButton cards={missed.map((i) => cards.get(i)!)}>只练错词</PracticeButton>}
        </div>
      </article>
    );
  return (
    <div className={`game-shell ${mode === 'review' ? 'listen' : mode}`}>
      <div className="game-top">
        <div className="row">
          <Back
            onClick={() => {
              audio.stop();
              leave(true);
            }}
          />
          <h1>{modes[mode]}</h1>
        </div>
        {timed ? (
          <button className="circle" aria-label="暂停" onClick={() => pause(true)}>
            <Pause size={18} />
          </button>
        ) : (
          <button className="circle" aria-label="玩法说明" onClick={() => open('rules')}>
            <CircleHelp size={19} />
          </button>
        )}
      </div>
      <section className="box playbox">
        {pending ? (
          <div className="empty" role="status">
            {busy ? '正在保存本局成绩…' : '等待保存成绩'}
          </div>
        ) : mode === 'match' ? (
          <PairBoard group={group} finish={finish} />
        ) : (
          <Quiz spec={spec} group={group} paused={paused || leaving || covered} finish={finish} />
        )}
      </section>
      {leaving ? (
        <Dialog title="退出当前对局？" kind="leave" close={() => leave(false)}>
          <p>本局还没结束，退出后将放弃本局成绩。</p>
          <div className="controls">
            <button className="btn" onClick={() => leave(false)}>
              继续玩
            </button>
            <button className="btn yellow" onClick={home}>
              退出本局
            </button>
          </div>
        </Dialog>
      ) : (
        paused &&
        !pending && (
          <Dialog title="已暂停" kind="pause" close={() => pause(false)}>
            <div className="controls">
              <button className="btn yellow" onClick={() => pause(false)}>
                继续挑战 <ArrowRight size={17} />
              </button>
            </div>
          </Dialog>
        )
      )}
    </div>
  );
}
