import { Lightbulb, LoaderCircle, RefreshCw, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ai, errorMessage } from '../lib/api';
import type { Mnemonic, Word } from '../lib/api';
import { useApp } from '../lib/settings';
import { ErrorNotice } from './Ui';

export function MnemonicCard({ word, compact = false }: { word: Word; compact?: boolean }) {
  const { health, refreshUser, hasPerm } = useApp();
  const [mnemonic, setMnemonic] = useState<Mnemonic | null>(word.mnemonic ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setMnemonic(word.mnemonic ?? null);
    setError('');
  }, [word.id, word.mnemonic]);

  async function generate(force = false) {
    setBusy(true);
    setError('');
    try {
      const res = await ai.mnemonic(word.id, force);
      setMnemonic(res.mnemonic);
      if (!res.cached) refreshUser();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  if (!mnemonic) {
    return (
      <div className={`mnemonic-empty ${compact ? 'compact' : ''}`}>
        <div className="inline-wrap">
          <Lightbulb size={16} className="mnemonic-icon" />
          <span className="small-copy muted">需要记忆法？AI 拆解词根/汉字、易混词与用法，一次生成永久保存。</span>
        </div>
        <button
          type="button"
          className="btn small"
          disabled={busy || health?.llm_configured === false}
          onClick={() => void generate(false)}
        >
          {busy ? <LoaderCircle size={14} className="spinner" /> : <Sparkles size={14} />}
          {busy ? '正在生成助记…' : '生成记忆助记卡'}
        </button>
        {error && <ErrorNotice message={error} />}
      </div>
    );
  }

  return (
    <section className={`mnemonic-card ${compact ? 'compact' : ''}`} aria-label="记忆助记卡">
      <div className="section-row">
        <div className="inline-wrap">
          <Lightbulb size={16} className="mnemonic-icon" />
          <strong>记忆助记卡</strong>
        </div>
        {hasPerm('admin.access') && (
          <button type="button" className="icon-btn" title="重新生成助记" disabled={busy} onClick={() => void generate(true)}>
            <RefreshCw size={13} className={busy ? 'spinner' : undefined} />
          </button>
        )}
      </div>

      {mnemonic.hook && <p className="mnemonic-hook">{mnemonic.hook}</p>}
      {mnemonic.breakdown && (
        <div className="mnemonic-row">
          <span className="mnemonic-label">拆解</span>
          <span>{mnemonic.breakdown}</span>
        </div>
      )}
      {!!mnemonic.confusable.length && (
        <div className="mnemonic-row">
          <span className="mnemonic-label">易混</span>
          <div className="mnemonic-confusables">
            {mnemonic.confusable.map((item, idx) => (
              <span className="confusable-pill" key={idx}>
                <strong lang={word.lang}>{item.word}</strong>：{item.diff}
              </span>
            ))}
          </div>
        </div>
      )}
      {mnemonic.tip && (
        <div className="mnemonic-row">
          <span className="mnemonic-label">用法</span>
          <span>{mnemonic.tip}</span>
        </div>
      )}
      {error && <ErrorNotice message={error} />}
    </section>
  );
}
