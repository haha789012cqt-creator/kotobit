import { useEffect, useRef, useState } from 'react';
import { ApiError, errorMessage, words } from '../lib/api';
import type { DictionaryEntry } from '../lib/api';
import { useApp } from '../lib/settings';
import { DictionaryCredit } from './DictionaryCredit';
import { SpeakButton } from './SpeakButton';

export function OfflineDefinition({ entries, owner }: { entries: DictionaryEntry[]; owner: number }) {
  const [selected, setSelected] = useState(0);
  const entry = entries[selected] ?? entries[0];
  return <section className="offline-definition" aria-label="离线词典">
    <h3>离线词典</h3>
    {entry.match === 'form' && <p className="muted small-copy">已按词形索引找到原形。</p>}
    {entry.match === 'lemma' && <p className="muted small-copy">按分词原形匹配。</p>}
    {entry.match === 'reading' && <p className="muted small-copy">按读音匹配，请核对词头。</p>}
    {entries.length > 1 && <label>选择词条
      <select value={selected} onChange={e => setSelected(Number(e.target.value))}>
        {entries.map((e, i) => <option value={i} key={e.id}>{e.headword} {e.reading} · {e.senses[0]?.gloss.slice(0,24)}</option>)}
      </select>
    </label>}
    <Definition key={`${entry.source_id}/${entry.fingerprint}`} entry={entry} owner={owner} />
  </section>;
}

function Definition({ entry, owner }: { entry: DictionaryEntry; owner: number }) {
  const { hasPerm, refreshCatalog, refreshUser } = useApp();
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const alive = useRef(true), sending = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  async function save() {
    if (sending.current || result || !hasPerm('vocab.write')) return;
    sending.current = true; setBusy(true); setError('');
    try {
      const saved = await words.saveDictionary(entry, owner);
      if (alive.current) {
        setResult(saved.created ? '已存入生词本' : '已收入生词本，已有私人词条的释义和笔记已保留。');
        refreshCatalog();
      }
    } catch (e) {
      if (alive.current) {
        setError(errorMessage(e));
        if (e instanceof ApiError && [401, 403, 409].includes(e.status)) refreshUser();
      }
    } finally { sending.current = false; if (alive.current) setBusy(false); }
  }
  return <>
    <div className="inline-wrap"><strong lang={entry.lang}>{entry.headword}</strong>
      {entry.reading && <span className="muted small-copy">{entry.reading}</span>}
      <SpeakButton lang={entry.lang} text={entry.headword} reading={entry.reading} />
    </div>
    {entry.different_reading && <p className="muted small-copy">这条释义标注的是另一种读音。</p>}
    <ul>{entry.senses.map((s,i) => <li key={i}>{s.pos && <span className="muted small-copy">{s.pos} · </span>}{s.gloss}</li>)}</ul>
    <DictionaryCredit credit={entry.credit} />
    {hasPerm('vocab.write') && <div className="inline-wrap">
      {result ? <span role="status">{result}</span> : <button type="button" className="btn small" disabled={busy} onClick={() => void save()}>{busy ? '正在保存…' : '存为私人词条'}</button>}
    </div>}
    {error && <p role="alert" className="error-copy">{error}</p>}
  </>;
}
