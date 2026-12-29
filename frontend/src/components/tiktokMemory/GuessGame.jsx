import React, {useCallback, useEffect, useRef, useState} from 'react';
import {ArrowRight, Check, X} from 'lucide-react';
import DrawPad from './DrawPad';
import Sketch from './Sketch';
import {Btn, Grid, Kicker} from './ui';
import {flavorFor} from './i18n';

// I Draw, You Guess: the drawer alone sees a word and draws it, everyone gets 7 seconds with the picture,
// and the drawer decides who got it first. The server's clock moves every phone along together.
const LAG = 0.75; // the server keeps taking guesses for a moment after the bar runs out

function Picture({strokes, children}) {
  return <div className="tm-pad-area"><div className="tm-pad-box">
    {strokes && <Sketch strokes={strokes}/>}
    {children}
  </div></div>;
}

export default function GuessGame({game, offset, me, names, t, host, busy, act, post, refresh, onDrawing}) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [text, setText] = useState('');
  const [tapped, setTapped] = useState(() => new Set()); // verdicts on their way to the server
  const [deciding, setDeciding] = useState(false);
  const input = useRef(null);
  useEffect(() => { const id = setInterval(() => setNow(Date.now() / 1000), 100); return () => clearInterval(id); }, []);
  const clock = now + offset;

  const isDrawer = me === game.drawer;
  const drawerName = names[game.drawer] || '';
  const written = game.guess === 'written';

  // The next word starts on time on every phone, even before the server's update arrives.
  const more = game.phase === 'reveal' && game.index + 1 < game.length;
  const rolled = more && clock >= game.next_at;
  const phase = rolled ? 'drawing' : game.phase;
  const i = rolled ? game.index + 1 : game.index;
  const drawAt = rolled ? game.next_at : game.draw_at;

  // Ask for news the moment this step is due to end.
  const due = {drawing: game.draw_at + game.step + 5.2, guessing: game.guess_end + LAG, judging: game.judge_end + 0.2, reveal: game.next_at + 0.1}[game.phase];
  const latest = useRef(offset); latest.current = offset;
  useEffect(() => {
    if (!due) return undefined;
    const id = setTimeout(refresh, Math.max(150, (due - latest.current - Date.now() / 1000) * 1000));
    return () => clearTimeout(id);
  }, [due, game.phase, refresh]);

  const wordKey = `${game.run}:${game.turn}:${i}`;
  useEffect(() => { setText(''); setTapped(new Set()); setDeciding(false); }, [wordKey]);

  const decide = useCallback(async (body, id) => {
    if (id != null) setTapped(s => new Set(s).add(id)); else setDeciding(true);
    const ok = await post('/verdict', {index: game.index, ...body});
    if (!ok) { setTapped(s => { const n = new Set(s); n.delete(id); return n; }); setDeciding(false); }
  }, [post, game.index]);

  const sendGuess = e => {
    e.preventDefault();
    const clean = text.trim();
    if (!clean || phase !== 'guessing') return;
    setText('');
    input.current?.focus();
    post('/guess', {index: game.index, text: clean});
  };

  if (game.phase === 'result') {
    const hits = game.marks.filter(Boolean).length;
    const last = game.turn + 1 >= game.order.length;
    return <div className="tm-stage-col">
      <div className="tm-recall-head"><Kicker>{drawerName}</Kicker></div>
      <Grid game={game} marks={game.marks} words={game.words}/>
      <div className="tm-result" role="status">
        <div className="tm-stamp"><span dir="ltr">{hits}<small>/{game.length}</small></span></div>
        <p>{flavorFor({flavor: t.guessFlavor}, hits, game.length)}</p>
      </div>
      <div className="tm-bar">{host
        ? <Btn disabled={busy} onClick={() => act('next')}>{last ? t.seeResults : t.next(names[game.order[game.turn + 1]])} <ArrowRight size={18}/></Btn>
        : <p className="tm-muted tm-center">{t.waitHost}</p>}</div>
    </div>;
  }

  // The drawer's pad comes up a second early, so the finger is ready when the next word lands.
  const padIndex = phase === 'drawing' ? i : more && clock >= game.next_at - 1 ? game.index + 1 : null;
  if (isDrawer && padIndex != null) {
    const upcoming = padIndex !== game.index;
    return <DrawPad key={`${game.run}:${game.turn}:${padIndex}`} words={[(upcoming ? game.next_word : game.words[padIndex]) || '']}
      drawAt={upcoming ? game.next_at : game.draw_at} step={game.step} offset={offset} from={padIndex} total={game.length}
      onSubmit={(_, strokes) => onDrawing(padIndex, strokes)} onDone={() => {}} t={t}/>;
  }

  const before = phase === 'drawing' && clock < drawAt;
  const left = phase === 'drawing' ? (before ? 1 : 1 - (clock - drawAt) / game.step)
    : phase === 'guessing' ? (game.guess_end - clock) / game.guess_time
      : phase === 'judging' ? (game.judge_end - clock) / game.judge_time : 0;
  const winner = game.got?.[game.index];
  const word = game.words?.[i];

  const band = phase === 'reveal' || isDrawer ? <strong key="word" className="tm-word">{word}</strong>
    : before ? <strong key={Math.ceil(drawAt - clock)} className="tm-word tm-word-count">{Math.max(1, Math.ceil(drawAt - clock))}</strong>
      : <strong key={phase} className="tm-word tm-word-line">{phase === 'drawing' ? t.drawing(drawerName) : phase === 'guessing' ? t.whatIsIt : t.deciding(drawerName)}</strong>;

  const answers = (game.answers || []).filter(a => a.ok == null && !tapped.has(a.id));
  const open = [...answers.filter(a => a.match), ...answers.filter(a => !a.match)]; // likely ones first, each in the order they came
  const nobody = phase === 'judging' && <Btn kind="secondary" className="tm-nobody" disabled={deciding} onClick={() => decide({winner: null})}>{t.nobody}</Btn>;

  return <div className={`tm-stage-col tm-guess ${isDrawer ? 'is-drawer' : ''}`}>
    <div className="tm-draw-head">
      <span className="tm-draw-count" dir="ltr">{i + 1}<small>/{game.length}</small></span>
      <div className="tm-word-band">{band}</div>
    </div>
    <div className={`tm-timer ${phase === 'guessing' ? 'is-guess' : ''}`} aria-hidden="true"><i style={{transform: `scaleX(${Math.max(0, Math.min(1, left))})`}}/></div>

    {/* The box stays put for the whole turn, so the keyboard never closes between words. */}
    {!isDrawer && written && <form className="tm-guess-form" onSubmit={sendGuess}>
      <input ref={input} className="tm-input" value={text} maxLength={40} onChange={e => setText(e.target.value)} autoComplete="off" autoCorrect="off"
        autoCapitalize="off" spellCheck={false} enterKeyHint="send" placeholder={phase === 'guessing' ? t.typeGuess : t.waitPicture} aria-label={t.typeGuess}/>
      <button type="submit" className="tm-send tm-3d" disabled={phase !== 'guessing' || !text.trim()} aria-label={t.send} onPointerDown={e => e.preventDefault()}>
        <span className="tm-3d-face"><ArrowRight size={24} strokeWidth={3}/></span></button>
    </form>}
    {!isDrawer && written && (phase === 'guessing' || phase === 'judging') && !!game.answers?.length && <ul className="tm-mine">
      {game.answers.map(a => <li key={a.id} className={a.ok === false ? 'is-no' : ''} dir="auto">{a.text}</li>)}
    </ul>}

    <Picture strokes={phase === 'drawing' ? null : game.drawings?.[i]}>
      {phase === 'drawing' && <div className="tm-pad-count"><b key={wordKey}>{t.mark}</b></div>}
    </Picture>

    {phase === 'reveal' && <div className={`tm-got ${winner ? '' : 'is-none'}`} role="status">
      {winner ? <><strong dir="auto">{t.gotIt1(winner === me ? null : names[winner])}</strong><span dir="auto">{t.bothScore(names[winner], drawerName)}</span></> : <strong>{t.nobody}</strong>}
    </div>}

    {!isDrawer && !written && phase === 'guessing' && <p className="tm-shout">{t.shout}</p>}

    {isDrawer && (phase === 'guessing' || phase === 'judging') && <div className="tm-bar tm-judge-bar tm-decide">
      {written ? <>
        {open.length ? <ul className="tm-answers">{open.map(a => <li key={a.id} className={a.match ? 'is-match' : ''}>
          <span><small dir="auto">{names[a.pid]}</small><b dir="auto">{a.text}</b></span>
          <Btn kind="wrong" aria-label={t.wrong} disabled={deciding} onClick={() => decide({answer: a.id, yes: false}, a.id)}><X size={22} strokeWidth={3}/></Btn>
          <Btn kind="right" aria-label={t.right} disabled={deciding} onClick={() => decide({answer: a.id, yes: true})}><Check size={22} strokeWidth={3}/></Btn>
        </li>)}</ul> : <p className="tm-muted tm-center">{t.guessesHere}</p>}
      </> : <>
        <p className="tm-muted tm-center">{t.whoSaid}</p>
        <div className="tm-names">{game.players.filter(p => p.id !== me).map(p => <Btn key={p.id} kind="right" disabled={deciding} onClick={() => decide({winner: p.id})}><span dir="auto">{p.name}</span></Btn>)}</div>
      </>}
      {nobody}
    </div>}
    {host && !isDrawer && game.can_skip && <button type="button" className="tm-link tm-skip tm-skip-light" disabled={busy} onClick={() => act('next')}>{t.skip}</button>}
  </div>;
}
