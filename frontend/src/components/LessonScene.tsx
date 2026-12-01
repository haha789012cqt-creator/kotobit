import { Film, Play, RotateCcw } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { decks } from '../lib/api';
import type { ReadingPassageDetail } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import { ErrorNotice } from './Ui';

type Window = NonNullable<ReadingPassageDetail['episode_window']>;

export function LessonScene({ deckId, window, stopReading }: { deckId: string; window: Window; stopReading: () => void }) {
  const load = useCallback((signal: AbortSignal) => decks.episodes(deckId, signal), [deckId]);
  const library = useLoad(load);
  const { settings } = useApp();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const player = useRef<HTMLVideoElement>(null);
  const episode = library.data?.find(item => item.id === window.episode_id && item.duration_ms >= window.end_ms);
  const start = window.start_ms / 1000;
  const end = window.end_ms / 1000;
  const base = `/media/series/${encodeURIComponent(deckId)}/`;

  useEffect(() => {
    const v = player.current;
    if (!v) return;
    return () => {
      v.pause();
      audio.releaseVideo(v);
      v.removeAttribute('src');
      v.load();
    };
  }, [open]);

  function play() {
    stopReading();
    const v = player.current;
    if (!v) { setOpen(true); return; }
    if (failed) { setFailed(false); v.load(); }
    if (v.readyState) v.currentTime = start;
    void v.play().catch(() => { /* Native controls remain available. */ });
  }

  if (library.error) return <ErrorNotice message="未能加载原片目录。可继续阅读下方台词。" retry={library.retry} />;
  if (!episode) return library.data ? <p className="notice">此站尚未安装本幕原片，可使用下方台词和朗读练习。</p> : null;
  return <section className="card episode-study lesson-scene stack" aria-label="原片听力">
    <div className="section-row"><h2><Film size={18} />原片听力</h2>
      <span className="muted small-copy">{episode.title} · {Math.round(end - start)} 秒</span></div>
    <div className="inline-wrap">
      <button type="button" className="btn primary small" onClick={play}>
        {open ? <RotateCcw size={15} /> : <Play size={15} />}{open ? '重播这一幕' : '播放本幕原声'}
      </button>
      <a className="text-btn" href={studyHash(deckId)}>查看作品词库</a>
    </div>
    {open && <div className="episode-player"><video ref={player} controls playsInline autoPlay preload="metadata"
      aria-label="本幕日语原声" poster={base + episode.poster} src={`${base}${episode.video}#t=${start},${end}`}
      onLoadedMetadata={event => { event.currentTarget.currentTime = start; }}
      onPlay={event => {
        const v = event.currentTarget;
        if (v.currentTime < start || v.currentTime >= end - .05) v.currentTime = start;
        audio.startVideo(v, settings.rate);
      }}
      onTimeUpdate={event => {
        const v = event.currentTarget;
        if (!v.paused && v.currentTime >= end) v.pause();
      }}
      onPause={event => audio.releaseVideo(event.currentTarget)} onError={() => setFailed(true)}
      onPlaying={() => setFailed(false)} /></div>}
    {failed && <ErrorNotice message="原片暂时无法播放，可重试或使用台词朗读。" retry={play} />}
    <details className="scene-credit"><summary>影片署名与授权</summary><p>{episode.attribution}</p>
      <a href={episode.credits_url} target="_blank" rel="noreferrer">制作名单</a>{' · '}
      <a href={episode.license_url} target="_blank" rel="noreferrer">许可条款</a></details>
  </section>;
}
