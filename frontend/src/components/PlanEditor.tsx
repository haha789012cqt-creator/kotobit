import { useState } from 'react';
import type { FormEvent } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Deck, StudyPlanDetail } from '../lib/api';
import { useApp } from '../lib/settings';
import { groupDecksByCategory } from '../lib/ui';
import { ErrorNotice } from './Ui';

export function PlanEditor({
  plan,
  decks,
  onSaved,
}: {
  plan: StudyPlanDetail;
  decks: Deck[];
  onSaved: (plan: StudyPlanDetail) => void;
}) {
  const { user } = useApp();
  const groups = groupDecksByCategory(decks);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  async function savePlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setSaving(true);
    setError('');
    try {
      onSaved(
        await review.plan.patch({
          expected_user_id: user?.id,
          active_deck_id: String(fields.get('deck')),
          daily_new_goal: Number(fields.get('new')),
          daily_review_goal: Number(fields.get('review')),
        }),
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="plan-edit-form" onSubmit={savePlan}>
      <label className="compact-field">
        <span>主攻词书</span>
        <select className="field" name="deck" defaultValue={plan.active_deck_id}>
          <option value="">全部词库综合复习</option>
          {plan.active_deck && !decks.some((d) => d.id === plan.active_deck_id) && (
            <option value={plan.active_deck_id}>{plan.active_deck.name}</option>
          )}
          {groups.map((g) => (
            <optgroup key={g.category} label={g.label}>
              {g.decks.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}（{d.word_count} 词）
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <label className="compact-field">
        <span>每日新词目标</span>
        <input
          className="field"
          type="number"
          min={1}
          max={200}
          name="new"
          required
          defaultValue={plan.daily_new_goal}
        />
      </label>
      <label className="compact-field">
        <span>每日复习目标</span>
        <input
          className="field"
          type="number"
          min={5}
          max={500}
          name="review"
          required
          defaultValue={plan.daily_review_goal}
        />
      </label>
      <button className="btn primary" disabled={saving}>
        {saving ? '保存中…' : '保存计划'}
      </button>
      {error && <ErrorNotice message={error} />}
    </form>
  );
}
