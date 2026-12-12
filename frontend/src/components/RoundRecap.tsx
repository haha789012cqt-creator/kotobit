import type { QuizCard } from '../lib/api';
import { HistoryButton } from './WordHistory';
import { SpeakButton } from './SpeakButton';

const calendar = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12:false,
});

export function RoundRecap({cards}:{cards:QuizCard[]}) {
  return <details className="trip-recap">
    <summary>本轮词汇 · {cards.length} 词</summary>
    <p className="muted small-copy">下次复习时间按北京时间显示</p>
    {cards.map(word => {
      const state = word.review_state;
      const timestamp = Date.parse(state.due_at);
      const zapped = state.stability === 3650 && state.state === 2;
      return <div key={word.id}>
        <SpeakButton text={word.text} reading={word.reading} lang={word.lang} label={'听读音 ' + word.text} />
        <span><b lang={word.lang}>{word.text}</b><small>{word.meaning_zh}</small></span>
        {zapped ? <small>已标熟</small> : Number.isFinite(timestamp) &&
          <time dateTime={state.due_at}>{calendar.format(timestamp)}</time>}
        <HistoryButton word={word} compact/>
      </div>;
    })}
  </details>;
}
