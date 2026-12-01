import { useEffect, useRef, useState } from 'react';
import { errorMessage, review } from '../lib/api';

type Rating = 1 | 3;
interface Receipt { requestId: string; rating: Rating; confirmed: boolean }
type Stored = Receipt | 'invalid' | null;

function readReceipt(key: string): Stored {
  let raw: string | null = null;
  try { raw = sessionStorage.getItem(key); } catch { /* Try the current history entry. */ }
  if (raw === null) {
    try { raw = window.history.state?.kotobitReadingRatings?.[key] ?? null; } catch { /* No readable entry. */ }
  }
  if (raw === null) return null;
  try {
    const value = JSON.parse(raw);
    if (typeof value?.requestId === 'string' && /^read-[\w-]{1,70}$/.test(value.requestId)
        && (value.rating === 1 || value.rating === 3) && typeof value.confirmed === 'boolean') return value;
  } catch { /* An unrecognizable prior attempt cannot safely be retried with a fresh ID. */ }
  return 'invalid';
}

function storeReceipt(key: string, receipt: Receipt): boolean {
  const raw = JSON.stringify(receipt);
  try { sessionStorage.setItem(key, raw); return true; } catch { /* Some browsers restrict session storage. */ }
  try {
    const state = window.history.state;
    window.history.replaceState({ ...state, kotobitReadingRatings: { ...state?.kotobitReadingRatings, [key]: raw } }, '');
    return true;
  } catch { return false; }
}

export function ReadingWordRating({ owner, passageId, wordId }: { owner: number; passageId: number; wordId: number }) {
  const key = `kotobit:reading-rating:v1:${owner}:${passageId}:${wordId}`;
  const [mark, setMark] = useState<Stored>(() => readReceipt(key));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sending = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  async function send(receipt: Receipt) {
    if (sending.current || receipt.confirmed) return;
    sending.current = true;
    setBusy(true); setError('');
    try {
      await review.submit({ word_id: wordId, rating: receipt.rating, request_id: receipt.requestId, expected_user_id: owner });
      const confirmed = { ...receipt, confirmed: true };
      storeReceipt(key, confirmed);
      if (alive.current) setMark(confirmed);
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    } finally {
      sending.current = false;
      if (alive.current) setBusy(false);
    }
  }

  function choose(rating: Rating) {
    if (mark || sending.current) return;
    const existing = readReceipt(key);
    if (existing) { setMark(existing); return; }
    const id = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-');
    const receipt = { requestId: `read-${id}`, rating, confirmed: false };
    if (!storeReceipt(key, receipt)) {
      setError('当前浏览器无法保留重试编号，本次评分尚未提交。请允许站点存储后重试。');
      return;
    }
    setMark(receipt);
    void send(receipt);
  }

  const attempt = mark && mark !== 'invalid' ? mark : null;
  const label = attempt?.rating === 3 ? '记得' : '需加强';
  return <div className="stack">
    <div className="inline-wrap target-fsrs-btns">
      <button type="button" className={`btn small ${attempt?.rating === 3 ? 'primary' : ''}`} disabled={busy || Boolean(mark)} onClick={() => choose(3)}>记得</button>
      <button type="button" className={`btn small ${attempt?.rating === 1 ? 'primary' : ''}`} disabled={busy || Boolean(mark)} onClick={() => choose(1)}>需加强</button>
    </div>
    {attempt && <p role="status" className="muted small-copy">
      {busy ? '正在保存评分…' : attempt.confirmed ? `已记录「${label}」` : `「${label}」尚未收到确认。`}
    </p>}
    {(error || mark === 'invalid') && <p role="alert" className="error-copy">{error || '本标签页的评分记录无法识别，请先核对复习记录。'}</p>}
    {attempt && !attempt.confirmed && !busy && <button type="button" className="btn small" onClick={() => void send(attempt)}>重试保存</button>}
  </div>;
}
