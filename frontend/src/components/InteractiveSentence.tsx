import { useCallback, useId } from 'react';
import { nlp } from '../lib/api';
import type { Lang, Token } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp, useAudio } from '../lib/settings';
import { useLoad } from '../lib/ui';

const fallbackTokens = (text: string, lang: Lang): Token[] => (text.match(lang === 'ja'
  ? /[\p{Script=Han}々]+|[\p{Script=Hiragana}]+|[\p{Script=Katakana}ー]+|[a-zA-Z\d]+|\s+|./gu
  : /[\p{L}\p{N}]+(?:['’\-][\p{L}\p{N}]+)*|\s+|./gu) ?? []).map(surface => ({ surface, reading: '', lemma: '', pos: '', is_word: /[\p{L}\p{N}]/u.test(surface), has_kanji: false }));

export function InteractiveSentence({ text, lang, showFurigana, className = '' }: { text: string; lang: Lang; showFurigana?: boolean; className?: string }) {
  const { settings } = useApp();
  const instance = useId();
  const load = useCallback(async () => {
    const characters = [...text];
    const chunks = [];
    for (let start = 0; start < characters.length; start += 5000) chunks.push(characters.slice(start, start + 5000).join(''));
    return (await Promise.all(chunks.map(chunk => chunk.trim() ? nlp.analyzeText(chunk, lang) : { tokens: fallbackTokens(chunk, lang) }))).flatMap(chunk => chunk.tokens);
  }, [text, lang]);
  const result = useLoad(load);
  const { currentlyPlayingKey, loadingKey } = useAudio();
  const tokens = result.data?.length ? result.data : fallbackTokens(text, lang);
  const furigana = (showFurigana ?? settings.furigana) && lang === 'ja';
  return <span className={`interactive-sentence interactive-${lang} ${className}`} lang={lang}>
    {tokens.map((token, index) => {
      if (!token.is_word) return <span key={index}>{token.surface}</span>;
      const key = `${instance}:${lang}:${text}:${index}`;
      const active = key === currentlyPlayingKey || key === loadingKey;
      const tooltip = [token.reading, token.lemma !== token.surface ? token.lemma : ''].filter(Boolean).join(' · ');
      return <button type="button" key={index} className={`token${active ? ' token-active' : ''}`} title={tooltip || undefined}
        aria-label={`朗读 ${token.surface}`} onClick={() => {
          if (active) { audio.stop(); return; }
          void audio.playText(token.surface, lang, { key, rate: settings.rate, voice: settings.voices[lang] || undefined });
        }}>{furigana && token.has_kanji && token.reading ? <ruby>{token.surface}<rt>{token.reading}</rt></ruby> : token.surface}</button>;
    })}
  </span>;
}
