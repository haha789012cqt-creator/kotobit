import { ApiError, tts } from './api.ts';
import type { Lang } from './api.ts';

export type PlaybackRate = 0.75 | 1 | 1.25;
export interface PlayOptions { rate?: PlaybackRate; loop?: boolean; voice?: string; key?: string; reading?: string | null }
interface PlaybackState { currentlyPlayingKey: string | null; loadingKey: string | null; error: string | null }
function speechPhrase(text: string, lang: Lang, voice?: string, reading?: string | null) {
  const surface = text.trim();
  let spoken = surface;
  if (surface && lang === 'ja' && typeof reading === 'string') {
    const kana = reading.trim().replace(/[ｦ-ﾟ]+/gu, half => half.normalize('NFKC')).normalize('NFC');
    if (kana.length <= 600 && /^[ぁ-ゖァ-ヺ][ぁ-ゖゝゞァ-ヺヽヾー]*$/u.test(kana)) spoken = kana;
  }
  const parts = [lang, voice ?? '', surface];
  if (spoken !== surface) parts.push(spoken);
  return { spoken, key: JSON.stringify(parts) };
}

export const textKey = (text: string, lang: Lang, voice?: string, reading?: string | null) =>
  speechPhrase(text, lang, voice, reading).key;
export const urlKey = (url: string) => `url:${url}`;

const listeners = new Set<() => void>();
const cache = new Map<string, string>();
let state: PlaybackState = { currentlyPlayingKey: null, loadingKey: null, error: null };
let playbackId = 0;
let media: HTMLAudioElement | null = null;
let video: HTMLVideoElement | null = null;
let pending: AbortController | null = null;
let speaking = false;
let rate: PlaybackRate = 1;
let loop = false;

function publish(currentlyPlayingKey: string | null, loadingKey: string | null, error: string | null = null) {
  state = { currentlyPlayingKey, loadingKey, error };
  for (const listener of listeners) listener();
}

function clearPlayback() {
  playbackId++;
  pending?.abort(); pending = null;
  if (video) {
    video.pause();
    video = null;
  }
  if (media) {
    media.onended = media.onerror = null;
    media.pause(); media.removeAttribute('src'); media.load(); media = null;
  }
  if (speaking) { speaking = false; window.speechSynthesis.cancel(); }
}

function finish(error?: string) { clearPlayback(); publish(null, null, error); }

function begin(key: string, options: PlayOptions) {
  clearPlayback();
  rate = options.rate ?? 1; loop = options.loop ?? false;
  publish(null, key);
  return playbackId;
}

async function playMedia(url: string, key: string, id: number) {
  const player = new Audio(url);
  media = player;
  player.playbackRate = rate;
  player.loop = loop;
  player.onended = () => { if (id === playbackId) finish(); };
  await player.play();
  if (id !== playbackId) return;
  player.onerror = () => { if (id === playbackId) finish('无法继续播放音频。'); };
  publish(key, null);
}

function speak(text: string, lang: Lang, key: string, id: number, voice?: string) {
  if (!window.speechSynthesis || typeof SpeechSynthesisUtterance === 'undefined') {
    finish('暂时无法朗读，请稍后重试。'); return;
  }
  const speechEngine = window.speechSynthesis;
  const preferred = voice?.slice(0, 5) ?? (lang === 'ja' ? 'ja-JP' : 'en-US');
  const parts = text.match(/[^.!?。！？\n]+[.!?。！？]*|[^\s]/gu) ?? [text];
  const speakPart = (index: number) => {
    if (id !== playbackId) return;
    const utterance = new SpeechSynthesisUtterance(parts[index]);
    utterance.lang = preferred;
    utterance.voice = speechEngine.getVoices().find(item => item.lang === preferred)
      ?? speechEngine.getVoices().find(item => item.lang.startsWith(lang)) ?? null;
    utterance.rate = rate;
    utterance.onend = () => {
      if (id !== playbackId) return;
      if (index + 1 < parts.length) speakPart(index + 1);
      else if (loop) speakPart(0);
      else finish();
    };
    utterance.onerror = () => { if (id === playbackId) finish('设备朗读不可用，请检查系统语音设置。'); };
    speaking = true;
    speechEngine.speak(utterance);
  };
  publish(key, null);
  speakPart(0);
}

export const audio = {
  getSnapshot: () => state,
  subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  stop: () => finish(),
  startVideo(player: HTMLVideoElement, speed: PlaybackRate) {
    if (player.paused || video === player) return;
    clearPlayback();
    video = player;
    video.playbackRate = speed;
    publish(null, null);
  },
  releaseVideo(player: HTMLVideoElement) {
    if (video === player) {
      video = null;
      player.pause();
    }
  },
  setRate(value: PlaybackRate) {
    rate = value;
    if (media) media.playbackRate = value;
    if (video) video.playbackRate = value;
  },
  setLoop(key: string, value: boolean) {
    if (state.currentlyPlayingKey !== key && state.loadingKey !== key) return;
    loop = value; if (media) media.loop = value;
  },
  async playUrl(url: string, options: PlayOptions = {}) {
    const key = options.key ?? urlKey(url);
    const id = begin(key, options);
    try { await playMedia(url, key, id); }
    catch { if (id === playbackId) finish('无法播放这段音频，请重试。'); }
  },
  async playText(text: string, lang: Lang, options: PlayOptions = {}) {
    const { spoken, key: identity } = speechPhrase(text, lang, options.voice, options.reading);
    if (!spoken) return;
    const key = options.key ?? identity;
    const id = begin(key, options);
    if ([...spoken].length > 600) { speak(spoken, lang, key, id, options.voice); return; }
    let url = cache.get(identity);
    if (!url) {
      pending = new AbortController();
      try {
        const result = await tts.synthesize({ text: spoken, lang, voice: options.voice }, pending.signal);
        if (id !== playbackId) return;
        pending = null;
        url = result.audio_url;
        cache.set(identity, url);
        if (cache.size > 256) cache.delete(cache.keys().next().value!);
      } catch (error) {
        if (id !== playbackId) return;
        pending = null;
        if (!(error instanceof ApiError) || error.status === 0 || error.status >= 500 || [408, 429].includes(error.status)) {
          speak(spoken, lang, key, id, options.voice);
        } else finish('无法朗读这段文字，请检查文字或所选语音。');
        return;
      }
    }
    try { await playMedia(url, key, id); }
    catch {
      if (id !== playbackId) return;
      if (media) { media.onended = media.onerror = null; media.pause(); media.removeAttribute('src'); media.load(); media = null; }
      cache.delete(identity);
      speak(spoken, lang, key, id, options.voice);
    }
  },
};


export function unloadVideo(player: HTMLVideoElement) {
  player.pause();
  audio.releaseVideo(player);
  player.removeAttribute('src');
  player.load();
}
