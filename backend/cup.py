"""Dordor Cup: one tournament made of five games that already exist.

  1  لحّق             a race through the same 20 questions at your own pace: first to finish takes 10 points
  2  TikTok Memory     9 drawings each, graded by the player before you (tiktok_memory.py runs it)
  3  Letter TV        15 start-and-end letter pairs, first valid answer wins the point
  4  Letter Challenge 15 categories, one letter for the whole round, first valid answer wins
  5  Emoji            10 riddles, first right answer wins; a tie for first is settled by sudden-death riddles

Nobody is ever eliminated. The questions, drawings and riddles come from the original games' own engines and
banks; this file only runs the tournament around them. The original games are untouched.

The clock: `until` is when the current phase ends. Any phone that asks moves the room on, one phase at a time
and counted from that moment, so a room where every phone is asleep simply waits instead of racing ahead.
"""
import gzip
import json
import os
import random
import re
import secrets
import uuid
from functools import lru_cache

import clock_race as race
import clock_race_ar as AR
import emoji_rooftop as emoji
import tiktok_memory as memory
from tiktok_memory_words import WORDS as DRAW_WORDS

VERSION = 2  # 2: round 1 is a race
LANGS = ('ar', 'en')
MAX_PLAYERS = 12
NAME_MAX = 16
ROUNDS = (('race', 20), ('memory', 9), ('tv', 15), ('letter', 15), ('emoji', 10))
KINDS = [k for k, _ in ROUNDS]
INTRO = 6.0
ASK = 10.0
RACE_POINTS = 10    # لحّق: all of it to the first player through every question, nothing to the rest
RACE_LIMIT = 900.0  # a race everybody walked away from ends by itself, with no points
LIVES = 3           # as in لحّق itself: the third mistake sends you back to the first question
REVEAL = 4.0
APPEAL = 9.0        # nobody scored but somebody typed something: time for the admin to accept it
STANDINGS = 9.0
RESULT = 6.0        # a memory score on screen before the next player
GRACE = 0.4         # an answer already on its way when the clock ran out
MAX_TRIES = 60
_rng = random.SystemRandom()


class GameError(ValueError):
    def __init__(self, en, ar=None):
        super().__init__(en)
        self.ar = ar or en

    def text(self, lang):
        return self.ar if lang == 'ar' else str(self)


@lru_cache(maxsize=1)
def bank():
    with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cup_words.json.gz')) as f:
        data = json.load(f)
    for lang in LANGS:
        data[lang]['words'] = frozenset(data[lang]['words'])
        data[lang]['cats'] = {k: frozenset(v) for k, v in data[lang]['cats'].items()}
    return data


# ------------------------------------------------------------------ answers

def _near(typed, pool):
    """One slip is forgiven in words of five letters or more, never in the first letter."""
    if len(typed) < 4:
        return False
    if len(typed) == 4:  # a dropped letter only: piza for pizza
        letters = 'abcdefghijklmnopqrstuvwxyz' if typed[0] < '\u0600' else 'ابتثجحخدذرزسشصضطظعغفقكلمنهوي'
        return any(typed[:i] + c + typed[i:] in pool for i in range(2, 4) for c in letters)
    letters = 'abcdefghijklmnopqrstuvwxyz' if typed[0] < '\u0600' else 'ابتثجحخدذرزسشصضطظعغفقكلمنهوي'
    for i in range(1, len(typed) + 1):
        if i < len(typed) and typed[:i] + typed[i + 1:] in pool:
            return True
        for c in letters:
            if typed[:i] + c + typed[i:] in pool or (i < len(typed) and typed[:i] + c + typed[i + 1:] in pool):
                return True
    return False


def check_pair(lang, first, last, text):
    words = bank()[lang]['words']
    typed = AR.norm(text) if lang == 'ar' else race.compact(text)
    # one word only: "mass and mess" is not an answer
    if len(str(text).split()) > 1 or len(typed) < 2 or typed[0] != first.lower() or typed[-1] != last.lower():
        return False
    return typed in words


def check_category(lang, category, letter, text):
    pool = bank()[lang]['cats'][category]
    if lang == 'ar':
        n = AR.norm(text)
        typed = AR.loose(AR.strip_article(n))
        return len(typed) > 1 and typed[0] == AR.norm(letter) and (typed in pool or _near(typed, pool))
    typed = race.compact(re.sub(r'^\s*(a|an|the|my|some)\s+', '', str(text).lower()))
    if len(typed) < 2 or typed[0] != letter.lower():
        return False
    forms = {typed, typed[:-1] if typed.endswith('s') else typed, typed[:-2] if typed.endswith('es') else typed, typed + 's'}
    return any(f in pool for f in forms if len(f) > 1) or _near(typed, pool)


def check_emoji(clue, text):
    typed = emoji.normalize(text)
    if len(typed) < 2:
        return False
    for answer in [clue['answer']] + list(clue.get('aliases') or []):
        want = emoji.normalize(answer)
        slips = 0 if len(want) < 5 else 1 if len(want) < 8 else 2
        if _distance(typed, want, slips) <= slips:
            return True
        bare = want[2:] if want.startswith('ال') and len(want) > 4 else want
        if bare != want and _distance(typed, bare, slips) <= slips:
            return True
    return False


def _distance(a, b, limit):
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


# ------------------------------------------------------------------ choosing: never what this admin has already had

def _fresh(items, key, seen, count):
    """`count` items the admin has not had; when they run out, the ones he had longest ago. `seen`: {entry: order}."""
    items = list(items)
    _rng.shuffle(items)
    unique = {}
    for item in items:
        unique.setdefault(key(item), item)
    ranked = sorted(unique, key=lambda k: seen.get(k, -1))
    return [unique[k] for k in ranked[:count]]


def race_key(task):
    return 'q:' + str(task['qid']) if task.get('qid') else 's:' + str(race.signature(task))


def pick_race(lang, seen, count):
    roster = [dict(id='x', name='x', sim=False)]  # alone: the friend question (no right answer) never comes up
    seen_q = [k[2:] for k in sorted((k for k in seen if k.startswith('q:')), key=seen.get)]
    pool = []
    for _ in range(3):
        pool += [t for t in race.gen_round(roster, lang, None, _rng, (), seen_q) if t['type'] != 'vote']
    unique = {}
    for t in pool:
        unique.setdefault(race_key(t), t)
    ranked = sorted(unique.values(), key=lambda t: (race_key(t) in seen, _rng.random()))
    # variety first: one of each type, then a second of each
    out, used = [], {}
    for limit in (1, 2, 3):
        for t in ranked:
            if len(out) < count and t not in out and used.get(t['type'], 0) < limit:
                out.append(t)
                used[t['type']] = used.get(t['type'], 0) + 1
    _rng.shuffle(out)
    return out


def pick_tv(lang, seen, count):
    pairs = bank()[lang]['pairs']
    return [dict(first=p[0].upper(), last=p[1].upper(), example=pairs[p][0], key=p) for p in _fresh(pairs, str, seen, count)]


def pick_letter(lang, seen, count):
    c = bank()[lang]['challenges']
    fits = {}
    for letter in c['letters']:
        n = AR.norm(letter) if lang == 'ar' else letter.lower()
        cats = [x for x in c['list'] if letter not in x['skip'] and any(w[0] == n for w in bank()[lang]['cats'][x['id']])]
        if len(cats) >= count:
            fits[letter] = cats
    letter = _fresh(fits, lambda l: 'letter:' + l, seen, 1)[0]
    return letter, [dict(category=x['id'], label=x['label'], key=f'{letter}:{x["id"]}')
                    for x in _fresh(fits[letter], lambda x: f'{letter}:{x["id"]}', seen, count)]


def pick_emoji(clues, seen, count):
    """Mixed subjects: the categories take turns, so no single one fills the round."""
    groups = {}
    for c in _fresh([c for c in clues if c.get('emojis') and c.get('answer')], lambda c: emoji.normalize(c['answer']), seen, 10 ** 6):
        groups.setdefault(c['category'], []).append(c)
    fresh = lambda c: emoji.normalize(c['answer']) not in seen  # noqa: E731
    out, names = [], list(groups)
    _rng.shuffle(names)
    for want_fresh in (True, False):
        moved = True
        while moved and len(out) < count:
            moved = False
            for n in names:
                pool = [c for c in groups[n] if c not in out and (fresh(c) or not want_fresh)]
                if pool and len(out) < count:
                    out.append(pool[0])
                    moved = True
    _rng.shuffle(out)
    return [dict(category=c['category'], emojis=c['emojis'], answer=c['answer'], aliases=list(c.get('aliases') or []),
                 key=emoji.normalize(c['answer'])) for c in out]


# ------------------------------------------------------------------ players

def clean_name(value):
    name = ' '.join(str(value or '').split())[:NAME_MAX]
    if not name:
        raise GameError('Type your name first.', 'اكتب اسمك أول.')
    return name


def add_player(g, name):
    name = clean_name(name)
    if g['phase'] != 'lobby':
        raise GameError('The Cup has already started.', 'الكأس بدأ خلاص.')
    if len(g['players']) >= MAX_PLAYERS:
        raise GameError(f'This room is full ({MAX_PLAYERS} players).', f'الغرفة فل ({MAX_PLAYERS} لاعب).')
    if any(p['name'].casefold() == name.casefold() for p in g['players']):
        raise GameError('Someone here already has this name.', 'فيه أحد بالغرفة بنفس الاسم.')
    p = dict(id=uuid.uuid4().hex[:12], name=name, token=secrets.token_urlsafe(32), color=len(g['players']))
    g['players'].append(p)
    g['scores'][p['id']] = 0
    g['version'] += 1
    return p


def authenticate(g, pid, token):
    for p in g['players']:
        if p['id'] == pid and secrets.compare_digest(p['token'], token or ''):
            return p
    raise GameError('Your seat could not be found. Join again.', 'ما لقينا مكانك. ادخل من جديد.')


def new_cup(name, lang='ar', admin_key=''):
    if lang not in LANGS:
        raise GameError('Choose English or Arabic.', 'اختار إنجليزي أو عربي.')
    g = dict(v=VERSION, lang=lang, host=None, admin_key=str(admin_key)[:80], phase='lobby', until=None, players=[], scores={}, version=0,
             round=0, index=0, items=[[], [], [], [], []], letter=None, answers={}, tries=[], winner=None, won_at=None, asked_at=None,
             points={}, memory=None, rounds=[], tie=None, run=uuid.uuid4().hex[:12])
    host = add_player(g, name)
    g['host'] = host['id']
    return g, host


def _host_only(g, pid, acting=False):
    """`acting`: the admin's phone is gone, so anybody may move the room on."""
    if pid != g['host'] and not acting:
        raise GameError('Only the admin can do that.', 'بس المضيف يقدر يسوي هالشي.')


# ------------------------------------------------------------------ the tournament

def start(g, pid, now, seen, clues):
    """seen: {game: {entry: order}} for this admin. Returns {game: [entries]} to remember."""
    _host_only(g, pid)
    if g['phase'] != 'lobby':
        raise GameError('The Cup has already started.', 'الكأس بدأ خلاص.')
    if len(g['players']) < 2:
        raise GameError('The Cup needs at least 2 players.', 'الكأس يحتاج لاعبين على الأقل.')
    lang = g['lang']
    s = lambda k: seen.get(f'{k}:{lang}', {})  # noqa: E731
    letter, cats = pick_letter(lang, s('letter'), 15)
    used = [int(k) for k in s('memory') if k.isdigit()]
    g.update(items=[pick_race(lang, s('race'), dict(ROUNDS)['race']), [], pick_tv(lang, s('tv'), 15), cats, pick_emoji(clues, s('emoji'), 10)],
             letter=letter, scores={p['id']: 0 for p in g['players']}, rounds=[], tie=None, run=uuid.uuid4().hex[:12])
    m, _ = memory.new_game('x', lang, 9)
    ids = [p['id'] for p in g['players']]
    m.update(players=[dict(id=p['id'], name=p['name'], token='') for p in g['players']], host=g['host'], used=used,
             # player 1 grades player 2, player 2 grades player 3, the last one grades player 1
             graders={ids[(i + 1) % len(ids)]: ids[i] for i in range(len(ids))})
    g['memory'] = m
    _round(g, 0, now)
    return {f'race:{lang}': [race_key(t) for t in g['items'][0]], f'tv:{lang}': [x['key'] for x in g['items'][2]],
            f'letter:{lang}': ['letter:' + letter] + [x['key'] for x in cats], f'emoji:{lang}': [x['key'] for x in g['items'][4]]}


def again(g, pid):
    """Back to the lobby with the same people, so friends can join before the next Cup."""
    _host_only(g, pid)
    if g['phase'] != 'final':
        raise GameError('Finish this Cup first.', 'خلصوا هالكأس أول.')
    g.update(phase='lobby', until=None, scores={p['id']: 0 for p in g['players']}, points={}, rounds=[], tie=None, round=0, index=0)
    g['version'] += 1


def remove(g, pid, target):
    _host_only(g, pid)
    if g['phase'] != 'lobby' or target == g['host']:
        raise GameError('Players can be removed before the Cup starts.', 'تقدر تطلع اللاعب قبل ما يبدأ الكأس بس.')
    g['players'] = [p for p in g['players'] if p['id'] != target]
    g['scores'].pop(target, None)
    g['version'] += 1


def _set(g, phase, now, seconds):
    g['phase'] = phase
    g['until'] = None if seconds is None else now + seconds
    g['version'] += 1


def _round(g, i, now):
    g.update(round=i, index=0, answers={}, tries=[], winner=None, won_at=None, points={})
    _set(g, 'intro', now, INTRO)


def _ask(g, index, now):
    g.update(index=index, answers={}, tries=[], winner=None, won_at=None, points={}, asked_at=now)
    _set(g, 'ask', now, ASK)


def _start_race(g, now):
    g.update(race={p['id']: dict(done=0, misses=0, epoch=0) for p in g['players']}, asked_at=now)
    _set(g, 'race', now, RACE_LIMIT)


def race_answer(g, pid, run, index, epoch, value, now):
    """One answer in the race. Everybody runs alone; the answer the server handles first at the line wins."""
    me = (g.get('race') or {}).get(pid)
    if g['phase'] != 'race' or g['run'] != run or not me:
        return dict(ok=False, right=False, reason='late', changed=False)
    if index != me['done'] or epoch != me['epoch']:
        return dict(ok=False, right=False, reason='order', changed=False, mine=dict(me))
    item = g['items'][0][index]
    right, word = race.correct(item, value, [])
    if item['type'] == 'word' and not right and isinstance(value, str):  # the Cup's own lists know more words
        text = value.strip()[:60]
        right = (check_pair(g['lang'], item['first'], item['last'], text) if item['variant'] == 'pair'
                 else check_category(g['lang'], item['variant'], item['letter'], text))
        word = text if right else None
    if item['type'] == 'word' and not right:
        return dict(ok=True, right=False, reason='try_again', changed=False, mine=dict(me))
    me['done'] += 1
    if not right:
        me['misses'] += 1
        if me['misses'] >= LIVES:
            me.update(done=0, misses=0, epoch=me['epoch'] + 1)
    if me['done'] >= len(g['items'][0]):
        g.update(index=len(g['items'][0]) - 1, winner=dict(id=pid, text='', accepted=False), won_at=now)
        _score(g, pid, RACE_POINTS)
        _set(g, 'reveal', now, REVEAL)
        return dict(ok=True, right=bool(right), word=word, changed=True, mine=dict(me))
    g['version'] += 1
    return dict(ok=True, right=bool(right), word=word, changed=True, quiet=True, mine=dict(me))


def race_places(g):
    return {pid: r['done'] for pid, r in (g.get('race') or {}).items()}


def _item(g):
    return g['items'][g['round']][g['index']]


def _score(g, pid, n=1):
    g['scores'][pid] = g['scores'].get(pid, 0) + n
    g['points'][pid] = g['points'].get(pid, 0) + n


def _reveal(g, now):
    pending = g['winner'] is None and bool(g['tries'])
    _set(g, 'reveal', now, APPEAL if pending else REVEAL)


def leaders(g):
    top = max(g['scores'].values(), default=0)
    return [pid for pid, s in g['scores'].items() if s == top]


def _after_round(g, now):
    earlier = {p['id']: sum(r['points'].get(p['id'], 0) for r in g['rounds']) for p in g['players']}
    g['rounds'].append(dict(kind=KINDS[g['round']], points={pid: s - earlier.get(pid, 0) for pid, s in g['scores'].items()}))
    _set(g, 'standings', now, STANDINGS)


def _finish(g, now):
    tied = leaders(g)
    if g['tie'] is None and len(tied) > 1:
        g['tie'] = dict(players=tied, winner=None)
        g['points'] = {}
        _set(g, 'tie', now, INTRO)
        return
    g['champion'] = (g['tie'] or {}).get('winner') or (tied[0] if len(tied) == 1 else None)
    _set(g, 'final', now, None)


def settle(g, now, more_clues=None):
    """Move the room on if its time is up. One step per call. Returns True when something changed."""
    phase = g['phase']
    if phase == 'draw':
        m = g['memory']
        changed = memory.settle(m, now)
        if m['phase'] == 'result' and g['until'] and now >= g['until']:
            memory.next_turn(m, m['host'], now)
            g['until'] = None
            changed = True
            if m['status'] == 'ended':
                _after_round(g, now)
        if changed:
            g['version'] += 1
        return changed
    if g['until'] is None or now < g['until'] + (GRACE if phase == 'ask' else 0):
        return False
    if phase == 'intro':
        if KINDS[g['round']] == 'memory':
            m = g['memory']
            m.update(scores={}, tb={}, tiebreak=False)
            memory._begin(m, [p['id'] for p in m['players']], now)
            _set(g, 'draw', now, None)
        elif KINDS[g['round']] == 'race':
            _start_race(g, now)
        else:
            _ask(g, 0, now)
    elif phase == 'race':
        g['index'] = len(g['items'][0]) - 1
        _set(g, 'reveal', now, REVEAL)
    elif phase == 'ask':
        _reveal(g, now)
    elif phase == 'reveal':
        if g['tie']:
            if g['tie']['winner']:
                _finish(g, now)
            else:
                _tie_ask(g, now)
        elif g['index'] + 1 < len(g['items'][g['round']]):
            _ask(g, g['index'] + 1, now)
        else:
            _after_round(g, now)
    elif phase == 'standings':
        if g['round'] + 1 < len(ROUNDS):
            _round(g, g['round'] + 1, now)
        else:
            _finish(g, now)
    elif phase == 'tie':
        _tie_ask(g, now)
    else:
        return False
    return True


def _tie_ask(g, now):
    """Sudden death: one riddle after another, only for the tied players, until somebody gets one."""
    t = g['tie']
    spare = t.setdefault('clues', [])
    if not spare:
        used = {c['key'] for c in g['items'][4]}
        spare += pick_emoji([c for c in emoji.SEEDS[g['lang']] if emoji.normalize(c['answer']) not in used], {}, 20)
    g['items'][4].append(spare.pop(0))
    g['round'] = 4
    _ask(g, len(g['items'][4]) - 1, now)


def skip(g, pid, now, acting=False):
    """The admin moves on from an introduction, the standings, a reveal, or a drawer who is not here."""
    _host_only(g, pid, acting)
    if g['phase'] == 'draw':
        m = g['memory']
        if m['phase'] == 'ready' or m['phase'] == 'result':
            memory.next_turn(m, m['host'], now)
            g['until'] = None
            if m['status'] == 'ended':
                _after_round(g, now)
            g['version'] += 1
            return True
        return False
    if g['phase'] in ('intro', 'standings', 'reveal', 'tie'):
        g['until'] = now
        return settle(g, now)
    return False


# ------------------------------------------------------------------ playing

def answer(g, pid, run, round_i, index, value, now, at=None):
    """One answer. The server's order decides who was first. Returns dict(ok, right, reason).
    `at`: when it reached the server, before waiting its turn behind other answers."""
    if g['phase'] != 'ask' or g['run'] != run or g['round'] != round_i or g['index'] != index:
        return dict(ok=False, right=False, reason='late', changed=False)
    if (now if at is None else at) > g['until'] + GRACE:
        return dict(ok=False, right=False, reason='late', changed=False)
    kind, item = KINDS[round_i], _item(g)
    if g['tie'] and pid not in g['tie']['players']:
        return dict(ok=False, right=False, reason='watching', changed=False)
    text = ' '.join(str(value or '').split())[:60]
    if not text:
        return dict(ok=False, right=False, reason='empty', changed=False)
    right = (check_pair(g['lang'], item['first'], item['last'], text) if kind == 'tv'
             else check_category(g['lang'], item['category'], g['letter'], text) if kind == 'letter'
             else check_emoji(item, text))
    if right:
        _win(g, pid, text, now)
        return dict(ok=True, right=True, changed=True)
    if len(g['tries']) < MAX_TRIES and not any(t['by'] == pid and t['text'] == text for t in g['tries']):
        g['tries'].append(dict(id=uuid.uuid4().hex[:8], by=pid, text=text, at=now))
        return dict(ok=True, right=False, reason='try_again', changed=True, quiet=True)
    return dict(ok=True, right=False, reason='try_again', changed=False)


def _win(g, pid, text, now, accepted=False):
    g.update(winner=dict(id=pid, text=text, accepted=accepted), won_at=now)
    if g['tie']:
        g['tie']['winner'] = pid
    else:
        _score(g, pid)
    _reveal(g, now)


def judge_accepts(g, pid, try_id, acting=False):
    """Who may accept a missed answer: the admin; for the admin's own answer, anybody else."""
    t = next((t for t in g['tries'] if t['id'] == try_id), None)
    return t if t and pid != t['by'] and (pid == g['host'] or acting or t['by'] == g['host']) else None


def accept(g, pid, try_id, now, acting=False):
    if g['phase'] != 'reveal' or KINDS[g['round']] == 'race' or g['winner']:
        raise GameError('Too late to accept it.', 'فات الوقت.')
    t = judge_accepts(g, pid, try_id, acting)
    if not t:
        raise GameError('Only the admin can accept an answer.', 'بس المضيف يقدر يقبل الجواب.')
    _win(g, t['by'], t['text'], now, accepted=True)


# round 2, straight through the memory engine; the grader is always another player

def draw(g, pid, action, now, **kw):
    if g['phase'] != 'draw':
        raise GameError('It is not time to draw.', 'مو وقت الرسم.')
    m = g['memory']
    try:
        if action == 'ready':
            memory.ready(m, pid, now)
        elif action == 'send':
            if not memory.submit(m, pid, kw.get('drawings'), now):
                return False
        elif action == 'done':
            memory.finish_drawing(m, pid, now)
        elif action == 'mark':
            memory.mark(m, pid, kw.get('index'), kw.get('value'))
        elif action == 'takeover':
            # the grader left: the admin grades, or if it is the admin's own turn, the asking player does
            who = memory.drawer(m)
            if pid == who or not (pid == g['host'] or who == g['host'] or kw.get('acting')):
                raise GameError('Only the admin can take over the grading.', 'بس المضيف يقدر يصحح مكانه.')
            m['graders'][who] = pid
            m['version'] += 1
        elif action == 'lock':
            who = memory.drawer(m)
            memory.lock(m, pid)
            g['points'] = {}
            _score(g, who, m['scores'][who])
            g['until'] = now + RESULT
        else:
            raise GameError('Unknown action.')
    except memory.GameError as e:
        raise GameError(str(e), e.ar)
    g['version'] += 1
    return True


# ------------------------------------------------------------------ what every phone sees

def view(g, pid, now, online=None, acting=False):
    kind = KINDS[g['round']]
    score = {p['id']: g['scores'].get(p['id'], 0) for p in g['players']}
    order = sorted(g['players'], key=lambda p: (-score[p['id']], p['color']))
    v = dict(v=VERSION, me=pid, acting=pid == g['host'] or acting, host=g['host'], lang=g['lang'], phase=g['phase'], until=g['until'], now=now, version=g['version'], run=g['run'],
             round=g['round'], kind=kind, index=g['index'], total=dict(ROUNDS)[kind], rounds_total=len(ROUNDS),
             players=[dict(id=p['id'], name=p['name'], color=p['color'], score=score[p['id']],
                           here=online is None or p['id'] in online or p['id'] == pid) for p in order],
             points=g['points'], rounds=g['rounds'], letter=g['letter'] if kind == 'letter' else None,
             tie=dict(players=g['tie']['players'], winner=g['tie']['winner']) if g['tie'] else None, champion=g.get('champion') if g['phase'] == 'final' else None)
    if kind == 'race' and g['phase'] in ('intro', 'race', 'reveal'):
        v['tasks'] = g['items'][0]  # so every phone has the pictures before the question comes
    if kind == 'race' and g['phase'] in ('race', 'reveal'):
        v.update(places=race_places(g), mine=g['race'].get(pid), winner=g['winner'], lives=LIVES)
    elif g['phase'] in ('ask', 'reveal'):
        item, shown = _item(g), g['phase'] == 'reveal'
        v['asked_at'] = g['asked_at']
        v['item'] = {k: item[k] for k in ('first', 'last', 'label', 'category', 'emojis') if k in item}
        if shown:
            v['item']['answer'] = item.get('answer') or item.get('example')
            v['winner'] = g['winner']
            v['tries'] = [dict(id=t['id'], by=t['by'], text=t['text'], can=not g['winner'] and judge_accepts(g, pid, t['id'], acting) is not None)
                          for t in g['tries'][-8:]]
    if g['phase'] == 'draw':
        m = memory.view(g['memory'], pid, now)
        v['memory'] = {k: m[k] for k in ('phase', 'drawer', 'judge', 'turn', 'order', 'length', 'cols', 'rows', 'step', 'draw_at', 'drawings', 'marks', 'words', 'scores', 'run', 'grace') if k in m}
        v['total'] = 9
    return v
