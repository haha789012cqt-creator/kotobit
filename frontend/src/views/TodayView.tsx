import {
  ArrowRight,
  BookOpen,
  CalendarDays,
  Compass,
  Check,
  ChevronRight,
  Flame,
  Goal,
  Mail,
  MailOpen,
  RefreshCw,
  Settings2,
  Star,
  Sun,
  Radio,
  Trophy,
} from 'lucide-react';
import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { review } from '../lib/api';
import type { StudyJournal } from '../lib/api';
import { readRound, roundKey } from '../lib/reviewResume';
import { useApp } from '../lib/settings';
import { useLoad } from '../lib/ui';
import { PlanEditor } from '../components/PlanEditor';
import { ErrorNotice, Loading, Modal } from '../components/Ui';
import { weekDates } from '../today/travel';
import { Calendar, upcomingToday } from '../today/Forecast';
import { PostPicture } from '../today/PostPicture';
import { scenery } from '../today/scenery';
import '../today/today.css';

const Beacon = lazy(() => import('../today/Beacon'));
const Album = lazy(() => import('../today/Album'));
const weekday = (day: string) => '日一二三四五六'[new Date(day).getUTCDay()];
const dateLabel = (day: string) => `${Number(day.slice(5, 7))} 月 ${Number(day.slice(8))} 日　星期${weekday(day)}`;

function Progress({ data, open }: { data: StudyJournal; open: () => void }) {
  const upcoming = upcomingToday(data);
  const { plan, study_date, week, streak } = data;
  const metrics = [
    ['新学', plan.today_new_learned, plan.daily_new_goal, '词'],
    ['复习', plan.today_reviewed - plan.today_new_learned, plan.daily_review_goal, '次'],
  ] as const;
  return (
    <section className="trip-panel trip-status">
      <header>
        <h2>
          <CalendarDays />
          学习足迹
        </h2>
        <span className="trip-streak">
          <Flame size={17} />
          连续 {streak} 天
        </span>
      </header>
      <ol aria-label="最近七天的不同词数" className="trip-week">
        {weekDates(study_date).map((day, i) => (
          <li
            key={day}
            aria-current={i === 6 ? 'date' : undefined}
            data-active={week[i] > 0}
            title={day + ' · ' + week[i] + ' 词'}
          >
            <span>{i === 6 ? '今天' : '周' + weekday(day)}</span>
            <b aria-label={week[i] + ' 词'}>
              {week[i] >= 5 ? (
                <Star size={18} fill="currentColor" />
              ) : week[i] > 0 ? (
                <Check size={17} />
              ) : (
                Number(day.slice(-2))
              )}
            </b>
          </li>
        ))}
      </ol>
      <div className="trip-goals">
        {metrics.map(([label, value, max, unit]) => (
          <div key={label}>
            <div>
              <span>{label}</span>
              <span>
                <b>{value}</b> / {max} {unit}
              </span>
            </div>
            <progress aria-label={label} value={Math.min(value, max)} max={max} />
          </div>
        ))}
      </div>
      <div className="trip-log">
        <small>
          {plan.due_count ? `已到期 ${plan.due_count} 词` : upcoming ? `${upcoming.at} 有词到期` : '暂无到期词'}
        </small>
        <button className="trip-link" onClick={open}>
          复习日历
          <ChevronRight size={14} />
        </button>
      </div>
    </section>
  );
}

function Mailbox({ data, open }: { data: StudyJournal; open: (day?: string) => void }) {
  const day = data.study_date;
  const have = Math.min(data.week[6], 5);
  const earned = have === 5;
  return (
    <section className="trip-panel trip-mailbox">
      <header>
        <h2>
          <Mail />
          旅行邮局
        </h2>
        <button className="trip-link" onClick={() => open()}>
          明信片册 · {data.card_count} <ChevronRight size={16} />
        </button>
      </header>
      <button className="trip-letter" onClick={() => open(earned ? day : undefined)}>
        <PostPicture day={day} />
        <span className="trip-letter-copy">
          <small>{earned ? '今日来信' : '今日目的地'}</small>
          <strong>{scenery(day).name}</strong>
          <span className="trip-stamps" aria-label={`已集 ${have} / 5 词`}>
            {[1, 2, 3, 4, 5].map((i) => (
              <i key={i} data-on={i <= have}>
                <Star size={14} fill={i <= have ? 'currentColor' : 'none'} />
              </i>
            ))}
          </span>
          {earned ? (
            <b>
              <MailOpen size={15} /> 拆开明信片
            </b>
          ) : (
            <span>再练 {5 - have} 个不同的词就能收信</span>
          )}
        </span>
      </button>
    </section>
  );
}

function Explore({ lang }: { lang: string }) {
  const routes = [
    { title: '记忆灯塔', detail: '看中文回想原词', icon: Compass, art: 'beacon', link: '#today?view=beacon' },
    {
      title: '单词远征',
      detail: '听原声，闯过六座岛',
      icon: Trophy,
      art: 'coast',
      link: '#arcade?mode=quest' + (lang === 'en' ? '&lang=en' : ''),
    },
    {
      title: '原声电台',
      detail: '连播、盲听与跟读',
      icon: Radio,
      art: 'radio',
      link: '#arcade?mode=radio' + (lang === 'en' ? '&lang=en' : ''),
    },
    { title: '阅读与听力', detail: '把学过的词放回故事里', icon: BookOpen, art: 'read', link: '#reading' },
  ];
  return (
    <section className="trip-explore">
      <header>
        <h2>换个玩法</h2>
        <a href="#arcade" className="trip-link">
          进入游戏厅 <ChevronRight size={16} />
        </a>
      </header>
      <div>
        {routes.map(({ title, detail, icon: Icon, art, link }) => (
          <a key={art} href={link}>
            <span className={'trip-tile ' + art} />
            <span>
              <strong>
                <Icon size={17} />
                {title}
              </strong>
              <small>{detail}</small>
            </span>
            <ChevronRight size={18} />
          </a>
        ))}
      </div>
    </section>
  );
}

function Journal({ owner, hash }: { owner: number; hash: string }) {
  const { decks, decksError, refreshCatalog, openPractice } = useApp();
  const loader = useCallback((signal: AbortSignal) => review.journal(owner, signal), [owner]);
  const { data, refresh, error, retry } = useLoad(loader);
  const [checkpoint, setCheckpoint] = useState(() => readRound(owner));
  const [calendar, setCalendar] = useState(false);
  const [edit, setEdit] = useState(false);
  const [album, setAlbum] = useState<string | null>(null);
  const linked = new URLSearchParams(hash.split('?')[1]).get('postcard');
  const current = linked ?? album;
  useEffect(() => {
    function update(event?: StorageEvent) {
      if (event?.key && event.key !== roundKey(owner)) return;
      setCheckpoint(readRound(owner));
      if (!document.hidden && !event) refresh();
    }
    function onReturn() {
      if (!document.hidden) update();
    }
    window.addEventListener('storage', update);
    document.addEventListener('visibilitychange', onReturn);
    return () => {
      window.removeEventListener('storage', update);
      document.removeEventListener('visibilitychange', onReturn);
    };
  }, [owner]);
  useEffect(() => {
    if (!data) return;
    const id = window.setTimeout(refresh, data.expires_in * 1000 + 100);
    return () => window.clearTimeout(id);
  }, [data]);

  if (error) return <ErrorNotice message={error} retry={retry} />;
  if (!data) return <Loading label="正在整理今日词卡…" />;
  const { next_count: count, plan, study_date: today, recovery_ids } = data;
  const upcoming = upcomingToday(data);
  const next = checkpoint?.remaining.length ?? count;
  const reviewing = plan.today_reviewed - plan.today_new_learned;
  const due = Math.min(count, plan.due_count, Math.max(0, plan.daily_review_goal - reviewing));
  const name = plan.active_deck?.name ?? '全部词库';
  const details = checkpoint
    ? checkpoint.pending
      ? '上次评分等待确认'
      : `已完成 ${checkpoint.done} 题`
    : [due > 0 && `复习 ${due} 词`, count > due && `新学 ${count - due} 词`].filter(Boolean).join(' · ');
  const ready = data.week[6] >= 5;
  return (
    <div className="trip">
      <section className="trip-hero" aria-label="今日学习计划">
        <div className="trip-intro">
          <div className="trip-date">
            <Sun size={20} fill="#ffdc50" /> <time dateTime={today}>{dateLabel(today)}</time>
          </div>
          <h1>
            {next ? (
              <>
                {checkpoint ? '还剩' : data.week[6] ? '再练' : '先学'} <em>{next}</em>{' '}
                {checkpoint ? '道题' : '个词'}
              </>
            ) : upcoming && reviewing < plan.daily_review_goal ? (
              '稍后再来'
            ) : plan.today_reviewed ? (
              '今日计划已完成'
            ) : (
              '今天自由练习'
            )}
          </h1>
          <p>
            {next ? (
              <>
                <span title={checkpoint ? undefined : name}>{checkpoint ? '上次练习' : name}</span>
                <i> · </i>
                {details}
              </>
            ) : upcoming ? (
              `${upcoming.at} 开始，今天还有 ${upcoming.remaining} 个词到期。`
            ) : (
              '计划中暂无待学词，可以换本词书或自由练习。'
            )}
          </p>
          <div className="trip-actions">
            {next ? (
              <button
                className="trip-start"
                onClick={() => openPractice({ kind: checkpoint ? 'resume' : 'daily' })}
              >
                {checkpoint ? '继续上次练习' : data.week[6] ? '继续学习' : '开始学习'}
                <ArrowRight size={19} />
              </button>
            ) : ready ? (
              <button className="trip-start" onClick={() => setAlbum(today)}>
                阅读来信
                <MailOpen size={19} />
              </button>
            ) : (
              <a className="trip-start" href="#review">
                自由练习
                <ArrowRight size={19} />
              </a>
            )}
            <button className="trip-edit" onClick={() => setEdit(true)}>
              <Settings2 size={16} />
              调整计划
            </button>
          </div>
        </div>
      </section>
      {recovery_ids.length > 0 && !checkpoint && (
        <section className="trip-recovery">
          <RefreshCw size={19} />
          <span>
            <strong>{recovery_ids.length} 个游戏错词</strong> 可以加入间隔复习
          </span>
          <button className="trip-link" onClick={() => openPractice({ kind: 'recovery' })}>
            复习游戏错词 <ArrowRight size={16} />
          </button>
        </section>
      )}
      <div className="trip-columns">
        <Progress data={data} open={() => setCalendar(true)} />
        <Mailbox data={data} open={(day) => setAlbum(day ?? '')} />
      </div>
      <Explore lang={plan.active_deck?.lang ?? ''} />
      {calendar && <Calendar data={data} resume={!!checkpoint} close={() => setCalendar(false)} />}
      {edit && (
        <Modal title="调整学习计划" onClose={() => setEdit(false)}>
          <p className="muted">
            <Goal size={18} /> 优先复习到期的词，再按计划学新词。每次从首页最多练 5 个词。
          </p>
          {decksError ? (
            <ErrorNotice message={decksError} retry={refreshCatalog} />
          ) : decks ? (
            <PlanEditor
              plan={plan}
              decks={decks}
              onSaved={() => {
                setEdit(false);
                refresh();
              }}
            />
          ) : (
            <Loading />
          )}
        </Modal>
      )}
      {current !== null && (
        <Suspense fallback={<Loading />}>
          <Album
            data={data}
            owner={owner}
            initial={current}
            close={() => {
              setAlbum(null);
              if (linked !== null) window.location.replace('#today');
            }}
          />
        </Suspense>
      )}
    </div>
  );
}

export default function TodayView({ hash }: { hash: string }) {
  const { user } = useApp();
  if (user && new URLSearchParams(hash.split('?')[1]).get('view') === 'beacon') return <Beacon owner={user.id} />;
  return user ? <Journal owner={user.id} hash={hash} /> : null;
}
