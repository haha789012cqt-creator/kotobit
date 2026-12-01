import { ArrowRight, Film, Waves } from 'lucide-react';
import { useMemo } from 'react';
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

  if (anime.length > 0) return <section className="vocab-banner anime-banner" aria-label="视频词库">
    <div className="banner-content">
      <h1>看动漫学日语</h1>
      <div className="anime-works" role="group" aria-label="动漫作品">
        {anime.map(item => {
          const title = item.name.match(/《[^》]+》/g)?.join('、') || item.name;
          const current = activeId === item.id;
          return <button type="button" className="anime-work" key={item.id} aria-pressed={current}
            title={item.name} onClick={() => onOpen(item)}>
            <strong>{title}</strong>
            <span>{current ? '继续学习' : `${item.word_count} 词`}<ArrowRight size={15} /></span>
          </button>;
        })}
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
