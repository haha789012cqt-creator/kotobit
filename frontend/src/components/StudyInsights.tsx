import {
  ArrowRight, BarChart3, Calendar, CheckCircle2,
  Flame, Settings2, Sparkles, Target,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { PlanEditor } from './PlanEditor';
import { errorMessage, review } from '../lib/api';
import type { Deck, ReviewAnalytics, StudyPlanDetail } from '../lib/api';
import { ErrorNotice, LangBadge, Loading } from './Ui';

export function StudyPlanBanner({
  decks,
  onStartPlan,
  loadingQuiz,
}: {
  decks: Deck[];
  onStartPlan: () => void;
  loadingQuiz: boolean;
}) {
  const [plan, setPlan] = useState<StudyPlanDetail | null>(null);
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    review.plan.get(controller.signal).then(setPlan, () => {});
    return () => controller.abort();
  }, []);

  if (!plan) return null;

  const newPct = Math.min(100, Math.round((plan.today_new_learned / Math.max(1, plan.daily_new_goal)) * 100));
  const reviewed = plan.today_reviewed - plan.today_new_learned;
  const dueRemaining = Math.min(plan.due_count, Math.max(0, plan.daily_review_goal - reviewed));
  const newRemaining = Math.min(plan.active_deck?.new_count ?? Infinity, Math.max(0, plan.daily_new_goal - plan.today_new_learned));
  const available = dueRemaining + newRemaining > 0;
  const revPct = Math.min(100, Math.round((reviewed / Math.max(1, plan.daily_review_goal)) * 100));
  const deckPct = plan.active_deck && plan.active_deck.total_words
    ? Math.round((plan.active_deck.mastered_count / plan.active_deck.total_words) * 100)
    : 0;

  return (
    <section className="card study-plan-card stack">
      <div className="section-row">
        <div className="inline-wrap">
          <span className="plan-icon"><Target size={18} /></span>
          <div>
            <strong>今日学习计划</strong>
            <p className="muted small-copy">
              {plan.active_deck
                ? <>主攻词书：<b>{plan.active_deck.name}</b>（已掌握 {plan.active_deck.mastered_count}/{plan.active_deck.total_words} · {deckPct}%{plan.active_deck.estimated_days_left ? ` · 预计 ${plan.active_deck.estimated_days_left} 天完成` : ''}）</>
                : '尚未选定主攻词书，点右侧「调整计划」选一本开始每日打卡'}
            </p>
          </div>
        </div>
        <div className="inline-wrap">
          <button type="button" className="btn small" onClick={() => setEditing(v => !v)}>
            <Settings2 size={14} />{editing ? '收起设置' : '调整计划'}
          </button>
          <button
            type="button"
            className="btn primary small"
            disabled={loadingQuiz || !available}
            onClick={onStartPlan}
          >
            {available ? '开始今日计划' : '今日计划已收工'} {available && <ArrowRight size={14} />}
          </button>
        </div>
      </div>

      <div className="plan-bars">
        <div className="plan-bar-item">
          <div className="section-row small-copy">
            <span>今日新学目标</span>
            <b>{plan.today_new_learned} / {plan.daily_new_goal} 词</b>
          </div>
          <div className="meter-track"><div className="meter-fill meter-new" style={{ width: `${newPct}%` }} /></div>
        </div>
        <div className="plan-bar-item">
          <div className="section-row small-copy">
            <span>今日旧词复习（已到期 {plan.due_count}）</span>
            <b>{reviewed} / {plan.daily_review_goal} 次</b>
          </div>
          <div className="meter-track"><div className="meter-fill meter-rev" style={{ width: `${revPct}%` }} /></div>
        </div>
      </div>

      {editing && <PlanEditor plan={plan} decks={decks} onSaved={updated => { setPlan(updated); setEditing(false); }} />}
    </section>
  );
}

export function AnalyticsPanel() {
  const [data, setData] = useState<ReviewAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    review.analytics(90, controller.signal).then(
      res => { if (!controller.signal.aborted) { setData(res); setLoading(false); } },
      err => { if (!controller.signal.aborted) { setError(errorMessage(err)); setLoading(false); } },
    );
    return () => controller.abort();
  }, []);

  const cells = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of data?.heatmap ?? []) map.set(d.date, d.count);
    const out: { date: string; count: number; level: number }[] = [];
    if (!data) return out;
    const today = new Date(data.through_date + 'T00:00:00Z');
    for (let i = 89; i >= 0; i--) {
      const d = new Date(today.getTime() - i * 86400_000);
      const iso = d.toISOString().slice(0, 10);
      const count = map.get(iso) ?? 0;
      const level = count === 0 ? 0 : count < 5 ? 1 : count < 15 ? 2 : count < 35 ? 3 : 4;
      out.push({ date: iso, count, level });
    }
    return out;
  }, [data]);

  if (loading) return <div className="card"><Loading label="加载 90 天学习数据…" /></div>;
  if (error || !data) return <ErrorNotice message={error || '无法加载学习统计'} />;

  const { totals, deck_progress } = data;
  return (
    <section className="stack">
      <div className="analytics-kpis">
        <div className="mini-stat accent"><span><Flame size={13} /> 连续打卡</span><strong>{totals.streak} 天</strong></div>
        <div className="mini-stat"><span><CheckCircle2 size={13} /> 90 天留存率</span><strong>{totals.retention_rate.toFixed(0)}%</strong></div>
        <div className="mini-stat"><span><Sparkles size={13} /> 累计掌握</span><strong>{totals.total_mastered} 词</strong></div>
        <div className="mini-stat"><span><BarChart3 size={13} /> 90 天总练习</span><strong>{totals.total_reviews_period} 次</strong></div>
      </div>

      <div className="card heatmap-card stack">
        <div className="section-row">
          <div className="inline-wrap"><Calendar size={16} /><strong>近 90 天学习热力图</strong></div>
          <div className="inline-wrap small-copy muted">
            <span>少</span>
            {[0, 1, 2, 3, 4].map(lv => <i key={lv} className={`hm-cell hm-l${lv}`} />)}
            <span>多</span>
          </div>
        </div>
        <div className="heatmap-grid" aria-label="90 天学习热力图">
          {cells.map(c => (
            <span
              key={c.date}
              className={`hm-cell hm-l${c.level}`}
              title={`${c.date}：复习 ${c.count} 次`}
            />
          ))}
        </div>
      </div>

      <div className="card stack" style={{ padding: 20 }}>
        <div className="section-row">
          <strong>各词库掌握进度</strong>
          <span className="muted small-copy">按活跃学习进度优先排序（已掌握 / 学习中 / 总词数）</span>
        </div>
        <div className="deck-progress-list">
          {deck_progress.map(d => {
            const masteredPct = d.total_words ? Math.round((d.mastered_count / d.total_words) * 100) : 0;
            const learningPct = d.total_words ? Math.round((d.learning_count / d.total_words) * 100) : 0;
            return (
              <div key={d.deck_id} className="deck-prog-row">
                <div className="section-row">
                  <div className="inline-wrap">
                    {d.lang !== 'mixed' && <LangBadge lang={d.lang} />}
                    <strong>{d.name}</strong>
                  </div>
                  <span className="muted small-copy">
                    已掌握 <b>{d.mastered_count}</b> · 学习中 {d.learning_count} / {d.total_words} 词（{masteredPct}%）
                  </span>
                </div>
                <div className="meter-track">
                  <div className="meter-fill meter-mastered" style={{ width: `${masteredPct}%` }} />
                  <div className="meter-fill meter-learning" style={{ width: `${Math.min(100 - masteredPct, learningPct)}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
