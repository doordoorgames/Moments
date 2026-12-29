import React, {memo, useCallback, useEffect, useRef, useState} from 'react';
import {useNavigate, useParams} from 'react-router-dom';
import RoomCodeInput from '../plotTwist/RoomCodeInput';
import RoomQR from '../plotTwist/RoomQR';
import {normalizeCode, validRoomCode} from '../plotTwist/roomCode';
import AppErrorBoundary from '../AppErrorBoundary';
import {PixelFrame} from '../clockRace/PixelFrame';
import {PLAYER_COLORS} from '../clockRace/Dials';
import Face from '../clockRace/Face';
import {TASK_VIEWS, stroopPrompt} from '../clockRace/Tasks';
import {picturePrompt} from '../clockRace/PictureTasks';
import {iqPrompt} from '../clockRace/IqTasks';
import {preloadFrom} from '../clockRace/preload';
import {TEXT as RACE_TEXT} from '../clockRace/text';
import {ARCADE_VARS, accentVars} from '../clockRace/theme';
import {TEXT} from './text';
import {Confetti, Television, Trophy} from './Art';
import MemoryRound from './MemoryRound';
import {adminKey, request, saveSeat, useCup} from './useCup';
import '../clockRace/clockRace.css';
import '../clockRace/arcade.css';
import './cup.css';

const BASE = '/mini-games/dordor-cup';
const LANG_KEY = 'dordor-cup-lang', NAME_KEY = 'dordor-cup-name';
const read = (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };
const colorOf = p => PLAYER_COLORS[(p?.color || 0) % PLAYER_COLORS.length];

function Arrow({dir}) {
  return <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" style={{transform: dir === 'rtl' ? 'none' : 'scaleX(-1)'}}><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="square"/></svg>;
}
const Backdrop = memo(() => <div className="cr-backdrop is-arcade" aria-hidden="true"><i className="cr-room"/><i className="cr-room-light"/><i className="cr-room-wash"/></div>);

// The main button everywhere: the word itself with a blinking pixel arrow.
function Go({children, ...rest}) {
  return <button type="button" className="cr-arrow-btn cup-go" {...rest}><i className="cr-next-arrow" aria-hidden="true"/><span className="cr-letter">{children}</span></button>;
}

// Names and totals, always on screen. A point flies up beside the name that earned it.
const Scores = memo(function Scores({players, points, me, tie, stamp}) {
  const cols = players.length <= 3 ? 1 : players.length <= 8 ? 2 : 3;
  return <ol className={`cr-score cup-score is-c${cols}`}>{players.map(p => <li key={p.id} className={`cr-score-row ${p.id === me ? 'is-me' : ''} ${p.here ? '' : 'is-out'} ${tie?.players.includes(p.id) ? 'is-winner' : ''}`}>
    <span className="cr-score-name" dir="auto">{p.name}</span>
    <span className="cr-score-num" dir="ltr"><b key={p.score} className="cr-score-done">{p.score}</b></span>
    {points[p.id] > 0 && <em key={stamp} className="cup-plus" dir="ltr">+{points[p.id]}</em>}
  </li>)}</ol>;
});

const Clock = memo(function Clock({from, until, offset}) {
  const [now, setNow] = useState(() => Date.now() / 1000 + offset.current);
  useEffect(() => {
    const tick = () => setNow(Date.now() / 1000 + offset.current);
    tick();
    const id = setInterval(tick, 200);
    return () => clearInterval(id);
  }, [until, offset]);
  const left = Math.max(0, until - now), part = Math.min(1, left / Math.max(1, until - from));
  return <div className={`cup-clock ${left <= 3 ? 'is-low' : ''}`}><div className="cup-bar"><i style={{transform: `scaleX(${part})`}}/></div><b dir="ltr">{Math.ceil(left)}</b></div>;
});

function CountUp({from, to}) {
  const [n, setN] = useState(from);
  useEffect(() => {
    let v = from;
    setN(from);
    let step;
    const wait = setTimeout(() => { step = setInterval(() => { v += 1; if (v >= to) clearInterval(step); setN(Math.min(v, to)); }, Math.max(40, 700 / Math.max(1, to - from))); }, 700);
    return () => { clearTimeout(wait); clearInterval(step); };
  }, [from, to]);
  return <b dir="ltr">{n}</b>;
}

// Everyone starts where they stood before the round, then the points count up and the rows change places.
function Ranking({players, gained, me, champion}) {
  const before = [...players].sort((a, b) => (b.score - (gained?.[b.id] || 0)) - (a.score - (gained?.[a.id] || 0)) || a.color - b.color).map(p => p.id);
  const list = champion ? [...players].sort((a, b) => (b.id === champion) - (a.id === champion)) : players;
  let place = 0, last = null;
  return <ol className="cup-ranking" style={{'--n': players.length}}>{list.map((p, i) => {
    if (p.score !== last || (champion && i === 1)) { place = i + 1; last = p.score; }
    const g = gained?.[p.id] || 0;
    return <li key={p.id} className={`${p.id === me ? 'is-me' : ''} ${i === 0 ? 'is-first' : ''}`} style={{'--move': before.indexOf(p.id) - i}}>
      <i dir="ltr">{place}</i><u style={{background: colorOf(p)}}/><span dir="auto">{p.name}</span>
      {g > 0 && <em dir="ltr">+{g}</em>}{gained ? <CountUp from={p.score - g} to={p.score}/> : <b dir="ltr">{p.score}</b>}
    </li>;
  })}</ol>;
}

function Pips({done, now}) {
  return <span className="cup-pips" aria-hidden="true">{[0, 1, 2, 3, 4].map(i => <i key={i} className={i < done ? 'is-done' : i === now ? 'is-now' : ''}/>)}</span>;
}

// Rounds 3, 4 and 5: one field that stays on screen between challenges, so the keyboard never closes.
function Typing({game, t, send, onError}) {
  const [text, setText] = useState('');
  const [bad, setBad] = useState(0);
  const input = useRef(null);
  const key = `${game.run}:${game.round}:${game.index}`;
  useEffect(() => { setText(''); setBad(0); input.current?.focus({preventScroll: true}); }, [key]);
  const open = game.phase === 'ask';
  const submit = async e => {
    e?.preventDefault();
    const value = text.trim();
    input.current?.focus({preventScroll: true});
    if (!value || !open) return;
    setText('');
    try {
      const r = await send('/answer', {run: game.run, round: game.round, index: game.index, answer: value});
      if (!r.right && r.reason === 'try_again') setBad(n => n + 1);
    } catch (err) { setText(value); onError(err.message); }
  };
  const ar = game.lang === 'ar';
  return <form className={`cup-typing ${open ? '' : 'is-shut'}`} onSubmit={submit} noValidate>
    <div className={`cr-word-row ${bad ? 'is-bad' : ''}`} data-bad={bad % 2}>
      <input ref={input} className={`cr-word-input ${ar ? 'is-ar' : ''}`} dir={ar ? 'rtl' : 'ltr'} lang={game.lang} type="text" value={text} onChange={e => setText(e.target.value)}
        placeholder={t.placeholder} aria-label={t.placeholder} autoComplete="off" autoCorrect="off" autoCapitalize="off" spellCheck={false} enterKeyHint="send" maxLength={60}/>
      {/* pressing the button must not take the focus (and the keyboard) away from the field */}
      <button type="submit" className="cr-word-go" onPointerDown={e => e.preventDefault()}>{t.send}</button>
    </div>
    <p className="cup-note" role="status">{open && bad ? t.retry : '\u00a0'}</p>
  </form>;
}

function Verdict({game, t, send, onError}) {
  const winner = game.winner && game.players.find(p => p.id === game.winner.id);
  const ex = game.item.answer;
  return <div className="cup-verdict" role="status">
    {winner ? <>
      <h2 className="cup-win" dir="auto">{winner.id === game.me ? t.youGotIt : t.gotIt(winner.name)}</h2>
      <p className="cup-answer" dir="auto">{game.kind === 'emoji' ? ex : game.winner.text}</p>
      {game.winner.accepted && <p className="cup-note">{t.accepted}</p>}
    </> : <>
      <div className="cup-sad"><Face mood="sad" color={0}/></div>
      <h2 className="cup-none">{t.nobody}</h2>
      {ex && <p className="cup-line" dir="auto">{game.kind === 'emoji' ? t.answerWas : t.example}: <b>{ex}</b></p>}
      {game.tries.length > 0 && <div className="cup-tries"><small>{t.tried}</small><ul>{game.tries.map(x => {
        const by = game.players.find(p => p.id === x.by);
        return <li key={x.id}><span dir="auto">{x.text}</span><em dir="auto">{by?.name}</em>
          {x.can && <button type="button" className="cup-key is-yes" onClick={() => send('/action', {action: 'accept', id: x.id}).catch(e => onError(e.message))}>{t.accept}</button>}</li>;
      })}</ul></div>}
    </>}
  </div>;
}

export default function Cup({onContinue}) {
  const navigate = useNavigate();
  const {code} = useParams();
  const [picked, setPicked] = useState(() => { const l = new URLSearchParams(window.location.search).get('lang') || read(LANG_KEY, 'ar'); return l === 'en' ? 'en' : 'ar'; });
  const [intent, setIntent] = useState(code ? 'join' : null);
  const [name, setName] = useState(() => read(NAME_KEY, ''));
  const [joinCode, setJoinCode] = useState(normalizeCode(code || ''));
  const [codeError, setCodeError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [tapped, setTapped] = useState(null); // {key, right}: this phone's answer in لحّق
  const nickRef = useRef(null), codeRef = useRef(null), wordRef = useRef(null), sent = useRef(null);
  const langRef = useRef(picked);
  const tNow = TEXT[langRef.current];
  const {seat, setSeat, game, accept, refresh, send, error, setError, offset} = useCup(code, tNow);
  const lang = game?.lang || picked;
  langRef.current = lang;
  const t = TEXT[lang];

  useEffect(() => { write(LANG_KEY, picked); }, [picked]);
  useEffect(() => { if (code) { setJoinCode(normalizeCode(code)); setIntent('join'); } }, [code]);
  useEffect(() => { if (!notice) return undefined; const id = setTimeout(() => setNotice(''), 2600); return () => clearTimeout(id); }, [notice]);
  useEffect(() => {
    const root = document.documentElement, vv = window.visualViewport;
    root.classList.add('cr-doc');
    const update = () => { root.style.setProperty('--cr-h', `${vv?.height || window.innerHeight}px`); root.style.setProperty('--cr-top', `${vv?.offsetTop || 0}px`); root.classList.toggle('cup-tight', (vv?.height || window.innerHeight) < 700); };
    update(); vv?.addEventListener('resize', update); vv?.addEventListener('scroll', update);
    return () => { root.classList.remove('cr-doc', 'cup-tight'); vv?.removeEventListener('resize', update); vv?.removeEventListener('scroll', update); root.style.removeProperty('--cr-h'); root.style.removeProperty('--cr-top'); };
  }, []);
  const observer = useRef(null);
  const measure = useCallback(el => {
    observer.current?.disconnect();
    if (!el || typeof ResizeObserver === 'undefined') return;
    const set = () => el.style.setProperty('--cr-avail', `${el.clientHeight}px`);
    set();
    observer.current = new ResizeObserver(set);
    observer.current.observe(el);
  }, []);
  const playing = !!game && !['lobby', 'final'].includes(game.phase);
  useEffect(() => {
    if (!playing || !navigator.wakeLock) return undefined;
    let lock = null, gone = false;
    const hold = () => { if (!document.hidden) navigator.wakeLock.request('screen').then(l => { if (gone) l.release(); else lock = l; }).catch(() => {}); };
    hold(); document.addEventListener('visibilitychange', hold);
    return () => { gone = true; document.removeEventListener('visibilitychange', hold); lock?.release?.().catch?.(() => {}); };
  }, [playing]);
  const tasks = game?.tasks, taskAt = game?.phase === 'intro' ? 0 : game?.index || 0;
  useEffect(() => { if (tasks) preloadFrom(tasks, taskAt); }, [tasks?.length, taskAt, game?.run]); // eslint-disable-line react-hooks/exhaustive-deps

  const exit = () => { if (onContinue) onContinue(); else navigate('/#mini-games'); };
  const act = async (action, extra) => {
    if (busy) return;
    setBusy(true);
    try { await send('/action', {action, ...extra}); } catch (e) { setNotice(e.message); refresh(); } finally { setBusy(false); }
  };
  const next = () => act('skip', {at: game.version});

  async function enter(e) {
    e?.preventDefault();
    if (busy || !name.trim()) return;
    if (intent === 'join' && !validRoomCode(joinCode)) { setCodeError(true); codeRef.current?.focus(); return; }
    setBusy(true); setError('');
    try {
      const r = intent === 'create' ? await request('/rooms', {nickname: name, lang: picked, admin_key: adminKey()}, null, t) : await request(`/rooms/${joinCode}/join`, {nickname: name}, null, t);
      const s = {player_id: r.player_id, token: r.token};
      saveSeat(r.code, s); write(NAME_KEY, name.trim());
      if (r.code === code) setSeat(s);
      accept(r.state);
      navigate(`${BASE}/room/${r.code}`, {replace: true});
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  const url = `${window.location.origin}${BASE}/room/${code}`;
  async function share() {
    try { if (navigator.share) await navigator.share({title: t.title, url}); else { await navigator.clipboard.writeText(url); setNotice(t.copied); } }
    catch (err) { if (err.name !== 'AbortError') setNotice(url); }
  }

  const shell = (cls, children) => <main className={`cr-app cr-arcade cup-app ${cls}`} style={ARCADE_VARS} dir={t.dir} lang={lang} data-typography-ignore data-status-bar-color="#2E6E6F"><Backdrop/>{children}
    {notice && <div className="cr-notice" role="status" onClick={() => setNotice('')}>{notice}</div>}</main>;
  const bar = <header className="cr-bar"><button type="button" className="cr-square-btn" onClick={exit} aria-label={t.back}><Arrow dir={t.dir}/></button></header>;
  const logo = small => <div className={`cup-logo ${small ? 'is-small' : ''}`}><Trophy/><h1><span className="cr-letter">{t.title}</span></h1></div>;

  // ---------------------------------------------------------------- the door
  if (!game || !seat) {
    const linked = !!code && !seat;
    return shell('cr-page cr-entry', <>{bar}
      {code && seat ? <p className="cr-status">{error || t.reconnecting}</p> : <section className="cr-entry-body">
        {!linked && <div className="cr-lang" role="group" aria-label={t.langLabel}>
          <button type="button" className={picked === 'ar' ? 'is-on' : ''} aria-pressed={picked === 'ar'} lang="ar" onClick={() => setPicked('ar')}>عربي</button>
          <button type="button" className={picked === 'en' ? 'is-on' : ''} aria-pressed={picked === 'en'} lang="en" onClick={() => setPicked('en')}>English</button>
        </div>}
        {logo(!!intent)}
        {!intent && <p className="cup-line cup-tag">{t.tagline}</p>}
        {!linked && <div className="cr-intents cup-intents">
          <button type="button" className={`cr-intent ${intent === 'create' ? 'is-on' : ''}`} onClick={() => { setIntent('create'); setError(''); setTimeout(() => nickRef.current?.focus()); }}><span className="cr-letter">{t.create}</span></button>
          <button type="button" className={`cr-intent is-join ${intent === 'join' ? 'is-on' : ''}`} onClick={() => { setIntent('join'); setError(''); setTimeout(() => nickRef.current?.focus()); }}><span className="cr-letter">{t.join}</span></button>
        </div>}
        {intent && <form className="cr-card cr-form" onSubmit={enter} noValidate>
          <label htmlFor="cup-nick" className="cr-sr">{t.nick}</label>
          <PixelFrame outline className="cr-nick-frame" bodyClassName="cr-nick-body"><input id="cup-nick" ref={nickRef} className="cr-nick" value={name} maxLength={16} placeholder={t.nickPlaceholder}
            autoComplete="nickname" dir="auto" enterKeyHint={intent === 'join' ? 'next' : 'go'} onChange={e => setName(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && intent === 'join' && !validRoomCode(joinCode)) { e.preventDefault(); codeRef.current?.focus(); } }}/></PixelFrame>
          {intent === 'join' && <>
            <label htmlFor="cup-code">{t.code}</label>
            <RoomCodeInput id="cup-code" ref={codeRef} value={joinCode} invalid={codeError} describedBy="cup-code-hint" onEnter={() => enter()} onChange={v => { setJoinCode(v); if (validRoomCode(v)) setCodeError(false); }}/>
            <small id="cup-code-hint" className={codeError ? 'is-error' : ''}>{codeError ? t.codeIncomplete(5 - joinCode.length) : t.codeHint}</small>
          </>}
          <button className="cr-arrow-btn" disabled={busy || !name.trim()}>{!busy && <i className="cr-next-arrow" aria-hidden="true"/>}<span className="cr-letter">{busy ? t.opening : intent === 'create' ? t.goCreate : t.goJoin}</span></button>
        </form>}
        {error && <p className="cr-error" role="alert">{error}</p>}
      </section>}</>);
  }

  const me = game.me, host = game.host, isHost = me === host, hostName = game.players.find(p => p.id === host)?.name || '';

  // ---------------------------------------------------------------- lobby: the start button never leaves the screen
  if (game.phase === 'lobby') {
    const list = [...game.players].sort((a, b) => a.color - b.color);
    return shell('cr-page cup-lobby', <>{bar}
      <section className="cup-lobby-body">
        {logo(true)}
        <div className="cup-code"><div><span className="cr-meta">{t.yourCode}</span><strong dir="ltr">{code}</strong></div>
          <PixelFrame outline className="cr-qr-frame" color="#3A0E1C" fill="#ECE9E6" keyline="none" thickness="4px" block="4px"><RoomQR url={url} label={code} fg="#3A0E1C" bg="#ECE9E6"/></PixelFrame></div>
        <div className="cr-code-actions">
          <button type="button" className="cr-tab" onClick={async () => { try { await navigator.clipboard.writeText(code); setNotice(t.copied); } catch { setNotice(code); } }}>{t.copyCode}</button>
          <button type="button" className="cr-textbtn" onClick={share}><span>{t.share}</span></button>
        </div>
        <div className="cr-guests cup-guests"><div className="cr-guests-head"><b>{t.players}</b><span dir="ltr">{game.players.length}/12</span></div>
          <ul>{list.map(p => <li key={p.id}><i style={{background: colorOf(p)}}/><span dir="auto">{p.name}</span>
            {p.id === host && <small>{t.host}</small>}{p.id === me && <small className="is-me">{t.you}</small>}{!p.here && <small>{t.away}</small>}
            {isHost && p.id !== me && <button type="button" className="cup-x" aria-label={t.remove(p.name)} disabled={busy} onClick={() => act('remove', {id: p.id})}>
              <svg viewBox="0 0 7 7" shapeRendering="crispEdges" aria-hidden="true"><path d="M0 0h2v1h-1v1h-1zM5 0h2v2h-1v-1h-1zM1 1h1v1h1v1h1v-1h1v-1h1v1h-1v1h-1v1h1v1h1v1h-1v-1h-1v-1h-1v1h-1v1h-1v-1h1v-1h1v-1h-1v-1h-1zM0 5h1v1h1v1h-2zM6 5h1v2h-2v-1h1z"/></svg></button>}</li>)}</ul></div>
      </section>
      <footer className="cup-foot">{isHost ? game.players.length > 1 ? <Go disabled={busy} onClick={() => act('start')}>{t.start}</Go> : <p className="cr-waiting">{t.needTwo}</p> : <p className="cr-waiting" dir="auto">{t.waitHost(hostName)}</p>}</footer>
    </>);
  }

  // ---------------------------------------------------------------- the winner
  if (game.phase === 'final') {
    const champion = game.players.find(p => p.id === game.champion);
    return shell('cr-page cup-final', <><Confetti/>{bar}
      <section className="cup-final-body"><Trophy className="is-big"/><p className="cup-line">{t.champion}</p>
        <h1 className="cup-champion" dir="auto">{champion?.name}</h1>
        <Ranking players={game.players} me={me} champion={game.champion}/></section>
      <footer className="cup-foot">{isHost ? <Go disabled={busy} onClick={() => act('again')}>{t.again}</Go> : <p className="cr-waiting" dir="auto">{t.waitAgain(hostName)}</p>}</footer>
    </>);
  }

  const [roundName, roundLine] = t.rounds[game.kind];
  const canSkip = game.acting && ['intro', 'standings', 'reveal', 'tie'].includes(game.phase);
  const skipButton = canSkip && <footer className="cup-foot"><Go disabled={busy} onClick={next}>{game.phase === 'intro' || game.phase === 'tie' ? t.skipIntro : t.next}</Go></footer>;
  const typed = ['tv', 'letter', 'emoji'].includes(game.kind);
  let body;

  if (game.phase === 'intro') {
    body = <div className={`cup-panel cup-intro is-${game.kind}`} key={`intro${game.round}`}>
      <p className="cup-kicker">{t.round(game.round + 1, game.rounds_total)}</p><Pips done={game.round} now={game.round}/>
      <h1 className="cup-round"><span className="cr-letter" dir="auto">{roundName}</span></h1>
      {game.kind === 'letter' ? <><p className="cup-line">{t.letterIntro[0]} {t.letterIntro[1]}</p><b className="cup-big-letter">{game.letter}</b><p className="cup-line is-strong">{t.letterIntro[2]}</p></>
        : <p className="cup-line">{roundLine}</p>}
      {game.kind === 'tv' && <div className="cup-tvs is-intro"><Television letter="?" label={t.startsWith} delay={300}/><Television letter="?" label={t.endsWith} delay={800}/></div>}
    </div>;
  } else if (game.phase === 'standings') {
    const last = game.rounds[game.rounds.length - 1];
    body = <div className="cup-panel cup-standings" key={`standings${game.round}`}>
      <p className="cup-kicker">{t.round(game.round + 1, game.rounds_total)}</p><Pips done={game.round + 1}/>
      <h2 className="cr-prompt">{t.standings}</h2><Ranking players={game.players} gained={last.points} me={me}/></div>;
  } else if (game.phase === 'tie') {
    body = <div className="cup-panel cup-intro" key="tie"><h1 className="cup-round"><span className="cr-letter">{t.tieTitle}</span></h1>
      <p className="cup-tied" dir="auto">{game.players.filter(p => game.tie.players.includes(p.id)).map(p => <b key={p.id}>{p.name}</b>)}</p><p className="cup-line">{t.tieBody}</p></div>;
  } else if (game.phase === 'draw') {
    body = <MemoryRound game={game} t={t} send={send} offset={offset} onError={setNotice} refresh={refresh} Go={Go}/>;
  } else {
    const reveal = game.phase === 'reveal', key = `${game.run}:${game.round}:${game.index}`;
    const watching = game.tie && !game.tie.players.includes(me);
    const count = game.tie ? null : <span className="cr-count" dir="ltr">{game.index + 1}/{game.total}</span>;
    let question, extra = null;
    if (game.kind === 'race') {
      const task = game.task, View = TASK_VIEWS[task.type], rt = RACE_TEXT[lang];
      const mine = tapped?.key === key ? tapped.right : game.mine;
      const pick = value => {
        if (reveal || sent.current === key || game.mine != null) return false;
        sent.current = key;
        send('/answer', {run: game.run, round: game.round, index: game.index, answer: value})
          .then(r => { if (r.ok) setTapped({key, right: r.right}); else setNotice(t.late); })
          .catch(e => { sent.current = null; setNotice(e.message); });
        return true;
      };
      const word = async value => {
        try {
          const r = await send('/answer', {run: game.run, round: game.round, index: game.index, answer: value});
          if (r.right) setTapped({key, right: true}); else if (r.reason === 'try_again') setNotice(t.retry);
        } catch (e) { setNotice(e.message); }
      };
      const prompt = task.type === 'photo' ? null : task.type === 'stroop' ? stroopPrompt(task, rt, lang) : task.type === 'geo' ? rt.geo[task.variant] : task.type === 'avoid' ? rt.avoid(task)
        : task.type === 'iq' ? iqPrompt(task, rt) : ['belong', 'older', 'compare', 'which'].includes(task.type) ? picturePrompt(task, lang)
          : task.type === 'animal' ? rt.animal(lang === 'ar' ? task.target[1] : task.target[2]) : rt.prompts[task.type];
      const answered = mine != null;
      question = <div className={`cr-play cup-race ${answered || reveal ? 'is-shut' : ''}`} key={key} style={accentVars(game.index)}>
        {prompt && <h2 className="cr-prompt" dir="auto">{prompt}</h2>}
        <div className="cr-task-body"><AppErrorBoundary compact resetKey={key}><View task={task} t={rt} lang={lang} onPick={pick} onWord={word} inputRef={wordRef} roster={[]} players={game.players} me={me} index={game.index}/></AppErrorBoundary></div>
      </div>;
      const right = reveal ? game.players.filter(p => game.answers[p.id]) : [];
      if (answered || reveal) extra = <div className="cup-verdict is-over" role="status">
        <div className={mine ? 'cup-happy' : 'cup-sad'}><Face mood={mine ? 'smile' : 'sad'} color={mine ? 2 : 0}/></div>
        <h2 className={mine ? 'cup-win' : 'cup-none'}>{mine ? t.raceRight : mine === false ? t.raceWrong : t.raceNone}</h2>
        {reveal ? right.length ? <><p className="cup-note">{t.rightOnes}</p><p className="cup-tied">{right.map(p => <b key={p.id} dir="auto">{p.name}</b>)}</p></> : <p className="cup-line">{t.nobody}</p>
          : <p className="cup-line">{t.answered(game.answered.length, game.players.length)}</p>}
      </div>;
    } else {
      const it = game.item;
      question = <div className={`cr-play cup-typed is-${game.kind}`} style={accentVars(game.index)}>
        <div className="cup-ask" key={key}>
          {game.kind === 'tv' && <div className="cup-tvs"><Television letter={it.first} label={t.startsWith}/><Television letter={it.last} label={t.endsWith} delay={120}/></div>}
          {game.kind === 'letter' && <><b className="cup-big-letter is-ask">{game.letter}</b><h2 className="cr-prompt" dir="auto">{it.label}</h2></>}
          {game.kind === 'emoji' && <><div className="cup-emoji" dir="ltr">{it.emojis}</div><p className="cup-kicker" dir="auto">{it.category}</p></>}
        </div>
        {watching ? !reveal && <p className="cup-line">{t.tieWatch}</p> : <Typing game={game} t={t} send={send} onError={setNotice}/>}
        {reveal && <Verdict key={`v${key}`} game={game} t={t} send={send} onError={setNotice}/>}
      </div>;
    }
    body = <>
      <div className="cr-open-head"><div className="cr-task-head">{count}<span className="cup-round-name" dir="auto">{game.tie ? t.tieTitle : roundName}</span></div></div>
      {reveal ? <div className="cup-clock is-off"/> : <Clock from={game.asked_at} until={game.until} offset={offset}/>}
      <div className={`cr-open-body ${reveal ? 'is-reveal' : ''}`} ref={measure}>{question}{extra}</div>
    </>;
  }
  return shell(`cr-race cup-play is-${game.phase} ${typed ? 'is-typed' : ''} ${canSkip ? 'has-foot' : ''}`, <>
    <header className="cr-top"><button type="button" className="cr-square-btn is-small" onClick={exit} aria-label={t.back}><Arrow dir={t.dir}/></button>
      {!['standings'].includes(game.phase) && <Scores players={game.players} points={game.points} me={me} tie={game.tie} stamp={`${game.round}:${game.index}`}/>}</header>
    <section className={`cr-stage cr-open cup-stage ${game.kind === 'race' && game.task ? `cr-stage-${game.task.type}` : ''}`}>{body}</section>
    {skipButton}
  </>);
}
