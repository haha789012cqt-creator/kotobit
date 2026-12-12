import { Eye, EyeOff, Radio, Repeat2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { Example, Token } from '../lib/api';
import { audio, textKey, unloadVideo, urlKey } from '../lib/audio';
import { animeExampleLabel, attributionUrl, originalDialogueLabel } from '../lib/sceneMedia';
import { useApp } from '../lib/settings';
import { registerLabel, sceneLabels } from '../lib/ui';
import { InteractiveSentence } from './InteractiveSentence';
import { SpeakButton } from './SpeakButton';
import { StudyTranslationButton } from './StudyTranslationButton';

const masks = ['全显', '藏中文', '盲听'] as const;
type Mask = typeof masks[number];
export type ExampleDisplay = { mask: Mask; peek: boolean };

export function SceneVideo({ src, poster, loop, title }: { src: string; poster: string | null; loop: boolean; title: string }) {
  const { settings } = useApp();
  const ref = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const player = ref.current;
    return () => { if (player) unloadVideo(player); };
  }, []);
  return <>
    <video ref={ref} className="example-video" aria-label={title || '例句场景视频'} controls playsInline
      preload="none" src={src} poster={poster || undefined} loop={loop}
      onPlay={event => audio.startVideo(event.currentTarget, settings.rate)}
      onPause={event => { if (event.currentTarget.paused) audio.releaseVideo(event.currentTarget); }}
      onError={() => setFailed(true)} onPlaying={() => setFailed(false)} />
    {failed && <p className="scene-video-error" role="status">视频暂时无法播放。
      <button type="button" className="text-btn" onClick={() => {
        const player = ref.current;
        if (!player) return;
        player.load();
        void player.play().catch(() => setFailed(true));
      }}>重试视频</button>
    </p>}
  </>;
}

export function SceneCredit({ meta }: { meta: Example['source_meta'] }) {
  const attribution = typeof meta.attribution === 'string' ? meta.attribution.trim() : '';
  const vocabulary = typeof meta.exam_deck === 'string' && !meta.episode;
  const source = attributionUrl(meta.source_url);
  const license = attributionUrl(meta.license_url);
  if (!attribution && !source && !license) return null;
  return <details className="scene-credit">
    <summary>{vocabulary ? '选词依据' : '素材来源'}</summary>
    {attribution && <p>{attribution}</p>}
    <div className="inline-wrap">
      {source && <a href={source} target="_blank" rel="noopener noreferrer">{vocabulary ? '查看资料' : '原作品'}</a>}
      {license && <a href={license} target="_blank" rel="noopener noreferrer">许可条款</a>}
    </div>
  </details>;
}

export function ExampleCard({ example, initialMask = '全显', display, onDisplayChange, onInspectToken, publicWord }: {
  example: Example; initialMask?: Mask; onInspectToken?: (token: Token) => void; publicWord?: { deck: string; word: string };
  display?: ExampleDisplay; onDisplayChange?: (display: ExampleDisplay) => void;
}) {
  const [localDisplay, setLocalDisplay] = useState<ExampleDisplay>({ mask: initialMask, peek: false });
  const { mask, peek } = display ?? localDisplay;
  const setDisplay = onDisplayChange ?? setLocalDisplay;
  const [loop, setLoop] = useState(false);
  const [brokenImage, setBrokenImage] = useState(false);
  const { settings } = useApp();
  const recording = example.audio_url && originalDialogueLabel(example) ? example.audio_url : undefined;
  const key = example.audio_url ? urlKey(example.audio_url) : textKey(example.sentence, example.lang, settings.voices[example.lang] || undefined);
  const { exam_deck, collocation, collocation_zh } = example.source_meta;
  const showHint = mask === '全显' || peek;
  const register = example.source_meta.register ?? example.source_meta.register_tag ?? example.source_meta.register_tags;
  const registers = (Array.isArray(register) ? register : [register]).filter((value): value is string => typeof value === 'string' && value.trim().length > 0);
  return <article className="card example-card">
    {example.video_url
      ? (mask !== '盲听' || peek) && <SceneVideo key={example.video_url} src={example.video_url} poster={example.image_url} title={example.source_title} loop={loop} />
      : example.image_url && !brokenImage && <img className="example-image" src={example.image_url} alt={example.source_title || '例句场景'} loading="lazy" onError={() => setBrokenImage(true)} />}
    <div className="example-body">
      <div className="example-top"><div className="inline-wrap"><span className={`badge scene-${example.source_type}`}>{animeExampleLabel(example) ?? sceneLabels[example.source_type]}</span>
        {example.source_title && (mask !== '盲听' || peek) && <span className="source-title">{example.source_title}</span>}
        {registers.map(tag => <span className="badge neutral" key={tag}>{registerLabel(tag)}</span>)}</div>
        <div className="segments compact" aria-label="例句显示模式">{masks.map(item => <button key={item} aria-pressed={mask === item} onClick={() => setDisplay({ mask: item, peek: false })}>{item}</button>)}</div>
      </div>
      <div className="example-content"><div className="inline-wrap example-audio">
        <SpeakButton text={example.sentence} lang={example.lang} url={example.audio_url} loop={loop} label="播放例句" filled playIcon />
        <button className="icon-btn loop-btn" aria-label="循环播放" aria-pressed={loop} title="循环播放" onClick={() => { setLoop(!loop); audio.setLoop(key, !loop); }}><Repeat2 size={16} /></button>
      </div><div className="example-text">
        {mask === '盲听' && !peek ? <div className="masked-line" aria-hidden="true" /> : <InteractiveSentence text={example.sentence} lang={example.lang} className="example-sentence" onInspectToken={onInspectToken} />}
        {mask === '全显' || peek ? <p className="translation-line">{example.translation_zh}</p> : null}
        {mask !== '全显' && <button className="text-btn peek" onClick={() => setDisplay({ mask, peek: !peek })}>{peek ? <EyeOff size={14} /> : <Eye size={14} />}{peek ? '重新隐藏' : mask === '藏中文' ? '查看中文' : '偷看例句和中文'}</button>}
      </div></div>
      <div className="inline-wrap">
        {recording && <a className="text-btn small-copy"
          href={`#arcade?mode=radio&lang=${example.lang}&clip=${encodeURIComponent(recording.split('/').pop()!)}`}>
          <Radio size={15} />去电台跟读
        </a>}
        <StudyTranslationButton text={example.sentence} origin={publicWord}
          recording={recording ? { url: recording, lang: example.lang } : undefined}
          sources={[example.source_meta?.series, example.source_title || sceneLabels[example.source_type], example.source_meta?.scene]} />
      </div>
      {showHint && typeof collocation === 'string' && typeof collocation_zh === 'string' && (
        <p className="exam-phrase"><strong lang={example.lang}>{collocation}</strong> {collocation_zh}</p>
      )}
      {(example.video_url || (showHint && typeof exam_deck === 'string')) && <SceneCredit meta={example.source_meta} />}
    </div>
  </article>;
}
