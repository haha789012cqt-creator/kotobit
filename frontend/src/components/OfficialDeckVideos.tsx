import { ChevronUp, Film, Play } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, decks, errorMessage } from '../lib/api';
import type { Deck, Lang } from '../lib/api';
import { audio } from '../lib/audio';
import { officialCueWords, officialVideosForDeck, previewsForWord } from '../lib/sceneMedia';
import type { OfficialCue } from '../lib/sceneMedia';

function timestamp(seconds: number) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export function OfficialDeckVideos({ deck, word, lang, onPick }: {
  deck: Deck; word?: string; lang?: Lang; onPick: (wordId: number, position: number) => void;
}) {
  const videos = useMemo(() => officialVideosForDeck(deck, { allWords: true }), [deck]);
  const cueWords = useMemo(() => officialCueWords(videos), [videos]);
  const [expanded, setExpanded] = useState(false);
  const relevant = useMemo(() => previewsForWord(videos, word), [videos, word]);
  const shown = expanded ? videos : relevant;
  const lookup = useRef<AbortController | null>(null);
  const [jumpError, setJumpError] = useState('');
  const [loadingWord, setLoadingWord] = useState('');
  const [playing, setPlaying] = useState<{ id: string; cue?: OfficialCue } | null>(null);
  useEffect(() => {
    if (playing) return audio.subscribe(() => setPlaying(null));
  }, [playing]);
  useEffect(() => {
    setPlaying(current => current?.cue && current.cue.word !== word ? null : current);
  }, [word]);
  useEffect(() => {
    setLoadingWord('');
    setJumpError('');
    return () => lookup.current?.abort();
  }, [deck.id, lang]);
  if (!videos.length) return null;

  async function jumpToWord(term: string) {
    lookup.current?.abort();
    const controller = new AbortController();
    lookup.current = controller;
    setLoadingWord(term);
    setJumpError('');
    audio.stop();
    try {
      const target = await decks.wordPosition(deck.id, term, lang, controller.signal);
      if (!controller.signal.aborted) onPick(target.word_id, target.position);
    } catch (error) {
      if (!controller.signal.aborted) {
        setJumpError(error instanceof ApiError && error.status === 404 ? `当前词书中找不到「${term}」。` : errorMessage(error));
      }
    } finally {
      if (!controller.signal.aborted) setLoadingWord('');
    }
  }

  function toggle(id: string, active: boolean, cue?: OfficialCue) {
    audio.stop();
    setPlaying(active ? null : { id, cue });
  }

  return <section id="official-deck-videos" tabIndex={-1} className="card official-videos" aria-label="作品官方视频">
    <h2><Film size={17} />作品官方视频</h2>
    {cueWords.length > 0 && <div className="official-cue-index" role="group" aria-label="预告片中的词">
      <strong>预告片中的词</strong>
      <div className="inline-wrap">
        {cueWords.map(term => <button type="button" key={term} className="btn small" lang={deck.lang === 'mixed' ? undefined : deck.lang}
          aria-pressed={word === term} disabled={loadingWord === term} onClick={() => void jumpToWord(term)}>{term}</button>)}
      </div>
      {loadingWord && <p role="status">正在定位「{loadingWord}」…</p>}
      {jumpError && <p role="alert">{jumpError}</p>}
    </div>}
    {videos.length > relevant.length && <button type="button" className="text-btn" aria-expanded={expanded}
      onClick={() => { if (expanded) setPlaying(null); setExpanded(!expanded); }}>
      {expanded ? '收起其他预告' : `查看其他预告（${videos.length - relevant.length}）`}
    </button>}
    {shown.map(video => {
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
        {!!video.profile_words?.length && <div className="inline-wrap official-cue">
          <small>官方角色资料用词</small>
          {video.profile_words.map(term => <button type="button" className="text-btn" key={term} lang="ja"
            disabled={loadingWord === term} aria-pressed={word === term} onClick={() => void jumpToWord(term)}>{term}</button>)}
        </div>}
        {video.cues?.filter(item => item.word === word).map(item => {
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
