import { ChevronUp, Film, Play } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { Deck } from '../lib/api';
import { audio } from '../lib/audio';
import { officialVideosForDeck } from '../lib/sceneMedia';

export function OfficialDeckVideos({ deck }: { deck: Deck }) {
  const videos = officialVideosForDeck(deck);
  const [playing, setPlaying] = useState<string | null>(null);
  useEffect(() => {
    if (playing) return audio.subscribe(() => setPlaying(null));
  }, [playing]);
  if (!videos.length) return null;

  return <section className="card official-videos" aria-label="作品官方视频">
    <h2><Film size={17} />作品官方视频</h2>
    {videos.map(video => {
      const active = playing === video.youtube_id;
      return <div key={video.youtube_id} className="official-video">
        <div className="section-row">
          <button type="button" className="btn small" aria-expanded={active} aria-label={`${active ? '收起' : '播放'}${video.title}`}
            onClick={() => { audio.stop(); setPlaying(active ? null : video.youtube_id); }}>
            {active ? <ChevronUp size={14} /> : <Play size={14} />}{video.title}
          </button>
          <div className="inline-wrap official-video-links">
            <a href={video.source_url} aria-label={`${video.title}的官方发布页`} target="_blank" rel="noopener noreferrer">官方发布页</a>
            <a href={`https://www.youtube.com/watch?v=${video.youtube_id}`} aria-label={`在 YouTube 观看${video.title}`}
              target="_blank" rel="noopener noreferrer">在 YouTube 观看</a>
          </div>
        </div>
        {active && <iframe className="official-video-player" title={`${deck.name} · ${video.title}`}
          src={`https://www.youtube-nocookie.com/embed/${video.youtube_id}?autoplay=1&playsinline=1`}
          referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowFullScreen />}
      </div>;
    })}
  </section>;
}
