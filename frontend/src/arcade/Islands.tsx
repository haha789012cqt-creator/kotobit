import { useState } from 'react';
import type { CSSProperties } from 'react';
import { Check, LockKeyhole, Map, Sparkles } from 'lucide-react';
import { stages, useArcade } from './model';
import { Actor, Arena, Item } from './Arena';
import { Dialog, PracticeButton, WordRow } from './Controls';

function Preview({ index, back, close }: { index: number; back: () => void; close: () => void }) {
  const { data } = useArcade();
  const [island, setIsland] = useState(index);
  const [action, setAction] = useState({ correct: false, key: 0 });
  const st = stages[island];
  function demo(correct: boolean) {
    setAction((a) => ({ correct, key: a.key + 1 }));
  }
  return (
    <Dialog title={st.name + ' · 招式预览'} kind="exhibit" close={close}>
      <section className="demo-battle">
        <Arena
          key={island + ':' + action.key}
          stage={island}
          demo={{
            correct: action.correct,
            crit: action.correct,
            blocked: false,
            damage: action.correct ? 40 : data.enemies[island][1],
            heal: 0,
            level_up: false,
          }}
        />
      </section>
      <div className="demo-footer">
        <div className="preview-info">
          <strong>{st.enemy}</strong>
          <span>{st.spell}</span>
        </div>
        <div className="row">
          <button className="minor" onClick={back}>
            <Map size={16} />
            地图
          </button>
          <button className="btn sm" onClick={() => demo(true)}>
            比特猫施法
          </button>
          <button className="btn sm yellow" onClick={() => demo(false)}>
            怪物反击
          </button>
        </div>
      </div>
      <div className="selector-strip">
        {stages.map((s, n) => (
          <button
            key={s.scene}
            className="mini-slot"
            aria-pressed={n === island}
            aria-label={s.name + ' · ' + s.enemy}
            onClick={() => {
              setIsland(n);
              demo(false);
            }}
          >
            <Actor unit={n + 1} />
          </button>
        ))}
      </div>
    </Dialog>
  );
}
export function Islands() {
  const { data, lang, stage, open, busy } = useArcade();
  const path = data.profile.paths[lang];
  const [selected, setSelected] = useState(path.current);
  const [preview, setPreview] = useState(false);
  const st = stages[selected],
    run = path.runs[selected],
    cleared = Object.keys(path.best).length;
  const locked = (i: number) => i > 0 && !path.best[i - 1];
  const ready = data.groups[lang][selected].length > 0;
  const close = () => open(null);
  if (preview) return <Preview index={selected} close={close} back={() => setPreview(false)} />;
  return (
    <Dialog title="冒险地图" kind="ocean" close={close}>
      <div className="map-intro">
        <span>
          {lang === 'ja' ? '日语' : '英语'} · 已通关 {cleared} / 6
        </span>
        <button className="minor" onClick={() => open('collection')}>
          <Item id={8} />
          宝物册
        </button>
      </div>
      <div className="world" role="group" aria-label="群岛">
        {[0, 1, 2, 5, 4, 3].map((id, i) => {
          const won = path.best[id];
          return (
            <button
              type="button"
              className={`pin ${won ? 'flagged' : locked(id) ? 'sealed' : ''}`}
              key={id}
              style={{ '--x': [16.7, 50, 83.3][i % 3] + '%', '--y': i < 3 ? '38%' : '87%' } as CSSProperties}
              onClick={() => setSelected(id)}
              aria-pressed={selected === id}
              aria-label={`第 ${id + 1} 关，${stages[id].name}${locked(id) ? '，未解锁' : won ? '，已通关' : ''}`}
            >
              <span className="pin-id">
                {won ? <Check size={15} /> : locked(id) ? <LockKeyhole size={13} /> : id + 1}
              </span>
              {stages[id].name}
            </button>
          );
        })}
      </div>
      <div className="island-summary">
        <div className="map-meta">
          <div className="mini-foe">
            <Actor unit={selected + 1} />
          </div>
          <div>
            <h3>
              {st.name} <small>· {st.enemy}</small>
            </h3>
            <p>
              {st[lang]}　·　
              {locked(selected)
                ? '先通过第 ' + selected + ' 关'
                : !ready
                  ? '请先安装本作原声'
                  : path.best[selected]
                    ? '最佳 ' + path.best[selected] + ' 回合'
                    : '首次通关 +20 XP'}
            </p>
          </div>
        </div>
        <div className="map-choices">
          <button className="btn" onClick={() => setPreview(true)}>
            <Sparkles size={16} />
            招式预览
          </button>
          <button
            className="btn yellow"
            disabled={busy || locked(selected) || !ready}
            onClick={() => stage(selected)}
          >
            {locked(selected)
              ? '尚未解锁'
              : run && !run.finished
                ? '继续战斗'
                : path.best[selected]
                  ? '再次挑战'
                  : '前往挑战'}
          </button>
        </div>
      </div>
    </Dialog>
  );
}

export function Collection() {
  const { data, lang, cards, open } = useArcade();
  const c = data.profile.paths[lang];
  const [index, select] = useState<number | null>(null);
  const close = () => open(null);
  if (index !== null) {
    const area = stages[index],
      got = !!c.best[index];
    const group = data.groups[lang][index].map((i) => cards.get(i)!);
    return (
      <Dialog title={area.treasure} kind="relic" close={close}>
        <div className={`relic-stage ${area.scene}`}>
          <div className="landscape" />
          <Item id={index} />
        </div>
        <div className="relic-tip">
          <b>{area.name}</b>
          <span>{got ? '最佳 ' + c.best[index] + ' 回合' : '通过第 ' + (index + 1) + ' 关可获得'}</span>
        </div>
        {got && (
          <div className="relic-words">
            {group.map((card) => (
              <WordRow key={card.id} card={card} />
            ))}
          </div>
        )}
        <div className="controls">
          <button onClick={() => select(null)} className="btn sm">
            宝物册
          </button>
          {got ? (
            <PracticeButton cards={group}>重练这组词</PracticeButton>
          ) : (
            <button className="btn sm yellow" onClick={() => open('map')}>
              冒险地图
            </button>
          )}
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog title="宝物册" kind="collection" close={close}>
      <div className="collection-lead">
        <Item id={9} />
        <div>
          <strong>
            {lang === 'ja' ? '日语' : '英语'} · 已收集 {Object.keys(c.best).length} / 6
          </strong>
          <p className="sub">通关后，点宝物就能重听这一岛的台词。</p>
        </div>
      </div>
      <div className="treasure-grid">
        {stages.map((s, i) => (
          <button
            key={i}
            onClick={() => select(i)}
            className={'relic-slot ' + (c.best[i] ? 'collected' : 'missing')}
          >
            <span className="loot-spot">
              <Item id={i} />
            </span>
            <b>{s.treasure}</b>
            <small>{c.best[i] ? s.name : '第 ' + (i + 1) + ' 关解锁'}</small>
          </button>
        ))}
      </div>
      <div className="controls">
        <button className="btn sm" onClick={() => open('map')}>
          <Map size={17} />
          冒险地图
        </button>
        <button className="btn yellow sm" onClick={close}>
          返回
        </button>
      </div>
    </Dialog>
  );
}
