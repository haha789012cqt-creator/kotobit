import { ArrowLeft, ArrowRight, Check, Download, MailOpen, RefreshCw, Send, Stamp, Star, X } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { review, errorMessage } from '../lib/api';
import type { QuizCard, Postcard, StudyJournal } from '../lib/api';
import { audio } from '../lib/audio';
import { reviewExample } from '../lib/sceneMedia';
import { useLoad } from '../lib/ui';
import { ErrorNotice, Loading, Modal } from '../components/Ui';
import { SpeakButton } from '../components/SpeakButton';
import { DictionaryCredit } from '../components/DictionaryCredit';
import { PostPicture } from './PostPicture';
import { scenery } from './scenery';
import { replyOptions } from './travel';
import './album.css';

function Challenge({ words, back }: { words: QuizCard[]; back: () => void }) {
  const [deck, setDeck] = useState(words);
  const [answers, setAnswers] = useState<string[]>([]);
  const [picked, setPicked] = useState('');
  const card = deck[answers.length];
  const [options, setOptions] = useState(() => replyOptions(deck[0]));
  const mistakes = deck.filter((c, i) => answers[i] !== c.text);
  function advance(next: QuizCard, selection: string) {
    audio.stop();
    setAnswers([...answers, selection]);
    setPicked('');
    if (next) setOptions(replyOptions(next));
  }
  if (!card)
    return (
      <section className="reply-result">
        <Star size={44} fill="#ffdb57" />
        <h3>
          答对 {deck.length - mistakes.length} / {deck.length} 词
        </h3>
        <p>{mistakes.length ? '把没想起来的词再练一遍吧。' : '回信送达，明天见！'}</p>
        {mistakes.map((w) => (
          <p key={w.id}>
            <strong>{w.text}</strong>　{w.meaning_zh}
          </p>
        ))}
        <div className="inline-wrap">
          <button className="btn" onClick={back}>
            返回明信片
          </button>
          {mistakes.length > 0 && (
            <button
              className="btn primary"
              onClick={() => {
                setDeck(mistakes);
                setAnswers([]);
                setOptions(replyOptions(mistakes[0]));
              }}
            >
              <RefreshCw size={16} />
              只练错词
            </button>
          )}
        </div>
      </section>
    );
  const example = reviewExample(card.examples);
  return (
    <section className="reply-game" key={answers.length}>
      <p className="section-row">
        <b>
          回信挑战 · {answers.length + 1} / {deck.length}
        </b>
        <small>不改变复习时间</small>
      </p>
      <h3>{card.meaning_zh}</h3>
      <div className="reply-grid">
        {options.length > 1 ? (
          options.map((word) => (
            <button
              key={word}
              className="reply-choice"
              disabled={!!picked}
              data-state={!picked ? '' : word === card.text ? 'correct' : word === picked ? 'wrong' : 'dim'}
              onClick={() => setPicked(word)}
              lang={card.lang}
            >
              {word}
            </button>
          ))
        ) : (
          <button className="reply-choice" onClick={() => setPicked(card.text)} disabled={!!picked}>
            揭晓答案
          </button>
        )}
      </div>
      {picked && (
        <div className="reply-detail">
          <div className="inline-wrap" role="status">
            {picked === card.text ? <Check /> : <X />}
            <strong lang={card.lang}>{card.text}</strong>
            {card.reading}
            <SpeakButton text={card.text} reading={card.reading} lang={card.lang} />
          </div>
          {example && (
            <div>
              <p lang={card.lang}>{example.sentence}</p>
              <p>{example.translation_zh}</p>
              <SpeakButton
                text={example.sentence}
                lang={card.lang}
                url={example.audio_url}
                label="听例句"
                showLabel
              />
            </div>
          )}
          {options.length === 1 && (
            <button className="btn" onClick={() => advance(deck[answers.length + 1], '')}>
              没想起来
            </button>
          )}
          <button className="btn primary" onClick={() => advance(deck[answers.length + 1], picked)}>
            {options.length === 1 ? '想起来了' : answers.length + 1 === deck.length ? '查看结果' : '下一题'}{' '}
            <ArrowRight size={16} />
          </button>
        </div>
      )}
    </section>
  );
}

function Letter({ card, owner, back }: { card: Postcard; owner: number; back: () => void }) {
  const [play, setPlay] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [failure, setFailure] = useState('');
  const ids = card.ids.join(',');
  const loader = useCallback(
    (signal: AbortSignal) => review.quiz({ word_ids: ids, expected_user_id: owner }, signal),
    [owner, ids],
  );
  const { data: words, error, retry } = useLoad(loader);
  const place = scenery(card.day);
  useEffect(() => () => audio.stop(), []);
  if (error) return <ErrorNotice message={error} retry={retry} />;
  if (!words) return <Loading />;
  if (words.length !== card.ids.length) return <ErrorNotice message="有词条已移除，请刷新明信片册。" />;
  if (play) return <Challenge words={words} back={() => setPlay(false)} />;
  return (
    <section className="post-letter">
      <div className="post-head">
        <PostPicture day={card.day} />
        <div>
          <small>
            {card.day} · 当天练习 {card.count} 词
          </small>
          <h3>{place.name}</h3>
          <p>{place.line}</p>
          <b>—— 比特猫</b>
        </div>
      </div>
      <div className="post-lines">
        {words.map((word) => (
          <div key={word.id} className="post-word">
            <SpeakButton text={word.text} lang={word.lang} reading={word.reading} label={'听读音 ' + word.text} />
            <span lang={word.lang}>
              <strong>{word.text}</strong>
              <small>{word.reading}</small>
            </span>
            <span>{word.meaning_zh}</span>
            {word.dictionary_credit && <DictionaryCredit credit={word.dictionary_credit} />}
          </div>
        ))}
      </div>
      <div className="post-actions">
        <button className="trip-link" onClick={back}>
          <ArrowLeft size={15} />
          全部来信
        </button>
        <button
          className="btn"
          disabled={exporting}
          onClick={async () => {
            setExporting(true);
            setFailure('');
            try {
              await (await import('./savePicture')).savePicture(card, words);
            } catch {
              setFailure('图片生成失败，检查网络后可再次保存。');
            } finally {
              setExporting(false);
            }
          }}
        >
          <Download size={15} />
          {exporting ? '生成中' : '保存图片'}
        </button>
        <button
          className="btn primary"
          onClick={() => {
            audio.stop();
            setPlay(true);
          }}
        >
          <Send size={15} />
          回信挑战
        </button>
      </div>
      {failure && <ErrorNotice message={failure} />}
    </section>
  );
}

export default function Album({
  data,
  owner,
  initial,
  close,
}: {
  data: StudyJournal;
  owner: number;
  initial: string;
  close: () => void;
}) {
  const [selected, select] = useState(initial);
  const [more, setMore] = useState<Postcard[]>([]);
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState('');
  const cards = [...data.cards, ...more.filter((c) => !data.cards.some((d) => d.day === c.day))];
  const card = cards.find((c) => c.day === selected);
  return (
    <Modal title={card ? '比特猫的来信' : '明信片册'} onClose={close}>
      {card ? (
        <Letter owner={owner} card={card} back={() => select('')} />
      ) : (
        <div className="post-album">
          <p className="muted">
            每天给 5 个不同的词评分，就会收到一张明信片。随时可以用上面的词挑战回信，不影响复习进度。
          </p>
          {!cards.length && (
            <div className="post-empty">
              <MailOpen size={34} />
              <b>第一封信正在路上</b>
              <p>今天已练 {data.week[6]} / 5 词</p>
              <button className="btn" onClick={close}>
                回到今日学习
              </button>
            </div>
          )}
          <div className="post-grid">
            {cards.map((item) => (
              <button key={item.day} onClick={() => select(item.day)}>
                <PostPicture day={item.day} />
                <span>
                  <Stamp size={15} />
                  {scenery(item.day).name}
                </span>
                <small>
                  {item.day} · {item.count} 词
                </small>
              </button>
            ))}
          </div>
          {cards.length < data.card_count && (
            <button
              disabled={loading}
              className="btn"
              onClick={async () => {
                setLoading(true);
                setFailure('');
                try {
                  const page = await review.journal(owner, undefined, cards.at(-1)?.day);
                  setMore((old) => [...old, ...page.cards]);
                } catch (e) {
                  setFailure(errorMessage(e));
                } finally {
                  setLoading(false);
                }
              }}
            >
              {loading ? '查找中…' : '更早的来信'}
            </button>
          )}
          {failure && <ErrorNotice message={failure} />}
        </div>
      )}
    </Modal>
  );
}
