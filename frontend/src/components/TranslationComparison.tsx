import { Copy } from 'lucide-react';
import { useState } from 'react';
import type { Lang, Token } from '../lib/api';
import { useApp } from '../lib/settings';
import { InteractiveSentence } from './InteractiveSentence';
import { SpeakButton } from './SpeakButton';
import { WordLookupDrawer } from './WordLookupDrawer';

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* Try the selection-based clipboard on browsers that deny the async API. */ }
  const previous = document.activeElement;
  const field = document.createElement('textarea');
  field.value = text;
  field.readOnly = true;
  field.style.cssText = 'position:fixed;left:0;top:0;opacity:0;pointer-events:none';
  document.body.append(field);
  try {
    field.focus({ preventScroll: true });
    field.select();
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    field.remove();
    if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
  }
}

function CopyTranslation({ text }: { text: string }) {
  const [feedback, setFeedback] = useState('');
  async function copy() {
    const copied = await copyText(text);
    setFeedback(copied ? '译文已复制' : '复制失败，请选中译文手动复制。');
  }
  return <>
    <button type="button" className="btn small" onClick={() => void copy()}><Copy size={15} />复制译文</button>
    <span className="muted small-copy" role="status">{feedback}</span>
  </>;
}

export function TranslationComparison({ source, sourceLang, translation, targetLang, image = false }: {
  source: string; sourceLang?: Lang; translation: string; targetLang?: Lang; image?: boolean;
}) {
  const { hasPerm } = useApp();
  const canRead = hasPerm('vocab.read');
  const [lookup, setLookup] = useState<{ lang: Lang; token: Token }>();
  const sections = [
    { title: image ? '识别原文' : '原文', text: source, lang: sourceLang, isTranslation: false },
    { title: '译文', text: translation, lang: targetLang, isTranslation: true },
  ];
  return <>
    {sections.map(({ title, text, lang, isTranslation }) => (
      <section className="result-block" key={title} aria-label={title}>
        <div className="section-row">
          <h3>{title}</h3>
          <div className="inline-wrap">
            {canRead && lang && text && <SpeakButton text={text} lang={lang} label={`播放${title}`} />}
            {isTranslation && text && <CopyTranslation key={text} text={text} />}
          </div>
        </div>
        {canRead && lang && text
          ? <InteractiveSentence text={text} lang={lang} onInspectToken={token => setLookup({ lang, token })} />
          : <p className="preserve-lines" lang={lang}>{text || '没有可显示的文字。'}</p>}
      </section>
    ))}
    {canRead && lookup && <WordLookupDrawer key={`${lookup.lang}/${lookup.token.surface}`} lang={lookup.lang}
      token={lookup.token} onClose={() => setLookup(undefined)} />}
  </>;
}
