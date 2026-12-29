import pytest

import draw_guess as D
import tiktok_memory as T
from test_tiktok_memory import api, bearer  # noqa: F401  (the fake Supabase client)

INK = [[10, 10, 50, 50]]


def room(guess='written', lang='en', names=('Khaled', 'Yousef', 'Sara'), length=9):
    g, host = D.new_game(names[0], lang, length, guess)
    return g, [host] + [T.add_player(g, n) for n in names[1:]]


def started(guess='written', level='medium', **kw):
    g, ps = room(guess, **kw)
    D.start(g, 0, None, level)
    D.ready(g, D.drawer(g), 0)
    return g, [p['id'] for p in ps]


def show(g):
    """The current picture is drawn and sent; returns when guessing started."""
    now = g['draw_at'] + D.step_of(g)
    assert D.submit(g, D.drawer(g), {str(g['index']): INK}, now)
    assert g['phase'] == 'guessing'
    return now + 1


def test_needs_three_players():
    g, _ = room(names=('Khaled', 'Yousef'))
    with pytest.raises(T.GameError) as e:
        D.start(g, 0, 9, 'medium')
    assert '٣' in e.value.text('ar') and g['status'] == 'lobby'
    T.add_player(g, 'Sara')
    D.start(g, 0, 15, 'medium')
    assert g['phase'] == 'ready' and g['length'] == 15 and set(g['scores'].values()) == {0}
    with pytest.raises(T.GameError):
        D.new_game('Khaled', 'en', 9, 'telepathy')


@pytest.mark.parametrize('text,word,ok', [
    ('lighthouse', 'lighthouse', True), ('Lighthose', 'lighthouse', True), ('lihgthuse', 'lighthouse', True),
    ('litehose', 'lighthouse', False), ('the light house', 'lighthouse', True), ('icecream', 'ice cream', True),
    ('bat', 'cat', False), ('cat', 'cat', True), ('yoyo', 'yo-yo', True), ('', 'cat', False), ('!!', 'cat', False),
    ('عنكبوت', 'عنكبوت', True), ('عنكبوط', 'عنكبوت', True), ('عنكوط', 'عنكبوت', False), ('العنكبوت', 'عنكبوت', True),
    ('ارنب', 'أرنب', True), ('سمكه', 'سمكة', True), ('زرافه', 'زرافة', True), ('فول', 'فيل', False),
    ('منارة', 'lighthouse', True), ('spider', 'عنكبوت', True),
])
def test_forgiving_spelling(text, word, ok):
    assert D.matches(text, word) is ok


def test_first_correct_guess_and_the_drawer_score():
    g, (k, y, s) = started()
    word = g['words'][0]
    assert D.view(g, k, 4)['words'][0] == word and D.view(g, y, 4)['words'][0] is None  # only the drawer sees it
    now = show(g)
    D.guess(g, s, 0, 'zzzzzzzzzz', now)
    D.guess(g, y, 0, word, now)
    assert not D.guess(g, y, 0, word.upper(), now)  # the same guess twice is one guess
    with pytest.raises(T.GameError):
        D.guess(g, k, 0, word, now)  # the drawer cannot guess
    seen = D.view(g, k, now)['answers']
    assert [a['match'] for a in seen] == [False, True]
    mine = D.view(g, s, now)['answers']
    assert len(mine) == 1 and mine[0]['pid'] == s and 'match' not in mine[0]  # guesses stay private
    with pytest.raises(T.GameError):
        D.verdict(g, y, 0, seen[1]['id'], True, now)
    D.verdict(g, k, 0, seen[0]['id'], False, now)
    assert g['phase'] == 'guessing'
    D.verdict(g, k, 0, seen[1]['id'], True, now)
    assert g['phase'] == 'reveal' and g['scores'] == {k: 1, y: 1, s: 0} and g['got'][0] == y
    v = D.view(g, s, now + 1)
    assert v['words'][0] == word and 'next_word' not in v and D.view(g, k, now + 1)['next_word'] == g['words'][1]
    with pytest.raises(T.GameError):
        D.verdict(g, k, 0, seen[0]['id'], True, now + 1)  # one point per word, no changing it later
    v = D.view(g, y, now + D.REVEAL + .1)
    assert v['phase'] == 'drawing' and v['index'] == 1 and v['words'][1] is None


def test_the_drawer_may_accept_a_guess_the_spelling_check_missed():
    g, (k, y, s) = started()
    now = show(g)
    D.guess(g, s, 0, 'qqqqqqqqqqqq', now)
    D.verdict(g, k, 0, 1, True, now)
    assert g['scores'][s] == 1 and g['scores'][k] == 1


def test_seven_seconds_then_it_moves_on():
    g, (k, y, s) = started()
    now = show(g)
    end = D.guess_end(g)
    assert end == g['draw_at'] + 5 + D.LEAD + 7
    D.guess(g, y, 0, 'qqqqqqqqqqqq', end + .5)  # sent on the last tick
    with pytest.raises(T.GameError):
        D.settle(g, end + 1) and D.guess(g, s, 0, 'late', end + 1)
    assert g['phase'] == 'judging'
    D.verdict(g, k, 0, 1, False, end + 2)  # nothing left to decide: straight to the word
    assert g['phase'] == 'reveal' and g['got'][0] is None and g['scores'][k] == 0
    D.settle(g, end + 2 + D.REVEAL)
    assert g['index'] == 1
    show(g)
    D.settle(g, D.guess_end(g) + D.LAG)
    assert g['phase'] == 'reveal'  # nobody guessed, so there is nothing to decide


def test_a_match_counts_if_the_drawer_never_answers():
    g, (k, y, s) = started()
    now = show(g)
    D.guess(g, s, 0, 'qqqqqqqqqqqq', now)
    D.guess(g, y, 0, g['words'][0], now)
    D.settle(g, D.guess_end(g) + D.LAG + D.JUDGE)
    assert g['got'][0] == y and g['scores'] == {k: 1, y: 1, s: 0}


def test_verbal_the_drawer_taps_who_said_it():
    g, (k, y, s) = started('verbal')
    now = show(g)
    with pytest.raises(T.GameError):
        D.guess(g, y, 0, 'cat', now)
    with pytest.raises(T.GameError):
        D.award(g, k, 0, None, now)  # they still have time
    with pytest.raises(T.GameError):
        D.award(g, k, 0, k, now)
    D.award(g, k, 0, s, now)
    assert g['got'][0] == s and g['scores'] == {k: 1, y: 0, s: 1}
    D.settle(g, now + D.REVEAL)
    show(g)
    D.settle(g, D.guess_end(g) + D.LAG)
    assert g['phase'] == 'judging'  # someone may have shouted it on the last second
    D.award(g, k, 1, None, D.guess_end(g) + 2)
    assert g['phase'] == 'reveal' and g['marks'][:2] == [True, False]


def test_lost_drawings_and_a_drawer_who_left():
    g, (k, y, s) = started()
    late = g['draw_at'] + 5 + D.GRACE
    D.settle(g, late)
    assert g['phase'] == 'guessing' and g['drawings'][0] == [] and not D.can_skip(g)
    assert D.submit(g, k, {'0': INK}, late + 1) and g['drawings'][0] == INK  # a late picture still shows, with full time
    assert D.guess_end(g) == late + 1 + D.LEAD + 7
    assert not D.submit(g, k, {'0': INK}, late + 2)
    D.settle(g, late + 200)  # nobody touches anything: the whole set runs out on its own
    assert g['phase'] == 'result' or D.can_skip(g)
    with pytest.raises(T.GameError):
        D.next_turn(g, y, late + 200)
    D.next_turn(g, k, late + 200)
    assert g['phase'] == 'ready' and D.drawer(g) == y


def test_time_moves_the_same_however_often_phones_ask():
    import copy
    g, (k, y, s) = started()
    D.guess(g, y, 0, g['words'][0], show(g))
    a, b = copy.deepcopy(g), copy.deepcopy(g)
    t = g['draw_at']
    for i in range(400):
        D.settle(a, t + i * .37)
    D.settle(b, t + 399 * .37)
    a.pop('version'), b.pop('version')
    assert a == b


def test_everyone_draws_once_and_ties_share_the_win():
    g, (k, y, s) = room('verbal')[0], None or (None,) * 3
    ids = [p['id'] for p in g['players']]
    k, y, s = ids
    D.start(g, 0, 9, 'hard')
    now, seen = 0, set()
    for turn in range(3):
        d = D.drawer(g)
        assert d == ids[turn]
        D.ready(g, d, now)
        assert not seen & set(g['words'])
        seen |= set(g['words'])
        for i in range(9):
            now = show(g)
            D.award(g, d, i, ids[(turn + 1) % 3], now)
            now += D.REVEAL
            D.settle(g, now)
        assert g['phase'] == 'result' and g['marks'] == [True] * 9
        D.next_turn(g, k, now)
    assert g['status'] == 'ended'
    v = D.view(g, y, now)
    assert [r['score'] for r in v['standings']] == [18] * 3 and set(v['leaders']) == set(ids)
    D.replay(g, now, 12, 'easy')
    assert g['length'] == 12 and set(g['scores'].values()) == {0} and g['guess'] == 'verbal'


def test_late_joiner_guesses_now_and_draws_last():
    g, (k, y, s) = started()
    now = show(g)
    noor = T.add_player(g, 'Noor')['id']
    D.guess(g, noor, 0, g['words'][0], now)
    D.verdict(g, k, 0, 1, True, now)
    assert g['scores'][noor] == 1 and g['order'][-1] == noor


def test_api_i_draw_you_guess(api):  # noqa: F811
    client, clock, _ = api
    base = '/api/tiktok-memory/rooms'
    post = lambda path, body, who: client.post(f"{base}/{code}{path}", json=body, headers=bearer(who))
    khaled = client.post(base, json={'name': 'خالد', 'lang': 'ar', 'length': 9, 'mode': 'guess', 'guess': 'written'}).json()
    code = khaled['code']
    assert khaled['state']['mode'] == 'guess' and khaled['state']['guess'] == 'written'
    yousef = client.post(f'{base}/{code}/join', json={'name': 'يوسف'}).json()
    r = post('/action', {'action': 'start', 'length': 9, 'level': 'medium'}, khaled)
    assert r.status_code == 400 and '٣' in r.json()['detail']
    sara = client.post(f'{base}/{code}/join', json={'name': 'سارة'}).json()
    assert post('/action', {'action': 'start', 'length': 9, 'level': 'medium'}, khaled).status_code == 200
    s = post('/action', {'action': 'ready'}, khaled).json()['state']
    word = s['words'][0]
    assert any('\u0600' <= c <= '\u06ff' for c in word) and s['words'][1] is None
    clock['t'] = s['draw_at'] + s['step']
    s = post('/draw', {'drawings': {'0': INK}}, khaled).json()['state']
    assert s['phase'] == 'guessing' and s['drawings'][0] == INK
    s = post('/guess', {'index': 0, 'text': word}, yousef).json()['state']
    assert s['words'][0] is None and s['answers'][0]['text'] == word
    assert client.get(f'{base}/{code}', headers=bearer(sara)).json()['answers'] == []
    a = client.get(f'{base}/{code}', headers=bearer(khaled)).json()['answers'][0]
    assert a['match'] and a['pid'] == yousef['player_id']
    s = post('/verdict', {'index': 0, 'answer': a['id'], 'yes': True}, khaled).json()['state']
    assert s['phase'] == 'reveal' and s['scores'][yousef['player_id']] == s['scores'][khaled['player_id']] == 1
    assert post('/mark', {'index': 0, 'value': True}, khaled).status_code == 400
    assert post('/action', {'action': 'lock'}, khaled).status_code == 400


def test_api_tiktok_memory_rooms_are_unchanged(api):  # noqa: F811
    client, _, _ = api
    base = '/api/tiktok-memory/rooms'
    host = client.post(base, json={'name': 'Khaled', 'lang': 'en', 'length': 9}).json()
    assert 'mode' not in host['state']
    r = client.post(f"{base}/{host['code']}/guess", json={'index': 0, 'text': 'cat'}, headers=bearer(host))
    assert r.status_code == 400
