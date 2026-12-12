import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  CircleCheck,
  CircleHelp,
  CircleX,
  Headphones,
  Keyboard,
  Lightbulb,
  Map,
  Music2,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { stages, useArcade } from './model';
import type { Battle, Clip } from './model';
import { Actor, Arena, Item } from './Arena';
import { Answers, Back, Listening, PracticeButton, ReviewList, Sound } from './Controls';
import { cue, enableSound, useMusic } from './sound';

function label(card: Clip, kind: Battle['kind']) {
  return kind === 'read' ? card.meaning : kind === 'hear' ? card.zh : card.text;
}
function QuestPrompt({ run }: { run: Battle }) {
  const { cards, level, busy, play } = useArcade();
  const w = cards.get(run.word)!;
  const long = run.kind === 'read' && w.text.length >= (w.lang === 'ja' ? 6 : 11);
  const filled = run.combo && run.combo % 3 === 0 ? 3 : run.combo % 3;
  return (
    <>
      <div className="battle-controls">
        <div className="turn-mark">
          <span className="turn-label">
            {run.retry ? (
              <RotateCcw size={17} />
            ) : run.kind === 'hear' ? (
              <Headphones size={17} />
            ) : (
              <Item id={7} />
            )}
            {run.retry
              ? '错词再挑战'
              : run.kind === 'read'
                ? '选择词义'
                : run.kind === 'recall'
                  ? '回想单词'
                  : '听原声选句'}
          </span>
          <span className="energy" title="每连续答对三题获得暴击">
            <span className="gems">
              {[0, 1, 2].map((i) => (
                <i key={i} className={'gem ' + (filled > i ? 'filled' : '')} />
              ))}
            </span>
            <span>{run.combo ? run.combo + ' 连击' : '连对 3 题暴击'}</span>
          </span>
        </div>
        <div className={`quest-word ${run.kind}${long ? ' long' : ''}`}>
          {run.kind === 'hear' ? (
            <Listening card={w} />
          ) : (
            <>
              <div className="word-focus">
                <h2 lang={run.kind === 'read' ? w.lang : 'zh-CN'}>{run.kind === 'read' ? w.text : w.meaning}</h2>
                {w.yomi && run.kind === 'read' && <p lang="ja">{w.yomi}</p>}
              </div>
              <Sound card={w} kind="original-line" label="听原句" />
            </>
          )}
        </div>
        <div className="toolbelt">
          {level >= 3 && (
            <button
              className="skill potion-btn"
              title="恢复 40 点生命"
              disabled={busy || run.potion_used || run.hp >= (level >= 5 ? 120 : 100)}
              onClick={() => play({ action: 'potion' })}
            >
              <Item id={6} />
              药水 <b>×{run.potion_used ? 0 : 1}</b>
            </button>
          )}
          <button
            className="skill hint-btn"
            disabled={busy || run.hint_used}
            title="排除两个错误选项"
            onClick={() => play({ action: 'hint' })}
          >
            <Lightbulb size={17} />
            提示 <b>×{run.hint_used ? 0 : 1}</b>
          </button>
        </div>
      </div>
      <div className={`q-options ${run.kind}`}>
        {run.options.map((id, i) => {
          const hidden = run.hidden.includes(id);
          return (
            <button
              key={id}
              className="q-option"
              disabled={busy || hidden}
              onClick={() => play({ action: 'answer', choice: id })}
            >
              <span className="hotkey">{i + 1}</span>
              <span lang={run.kind === 'recall' ? w.lang : 'zh-CN'}>
                {hidden ? '已排除' : label(cards.get(id)!, run.kind)}
              </span>
            </button>
          );
        })}
      </div>
    </>
  );
}

function Round({ run }: { run: Battle }) {
  const { cards, play, level, busy } = useArcade();
  const { settings } = useApp();
  const panel = useRef<HTMLDivElement>(null);
  const card = cards.get(run.word)!;
  const move = run.move;
  const prev = useRef(run.total);
  useEffect(() => {
    if (!move || prev.current === run.total) return;
    prev.current = run.total;
    const btn = panel.current?.querySelector<HTMLButtonElement>('.next-turn');
    btn?.focus({ preventScroll: true });
    if (btn && btn.getBoundingClientRect().bottom > innerHeight - 70) btn.scrollIntoView({ block: 'nearest' });
  }, [move, run.total]);
  useEffect(() => {
    if (!move && run.kind === 'hear') void audio.playUrl(card.audio, { rate: settings.rate });
    return () => audio.stop();
  }, [move, run.kind, card.audio, settings.rate]);
  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      if (
        busy ||
        e.repeat ||
        e.metaKey ||
        e.altKey ||
        e.ctrlKey ||
        document.querySelector('dialog[open]') ||
        (e.target instanceof HTMLElement && e.target.matches('input,textarea,select'))
      )
        return;
      if (!move && /^[1-4]$/.test(e.key)) {
        const choice = run.options[Number(e.key) - 1];
        if (!run.hidden.includes(choice)) play({ action: 'answer', choice });
      } else if (
        e.code === 'Space' &&
        (!(e.target instanceof HTMLButtonElement) || e.target.classList.contains('next-turn'))
      ) {
        e.preventDefault();
        void audio.playUrl(card.audio, { rate: settings.rate });
      } else if (e.key === 'Enter' && move && !(e.target instanceof HTMLButtonElement)) {
        e.preventDefault();
        play({ action: 'next' });
      }
    }
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [run, move, play, busy, card, settings.rate]);
  return (
    <section className="battle-panel" ref={panel}>
      <Arena stage={run.stage} run={run} />
      <div className="q-ui">
        {move ? (
          <Answers
            card={card}
            correct={move.correct}
            chosen={label(cards.get(move.choice)!, run.kind)}
            label={run.result ? (run.result === 'win' ? '领取奖励' : '查看战报') : '下一回合'}
            next={() => play({ action: 'next' })}
          >
            <div className="q-verdict">
              <div className="row">
                {move.correct ? <CircleCheck size={21} /> : <CircleX size={21} />}
                <strong>
                  {move.correct
                    ? move.crit
                      ? '暴击！'
                      : move.review
                        ? '错词答对了！'
                        : '答对了！'
                    : move.blocked
                      ? '护盾挡下了这次反击'
                      : '再听一遍，记住这个词'}
                </strong>
                <span className="effect-text">
                  {move.blocked
                    ? '未损失生命'
                    : `${move.correct ? stages[run.stage].enemy : '比特猫'} −${move.damage} HP`}
                  {move.heal > 0 && ' · 生命 +' + move.heal}
                </span>
              </div>
              <div className="row">
                {move.level_up && (
                  <span className="level-up">
                    <Sparkles size={16} />
                    升到 Lv.{level}
                  </span>
                )}
                {move.correct ? (
                  <b className="xp-award">{move.xp ? '+' + move.xp + ' XP' : '今日已得经验'}</b>
                ) : (
                  <span className="q-muted">已加入待复习</span>
                )}
              </div>
            </div>
          </Answers>
        ) : (
          <QuestPrompt run={run} />
        )}
      </div>
    </section>
  );
}
function Victory({ run }: { run: Battle }) {
  const { data, open, cards, stage, busy } = useArcade();
  const info = stages[run.stage],
    win = run.result === 'win',
    last = run.stage === stages.length - 1;
  const missed = run.errors.filter((i) => data.profile.missed.includes(i) && cards.has(i));
  return (
    <article className="quest-end box">
      <div className={`victory-scene ${info.scene}`}>
        <div className="landscape" />
        <div className="winners">
          <Actor unit={win ? 0 : run.stage + 1} pose={win ? 3 : 0} />
          {win && (
            <div className="coffer">
              <Item id={8} className="chest-shut" />
              <Item id={9} className="chest-open" />
              <Item id={run.stage} className="reward-drop" />
            </div>
          )}
        </div>
      </div>
      <h1>{win ? (last ? '全关卡通关！' : '挑战成功！') : '休整一下'}</h1>
      {win && (
        <p className="loot-line">
          {run.bonus ? '获得' : '已收集'}「{info.treasure}」
        </p>
      )}
      <p>
        {win ? (run.bonus ? '首次通关奖励 +20 XP' : '本次经验已保存') : '已获得的经验会保留，重试时生命回满。'}
      </p>
      <div className="record">
        <div>
          <b>
            {run.correct} / {run.total}
          </b>
          答对题数
        </div>
        <div>
          <b>{run.best}</b>最高连击
        </div>
        <div>
          <b>+{run.xp}</b>本场 XP
        </div>
      </div>
      <ReviewList ids={missed} />
      <div className="controls">
        <button className="btn" onClick={() => open('map')}>
          <Map size={17} />
          冒险地图
        </button>
        {missed.length > 0 && <PracticeButton cards={missed.map((id) => cards.get(id)!)}>重练错词</PracticeButton>}
        {win && !last ? (
          <button disabled={busy} className="btn yellow" onClick={() => stage(run.stage + 1)}>
            前往{stages[run.stage + 1].name}
            <ArrowRight size={17} />
          </button>
        ) : (
          <button className="btn yellow" disabled={busy} onClick={() => stage(run.stage)}>
            <RotateCcw size={17} />
            {win ? '再战一次' : '重新挑战'}
          </button>
        )}
      </div>
    </article>
  );
}

export function Quest({ run, quiet }: { run: Battle; quiet: boolean }) {
  const { open, home, cards, sound, stage } = useArcade();
  const [music, setMusic] = useState(false);
  useMusic(run.stage, music, quiet);
  const wasFinished = useRef(run.finished);
  useEffect(() => {
    if (run.finished && !wasFinished.current && sound && run.result === 'win') cue('open');
    wasFinished.current = run.finished;
  }, [run.finished, run.result, sound]);
  const missing = run.options.some((id) => !cards.has(id));
  return (
    <div className="quest">
      <div className="quest-heading">
        <div className="row">
          <Back onClick={home} />
          <h1>单词远征</h1>
          <span className="area-label">
            第 {run.stage + 1} 关<span />
            {stages[run.stage].name}
          </span>
        </div>
        <div className="row secondary">
          <button
            className="map-link music-btn"
            aria-pressed={music}
            aria-label="配乐"
            onClick={() => {
              enableSound();
              setMusic(!music);
            }}
          >
            <Music2 size={17} />
            <span>配乐</span>
          </button>
          <button className="map-link map-open" aria-label="冒险地图" onClick={() => open('map')}>
            <Map size={18} />
            <span>冒险地图</span>
          </button>
          <button className="map-link open-collection" aria-label="宝物册" onClick={() => open('collection')}>
            <Item id={8} />
            <span>宝物册</span>
          </button>
          <button className="map-link" aria-label="玩法" onClick={() => open('rules')}>
            <CircleHelp size={18} />
            <span>玩法</span>
          </button>
        </div>
      </div>
      {missing ? (
        <div className="box">
          这道题的原声素材已变更。{' '}
          <button className="btn sm" onClick={() => stage(run.stage)}>
            重新进入本关
          </button>
        </div>
      ) : run.finished ? (
        <Victory run={run} />
      ) : (
        <Round key={run.stage} run={run} />
      )}
      <div className="battle-foot">
        <span>
          <Keyboard size={17} />
          1–4 选择答案　·　空格听原声　·　回车继续
        </span>
        <button className="minor" onClick={() => open('growth')}>
          <BookOpen size={16} />
          成长手册
        </button>
      </div>
    </div>
  );
}
