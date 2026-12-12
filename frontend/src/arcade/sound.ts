import { useEffect } from 'react';
import { audio } from '../lib/audio';
import { stages } from './model';

const music = [
  [98, 0, [0, 4, 7, 12, 9, 7, 4, 2, 5, 9, 12, 16, 14, 9, 7, 4], [0, 9, 5, 7]],
  [89, 2, [9, 12, 14, 16, 14, 12, 7, 4, 5, 9, 5, 2, 4, 0, -1], [9, 5, 2, 7]],
  [78, 3, [0, 7, 11, 14, 16, 14, 11, 7, 4, 9, 12, 16, 14, 12, 9, 7], [0, 4, 9, 5]],
  [114, 5, [0, 4, 2, 7, 4, 12, 9, 7, 5, 9, 7, 12, 14, 7, 4, 2], [0, 7, 9, 5]],
  [82, 7, [12, 7, 9, 14, 12, 9, 7, 4, 5, 12, 9, 7, 4, 2, 0, 7], [0, 9, 5, 0]],
  [109, -3, [9, 12, 16, 12, 9, 14, 16, 19, 17, 12, 9, 5, 4, 7, 11, 14], [9, 2, 5, 4]],
] as const;
let context: AudioContext | undefined;

export function enableSound() {
  if (!window.AudioContext) return;
  try {
    context ??= new AudioContext();
    if (context.state === 'suspended') void context.resume().catch(() => {});
    return context;
  } catch {
    return;
  }
}

function note(
  bus: AudioNode,
  hz: number,
  delay: number,
  length: number,
  wave: OscillatorType,
  volume: number,
  glide?: number,
) {
  const ctx = bus.context;
  const osc = ctx.createOscillator(),
    env = ctx.createGain(),
    t = ctx.currentTime + delay;
  osc.type = wave;
  osc.frequency.setValueAtTime(hz, t);
  if (glide) osc.frequency.exponentialRampToValueAtTime(glide, t + length);
  env.gain.setValueAtTime(0.0001, t);
  env.gain.exponentialRampToValueAtTime(volume, t + 0.016);
  env.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(env).connect(bus);
  osc.start(t);
  osc.stop(t + length + 0.02);
}

export function cue(
  kind: 'magic' | 'enemy' | 'critical' | 'shield' | 'hit' | 'reward' | 'open' | 'correct' | 'wrong',
  stage = 0,
) {
  if (document.hidden) return;
  const ctx = enableSound();
  if (!ctx) return;
  const pitch = stages[stage].pitch;
  const seq = {
    magic: [493, 740, 988],
    enemy: [pitch, pitch * 0.66, pitch * 0.75],
    critical: [523, 784, 1046, 1568],
    shield: [440, 659, 880],
    reward: [659, 988, 1320, 1568],
    open: [392, 493, 587, 784, 988, 1174],
    hit: [240, 123],
    correct: [659, 988],
    wrong: [262, 196],
  }[kind];
  const impact = kind === 'hit';
  seq.forEach((freq, i) =>
    note(
      ctx.destination,
      freq,
      i * 0.07,
      impact ? 0.19 : 0.36,
      impact || kind === 'enemy' ? 'triangle' : 'sine',
      impact ? 0.09 : 0.066,
      impact ? 48 : undefined,
    ),
  );
}

// Keep listening questions audible, and stop the sequencer when the page is hidden.
export function useMusic(stage: number | undefined, enabled: boolean, quiet: boolean) {
  useEffect(() => {
    if (!enabled || stage === undefined) return;
    const ctx = enableSound();
    if (!ctx) return;
    const bus = ctx.createGain();
    bus.connect(ctx.destination);
    const [bpm, key, melody, bass] = music[stage];
    const dur = 30 / bpm;
    let step = 0;
    const hz = (offset: number) => 261.6256 * Math.pow(2, (offset + key) / 12);
    const beat = () => {
      if (document.hidden || ctx.state !== 'running') return;
      const i = step++ % 32,
        root = bass[Math.floor(i / 8)];
      if (i % 8 !== 7) note(bus, hz(melody[i % 16] + 12), 0, dur * 1.8, 'triangle', 0.105);
      if (i % 2 === 0) note(bus, hz(root - 12), 0, dur * 3, 'sine', 0.14);
      else note(bus, hz(root + 7), 0, dur * 2, 'sine', 0.08);
    };
    function duck() {
      const snap = audio.getSnapshot();
      const low = quiet || document.hidden || snap.currentlyPlayingKey || snap.loadingKey;
      bus.gain.setTargetAtTime(low ? 0.018 : 0.25, bus.context.currentTime, 0.04);
    }
    bus.gain.value = 0;
    duck();
    const unsubscribe = audio.subscribe(duck);
    document.addEventListener('visibilitychange', duck);
    beat();
    const timer = window.setInterval(beat, dur * 1000);
    return () => {
      clearInterval(timer);
      unsubscribe();
      document.removeEventListener('visibilitychange', duck);
      bus.disconnect();
    };
  }, [stage, enabled, quiet]);
}
