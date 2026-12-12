import { ArrowRight, Check, Headphones, RotateCcw } from 'lucide-react';
import { useRef, useState } from 'react';
import { useAudio } from '../lib/settings';
import { Dialog, Sound } from './Controls';
import type { Clip } from './model';
import { compareLine } from './alignTranscript';

export function Dictation({
  clip,
  index,
  count,
  close,
  next,
}: {
  clip: Clip;
  index: number;
  count: number;
  close: () => void;
  next: () => void;
}) {
  const [text, setText] = useState('');
  const [result, setResult] = useState<ReturnType<typeof compareLine> | 'show'>();
  const field = useRef<HTMLTextAreaElement>(null);
  const { error } = useAudio();
  const unit = clip.lang === 'ja' ? '字' : '词';
  return (
    <Dialog title="原声听写" kind="dictation" close={close}>
      <div className="dict-audio">
        <span>
          <Headphones size={17} />第 {index + 1} / {count} 句
        </span>
        <Sound card={clip} kind="btn yellow" />
      </div>
      {error && <p role="alert">{error}</p>}
      {result ? (
        <section className="dict-result">
          <h3 role="status">
            {result === 'show' ? (
              '原句与翻译'
            ) : result.distance === 0 ? (
              <>
                <Check size={20} />
                全部写对了
              </>
            ) : (
              `共 ${result.total} ${unit}，有 ${result.distance} 处差异`
            )}
          </h3>
          <p lang={clip.lang}>{clip.line}</p>
          <p>{clip.zh}</p>
          {result !== 'show' && result.changes.length > 0 && (
            <ul>
              {result.changes.map(({ position, expected, heard }, k) => (
                <li key={k} className="dict-change">
                  <small>
                    {expected
                      ? `第 ${position} ${unit}`
                      : position > result.total
                        ? '句末'
                        : `第 ${position} ${unit}前`}
                  </small>
                  {heard && <del>{heard}</del>}
                  <span>{!expected ? '多写' : !heard ? '漏写' : '→'}</span>
                  {expected && <ins>{expected}</ins>}
                </li>
              ))}
            </ul>
          )}
          <div className="controls">
            <button
              className="btn"
              onClick={() => {
                setResult(undefined);
                requestAnimationFrame(() => field.current?.focus());
              }}
            >
              <RotateCcw size={16} />
              再听写一次
            </button>
            {index + 1 < count ? (
              <button className="btn yellow" onClick={next}>
                听写下一句
                <ArrowRight size={17} />
              </button>
            ) : (
              <button className="btn yellow" onClick={close}>
                返回电台
              </button>
            )}
          </div>
        </section>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim()) setResult(compareLine(clip.line, text, clip.lang));
          }}
        >
          <textarea
            ref={field}
            lang={clip.lang}
            aria-label="听到的台词"
            maxLength={600}
            rows={3}
            spellCheck={false}
            autoCapitalize="none"
            autoCorrect="off"
            autoComplete="off"
            placeholder="把听到的台词写在这里…"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <p className="sub">
            {clip.lang === 'ja' ? '逐字对照，平假名和片假名都可以。汉字按字幕写。' : '逐词对照，忽略大小写和标点。'}{' '}
            只在本页核对，不计入复习。
          </p>
          <div className="controls">
            <button type="button" className="minor" onClick={() => setResult('show')}>
              直接看原句
            </button>
            <button className="btn yellow" disabled={!text.trim()}>
              对照原句
              <Check size={17} />
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
