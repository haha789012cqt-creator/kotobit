import {
  ArrowRight,
  BookMarked,
  CalendarDays,
  Check,
  ChevronRight,
  Clock3,
  Gamepad2,
  Headphones,
  Heart,
  Map,
  Music2,
  Radio,
  ShieldCheck,
  Sparkles,
  Star,
  Trophy,
  Zap,
} from 'lucide-react';
import { useState } from 'react';
import { Actor, Item } from './Arena';
import { Dialog, PracticeButton, WordRow } from './Controls';
import { stages, modes, rank, useArcade } from './model';
import { dailyCards, unique } from './practice';

const skills = [
  ['星火连击', '连对三题，第三次攻击的伤害翻倍。', Zap],
  ['星光护盾', '每场抵挡一次伤害，升级当场生效。', ShieldCheck],
  ['治愈药水', '每场可使用一瓶药水，恢复 40 点生命。', Heart],
  ['闪耀星火', '三连击的伤害从 40 提升至 50。', Sparkles],
  ['勇气之心', '生命上限提升至 120。', Heart],
] as const;
const games = [
  ['match', '配对单词和中文释义'],
  ['order', '把打乱的台词拼回原句'],
  ['dash', '30 秒内，看看能答对几题'],
] as const;

export function Lobby() {
  const { lang, deck, data, open, practice, busy, stage } = useArcade();
  const p = data.profile,
    path = p.paths[lang],
    run = path.runs[path.current];
  const next = run?.finished && run.result === 'win' && path.current < 5 ? path.current + 1 : path.current;
  const available = data.groups[lang][next].length > 0;
  const miss = deck.filter((w) => p.missed.includes(w.id));

  const done = p.history.some(
    (rec) =>
      rec.mode === 'listen' &&
      rec.lang === lang &&
      new Date(rec.at).toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }) === p.day,
  );
  const ready = unique(deck, 'meaning').length >= 5;
  return (
    <>
      <section className="hero" aria-label="每日挑战">
        <div className="hero-copy">
          <span className="hero-label">
            <Star size={17} fill="currentColor" />
            每日挑战
          </span>
          <h1 className="hero-title">
            听音快车
            <Music2 className="hero-music" size={46} strokeWidth={3} />
          </h1>
          <p>听{lang === 'ja' ? '日语动画' : '英语电影'}原声，选出正确的中文意思。</p>
          <div className="hero-actions">
            <button className="btn yellow cta" disabled={!ready || busy} onClick={() => practice('listen')}>
              {done ? '再来一局' : '开始挑战'}
            </button>
            <span className="hero-time">
              <Clock3 size={16} />5 题 · 约 2 分钟
            </span>
          </div>
        </div>
      </section>
      <section className="quest-banner">
        <div className={'tiny-duo ' + stages[next].scene}>
          <div className="landscape" />
          <Actor unit={0} />
          <Actor unit={next + 1} />
        </div>
        <div className="grow">
          <h2>单词远征</h2>
          <p>
            {stages[next].name} · 已通关 {Object.keys(path.best).length} / 6
          </p>
        </div>
        <button className="map-link" aria-label="冒险地图" onClick={() => open('map')}>
          <Map size={18} />
          <span>冒险地图</span>
        </button>
        <button className="btn yellow" disabled={!available || busy} onClick={() => stage(next)}>
          {run ? (run.finished && run.result === 'loss' ? '重新挑战' : '继续远征') : '开始远征'}
          <ArrowRight size={18} />
        </button>
      </section>
      {!available && (
        <p className="notice">请先在词库管理安装{lang === 'ja' ? '《こうしす！》' : '英语电影原声'}完整素材包。</p>
      )}
      <div className="rail free-head">
        <h2>
          <Gamepad2 size={30} strokeWidth={2.3} />
          自由练习
        </h2>
        <div className="row">
          <a className="radio-entry" href={lang === 'ja' ? '#arcade?mode=radio' : '#arcade?mode=radio&lang=en'}>
            <Radio size={19} />
            原声电台
          </a>
          <button className="link" onClick={() => open('history')}>
            <Trophy size={18} />
            我的战绩
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div className="gallery">
        {games.map(([mode, desc]) => (
          <button
            className={'game-card ' + mode}
            key={mode}
            disabled={busy || !ready || (mode === 'order' && deck.filter((w) => w.parts.length).length < 3)}
            onClick={() => practice(mode)}
          >
            <span className={'art ' + mode} />
            <span className="card-copy">
              <span>
                <strong>{modes[mode]}</strong>
                <small>{desc}</small>
              </span>
              <span className="go">
                <ArrowRight size={21} />
              </span>
            </span>
          </button>
        ))}
      </div>
      {miss.length > 0 && (
        <div className="review-strip">
          <BookMarked size={20} />
          <b>{miss.length} 个错词待复习</b>
          <button className="link" onClick={() => open('book')}>
            去复习
            <ArrowRight size={16} />
          </button>
        </div>
      )}
    </>
  );
}

export function Growth() {
  const { data, open } = useArcade();
  const { xp } = data.profile,
    r = rank(xp, data.levels);
  return (
    <Dialog title="成长手册" kind="growth" close={() => open(null)}>
      <div className="growth-head">
        <Actor unit={0} />
        <div className="grow">
          <strong>Lv.{r.level}　比特猫</strong>
          <div className="xp-track">
            <i style={{ width: (100 * r.progress) / r.goal + '%' }} />
          </div>
          <small>
            已获 {xp} XP · 距下一级 {r.goal - r.progress} XP
          </small>
        </div>
      </div>
      <p className="sub">
        五种玩法、两种语言共用经验。每个词每天首次答对 +10 XP，首次纠错额外 +5 XP，每关首次通关 +20 XP。
      </p>
      {skills.map(([title, description, Icon], i) => (
        <div key={title} className={'unlock ' + (r.level > i ? 'got' : '')}>
          <div className="ability">
            <Icon size={21} />
          </div>
          <div className="grow">
            <strong>
              Lv.{i + 1}　{title}
            </strong>
            <p>{description}</p>
          </div>
          <span>{r.level > i ? <Check size={18} /> : data.levels[i] + ' XP'}</span>
        </div>
      ))}
      <div className="controls">
        <button className="btn sm" onClick={() => open('history')}>
          我的战绩
        </button>
        <button className="btn yellow sm" onClick={() => open(null)}>
          继续学习
        </button>
      </div>
    </Dialog>
  );
}

export function WordBook({ full = false }: { full?: boolean }) {
  const { data, deck, open } = useArcade();
  const [tab, setTab] = useState(full ? 'all' : 'missed');
  const [search, setSearch] = useState('');
  const missed = deck.filter((c) => data.profile.missed.includes(c.id)),
    saved = deck.filter((c) => c.saved);
  const rows = tab === 'missed' ? missed : tab === 'saved' ? saved : deck;
  const query = search.trim().toLowerCase();
  const visible = rows.filter(
    (c) => !query || [c.text, c.yomi, c.meaning, c.zh, c.line].some((v) => v.toLowerCase().includes(query)),
  );
  const tabs = [
    ['missed', '待复习', missed.length],
    ['saved', '已收藏', saved.length],
    ['all', '全部', deck.length],
  ];
  return (
    <Dialog title="原声词卡与错词" kind="book" close={() => open(null)}>
      <div className="pills">
        {tabs.map(([id, name, total]) => (
          <button
            key={id}
            className={tab === id ? 'on' : ''}
            aria-pressed={tab === id}
            onClick={() => {
              setSearch('');
              setTab(String(id));
            }}
          >
            {name} {total}
          </button>
        ))}
      </div>
      <input
        type="search"
        className="field"
        placeholder="搜索单词、释义或台词"
        aria-label="搜索原声词卡"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      <div className="relic-words">
        {visible.length ? (
          visible.map((w) => <WordRow key={w.id} card={w} />)
        ) : (
          <p className="sub">
            {query
              ? '没有匹配的词。'
              : tab === 'saved'
                ? '点词卡旁的收藏按钮，保存在你的个人生词本。'
                : '暂时没有错词，完成游戏后可以回到这里巩固。'}
          </p>
        )}
      </div>
      <div className="controls">
        <PracticeButton cards={visible.slice(0, 15)}>
          {visible.length > 15 ? '复习前 15 词' : '听音复习'}
        </PracticeButton>
      </div>
    </Dialog>
  );
}

export function Goals() {
  const { data, play, deck, busy, open } = useArcade();
  const n = deck.filter((c) => data.profile.seen.includes(c.id)).length;
  return (
    <Dialog title="今日游戏目标" kind="goals" close={() => open(null)}>
      <p className="sub">今天练过 {n} 个不同的词。每天北京时间零点重新计数。</p>
      <div className="controls">
        {[3, 5, 8, 12].map((goal) => (
          <button
            className={'btn sm ' + (goal === data.profile.goal ? 'yellow' : '')}
            key={goal}
            disabled={busy}
            onClick={() => play({ action: 'goal', goal }, () => open(null))}
          >
            {goal} 词
          </button>
        ))}
      </div>
      <h3>今日词卡</h3>
      {dailyCards(deck, data.profile.day).map((card) => (
        <WordRow key={card.id} card={card} />
      ))}
    </Dialog>
  );
}
export function History() {
  const { data, lang, open } = useArcade();
  const history = data.profile.history.filter((r) => r.lang === lang);
  return (
    <Dialog title="我的战绩" kind="history" close={() => open(null)}>
      {history.length ? (
        history.slice(0, 30).map((row, i) => (
          <div key={i} className="list-row">
            <div className="grow">
              <strong>
                {row.stage === null ? modes[row.mode] : stages[row.stage].name + (row.win ? ' · 胜利' : ' · 撤退')}
              </strong>
              <div className="sub">
                {new Date(row.at).toLocaleString('zh-CN', {
                  month: 'numeric',
                  day: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </div>
            </div>
            <strong>
              {row.right} / {row.total}
            </strong>
            <span className="count">+{row.xp} XP</span>
          </div>
        ))
      ) : (
        <p>完成一局游戏，就能在这里看到得分和记录。</p>
      )}
    </Dialog>
  );
}

export function Rules() {
  const { open } = useArcade();
  return (
    <Dialog title="游戏玩法与素材" kind="rules" close={() => open(null)}>
      <div className="explain">
        <h3>
          <Item id={8} /> 单词远征
        </h3>
        <p>
          在冒险地图里预览六座岛的招式。每答对一题造成 20
          点伤害，每连续答对三题触发暴击。通关后可从宝物册回听本岛台词。
        </p>
        <p>答错时怪物会反击。如果战斗还在继续，隔两题会换个问法重考错词。答对错词可恢复 20 点生命。</p>
        <h3>
          <Headphones size={18} /> 听音快车与自由练习
        </h3>
        <p>
          听对白选中文、配对词义、按原声拼句，或在 30
          秒内尽量多答对几题。远征每步自动保存，其他游戏在本局结束时记录战绩。
        </p>
        <p>游戏经验和错词按账号保存。正式复习的间隔由「刷题复习」中的评分决定。</p>
        <h3>
          <CalendarDays size={18} /> 原片署名
        </h3>
        <p>
          《こうしす！》© OPAP-JP contributors，CC BY 4.0。Tears of Steel © Blender Foundation，CC BY 3.0。Elephants
          Dream © Blender Foundation / Netherlands Media Art Institute，CC BY
          2.5。片段经节选、转码并配中译。点原片下的「词卡与素材来源」查看逐段署名和许可。
        </p>
      </div>
      <div className="controls">
        <button className="btn yellow" onClick={() => open('growth')}>
          <Sparkles size={18} />
          成长手册
        </button>
      </div>
    </Dialog>
  );
}
