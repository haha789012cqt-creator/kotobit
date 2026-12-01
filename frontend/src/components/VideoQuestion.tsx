import { Play, RotateCcw } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { QuizCard } from '../lib/api';
import { audio } from '../lib/audio';
import { attributionUrl } from '../lib/sceneMedia';
import { SceneCredit, SceneVideo } from './ExampleCard';
import { SpeakButton } from './SpeakButton';

export function VideoQuestion({ card, deckId, work }: { card: QuizCard; deckId: string; work?: string }) {
  const [fallback, setFallback] = useState(false);
  const [play, setPlay] = useState(0);
  const example = card.examples[0];
  const url = example?.video_url;
  const local = url?.startsWith(`/media/clips/${deckId}/`) && url.toLowerCase().endsWith('.mp4') ? url : null;
  const cue = card.video_cue;
  const source = attributionUrl(cue?.source_url);
  const clip = cue && /^[A-Za-z0-9_-]{11}$/.test(cue.youtube_id) && source && cue.start >= 0 && cue.end > cue.start ? cue : null;
  useEffect(() => {
    if (play) return audio.subscribe(() => setPlay(0));
  }, [play]);
  return <section className="quiz-video stack" aria-label="看片选义">
    <div className="section-row">
      <h2 lang={card.lang}>{card.text}</h2>
      <SpeakButton text={card.text} lang={card.lang} reading={card.reading} showLabel label="听词音" />
    </div>
    {!fallback && local && <>
      <SceneVideo src={local} poster={example.image_url} title={example.source_title} loop={false} />
      <div className="muted small-copy">{example.source_title}
        {typeof example.source_meta.audio_source === 'string' && <> · {example.source_meta.audio_source}</>}
      </div>
      <SceneCredit meta={example.source_meta} />
    </>}
    {!fallback && !local && clip && <>
      <div className="inline-wrap">
        <button type="button" className="btn small" onClick={() => { audio.stop(); setPlay(play + 1); }}>
          {play ? <RotateCcw size={15} /> : <Play size={15} />}{play ? '重新播放原片' : '播放原片片段'}
        </button>
        <span className="muted small-copy">{work && <>{work} · </>}{clip.title} · {clip.kind === 'onscreen' ? '画面文字' : clip.kind === 'spoken' ? '原声对白' : '作品片段'}</span>
      </div>
      {play > 0 && <iframe key={play} className="official-video-player" title={clip.title}
        src={`https://www.youtube-nocookie.com/embed/${clip.youtube_id}?autoplay=1&playsinline=1&start=${clip.start}&end=${clip.end}`}
        referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowFullScreen />}
      <div className="inline-wrap official-video-links">
        <a href={source} target="_blank" rel="noopener noreferrer">官方发布页</a>
        <a href={`https://www.youtube.com/watch?v=${clip.youtube_id}&t=${clip.start}s`} target="_blank" rel="noopener noreferrer">在 YouTube 观看</a>
      </div>
    </>}
    <div className="section-row">
      <span>选择这个词的中文意思</span>
      {(local || clip) && <button type="button" className="text-btn" onClick={() => { audio.stop(); setFallback(!fallback); }}>
        {fallback ? '返回视频' : '改用词卡'}
      </button>}
    </div>
  </section>;
}
