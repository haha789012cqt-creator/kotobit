import { ArrowRight, Film, Waves } from 'lucide-react';
import { useMemo } from 'react';
import kosysCab from '../assets/anime-covers/kosys-cab.webp';
import type { Deck } from '../lib/api';
import { animeVideoDecks, sceneClipDecks } from '../lib/sceneMedia';

export function VocabBanner({ decks, activeId, total, onOpen }: {
  decks: Deck[]; activeId: string; total?: number; onOpen: (deck: Deck) => void;
}) {
  const anime = useMemo(() => animeVideoDecks(decks), [decks]);
  const clips = sceneClipDecks(decks);
  const otherVideos = clips.length > 0 ? <div className="inline-wrap banner-secondary" role="group" aria-label="电影与实拍词库">
    {clips.map(item => <button type="button" key={item.id} className="text-btn" aria-pressed={activeId === item.id}
      onClick={() => onOpen(item)}><Film size={14} />{item.id === 'ja-scene-clips' ? '日语实拍场景' : '英语电影原声'}</button>)}
  </div> : null;

  const featured = anime.find(item => item.id === 'anime-kosys');
  const otherWorks = featured ? anime.filter(item => item !== featured) : anime;
  if (anime.length > 0) return <section className="vocab-banner anime-banner" aria-label="视频词库">
    <div className="banner-content">
      <h1>看动漫学日语</h1>
      <div className={`anime-works${featured ? ' has-cover' : ''}`} role="group" aria-label="动漫作品">
        {featured && <div className="anime-feature">
          <button type="button" className="anime-cover" title={featured.name} aria-pressed={activeId === featured.id}
            onClick={() => onOpen(featured)}>
            <img src={kosysCab} width="480" height="270" alt="" />
            <span className="anime-cover-info">
              <strong lang="ja">こうしす！</strong>
              <span>铁路公司的职场日语 · {featured.word_count} 词</span>
            </span>
            <span className="anime-cover-action">{activeId === featured.id ? '继续学习' : '进入词书'}<ArrowRight size={14} /></span>
          </button>
          <details className="anime-cover-credit">
            <summary>画面 © 2019 OPAP-JP contributors</summary>
            <p>第 3 话 Part 2 · 驾驶室通话画面，截帧用于本词库封面。</p>
            <div className="inline-wrap">
              <a href="https://www.youtube.com/watch?v=FzuYg6e4naE" target="_blank" rel="noopener noreferrer">官方原片</a>
              <a href="https://opap.jp/contributors/kosys_ep03.html" target="_blank" rel="noopener noreferrer">逐集署名</a>
              <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>
            </div>
          </details>
        </div>}
        {otherWorks.length > 0 && <div className="anime-work-list">
          {otherWorks.map(item => {
            const title = item.name.match(/《[^》]+》/g)?.join('、') || item.name;
            const current = activeId === item.id;
            return <button type="button" className="anime-work" key={item.id} aria-pressed={current}
              title={item.name} onClick={() => onOpen(item)}>
              <strong>{title}</strong>
              <span>{current ? '继续学习' : `${item.word_count} 词`}<ArrowRight size={15} /></span>
            </button>;
          })}
        </div>}
      </div>
      {otherVideos}
    </div>
  </section>;

  return <section className="vocab-banner">
    <div className="banner-content">
      <p className="eyebrow"><i /> KOTOBIT · 01 VOCABULARY STUDIO</p>
      <h1>词汇训练<span>。</span></h1>
      <p>点词即读、假名可控、动漫与现实双语境对照，让每个词长在画面与声音里。</p>
      {otherVideos ?? <div className="inline-wrap banner-languages">
        <span className="banner-pill pill-en">EN <small>English</small></span>
        <span className="banner-pill pill-ja">JA <small>日本語</small></span>
        <span className="banner-pill pill-count">{total !== undefined ? `${total} 词条` : `${decks.length} 套词库`}</span>
      </div>}
    </div>
    <div className="banner-art" aria-hidden="true">
      <div className="art-orb art-orb-1" /><div className="art-orb art-orb-2" />
      <div className="art-card art-en"><small>EN · IPA</small><strong>Aa</strong></div>
      <div className="art-card art-ja" lang="ja"><small>JA · 仮名</small><strong>あ</strong></div>
      <span className="art-wave"><Waves size={26} strokeWidth={1.6} /></span>
    </div>
  </section>;
}
