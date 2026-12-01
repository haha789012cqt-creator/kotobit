import { ChevronUp, Film, Play } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { Deck } from '../lib/api';
import { audio } from '../lib/audio';
import { officialVideosForDeck } from '../lib/sceneMedia';
import type { OfficialCue } from '../lib/sceneMedia';

function timestamp(seconds: number) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export function OfficialDeckVideos({ deck, word }: { deck: Deck; word?: string }) {
  const videos = officialVideosForDeck(deck, word);
  const [playing, setPlaying] = useState<{ id: string; cue?: OfficialCue } | null>(null);
  useEffect(() => {
    if (playing) return audio.subscribe(() => setPlaying(null));
  }, [playing]);
  useEffect(() => {
    setPlaying(current => current?.cue && current.cue.word !== word ? null : current);
  }, [word]);
  if (!videos.length) return null;

  function toggle(id: string, active: boolean, cue?: OfficialCue) {
    audio.stop();
    setPlaying(active ? null : { id, cue });
  }

  return <section id="official-deck-videos" tabIndex={-1} className="card official-videos" aria-label="作品官方视频">
    <h2><Film size={17} />作品官方视频</h2>
    {videos.map(video => {
      const active = playing?.id === video.youtube_id && (!playing.cue || playing.cue.word === word);
      const cue = active ? playing.cue : undefined;
      const full = active && !cue;
      const watchUrl = `https://www.youtube.com/watch?v=${video.youtube_id}`;
      return <div key={video.youtube_id} className="official-video" role="group" aria-label={video.title}>
        <div className="section-row">
          <button type="button" className="btn small" aria-expanded={full} aria-label={`${full ? '收起' : '播放'}${video.title}`}
            onClick={() => toggle(video.youtube_id, full)}>
            {full ? <ChevronUp size={14} /> : <Play size={14} />}{video.title}
          </button>
          <div className="inline-wrap official-video-links">
            <a href={video.source_url} aria-label={`${video.title}的官方发布页`} target="_blank" rel="noopener noreferrer">官方发布页</a>
            <a href={watchUrl} aria-label={`在 YouTube 观看${video.title}`}
              target="_blank" rel="noopener noreferrer">在 YouTube 观看</a>
          </div>
        </div>
        {video.cues?.map(item => {
          const label = item.kind === 'spoken' ? '听到' : item.kind === 'onscreen' ? '画面文字' : '原片定位';
          const range = `${timestamp(item.start)}–${timestamp(item.end)}`;
          const selected = cue?.start === item.start && cue.end === item.end && cue.kind === item.kind;
          return <div className="official-cue inline-wrap" key={`${item.start}/${item.end}/${item.kind ?? ''}`}>
            <button type="button" className="btn small" aria-pressed={selected} onClick={() => toggle(video.youtube_id, selected, item)}>
              {selected ? <ChevronUp size={14} /> : <Play size={14} />}
              {label}「{item.word}」<small>{range}</small>
            </button>
            <a href={`${watchUrl}&t=${item.start}s`} target="_blank" rel="noopener noreferrer"
              aria-label={`在 YouTube 从 ${timestamp(item.start)} 观看${video.title}`}>YouTube 定位</a>
          </div>;
        })}
        {active && <iframe className="official-video-player" title={`${deck.name} · ${video.title}`}
          src={`https://www.youtube-nocookie.com/embed/${video.youtube_id}?autoplay=1&playsinline=1${cue ? `&start=${cue.start}&end=${cue.end}` : ''}`}
          referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowFullScreen />}
      </div>;
    })}
  </section>;
}
