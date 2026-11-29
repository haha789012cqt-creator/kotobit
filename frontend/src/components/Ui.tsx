import { AlertCircle, BookOpen, LoaderCircle, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { languageLabels } from '../lib/ui';
import type { DeckLang } from '../lib/api';

export function LangBadge({ lang, full = false }: { lang: DeckLang; full?: boolean }) {
  return <span className={`badge lang-${lang}`}>{full ? languageLabels[lang] : lang === 'mixed' ? 'EN / JA' : lang.toUpperCase()}</span>;
}

export function ErrorNotice({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice error-notice" role="alert"><AlertCircle size={17} /><span>{message}</span>{retry && <button className="btn small" onClick={retry}>重试</button>}</div>;
}

export function Loading({ label = '正在加载…' }: { label?: string }) {
  return <div className="loading" role="status"><LoaderCircle size={18} className="spinner" />{label}</div>;
}

export function Empty({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <div className="empty"><div className="empty-icon"><BookOpen size={22} /></div><strong>{title}</strong>{description && <p>{description}</p>}{action}</div>;
}

export function ViewHeading({ marker, title, description, action }: { marker: string; title: string; description: string; action?: ReactNode }) {
  return <header className="view-heading"><div><p className="eyebrow"><i />{marker}</p><h1>{title}</h1><p>{description}</p></div>{action}</header>;
}

export function Modal({ title, children, onClose, busy = false }: { title: string; children: ReactNode; onClose: () => void; busy?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => { dialog?.close(); };
  }, []);
  return <dialog className="modal" ref={ref} aria-label={title} onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}
    onClick={event => { if (event.target === event.currentTarget && !busy) onClose(); }}>
    <div className="modal-body"><div className="section-row"><h2>{title}</h2><button className="icon-btn" aria-label="关闭" disabled={busy} onClick={onClose}><X size={19} /></button></div>{children}</div>
  </dialog>;
}
