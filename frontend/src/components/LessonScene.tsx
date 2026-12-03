import { Film, Play, RotateCcw } from 'lucide-react';
import { useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import type { Ref } from 'react';
import { flushSync } from 'react-dom';
import { decks } from '../lib/api';
import type { ReadingPassageDetail, ReadingSegment } from '../lib/api';
import { audio, unloadVideo } from '../lib/audio';
import type { PlaybackRate } from '../lib/audio';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import { ErrorNotice } from './Ui';

type SceneWindow = NonNullable<ReadingPassageDetail['episode_window']>;
type Bounds = Pick<SceneWindow, 'start_ms' | 'end_ms'>;

export function segmentBounds(segment: ReadingSegment, scene?: SceneWindow | null): Bounds | null {
  const { start_ms, end_ms } = segment;
  if (!scene || typeof start_ms !== 'number' || typeof end_ms !== 'number'
    || !Number.isSafeInteger(start_ms) || !Number.isSafeInteger(end_ms)
    || start_ms < scene.start_ms || end_ms > scene.end_ms || end_ms <= start_ms) return null;
  return { start_ms, end_ms };
}

interface Replay {
  bounds: Bounds;
  lineIndex?: number;
  rate: PlaybackRate;
  finished?: () => void;
  fallback?: () => void;
}

export interface LessonSceneHandle {
  playLine: (replay: Replay) => boolean;
  close: () => void;
  focusPlayer: () => void;
}

export function LessonScene({ ref, deckId, window: scene, stopReading, onAvailable, onLineSelected }: {
  ref: Ref<LessonSceneHandle>; deckId: string; window: SceneWindow;
  stopReading: () => void; onAvailable: (available: boolean) => void; onLineSelected: (index: number | null) => void;
}) {
  const load = useCallback((signal: AbortSignal) => decks.episodes(deckId, signal), [deckId]);
  const library = useLoad(load);
  const { settings } = useApp();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const player = useRef<HTMLVideoElement>(null);
  const active = useRef<Replay | null>(null);
  const last = useRef<Replay | null>(null);
  const correctedSeek = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  const episode = library.data?.find(item => item.id === scene.episode_id && scene.start_ms >= 0
    && scene.end_ms > scene.start_ms && item.duration_ms >= scene.end_ms);
  const base = `/media/series/${encodeURIComponent(deckId)}/`;
  const available = Boolean(episode) && !failed;
  useEffect(() => { onAvailable(available); }, [available, onAvailable]);

  function clearTimer() { window.clearTimeout(timer.current); }
  const close = useCallback(() => {
    const interrupted = active.current;
    active.current = null;
    onLineSelected(null);
    interrupted?.finished?.();
    last.current = null;
    clearTimer();
    player.current?.pause();
    setOpen(false);
  }, [onLineSelected]);

  useEffect(() => {
    const v = player.current;
    if (!open || !v) return;
    const unsubscribe = audio.subscribe(() => {
      const { loadingKey, currentlyPlayingKey } = audio.getSnapshot();
      if (active.current && (loadingKey || currentlyPlayingKey)) close();
    });
    return () => {
      unsubscribe();
      clearTimer();
      active.current = null;
      unloadVideo(v);
    };
  }, [open, close]);

  function fail(request: Replay | null) {
    if (!request || active.current !== request) return;
    active.current = null;
    onLineSelected(null);
    clearTimer();
    player.current?.pause();
    setFailed(true);
    request.fallback?.();
  }

  function checkBoundary() {
    clearTimer();
    const v = player.current;
    const request = active.current;
    if (!request || !v || v.paused || v.seeking || !v.readyState) return;
    const end = request.bounds.end_ms / 1000;
    const remaining = end - v.currentTime;
    if (remaining <= 0.002) {
      v.pause();
      v.currentTime = end;
      request.finished?.();
      return;
    }
    // timeupdate can be hundreds of milliseconds apart. Recheck against media time after stalls or rate changes.
    timer.current = window.setTimeout(checkBoundary, Math.max(8, remaining * 1000 / v.playbackRate));
  }

  function start(replay: Replay) {
    stopReading();
    clearTimer();
    const request = { ...replay };
    active.current = last.current = request;
    correctedSeek.current = false;
    onLineSelected(request.lineIndex ?? null);
    // Attach the single native player while the initiating user gesture is still active on mobile.
    if (!player.current) flushSync(() => setOpen(true));
    const v = player.current;
    if (!v) return;
    if (failed || v.error) v.load();
    setFailed(false);
    if (v.readyState) v.currentTime = request.bounds.start_ms / 1000;
    v.playbackRate = request.rate;
    void v.play().catch(error => {
      if (error?.name !== 'AbortError') fail(request);
    });
  }

  useImperativeHandle(ref, () => ({
    playLine(replay) {
      if (!available) return false;
      start(replay);
      return true;
    },
    close,
    focusPlayer() {
      player.current?.focus({ preventScroll: true });
      player.current?.scrollIntoView({ block: 'center' });
    },
  }));

  if (library.error) return <ErrorNotice message="未能加载原片目录。可继续阅读下方台词。" retry={library.retry} />;
  if (!episode) return library.data ? <p className="notice">此站尚未安装本幕原片，可使用下方台词和朗读练习。</p> : null;
  const wholeScene = () => start({ bounds: scene, rate: settings.rate });
  return <section className="card episode-study lesson-scene stack" aria-label="原片听力">
    <div className="section-row"><h2><Film size={18} />原片听力</h2>
      <span className="muted small-copy">{episode.title} · {Math.round((scene.end_ms - scene.start_ms) / 1000)} 秒</span></div>
    <div className="inline-wrap">
      <button type="button" className="btn primary small" onClick={wholeScene}>
        {open ? <RotateCcw size={15} /> : <Play size={15} />}{open ? '重播这一幕' : '播放本幕原声'}
      </button>
      {open && <button type="button" className="btn small" onClick={() => { stopReading(); close(); }}>收起画面</button>}
      <a className="text-btn" href={studyHash(deckId)}>查看作品词库</a>
    </div>
    {open && <div className="episode-player"><video ref={player} controls playsInline preload="metadata" tabIndex={0}
      aria-label="本幕日语原声" poster={base + episode.poster} src={base + episode.video}
      onLoadedMetadata={event => {
        if (active.current) event.currentTarget.currentTime = active.current.bounds.start_ms / 1000;
      }}
      onPlay={event => {
        const v = event.currentTarget;
        const request = active.current;
        if (!request) { v.pause(); return; }
        const { start_ms, end_ms } = request.bounds;
        if (v.readyState && (v.currentTime < start_ms / 1000 || v.currentTime >= end_ms / 1000 - 0.002)) {
          v.currentTime = start_ms / 1000;
        }
        audio.startVideo(v, request.rate);
      }}
      onTimeUpdate={checkBoundary} onPlaying={checkBoundary} onRateChange={checkBoundary} onSeeking={clearTimer}
      onSeeked={event => {
        const request = active.current;
        const v = event.currentTarget;
        if (!request || v.seeking) return;
        const start = request.bounds.start_ms / 1000;
        const end = request.bounds.end_ms / 1000;
        if (v.currentTime < start - 0.025 || (v.paused && v.currentTime > end + 0.025)) {
          // A source without byte ranges may repeatedly land at zero. Try a single correction.
          if (correctedSeek.current) { fail(request); return; }
          correctedSeek.current = true;
          v.currentTime = v.currentTime < start ? start : end;
          return;
        }
        correctedSeek.current = false;
        checkBoundary();
      }}
      onPause={event => {
        if (event.currentTarget.paused) { clearTimer(); audio.releaseVideo(event.currentTarget); }
      }}
      onEnded={() => { clearTimer(); active.current?.finished?.(); }}
      onError={event => { if (event.currentTarget.error) fail(active.current); }} /></div>}
    {failed && <ErrorNotice message="原片暂时无法播放，可重试或使用台词朗读。" retry={() => start(last.current ?? { bounds: scene, rate: settings.rate })} />}
    <details className="scene-credit"><summary>影片署名与授权</summary><p>{episode.attribution}</p>
      <a href={episode.credits_url} target="_blank" rel="noreferrer">制作名单</a>{' · '}
      <a href={episode.license_url} target="_blank" rel="noreferrer">许可条款</a></details>
  </section>;
}
