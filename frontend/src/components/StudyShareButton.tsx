import { Link2 } from 'lucide-react';
import { useState } from 'react';
import { copyText } from '../lib/clipboard';
import { studyHash } from '../lib/studyLinks';

export function StudyShareButton({ deck, word }: { deck: string; word?: string }) {
  const [result, setResult] = useState<{ url: string; copied: boolean } | null>(null);
  const label = word === undefined ? '词库链接' : '词条链接';
  const url = new URL(window.location.href);
  url.search = '';
  url.hash = studyHash(deck, word);
  const href = url.href;
  return <div className="inline-wrap">
    <button type="button" className="btn small" onClick={async () => setResult({ url: href, copied: await copyText(href) })}>
      <Link2 size={14} />复制{label}
    </button>
    {result?.url === href && (result.copied ? <span className="muted small-copy" role="status">已复制</span>
      : <input className="field" aria-label={`手动复制${label}`} readOnly value={href} onFocus={event => event.target.select()} />)}
  </div>;
}
