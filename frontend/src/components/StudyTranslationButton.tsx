import { Languages } from 'lucide-react';
import { useApp } from '../lib/settings';
import type { StudyTranslationDraft } from '../lib/settings';

export function StudyTranslationButton({ text, sources, origin = {}, recording }: {
  text: string; sources: unknown[]; origin?: StudyTranslationDraft['origin']; recording?: StudyTranslationDraft['recording'];
}) {
  const { hasPerm, openStudyTranslation } = useApp();
  if (!hasPerm('ai.translate') || !text.trim()) return null;
  function open() {
    const labels = [...new Set(sources.filter((v): v is string => typeof v === 'string').map(v => v.trim()).filter(Boolean))];
    const source = labels.filter(v => !labels.some(other => other !== v && other.includes(v))).join(' · ');
    const back = origin.word?.includes(text.trim()) ? { deck: origin.deck } : origin;
    openStudyTranslation({ text, context: [...source].slice(0, 240).join(''), origin: back, recording });
  }
  return <button type="button" className="text-btn small-copy" onClick={open}>
    <Languages size={14} />带到翻译工作台
  </button>;
}
