import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  BookMarked,
  Headphones,
  Film,
  Volume2,
  Pause,
  LoaderCircle,
  X,
} from 'lucide-react';
import { useState, useEffect, useRef } from 'react';
import type { ReactNode, CSSProperties } from 'react';
import { audio, urlKey } from '../lib/audio';
import { useApp, useAudio } from '../lib/settings';
import { words, errorMessage } from '../lib/api';
import { studyHash } from '../lib/studyLinks';
import { SceneVideo } from '../components/ExampleCard';
import { ErrorNotice } from '../components/Ui';
import { useArcade } from './model';
import type { Clip } from './model';

export function Dialog({
  title,
  kind,
  close,
  children,
}: {
  title: string;
  kind: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    audio.stop();
    dialog.showModal();
    return () => {
      dialog.close();
      audio.stop();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      data-page={kind}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target !== e.currentTarget) return;
        const rect = e.currentTarget.getBoundingClientRect();
        if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom)
          close();
      }}
    >
      <div className="rail">
        <h2>{title}</h2>
        <button aria-label="关闭" className="circle" onClick={close}>
          <X size={18} />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Back({ onClick, label = '返回游戏厅' }: { onClick: () => void; label?: string }) {
  return (
    <button className="circle" aria-label={label} onClick={onClick}>
      <ArrowLeft size={19} />
    </button>
  );
}
export function Save({ card }: { card: Clip }) {
  const { bookmark, cards } = useArcade();
  const { user, refreshCatalog } = useApp();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const saved = cards.get(card.id)?.saved;
  async function toggle() {
    if (busy || !user) return;
    setBusy(true);
    setError('');
    try {
      const result = await (saved ? words.unsave : words.save)(card.id, user.id);
      bookmark(card.id, result.saved);
      refreshCatalog();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const label = saved ? '取消收藏' : '收藏单词';
  return (
    <>
      <button
        className={saved ? 'minor marked' : 'minor'}
        disabled={busy}
        aria-pressed={saved}
        title={label}
        aria-label={label}
        onClick={toggle}
      >
        {saved ? <BookMarked size={19} /> : <Bookmark size={19} />}
      </button>
      {error && (
        <span role="alert" className="wrong-pick">
          {error}
        </span>
      )}
    </>
  );
}
export function Sound({
  card,
  label = '听原声',
  kind = 'minor',
  iconOnly = false,
}: {
  card: Clip;
  label?: string;
  kind?: string;
  iconOnly?: boolean;
}) {
  const { settings } = useApp();
  const snap = useAudio(),
    key = urlKey(card.audio);
  const loading = snap.loadingKey === key,
    active = snap.currentlyPlayingKey === key || loading;
  const title = active ? '停止播放' : label,
    size = kind === 'speaker' ? 28 : 18;
  return (
    <button
      className={kind}
      aria-label={title}
      title={title}
      onClick={() => (active ? audio.stop() : void audio.playUrl(card.audio, { rate: settings.rate }))}
    >
      {loading ? (
        <LoaderCircle size={size} className="spinner" />
      ) : active ? (
        <Pause size={size} />
      ) : (
        <Volume2 size={size} />
      )}
      {!iconOnly && title}
    </button>
  );
}
export function Listening({ card }: { card: Clip }) {
  const snap = useAudio();
  const wave = (
    <span className="wave" aria-hidden="true">
      {[9, 17, 12, 26, 19, 38, 25, 48, 30, 21, 33, 16, 10].map((n, i) => (
        <i key={i} style={{ '--h': n + 'px', '--delay': -0.14 * i + 's' } as CSSProperties} />
      ))}
    </span>
  );
  return (
    <div className={`audio-area q-audio ${snap.currentlyPlayingKey === urlKey(card.audio) ? 'talking' : ''}`}>
      {wave}
      <Sound card={card} kind="speaker" iconOnly label="再听一遍" />
      <span className="mirror">{wave}</span>
    </div>
  );
}
export function WordRow({ card }: { card: Clip }) {
  const { video } = useArcade();
  return (
    <div className="list-row">
      <Sound card={card} label={'播放 ' + card.text + ' 的原声'} kind="circle" iconOnly />
      <div className="grow">
        <a href={studyHash(card.deck, card.text, card.example_id)} className="word-name" lang={card.lang}>
          <strong>{card.text}</strong>
        </a>
        <p className="sub">{card.meaning}</p>
      </div>
      <Save card={card} />
      <button className="minor" aria-label={'看原片 ' + card.text} onClick={() => video(card)}>
        <Film size={18} />
      </button>
    </div>
  );
}
export function Movie({ card, close }: { card: Clip; close: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const player = ref.current?.querySelector('video');
    if (player)
      void player.play().catch(() => {
        /* Playback remains available through native controls. */
      });
  }, [card]);
  return (
    <Dialog title="原片回放" kind="movie" close={close}>
      <div ref={ref}>
        <SceneVideo src={card.video} poster={card.image || null} loop={false} title={card.source} />
      </div>
      <p lang={card.lang}>
        <strong>{card.line}</strong>
      </p>
      <p>{card.zh}</p>
      <div className="rail">
        <span className="sub">{card.source}</span>
        <a href={studyHash(card.deck, card.text, card.example_id)}>词卡与素材来源</a>
      </div>
    </Dialog>
  );
}
export function Answers({
  card,
  next,
  label,
  correct,
  chosen,
  gain,
  children,
}: {
  card: Clip;
  next: () => void;
  label: string;
  correct: boolean;
  chosen?: string;
  gain?: number;
  children?: ReactNode;
}) {
  const { busy, video } = useArcade();
  return (
    <div className={`q-feedback ${correct ? 'hit-good' : 'hit-bad'}`} role="status">
      {children ?? (
        <div className="q-verdict">
          <strong>{correct ? '答对了！' : '再听一遍，记住这个词'}</strong>
          {!!gain && <b>+{gain} XP</b>}
        </div>
      )}
      <div className="answer-study">
        <div className="q-pair">
          <strong lang={card.lang}>{card.text}</strong>
          {card.yomi && <span lang={card.lang}>{card.yomi}</span>}
          <b>{card.meaning}</b>
          <Save card={card} />
        </div>
        <div className="q-example">
          <p lang={card.lang}>{card.line}</p>
          <p>{card.zh}</p>
        </div>
        {!correct && chosen && <p className="wrong-pick">你选了「{chosen}」</p>}
      </div>
      <div className="feedback-row">
        <div className="row">
          <Sound card={card} />
          <button className="minor" onClick={() => video(card)}>
            <Film size={17} />
            看原片
          </button>
          <span className="source-name">{card.source}</span>
        </div>
        <button className="btn yellow next-turn" onClick={next} disabled={busy}>
          {label}
          <ArrowRight size={17} />
        </button>
      </div>
    </div>
  );
}
export function ReviewList({ ids }: { ids: number[] }) {
  const { cards } = useArcade();
  const group = ids.map((id) => cards.get(id)).filter((c): c is Clip => !!c);
  return group.length ? (
    <div className="summary-list">
      <strong>再听一次 · {group.length} 个错词</strong>
      {group.map((card) => (
        <WordRow key={card.id} card={card} />
      ))}
    </div>
  ) : null;
}
export function Missing({ retry }: { retry: () => void }) {
  return <ErrorNotice message="这组原声素材暂时无法使用，请检查词库是否已安装。" retry={retry} />;
}
export function PracticeButton({ cards, children }: { cards: Clip[]; children: ReactNode }) {
  const { practice } = useArcade();
  return (
    <button className="btn yellow" onClick={() => practice('review', cards)} disabled={!cards.length}>
      <Headphones size={17} />
      {children}
    </button>
  );
}
