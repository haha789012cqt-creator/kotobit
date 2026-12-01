import { Bookmark, BookmarkCheck, RotateCcw, X, Zap } from 'lucide-react';
import { useEffect, useState } from 'react';
import { errorMessage, review, words } from '../lib/api';
import type { Lang, MasteryStatus, Token, WordLookupResult } from '../lib/api';
import { useApp } from '../lib/settings';
import { SpeakButton } from './SpeakButton';
import { LangBadge } from './Ui';

export function WordLookupDrawer({
  lang,
  token,
  onClose,
  onMasteryChanged,
}: {
  lang: Lang;
  token: Token | null;
  onClose: () => void;
  onMasteryChanged?: (terms: string[], status: MasteryStatus) => void;
}) {
  const { hasPerm } = useApp();
  const [data, setData] = useState<WordLookupResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) { setData(null); return; }
    const controller = new AbortController();
    setLoading(true);
    setError('');
    words.lookup(
      { lang, q: token.surface, lemma: token.lemma && token.lemma !== token.surface ? token.lemma : undefined },
      controller.signal,
    ).then(
      res => { if (!controller.signal.aborted) { setData(res); setLoading(false); } },
      err => { if (!controller.signal.aborted) { setError(errorMessage(err)); setLoading(false); } },
    );
    return () => controller.abort();
  }, [lang, token]);

  useEffect(() => {
    if (!token) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [token, onClose]);

  if (!token) return null;

  const word = data?.word ?? null;
  const headword = word?.text ?? token.surface;
  const reading = word?.reading || (headword === token.surface ? token.reading : '');
  const st = word?.review_state;
  const isMastered = Boolean(st && st.state === 2 && st.stability >= 21);

  async function toggleSave() {
    if (!word || busy) return;
    setBusy(true);
    try {
      const res = data?.in_saved_deck ? await words.unsave(word.id) : await words.save(word.id);
      setData(prev => (prev ? { ...prev, in_saved_deck: res.saved } : prev));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggleMaster() {
    if (!word || busy || !hasPerm('review.use')) return;
    setBusy(true);
    try {
      const nextState = isMastered ? await review.unmaster(word.id) : await review.master(word.id);
      setData(prev => (prev && prev.word ? { ...prev, word: { ...prev.word, review_state: nextState } } : prev));
      const nextStatus: MasteryStatus = nextState.state === 2 && nextState.stability >= 21 ? 'mastered' : nextState.state > 0 ? 'learning' : 'new';
      const terms = [token!.surface, token!.lemma, word.text].filter(Boolean);
      onMasteryChanged?.(terms, nextStatus);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function inspectCandidate(text: string) {
    setLoading(true);
    setError('');
    try {
      const res = await words.lookup({ lang, q: text });
      setData(res);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <aside className="lookup-drawer" role="dialog" aria-label="点词查词典">
      <div className="lookup-head">
        <div className="inline-wrap">
          <LangBadge lang={lang} />
          <strong className="lookup-surface" lang={lang}>{headword}</strong>
          {reading && (
            <span className="muted small-copy" lang={lang}>{reading}</span>
          )}
          {word?.pitch_or_pos && <span className="badge neutral">{word.pitch_or_pos}</span>}
          <SpeakButton text={headword} lang={lang} reading={reading} />
        </div>
        <button type="button" className="icon-btn" aria-label="关闭词典" onClick={onClose}><X size={16} /></button>
      </div>

      {loading ? (
        <p className="muted small-copy">正在查询本地词库…</p>
      ) : error ? (
        <p className="small-copy" style={{ color: '#b42318' }}>{error}</p>
      ) : word ? (
        <div className="lookup-body">
          <p className="lookup-meaning">{word.meaning_zh}</p>
          {word.examples[0] && (
            <div className="lookup-example">
              <p lang={lang}>{word.examples[0].sentence}</p>
              <span className="muted small-copy">{word.examples[0].translation_zh}</span>
            </div>
          )}
          <div className="inline-wrap lookup-actions">
            <button type="button" className={`btn small ${data?.in_saved_deck ? 'primary' : ''}`} disabled={busy} onClick={() => void toggleSave()}>
              {data?.in_saved_deck ? <><BookmarkCheck size={14} />已在生词本</> : <><Bookmark size={14} />收入生词本</>}
            </button>
            {hasPerm('review.use') && (
              <button type="button" className={`btn small ${isMastered ? 'btn-mastered' : ''}`} disabled={busy} onClick={() => void toggleMaster()}>
                {isMastered ? <><RotateCcw size={14} />已熟识（点击恢复）</> : <><Zap size={14} />斩词标熟</>}
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="lookup-body">
          <p className="muted small-copy">
            本地词库暂未收录「<b lang={lang}>{token.surface}</b>」{token.lemma && token.lemma !== token.surface ? `（原型：${token.lemma}）` : ''}。
          </p>
          {!!data?.candidates.length && (
            <div className="lookup-candidates">
              <span className="muted small-copy">相近词条：</span>
              <div className="inline-wrap">
                {data.candidates.map(c => (
                  <button key={c.id} type="button" className="btn small" onClick={() => void inspectCandidate(c.text)}>
                    <span lang={lang}>{c.text}</span>
                    <small className="muted">{c.meaning_zh.slice(0, 14)}</small>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
