import { Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import { stages, useArcade } from './model';
import type { Battle, Move } from './model';
import { cue } from './sound';
import './arena.css';

function vars(values: Record<string, string | number>) {
  return values as CSSProperties;
}

export function Actor({ unit, pose = 0 }: { unit: number; pose?: number }) {
  return <i className={`sprite unit u${unit} pose-${pose}`} aria-hidden="true" />;
}
export function Item({ id, className = '' }: { id: number; className?: string }) {
  return (
    <i
      className={`treasure tr-${id} ${className}`}
      aria-hidden="true"
      style={vars({ '--ix': ((id % 4) * 100) / 3 + '%', '--iy': (Math.floor(id / 4) * 100) / 3 + '%' })}
    />
  );
}

function Health({
  unit,
  hp,
  max,
  level,
  shield,
}: {
  unit: number;
  hp: number;
  max: number;
  level: number;
  shield?: boolean;
}) {
  const name = unit ? stages[unit - 1].enemy : '比特猫';
  return (
    <div className={`plate ${unit ? 'foe' : 'friend'}`}>
      <div className="portrait">
        <Actor unit={unit} />
      </div>
      <div className="readout">
        <div className="name-line">
          <strong>{name}</strong>
          <span>Lv.{level}</span>
          {shield && (
            <span className="shield-tag" title="护盾生效">
              <Item id={10} />
            </span>
          )}
        </div>
        <div className="hp-row">
          <div
            className="hp-bar"
            role="meter"
            aria-label={name + '的生命值'}
            aria-valuenow={hp}
            aria-valuemin={0}
            aria-valuemax={max}
          >
            <i style={{ width: (100 * hp) / max + '%' }} />
          </div>
          <span>
            {hp}
            <em> / {max}</em>
          </span>
        </div>
      </div>
    </div>
  );
}

type Strike = Pick<Move, 'correct' | 'blocked' | 'crit' | 'damage' | 'heal' | 'level_up'>;
function Spell({ move, stage, level }: { move: Strike; stage: number; level: number }) {
  const area = stages[stage];
  const count = move.crit ? 4 : !move.correct && [1, 2, 4].includes(stage) ? 3 : 1;
  return (
    <div className="effects" aria-hidden="true">
      <div className="sigil">
        {Array.from({ length: 9 }, (_, i) => (
          <i key={i} style={vars({ '--angle': i * 40 + 'deg' })} />
        ))}
      </div>
      {[0, -22, 23, 40].slice(0, count).map((shift, i) => (
        <span
          key={i}
          className="missile"
          style={vars({ '--lag': i * 47 + 'ms', '--shift': shift + 'px', '--sz': i ? 0.72 : 1 })}
        >
          <Item id={move.correct ? 11 : area.shot} />
        </span>
      ))}
      <div className="shock">
        {Array.from({ length: 18 }, (_, i) => (
          <i
            key={i}
            className="fragment"
            style={vars({
              '--angle': i * 20 + 'deg',
              '--dist': 53 + (i % 4) * 17 + 'px',
              '--lag': (i % 3) * 40 + 'ms',
            })}
          />
        ))}
      </div>
      <div className="spell-title">{move.correct ? (move.crit ? '星雨连击' : '星火术') : area.spell}</div>
      <div className="damage-number">{move.blocked ? '护盾' : (move.crit ? '暴击 −' : '−') + move.damage}</div>
      {move.blocked && <Item id={10} className="guard-icon" />}
      {move.heal > 0 && <div className="heal-label">+{move.heal} HP</div>}
      {move.level_up && (
        <div className="promote">
          <Sparkles size={22} /> Lv.{level}
        </div>
      )}
    </div>
  );
}

const themes = ['falling', 'maplefall', 'bubbles', 'steam', 'snowfall', 'comets'];
function Weather({ stage }: { stage: number }) {
  return (
    <>
      <div className={`ambient ${themes[stage]}`} aria-hidden="true">
        {Array.from({ length: stage === 5 ? 6 : 18 }, (_, i) => (
          <i
            key={i}
            style={vars({
              left: ((i * 29 + 3) % 103) + '%',
              top: ((i * 37) % 94) + '%',
              '--delay': -((i * 23 + 3) % 69) / 10 + 's',
              '--span': 4.1 + (i % 5) * 0.78 + 's',
              '--turn': i % 2 === 0 ? 1 : -1,
              '--size': (i % 4) * 1.9 + 3.8 + 'px',
            })}
          />
        ))}
      </div>
      <div className="dust" aria-hidden="true">
        {Array.from({ length: 12 }, (_, i) => (
          <i
            key={i}
            style={vars({
              left: ((i * 23 + 6) % 97) + '%',
              top: 25 + ((i * 33) % 60) + '%',
              '--i': i,
              '--dur': 2.2 + (i % 5) * 0.55 + 's',
            })}
          />
        ))}
      </div>
    </>
  );
}

export function Arena({ stage, run, demo }: { stage: number; run?: Battle; demo?: Strike }) {
  const { sound, level, data } = useArcade();
  const area = stages[stage],
    move = demo ?? run?.move;
  const [phase, setPhase] = useState(0);
  const soundOn = useRef(sound);
  const first = useRef(true);
  useEffect(() => {
    soundOn.current = sound;
  }, [sound]);
  useEffect(() => {
    // Resuming a saved answer shows its result without firing the attack a second time.
    const resumed = first.current && !demo;
    first.current = false;
    if (!move || resumed) {
      setPhase(0);
      return;
    }
    if (soundOn.current)
      cue(move.blocked ? 'shield' : move.correct ? (move.crit ? 'critical' : 'magic') : 'enemy', stage);
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    setPhase(1);
    const timers = [225, 535, 815, 1130, 1610, 2050].map((ms, i) =>
      window.setTimeout(() => {
        setPhase(i === 5 ? 0 : i + 2);
        if (i === 1 && soundOn.current) cue(move.blocked ? 'shield' : 'hit', stage);
        if (i === 2 && (run?.result === 'win' || move.level_up) && soundOn.current) cue('reward');
      }, ms),
    );
    return () => timers.forEach(clearTimeout);
  }, [move, stage, demo, run?.result]);
  const active = !!move && !!phase;
  const win = run?.result === 'win',
    loss = run?.result === 'loss';
  const hit = phase === 3 || phase === 4,
    cast = phase === 2 || phase === 3;
  const celebrate = (win || move?.level_up) && phase >= 4 && phase <= 5;
  let cat = 0,
    monster = 0;
  if (active) {
    if (move.correct) cat = phase === 1 ? 1 : cast ? 2 : 0;
    else monster = phase === 1 && stage === 0 ? 1 : cast ? (stage === 0 ? 2 : 1) : 0;
    if (!move.correct && hit && !move.blocked) cat = 1;
  }
  if (celebrate || (win && !active)) cat = 3;
  if (loss && !active) cat = 1;
  if ((win && (!active || phase >= 3)) || (move?.correct && hit)) monster = stage === 0 ? 3 : 2;
  const classes = active
    ? [
        move.correct ? 'cast-left' : 'cast-right',
        phase === 1 ? 'charging' : '',
        cast ? 'clash' : '',
        hit ? 'impact-wave' : '',
        move.crit ? 'critical' : '',
        move.blocked ? 'guarding' : '',
        celebrate ? 'celebrate' : '',
      ].join(' ')
    : '';
  return (
    <div
      className={`arena ${area.scene} ${run ? (run.result ?? '') : 'theatre'} ${classes}`}
      style={vars({ '--spell': area.color })}
      aria-label={area.name + '，比特猫对战' + area.enemy}
    >
      <div className="landscape" />
      <Weather stage={stage} />
      {run && (
        <div className="hud">
          <Health
            unit={0}
            hp={run.hp}
            max={level >= 5 ? 120 : 100}
            level={level}
            shield={level >= 2 && !run.shield_used}
          />
          <Health unit={stage + 1} hp={run.foe} max={data.enemies[stage][0]} level={stage + 1} />
        </div>
      )}
      <div className="battler player">
        <div className="contact" />
        <Actor unit={0} pose={cat} />
      </div>
      <div className={`battler monster boss-${stage}`}>
        <div className="contact" />
        <Actor unit={stage + 1} pose={monster} />
      </div>
      {active && <Spell stage={stage} level={level} move={move} />}
    </div>
  );
}
