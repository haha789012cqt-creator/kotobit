import { ExternalLink, LockKeyhole, Play, Repeat2, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { request } from '../lib/api';
import type { Deck } from '../lib/api';
import { audio, unloadVideo } from '../lib/audio';
import { videoTime } from '../lib/recordings';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import { Pixel } from '../rooms/Pixel';
import { ErrorNotice } from './Ui';
import './private-series.css';

interface Cue {
  start_ms: number;
  end_ms: number;
  words: string[];
}
interface Episode {
  number: number;
  asset: string;
  title: string;
  size: number;
  duration_ms: number;
  creator: string;
  source: string;
  cues: Cue[];
}
interface Edition {
  deck_id: string;
  title: string;
  revision: string;
  episodes: Episode[];
}
type Point = { episode: Episode; cue: Cue };
const time = (ms: number) => videoTime(Math.floor(ms / 1000));
const stream = (ep: Episode) => '/api/private-series/media/' + encodeURIComponent(ep.asset);

function read(key: string) {
  try {
    return Number(localStorage.getItem(key)) || 0;
  } catch {
    return 0;
  }
}
function write(key: string, value: number) {
  try {
    localStorage.setItem(key, String(value));
  } catch {
    /* Storage may be disabled. */
  }
}
export function activeEdition(deck?: Deck) {
  const info = deck?.meta?.private_series;
  if (!deck?.is_public || !info || typeof info !== 'object' || Array.isArray(info)) return;
  const { title, revision, count } = info;
  if (typeof title === 'string' && typeof revision === 'string' && typeof count === 'number')
    return { title, revision, count, words: typeof info.word_count === 'number' ? info.word_count : 0 };
}

export function usePrivateEdition(deck?: Deck) {
  const edition = activeEdition(deck);
  const revision = edition?.revision;
  const id = deck?.id;
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (!revision) return null;
      const data = await request<Edition>('/private-series/current', { signal, cache: 'no-store' });
      if (data.deck_id !== id || data.revision !== revision) throw new Error('本期放映已更新，请刷新页面。');
      return data;
    },
    [id, revision],
  );
  const state = useLoad(load);
  const byWord = useMemo(() => {
    const map = new Map<string, Point[]>();
    for (const episode of state.data?.episodes ?? [])
      for (const cue of episode.cues)
        for (const word of cue.words) {
          const next = map.get(word) ?? [];
          next.push({ episode, cue });
          map.set(word, next);
        }
    return map;
  }, [state.data]);
  return { ...state, byWord };
}

export function SeriesLink({ decks }: { decks: Deck[] }) {
  const deck = decks.find((item) => activeEdition(item));
  const ed = activeEdition(deck);
  if (!ed || !deck) return null;
  return (
    <a className="card private-link" href={studyHash(deck.id) + '&view=season'}>
      <Pixel name="ticket" size={30} />
      <span>
        <small>
          <LockKeyhole size={12} />
          本期放映 · 仅自己可见
        </small>
        <strong>{ed.title}</strong>
      </span>
      <b>
        {ed.count} 集 <Play size={15} fill="currentColor" />
      </b>
    </a>
  );
}

function Player({
  episode,
  cue,
  bookmark,
  onTick,
  onFinish,
}: {
  episode: Episode;
  cue?: Cue;
  bookmark?: string;
  onTick?: (ms: number) => void;
  onFinish?: () => void;
}) {
  const { settings } = useApp();
  const ref = useRef<HTMLVideoElement>(null);
  const [loop, setLoop] = useState(false);
  const [failed, setFailed] = useState(false);
  const [done, setDone] = useState(false);
  const last = useRef(0);
  function save(v: HTMLVideoElement) {
    if (bookmark && v.readyState && Number.isFinite(v.currentTime))
      write(bookmark, v.ended || v.currentTime >= episode.duration_ms / 1000 - 0.5 ? 0 : v.currentTime);
  }
  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    const snapshot = () => save(v);
    window.addEventListener('pagehide', snapshot);
    if (cue) v.scrollIntoView({ block: 'center' });
    return () => {
      snapshot();
      window.removeEventListener('pagehide', snapshot);
      unloadVideo(v);
    };
  }, [bookmark, episode.asset, cue]);
  function ready(v: HTMLVideoElement) {
    const start = cue ? cue.start_ms / 1000 : bookmark ? read(bookmark) : 0;
    if (start > 0 && start < v.duration) v.currentTime = start;
  }
  function track(v: HTMLVideoElement) {
    const ms = v.currentTime * 1000;
    if (cue && !v.seeking && ms >= cue.end_ms) {
      if (loop) {
        v.currentTime = cue.start_ms / 1000;
        return;
      }
      v.pause();
      setDone(true);
      return;
    }
    onTick?.(ms);
    if (Date.now() - last.current > 4000) {
      save(v);
      last.current = Date.now();
    }
  }
  return (
    <>
      <video
        ref={ref}
        src={stream(episode)}
        aria-label={episode.title}
        playsInline
        controls
        preload="metadata"
        autoPlay
        onLoadedMetadata={(e) => ready(e.currentTarget)}
        onTimeUpdate={(e) => track(e.currentTarget)}
        onPlay={(e) => {
          const v = e.currentTarget;
          if (cue && done) v.currentTime = cue.start_ms / 1000;
          setDone(false);
          audio.startVideo(v, settings.rate);
        }}
        onPause={(e) => {
          save(e.currentTarget);
          audio.releaseVideo(e.currentTarget);
        }}
        onEnded={(e) => {
          save(e.currentTarget);
          onFinish?.();
        }}
        onError={() => setFailed(true)}
        onPlaying={() => setFailed(false)}
      />
      {failed && (
        <ErrorNotice message="视频暂时无法加载。若已换片，请刷新目录。" retry={() => ref.current?.load()} />
      )}
      {cue && (
        <div className="inline-wrap">
          <button
            className="btn small"
            onClick={() => {
              const v = ref.current;
              if (!v) return;
              v.currentTime = cue.start_ms / 1000;
              void v.play().catch(() => {});
            }}
          >
            重播本句
          </button>
          <button className="btn small" aria-pressed={loop} onClick={() => setLoop(!loop)}>
            <Repeat2 size={15} />
            循环本句
          </button>
        </div>
      )}
    </>
  );
}

export function PrivateExcerpt({ word, points }: { word: string; points: Point[] }) {
  const [chosen, setChosen] = useState(0);
  const [playing, setPlaying] = useState(false);
  const point = points[chosen] ?? points[0];
  if (!point) return null;
  const { episode, cue } = point;
  return (
    <section className="card private-line stack" aria-label="本集对白">
      <div className="private-bar">
        <strong>
          <Pixel name="phones" />「{word}」在本期正片中
        </strong>
        <button
          type="button"
          className="btn primary small"
          onClick={() => {
            audio.stop();
            setPlaying(!playing);
          }}
        >
          {playing ? <X size={15} /> : <Play size={15} />}
          {playing ? '收起本句' : '播放本句'}
        </button>
      </div>
      <select
        className="field"
        aria-label="选择剧中的对白"
        value={chosen}
        onChange={(event) => {
          setChosen(Number(event.target.value));
          setPlaying(false);
        }}
      >
        {points.map(({ episode: e, cue: c }, i) => (
          <option key={i} value={i}>
            {e.title} · {time(c.start_ms)}–{time(c.end_ms)}
          </option>
        ))}
      </select>
      {playing && <Player key={episode.asset + cue.start_ms} episode={episode} cue={cue} />}
    </section>
  );
}

export function PrivateSeries({ edition, focus }: { edition: Edition; focus: boolean }) {
  const { user } = useApp();
  const memory = `kotobit:season:${user?.id}:${edition.deck_id}:${edition.episodes[0].asset}`;
  const [number, choose] = useState(() => Math.min(edition.episodes.length, Math.max(1, Math.floor(read(memory)))));
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const container = useRef<HTMLElement>(null);
  useEffect(() => {
    if (focus) container.current?.scrollIntoView({ block: 'start' });
  }, [focus]);
  const ep = edition.episodes[number - 1];
  const key = memory + ':' + ep.asset;
  const mark = read(key);
  const current = ep.cues[active];
  function select(next: number) {
    if (number === next) return;
    audio.stop();
    setActive(-1);
    choose(next);
    write(memory, next);
  }
  return (
    <section
      ref={container}
      className="card private-screen stack"
      tabIndex={-1}
      id="private-screen"
      aria-label="本期放映"
    >
      <div className="private-bar">
        <div>
          <small>
            <LockKeyhole size={13} />
            本期放映 · 仅自己可见
          </small>
          <h2>{edition.title}</h2>
        </div>
        <span>
          {number} / {edition.episodes.length} 集
        </span>
      </div>
      <div className="private-episodes" role="group" aria-label="分集目录">
        {edition.episodes.map((item) => (
          <button
            key={item.asset}
            type="button"
            title={item.title}
            aria-label={item.title}
            aria-pressed={number === item.number}
            onClick={() => select(item.number)}
          >
            {item.number}
            {read(memory + ':' + item.asset) > 0 && <i />}
          </button>
        ))}
      </div>
      <div className="private-bar">
        <div>
          <strong>{ep.title}</strong>
          <small>
            {time(ep.duration_ms)} · {ep.cues.length} 处对白
            {mark > 0 ? ' · 上次看到 ' + videoTime(Math.floor(mark)) : ''}
          </small>
        </div>
        <button
          className="btn primary"
          onClick={() => {
            audio.stop();
            setActive(-1);
            setOpen(!open);
          }}
        >
          {open ? <X size={17} /> : <Play size={17} fill="currentColor" />}
          {open ? '收起整集' : '播放整集'}
        </button>
      </div>
      {open && (
        <Player
          key={ep.asset}
          episode={ep}
          bookmark={key}
          onTick={(ms) => setActive(ep.cues.findIndex((c) => ms >= c.start_ms && ms < c.end_ms))}
          onFinish={() => {
            if (number < edition.episodes.length) select(number + 1);
          }}
        />
      )}
      {!!ep.cues.length && (
        <select
          aria-label="跳到本集词汇"
          className="field"
          value={active}
          onChange={(event) => {
            const i = Number(event.target.value);
            if (i < 0) return;
            const v = container.current?.querySelector('video');
            if (open && v?.readyState) {
              v.currentTime = ep.cues[i].start_ms / 1000;
              void v.play().catch(() => {});
            } else {
              write(key, ep.cues[i].start_ms / 1000);
              setOpen(true);
            }
            setActive(i);
          }}
        >
          <option disabled value="-1">
            跳到本集词汇
          </option>
          {ep.cues.map((c, i) => (
            <option key={i} value={i}>
              {time(c.start_ms)} · {c.words.join('、')}
            </option>
          ))}
        </select>
      )}
      {current && (
        <div className="inline-wrap">
          查看词卡
          {current.words.map((w) => (
            <a
              lang="ja"
              key={w}
              className="btn small"
              onClick={() => audio.stop()}
              href={studyHash(edition.deck_id, w)}
            >
              {w}
            </a>
          ))}
        </div>
      )}
      <div className="private-bar">
        <small>来源 · {ep.creator}　对白为学习定位，时间可能有少量偏差。</small>
        <a href={ep.source} className="text-btn" target="_blank" rel="noopener noreferrer">
          <ExternalLink size={14} />B 站原页
        </a>
      </div>
    </section>
  );
}
