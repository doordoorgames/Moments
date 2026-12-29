"""Builds backend/cup_words.json.gz: every answer Dordor Cup accepts.

Run once when the lists change:  python tools/cup_words/build.py <folder with src.json, en_dict.json, wfx/, node_modules/>
Sources: en.txt and ar.txt here (written for this game), the names, countries and fruits the لحّق game already has,
an-array-of-english-words (MIT), wordfreq Arabic list (CC BY-SA 4.0), WordNet (WordNet licence), Faker first names (MIT),
i18n-iso-countries (MIT) and cities.json / GeoNames (CC BY 4.0).
"""
import gzip, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(HERE, '..', '..', 'backend')
sys.path.insert(0, BACK)
import msgpack
import clock_race as C, clock_race_ar as AR, clock_race_data as D
SRC = sys.argv[1]
src = json.load(open(f'{SRC}/src.json'))

def read(name):
    out = {}
    for line in open(os.path.join(HERE, name), encoding='utf-8'):
        if ':' in line:
            k, v = line.split(':', 1)
            out[k.split()[-1]] = v.split()
    return out

def ngrams(tokens, n=3):
    """The lists are plain text, so a two-word answer is any run of neighbours; harmless extras never get typed."""
    return {' '.join(tokens[i:i + k]) for k in range(1, n + 1) for i in range(len(tokens) - k + 1)}

# ---------------------------------------------------------------- WordNet: everything under a topic
def wordnet():
    path = f'{SRC}/node_modules/wordnet-db/dict/data.noun'
    syn = {}
    for line in open(path, encoding='latin1'):
        if line.startswith(' '): continue
        f = line.split(' | ')[0].split()
        n = int(f[3], 16)
        words = [f[4 + 2 * i].replace('_', ' ').lower() for i in range(n)]
        p = 4 + 2 * n
        kids = [f[p + 1 + 4 * i + 1] for i in range(int(f[p])) if f[p + 1 + 4 * i] in ('~', '~i')]
        syn[f[0]] = (words, kids, f[1])
    def under(head, lex=None, skip=()):
        out, stack, seen = set(), [k for k, (w, _, l) in syn.items() if head in w and (lex is None or l == lex)], set()
        while stack:
            k = stack.pop()
            if k in seen: continue
            seen.add(k)
            w, kids, _ = syn[k]
            if any(x in skip for x in w): continue
            out.update(w); stack += kids
        return {x for x in out if len(x) > 1}
    return under
under = wordnet()
WN = {'animal': under('animal', '03'), 'fruit': under('edible fruit', '13'), 'eat': under('food', '13') | under('dish', '13') | under('nutriment', '13') | under('foodstuff', '13') | under('produce', '13'),
      'drink': under('beverage', '13'), 'job': under('worker', '18') | under('professional', '18') | under('skilled worker', '18') | under('entertainer', '18') | under('performer', '18') | under('leader', '18'),
      'wear': under('clothing', '06') | under('footwear', '06') | under('jewelry', '06'), 'sport': under('sport', '04'), 'colour': under('color', '07') | under('chromatic color', '07'),
      'kitchen': under('kitchen utensil', '06') | under('kitchen appliance', '06') | under('tableware', '06') | under('cookware', '06'),
      'household': under('furniture', '06') | under('home appliance', '06') | under('kitchen utensil', '06') | under('white goods', '06') | under('tableware', '06') | under('bedclothes', '06')}

en = {}
for k, tokens in read('en.txt').items():
    en[k] = ngrams(tokens)
for k, v in WN.items():
    en[k] = en.get(k, set()) | v
for k in ('household', 'bedroom', 'kitchen', 'supermarket', 'party', 'carry'):
    en[k] |= (WN['fruit'] | en['eat'] if k in ('supermarket', 'party') else set())
en['online'] |= {'airpods', 'earbuds', 'ipad', 'rug', 't-shirt'} | set().union(*(en[k] for k in ('household', 'wear', 'mall', 'school', 'kitchen', 'bedroom', 'supermarket', 'carry')))
en['country'] = set(src['ce']) | {x for n, a in D.COUNTRIES.items() for x in [n] + a}
en['fruit'] |= {x for n, a in D.FRUITS.items() for x in [n] + a}
en['city'] = set(src['cities']) | under('city', '15') | under('national capital', '15') | under('town', '15') | under('municipality', '15') | set('kuwait city|mecca|makkah|medina|abu dhabi|ras al khaimah|sharjah|ajman|new york|los angeles|hong kong|kuala lumpur'.split('|'))
latin = ['en', 'en_GB', 'fr', 'es', 'it', 'tr']
extra_f = 'amal amna aisha asma anoud arwa bashayer bibi dalal dana danah deema dalia farah fatma fatima fajer ghada ghalia haya hessa hana hala hanan iman joury jana jood khulood lulwa latifa lama lina layla maha mariam maryam mona munira muneera noor noura nora nouf ohoud ola reem rana rawan rania sara sarah shaikha shoug sheikha salma tala wafa wadha yasmin yasmeen zahra zain zainab'.split()
extra_m = 'abdullah abdulaziz abdulrahman ahmad ahmed ali adel anas badr bader bandar daoud dawood ebrahim essa eisa faisal fahad fares fawaz ghanim ghazi hamad hamed hasan hassan hussain ibrahim ismail jaber jassim jasem jarrah khaled khalid khalifa kareem karim majed mansour meshari mishari mohammed mohammad muhammad mubarak nasser nawaf nayef omar osama rashid rakan saad salem saleh saud sulaiman sultan talal tariq turki waleed yousef yusuf youssef zaid ziad ziyad'.split()
en['girl-name'] = {x for l in latin for x in src[l]['f'] + src[l]['g']} | set(extra_f)
en['boy-name'] = {x for l in latin for x in src[l]['m'] + src[l]['g']} | set(extra_m)

ar = {k: ngrams(v) for k, v in read('ar.txt').items()}
ar['country'] = set(src['ca']) | {x for n, a in AR.COUNTRIES.items() for x in [n] + a} | set('أمريكا بريطانيا انجلترا إنجلترا سكوتلندا ويلز هولندا الإمارات السعودية كوريا الصين اليابان تايوان فلسطين إسكتلندا أستراليا هونغ كونغ'.split())
ar['fruit'] |= {x for n, a in AR.FRUITS.items() for x in [n] + a}
g_ar = 'أمل أسماء أروى آمنة أميرة إيمان إسراء أنوار العنود أبرار بشاير بدرية بثينة بسمة بيبي بشرى بدور تالا تهاني تماضر تسنيم تقى تغريد جنى جود جمانة جواهر جميلة جوري جنان حصة حنان حلا حوراء حياة حنين حسناء خلود خديجة خولة خزنة دانة دلال ديمة دعاء دينا دنيا دارين دانيا ريم رنا رهف رشا رغد روان رحاب رانيا رقية رزان سارة سلمى سعاد سمر سميرة سهام سلوى سجى سمية شوق شيخة شهد شذى شروق شيماء شيرين صفاء صبا صالحة صفية صابرين صبيحة عائشة عبير علياء عذوب عهود عزيزة عالية عفاف عواطف فاطمة فرح فجر فوزية فضة فريدة فدوى فاتن قمر قمرية قدر قطوف كوثر كلثم كوكب كاملة كريمة كنزي لولوة لطيفة ليلى لمى لينا لجين ليان لبنى لمار لين مريم منيرة منى مها مي مشاعل موضي مروة ملاك ميساء مناير منال نورة نوف نور نجلاء نادية ندى نوال نهى نسرين نجود هيا هند هدى هبة هاجر هنوف هديل هيفاء هالة وضحى وفاء وسن وعد ورود وداد وجدان وجد ياسمين يارا يسرى يمنى'.split()
b_ar = 'أحمد إبراهيم أنس أسامة إسماعيل أيمن أمير أشرف أيوب إياد أدهم بدر بندر براك باسل بسام بشار بلال بكر بهاء بشير تركي تامر توفيق تميم جاسم جابر جراح جاسر جمال جعفر جواد جهاد جميل حمد حسن حسين حامد حمزة حازم حمود حاتم حسام حبيب خالد خليفة خليل خلف خضر داود دخيل دعيج ديراج دحام ذياب راشد رائد ركان راكان رامي رياض رضا رشيد رافع رامز سالم سعد سعود سلطان سليمان سلمان سيف سامي سمير سعيد سهيل شاهين شملان شافي شريف شهاب شادي صالح صباح صقر صلاح صهيب صادق صالحين عبدالله عبدالعزيز عبدالرحمن علي عمر عادل عيسى عثمان عبدالوهاب عماد عصام عامر عباس عمار عمرو عزيز فيصل فهد فواز فارس فلاح فايز فراس فؤاد فالح فريد فادي قاسم قتيبة قصي قيس كريم كمال كاظم كامل كايد لؤي ليث لطفي لقمان محمد مشاري مبارك ماجد منصور مساعد مهند مشعل محمود مصطفى معاذ ناصر نواف نايف نبيل ناجي نصر نزار نادر هادي هاني هشام هيثم هزاع همام هلال وليد وائل وسام وليف ياسين ياسر وحيد يوسف يعقوب يحيى يزيد يزن'.split()
fem = lambda w: w.endswith(('ة', 'اء', 'ى'))
ar['girl-name'] = set(src['ar']['f']) | set(g_ar) | {w for w in src['ar']['g'] if fem(w)}
ar['boy-name'] = set(src['ar']['m']) | set(b_ar) | {w for w in src['ar']['g'] if not fem(w)}

def compact_en(t): return C.compact(re.sub(r'^(a|an|the|my)\s+', '', str(t).lower()))
def clean(d, f): return {k: sorted({y for y in (f(x) for x in v) if len(y) > 1}) for k, v in d.items()}

words_en = sorted(set(json.load(open(f'{SRC}/en_dict.json'))) | set(D.WORDS))
words_en = [w for w in words_en if len(w) >= 3 and w.isascii() and w.isalpha()]
def bands_of(lang): return msgpack.unpack(gzip.open(f'{SRC}/wfx/wordfreq/data/large_{lang}.msgpack.gz'), raw=False, strict_map_key=False)[1:]
rank_en = {w: i for i, b in enumerate(bands_of('en')) for w in b}
rank_ar = {}
for i, b in enumerate(bands_of('ar')):
    for w in b: rank_ar.setdefault(AR.norm(w), i)
bands = [None] + bands_of('ar')
freq, words_ar, seen = [w for b in bands[1:] for w in b], [], set()
for w in freq:
    n = AR.norm(w)
    if len(n) >= 3 and re.fullmatch('[ء-يٱ]+', w) and n not in seen:
        seen.add(n); words_ar.append(n)
words_ar = sorted(set(words_ar[:140000]) | {AR.norm(w) for ws in AR.PAIRS.values() for w in ws if ' ' not in w})
ends = {}
common_en = [w for w in D.WORDS if len(w) >= 3]
for w in common_en: ends.setdefault('en', {}).setdefault(w[0] + w[-1], []).append(w)
pairs_en = {k: sorted((w for w in v if len(w) > 3), key=lambda w: (rank_en.get(w, 9999), w))[:6] for k, v in ends['en'].items() if len(v) >= 4 and k[0] not in 'xz' and k[1] not in 'xzq'}
pairs_ar = {AR.norm(a) + AR.norm(b): sorted((w for w in ws if len(w) > 2 and ' ' not in w), key=lambda w: (rank_ar.get(AR.norm(w), 9999), w))[:6] for (a, b), ws in AR.PAIRS.items() if len(ws) >= 4 and len(AR.norm(a) + AR.norm(b)) == 2}
def challenges(name):
    text, out = open(os.path.join(BACK, '..', 'frontend', 'src', 'components', 'letterChallenge', name), encoding='utf-8').read(), []
    letters = re.search(r"LETTERS = (?:'([A-Z]+)'|\[(.+?)\])", text)
    letters = list(letters.group(1)) if letters.group(1) else re.findall(r"'(.)'", letters.group(2))
    for m in re.finditer(r"\{id: '([\w-]+)', lines: \[(.+?)\], skip: '(.*?)',\s*example: '((?:[^'\\]|\\.)*)'", text, re.S):
        lines = ' '.join(a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(2)))
        label = re.sub(r',? *(THAT )?(STARTING WITH|STARTS WITH): *$', '', lines).strip() if name == 'challenges.js' else re.sub(r' *(يبدي|تبدي) بحرف: *$', '', lines).strip()
        out.append(dict(id=m.group(1), label=label.capitalize() if name == 'challenges.js' else label, skip=m.group(3)))
    return dict(letters=letters, list=out)

chal = dict(en=challenges('challenges.js'), ar=challenges('challengesAr.js'))
for l, c in (('en', en), ('ar', ar)):
    missing = [x['id'] for x in chal[l]['list'] if x['id'] not in c]
    assert not missing, (l, missing)
out = dict(en=dict(challenges=chal['en'], words=words_en, pairs=pairs_en, cats=clean(en, compact_en)), ar=dict(challenges=chal['ar'], words=words_ar, pairs=pairs_ar, cats=clean(ar, lambda x: AR.loose(AR.strip_article(AR.norm(x))))))
with gzip.GzipFile(os.path.join(BACK, 'cup_words.json.gz'), 'wb', mtime=0) as f:
    f.write(json.dumps(out, ensure_ascii=False, separators=(',', ':')).encode())
for l in out: print(l, len(out[l]['challenges']['list']), out[l]['challenges']['list'][:3], len(out[l]['words']), 'pairs', len(out[l]['pairs']), {k: len(v) for k, v in out[l]['cats'].items()})
