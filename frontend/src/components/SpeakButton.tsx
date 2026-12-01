import { LoaderCircle, Play, Square, Volume2 } from 'lucide-react';
import { audio, textKey, urlKey } from '../lib/audio';
import { useApp, useAudio } from '../lib/settings';
import type { Lang } from '../lib/api';

export function SpeakButton({ text, lang, reading, url, loop, label = '播放读音', filled = false, playIcon = false, showLabel = false }: {
  text: string; lang: Lang; reading?: string | null; url?: string | null; loop?: boolean; label?: string; filled?: boolean; playIcon?: boolean; showLabel?: boolean;
}) {
  const { settings } = useApp();
  const { currentlyPlayingKey, loadingKey } = useAudio();
  const voice = settings.voices[lang] || undefined;
  const key = url ? urlKey(url) : textKey(text, lang, voice, reading);
  const playing = currentlyPlayingKey === key;
  const loading = loadingKey === key;
  const Icon = loading ? LoaderCircle : playing ? Square : playIcon ? Play : Volume2;
  const title = loading ? '取消加载' : playing ? '停止播放' : label;
  return <button type="button" className={`${showLabel ? 'btn small' : 'icon-btn'} ${filled ? `sound-filled sound-${lang}` : ''} ${playing ? 'sound-playing' : ''}`}
    aria-label={title} title={title} onClick={() => {
      if (playing || loading) { audio.stop(); return; }
      const options = { rate: settings.rate, voice, loop, reading };
      void (url ? audio.playUrl(url, options) : audio.playText(text, lang, options));
    }}><Icon size={17} className={loading ? 'spinner' : ''} />{showLabel && title}</button>;
}
