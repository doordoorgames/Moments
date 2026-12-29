"""I Draw, You Guess (أنا أرسم وأنت تخمن): the second game inside TikTok Memory's rooms.

Same rooms, codes, words, lengths and levels as tiktok_memory.py; only the turn is different.
At least three players. One player draws a full set of words, one word at a time:

  ready     the drawer taps Ready
  drawing   the drawer alone sees the word and draws it for step_of(g) seconds
  guessing  everyone sees the picture and has GUESS seconds
  judging   time is up; the drawer decides on anything still open (JUDGE seconds at most)
  reveal    the word, and who got it; then the next word starts on its own
  result    the whole set, once every word is done

The host picks how people guess:
  written  guesses are typed. Near-miss spelling is flagged as a match, and the drawer has the final word.
  verbal   guesses are shouted. The drawer taps whoever said it first.

Only the first correct guess scores a point, and the drawer scores one with it.
Time moves in settle(), worked out from saved timestamps, so every phone sees the same thing.
"""
import re
import unicodedata

import tiktok_memory as base
from tiktok_memory import GameError, lang_of, step_of
from tiktok_memory_words import WORDS

MODE = 'guess'
STYLES = ('verbal', 'written')
MIN_PLAYERS = 3
GUESS = 7.0      # seconds to guess after each picture
LEAD = 0.4       # the picture takes a moment to reach every phone
LAG = 0.6        # a guess sent on the last tick still counts
JUDGE = 8.0      # after time is up, how long the drawer has to decide
REVEAL = 3.0     # the word and who got it, before the next word
GRACE = 5.0      # how long to wait for a drawing that never arrives
MAX_TRIES = 8    # guesses per player per word
TEXT_MAX = 40


def new_game(name, lang='en', length=base.DEFAULT_LENGTH, guess='written'):
    if guess not in STYLES:
        raise GameError('Choose out loud or written.', 'اختاروا بالصوت أو بالكتابة.')
    g, host = base.new_game(name, lang, length)
    g.update(mode=MODE, guess=guess, **_blank())
    return g, host


def _blank():
    return dict(index=0, got=[], answers=[], seq=0, guess_at=None, judge_at=None, reveal_at=None, missed=0)


# ------------------------------------------------------------------ spelling

_AR = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا', 'ى': 'ي', 'ئ': 'ي', 'ؤ': 'و', 'ة': 'ه', 'ء': None, 'ـ': None,
                     'چ': 'ج', 'گ': 'ك', 'پ': 'ب', 'ڤ': 'ف', 'ژ': 'ز'})


def normal(text):
    """Case, accents, hamzas, spaces and punctuation never count as mistakes."""
    s = unicodedata.normalize('NFKC', str(text or '')).casefold().translate(_AR)
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if not unicodedata.combining(c))
    words = re.findall(r'\w+', s.replace('_', ' '))
    if len(words) > 1 and words[0] in ('a', 'an', 'the'):
        words = words[1:]
    words = [w[2:] if w.startswith('ال') and len(w) > 4 else w for w in words]
    return ''.join(words)


def distance(a, b):
    """Edits between two words; two swapped neighbours count as one mistake."""
    prev2, prev = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            best = min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, prev2[j - 2] + 1)
            row.append(best)
        prev2, prev = prev, row
    return prev[-1]


def allowed(word):
    """Wrong letters forgiven: one in Arabic, two in English. Tiny words get less, or 'cat' would pass for 'bat'."""
    n = len(word)
    if re.search(r'[\u0600-\u06ff]', word):
        return 1 if n >= 4 else 0
    return 2 if n >= 6 else 1 if n >= 4 else 0


def matches(text, word):
    guess = normal(text)
    if not guess:
        return False
    pair = next((w for w in WORDS if word in w), (word,))  # the word in either language is right
    return any(distance(guess, normal(w)) <= allowed(normal(w)) for w in pair)


# ------------------------------------------------------------------ turns

drawer = base.drawer


def _begin(g, now, length, level):
    if len(g['players']) < MIN_PLAYERS:
        raise GameError(f'You need at least {MIN_PLAYERS} players.', 'لازم ٣ لاعبين على الأقل.')
    base._settings(g, length, level)
    g.update(scores={p['id']: 0 for p in g['players']}, tb={}, tiebreak=False, tb_round=0)
    base._begin(g, [p['id'] for p in g['players']], now)
    g.update(_blank())


def start(g, now, length=None, level=None):
    if g['status'] != 'lobby':
        raise GameError('The game has already started.', 'اللعبة بدت خلاص.')
    _begin(g, now, length, level)


def replay(g, now, length=None, level=None):
    if g['status'] != 'ended':
        raise GameError('Finish this game first.', 'خلصوا اللعبة أول.')
    _begin(g, now, length, level)


def ready(g, pid, now):
    base.ready(g, pid, now)  # fresh words, blank drawings and marks, countdown
    g.update(_blank())
    g['got'] = [None] * g['length']


def _show(g, at):
    g.update(phase='guessing', guess_at=at + LEAD, answers=[])


def _open(g):
    return [a for a in g['answers'] if a['ok'] is None]


def _resolve(g, winner, at):
    """The word is over: first correct guesser and the drawer score together, or nobody does."""
    i, d = g['index'], drawer(g)
    g['marks'][i] = winner is not None
    g['got'][i] = winner
    if winner is not None:
        for pid in (winner, d):
            g['scores'][pid] = g['scores'].get(pid, 0) + 1
    g.update(phase='reveal', reveal_at=at)


def guess_end(g):
    return g['guess_at'] + GUESS


def next_at(g):
    return g['reveal_at'] + REVEAL


def settle(g, now):
    """Move the turn on as far as the clock allows."""
    moved = False
    while g['status'] == 'playing':
        phase = g['phase']
        if phase == 'drawing' and now >= g['draw_at'] + step_of(g) + GRACE:
            g['drawings'][g['index']] = []  # the drawing never arrived
            g['missed'] += 1
            _show(g, g['draw_at'] + step_of(g) + GRACE)
        elif phase == 'guessing' and now >= guess_end(g) + LAG:
            end = guess_end(g) + LAG
            if g['guess'] == 'verbal' or _open(g):
                g.update(phase='judging', judge_at=end)
            else:
                _resolve(g, None, end)
        elif phase == 'judging' and now >= g['judge_at'] + JUDGE:
            first = next((a for a in _open(g) if a['match']), None)
            _resolve(g, first['pid'] if first else None, g['judge_at'] + JUDGE)
        elif phase == 'reveal' and now >= next_at(g):
            if g['index'] + 1 >= g['length']:
                g['phase'] = 'result'
            else:
                g.update(phase='drawing', draw_at=next_at(g), index=g['index'] + 1, answers=[])
        else:
            break
        moved = True
    if moved:
        g['version'] += 1
    return moved


def submit(g, pid, drawings, now):
    """The drawer's phone sends the picture the moment its time runs out."""
    if g['status'] != 'playing' or g['phase'] not in ('drawing', 'guessing'):
        return False
    if pid != drawer(g):
        raise GameError('Only the drawer can send drawings.', 'بس الرسام يقدر يرسل رسمات.')
    i = g['index']
    raw = drawings.get(str(i)) if isinstance(drawings, dict) else None
    if raw is None:
        return False
    if g['phase'] == 'drawing':
        if now < g['draw_at'] + step_of(g) - 1:  # a second of slack for clocks that disagree
            return False
    elif not g['missed'] or g['answers']:
        return False  # only a late picture may replace a blank one
    g['drawings'][i] = base.clean_strokes(raw)
    g['missed'] = 0
    _show(g, now)
    g['version'] += 1
    return True


def guess(g, pid, index, text, now):
    if g['status'] != 'playing' or g['guess'] != 'written':
        raise GameError('Nothing to guess right now.', 'ما في شي ينحزر الحين.')
    if pid == drawer(g):
        raise GameError('You are the one drawing.', 'إنت اللي ترسم.')
    if g['phase'] != 'guessing' or index != g['index']:
        raise GameError('Too late for that one.', 'فاتك الوقت.')
    text = ' '.join(str(text or '').split())[:TEXT_MAX]
    key = normal(text)
    if not key:
        raise GameError('Type a guess first.', 'اكتب جوابك أول.')
    mine = [a for a in g['answers'] if a['pid'] == pid]
    if any(normal(a['text']) == key for a in mine):
        return False
    if len(mine) >= MAX_TRIES:
        raise GameError('No more guesses for this one.', 'خلصت محاولاتك لهالرسمة.')
    g['seq'] += 1
    g['answers'].append(dict(id=g['seq'], pid=pid, text=text, match=matches(text, g['words'][index]), ok=None))
    g['version'] += 1
    return True


def _deciding(g, pid, index):
    if pid != drawer(g):
        raise GameError('Only the drawer decides.', 'بس الرسام يقرر.')
    if g['status'] != 'playing' or g['phase'] not in ('guessing', 'judging') or index != g['index']:
        raise GameError('That word is already over.', 'هالكلمة خلصت.')


def verdict(g, pid, index, answer, yes, now):
    """Written: the drawer says yes or no to one typed guess."""
    _deciding(g, pid, index)
    a = next((a for a in g['answers'] if a['id'] == answer), None)
    if a is None:
        raise GameError('That guess is gone.', 'هالجواب راح.')
    a['ok'] = bool(yes)
    if yes:
        _resolve(g, a['pid'], now)
    elif g['phase'] == 'judging' and not _open(g):
        _resolve(g, None, now)
    g['version'] += 1


def award(g, pid, index, winner, now):
    """Verbal: the drawer taps who said it first. Nobody (None) closes the word in either style."""
    _deciding(g, pid, index)
    if winner is None:
        if g['phase'] != 'judging':
            raise GameError('They still have time.', 'بعد عندهم وقت.')
    elif g['guess'] != 'verbal':
        raise GameError('Say yes or no to a guess.', 'اختار صح أو غلط على الجواب.')
    elif winner == pid or not any(p['id'] == winner for p in g['players']):
        raise GameError('Pick one of the players guessing.', 'اختار واحد من اللي يخمنون.')
    _resolve(g, winner, now)
    g['version'] += 1


def can_skip(g):
    """The host may move past a drawer who is not there."""
    return g['status'] == 'playing' and (g['phase'] == 'ready' or g['missed'] >= 2)


def next_turn(g, pid, now):
    if pid != g['host']:
        raise GameError('Only the host can do that.', 'بس المضيف يقدر يسوي هالشي.')
    if g['status'] != 'playing' or not (g['phase'] == 'result' or can_skip(g)):
        raise GameError('Finish this turn first.', 'خلصوا هالدور أول.')
    g['turn'] += 1
    g.update(_blank())
    g.update(words=[], drawings=[], marks=[], draw_at=None)
    if g['turn'] >= len(g['order']):
        g.update(status='ended', phase=None)
    else:
        g['phase'] = 'ready'
    g['version'] += 1


# ------------------------------------------------------------------ what every phone sees

def standings(g):
    """Everyone by points. Players level at the top share the win."""
    rows = [dict(id=p['id'], name=p['name'], score=g['scores'].get(p['id'], 0), tb=None) for p in g['players']]
    rows.sort(key=lambda r: (-r['score'], r['name'].casefold()))
    leaders = [r['id'] for r in rows if r['score'] == rows[0]['score']]
    return rows, leaders


def view(g, pid, now):
    settle(g, now)
    cols, rows = base.LENGTHS[g['length']]
    d = drawer(g)
    v = dict(mode=MODE, guess=g['guess'], min_players=MIN_PLAYERS, status=g['status'], phase=g['phase'], lang=lang_of(g), host=g['host'],
             me=pid, run=g['run'], version=g['version'], now=now, length=g['length'], cols=cols, rows=rows, step=step_of(g),
             level=g.get('level', base.DEFAULT_LEVEL), guess_time=GUESS, judge_time=JUDGE,
             players=[dict(id=p['id'], name=p['name']) for p in g['players']],
             order=list(g['order']), turn=g['turn'], drawer=d, judge=d, scores=dict(g['scores']), can_skip=can_skip(g))
    if g['status'] == 'ended':
        ranked, leaders = standings(g)
        v.update(standings=ranked, leaders=leaders)
        return v
    if g['status'] != 'playing' or g['phase'] == 'ready':
        return v
    i, phase = g['index'], g['phase']
    over = phase in ('reveal', 'result')
    v.update(index=i, draw_at=g['draw_at'], drawings=g['drawings'], marks=g['marks'], got=g['got'],
             words=[w if k < i or (k == i and (over or pid == d)) else None for k, w in enumerate(g['words'])])
    if phase in ('guessing', 'judging'):
        v['guess_end'] = guess_end(g)
        v['judge_end'] = g['judge_at'] + JUDGE if phase == 'judging' else None
        # Guesses are private until the word is over: only the drawer reads everyone's.
        v['answers'] = [dict(a) if pid == d else dict(id=a['id'], pid=a['pid'], text=a['text'], ok=a['ok'])
                        for a in g['answers'] if pid in (d, a['pid'])]
    if phase == 'reveal':
        v['next_at'] = next_at(g)
        if pid == d and i + 1 < g['length']:
            v['next_word'] = g['words'][i + 1]  # so the drawer never loses drawing time to the network
    return v
