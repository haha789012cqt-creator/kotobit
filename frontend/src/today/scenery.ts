import coast from './art/train.webp';
import spring from './art/village-coral.webp';
import winter from './art/port-snow.webp';
import autumn from './art/maple-castle.webp';
import { stampIndex } from './travel';

const destinations = [
  { name: '风铃溪谷', image: spring, side: 0, line: '桥上有风，树下有一串刚响过的风铃。' },
  { name: '红枫山谷', image: autumn, side: 0, line: '我捡了片最红的枫叶，夹在你读到的那一页。' },
  { name: '珊瑚王庭', image: spring, side: 1, line: '我对着海螺念了五个词，你听见了吗？' },
  { name: '蒸汽云港', image: winter, side: 0, line: '寄信的飞艇穿过云层，正往你那儿飞。' },
  { name: '极光雪原', image: winter, side: 1, line: '天上有极光，雪地上有两排猫爪印。' },
  { name: '月影古堡', image: autumn, side: 1, line: '楼顶的月亮圆得刚好，借来盖了个邮戳。' },
  { name: '晴海车站', image: coast, side: 0, line: '给你留了靠窗的位置，下一站是大海。' },
];
export function scenery(day: string) {
  const place = destinations[stampIndex(day)];
  return { ...place, rows: place.image === coast ? 1 : 2 };
}
