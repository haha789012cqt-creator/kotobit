import { ArrowLeft, ArrowRight, BookOpenCheck, CalendarClock, NotebookPen, Save, Search } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, errorMessage, request } from '../lib/api';
import type { Word, Lang, Rating } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { useLoad } from '../lib/ui';
import { SpeakButton } from './SpeakButton';
import { Empty, ErrorNotice, LangBadge, Loading, Modal } from './Ui';
import './notebook.css';

type Term = Pick<Word, 'id' | 'text' | 'lang' | 'reading'>;
interface Note {
  text: string;
  version: number;
  updated_at: string | null;
}
interface History {
  note: Note;
  total: number;
  wrong: number;
  due_at: string | null;
  due_now: boolean;
  marked: boolean;
  reviews: { rating: Rating; reviewed_at: string }[];
}
interface Page {
  items: (Term & { body: string; updated_at: string })[];
  total: number;
}
const base = '/review/notes';
const levels = ['', '忘记', '困难', '记住', '简单'];
const date = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});
function stamp(raw: string) {
  return date.format(new Date(raw));
}

function RecordModal({ word, close }: { word: Term; close: (changed: boolean) => void }) {
  const { user } = useApp();
  const owner = user!.id;
  const path = base + '/' + word.id;
  const load = useCallback(
    (signal: AbortSignal) => request<History>(path + '?expected_user_id=' + owner, { signal }),
    [path, owner],
  );
  const { data, error, retry } = useLoad(load);
  const [saved, setSaved] = useState<Note>();
  const [draft, setDraft] = useState<string>();
  const [conflict, setConflict] = useState<Note>();
  const [warning, setWarning] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<'discard' | 'clear'>();
  const [index, setIndex] = useState(0);
  const note = saved ?? data?.note;
  const text = draft ?? note?.text ?? '';
  const dirty = !!note && text.trim() !== note.text;
  const chosen = data?.reviews[index];
  useEffect(() => {
    audio.stop();
    return () => audio.stop();
  }, []);
  function dismiss() {
    if (dirty) {
      setConfirm('discard');
      return;
    }
    close(!!saved);
  }
  async function save() {
    if (!note || busy || !dirty) return;
    setWarning('');
    setConfirm(undefined);
    setBusy(true);
    try {
      const update = await request<Note>(path, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, version: note.version, expected_user_id: owner }),
        signal: AbortSignal.timeout(18000),
      });
      setSaved(update);
      setDraft(undefined);
      setConflict(undefined);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          setConflict((await load(AbortSignal.timeout(15000))).note);
        } catch (failure) {
          setWarning(errorMessage(failure));
        }
      } else setWarning(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="学习记录" busy={busy} onClose={dismiss}>
      {error ? (
        <ErrorNotice message={error} retry={retry} />
      ) : !data ? (
        <Loading />
      ) : (
        <div className="note-record">
          <header>
            <div className="inline-wrap">
              <LangBadge lang={word.lang} />
              <h3 lang={word.lang}>{word.text}</h3>
              <SpeakButton text={word.text} lang={word.lang} reading={word.reading} />
            </div>
            {word.reading && <small lang={word.lang}>{word.reading}</small>}
            <p>
              <CalendarClock size={16} />{' '}
              {data.marked
                ? '已标为熟识'
                : data.due_at
                  ? (data.due_now ? '已到期 · ' : '下次复习 ') + stamp(data.due_at)
                  : '还没有安排复习'}
            </p>
          </header>
          {data.total > 0 && (
            <section className="note-scores">
              <div className="section-row">
                <strong>
                  评分 {data.total} 次 · 忘记 {data.wrong} 次
                </strong>
                <small>最近 {data.reviews.length} 次</small>
              </div>
              <div className="note-timeline">
                {data.reviews.map((review, i) => (
                  <button
                    type="button"
                    key={i}
                    data-rating={review.rating}
                    aria-pressed={index === i}
                    aria-label={stamp(review.reviewed_at) + ' ' + levels[review.rating]}
                    onClick={() => setIndex(i)}
                  >
                    {review.rating}
                  </button>
                ))}
              </div>
              {chosen && (
                <p aria-live="polite">
                  {stamp(chosen.reviewed_at)} · {levels[chosen.rating]} <small>北京时间</small>
                </p>
              )}
            </section>
          )}
          <label className="note-paper">
            <span>
              <NotebookPen size={17} />
              私人笔记
            </span>
            <textarea
              rows={4}
              value={text}
              onChange={(e) => {
                setDraft(e.target.value);
                setWarning('');
                setConfirm(undefined);
              }}
              readOnly={busy}
              aria-label="私人笔记"
              maxLength={1000}
              placeholder="写下容易混淆的意思，或给自己造个句子…"
            />
          </label>
          <div className="section-row note-caption">
            <span role="status">
              {dirty
                ? '尚未保存'
                : saved
                  ? saved.text
                    ? '笔记已保存'
                    : '已清空'
                  : note?.updated_at
                    ? '上次修改 ' + stamp(note.updated_at)
                    : '仅当前账号可见'}
            </span>
            <span>{text.length} / 1000</span>
          </div>
          {warning && <ErrorNotice message={warning} />}
          {confirm ? (
            <div className="note-conflict">
              <p>{confirm === 'clear' ? '确认清空这条私人笔记？' : '你还有没保存的修改。'}</p>
              <div className="inline-wrap">
                <button className="btn" onClick={() => setConfirm(undefined)}>
                  继续编辑
                </button>
                <button className="btn danger" onClick={() => (confirm === 'clear' ? void save() : close(!!saved))}>
                  {confirm === 'clear' ? '确认清空' : '放弃修改'}
                </button>
              </div>
            </div>
          ) : conflict ? (
            <div className="note-conflict">
              <b>其他页面更新了笔记</b>
              <p>{conflict.text || '另一处已清空笔记。'}</p>
              <div className="inline-wrap">
                <button
                  className="btn"
                  onClick={() => {
                    setSaved(conflict);
                    setDraft(undefined);
                    setConflict(undefined);
                  }}
                >
                  使用最新内容
                </button>
                <button
                  className="btn"
                  onClick={() => {
                    setSaved(conflict);
                    setConflict(undefined);
                  }}
                >
                  保留草稿继续编辑
                </button>
              </div>
            </div>
          ) : (
            <button
              className="btn primary"
              disabled={busy || !dirty}
              onClick={() => (text.trim() ? void save() : setConfirm('clear'))}
            >
              <Save size={16} />
              {busy ? '保存中…' : dirty && !text.trim() ? '清空笔记' : '保存笔记'}
            </button>
          )}
        </div>
      )}
    </Modal>
  );
}

export function HistoryButton({ word, compact = false }: { word: Term; compact?: boolean }) {
  const [open, setOpen] = useState(false);
  const { hasPerm } = useApp();
  if (!hasPerm('review.use')) return null;
  return (
    <>
      <button
        type="button"
        aria-label="学习记录"
        title="学习记录与私人笔记"
        className={compact ? 'icon-btn' : 'btn small'}
        onClick={() => setOpen(true)}
      >
        <NotebookPen size={15} />
        {!compact && '学习记录'}
      </button>
      {open && <RecordModal key={word.id} word={word} close={() => setOpen(false)} />}
    </>
  );
}

export function Notebook() {
  const { user } = useApp();
  const owner = user!.id;
  const [term, setTerm] = useState<Term>();
  const [search, setSearch] = useState('');
  const [q, setQuery] = useState('');
  const [lang, setLang] = useState<Lang | ''>('');
  const [offset, setOffset] = useState(0);
  useEffect(() => {
    const id = window.setTimeout(() => {
      setQuery(search.trim());
      setOffset(0);
    }, 240);
    return () => window.clearTimeout(id);
  }, [search]);
  const loader = useCallback(
    (signal: AbortSignal) => {
      return request<Page>(base + '/search', {
        signal,
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ expected_user_id: owner, offset, lang: lang || undefined, q }),
      });
    },
    [owner, offset, lang, q],
  );
  const { data, error, retry } = useLoad(loader);
  return (
    <section className="notebook stack">
      <div className="card notebook-filter">
        <label>
          <Search size={17} />
          <input
            aria-label="搜索笔记"
            type="search"
            className="field"
            maxLength={200}
            placeholder="搜索词头、读音或笔记"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <select
          className="field"
          aria-label="笔记语言"
          value={lang}
          onChange={(e) => {
            setOffset(0);
            setLang(e.target.value as Lang | '');
          }}
        >
          <option value="">全部语言</option>
          <option value="ja">日语</option>
          <option value="en">英语</option>
        </select>
      </div>
      {error ? (
        <ErrorNotice message={error} retry={retry} />
      ) : !data ? (
        <Loading />
      ) : !data.items.length ? (
        <div className="card">
          <Empty
            title={q || lang ? '没有匹配的笔记' : '写下你的第一条笔记'}
            description="在词卡、错题本或翻面后的练习里点「学习记录」，随时记下自己的联想。"
            action={
              <a className="btn" href="#review">
                <BookOpenCheck size={16} />
                去练习
              </a>
            }
          />
        </div>
      ) : (
        <>
          <div className="section-row">
            <b>私人笔记 · {data.total} 条</b>
            <div className="inline-wrap">
              <button
                className="icon-btn"
                disabled={!offset}
                aria-label="上一页"
                onClick={() => setOffset(offset - 12)}
              >
                <ArrowLeft size={15} />
              </button>
              <span>
                {offset / 12 + 1} / {Math.ceil(data.total / 12)}
              </span>
              <button
                className="icon-btn"
                disabled={offset + 12 >= data.total}
                aria-label="下一页"
                onClick={() => setOffset(offset + 12)}
              >
                <ArrowRight size={15} />
              </button>
            </div>
          </div>
          <div className="notebook-grid">
            {data.items.map((word) => (
              <button key={word.id} className="notebook-entry" onClick={() => setTerm(word)}>
                <span className="section-row">
                  <LangBadge lang={word.lang} />
                  <small>{stamp(word.updated_at)}</small>
                </span>
                <strong lang={word.lang}>{word.text}</strong>
                <p>{word.body}</p>
              </button>
            ))}
          </div>
        </>
      )}
      {term && (
        <RecordModal
          word={term}
          close={(changed) => {
            setTerm(undefined);
            if (changed) {
              setOffset(0);
              retry();
            }
          }}
        />
      )}
    </section>
  );
}
