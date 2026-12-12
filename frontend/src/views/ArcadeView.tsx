import { lazy, Suspense, useCallback, useEffect, useRef, useState, useMemo } from 'react';
import { BookMarked, BookOpen, Star, Target, Volume2, VolumeX } from 'lucide-react';
import { ApiError, errorMessage, request } from '../lib/api';
import type { Lang } from '../lib/api';
import { audio } from '../lib/audio';
import { useApp } from '../lib/settings';
import { useLoad } from '../lib/ui';
import { Loading, ErrorNotice } from '../components/Ui';
import '../arcade/arcade.css';
import { ArcadeContext, rank } from '../arcade/model';
import type { Clip, Command, Library, MiniMode, Panel, Snapshot } from '../arcade/model';
import { Lobby, Rules, History, Growth, WordBook, Goals } from '../arcade/Lobby';
import { Collection, Islands } from '../arcade/Islands';
import { Quest } from '../arcade/Quest';
import { Practice } from '../arcade/MiniGames';
import type { RoundSpec } from '../arcade/MiniGames';
import { Movie } from '../arcade/Controls';
import { cue, enableSound } from '../arcade/sound';

const Station = lazy(() => import('../arcade/Station'));

interface Pending {
  body: string;
  after?: (result: Snapshot) => void;
}

function Session({
  initial,
  owner,
  hash,
  reload,
}: {
  initial: Library;
  owner: number;
  hash: string;
  reload: () => void;
}) {
  const [data, setData] = useState(initial);
  const [dialog, setDialog] = useState<Panel | null>(null);
  const [movie, setMovie] = useState<Clip>();
  const [sound, setSound] = useState(true);
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState<{ message: string; conflict: boolean }>();
  const [practiceRound, setPractice] = useState<RoundSpec & { key: number }>();
  const active = useRef(true),
    locked = useRef(false),
    pending = useRef<Pending | null>(null);
  const roundNumber = useRef(0);
  const params = new URLSearchParams(hash.split('?')[1]);
  const lang: Lang = params.get('lang') === 'en' ? 'en' : 'ja';
  const radio = params.get('mode') === 'radio';
  const quest = params.get('mode') === 'quest';
  const profile = data.profile;
  const campaign = profile.paths[lang],
    run = campaign.runs[campaign.current];
  const level = rank(profile.xp, data.levels);
  const deck = useMemo(() => data.cards.filter((c) => c.lang === lang), [data.cards, lang]);
  const cards = useMemo(() => new Map(data.cards.map((c) => [c.id, c])), [data.cards]);
  const allowPractice = params.get('mode') === 'play' && practiceRound;
  const busy = sending || !!failure;
  useEffect(() => {
    active.current = true;
    const hide = () => {
      if (document.hidden) audio.stop();
    };
    document.addEventListener('visibilitychange', hide);
    return () => {
      active.current = false;
      audio.stop();
      document.removeEventListener('visibilitychange', hide);
    };
  }, []);
  useEffect(() => {
    setDialog(null);
    setMovie(undefined);
    if (params.get('mode') !== 'play') setPractice(undefined);
    window.scrollTo(0, 0);
  }, [hash]);

  async function save(item: Pending) {
    if (locked.current || !active.current) return;
    locked.current = true;
    pending.current = item;
    setSending(true);
    setFailure(undefined);
    try {
      const result = await request<Snapshot>('/arcade', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: item.body,
      });
      if (!active.current) return;
      setData((old) => ({ ...old, ...result }));
      pending.current = null;
      item.after?.(result);
    } catch (e) {
      if (!active.current) return;
      setDialog(null);
      setMovie(undefined);
      const conflict = e instanceof ApiError && [401, 403, 409, 422].includes(e.status);
      setFailure({ message: errorMessage(e), conflict });
      window.scrollTo(0, 0);
    } finally {
      locked.current = false;
      if (active.current) setSending(false);
    }
  }
  function play(cmd: Command, after?: Pending['after']) {
    if (locked.current || pending.current) return;
    audio.stop();
    enableSound();
    const id = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-');
    const body = JSON.stringify({
      ...cmd,
      lang,
      expected_user_id: owner,
      revision: data.revision,
      request_id: id,
    });
    void save({ body, after });
  }
  function open(panel: Panel | null) {
    setDialog(panel);
  }
  function go(mode: string, language = lang) {
    audio.stop();
    setDialog(null);
    setMovie(undefined);
    const q = new URLSearchParams();
    if (mode) q.set('mode', mode);
    if (language === 'en') q.set('lang', 'en');
    window.location.hash = 'arcade' + (q.size ? '?' + q : '');
  }
  function stage(index: number) {
    if (busy) return;
    setDialog(null);
    play({ action: 'stage', stage: index }, () => go('quest'));
  }
  const entering = useRef('');
  useEffect(() => {
    if (!quest || run || !data.groups[lang][0].length || entering.current === lang || busy) return;
    entering.current = lang;
    stage(0);
  }, [quest, lang, run, busy]);
  function practice(mode: MiniMode, subset?: Clip[]) {
    if (busy) return;
    setPractice({ mode, subset, key: ++roundNumber.current });
    go('play');
    window.scrollTo(0, 0);
  }
  function bookmark(id: number, saved: boolean) {
    setData((old) => ({ ...old, cards: old.cards.map((card) => (card.id === id ? { ...card, saved } : card)) }));
  }
  const dialogViews = {
    growth: <Growth />,
    goal: <Goals />,
    collection: <Collection />,
    rules: <Rules />,
    credits: <Rules />,
    map: <Islands />,
    book: <WordBook />,
    words: <WordBook full />,
    history: <History />,
  };
  const progress = deck.filter((c) => profile.seen.includes(c.id)).length;
  return (
    <ArcadeContext.Provider
      value={{
        data,
        lang,
        level: level.level,
        cards,
        deck,
        busy,
        play,
        open,
        video: setMovie,
        bookmark,
        home: () => go(''),
        stage,
        practice,
        sound,
      }}
    >
      <div className="arcade">
        <div className="arcade-toolbar">
          <div className="row">
            <button
              className="rank-button"
              onClick={() => open('growth')}
              aria-label={`成长手册 · 等级 ${level.level} · ${level.progress}/${level.goal} XP`}
            >
              <Star size={21} fill="#ffda4c" className="rank-star" />
              <span className="rank-info">
                <span>
                  <b>Lv.{level.level}</b>
                  <small>
                    {level.progress} / {level.goal} XP
                  </small>
                </span>
                <span className="xp-track">
                  <i style={{ width: (100 * level.progress) / level.goal + '%' }} />
                </span>
              </span>
            </button>
            {!allowPractice && (
              <>
                <button className="arcade-tool" onClick={() => open('goal')} aria-label="今日游戏目标">
                  <Target size={17} />
                  <span>
                    今日 {progress}/{profile.goal}
                  </span>
                </button>
                <button className="arcade-tool" onClick={() => open('words')} aria-label="原声词卡">
                  <BookOpen size={17} />
                  <span>原声词卡</span>
                </button>
                <button className="arcade-tool" onClick={() => open('book')} aria-label="错词与收藏">
                  <BookMarked size={17} />
                  <span>错词与收藏</span>
                </button>
              </>
            )}
          </div>
          <div className="row">
            <button
              aria-label="游戏音效"
              aria-pressed={sound}
              className="sound-switch"
              onClick={() => {
                if (!sound) cue('correct');
                setSound(!sound);
              }}
            >
              {sound ? <Volume2 size={19} /> : <VolumeX size={19} />}
            </button>
            <div className="pills" role="group" aria-label="游戏语言">
              {(['ja', 'en'] as const).map((l) => (
                <button
                  key={l}
                  disabled={busy || !!allowPractice}
                  aria-pressed={lang === l}
                  className={lang === l ? 'on' : ''}
                  onClick={() => {
                    if (l !== lang) go(quest ? 'quest' : radio ? 'radio' : '', l);
                  }}
                >
                  {l === 'ja' ? '日语' : '英语'}
                </button>
              ))}
            </div>
          </div>
        </div>
        {failure && (
          <ErrorNotice
            message={failure.message}
            retry={() => {
              if (failure.conflict) reload();
              else if (pending.current) void save(pending.current);
            }}
          />
        )}
        {radio ? (
          <Suspense fallback={<Loading label="正在打开电台…" />}>
            <Station key={hash} linked={params.get('clip')} covered={!!movie || !!dialog} />
          </Suspense>
        ) : allowPractice ? (
          <Practice key={allowPractice.key} spec={allowPractice} covered={!!movie || !!dialog} />
        ) : quest && run ? (
          <Quest run={run} key={lang} quiet={!!movie || !!dialog} />
        ) : quest && sending ? (
          <Loading label="正在准备远征…" />
        ) : (
          <Lobby />
        )}
        <div className="arcade-info">
          <button onClick={() => open('rules')}>玩法与素材来源</button>
        </div>
        {dialog && dialogViews[dialog]}
        {movie && <Movie card={movie} close={() => setMovie(undefined)} />}
      </div>
    </ArcadeContext.Provider>
  );
}

export default function ArcadeView({ hash }: { hash: string }) {
  const { user } = useApp();
  const owner = user!.id;
  const loader = useCallback(
    (signal: AbortSignal) => request<Library>('/arcade?expected_user_id=' + owner, { signal }),
    [owner],
  );
  const load = useLoad(loader);
  if (load.error) return <ErrorNotice message={load.error} retry={load.retry} />;
  return load.data ? (
    <Session initial={load.data} owner={owner} hash={hash} reload={load.retry} />
  ) : (
    <Loading label="正在打开游戏厅…" />
  );
}
