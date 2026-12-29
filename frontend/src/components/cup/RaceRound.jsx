import React, {useCallback, useEffect, useRef, useState} from 'react';
import {flushSync} from 'react-dom';
import AppErrorBoundary from '../AppErrorBoundary';
import Face from '../clockRace/Face';
import {TASK_VIEWS, stroopPrompt} from '../clockRace/Tasks';
import {picturePrompt} from '../clockRace/PictureTasks';
import {iqPrompt} from '../clockRace/IqTasks';
import {localCheck} from '../clockRace/localCheck';
import {preloadFrom} from '../clockRace/preload';
import {TEXT as RACE_TEXT} from '../clockRace/text';
import {accentVars} from '../clockRace/theme';

// Round 1: لحّق as it is played on its own. Every phone runs at its own speed; the next question comes the
// moment the last one is answered, and the answers travel to the server behind it, one at a time and in order.
const GUARD = 180, WRONG = 1000, BACK = 1600, PRICE = 900;
const HEART = ['.XX...XX.', 'XXXX.XXXX', 'XXXXXXXXX', 'XXXXXXXXX', '.XXXXXXX.', '..XXXXX..', '...XXX...', '....X....']
  .flatMap((row, y) => [...row].map((c, x) => c === 'X' ? `M${x} ${y}h1v1h-1z` : '')).join('');

export default function RaceRound({game, t, lang, send, refresh, onError}) {
  const tasks = game.tasks, total = tasks.length;
  const [me, setMe] = useState(game.mine);
  const [sad, setSad] = useState(null); // 'wrong' | 'back'
  const at = useRef(me), locked = useRef(false), guard = useRef(0), queue = useRef([]), busy = useRef(false), alive = useRef(true), word = useRef(null);
  const move = useCallback(next => { at.current = next; flushSync(() => setMe(next)); guard.current = Date.now() + GUARD; if (tasks[next.done]?.type === 'word') word.current?.focus(); }, [tasks]);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => { preloadFrom(tasks, me.done); }, [tasks.length, me.done, game.run]); // eslint-disable-line react-hooks/exhaustive-deps

  // back from a reload or a lost connection: the server knows where this player is
  const settle = useCallback(server => {
    const m = at.current;
    if (!server || queue.current.length || busy.current || locked.current) return;
    if (server.epoch > m.epoch || (server.epoch === m.epoch && server.done > m.done)) move(server);
  }, [move]);
  useEffect(() => { settle(game.mine); }, [game.mine, settle]);

  const pump = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    while (queue.current.length && alive.current) {
      const job = queue.current[0];
      let r = null;
      for (let n = 0; n < 8 && !r && alive.current; n++) {
        try { r = await send('/answer', job.body); }
        catch (e) { if (e.status && e.status < 500) break; await new Promise(ok => setTimeout(ok, 400 * (n + 1))); }
      }
      queue.current.shift();
      job.done(r);
      if (!r || r.reason === 'order') { // the phone and the server disagree: the server is right
        queue.current.forEach(j => j.done(null)); queue.current = [];
        if (r?.mine && alive.current) move(r.mine); else refresh();
      }
    }
    busy.current = false;
  }, [send, refresh, move]);
  const post = useCallback(value => new Promise(done => {
    queue.current.push({done, body: {run: game.run, round: 0, index: at.current.done, epoch: at.current.epoch, answer: value}});
    pump();
  }), [game.run, pump]);

  const right = () => move({...at.current, done: at.current.done + 1});
  const pick = value => {
    const task = tasks[at.current.done];
    if (!task || locked.current || Date.now() < guard.current) return false;
    const good = !!localCheck(task, value);
    post(value);
    if (good) {
      if (task.type !== 'price') { right(); return true; }
      locked.current = true; // the prices show for a moment
      setTimeout(() => { locked.current = false; if (alive.current) right(); }, PRICE);
      return true;
    }
    locked.current = true;
    const now = at.current, misses = now.misses + 1, back = misses >= game.lives;
    at.current = {...now, misses}; setMe(at.current); setSad(back ? 'back' : 'wrong');
    setTimeout(() => {
      locked.current = false;
      if (!alive.current) return;
      setSad(null);
      move(back ? {done: 0, misses: 0, epoch: now.epoch + 1} : {...at.current, done: now.done + 1});
    }, back ? BACK : WRONG);
    return true;
  };
  const type = async value => {
    if (locked.current) return;
    const r = await post(value);
    if (!alive.current) return;
    if (r?.right) right(); else if (r?.reason === 'try_again') onError(t.retry); else if (!r) onError(t.unreachable);
  };

  const task = tasks[me.done], rt = RACE_TEXT[lang];
  const View = task && TASK_VIEWS[task.type];
  const left = Math.max(0, game.lives - me.misses);
  const prompt = !task || task.type === 'photo' ? null : task.type === 'stroop' ? stroopPrompt(task, rt, lang) : task.type === 'geo' ? rt.geo[task.variant] : task.type === 'avoid' ? rt.avoid(task)
    : task.type === 'iq' ? iqPrompt(task, rt) : ['belong', 'older', 'compare', 'which'].includes(task.type) ? picturePrompt(task, lang)
      : task.type === 'animal' ? rt.animal(lang === 'ar' ? task.target[1] : task.target[2]) : rt.prompts[task.type];
  const key = `${me.epoch}:${me.done}`;
  return <>
    <div className="cr-open-head"><div className="cr-task-head"><span className="cr-count" dir="ltr">{Math.min(me.done + 1, total)}/{total}</span>
      <span className={`cr-hearts ${left === 1 ? 'is-last' : ''}`} dir="ltr" role="img" aria-label={rt.hearts(left)}>{Array.from({length: game.lives}, (_, i) =>
        <svg key={i} viewBox="0 0 9 8" className={`cr-heart is-pixel ${i < left ? 'is-full' : 'is-empty'}`} shapeRendering="crispEdges" aria-hidden="true"><path d={HEART}/><path className="cr-heart-shine" d="M1 1h1v1h-1z"/></svg>)}</span>
      <span className="cup-round-name" dir="auto">{t.rounds.race[0]}</span></div></div>
    <div className={`cr-open-body cr-stage-${task?.type || 'done'}`} ref={game.measure}>
      {task ? <div className="cr-play cup-race" key={key} style={accentVars(me.done)}>
        {prompt && <h2 className="cr-prompt" dir="auto">{prompt}</h2>}
        <div className="cr-task-body"><AppErrorBoundary compact resetKey={key}><View task={task} t={rt} lang={lang} onPick={pick} onWord={type} inputRef={word} roster={[]} players={game.players} me={game.me} index={me.done}/></AppErrorBoundary></div>
      </div> : null}
    </div>
    {sad && <div className="cr-sad cup-back" role="status"><div className="cr-sad-face"><Face mood="sad" color={0}/></div>{sad === 'back' && <h2 className="cup-none">{t.raceBack}</h2>}</div>}
  </>;
}
