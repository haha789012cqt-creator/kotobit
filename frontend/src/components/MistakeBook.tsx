import { ArrowLeft, ArrowRight, BookOpenText, Check, CircleAlert, Eye, EyeOff, Search, Zap } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { errorMessage, review } from '../lib/api';
import type { Lang, MistakeScope, MistakeWord } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { decksForLang, groupDecksByCategory, useLoad } from '../lib/ui';
import { DictionaryCredit } from './DictionaryCredit';
import { HistoryButton } from './WordHistory';
import { SpeakButton } from './SpeakButton';
import { Empty, ErrorNotice, LangBadge, Loading, Modal } from './Ui';
import './mistakes.css';

const scopes = [
  ['all', '所有错词'],
  ['recent', '近七天'],
  ['due', '已到期'],
] as const;
const formatter = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric' });
const pageSize = 12;
const maxSelection = 20;
type Selected = Pick<MistakeWord, 'id' | 'text' | 'lang'>;

function Entry({
  word,
  masked,
  selected,
  disabled,
  toggle,
  master,
}: {
  word: MistakeWord;
  masked: boolean;
  selected: boolean;
  disabled: boolean;
  toggle: () => void;
  master: () => void;
}) {
  const [revealed, setRevealed] = useState(false);
  return (
    <article className="mistake-item" data-checked={selected}>
      <div className="section-row">
        <label className="mistake-pick">
          <input
            type="checkbox"
            aria-label={'选择 ' + word.text}
            checked={selected}
            onChange={toggle}
            disabled={disabled}
          />
          <strong lang={word.lang}>{word.text}</strong>
        </label>
        <HistoryButton word={word} compact/>
        <SpeakButton text={word.text} lang={word.lang} reading={word.reading} label={'播放 ' + word.text} />
      </div>
      {masked && !revealed ? (
        <button className="mistake-reveal" onClick={() => setRevealed(true)}>
          <Eye size={15} />
          揭晓释义
        </button>
      ) : (
        <div className="mistake-meaning">
          {word.reading && <small lang={word.lang}>{word.reading}</small>}
          <p>{word.meaning_zh}</p>
          {word.dictionary_credit && <DictionaryCredit credit={word.dictionary_credit} />}
          {masked && (
            <button className="text-btn" onClick={() => setRevealed(false)}>
              重新遮住
            </button>
          )}
        </div>
      )}
      <div className="mistake-meta">
        <LangBadge lang={word.lang} />
        <span>
          错 {word.wrong_count} 次{word.last_wrong_at ? ' · ' + formatter.format(new Date(word.last_wrong_at)) : ''}
        </span>
        <button className="text-btn" onClick={master}>
          <Zap size={13} />
          标为已掌握
        </button>
      </div>
    </article>
  );
}

export function MistakeBookPanel({
  hasRound,
  onResume,
  onMastered,
  onStartMistakeDrill,
}: {
  hasRound: boolean;
  onResume: () => void;
  onMastered: () => void;
  onStartMistakeDrill: (ids: number[]) => void;
}) {
  const { decks, user, hasPerm, openReading } = useApp();
  const owner = user!.id;
  const [lang, setLang] = useState<Lang | ''>('');
  const [deck, setDeck] = useState('');
  const [scope, setScope] = useState<MistakeScope>('all');
  const [offset, setOffset] = useState(0);
  const [input, setInput] = useState('');
  const [q, setQuery] = useState('');
  const [mask, setMask] = useState(false);
  const [picked, setPicked] = useState<Selected[]>([]);
  const [target, setTarget] = useState<MistakeWord>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const load = useCallback(
    (signal: AbortSignal) =>
      review.mistakes(
        {
          lang: lang || undefined,
          deck_id: deck || undefined,
          scope,
          offset,
          q,
          limit: pageSize,
          expected_user_id: owner,
        },
        signal,
      ),
    [lang, deck, scope, offset, q, owner],
  );
  const page = useLoad(load);
  const items = page.data?.items ?? [];
  const total = page.data?.total ?? 0;
  const candidates = picked.length ? picked : items;
  const [en, ja] = (['en', 'ja'] as const).map((l) => candidates.filter((w) => w.lang === l));
  const reading = (en.length >= ja.length ? en : ja).slice(0, 12);
  const canRead = hasPerm('ai.story') && hasPerm('vocab.read');
  const readingOk = reading.length >= 4 && (!picked.length || reading.length === picked.length);
  function reset() {
    setOffset(0);
    setPicked([]);
    audio.stop();
  }
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (q !== input.trim()) {
        reset();
        setQuery(input.trim());
      }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [input, q]);
  useEffect(() => () => audio.stop(), []);

  async function master() {
    if (!target || saving) return;
    setSaving(true);
    setError('');
    try {
      await review.master(target.id, owner);
      setPicked((previous) => previous.filter((w) => w.id !== target.id));
      setTarget(undefined);
      if (offset && items.length === 1) setOffset(offset - pageSize);
      else page.retry();
      onMastered();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }
  const loading = input.trim() !== q || !page.data;
  return (
    <section className="mistake-book stack" aria-label="我的错题本">
      <div className="card mistake-tools">
        <div className="section-row">
          <div className="segments" aria-label="错词范围">
            {scopes.map(([id, label]) => (
              <button
                key={id}
                aria-pressed={scope === id}
                onClick={() => {
                  if (scope !== id) {
                    setScope(id);
                    reset();
                  }
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <button className="btn small" aria-pressed={mask} onClick={() => setMask(!mask)}>
            {mask ? (
              <>
                <Eye size={15} />
                显示释义
              </>
            ) : (
              <>
                <EyeOff size={15} />
                遮住释义
              </>
            )}
          </button>
        </div>
        <div className="mistake-filters">
          <select
            className="field"
            aria-label="错词语言"
            value={lang}
            onChange={(e) => {
              setLang(e.target.value as Lang | '');
              setDeck('');
              reset();
            }}
          >
            <option value="">全部语言</option>
            <option value="en">英语</option>
            <option value="ja">日语</option>
          </select>
          <select
            className="field"
            aria-label="错词词库"
            value={deck}
            onChange={(e) => {
              setDeck(e.target.value);
              reset();
            }}
          >
            <option value="">全部词库</option>
            {groupDecksByCategory(decksForLang(decks ?? [], lang)).map((g) => (
              <optgroup key={g.category} label={g.label}>
                {g.decks.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          <label>
            <Search size={16} />
            <input
              className="field"
              type="search"
              value={input}
              maxLength={200}
              aria-label="搜索错词"
              placeholder="搜索单词、读音或释义"
              onChange={(e) => setInput(e.target.value)}
            />
          </label>
        </div>
        {hasRound && (
          <div className="notice">
            <CircleAlert size={16} />
            上次练习尚未结束
            <button className="text-btn" onClick={onResume}>
              继续上次练习
            </button>
          </div>
        )}
        {candidates.length > 0 && (
          <div className="inline-wrap">
            {!hasRound && (
              <button
                className="btn primary"
                disabled={loading}
                onClick={() => onStartMistakeDrill(candidates.map((w) => w.id))}
              >
                {picked.length ? `练选中的 ${picked.length} 词` : `练本页 ${items.length} 词`}
                <ArrowRight size={15} />
              </button>
            )}
            {canRead && readingOk && (
              <button
                className="btn"
                disabled={loading}
                onClick={() =>
                  openReading({
                    lang: reading[0].lang,
                    word_ids: reading.map((w) => w.id),
                    words: reading.map((w) => w.text),
                  })
                }
              >
                <BookOpenText size={15} />
                用错词生成定制阅读
              </button>
            )}
            {picked.length > 0 && (
              <button className="text-btn" onClick={() => setPicked([])}>
                清空选择
              </button>
            )}
          </div>
        )}
        {picked.length > 0 && (
          <p className="small-copy muted">
            已选 {picked.length} / {maxSelection} 词，翻页保留，切换筛选后清空。
            {canRead && !readingOk && '选 4 至 12 个同语种的词可生成阅读。'}
          </p>
        )}
      </div>
      {page.error ? (
        <ErrorNotice message={page.error} retry={page.retry} />
      ) : loading ? (
        <Loading label="正在整理错词…" />
      ) : !items.length ? (
        <div className="card">
          <Empty
            title={scope === 'all' && !lang && !deck && !q ? '暂时没有错词' : '没有匹配的错词'}
            description={
              scope === 'due' ? '现在没有需要复习的错词，稍后再来。' : '修改筛选条件，或到今日学习继续练习。'
            }
          />
        </div>
      ) : (
        <>
          <div className="section-row mistake-nav">
            <strong>
              {scope === 'recent' ? '近七天失误' : scope === 'due' ? '已到期错词' : '全部错词'} · {total} 词
            </strong>
            <div className="inline-wrap">
              <button
                className="icon-btn"
                aria-label="上一页"
                disabled={!offset}
                onClick={() => setOffset(offset - pageSize)}
              >
                <ArrowLeft size={15} />
              </button>
              <span>
                {offset / pageSize + 1} / {Math.ceil(total / pageSize)}
              </span>
              <button
                className="icon-btn"
                aria-label="下一页"
                disabled={offset + items.length >= total}
                onClick={() => setOffset(offset + pageSize)}
              >
                <ArrowRight size={15} />
              </button>
            </div>
          </div>
          <div className="mistake-grid">
            {items.map((word) => {
              const selected = picked.some((w) => w.id === word.id);
              return (
                <Entry
                  key={word.id + '/' + mask}
                  word={word}
                  masked={mask}
                  selected={selected}
                  disabled={!selected && picked.length >= maxSelection}
                  master={() => {
                    setError('');
                    setTarget(word);
                  }}
                  toggle={() =>
                    setPicked((current) =>
                      selected
                        ? current.filter((w) => w.id !== word.id)
                        : [...current, { id: word.id, text: word.text, lang: word.lang }],
                    )
                  }
                />
              );
            })}
          </div>
        </>
      )}
      {target && (
        <Modal title="标为已掌握" busy={saving} onClose={() => setTarget(undefined)}>
          <p>「{target.text}」将移出错题本，常规复习将长期跳过这个词。原有评分记录会保留。</p>
          {error && <ErrorNotice message={error} />}
          <div className="inline-wrap">
            <button className="btn" disabled={saving} onClick={() => setTarget(undefined)}>
              取消
            </button>
            <button className="btn primary" disabled={saving} onClick={master}>
              <Check size={16} />
              确认标熟
            </button>
          </div>
        </Modal>
      )}
    </section>
  );
}
