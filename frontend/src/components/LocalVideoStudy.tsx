import { useEffect, useMemo, useRef, useState } from 'react';
import type { Lang, Token } from '../lib/api';
import { audio } from '../lib/audio';
import { decodeSubtitles, parseSubtitles, subtitlePosition, toWebVtt } from '../lib/localSubtitles';
import type { LocalSubtitles } from '../lib/localSubtitles';
import { useApp } from '../lib/settings';
import { InteractiveSentence } from './InteractiveSentence';
import { ErrorNotice } from './Ui';
import './LocalVideoStudy.css';

interface Props {
  initialLang: Lang;
  onClose: () => void;
  onInspect: (lang: Lang, token: Token) => void;
  onDismissLookup: () => void;
}

function LocalCaptionTrack({ track, lang }: { track: LocalSubtitles; lang: Lang }) {
  const ref = useRef<HTMLTrackElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const url = URL.createObjectURL(new Blob([toWebVtt(track.cues)], { type: 'text/vtt' }));
    el.src = url;
    return () => { el.removeAttribute('src'); URL.revokeObjectURL(url); };
  }, [track]);
  return <track ref={ref} kind="subtitles" srcLang={lang} label={lang === 'ja' ? '日语字幕' : '英语字幕'} default />;
}

export default function LocalVideoStudy({ initialLang, onClose, onInspect, onDismissLookup }: Props) {
  const { settings } = useApp();
  const panel = useRef<HTMLElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const reader = useRef<FileReader | null>(null);
  const [file, setFile] = useState<File>();
  const [track, setTrack] = useState<LocalSubtitles>();
  const [subtitleName, setSubtitleName] = useState('');
  const [lang, setLang] = useState<Lang>(initialLang);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [videoError, setVideoError] = useState('');
  const [captionError, setCaptionError] = useState('');
  const [focus, setFocus] = useState(-1);
  const [reading, setReading] = useState(-1);
  const [loopIndex, setLoopIndex] = useState(-1);
  const [jumpTo, setJumpTo] = useState('');

  const position = useMemo(() => track ? subtitlePosition(track, time) : { active: [], next: 0 }, [track, time]);
  // Pausing can deliver one last timeupdate across a cue boundary. Keep the expressly selected sentence.
  const current = reading >= 0 ? reading : position.active.includes(focus) ? focus : position.active.at(-1) ?? -1;
  const cue = track?.cues[current];
  const count = useMemo(() => track && duration > 0 ? subtitlePosition(track, duration - 0.000001).next : 0, [track, duration]);
  const previous = (current < 0 ? position.next : current) - 1;
  const next = current < 0 ? position.next : current + 1;
  const loop = track?.cues[loopIndex];
  const tooLongToAnalyze = useMemo(() => Boolean(cue && cue.text.length > 5000 && [...cue.text].length > 5000), [cue]);

  useEffect(() => {
    const el = player.current;
    if (!el || !file) return;
    const url = URL.createObjectURL(file);
    el.src = url;
    return () => {
      audio.releaseVideo(el);
      el.pause();
      el.removeAttribute('src');
      el.load();
      URL.revokeObjectURL(url);
    };
  }, [file]);

  useEffect(() => {
    panel.current?.focus({ preventScroll: true });
    panel.current?.scrollIntoView({ block: 'start' });
    return () => { reader.current?.abort(); reader.current = null; audio.stop(); };
  }, []);

  useEffect(() => {
    const el = player.current;
    if (!el || !loop || !duration) return;
    const end = Math.min(loop.end, duration);
    let timer: number;
    const cancel = () => window.clearTimeout(timer);
    const schedule = () => {
      cancel();
      if (el.paused || el.seeking || end <= loop.start) return;
      if (el.currentTime >= end) { el.currentTime = loop.start; return; }
      timer = window.setTimeout(schedule, Math.max(8, (end - el.currentTime) * 1000 / el.playbackRate));
    };
    const restart = () => {
      el.currentTime = loop.start;
      void el.play().catch(() => setLoopIndex(-1));
    };
    for (const event of ['playing', 'seeked', 'ratechange']) el.addEventListener(event, schedule);
    el.addEventListener('ended', restart);
    el.addEventListener('pause', cancel);
    schedule();
    return () => {
      cancel();
      for (const event of ['playing', 'seeked', 'ratechange']) el.removeEventListener(event, schedule);
      el.removeEventListener('ended', restart);
      el.removeEventListener('pause', cancel);
    };
  }, [loop, duration]);

  function dismiss() {
    setReading(-1);
    onDismissLookup();
  }

  function clearTrack() {
    reader.current?.abort();
    reader.current = null;
    setTrack(undefined); setSubtitleName(''); setCaptionError(''); setJumpTo('');
    setLoopIndex(-1); setFocus(-1); dismiss();
  }

  function chooseVideo(selected?: File) {
    if (!selected) return;
    if (!selected.size || !(/\.(mp4|webm)$/i.test(selected.name) || ['video/mp4', 'video/webm'].includes(selected.type))) {
      setVideoError('请选择非空的 MP4 或 WebM 视频。');
      return;
    }
    if (file) clearTrack();
    audio.stop();
    setDuration(0); setTime(0); setVideoError(''); setFile(selected);
  }

  function chooseSubtitles(selected?: File) {
    if (!selected) return;
    clearTrack();
    audio.stop();
    if (selected.size > 8 * 1024 * 1024) { setCaptionError('字幕文件超过 8 MiB，请分集选择。'); return; }
    const pending = new FileReader();
    reader.current = pending;
    pending.onload = () => {
      if (reader.current !== pending) return;
      try {
        setTrack(parseSubtitles(decodeSubtitles(pending.result as ArrayBuffer)));
        setSubtitleName(selected.name);
      } catch (error) { setCaptionError(error instanceof Error ? error.message : '无法读取字幕。'); }
      reader.current = null;
    };
    pending.onerror = () => {
      if (reader.current === pending) { reader.current = null; setCaptionError('读取字幕失败，请重新选择文件。'); }
    };
    pending.readAsArrayBuffer(selected);
  }

  function seek(index: number) {
    const el = player.current;
    if (!el || !track || !Number.isInteger(index) || index < 0 || index >= count) return;
    const playing = !el.paused;
    audio.stop(); dismiss();
    setFocus(index);
    if (loop) setLoopIndex(index);
    el.currentTime = track.cues[index].start;
    setTime(el.currentTime);
    if (playing) void el.play().catch(() => setLoopIndex(-1));
  }

  function readCue(index: number) {
    audio.stop(); player.current?.pause();
    setLoopIndex(-1); setFocus(index); setReading(index); onDismissLookup();
  }

  function toggleLoop() {
    const el = player.current;
    if (!el || !cue) return;
    if (loop) { setLoopIndex(-1); return; }
    dismiss(); setLoopIndex(current); setFocus(current);
    el.currentTime = cue.start;
    void el.play().catch(() => setLoopIndex(-1));
  }

  return <section ref={panel} tabIndex={-1} className="card local-video-study" id="local-video-study" aria-label="本地视频学词">
    <div className="section-row"><h2>本地视频学词</h2><button className="btn small" type="button" onClick={onClose}>关闭本地学习</button></div>
    <p className="muted small-copy">视频和字幕在本机打开。点击「查读本句」时，只发送选中的字幕句进行分词。</p>
    <div className="local-video-files">
      <label>本地视频文件<input type="file" accept=".mp4,.webm,video/mp4,video/webm" onChange={e => { chooseVideo(e.target.files?.[0]); e.target.value = ''; }} /></label>
      <label>本地字幕文件<input type="file" accept=".srt,.vtt,text/vtt" onChange={e => { chooseSubtitles(e.target.files?.[0]); e.target.value = ''; }} /></label>
      <label>字幕语言<select value={lang} onChange={e => { audio.stop(); dismiss(); setLang(e.target.value as Lang); }}>
        <option value="ja">日语</option><option value="en">英语</option>
      </select></label>
    </div>
    {file && <div className="local-video-media">
      <p className="muted small-copy">{file.name}</p>
      <video ref={player} aria-label="本地学习视频" controls playsInline preload="metadata"
        onLoadedMetadata={e => { setDuration(Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0); setVideoError(''); }}
        onTimeUpdate={e => setTime(e.currentTarget.currentTime)}
        onSeeked={e => setTime(e.currentTarget.currentTime)}
        onSeeking={e => {
          const t = e.currentTarget.currentTime;
          if (loop && (t < loop.start - 0.001 || t > Math.min(loop.end, duration) + 0.001)) setLoopIndex(-1);
          if (reading >= 0) { if (e.currentTarget.paused) audio.stop(); dismiss(); }
        }}
        onPlay={e => { dismiss(); audio.startVideo(e.currentTarget, settings.rate); }}
        onPause={e => { if (e.currentTarget.paused) audio.releaseVideo(e.currentTarget); }}
        onError={e => { if (e.currentTarget.error) setVideoError('此视频无法解码或读取，请选用当前浏览器支持的 MP4（H.264/AAC）或 WebM。'); }}>
        {track && <LocalCaptionTrack track={track} lang={lang} />}
      </video>
    </div>}
    {videoError && <ErrorNotice message={videoError} />}
    {captionError && <ErrorNotice message={captionError} />}
    {track && <div className="local-video-captions">
      <p className="muted small-copy">{subtitleName} · {track.cues.length} 句{track.skipped > 0 && ` · 跳过 ${track.skipped} 个无效段落`}</p>
      {!file ? <p>选择视频后即可对照字幕。</p> : duration > 0 && <>
        {count < track.cues.length && <p className="muted small-copy">{track.cues.length - count} 句的起始时间超过视频时长。</p>}
        {cue ? <div className="local-video-line">
          {reading === current
            ? <InteractiveSentence text={cue.text} lang={lang} onInspectToken={token => onInspect(lang, token)} />
            : <p className="preserve-lines" lang={lang}>{cue.text}</p>}
          {position.active.length > 1 && <div className="local-video-overlap">
            <span className="muted small-copy">同时出现的字幕</span>
            {position.active.filter(i => i !== current).slice(-4).map(i => <button className="text-btn" type="button" key={i} onClick={() => { setFocus(i); dismiss(); }}>{track.cues[i].text}</button>)}
          </div>}
        </div> : <p className="muted">当前时间没有字幕。</p>}
        {count > 0 && <>
          <div className="inline-wrap">
            <button type="button" className="btn small" disabled={previous < 0 || previous >= count} onClick={() => seek(previous)}>上一句</button>
            <button type="button" className="btn small" disabled={next >= count} onClick={() => seek(next)}>下一句</button>
            <button type="button" className="btn small" disabled={!cue} aria-pressed={Boolean(loop)} onClick={toggleLoop}>循环本句</button>
            <button type="button" className="btn small" disabled={!cue || reading === current || tooLongToAnalyze} onClick={() => readCue(current)}>查读本句</button>
          </div>
          {tooLongToAnalyze && <p className="muted small-copy">本句超过分词长度上限，可继续播放或跳句。</p>}
          <form className="local-video-jump" onSubmit={e => { e.preventDefault(); if (jumpTo) { seek(Number(jumpTo) - 1); setJumpTo(''); } }}>
            <label>跳到第<input type="number" aria-label="字幕序号" min={1} max={count} step={1} value={jumpTo} onChange={e => setJumpTo(e.target.value)} placeholder={current >= 0 ? String(current + 1) : '1'} />句</label>
            <button type="submit" className="btn small" disabled={!jumpTo}>跳转</button>
          </form>
        </>}
      </>}
    </div>}
  </section>;
}
