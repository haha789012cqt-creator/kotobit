import { Bookmark, BookmarkCheck, RotateCcw, X, Zap } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ApiError, errorMessage, review, words } from '../lib/api';
import type { Lang, MasteryStatus, Token, WordLookupResult, WordSummary } from '../lib/api';
import { useApp } from '../lib/settings';
import { SpeakButton } from './SpeakButton';
import { LangBadge } from './Ui';
import { OfflineDefinition } from './OfflineDefinition';
import { DictionaryCredit } from './DictionaryCredit';

interface Props {
  lang: Lang; token: Token | null; onClose: () => void;
  onMasteryChanged?: (terms: string[], status: MasteryStatus) => void;
}

export function WordLookupDrawer(props: Props) {
  const { user, hasPerm } = useApp();
  if (!user || !props.token || !hasPerm('vocab.read')) return null;
  const token = props.token;
  return <LookupSession key={JSON.stringify([user.id, props.lang, token.surface, token.lemma, token.reading])}
    {...props} token={token} owner={user.id} personalDeck={user.personal_deck_id} />;
}

type SessionProps = Omit<Props,'token'> & { token: Token; owner: number; personalDeck: string };

function LookupSession(props: SessionProps) {
  const [selection, setSelection] = useState<{ token: Token; word: WordSummary }>();
  const candidate = selection?.token === props.token ? selection.word : undefined;
  return <LookupResult key={candidate?.id ?? 'token'} {...props} candidate={candidate}
    onPick={word => setSelection({ token: props.token, word })} />;
}

function LookupResult({ lang, token, owner, personalDeck, onClose, onMasteryChanged, candidate, onPick }:
  SessionProps & { candidate?: WordSummary; onPick: (word: WordSummary) => void }) {
  const { hasPerm, refreshUser } = useApp();
  const alive = useRef(true);
  const surface = candidate?.text ?? token.surface;
  const [data, setData] = useState<WordLookupResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  function reportFailure(failure: unknown) {
    if (!alive.current) return;
    setError(errorMessage(failure));
    if (failure instanceof ApiError && [401, 403, 409].includes(failure.status)) refreshUser();
  }

  useEffect(() => {
    alive.current = true;
    const controller = new AbortController();
    setLoading(true); setError('');
    const load = candidate
      ? words.get(candidate.id, controller.signal, owner).then(word => ({
          found: true, word, candidates: [], in_saved_deck: word.deck_ids.includes(personalDeck),
        }))
      : words.lookup({ lang, q: surface, lemma: token.lemma && token.lemma !== surface ? token.lemma : undefined,
          reading: lang === 'ja' ? token.reading || undefined : undefined, expected_user_id: owner }, controller.signal);
    load.then(
      res => { if (!controller.signal.aborted) { setData(res); setLoading(false); } },
      err => { if (!controller.signal.aborted) { reportFailure(err); setLoading(false); } },
    );
    return () => { alive.current = false; controller.abort(); };
  }, [candidate, lang, surface, token.lemma, token.reading, owner, personalDeck]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [token, onClose]);

  const word = data?.word ?? null;
  const headword = word?.text ?? surface;
  const reading = word?.reading || (candidate ? candidate.reading : headword === token.surface ? token.reading : '');
  const st = word?.review_state;
  const isMastered = Boolean(st && st.state === 2 && st.stability >= 21);

  async function toggleSave() {
    if (!word || busy) return;
    setBusy(true);
    try {
      const res = data?.in_saved_deck ? await words.unsave(word.id, owner) : await words.save(word.id, owner);
      if (!alive.current) return;
      setData(prev => (prev ? { ...prev, in_saved_deck: res.saved } : prev));
    } catch (err) {
      reportFailure(err);
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function toggleMaster() {
    if (!word || busy || !hasPerm('review.use')) return;
    setBusy(true);
    try {
      const nextState = isMastered ? await review.unmaster(word.id, owner) : await review.master(word.id, owner);
      if (!alive.current) return;
      setData(prev => (prev && prev.word ? { ...prev, word: { ...prev.word, review_state: nextState } } : prev));
      const nextStatus: MasteryStatus = nextState.state === 2 && nextState.stability >= 21 ? 'mastered' : nextState.state > 0 ? 'learning' : 'new';
      const terms = candidate ? [word.text] : [token.surface, token.lemma, word.text].filter(Boolean);
      onMasteryChanged?.(terms, nextStatus);
    } catch (err) {
      reportFailure(err);
    } finally {
      if (alive.current) setBusy(false);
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
          {word.dictionary_credit && <DictionaryCredit credit={word.dictionary_credit} />}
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
          {data?.dictionary_entries?.length ? <OfflineDefinition entries={data.dictionary_entries} owner={owner} /> : <p className="muted small-copy">
            本地词库暂未收录「<b lang={lang}>{token.surface}</b>」{token.lemma && token.lemma !== token.surface ? `（原型：${token.lemma}）` : ''}。
          </p>}
          {!!data?.candidates.length && (
            <div className="lookup-candidates">
              <span className="muted small-copy">相近词条：</span>
              <div className="inline-wrap">
                {data.candidates.map(c => (
                  <button key={c.id} type="button" className="btn small" onClick={() => onPick(c)}>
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
