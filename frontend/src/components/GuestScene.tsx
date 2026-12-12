import { Headphones, Pause, Play, RotateCcw } from 'lucide-react';
import { useRef, useState } from 'react';
import { decks } from '../lib/api';
import { parseStudyLink } from '../lib/studyLinks';
import { useLoad } from '../lib/ui';
import phonePoster from '../assets/guest-scenes/guest-kosys-phone.webp';
import phoneVideo from '../assets/guest-scenes/guest-kosys-phone.mp4';
import phoneCaptions from '../assets/guest-scenes/guest-kosys-phone.vtt?url';
import taroPoster from '../assets/guest-scenes/guest-taro-bridge.webp';
import taroVideo from '../assets/guest-scenes/guest-taro-bridge.mp4';
import taroCaptions from '../assets/guest-scenes/guest-taro-bridge.vtt?url';
import watchPoster from '../assets/guest-scenes/watch-out.webp';
import watchVideo from '../assets/guest-scenes/watch-out.mp4';
import worryPoster from '../assets/guest-scenes/worry-about.webp';
import worryVideo from '../assets/guest-scenes/worry-about.mp4';
import './GuestScene.css';

type Language = 'ja' | 'en';
interface Sample {
  id: string; deck: string; word: string; film: string; audioLabel: string;
  video?: string; poster?: string; captions?: string;
  official?: { youtubeId: string; start: number; end: number };
  question: string; choices: string[]; answer: number; line: string; lesson: string;
  credit: string; source: string; license?: string; voiceLicense?: boolean;
}

const byLanguage: Record<Language, Sample[]> = { ja: [
  {
    id: 'anime-kosys', deck: 'anime-kosys', word: '申す', film: 'こうしす！', video: phoneVideo, poster: phonePoster, captions: phoneCaptions, audioLabel: '日语原声',
    question: '她接起电话后，在向对方说明什么？', choices: ['下一班列车的到站时间', '自己的部门和姓名', '办公室周五的值班安排'], answer: 1,
    line: 'お電話ありがとうございます。京姫鉄道広報課、英賀保と申します。',
    lesson: '感谢您的来电，这里是京姬铁路公关科，我姓英贺保。「～と申します」是自我介绍时的谦逊表达。',
    credit: '《こうしす！》第 3 话 Part 1，© 2017 OPAP-JP contributors (https://opap.jp/contributors)。Kotobit 节选、转码并配学习字幕。',
    source: 'https://opap.jp/contributors/kosys_ep03.html', license: '4.0',
  },
  {
    id: 'anime-taro-train', deck: 'anime-taro-train', word: '鉄橋', film: '太郎的火车', audioLabel: '合成旁白', voiceLicense: true, video: taroVideo, poster: taroPoster, captions: taroCaptions,
    question: '火车正从哪里驶过？', choices: ['山洞', '铁桥', '车站月台'], answer: 1,
    line: '汽車が鉄橋を渡ります。', lesson: '火车驶过铁桥。「橋を渡る」里的「を」标记经过的地方。',
    credit: '村田安司《太郎さんの汽車》(1929)，公有领域。Kotobit 节选并配原创日语合成旁白。HTS Voice Mei © 2009–2013 Nagoya Institute of Technology / MMDAgent Project Team。',
    source: 'https://commons.wikimedia.org/wiki/File:Tar%C3%B4-san_no_kisha_(1929).webm', license: '3.0',
  },
  {
    id: 'anime-seitokai-ana', deck: 'anime-seitokai-ana', word: '遅刻', film: '学生会也有洞！', audioLabel: '官方预告原声',
    official: { youtubeId: 'nHiaLaCVxmg', start: 34, end: 37 },
    question: '这句短促的提醒是在说什么？', choices: ['要放假了', '要改教室了', '要迟到了'], answer: 2,
    line: '遅刻だ！', lesson: '要迟到了！「遅刻」（ちこく）指未能按时到达学校、上班地点或约定地点。',
    credit: '《生徒会にも穴はある！》主预告片第 2 弹。© むちまろ／講談社・アニプレックス。通过发行方播放器观看 00:34–00:37。',
    source: 'https://nama-anaru.com/news/?article_id=71302',
  },
], en: [
  {
    id: 'watch-out', deck: 'en-scene-clips', word: 'watch out', film: 'Elephants Dream', audioLabel: '英语原声', video: watchVideo, poster: watchPoster,
    question: '这两声呼喊是什么意思？', choices: ['让对方看风景', '提醒对方小心', '叫对方等一等'], answer: 1,
    line: 'Watch out! Watch out!', lesson: '小心！当心！看到眼前有危险时，可以直接喊 “Watch out!”。',
    credit: '© 2006 Blender Foundation / Netherlands Media Art Institute / www.elephantsdream.org',
    source: 'https://orange.blender.org/blog/creative-commons-license-2/', license: '2.5',
  },
  {
    id: 'worry-about', deck: 'en-scene-clips', word: 'worry about', film: 'Tears of Steel', audioLabel: '英语原声', video: worryVideo, poster: worryPoster,
    question: '说这句话的人想做什么？', choices: ['安慰对方', '向对方道歉', '让对方快一点'], answer: 0,
    line: 'Nothing to worry about.', lesson: '没什么好担心的。口语中可以省略开头的 “There’s”。',
    credit: '(CC) Blender Foundation | mango.blender.org',
    source: 'https://mango.blender.org/sharing/', license: '3.0',
  },
] };

export function GuestScene({ onContinue }: { onContinue: (deck: string, word: string) => void }) {
  const links = useLoad(decks.guestSamples);
  const localVideo = useRef<HTMLVideoElement>(null);
  const [blind,setBlind] = useState(false);
  const [started,setStarted] = useState(false);
  const [playing,setPlaying] = useState(false);
  const [showOfficial, setShowOfficial] = useState(false);
  const [lang, setLang] = useState<Language>('ja');
  const [index, setIndex] = useState(() => {
    const target = parseStudyLink(window.location.hash);
    return target && 'deck' in target ? Math.max(0, byLanguage.ja.findIndex(item => item.deck === target.deck)) : 0;
  });
  const [picked, setPicked] = useState<number | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const scenes = byLanguage[lang];
  const scene = scenes[index];
  const hidden = blind && picked === null && !scene.official;
  function play(restart = false) {
    const video = localVideo.current;
    if (!video) return;
    if (!video.paused && !restart) { video.pause(); return; }
    if (restart) video.currentTime = 0;
    setUnavailable(false);
    void video.play().catch(err => {
      if (err.name !== 'AbortError' && video === localVideo.current) setUnavailable(true);
    });
  }
  function choose(nextLang: Language, nextIndex: number) {
    localVideo.current?.pause();
    setPlaying(false);
    setStarted(false);
    setLang(nextLang);
    setIndex(nextIndex);
    setPicked(null);
    setUnavailable(false);
    setShowOfficial(false);
  }
  return <section className="guest-scene" aria-label="免登录视频练习">
    <div className="guest-scene-heading">
      <div className="segments compact" role="group" aria-label="试听语言">
        <button type="button" aria-pressed={lang === 'ja'} onClick={() => choose('ja', 0)}>日语动画</button>
        <button type="button" aria-pressed={lang === 'en'} onClick={() => choose('en', 0)}>英语电影</button>
      </div>
      <label className="guest-picker"><span className="sr-only">试听作品</span>
        <select value={scene.id} onChange={event => choose(lang, scenes.findIndex(item => item.id === event.target.value))}>
          {scenes.map(item => <option value={item.id} key={item.id}>{item.film} · {item.audioLabel}</option>)}
        </select>
      </label>
      {!scene.official && <button type="button" className="btn small guest-blind" aria-pressed={blind}
        onClick={() => {setBlind(!blind);setPicked(null);}}><Headphones size={15}/>盲听</button>}
    </div>
    {scene.official ? <div className="guest-official">
      {showOfficial
        ? <iframe title={`${scene.film} 官方预告片段`}
            src={`https://www.youtube-nocookie.com/embed/${scene.official.youtubeId}?autoplay=1&playsinline=1&start=${scene.official.start}&end=${scene.official.end}`}
            referrerPolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; fullscreen" allowFullScreen />
        : <button type="button" className="btn primary" onClick={() => setShowOfficial(true)}>播放官方片段</button>}
      <a href={`https://www.youtube.com/watch?v=${scene.official.youtubeId}&t=${scene.official.start}s`}
        target="_blank" rel="noreferrer">在 YouTube 观看此处</a>
    </div> : <div className="guest-screen" data-hidden={hidden}>
      <video ref={localVideo} aria-hidden={hidden} tabIndex={hidden ? -1 : 0} onPlaying={() => {setStarted(true); setPlaying(true);}} onPause={() => setPlaying(false)} key={scene.video} aria-label={`${scene.film} 视频练习`} controls={started && !hidden} playsInline preload="none"
      poster={scene.poster} src={scene.video} onError={() => setUnavailable(true)}>
      {scene.captions && <track kind="captions" label="日中双语" srcLang="ja" src={scene.captions} />}
    </video>
      {!hidden && !started && <button className="guest-start" aria-label="播放试听片段" onClick={() => play()}>
        <span><Play size={23} fill="currentColor"/></span>
      </button>}
      {hidden && <button className="guest-blind-play" onClick={() => play()}>
        <span>{playing ? <Pause fill="currentColor"/> : <Play fill="currentColor"/>}</span>
        {playing ? '暂停播放' : scene.voiceLicense ? '播放合成旁白' : '播放原声'}
      </button>}
    </div>}
    <div className="guest-scene-body">
      {unavailable && <p role="status">视频暂时无法播放。原句为 <span lang={lang}>{scene.line}</span></p>}
      <h2>{scene.question}</h2>
      <div className="guest-scene-choices">{scene.choices.map((choice, number) => <button type="button" key={choice}
        className="btn small" disabled={picked !== null} aria-pressed={picked === number}
        data-correct={picked !== null && scene.answer === number} onClick={() => setPicked(number)}>{choice}</button>)}</div>
      {picked !== null && <div className="guest-scene-answer" role="status">
        <strong>{picked === scene.answer ? '答对了' : `答案是「${scene.choices[scene.answer]}」`}</strong>
        <p lang={lang}>{scene.line}</p><p>{scene.lesson}</p>
        <div className="inline-wrap">
          {scene.video && <button className="text-btn" type="button" onClick={() => play(true)}><RotateCcw size={14}/>重播片段</button>}
          <button className="text-btn" type="button" onClick={() => choose(lang, (index + 1) % scenes.length)}>换一道</button>
          {Array.isArray(links.data) && links.data.some(link => link.deck === scene.deck && link.word === scene.word) &&
            <button type="button" className="btn small" onClick={() => {
              localVideo.current?.pause();
              setShowOfficial(false);
              onContinue(scene.deck, scene.word);
            }}>登录后继续学「{scene.word}」</button>}
        </div>
      </div>}
      <details className="guest-scene-credit"><summary>片段来源</summary>
        <p>{scene.credit}{lang === 'en' && ' · 英语原声节选，含教学翻译。'}</p>
        <a href={scene.source} target="_blank" rel="noreferrer">作品来源</a>
        {scene.license && <>{' · '}<a href={`https://creativecommons.org/licenses/by/${scene.license}/`} target="_blank" rel="noreferrer">{scene.voiceLicense && '音色许可 · '}CC BY {scene.license}</a></>}
      </details>
    </div>
  </section>;
}
