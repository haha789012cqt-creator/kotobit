import { ExternalLink, Play, RotateCcw, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { audio } from '../lib/audio';
import { mediaUrls, videoTime } from '../lib/recordings';
import type { Recording } from '../lib/recordings';
import { Pixel } from '../rooms/Pixel';
import './voice-card.css';

export function VoiceCard({ word, clips }: { word: string; clips: Recording[] }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [choice, setChoice] = useState(0);
  const [play, setPlay] = useState(0);
  const clip = clips[choice] ?? clips[0];
  const urls = clip && mediaUrls(clip);
  useEffect(() => {
    if (!play) return;
    const player = frame.current;
    if (
      player &&
      (player.getBoundingClientRect().bottom > window.innerHeight - 65 || player.getBoundingClientRect().top < 115)
    ) {
      player.scrollIntoView({ block: 'center' });
    }
    return audio.subscribe(() => setPlay(0));
  }, [play]);
  if (!clip || !urls) return null;
  const label = videoTime(clip.start) + '–' + videoTime(clip.end);
  function start() {
    audio.stop();
    setPlay(play + 1);
  }
  return (
    <section className="card voice-card" aria-label="原声片段">
      <div className="voice-bar">
        <span className="voice-title">
          <Pixel name="phones" size={26} />
          听原声 <strong lang="ja">{word}</strong>
        </span>
        {clips.length > 1 && (
          <select
            aria-label="切换原声片段"
            className="field"
            value={choice}
            onChange={(event) => {
              setChoice(Number(event.target.value));
              setPlay(0);
            }}
          >
            {clips.map((item, i) => (
              <option key={i} value={i}>
                {item.bvid ? 'B 站' : 'YouTube'} · {item.title} · {videoTime(item.start)}
              </option>
            ))}
          </select>
        )}
      </div>
      <div className="voice-cue">
        <div>
          <strong>
            {clip.work} · {clip.title}
          </strong>
          <p>
            {label}
            {clip.hint && <>　{clip.hint}</>}
          </p>
        </div>
        <button className="btn primary small" type="button" onClick={start}>
          {play ? <RotateCcw size={15} /> : <Play size={15} fill="currentColor" />}
          {play ? '重播片段' : clip.bvid ? '播放 B 站原声' : '播放 YouTube 原声'}
        </button>
      </div>
      {!!play && (
        <iframe
          ref={frame}
          key={play}
          className="voice-player"
          title={`${clip.work} · ${clip.title} · ${word}`}
          src={urls.frame}
          referrerPolicy="strict-origin-when-cross-origin"
          allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
          allowFullScreen
        />
      )}
      <div className="voice-footer">
        <a href={urls.watch} className="text-btn" target="_blank" rel="noopener noreferrer">
          <ExternalLink size={14} />在 {urls.platform} 打开 · {videoTime(clip.start)}
        </a>
        {!!play && (
          <button className="text-btn" type="button" onClick={() => setPlay(0)}>
            <X size={14} />
            收起播放器
          </button>
        )}
      </div>
      {!!play && clip.bvid && <small>播放到片段末尾后会继续播放。若未定位，请拖到 {videoTime(clip.start)}。</small>}
    </section>
  );
}
