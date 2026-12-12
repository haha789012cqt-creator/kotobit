import { Archive, BookOpen, CheckCircle2, ChevronDown, Download, FileJson, FolderPlus, Globe2, Lock, PackagePlus, Trash2, Upload } from 'lucide-react';
import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { decks, errorMessage, packs } from '../lib/api';
import type { ContentPack, Deck, DeckLang, PackReport } from '../lib/api';
import { useApp } from '../lib/settings';
import { categoryLabels } from '../lib/ui';
import { Empty, ErrorNotice, LangBadge, Loading, Modal } from '../components/Ui';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel } from '../rooms/Pixel';
import { studyHash } from '../lib/studyLinks';

const schemaExample: ContentPack = {
  schema: 'kotobit-pack-v1',
  deck: { id: 'anime-demo', name: '动漫台词练习', lang: 'ja', category: 'anime' },
  words: [{ lang: 'ja', text: '大丈夫', reading: 'だいじょうぶ', meaning_zh: '没关系', examples: [{ sentence: 'きっと大丈夫だよ。', translation_zh: '一定没事的。', source_type: 'anime', source_title: '原创台词示例', external_key: 'demo-001', source_meta: { register: '口语' }, media: { audio: 'media/001.mp3', image: 'media/001.webp', duration_ms: 2400 } }] }],
};

function CreateDeck({ close }: { close: () => void }) {
  const { refreshCatalog } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get('name')).trim();
    const id = String(form.get('slug')).trim();
    if (!name || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)) { setError('请填写词库名称；标识只允许小写字母、数字和单个连字符。'); return; }
    setBusy(true); setError('');
    try { await decks.create({ id, name, lang: form.get('lang') as DeckLang, description: String(form.get('description')).trim() }); refreshCatalog(); close(); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }
  return <Modal title="新建个人词库" onClose={close} busy={busy}><form className="form-stack" onSubmit={submit}>
    <label>词库名称<input name="name" maxLength={200} placeholder="如：旅行日语" required /></label>
    <div className="form-row"><label>词库标识<input name="slug" maxLength={120} placeholder="如：travel-ja" required autoCapitalize="none" spellCheck={false} /></label><label>语言<select name="lang" defaultValue="mixed"><option value="mixed">英日双语</option><option value="en">英语</option><option value="ja">日语</option></select></label></div>
    <label>简介<textarea name="description" rows={3} placeholder="这套词库用来学什么？" /></label>{error && <ErrorNotice message={error} />}
    <div className="form-actions"><button type="button" className="btn" onClick={close} disabled={busy}>取消</button><button className="btn primary" disabled={busy}>{busy ? '正在创建…' : '创建词库'}</button></div>
  </form></Modal>;
}

function DeleteDeck({ deck, close }: { deck: Deck; close: () => void }) {
  const { refreshCatalog } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function remove() {
    setBusy(true); setError('');
    try { await decks.delete(deck.id); refreshCatalog(); close(); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { setBusy(false); }
  }
  return <Modal title="删除词库" onClose={close} busy={busy}><div className="form-stack"><p>确定删除「{deck.name}」吗？词条及复习记录会保留，只有词库和收录关系会移除。</p>{error && <ErrorNotice message={error} />}
    <div className="form-actions"><button className="btn" disabled={busy} onClick={close}>取消</button><button className="btn danger" disabled={busy} onClick={() => void remove()}>{busy ? '正在删除…' : '删除词库'}</button></div></div></Modal>;
}

export default function PacksView({ hash = '' }: { hash?: string }) {
  const app = useApp();
  const examFilter = new URLSearchParams(hash.split('?')[1]).get('tab') === 'exams';
  const exams = app.decks?.filter(deck => deck.is_public && typeof deck.meta?.exam === 'string') ?? [];
  const onlyExams = examFilter && exams.length > 0;
  const canWrite = app.hasPerm('vocab.write');
  const canImport = app.hasPerm('packs.import');
  const isAdmin = app.hasPerm('admin.access');
  const personalDeckId = app.user?.personal_deck_id;
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Deck>();
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [report, setReport] = useState<PackReport>();
  const [error, setError] = useState('');
  const picker = useRef<HTMLInputElement>(null);
  const uploadGuard = useRef(false);

  async function upload(file: File) {
    if (uploadGuard.current) return;
    uploadGuard.current = true; setUploading(true); setReport(undefined); setError('');
    try { setReport(await packs.importPack(file)); app.refreshCatalog(); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { uploadGuard.current = false; setUploading(false); }
  }

  return <div className="view-stack">
    <RoomHeading room="packs"
      title="词库与扩展"
      description="整理个人词本，浏览和导入更多词库。"
      action={canWrite ? <button className="btn primary" onClick={() => setCreating(true)}><FolderPlus size={17} />新建词库</button> : undefined}
    />
    <div className="section-row library-heading">
      <div className="inline-wrap"><BookOpen size={18} /><h2>可用词库</h2></div>
      {exams.length ? (
        <div className="segments" aria-label="浏览词库">
          <button aria-pressed={!onlyExams} onClick={() => { window.location.hash = '#packs'; }}>全部 ({app.decks?.length})</button>
          <button aria-pressed={onlyExams} onClick={() => { window.location.hash = '#packs?tab=exams'; }}>考试专项 ({exams.length})</button>
        </div>
      ) : <span className="muted small-copy">{app.decks ? `${app.decks.length} 套词库` : ''}</span>}
    </div>
    {app.decksError ? <ErrorNotice message={app.decksError} retry={app.refreshCatalog} /> : !app.decks ? <div className="card"><Loading /></div> : !app.decks.length ? <div className="card"><Empty title="还没有词库" description="新建一个词库，或在下方导入内容包。" /></div> : <div className="decks-grid">{(onlyExams ? exams : app.decks).map(deck => {
      const canDelete = canWrite && deck.id !== personalDeckId && ((deck.is_public === false && deck.category === 'custom') || (isAdmin && deck.id !== 'en-core-starter' && deck.id !== 'ja-core-starter'));
      return <article className={`card deck-card deck-${deck.lang} deck-cat-${deck.category}`} key={deck.id}>
        <div className="section-row">
          <div className="deck-icon">
            <Pixel size={34} name={deck.id === personalDeckId ? 'heart' : deck.category === 'anime' ? 'blossom' :
              deck.category === 'drama' ? 'ticket' : deck.category === 'real_life' ? 'cup' :
              deck.category === 'custom' ? 'pack' : deck.lang === 'ja' ? 'notes' : 'book'}/>
          </div>
          <div className="inline-wrap">
            <LangBadge lang={deck.lang} />
            <span className={`badge ${deck.category === 'anime' ? 'scene-anime' : 'neutral'}`}>{categoryLabels[deck.category]}</span>
            <span className="badge neutral" title={deck.is_public ? '全站共享公共词库' : '仅自己可见的私有词库'}>
              {deck.is_public ? <><Globe2 size={11} />公共</> : <><Lock size={11} />私有</>}
            </span>
          </div>
        </div>
        <h3>{deck.name}</h3>
        <p className="muted">{deck.description || '暂无简介。'}</p>
        <div className="deck-counts"><div><strong>{deck.word_count}</strong> 个词</div><div><strong>{deck.due_count}</strong> 待复习</div></div>
        <div className="section-row deck-actions">
          {deck.is_public && deck.word_count > 0 && app.hasPerm('vocab.read') && (
            <a className="btn small" href={studyHash(deck.id)}><BookOpen size={14} />学这本</a>
          )}
          <a className="btn small" href={packs.exportPack(deck.id)} download={`${deck.id}.json`}><Download size={14} />导出 JSON</a>
          {canDelete && <button className="icon-btn delete-btn" title="删除词库" aria-label={`删除词库 ${deck.name}`} onClick={() => setDeleting(deck)}><Trash2 size={15} /></button>}
        </div>
      </article>;
    })}</div>}

    {canImport && (
      <section className="card form-card stack">
        <div className="section-row">
          <div className="inline-wrap"><PackagePlus size={19} /><h2>导入内容包</h2></div>
          <span className="badge neutral">{isAdmin ? '管理员导入 → 全站公共词库' : '导入为个人私有词库'} · JSON / ZIP</span>
        </div>
        <input className="sr-only" ref={picker} type="file" accept=".json,.zip" aria-label="选择内容包" tabIndex={-1} disabled={uploading} onChange={event => { const file = event.target.files?.[0]; if (file) void upload(file); event.target.value = ''; }} />
        <div className={`drop-zone pack-drop ${dragging ? 'dragging' : ''}`} onDragOver={event => { event.preventDefault(); if (!uploading) setDragging(true); }} onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }} onDrop={event => { event.preventDefault(); setDragging(false); if (event.dataTransfer.files[0]) void upload(event.dataTransfer.files[0]); }}>
          <div className="empty-icon"><Upload size={21} /></div>
          <div><strong>拖入 .json 或 .zip 文件</strong><p className="muted small-copy">支持 kotobit-pack-v1（含动漫/影视原声切片），最大 50 MB。</p></div>
          <button className="btn" disabled={uploading} onClick={() => picker.current?.click()}>{uploading ? '正在导入…' : '选择内容包'}</button>
        </div>
        {uploading && <Loading label="正在读取、校验并导入内容包…" />}
        {error && <ErrorNotice message={error} />}
        {report && <div className="notice success-notice" role="status"><CheckCircle2 size={19} /><div><strong>已导入「{app.decks?.find(deck => deck.id === report.deck_id)?.name ?? report.deck_id}」</strong><p>写入或更新 {report.words_upserted} 个词、{report.examples_upserted} 条例句，保存 {report.media_saved} 项媒体。</p></div></div>}
      </section>
    )}

    <details className="card pack-docs"><summary><FileJson size={18} /><strong>内容包格式 · kotobit-pack-v1</strong><ChevronDown size={17} /></summary><div className="stack pack-docs-body">
      <p>纯文本内容可上传 JSON：保留 <code>schema</code>、<code>deck</code> 和 <code>words</code>，例句没有音频或配图时可省略 <code>media</code>。</p>
      <p><Archive size={16} /> 带动漫或影视原声切片的内容包请用 ZIP：在根目录放置 <code>pack.json</code>，把音频和截图放在 <code>media/</code> 中并使用相对路径。</p>
      <pre>{JSON.stringify(schemaExample, null, 2)}</pre>
    </div></details>
    {creating && <CreateDeck close={() => setCreating(false)} />}{deleting && <DeleteDeck deck={deleting} close={() => setDeleting(undefined)} />}
  </div>;
}
