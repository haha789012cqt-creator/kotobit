import { Eye, EyeOff, Repeat2 } from 'lucide-react';
import { useState } from 'react';
import type { Example, Token } from '../lib/api';
import { audio, textKey, urlKey } from '../lib/audio';
import { useApp } from '../lib/settings';
import { registerLabel, sceneLabels } from '../lib/ui';
import { InteractiveSentence } from './InteractiveSentence';
import { SpeakButton } from './SpeakButton';

const masks = ['全显', '藏中文', '盲听'] as const;
type Mask = typeof masks[number];

export function ExampleCard({ example, initialMask = '全显', onInspectToken }: { example: Example; initialMask?: Mask; onInspectToken?: (token: Token) => void }) {
  const [mask, setMask] = useState<Mask>(initialMask);
  const [peek, setPeek] = useState(false);
  const [loop, setLoop] = useState(false);
  const [brokenImage, setBrokenImage] = useState(false);
  const { settings } = useApp();
  const key = example.audio_url ? urlKey(example.audio_url) : textKey(example.sentence, example.lang, settings.voices[example.lang] || undefined);
  const register = example.source_meta.register ?? example.source_meta.register_tag ?? example.source_meta.register_tags;
  const registers = (Array.isArray(register) ? register : [register]).filter((value): value is string => typeof value === 'string' && value.trim().length > 0);
  return <article className="card example-card">
    {example.image_url && !brokenImage && <img className="example-image" src={example.image_url} alt={example.source_title || '例句场景'} loading="lazy" onError={() => setBrokenImage(true)} />}
    <div className="example-body">
      <div className="example-top"><div className="inline-wrap"><span className={`badge scene-${example.source_type}`}>{sceneLabels[example.source_type]}</span>
        {example.source_title && <span className="source-title">{example.source_title}</span>}
        {registers.map(tag => <span className="badge neutral" key={tag}>{registerLabel(tag)}</span>)}</div>
        <div className="segments compact" aria-label="例句显示模式">{masks.map(item => <button key={item} aria-pressed={mask === item} onClick={() => { setMask(item); setPeek(false); }}>{item}</button>)}</div>
      </div>
      <div className="example-content"><div className="inline-wrap example-audio">
        <SpeakButton text={example.sentence} lang={example.lang} url={example.audio_url} loop={loop} label="播放例句" filled playIcon />
        <button className="icon-btn loop-btn" aria-label="循环播放" aria-pressed={loop} title="循环播放" onClick={() => { setLoop(!loop); audio.setLoop(key, !loop); }}><Repeat2 size={16} /></button>
      </div><div className="example-text">
        {mask === '盲听' && !peek ? <div className="masked-line" aria-hidden="true" /> : <InteractiveSentence text={example.sentence} lang={example.lang} className="example-sentence" onInspectToken={onInspectToken} />}
        {mask === '全显' || peek ? <p className="translation-line">{example.translation_zh}</p> : null}
        {mask !== '全显' && <button className="text-btn peek" onClick={() => setPeek(!peek)}>{peek ? <EyeOff size={14} /> : <Eye size={14} />}{peek ? '重新隐藏' : mask === '藏中文' ? '查看中文' : '偷看例句和中文'}</button>}
      </div></div>
    </div>
  </article>;
}
