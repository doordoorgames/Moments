import React, {useCallback, useEffect, useRef, useState} from 'react';
import DrawPad from '../tiktokMemory/DrawPad';
import Sketch from '../tiktokMemory/Sketch';

// Round 2: TikTok Memory's own drawing pad and rules, dressed for the arcade and graded in a circle.
function Grid({m, marks, words, cursor, live, onPick}) {
  return <div className="cup-grid" style={{'--cols': m.cols, '--rows': m.rows}}>
    {Array.from({length: m.length}, (_, i) => {
      const mark = marks?.[i];
      const cls = ['cup-cell', mark === true && 'is-right', mark === false && 'is-wrong', cursor === i && 'is-cursor', live === i && 'is-live'].filter(Boolean).join(' ');
      return <button type="button" key={i} className={cls} disabled={!onPick} onClick={onPick ? () => onPick(i) : undefined} aria-label={String(i + 1)}>
        <i dir="ltr">{i + 1}</i>
        {m.drawings?.[i] != null && <Sketch strokes={m.drawings[i]}/>}
        {words?.[i] && <span>{words[i]}</span>}
      </button>;
    })}
  </div>;
}

export default function MemoryRound({game, t, send, offset, onError, refresh, Go}) {
  const m = game.memory, me = game.me;
  const people = Object.fromEntries(game.players.map(p => [p.id, p]));
  const name = id => people[id]?.name || '';
  const drawing = me === m.drawer, grading = me === m.judge;
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now() / 1000);
  const [cursor, setCursor] = useState(null);
  const [mine, setMine] = useState({}); // marks tapped here that the server has not confirmed yet
  const drafts = useRef({}), sending = useRef(false), again = useRef(false), tries = useRef(0), chain = useRef(Promise.resolve());
  const latest = useRef(m); latest.current = m;

  useEffect(() => { setCursor(null); setMine({}); drafts.current = {}; tries.current = 0; }, [m.run, m.turn]);
  useEffect(() => {
    if (m.phase !== 'drawing') return undefined;
    const id = setInterval(() => setNow(Date.now() / 1000), 100);
    return () => clearInterval(id);
  }, [m.phase]);

  const act = useCallback(async (action, extra) => {
    setBusy(true);
    try { await send('/action', {action, ...extra}); } catch (e) { onError(e.message); refresh(); } finally { setBusy(false); }
  }, [send, onError, refresh]);

  // each drawing goes up as its three seconds end; a lost one is sent again
  const flush = useCallback(async () => {
    if (sending.current) { again.current = true; return; }
    const batch = {...drafts.current};
    if (!Object.keys(batch).length) return;
    sending.current = true;
    let lost = false;
    try {
      await send('/draw', {drawings: batch});
      Object.keys(batch).forEach(k => { if (drafts.current[k] === batch[k]) delete drafts.current[k]; });
      tries.current = 0;
    } catch { lost = true; }
    sending.current = false;
    if (again.current) { again.current = false; flush(); }
    else if (lost && tries.current < 8) { tries.current += 1; setTimeout(flush, 600); }
  }, [send]);
  const submit = useCallback((i, strokes) => { drafts.current[i] = strokes; flush(); }, [flush]);
  const finished = useCallback(() => {
    flush();
    setTimeout(() => { if (latest.current?.phase === 'drawing') send('/action', {action: 'done'}).catch(refresh); }, 2500);
  }, [flush, send, refresh]);

  const marks = (m.marks || []).map((v, i) => (i in mine ? mine[i] : v));
  const open = marks.findIndex(v => v == null);
  const at = cursor ?? (open >= 0 ? open : null);
  const score = marks.filter(Boolean).length;
  const mark = value => {
    const i = at;
    setMine(o => ({...o, [i]: value})); setCursor(null);
    chain.current = chain.current.then(async () => {
      try { await send('/action', {action: 'mark', index: i, value}); } catch (e) { onError(e.message); refresh(); }
      setMine(o => { const n = {...o}; if (n[i] === value) delete n[i]; return n; });
    });
  };

  const order = <ol className="cup-order">{m.order.map((id, i) => <li key={id} className={i === m.turn ? 'is-now' : i < m.turn ? 'is-done' : ''}>
    <span dir="auto">{name(id)}</span>{m.scores[id] != null && <b dir="ltr">{m.scores[id]}</b>}</li>)}</ol>;

  if (m.phase === 'ready') return <div className="cup-panel cup-memory">
    <h2 className="cr-prompt" dir="auto">{drawing ? t.yourTurn : t.turnOf(name(m.drawer))}</h2>
    <p className="cup-line">{drawing ? t.drawHint : t.watchHint}</p>
    <p className="cup-line is-strong" dir="auto">{grading ? t.youGrade : t.graderIs(name(m.judge))}</p>
    {drawing && <Go disabled={busy} onClick={() => act('ready')}>{t.ready}</Go>}
    {order}
    {game.acting && !drawing && <button type="button" className="cr-link cup-small" disabled={busy} onClick={() => act('skip', {at: game.version})}>{t.skipPlayer}</button>}
  </div>;

  if (m.phase === 'drawing') {
    if (drawing) return <div className="cup-draw"><DrawPad key={`${m.run}:${m.turn}`} words={m.words || []} drawAt={m.draw_at} step={m.step} offset={offset.current}
      onSubmit={submit} onDone={finished} t={t}/></div>;
    const s = now + offset.current - m.draw_at, i = Math.floor(s / m.step), on = s >= 0 && i < m.length;
    return <div className="cup-panel cup-memory">
      <p className="cup-line" dir="auto">{t.isDrawing(name(m.drawer))}</p>
      <strong className="cup-word" key={on ? i : s < 0 ? `c${Math.ceil(-s)}` : 'end'}>{on ? m.words?.[i] : s < 0 ? Math.max(1, Math.ceil(-s)) : t.done}</strong>
      <div className="cup-bar"><i style={{transform: `scaleX(${on ? 1 - (s % m.step) / m.step : s < 0 ? 1 : 0})`}}/></div>
      <Grid m={m} live={on ? i : null}/>
    </div>;
  }

  if (m.phase === 'recall') {
    const graderAway = !people[m.judge]?.here;
    return <div className="cup-panel cup-memory">
      <div className="cup-recall-head"><p className="cup-line" dir="auto">{drawing ? t.sayThem : grading ? t.gradeHint : t.theySay(name(m.drawer))}</p><b dir="ltr">{score}/{m.length}</b></div>
      <Grid m={m} marks={marks} words={grading ? m.words : m.words?.map((w, i) => (marks[i] == null ? null : w))} cursor={grading ? at : null} onPick={grading ? setCursor : null}/>
      {grading && <div className="cup-judge">
        {at != null ? <>
          <strong dir="auto"><small dir="ltr">{at + 1}</small> {m.words?.[at]}</strong>
          <div><button type="button" className="cup-key is-no" onClick={() => mark(false)}>{t.wrong}</button><button type="button" className="cup-key is-yes" onClick={() => mark(true)}>{t.right}</button></div>
        </> : <Go disabled={busy} onClick={async () => { setBusy(true); await chain.current; act('lock'); /* every mark has landed first */ }}>{t.lock(score)}</Go>}
      </div>}
      {!grading && !drawing && graderAway && (game.acting || m.drawer === game.host) && <div className="cup-judge">
        <p className="cup-line" dir="auto">{t.takeoverNote(name(m.judge))}</p>
        <button type="button" className="cup-key is-yes" disabled={busy} onClick={() => act('takeover')}>{t.takeover}</button>
      </div>}
    </div>;
  }

  return <div className="cup-panel cup-memory">
    <h2 className="cr-prompt" dir="auto">{t.scored(name(m.drawer), m.scores[m.drawer] ?? score)}</h2>
    <Grid m={m} marks={m.marks} words={m.words}/>
  </div>;
}
