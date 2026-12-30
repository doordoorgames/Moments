"""Dordor Cup: whole tournaments with 2, 3, 7 and 12 players, both languages, no server needed."""
import json
import random

import pytest

import clock_race as race
import cup as c


def play(n, lang, seen=None, rng=None, tie=False, answer=True):
    rng = rng or random.Random(1)
    g, host = c.new_cup('p0', lang, 'k')
    for i in range(1, n):
        c.add_player(g, f'p{i}')
    ids = [p['id'] for p in g['players']]
    now = 1000.0
    marked = c.start(g, host['id'], now, seen or {}, c.emoji.SEEDS[lang])
    expect = {i: 0 for i in ids}
    asked, turns, winners = [0] * 5, [], []
    for _ in range(3000):
        g = json.loads(json.dumps(g))  # exactly what storage does to it
        for i in ids:
            c.view(g, i, now)
        if g['phase'] == 'final':
            break
        k = c.KINDS[g['round']]
        if g['phase'] == 'race':
            asked[0] = len(g['items'][0])
            while g['phase'] == 'race':
                i = rng.choice(ids)
                me = g['race'][i]
                item = g['items'][0][me['done']]
                before = dict(me)
                good = tie or item['type'] == 'word' or rng.random() < .93
                r = c.race_answer(g, i, g['run'], me['done'], me['epoch'], race.solve(item, []) if good else 'zz', now)
                assert r['right'] == good and r['changed']
                if not good and before['misses'] == 2:
                    assert r['mine'] == dict(done=0, misses=0, epoch=before['epoch'] + 1)
                # the same tap sent twice never counts twice
                if g['phase'] == 'race':
                    assert not c.race_answer(g, i, g['run'], before['done'], before['epoch'], race.solve(item, []), now)['ok']
            assert g['winner']['id'] == i
            expect[i] += 10
            assert not any(c.race_answer(g, x, g['run'], 9, 0, 0, now)['ok'] for x in ids)
            continue
        if g['phase'] == 'ask':
            item = c._item(g)
            if not g['tie']:
                asked[g['round']] += 1
            behind = [x for x in ids if tie and expect[x] == 9]
            who = rng.choice(g['tie']['players'] if g['tie'] else behind or ids)
            i, idx = g['round'], g['index']
            assert not c.answer(g, who, g['run'], i, idx, 'qqqqzz', now + 1)['right']
            assert g['phase'] == 'ask' and not g['winner']
            word = (item['example'] if k == 'tv' else item.get('answer') if k == 'emoji'
                    else next(w for w in c.bank()[lang]['cats'][item['category']] if w[0] == (c.AR.norm(g['letter']) if lang == 'ar' else g['letter'].lower())))
            if answer and (not tie or g['tie'] or behind):
                if g['tie']:
                    out = [x for x in ids if x not in g['tie']['players']]
                    if out:
                        assert not c.answer(g, out[0], g['run'], i, idx, word, now + 1)['ok']
                assert c.answer(g, who, g['run'], i, idx, word, now + 1)['right'], (k, item, word)
                late = c.answer(g, ids[0], g['run'], i, idx, word, now + 1)
                assert not late['ok']  # somebody was first: nobody else scores
                if not g['tie']:
                    expect[who] += 1
                winners.append(who)
        elif g['phase'] == 'draw':
            m = g['memory']
            d, j = c.memory.drawer(m), c.memory.judge(m)
            if m['phase'] == 'ready':
                assert d != j
                turns.append((j, d))
                c.draw(g, d, 'ready', now)
                assert len(m['words']) == 9
                now = m['draw_at'] + 9 * 3
                c.draw(g, d, 'send', now, drawings={str(i): [[1, 1, 50, 50]] for i in range(9)})
                continue
            if m['phase'] == 'recall':
                with pytest.raises(c.GameError):
                    c.draw(g, d, 'mark', now, index=0, value=True)  # nobody grades themselves
                got = (0 if expect[d] else 9) if tie else rng.randrange(10)
                for i in range(9):
                    c.draw(g, j, 'mark', now, index=i, value=i < got)
                c.draw(g, j, 'lock', now)
                expect[d] += got
                continue
        now = max(now + .1, (g['until'] or now) + .5)
        c.settle(g, now)
    assert g['phase'] == 'final'
    assert g['scores'] == expect
    assert asked == [10, 0, 15, 15, 10]
    assert turns == [(ids[i - 1], ids[i]) for i in range(n)]  # 1 grades 2, 2 grades 3, last grades 1
    for r in range(5):
        assert set(g['rounds'][r]['points']) == set(ids)
    assert all(sum(r['points'][i] for r in g['rounds']) == expect[i] for i in ids)
    return g, marked


@pytest.mark.parametrize('lang', ['ar', 'en'])
@pytest.mark.parametrize('n', [2, 3, 7, 12])
def test_whole_cup(n, lang):
    for seed in range(6):
        g, _ = play(n, lang, rng=random.Random(seed))
        assert g['champion'] in g['scores']
        assert g['scores'][g['champion']] == max(g['scores'].values())


@pytest.mark.parametrize('lang', ['ar', 'en'])
def test_tie_goes_to_sudden_death(lang):
    g, _ = play(3, lang, tie=True)
    assert g['tie'] and g['champion'] == g['tie']['winner']
    assert len(set(g['scores'].values())) == 1  # the riddle decides the winner, not the score


@pytest.mark.parametrize('lang', ['ar', 'en'])
def test_race_has_ten_questions_and_no_turned_shapes(lang):
    for _ in range(150):
        tasks = c.pick_race(lang, {}, dict(c.ROUNDS)['race'])
        assert len(tasks) == 10 and len({t['type'] for t in tasks}) == 10  # ten different challenges
        assert not [t for t in tasks if t['type'] == 'shadow' or t.get('kind') == 'rotate']


@pytest.mark.parametrize('lang', ['ar', 'en'])
def test_admin_never_sees_a_repeat(lang):
    seen, order, counts = {}, 0, {}
    for cup_n in range(3):
        _, marked = play(2, lang, seen, random.Random(cup_n))
        for game, items in marked.items():
            for x in items:
                fresh = x not in seen.setdefault(game, {})
                if game.startswith(('emoji', 'race')) or (game.startswith('tv') and cup_n < (29 if lang == 'ar' else 37) // 15) or x.startswith('letter:'):
                    assert fresh, (cup_n, game, x)
                order += 1
                seen[game][x] = order


def test_admin_accepts_a_missed_answer():
    g, host = c.new_cup('a', 'en')
    b = c.add_player(g, 'b')
    c.start(g, host['id'], 0, {}, c.emoji.SEEDS['en'])
    c._round(g, 2, 0)
    c.settle(g, 100)
    c.answer(g, b['id'], g['run'], 2, 0, 'zzzz', 101)
    c.answer(g, host['id'], g['run'], 2, 0, 'yyyy', 102)
    c.settle(g, 200)
    mine, theirs = g['tries'][1]['id'], g['tries'][0]['id']
    with pytest.raises(c.GameError):
        c.accept(g, host['id'], mine, 201)
    with pytest.raises(c.GameError):
        c.accept(g, b['id'], theirs, 201)
    c.accept(g, host['id'], theirs, 201)
    assert g['scores'][b['id']] == 1
    with pytest.raises(c.GameError):
        c.accept(g, b['id'], mine, 202)  # one point per challenge


def test_checking():
    assert c.check_pair('en', 'M', 'S', 'Mass') and not c.check_pair('en', 'M', 'S', 'mess mass') and not c.check_pair('en', 'M', 'S', 'mxqs')
    assert c.check_category('en', 'country', 'N', 'Norway') and not c.check_category('en', 'animal', 'N', 'Norway')
    assert c.check_category('en', 'boy-name', 'N', 'Nathan') and not c.check_category('en', 'girl-name', 'N', 'Nintendo')
    assert c.check_category('ar', 'country', 'ك', 'الكويت') and not c.check_category('ar', 'food', 'ك', 'الكويت')
    assert c.check_emoji({'answer': 'The Lion King'}, 'lion king') and not c.check_emoji({'answer': 'The Lion King'}, 'lion')
