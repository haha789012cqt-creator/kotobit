import { useState } from 'react';
import watchPoster from '../assets/guest-scenes/watch-out.webp';
import watchVideo from '../assets/guest-scenes/watch-out.mp4';
import worryPoster from '../assets/guest-scenes/worry-about.webp';
import worryVideo from '../assets/guest-scenes/worry-about.mp4';
import './GuestScene.css';

const scenes = [
  {
    film: 'Elephants Dream', video: watchVideo, poster: watchPoster,
    question: '这两声呼喊是什么意思？', choices: ['让对方看风景', '提醒对方小心', '叫对方等一等'], answer: 1,
    line: 'Watch out! Watch out!', lesson: '小心！当心！看到眼前有危险时，可以直接喊 “Watch out!”。',
    credit: '© 2006 Blender Foundation / Netherlands Media Art Institute / www.elephantsdream.org',
    source: 'https://orange.blender.org/blog/creative-commons-license-2/', license: '2.5',
  },
  {
    film: 'Tears of Steel', video: worryVideo, poster: worryPoster,
    question: '说这句话的人想做什么？', choices: ['安慰对方', '向对方道歉', '让对方快一点'], answer: 0,
    line: 'Nothing to worry about.', lesson: '没什么好担心的。口语中可以省略开头的 “There’s”。',
    credit: '(CC) Blender Foundation | mango.blender.org',
    source: 'https://mango.blender.org/sharing/', license: '3.0',
  },
];

export function GuestScene() {
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const scene = scenes[index];
  function next() {
    setIndex((index + 1) % scenes.length);
    setPicked(null);
    setUnavailable(false);
  }
  return <section className="guest-scene" aria-label="免登录视频练习">
    <div className="guest-scene-heading"><strong>试看一道原声题</strong><span lang="en">{scene.film}</span></div>
    <video key={scene.video} aria-label={`${scene.film} 英语原声片段`} controls playsInline preload="none"
      poster={scene.poster} src={scene.video} onError={() => setUnavailable(true)} />
    <div className="guest-scene-body">
      {unavailable && <p role="status">视频暂时无法播放。原句为 <span lang="en">{scene.line}</span></p>}
      <h2>{scene.question}</h2>
      <div className="guest-scene-choices">{scene.choices.map((choice, number) => <button type="button" key={choice}
        className="btn small" disabled={picked !== null} aria-pressed={picked === number}
        data-correct={picked !== null && scene.answer === number} onClick={() => setPicked(number)}>{choice}</button>)}</div>
      {picked !== null && <div className="guest-scene-answer" role="status">
        <strong>{picked === scene.answer ? '答对了' : `答案是「${scene.choices[scene.answer]}」`}</strong>
        <p lang="en">{scene.line}</p><p>{scene.lesson}</p>
        <button className="text-btn" type="button" onClick={next}>换一道</button>
      </div>}
      <details className="guest-scene-credit"><summary>片段来源</summary>
        <p>{scene.credit} · 英语原声节选，含教学翻译。</p>
        <a href={scene.source} target="_blank" rel="noreferrer">作品授权说明</a>{' · '}
        <a href={`https://creativecommons.org/licenses/by/${scene.license}/`} target="_blank" rel="noreferrer">CC BY {scene.license}</a>
      </details>
    </div>
  </section>;
}
