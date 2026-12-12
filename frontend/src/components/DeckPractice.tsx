import { ArrowRight, BookOpenCheck, Target } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Deck } from '../lib/api';
import { audio } from '../lib/audio';
import { readRound, roundKey } from '../lib/reviewResume';
import { useApp } from '../lib/settings';
import { useLoad } from '../lib/ui';
import { ErrorNotice, Loading, Modal } from './Ui';

export function DeckPractice({ deck }: { deck: Deck }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        className="btn small"
        onClick={() => {
          audio.stop();
          setOpen(true);
        }}
      >
        <BookOpenCheck size={16} />
        练这本
      </button>
      {open && <Options deck={deck} close={() => setOpen(false)} />}
    </>
  );
}

function Options({ deck, close }: { deck: Deck; close: () => void }) {
  const { openPractice, user } = useApp();
  const owner = user!.id;
  const [saved, setSaved] = useState(() => readRound(owner));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    function update(event: StorageEvent) {
      if (event.key === null || event.key === roundKey(owner)) setSaved(readRound(owner));
    }
    window.addEventListener('storage', update);
    return () => {
      mounted.current = false;
      window.removeEventListener('storage', update);
    };
  }, [owner]);
  const getCards = useCallback(
    async (signal: AbortSignal) => {
      if (saved) return 0;
      const cards = await review.quiz({ deck_id: deck.id, limit: 5, expected_user_id: owner }, signal);
      return cards.length;
    },
    [owner, deck.id, saved],
  );
  const available = useLoad(getCards);
  async function setBook() {
    setBusy(true);
    setError('');
    try {
      await review.plan.patch({ active_deck_id: deck.id, expected_user_id: owner });
      if (mounted.current) window.location.hash = '#today';
    } catch (e) {
      if (mounted.current) {
        setError(errorMessage(e));
        setBusy(false);
      }
    }
  }
  return (
    <Modal title="词书练习" onClose={close} busy={busy}>
      <div className="book-practice">
        <h3>{deck.name}</h3>
        <p className="muted">
          {deck.word_count} 词 · {deck.due_count} 词到期
        </p>
        {saved ? (
          <>
            <p>还有一轮练习未完成，剩余 {saved.remaining.length} 题。可以继续，或到复习页放弃本轮。</p>
            <button className="btn primary" disabled={busy} onClick={() => openPractice({ kind: 'resume' })}>
              继续上次练习
              <ArrowRight size={16} />
            </button>
          </>
        ) : available.error ? (
          <ErrorNotice message={available.error} retry={available.retry} />
        ) : available.data === undefined ? (
          <Loading label="正在查看可练词汇…" />
        ) : available.data > 0 ? (
          <>
            <p>优先练到期词，再补充新词。试练会记录评分，保留当前主攻词书。</p>
            <button
              className="btn primary"
              disabled={busy}
              onClick={() => openPractice({ kind: 'deck', deck: deck.id })}
            >
              先练 {available.data} 词<ArrowRight size={16} />
            </button>
          </>
        ) : (
          <p>这本词书目前没有未学或到期的词。</p>
        )}
        <hr />
        <p>设为主攻词书后，今日学习将从这本词书出题。每日目标和已学进度保持不变。</p>
        <button className="btn" disabled={busy} onClick={setBook}>
          <Target size={16} />
          {busy ? '正在保存…' : '设为主攻词书'}
        </button>
        {error && <ErrorNotice message={error} />}
      </div>
    </Modal>
  );
}
