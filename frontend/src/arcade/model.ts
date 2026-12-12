import { createContext, useContext } from 'react';
import type { Lang } from '../lib/api';

export const stages = [
  {
    name: '风铃溪谷',
    enemy: '铃芽怪',
    scene: 'brook',
    treasure: '青叶风铃',
    spell: '旋叶弹',
    shot: 12,
    color: '#95ff6b',
    pitch: 690,
    ja: '问候与鼓励',
    en: '提醒与回应',
  },
  {
    name: '红枫山谷',
    enemy: '焰尾狐',
    scene: 'maple',
    treasure: '赤枫御守',
    spell: '双尾流火',
    shot: 13,
    color: '#ff9544',
    pitch: 270,
    ja: '前辈与同事',
    en: '说与听',
  },
  {
    name: '珊瑚王庭',
    enemy: '潮汐水母',
    scene: 'reef',
    treasure: '潮汐珍珠',
    spell: '泡泡涟漪',
    shot: 14,
    color: '#50eaff',
    pitch: 520,
    ja: '感受与语气',
    en: '情绪与回忆',
  },
  {
    name: '蒸汽云港',
    enemy: '发条飞鸮',
    scene: 'port',
    treasure: '云港怀表',
    spell: '齿轮回旋',
    shot: 3,
    color: '#ffcd59',
    pitch: 333,
    ja: '职场委托',
    en: '进度与指令',
  },
  {
    name: '极光雪原',
    enemy: '霜角狼',
    scene: 'snow',
    treasure: '极光雪晶',
    spell: '冰晶风暴',
    shot: 4,
    color: '#9defff',
    pitch: 910,
    ja: '应急处理',
    en: '危险与判断',
  },
  {
    name: '月影古堡',
    enemy: '夜翼龙王',
    scene: 'castle',
    treasure: '月影王冠',
    spell: '紫电龙息',
    shot: 15,
    color: '#cf80ff',
    pitch: 150,
    ja: '综合挑战',
    en: '综合挑战',
  },
];

export const modes = {
  quest: '单词远征',
  listen: '听音快车',
  match: '词义连连看',
  order: '台词拼图',
  dash: '限时快答',
  review: '听音复习',
};
export type MiniMode = Exclude<keyof typeof modes, 'quest'>;
export interface Clip {
  id: number;
  example_id: number;
  lang: Lang;
  text: string;
  yomi: string;
  meaning: string;
  deck: string;
  line: string;
  zh: string;
  source: string;
  duration: number;
  parts: string[];
  video: string;
  audio: string;
  image: string;
  saved: boolean;
  island: string | null;
}
export interface Move {
  correct: boolean;
  choice: number;
  xp: number;
  damage: number;
  heal: number;
  blocked: boolean;
  crit: boolean;
  review: boolean;
  level_up: boolean;
}
export interface Battle {
  stage: number;
  hp: number;
  foe: number;
  total: number;
  correct: number;
  word: number;
  kind: 'read' | 'hear' | 'recall';
  options: number[];
  hidden: number[];
  errors: number[];
  combo: number;
  best: number;
  xp: number;
  bonus: number;
  retry: boolean;
  potion_used: boolean;
  hint_used: boolean;
  shield_used: boolean;
  result: 'win' | 'loss' | null;
  finished: boolean;
  move: Move | null;
}
export interface GameRecord {
  lang: Lang;
  mode: keyof typeof modes;
  stage: number | null;
  win: boolean | null;
  at: string;
  right: number;
  total: number;
  streak: number;
  xp: number;
}
interface Campaign {
  current: number;
  runs: Partial<Record<number, Battle>>;
  best: Partial<Record<number, number>>;
}
export interface Snapshot {
  revision: number;
  profile: {
    xp: number;
    goal: number;
    day: string;
    seen: number[];
    earned: number[];
    fixed: number[];
    missed: number[];
    paths: Record<Lang, Campaign>;
    history: GameRecord[];
  };
}
export interface Library extends Snapshot {
  cards: Clip[];
  levels: number[];
  groups: Record<Lang, number[][]>;
  enemies: [number, number][];
}
export type PickResult = { word: number; choice: number };
export type Command =
  | { action: 'stage'; stage: number }
  | { action: 'answer'; choice: number }
  | { action: 'hint' | 'potion' | 'next' }
  | { action: 'goal'; goal: number }
  | { action: 'practice'; mode: MiniMode; answers: PickResult[] };

export function rank(xp: number, levels: number[]) {
  const last = levels[levels.length - 1];
  const base = levels.filter((v) => xp >= v).length;
  const start = levels[base - 1];
  const goal = levels[base] ? levels[base] - start : 100;
  return { level: base + Math.floor(Math.max(xp - last, 0) / 100), goal, progress: (xp - start) % goal };
}
export type Panel = 'map' | 'collection' | 'rules' | 'growth' | 'history' | 'goal' | 'credits' | 'book' | 'words';
export interface ArcadeSession {
  data: Library;
  lang: Lang;
  level: number;
  cards: Map<number, Clip>;
  deck: Clip[];
  busy: boolean;
  play: (cmd: Command, after?: (result: Snapshot) => void) => void;
  open: (dialog: Panel | null) => void;
  video: (card: Clip) => void;
  bookmark: (id: number, saved: boolean) => void;
  home: () => void;
  stage: (index: number) => void;
  practice: (mode: MiniMode, subset?: Clip[]) => void;
  sound: boolean;
}
export const ArcadeContext = createContext<ArcadeSession | null>(null);
export function useArcade() {
  const session = useContext(ArcadeContext);
  if (!session) throw new Error('Missing arcade session');
  return session;
}
