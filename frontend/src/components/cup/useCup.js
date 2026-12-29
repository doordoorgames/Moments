import {useCallback, useEffect, useRef, useState} from 'react';
import {BACKEND_URL} from '@/lib/api';

// The room on this phone: one GET for the truth, a socket that only says "look again", and the server's clock.
const KEY = code => `dordor-cup-session:${code}`;
export function savedSeat(code) { try { return JSON.parse(localStorage.getItem(KEY(code)) || 'null'); } catch { return null; } }
export function saveSeat(code, seat) { try { localStorage.setItem(KEY(code), JSON.stringify(seat)); } catch { /* private mode */ } }

// Which questions this admin has already had is remembered on the server under this random key.
export function adminKey() {
  try {
    let k = localStorage.getItem('dordor-cup-admin');
    if (!k) {
      k = Array.from(crypto.getRandomValues(new Uint8Array(20)), b => b.toString(16).padStart(2, '0')).join('');
      localStorage.setItem('dordor-cup-admin', k);
    }
    return k;
  } catch { return ''; }
}

export async function request(path, body, auth, t) {
  if (!BACKEND_URL) throw new Error(t.noBackend);
  let response;
  try {
    response = await fetch(`${BACKEND_URL}/api/cup${path}`, {
      method: body ? 'POST' : 'GET', cache: 'no-store',
      headers: {'Content-Type': 'application/json', ...(auth ? {Authorization: auth} : {})},
      ...(body ? {body: JSON.stringify(body)} : {}),
    });
  } catch { throw new Error(t.unreachable); }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) { const err = new Error(typeof result.detail === 'string' ? result.detail : t.unreachable); err.status = response.status; throw err; }
  return result;
}

export function useCup(code, t) {
  const [seat, setSeat] = useState(() => code ? savedSeat(code) : null);
  const [game, setGame] = useState(null);
  const [error, setError] = useState('');
  const offset = useRef(0), best = useRef(null);
  const auth = seat ? `Bearer ${seat.player_id}:${seat.token}` : '';
  const live = useRef({});
  live.current = {code, auth, t};

  const accept = useCallback(view => {
    if (!view) return;
    // a slow answer from the server never takes the screen backwards
    if (best.current && view.version < best.current.version) return;
    if (best.current && view.version === best.current.version && view.now < best.current.now) return;
    best.current = view;
    offset.current = view.now - Date.now() / 1000;
    setGame(view);
  }, []);

  const refresh = useCallback(async () => {
    const {code: c, auth: a, t: tx} = live.current;
    if (!c || !a) return;
    try { accept(await request(`/rooms/${c}`, null, a, tx)); setError(''); }
    catch (e) {
      if ([403, 404, 410].includes(e.status)) { try { localStorage.removeItem(KEY(c)); } catch { /* fine */ } best.current = null; setSeat(null); setGame(null); }
      setError(e.message);
    }
  }, [accept]);

  const send = useCallback(async (path, body) => {
    const {code: c, auth: a, t: tx} = live.current;
    const r = await request(`/rooms/${c}${path}`, body, a, tx);
    accept(r.state || r);
    return r;
  }, [accept]);

  useEffect(() => { best.current = null; setSeat(code ? savedSeat(code) : null); }, [code]);

  useEffect(() => {
    if (!code || !auth) return undefined;
    refresh();
    const poll = setInterval(refresh, 4000);
    let socket, retry, stopped = false;
    const connect = () => {
      try { socket = new WebSocket(`${BACKEND_URL.replace(/^http/, 'ws')}/api/cup/rooms/${code}/live`); } catch { return; }
      socket.onopen = () => socket.send(JSON.stringify({authorization: auth}));
      socket.onmessage = e => { try { const m = JSON.parse(e.data);
        if (m.type === 'refresh') refresh();
        else if (m.type === 'places') setGame(g => (g?.phase === 'race' && g.run === m.run ? {...g, places: m.places} : g)); } catch { /* ignore */ } };
      socket.onclose = () => { if (!stopped) retry = setTimeout(connect, 2000); };
    };
    connect();
    const beat = setInterval(() => { if (socket?.readyState === 1) socket.send('ping'); }, 25000);
    const wake = () => { if (!document.hidden) refresh(); };
    window.addEventListener('online', wake); window.addEventListener('focus', wake); document.addEventListener('visibilitychange', wake);
    return () => { stopped = true; clearInterval(poll); clearInterval(beat); clearTimeout(retry); socket?.close();
      window.removeEventListener('online', wake); window.removeEventListener('focus', wake); document.removeEventListener('visibilitychange', wake); };
  }, [code, auth, refresh]);

  // The moment a phase's time is up, ask: whoever asks first moves the whole room on.
  const until = game?.until, phase = game?.phase, version = game?.version;
  useEffect(() => {
    if (!until) return undefined;
    const wait = (until - offset.current) * 1000 - Date.now() + (phase === 'ask' ? 450 : 40) + Math.random() * 120;
    const id = setTimeout(refresh, Math.max(60, wait));
    return () => clearTimeout(id);
  }, [until, phase, version, refresh]);

  return {seat, setSeat, game, accept, refresh, send, error, setError, offset};
}
