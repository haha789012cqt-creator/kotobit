import {
  AlertTriangle, ArrowRight, BarChart3, BookOpenText, Calendar, CheckCircle2,
  Flame, Settings2, Sparkles, Target, Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Deck, Lang, ReviewAnalytics, StudyPlanDetail, Word } from '../lib/api';
import { decksForLang, groupDecksByCategory } from '../lib/ui';
import { SpeakButton } from './SpeakButton';
import { Empty, ErrorNotice, LangBadge, Loading } from './Ui';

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
  const [deckId, setDeckId] = useState('');
  const [newGoal, setNewGoal] = useState(20);
  const [revGoal, setRevGoal] = useState(40);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const loadPlan = useCallback(async () => {
    try {
      const res = await review.plan.get();
      setPlan(res);
      setDeckId(res.active_deck_id);
      setNewGoal(res.daily_new_goal);
      setRevGoal(res.daily_review_goal);
    } catch { /* ignore if not ready */ }
  }, []);

  useEffect(() => { void loadPlan(); }, [loadPlan]);

  async function savePlan(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const updated = await review.plan.patch({
        active_deck_id: deckId,
        daily_new_goal: newGoal,
        daily_review_goal: revGoal,
      });
      setPlan(updated);
      setEditing(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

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
  const groups = groupDecksByCategory(decks);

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

      {editing && (
        <form className="plan-edit-form" onSubmit={savePlan}>
          <label className="compact-field">
            <span>主攻词书</span>
            <select className="field" value={deckId} onChange={e => setDeckId(e.target.value)}>
              <option value="">全部词库综合复习</option>
              {groups.map(g => (
                <optgroup key={g.category} label={g.label}>
                  {g.decks.map(d => <option key={d.id} value={d.id}>{d.name}（{d.word_count} 词）</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          <label className="compact-field">
            <span>每日新词目标</span>
            <input className="field" type="number" min={1} max={200} value={newGoal} onChange={e => setNewGoal(Number(e.target.value) || 20)} />
          </label>
          <label className="compact-field">
            <span>每日复习目标</span>
            <input className="field" type="number" min={5} max={500} value={revGoal} onChange={e => setRevGoal(Number(e.target.value) || 40)} />
          </label>
          <button className="btn primary" disabled={saving}>{saving ? '保存中…' : '保存计划'}</button>
          {error && <ErrorNotice message={error} />}
        </form>
      )}
    </section>
  );
}

export function MistakeBookPanel({
  decks,
  canGenerateReading,
  onStartMistakeDrill,
}: {
  decks: Deck[];
  canGenerateReading: boolean;
  onStartMistakeDrill: (wordIds: number[]) => void;
}) {
  const [lang, setLang] = useState<Lang | ''>('');
  const [deckId, setDeckId] = useState('');
  const [items, setItems] = useState<Word[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [zappingId, setZappingId] = useState<number | null>(null);

  const loadMistakes = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const page = await review.mistakes({ lang: lang || undefined, deck_id: deckId || undefined, limit: 50 });
      setItems(page.items);
      setTotal(page.total);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [lang, deckId]);

  useEffect(() => { void loadMistakes(); }, [loadMistakes]);

  async function zapWord(wordId: number) {
    setZappingId(wordId);
    try {
      await review.master(wordId);
      setItems(prev => prev.filter(w => w.id !== wordId));
      setTotal(n => Math.max(0, n - 1));
    } finally {
      setZappingId(null);
    }
  }

  function sendToReading() {
    const targetLang: Lang = lang || (items[0]?.lang ?? 'ja');
    const sameLang = items.filter(w => w.lang === targetLang).slice(0, 10);
    if (sameLang.length < 4) return;
    sessionStorage.setItem('kotobit_reading_mistake_words', JSON.stringify({
      lang: targetLang,
      word_ids: sameLang.map(w => w.id),
      words: sameLang.map(w => w.text),
    }));
    window.location.hash = '#reading';
  }

  const matchingDecks = decksForLang(decks, lang);
  const readingCandidatesCount = items.filter(w => w.lang === (lang || items[0]?.lang)).length;

  return (
    <section className="stack">
      <div className="card mistake-toolbar">
        <div className="inline-wrap">
          <div className="segments">
            {([['', '全部语言'], ['ja', '日语 JA'], ['en', '英语 EN']] as const).map(([id, label]) => (
              <button key={id} type="button" aria-pressed={lang === id} onClick={() => { setLang(id); setDeckId(''); }}>{label}</button>
            ))}
          </div>
          <select className="field" style={{ maxWidth: 240 }} value={deckId} onChange={e => setDeckId(e.target.value)}>
            <option value="">全部词库</option>
            {groupDecksByCategory(matchingDecks).map(g => (
              <optgroup key={g.category} label={g.label}>
                {g.decks.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
              </optgroup>
            ))}
          </select>
        </div>

        {!!items.length && (
          <div className="inline-wrap">
            <button type="button" className="btn primary small" onClick={() => onStartMistakeDrill(items.slice(0, 20).map(w => w.id))}>
              <AlertTriangle size={14} /> 错词专项特训（{Math.min(items.length, 20)} 词）
            </button>
            {canGenerateReading && readingCandidatesCount >= 4 && (
              <button type="button" className="btn small" onClick={sendToReading}>
                <BookOpenText size={14} /> 用错词生成定制阅读
              </button>
            )}
          </div>
        )}
      </div>

      {error ? (
        <ErrorNotice message={error} retry={() => void loadMistakes()} />
      ) : loading ? (
        <div className="card"><Loading label="正在整理顽固错题本…" /></div>
      ) : !items.length ? (
        <div className="card">
          <Empty
            title="太棒了，当前没有顽固错词！"
            description="在刷题或闪卡中答错（遗忘）过的词汇会自动汇入这里，方便你集中回炉攻克或一键生成定制阅读。"
          />
        </div>
      ) : (
        <div className="card mistake-list">
          <div className="section-row" style={{ marginBottom: 12 }}>
            <div className="inline-wrap">
              <AlertTriangle size={16} color="#d97706" />
              <strong>顽固错题本（共 {total} 词，按遗忘次数倒序）</strong>
            </div>
            <span className="muted small-copy">攻克后可点「⚡ 已掌握」移出错题本</span>
          </div>
          <div className="mistake-grid">
            {items.map(w => (
              <div key={w.id} className="mistake-item">
                <div className="section-row">
                  <div className="inline-wrap">
                    <LangBadge lang={w.lang} />
                    <strong lang={w.lang}>{w.text}</strong>
                    {w.reading && <span className="muted small-copy" lang={w.lang}>{w.reading}</span>}
                  </div>
                  <span className="badge scene-drama">错 {w.review_state.lapses} 次</span>
                </div>
                <p className="small-copy">{w.meaning_zh}</p>
                <div className="section-row">
                  <SpeakButton text={w.text} lang={w.lang} reading={w.reading} />
                  <button
                    type="button"
                    className="btn small"
                    disabled={zappingId === w.id}
                    onClick={() => void zapWord(w.id)}
                  >
                    <Zap size={13} /> 已掌握
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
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
