import { Bookmark, Check, LoaderCircle } from 'lucide-react';
import { useState } from 'react';
import { errorMessage, words } from '../lib/api';
import type { VocabItem } from '../lib/api';
import { useApp } from '../lib/settings';
import { findExactWord } from '../lib/ui';
import { InteractiveSentence } from './InteractiveSentence';
import { SpeakButton } from './SpeakButton';
import { LangBadge } from './Ui';

export function VocabSaveCard({ item }: { item: VocabItem }) {
  const { saved, markSaved, refreshCatalog, user, hasPerm } = useApp();
  const personalDeckId = user?.personal_deck_id;
  const canWrite = hasPerm('vocab.write');
  const key = JSON.stringify([item.lang, item.text.trim()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const isSaved = saved.has(key);

  async function save() {
    if (!canWrite) return;
    setBusy(true); setError('');
    try {
      const existing = await findExactWord(item.lang, item.text);
      if (!personalDeckId || !existing?.deck_ids.includes(personalDeckId)) {
        const { lang, text, reading, pitch_or_pos, meaning_zh, register_tag, meaning_en, notes, tags } = existing ?? { ...item, meaning_en: '', notes: '', tags: [] };
        const sentence = item.example_sentence.trim();
        const translation = item.example_translation_zh.trim();
        await words.create({
          lang, text, reading, pitch_or_pos, meaning_zh, register_tag, meaning_en, notes, tags,
          deck_id: personalDeckId ?? undefined,
          example: sentence && translation && !existing?.examples.some(example => example.sentence === sentence)
            ? { sentence, translation_zh: translation, source_type: 'ai', source_title: 'AI 工作台' } : undefined,
        });
      }
      markSaved(key); refreshCatalog();
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }

  return (
    <article className="card save-card">
      <div className="section-row">
        <div className="inline-wrap">
          <LangBadge lang={item.lang} />
          <strong lang={item.lang}>{item.text}</strong>
          <SpeakButton text={item.text} lang={item.lang} reading={item.reading} />
        </div>
      </div>
      <p className="muted small-copy">{[item.reading, item.pitch_or_pos].filter(Boolean).join(' · ')}</p>
      <p>{item.meaning_zh}</p>
      {item.example_sentence && (
        <div className="save-example">
          <InteractiveSentence text={item.example_sentence} lang={item.lang} />
          <p className="muted small-copy">{item.example_translation_zh}</p>
        </div>
      )}
      {canWrite && (
        <button className="btn small" disabled={busy || isSaved} onClick={() => void save()}>
          {busy ? <LoaderCircle size={15} className="spinner" /> : isSaved ? <Check size={15} /> : <Bookmark size={15} />}
          {isSaved ? '已收藏' : busy ? '正在收藏…' : '收藏到生词本'}
        </button>
      )}
      {error && <p className="error-copy" role="alert">{error}</p>}
    </article>
  );
}
