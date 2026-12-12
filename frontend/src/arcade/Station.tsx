import {
  ArrowLeft,
  AudioLines,
  Eye,
  Film,
  ListMusic,
  Pause,
  PenLine,
  Play,
  Radio,
  RotateCcw,
  SkipBack,
  SkipForward,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { Dictation } from './Dictation';
import { Save } from './Controls';
import { useArcade } from './model';
import type { Clip } from './model';
import { shadowDelay, tracksFor } from './playlist';
import type { Scope } from './playlist';
import './station.css';

const scopes = [
  ['all', '全部原声'],
  ['saved', '我的收藏'],
  ['missed', '游戏错词'],
] as const;
const modes = [
  ['sequence', '顺序播放'],
  ['shadow', '跟读留白'],
  ['loop', '单句循环'],
] as const;
const subtitles = [
  ['both', '双语'],
  ['original', '原文'],
  ['hidden', '盲听'],
] as const;
type Subtitles = (typeof subtitles)[number][0];
type Mode = (typeof modes)[number][0];

function recall(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* The station also works without persistent storage. */
  }
}

export default function Station({ covered, linked }: { covered: boolean; linked: string | null }) {
  const { home, deck, data, lang } = useArcade();
  const { user } = useApp();
  const [destination, setDestination] = useState(linked);
  const target = destination === null ? undefined : deck.find((c) => c.audio.split('/').pop() === destination);
  function clearDestination() {
    if (destination === null) return;
    setDestination(null);
    const params = new URLSearchParams({ mode: 'radio', lang });
    window.history.replaceState(window.history.state, '', '#arcade?' + params);
  }
  const [scope, setScope] = useState<Scope>('all');
  const prefix = 'kotobit:radio:v1:' + user!.id + ':' + lang;
  const [subtitle, setSubtitle] = useState<Subtitles>(
    () => subtitles.find(([id]) => id === recall(prefix + ':captions'))?.[0] ?? 'both',
  );
  const [mode, setMode] = useState<Mode>('sequence');
  const tracks = useMemo(() => tracksFor(deck, scope, data.profile.missed), [deck, scope, data.profile.missed]);
  return (
    <section className="station" aria-label="原声电台">
      <header className="rail">
        <button className="link" onClick={home}>
          <ArrowLeft size={17} />
          游戏厅
        </button>
        <div className="pills" role="group" aria-label="选择播放列表">
          {scopes.map(([id, label]) => (
            <button
              key={id}
              aria-pressed={scope === id}
              className={scope === id ? 'on' : ''}
              onClick={() => {
                if (scope !== id) clearDestination();
                setScope(id);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      </header>
      {destination !== null && !target && (
        <p role="status" className="notice">
          未找到这段原声，可从播放列表选择其他片段。
        </p>
      )}
      {tracks.length ? (
        <Player
          key={scope}
          covered={covered}
          tracks={tracks}
          entry={target?.example_id}
          onTune={clearDestination}
          storageKey={prefix + ':' + scope}
          mode={mode}
          setMode={setMode}
          subtitle={subtitle}
          setSubtitle={(id) => {
            setSubtitle(id);
            remember(prefix + ':captions', id);
          }}
        />
      ) : (
        <div className="station-empty">
          <Radio size={38} />
          <b>
            {scope === 'all'
              ? '还没有安装这门语言的原声包。'
              : scope === 'saved'
                ? '在双语模式点单词旁的书签，就能加入收藏。'
                : '这门语言暂时没有游戏错词。'}
          </b>
          <button className="btn" onClick={scope === 'all' ? home : () => setScope('all')}>
            {scope === 'all' ? '返回游戏厅' : '听全部原声'}
          </button>
        </div>
      )}
    </section>
  );
}

function Player({
  tracks,
  entry,
  onTune,
  storageKey,
  covered,
  mode,
  setMode,
  subtitle,
  setSubtitle,
}: {
  tracks: Clip[][];
  entry?: number;
  onTune: () => void;
  storageKey: string;
  covered: boolean;
  mode: Mode;
  setMode: (m: Mode) => void;
  subtitle: Subtitles;
  setSubtitle: (s: Subtitles) => void;
}) {
  const { settings } = useApp();
  const { lang, video } = useArcade();
  const [selected, select] = useState(() => entry ?? Number(recall(storageKey)));
  const index = Math.max(
    0,
    tracks.findIndex((group) => group.some((c) => c.example_id === selected)),
  );
  const group = tracks[index],
    clip = group[0];
  const [search, setSearch] = useState('');
  const query = subtitle === 'hidden' ? '' : search.trim().normalize('NFKC').toLowerCase();
  const matches = useMemo(
    () =>
      tracks
        .map((group, i) => ({ group, i }))
        .filter(
          ({ group }) =>
            !query ||
            group.some((c) =>
              [c.line, c.text, c.source, c.yomi, ...(subtitle === 'both' ? [c.zh, c.meaning] : [])].some((text) =>
                text.normalize('NFKC').toLowerCase().includes(query),
              ),
            ),
        ),
    [tracks, query, subtitle],
  );
  const [writing, setWriting] = useState(false);
  const [reveal, setReveal] = useState(false);
  const [phase, setPhase] = useState<'paused' | 'playing' | 'wait' | 'done'>('paused');
  const [failed, setFailed] = useState(false);
  const [progress, setProgress] = useState(0);
  const media = useRef<HTMLAudioElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const request = useRef(0);
  const running = phase === 'playing' || phase === 'wait';
  const hidden = subtitle === 'hidden' && !reveal;
  const stop = useCallback(() => {
    ++request.current;
    window.clearTimeout(timer.current);
    media.current?.pause();
    setPhase('paused');
  }, []);
  useEffect(() => {
    const player = media.current!;
    function pauseWhenHidden() {
      if (document.hidden) stop();
    }
    document.addEventListener('visibilitychange', pauseWhenHidden);
    return () => {
      ++request.current;
      window.clearTimeout(timer.current);
      document.removeEventListener('visibilitychange', pauseWhenHidden);
      player.pause();
      player.removeAttribute('src');
      player.load();
    };
  }, [stop]);
  useEffect(() => {
    if (covered) stop();
  }, [covered, stop]);
  useEffect(() => {
    if (media.current) media.current.playbackRate = settings.rate;
  }, [settings.rate]);
  useEffect(() => {
    // The current clip may have been removed from a filtered list by unbookmarking it.
    if (media.current?.getAttribute('src') !== clip.audio) {
      stop();
      setProgress(0);
      setFailed(false);
    }
    setReveal(false);
  }, [clip.audio, stop]);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const panel = list.current;
    const item = panel?.querySelector<HTMLElement>('[aria-current=true]');
    if (
      item &&
      panel &&
      (item.offsetTop < panel.scrollTop ||
        item.offsetTop + item.offsetHeight > panel.scrollTop + panel.clientHeight)
    ) {
      panel.scrollTop = item.offsetTop - panel.clientHeight / 3;
    }
  }, [index, subtitle, query]);

  function tune(next: number, play: boolean, restart = true) {
    const target = tracks[next]?.[0];
    const player = media.current;
    if (!target || !player || covered) return;
    stop();
    audio.stop();
    const sequence = request.current;
    onTune();
    select(target.example_id);
    remember(storageKey, String(target.example_id));
    setFailed(false);
    if (next !== index) setReveal(false);
    if (player.getAttribute('src') !== target.audio || failed) {
      player.src = target.audio;
      setProgress(0);
    } else if (restart || player.ended) {
      player.currentTime = 0;
      setProgress(0);
    }
    if (!play) return;
    player.playbackRate = settings.rate;
    setPhase('playing');
    void player.play().catch(() => {
      if (sequence === request.current) {
        stop();
        setFailed(true);
      }
    });
  }
  function ended() {
    const player = media.current;
    if (!player || !player.ended || covered || !running) return;
    const next = () => {
      if (index + 1 === tracks.length) setPhase('done');
      else tune(index + 1, true);
    };
    if (mode === 'loop') {
      tune(index, true);
      return;
    }
    if (mode === 'shadow') {
      setPhase('wait');
      timer.current = window.setTimeout(next, shadowDelay(player.duration, player.playbackRate));
    } else next();
  }

  return (
    <div className="station-grid">
      <div className="station-deck">
        <div className="station-art">
          <div>
            <small>
              <Radio size={17} /> KOTOBIT FM
            </small>
            <h1>原声电台</h1>
            <span className="station-count">
              {lang === 'ja' ? '日语动画' : '英语电影'}　{index + 1} / {tracks.length}
            </span>
          </div>
        </div>
        <audio
          ref={media}
          preload="none"
          onEnded={ended}
          onError={(e) => {
            if (e.currentTarget.hasAttribute('src')) {
              stop();
              setFailed(true);
            }
          }}
          onTimeUpdate={(e) => {
            const player = e.currentTarget;
            setProgress(player.duration ? player.currentTime / player.duration : 0);
          }}
        />
        <div className="station-controls">
          <div className="station-transport">
            <button aria-label="上一句" onClick={() => tune((index + tracks.length - 1) % tracks.length, running)}>
              <SkipBack size={22} />
            </button>
            <button
              className="station-play"
              aria-label={running ? '暂停播放' : '播放原声'}
              onClick={() => (running ? stop() : tune(phase === 'done' ? 0 : index, true, false))}
            >
              {running ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
            </button>
            <button aria-label="下一句" onClick={() => tune((index + 1) % tracks.length, running)}>
              <SkipForward size={22} />
            </button>
            <button aria-label="重听这句" title="重听这句" onClick={() => tune(index, true)}>
              <RotateCcw size={19} />
            </button>
          </div>
          <div className="pills" role="group" aria-label="播放方式">
            {modes.map(([id, label]) => (
              <button
                key={id}
                className={mode === id ? 'on' : ''}
                aria-pressed={mode === id}
                onClick={() => {
                  if (phase === 'wait' && mode !== id) stop();
                  setMode(id);
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <progress aria-label="原声播放进度" max="1" value={progress} />
        {writing && (
          <Dictation
            key={clip.audio}
            clip={clip}
            index={index}
            count={tracks.length}
            close={() => setWriting(false)}
            next={() => tune(index + 1, false)}
          />
        )}
        <div className="station-copy">
          <div className="rail">
            <span className="station-source" role="status">
              {phase === 'wait' ? '轮到你跟读' : phase === 'done' ? '已播完本组' : clip.source}
            </span>
            <button
              className="dict-button"
              onClick={() => {
                stop();
                setWriting(true);
              }}
            >
              <PenLine size={16} />
              听写这句
            </button>
            <div className="pills" role="group" aria-label="字幕">
              {subtitles.map(([id, label]) => (
                <button
                  key={id}
                  aria-pressed={id === subtitle}
                  className={subtitle === id ? 'on' : ''}
                  onClick={() => {
                    setSearch('');
                    setSubtitle(id);
                    setReveal(false);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {failed && <p role="alert">原声暂时无法播放，请重试或切到下一句。</p>}
          {hidden ? (
            <div className="station-blind">
              <AudioLines size={34} />
              <button className="btn" onClick={() => setReveal(true)}>
                <Eye size={17} />
                揭晓这句
              </button>
            </div>
          ) : (
            <>
              <p className="station-line" lang={lang}>
                {clip.line}
              </p>
              {subtitle === 'original' ? (
                <button className="minor" onClick={() => video(clip)}>
                  <Film size={17} />
                  看原片
                </button>
              ) : (
                <>
                  <p className="station-zh">{clip.zh}</p>
                  <div className="station-terms">
                    {group.map((c) => (
                      <div key={c.id}>
                        <Save card={c} />
                        <a href={studyHash(c.deck, c.text, c.example_id)} lang={lang}>
                          {c.text}
                        </a>
                        {settings.furigana && c.yomi && <small>{c.yomi}</small>}
                        <span>{c.meaning}</span>
                      </div>
                    ))}
                    <button className="minor" onClick={() => video(clip)}>
                      <Film size={17} />
                      看原片
                    </button>
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
      <aside className="station-queue">
        <h2>
          <ListMusic size={21} />
          播放列表 <small>{matches.length} 段</small>
        </h2>
        {subtitle !== 'hidden' && (
          <input
            type="search"
            value={search}
            aria-label="搜索原声"
            placeholder={subtitle === 'both' ? '搜索台词、词义或作品' : '搜索原文或作品'}
            onChange={(e) => setSearch(e.target.value)}
          />
        )}
        <div ref={list}>
          {!matches.length && <p className="sub">没找到这段对白，换个词试试。</p>}
          {matches.map(({ group: [track], i }) => (
            <button key={track.audio} aria-current={i === index} onClick={() => tune(i, true)}>
              <span>{i === index ? <AudioLines size={18} /> : String(i + 1).padStart(2, '0')}</span>
              <b lang={lang}>{subtitle === 'hidden' ? '第 ' + (i + 1) + ' 段' : track.line}</b>
              <small>{Math.ceil(track.duration / 1000)}s</small>
            </button>
          ))}
        </div>
      </aside>
    </div>
  );
}
