import { AlarmClock, ArrowRight, CalendarDays, CheckCircle2 } from 'lucide-react';
import { useState } from 'react';
import type { StudyJournal } from '../lib/api';
import { useApp } from '../lib/settings';
import { Modal } from '../components/Ui';
import './forecast.css';

const stamp = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});
const time = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

export function upcomingToday(data: StudyJournal) {
  const schedule = data.book_forecast ?? data.forecast;
  const first = schedule.days[0];
  const remaining = first.ja + first.en - schedule.due_now;
  return remaining && schedule.next_due_at ? { remaining, at: time.format(new Date(schedule.next_due_at)) } : null;
}

export function Calendar({ data, resume, close }: { data: StudyJournal; resume: boolean; close: () => void }) {
  const { openPractice } = useApp();
  const [showAll, setAll] = useState(false);
  const [index, setIndex] = useState(0);
  const book = showAll ? null : data.book_forecast;
  const { days, due_now, next_due_at } = book ?? data.forecast;
  const scale = Math.max(1, ...days.map((day) => day.en + day.ja));
  const selected = days[index];
  const later = days[0].ja + days[0].en - due_now;
  return (
    <Modal title="复习日历" onClose={close}>
      <div className="schedule">
        {data.book_forecast && (
          <div className="segments" role="group" aria-label="复习范围">
            <button aria-pressed={!showAll} onClick={() => setAll(false)}>
              主攻词书
            </button>
            <button aria-pressed={showAll} onClick={() => setAll(true)}>
              全部词库
            </button>
          </div>
        )}
        {book && <p className="muted">{data.plan.active_deck?.name}</p>}
        <div className="schedule-now" aria-live="polite">
          <strong>
            <AlarmClock size={18} />
            现在可复习 {due_now} 词
          </strong>
          {later > 0 && <span>今天稍后还有 {later} 词</span>}
        </div>
        <div className="schedule-days" role="group" aria-label="未来七天">
          {days.map(({ day, ja, en }, i) => (
            <button key={day} type="button" aria-pressed={i === index} onClick={() => setIndex(i)}>
              <b>{ja + en}</b>
              <span className="schedule-stack">
                <i style={{ height: (ja / scale) * 100 + '%' }} />
                <i style={{ height: (en / scale) * 100 + '%' }} />
              </span>
              <span>{i === 0 ? '今天' : i === 1 ? '明天' : day.slice(5).replace('-', '/')}</span>
            </button>
          ))}
        </div>
        <div className="schedule-info" aria-live="polite">
          <strong>
            {index === 0 ? '今天' : index === 1 ? '明天' : selected.day.slice(5).replace('-', '/')} ·{' '}
            {selected.en + selected.ja} 词
          </strong>
          <span>日语 {selected.ja}</span>
          <span>英语 {selected.en}</span>
        </div>
        <p className="schedule-next">
          {next_due_at ? (
            <>
              <CalendarDays size={16} />
              下次到期 <time dateTime={next_due_at}>{stamp.format(new Date(next_due_at))}</time>
            </>
          ) : (
            <>
              <CheckCircle2 size={17} />
              未来七天没有新的到期安排
            </>
          )}
        </p>
        <p className="muted small-copy">
          按北京时间统计，今天包含逾期的词。每次评分后，之后的安排会随记忆情况调整。
        </p>
        {resume ? (
          <>
            <p>还有一轮未完成，先继续上次的练习。</p>
            <button className="btn primary" onClick={() => openPractice({ kind: 'resume' })}>
              继续上次练习
              <ArrowRight size={16} />
            </button>
          </>
        ) : (
          <button
            className="btn primary"
            disabled={!due_now}
            onClick={() => openPractice({ kind: 'due', deck: book ? data.plan.active_deck_id : '' })}
          >
            {due_now ? '只复习到期词' : '当前没有到期词'}
            <ArrowRight size={16} />
          </button>
        )}
      </div>
    </Modal>
  );
}
