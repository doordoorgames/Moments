"""Dordor Cup rooms, stored in the existing rooms table (encrypted flags) like the other games.

Every write happens under one lock per room and the server's clock, so "first" is always decided here.
The admin's question history lives in the cup_history table, keyed by a random key kept on the admin's phone.
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Header, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

import cup as engine
from clock_race_admin_api import refresh_live
from emoji_rooftop_api import BANK_CODES

log = logging.getLogger('cup')
PREFIX = 'dordor_cup_v1:'
ROOM_CODE_RE = re.compile(r'^\d{5}$')
AWAY = 14.0  # a phone that has not asked for this long is not here (they ask every 4 seconds)
GAMES = ('race', 'memory', 'tv', 'letter', 'emoji')


class Conflict(HTTPException):
    """The room changed between read and write. Safe to retry."""


class Nick(BaseModel):
    nickname: str = Field(min_length=1, max_length=60)


class Create(Nick):
    lang: Literal['ar', 'en'] = 'ar'
    admin_key: str = Field(default='', max_length=80)


class Answer(BaseModel):
    run: str = Field(max_length=40)
    round: int = Field(ge=0, le=4)
    index: int = Field(ge=0, le=60)
    answer: Any = None
    epoch: int = Field(default=0, ge=0)


class Action(BaseModel):
    action: Literal['start', 'again', 'skip', 'accept', 'remove', 'ready', 'done', 'mark', 'lock', 'takeover']
    id: Optional[str] = Field(default=None, max_length=40)
    index: Optional[int] = Field(default=None, ge=0, le=60)
    value: Optional[bool] = None
    at: Optional[int] = None  # the room version the button was shown for: a double tap never skips two screens


class Draw(BaseModel):
    drawings: dict


def router(db, query):
    api = APIRouter(prefix='/api/cup')
    locks = defaultdict(asyncio.Lock)
    sockets = defaultdict(set)
    seen_at = defaultdict(dict)
    born = time.time()

    def cipher():
        key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or os.environ.get('SUPABASE_KEY')
        if not key:
            raise HTTPException(503, 'Room storage is not configured.')
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(('dordor-cup:' + key).encode()).digest()))

    def pack(g):
        return [PREFIX + cipher().encrypt(json.dumps(g).encode()).decode()]

    async def load(code):
        if not ROOM_CODE_RE.fullmatch(code):
            raise HTTPException(400, 'كود الغرفة لازم يكون خمس أرقام.')
        result = await query(lambda: db().table('rooms').select('flags,wheel_winner_choice_id').eq('code', code).maybe_single().execute())
        flags = result.data.get('flags') if result and result.data else None
        if not flags or not isinstance(flags[0], str) or not flags[0].startswith(PREFIX):
            raise HTTPException(404, 'ما لقينا هالغرفة. تأكد من الكود.')
        try:
            g = json.loads(cipher().decrypt(flags[0][len(PREFIX):].encode()))
        except InvalidToken:
            raise HTTPException(503, 'Room cannot be decrypted with the current server key.')
        if g.get('v') != engine.VERSION:
            raise HTTPException(410, 'هالغرفة قديمة، سوّ غرفة جديدة.')
        return g, result.data['wheel_winner_choice_id']

    async def save(code, g, old, tell=True):
        result = await query(lambda: db().table('rooms').update({'flags': pack(g), 'wheel_winner_choice_id': secrets.token_hex(16)})
                             .eq('code', code).eq('wheel_winner_choice_id', old).execute())
        if not result.data:
            raise Conflict(503, 'الغرفة تغيرت. جرب مرة ثانية.')
        if tell:
            for ws in list(sockets[code]):
                asyncio.ensure_future(notify(ws))  # never hold the room's lock for a slow phone

    async def notify(ws, message=None):
        try:
            await asyncio.wait_for(ws.send_json(message or {'type': 'refresh'}), timeout=2)
        except Exception:
            pass

    def auth(g, code, authorization):
        try:
            scheme, credential = (authorization or '').split(' ', 1)
            pid, token = credential.split(':', 1)
            if scheme.lower() != 'bearer':
                raise ValueError()
            p = engine.authenticate(g, pid, token)
        except (ValueError, engine.GameError):
            raise HTTPException(403, 'ما قدرنا نتأكد منك. ادخل الغرفة من جديد.' if g['lang'] == 'ar' else 'Your seat could not be found. Join again.')
        seen_at[code][p['id']] = time.time()
        return p

    def online(g, code):
        now = time.time()
        fresh = now - born < AWAY  # just restarted: nobody has had the chance to ask yet
        return {p['id'] for p in g['players'] if fresh or now - seen_at[code].get(p['id'], 0) < AWAY}

    def show(g, code, pid):
        here = online(g, code)
        return engine.view(g, pid, time.time(), here, acting=g['host'] not in here)

    async def change(code, authorization, fn):
        """Read, apply, write; on a lost write read again and re-apply. fn(g, me) -> (changed, result, tell)."""
        async with locks[code]:
            for attempt in range(6):
                g, old = await load(code)
                me = auth(g, code, authorization)
                moved = engine.settle(g, time.time())
                try:
                    changed, result, tell = fn(g, me)
                except engine.GameError as e:
                    if moved:
                        try:
                            await save(code, g, old)
                        except Conflict:
                            pass
                    raise HTTPException(409, e.text(g['lang']))
                try:
                    if changed or moved:
                        await save(code, g, old, tell or moved)
                    return g, me, result
                except Conflict:
                    if attempt == 5:
                        raise
                    await asyncio.sleep(0.05 * (attempt + 1))

    # ---------------------------------------------------------------- the admin's history

    async def history(admin_key, lang):
        if not admin_key:
            return {}
        out = {}

        async def one(game):
            rows = await query(lambda: db().table('cup_history').select('entry').eq('admin_key', admin_key).eq('game', game)
                               .order('seen_at', desc=True).limit(1000).execute())
            data = rows.data or []
            out[game] = {r['entry']: len(data) - i for i, r in enumerate(data)}
        try:
            await asyncio.gather(*(one(f'{k}:{lang}') for k in GAMES))
        except Exception as exc:  # a Cup without history is better than no Cup
            log.warning('Dordor Cup: history could not be read: %s', exc)
        return out

    async def remember(admin_key, entries):
        rows = [dict(admin_key=admin_key, game=game, entry=str(e)[:300], seen_at=datetime.now(timezone.utc).isoformat())
                for game, items in entries.items() for e in dict.fromkeys(items)]
        if not admin_key or not rows:
            return
        try:
            await query(lambda: db().table('cup_history').upsert(rows, on_conflict='admin_key,game,entry').execute())
        except Exception as exc:
            log.warning('Dordor Cup: history could not be saved: %s', exc)

    async def clues(lang):
        """The Emoji Rooftop bank as the studio last published it."""
        try:
            result = await query(lambda: db().table('rooms').select('flags').eq('code', BANK_CODES[lang]).maybe_single().execute())
            flags = result.data.get('flags') if result and result.data else None
            if isinstance(flags, list) and flags and isinstance(flags[0], dict):
                good = [c for c in flags if c.get('category') and c.get('emojis') and c.get('answer')]
                if len(good) >= 10:
                    return good
        except Exception:
            pass
        return list(engine.emoji.SEEDS[lang])

    # ---------------------------------------------------------------- rooms

    @api.post('/rooms')
    async def create(body: Create, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        try:
            g, host = engine.new_cup(body.nickname, body.lang, body.admin_key)
        except engine.GameError as e:
            raise HTTPException(400, e.text(body.lang))
        for _ in range(50):
            code = f'{secrets.randbelow(100000):05d}'
            existing = await query(lambda: db().table('rooms').select('code').eq('code', code).maybe_single().execute())
            if existing and existing.data:
                continue
            try:
                await query(lambda: db().table('rooms').insert({'code': code, 'flags': pack(g), 'wheel_winner_choice_id': secrets.token_hex(16),
                                                                'created_at': datetime.now(timezone.utc).isoformat()}).execute())
            except Exception as exc:
                if 'duplicate' in str(exc).lower() or '23505' in str(exc):
                    continue
                raise
            seen_at[code][host['id']] = time.time()
            return dict(code=code, player_id=host['id'], token=host['token'], state=show(g, code, host['id']))
        raise HTTPException(503, 'ما قدرنا ننشئ غرفة. جرب مرة ثانية.')

    @api.post('/rooms/{code}/join')
    async def join(code: str, body: Nick, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        async with locks[code]:
            for attempt in range(6):
                g, old = await load(code)
                try:
                    p = engine.add_player(g, body.nickname)
                except engine.GameError as e:
                    raise HTTPException(400, e.text(g['lang']))
                try:
                    await save(code, g, old)
                    break
                except Conflict:
                    if attempt == 5:
                        raise
            seen_at[code][p['id']] = time.time()
            return dict(code=code, player_id=p['id'], token=p['token'], state=show(g, code, p['id']))

    @api.get('/rooms/{code}')
    async def state(code: str, response: Response, authorization: str = Header(default='')):
        response.headers['Cache-Control'] = 'private, no-store'
        g, _ = await load(code)
        me = auth(g, code, authorization)
        if engine.settle(g, time.time()):  # a throwaway copy: only tells us the time is up
            g, me, _ = await change(code, authorization, lambda g, me: (False, None, False))
        return show(g, code, me['id'])

    @api.post('/rooms/{code}/answer')
    async def answer(code: str, body: Answer, response: Response, authorization: str = Header(default='')):
        response.headers['Cache-Control'] = 'private, no-store'
        at = time.time()  # answers wait their turn in the order they arrive

        async with locks[code]:
            for attempt in range(6):
                g, old = await load(code)
                me = auth(g, code, authorization)
                if g['phase'] == 'race':
                    r = engine.race_answer(g, me['id'], body.run, body.index, body.epoch, body.answer, time.time())
                else:
                    r = engine.answer(g, me['id'], body.run, body.round, body.index, body.answer, time.time(), at)
                try:
                    if r['changed']:
                        await save(code, g, old, not r.get('quiet'))
                    break
                except Conflict:
                    if attempt == 5:
                        raise
                    await asyncio.sleep(0.05 * (attempt + 1))
        if r.get('quiet') and g['phase'] == 'race':  # only the numbers on top move: no need to read the whole room again
            news = {'type': 'places', 'run': g['run'], 'places': engine.race_places(g)}
            for ws in list(sockets[code]):
                asyncio.ensure_future(notify(ws, news))
        out = {k: v for k, v in r.items() if k not in ('changed', 'quiet')}
        out['state'] = show(g, code, me['id'])
        return out

    @api.post('/rooms/{code}/action')
    async def action(code: str, body: Action, response: Response, authorization: str = Header(default='')):
        response.headers['Cache-Control'] = 'private, no-store'
        remembered, setup = {}, None
        if body.action == 'start':
            await refresh_live()  # لحّق questions as the studio last published them
            g, _ = await load(code)
            auth(g, code, authorization)
            setup = await asyncio.gather(history(g['admin_key'], g['lang']), clues(g['lang']))

        def apply(g, me):
            now, pid = time.time(), me['id']
            acting = g['host'] not in online(g, code)
            if body.action == 'start':
                remembered.clear()
                remembered.update(engine.start(g, pid, now, *setup))
            elif body.action == 'again':
                engine.again(g, pid)
            elif body.action == 'remove':
                engine.remove(g, pid, body.id)
            elif body.action == 'skip':
                if body.at is not None and body.at != g['version']:
                    return False, None, False
                return engine.skip(g, pid, now, acting), None, True
            elif body.action == 'accept':
                engine.accept(g, pid, body.id, now, acting)
            else:
                before = set((g['memory'] or {}).get('used', []))
                engine.draw(g, pid, body.action, now, index=body.index, value=body.value, acting=acting)
                if body.action == 'ready':
                    after = set(g['memory']['used'])
                    remembered.clear()
                    remembered[f'memory:{g["lang"]}'] = [str(i) for i in (after - before or after)]
            return True, None, True
        g, me, _ = await change(code, authorization, apply)
        if remembered:
            await remember(g['admin_key'], remembered)
        return show(g, code, me['id'])

    @api.post('/rooms/{code}/draw')
    async def draw(code: str, body: Draw, response: Response, authorization: str = Header(default='')):
        response.headers['Cache-Control'] = 'private, no-store'

        def apply(g, me):
            if g['phase'] != 'draw':
                return False, None, False
            return engine.draw(g, me['id'], 'send', time.time(), drawings=body.drawings), None, True
        g, me, _ = await change(code, authorization, apply)
        return show(g, code, me['id'])

    @api.websocket('/rooms/{code}/live')
    async def live(ws: WebSocket, code: str):
        await ws.accept()
        try:
            creds = await asyncio.wait_for(ws.receive_json(), 10)
            g, _ = await load(code)
            auth(g, code, creds.get('authorization', ''))
            sockets[code].add(ws)
            await ws.send_json({'type': 'refresh'})
            while True:
                await asyncio.wait_for(ws.receive_text(), 60)
                await ws.send_json({'type': 'pong'})
        except (WebSocketDisconnect, asyncio.TimeoutError, HTTPException, ValueError, TypeError, AttributeError):
            pass
        finally:
            sockets[code].discard(ws)
            try:
                await ws.close()
            except Exception:
                pass

    return api
