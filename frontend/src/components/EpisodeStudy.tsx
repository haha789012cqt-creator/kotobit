import { Film, Repeat2 } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { decks } from '../lib/api';
import type { LearningEpisode } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { studyHash } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import { ErrorNotice } from './Ui';
import { StudyTranslationButton } from './StudyTranslationButton';
import './EpisodeStudy.css';

const clock = (ms: number) => `${Math.floor(ms / 60_000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`;

function EpisodePlayer({ deckId, episode }: { deckId: string; episode: LearningEpisode }) {
  const { user, settings, decks: catalog } = useApp();
  const ref = useRef<HTMLVideoElement>(null);
  const [active, setActive] = useState(-1);
  const [loop, setLoop] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const lastSaved = useRef(0);
  const pendingSeek = useRef<number | null>(null);
  const bookmark = `kotobit:episode:${user?.id}:${deckId}:${episode.video}`;
  const base = `/media/series/${encodeURIComponent(deckId)}/`;
  const cue = episode.cues[active];
  const cueType = episode.cue_style === 'narration' ? '旁白' : '对白';
  const trackVersion = episode.caption_revision ? `?v=${encodeURIComponent(episode.caption_revision)}` : '';

  const remember = useCallback((player: HTMLVideoElement) => {
    if (!player.readyState || !Number.isFinite(player.currentTime)) return;
    try {
      if (player.ended || player.currentTime >= episode.duration_ms / 1000 - 0.4) localStorage.removeItem(bookmark);
      else localStorage.setItem(bookmark, String(player.currentTime));
    } catch { /* Playback also works when browser storage is unavailable. */ }
  }, [bookmark, episode.duration_ms]);

  useEffect(() => {
    const player = ref.current;
    if (!player) return;
    const save = () => remember(player);
    window.addEventListener('pagehide', save);
    return () => {
      save();
      window.removeEventListener('pagehide', save);
      player.pause();
      audio.releaseVideo(player);
      player.removeAttribute('src');
      player.load();
    };
  }, [remember]);

  function restore(player: HTMLVideoElement) {
    let seconds = pendingSeek.current;
    if (seconds === null) {
      try { seconds = Number(localStorage.getItem(bookmark)); } catch { seconds = 0; }
    }
    if (Number.isFinite(seconds) && seconds > 0 && seconds < episode.duration_ms / 1000) player.currentTime = seconds;
    pendingSeek.current = null;
  }
  function jump(index: number) {
    const player = ref.current;
    const target = episode.cues[index];
    if (!player || !target) return;
    setLoop(null);
    setActive(index);
    if (player.readyState) player.currentTime = target.start_ms / 1000;
    else pendingSeek.current = target.start_ms / 1000;
    void player.play().catch(() => { /* Native play remains available on gesture-restricted browsers. */ });
  }
  function trackTime(player: HTMLVideoElement) {
    const ms = player.currentTime * 1000;
    if (loop !== null && !player.seeking && ms >= episode.cues[loop].end_ms) {
      player.currentTime = episode.cues[loop].start_ms / 1000;
      return;
    }
    setActive(episode.cues.findIndex(line => line.start_ms <= ms && ms < line.end_ms));
    if (Date.now() - lastSaved.current > 5000) { remember(player); lastSaved.current = Date.now(); }
  }

  return <div className="episode-player">
    <video aria-label={episode.title} ref={ref} controls playsInline preload="metadata" autoPlay
      src={base + episode.video} poster={base + episode.poster} onLoadedMetadata={event => restore(event.currentTarget)}
      onPlay={event => audio.startVideo(event.currentTarget, settings.rate)}
      onPause={event => { remember(event.currentTarget); audio.releaseVideo(event.currentTarget); }}
      onPlaying={() => setFailed(false)} onError={() => setFailed(true)}
      onTimeUpdate={event => trackTime(event.currentTarget)} onEnded={event => remember(event.currentTarget)}
      onSeeking={event => {
        if (loop === null) return;
        const ms = event.currentTarget.currentTime * 1000;
        if (ms < episode.cues[loop].start_ms - 1 || ms >= episode.cues[loop].end_ms) setLoop(null);
      }}>
      {episode.japanese_captions && <track kind="subtitles" src={base + episode.japanese_captions + trackVersion} srcLang="ja" label={episode.caption_scope === 'verified' ? '日语 · 已核对白' : '全篇日文'} />}
      {episode.chinese_captions && <track kind="subtitles" src={base + episode.chinese_captions + trackVersion} srcLang="zh-Hans" label={episode.caption_scope === 'verified' ? '中文 · 已核对白' : '全篇中文'} />}
      <track kind="subtitles" src={base + episode.captions + trackVersion} srcLang="ja" label={`精选${cueType} · 日中双语`} />
    </video>
    {failed && <ErrorNotice message="这集视频暂时无法播放。" retry={() => { ref.current?.load(); }} />}
    {!!episode.cues.length && <div className="episode-controls">
      <label>跳到精选{cueType}
        <select value={active} onChange={event => jump(Number(event.target.value))}>
          <option value={-1} disabled>选择学习片段</option>
          {episode.cues.map((line, index) => <option key={line.start_ms} value={index}>
            {clock(line.start_ms)} · {line.sentence}
          </option>)}
        </select>
      </label>
      <button className="btn small" type="button" disabled={!cue} aria-pressed={loop !== null}
        onClick={() => setLoop(loop === null ? active : null)}><Repeat2 size={15} />循环本句</button>
    </div>}
    {cue && <div className="episode-dialogue">
      <p lang="ja">{cue.sentence}</p><p>{cue.translation_zh}</p>
      <StudyTranslationButton text={cue.sentence} origin={{ deck: deckId }}
        sources={[catalog?.find(deck => deck.id === deckId)?.name, episode.title, clock(cue.start_ms)]} />
      <div className="inline-wrap" aria-label="本句词条">
        {cue.words.map(word => <a lang="ja" key={word} href={studyHash(deckId, word)} className="text-btn"
          onClick={() => ref.current?.pause()}>{word}</a>)}
      </div>
    </div>}
    {!!episode.lessons?.length && <div className="inline-wrap"><strong>本集听力练习</strong>
      {episode.lessons.map(lesson => <a className="text-btn" key={lesson.id} href={`#reading?lesson=${lesson.id}`}
        onClick={() => ref.current?.pause()}>{lesson.title}</a>)}
    </div>}
    <details className="scene-credit"><summary>本集来源与署名</summary><p>{episode.attribution}</p>
      <div className="inline-wrap">{[[episode.source_url, '原作品'], [episode.credits_url, '制作名单'],
        [episode.license_url, '许可条款']].map(([url, label]) =>
          <a key={label} href={url} target="_blank" rel="noreferrer">{label}</a>)}</div>
    </details>
  </div>;
}

export function EpisodeStudy({ deckId }: { deckId: string }) {
  const load = useCallback((signal: AbortSignal) => decks.episodes(deckId, signal), [deckId]);
  const library = useLoad(load);
  const [selected, setSelected] = useState('');
  if (library.error) return <ErrorNotice message="整集目录暂时无法加载。" retry={library.retry} />;
  if (!library.data?.length) return null;
  const episode = library.data.find(item => item.id === selected);
  return <section className="card episode-study stack" aria-label="整集学习">
    <h2><Film size={18} />整集学习</h2>
    <div className="inline-wrap">{library.data.map(item => <button key={item.id} type="button" className="btn small"
      aria-label={episode?.id === item.id ? '收起整集' : `观看${item.title}`} aria-expanded={episode?.id === item.id}
      onClick={() => setSelected(episode?.id === item.id ? '' : item.id)}>
      {item.title} <small>{clock(item.duration_ms)} · {item.cues.length} 段{item.cue_style === 'narration' ? '旁白' : '对白'}</small>
    </button>)}</div>
    {episode && <EpisodePlayer key={episode.id} deckId={deckId} episode={episode} />}
  </section>;
}
