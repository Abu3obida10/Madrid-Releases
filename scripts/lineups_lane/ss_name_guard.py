"""Is this SofaScore team the club our Arabic name means?

"كلمة مشتركة واحدة على الأقل بين اسمنا و
`fieldTranslations.nameTranslation.ar` بتاع المصدر. مفيش → مش تعريف → لا شيء. وميترفضش الـ١٧ اللي ناديهم صح
— دول يوسموا «اسم بديل» ويعتمدوا بالخريطة، مش يترفضوا. الحارس بيمنع القبول التلقائي، مش بيمنع الخريطة."

Why a guard at all: the source's own Arabic translation is the witness. Searching «الأهلي المصري» returns
266626 = National Bank of Egypt, and the source itself calls it «البنك الأهلي». «غزل المحلة» returns 58319 and the
source calls it «غزل المحلة». Nothing in our data can tell those apart from the outside; the source can.

The three answers, and nothing else:
  accept     the candidate's own Arabic contains our name, or ours contains theirs, token for token
  needs_map  a word is shared but the two names are not one name: could be the right club spelled differently
             (جينت / «كيه أي أي جنت») or a different club that shares a word (الأهلي المصري / «البنك الأهلي»).
             The guard cannot tell those apart and does not try: the alias map decides, and until it does the
             side stays unresolved rather than silently taking the candidate's id.
  no_candidate  nothing came back, or the source gave no Arabic to compare against. Not the same as "the source
             does not have this club" — see NO_MATCH_* below.

What this guard does NOT fix, recorded so nobody "fixes" it later. Measured 2026-12-10 over the 82 clubs the
resolver searched that day, the search never returns the senior side of eight of them: آرارات أرمينيا (only
Ararat-Armenia II), اوروس (only a volleyball club), بالوسيور (only a Finnish amateur side), تورينسي (only U15-U19,
futsal and handball), ريد ستار بلغراد (only rugby and minifootball), زالجيريس (only Kauno Žalgiris, and which
Žalgiris our name means is not recorded), شتورم غراتس (only the women's side and the II) and فرايبورغ (only
hockey, volleyball, basketball, the II and the youth sides). That is a data defect in the search or in our stored
name, not something a guard can decide, and taking the women's or the reserve side instead is not a fix.

What this guard does NOT fix, recorded so nobody "fixes" it later: the 365scores lane never resolves a team by
name. In build_expected_lineups.py the team id comes out of the match payload itself (competitor['id']), so a
name collision cannot happen there. The 365 name searches that do exist (build_team_archive.py,
build_competition_tables.py) already refuse a candidate unless its own fixtures name the opponents we know
(sim >= 0.82) and the competitions we know (comp_sim >= 0.6). So this is a SofaScore-resolver defect only.
"""

import re

ACCEPT = 'accept'
NEEDS_MAP = 'needs_map'
NO_CANDIDATE = 'no_candidate'
LEVEL_MISMATCH = 'level_mismatch'   # the right name on a different side: a youth, reserve or women's team

# The two ways a search can come back empty. Both are empty; they are not the same fact, and only one of them is
# allowed to reach a user as "the source does not have it".
NO_MATCH_SEARCHED = 'searched_and_absent'   # we looked, the source has no such club
NO_MATCH_OTHER_CLUB = 'name_went_to_another_club'  # the name landed on a different club; we learned nothing

_DROP = {'نادي', 'نادى', 'فريق', 'fc', 'club', 'sc', 'cf', 'the'}

# The division qualifier is part of the competition's identity, not decoration. «الدوري المصري» is the premier
# league; «الدوري المصري الدرجة الثانية» is not, and a fixture of the second division taking the premier league's
# pool would hand it another match's sheet. "المؤهل جزء من هوية المسابقة مش زينة".
_DIVISIONS = (
    ('الدرجة الثالثة', 'd3'), ('الدرجه الثالثه', 'd3'),
    ('الدرجة الثانية', 'd2'), ('الدرجه الثانيه', 'd2'),
    ('الدرجة الأولى', 'd1'), ('الدرجه الاولي', 'd1'), ('الدرجة الاولى', 'd1'),
    ('ممتاز', 'premier'),
)


_SPORTS = (('سله', 'basketball'), ('سلة', 'basketball'), ('طايره', 'volleyball'), ('طائرة', 'volleyball'),
           ('يد', 'handball'), ('قدم', 'football'))
_DEFAULT_QUALIFIER = 'ممتاز'


def sport_of(name):
    """Which sport a competition name says it is, or None when it does not say. Whole words only: «يد» sits inside
    plenty of words, and a football league must not be read as handball."""
    for w in normalise(name):
        for needle, tag in _SPORTS:
            if w == needle:
                return tag
    return None


def same_sport(ours, theirs):
    """A sport against a different sport, or against a name that does not name one, is not a match.

    «الدوري المصري» against «الدوري الممتاز لكرة السلة المصري»: the words match, the sport does not. Nothing in
    the 34 names a sport, so this only ever refuses.
    """
    return sport_of(ours) == sport_of(theirs)


def name_covers(ours, theirs):
    """The same name, end to end. Not one name inside another.

    Containment accepted «سيلتك» for Lajee Celtic, «يابلونك» for Sfk Prenaks Jablonec and «سالزبورج» for Austria
    Salzburg, and the fixtures' own 365 pages name the clubs those fixtures are about: Celtic-FC, FK-Jablonec,
    Red-Bull-Salzburg. A rule that accepts any name containing ours is not a name test.

    What containment was buying is the map's job. Our stored name often carries a word the source does not write
    (دينامو زغرب / «دينامو», باير ليفركوزن / «ليفركوزن», ليخ بوزنان / «ليخ»), and an entry says that once, for a
    club that was checked, instead of a rule that also accepts a different club.

    Word sets, not text inside text, and the default qualifier is not a word of the name: «الدوري العراقي» and
    «الدوري الممتاز العراقي» are one competition.
    """
    def words(text):
        return {w for w in normalise(text) if w != _DEFAULT_QUALIFIER and w not in _DROP}
    a, b = words(ours), words(theirs)
    if not a or not b:
        return False
    return a == b


def division_of(name):
    """Which division a competition name says it is, or None when it does not say."""
    text = str(name or '')
    for needle, tag in _DIVISIONS:
        if needle in text:
            return tag
    return None


def same_division(ours, theirs):
    """An unqualified name means the top division; anything else has to say the same thing twice.

    «الدوري المصري» against «الدوري المصري الممتاز» is the same competition. «الدوري المصري» against «الدوري
    المصري الدرجة الثانية (أ)» is not. Two different qualifiers are never the same competition, and a qualifier
    against nothing is not either - «دوري الدرجة الأولى الإنجليزي» is the Championship, and a name that does not
    say so is not it.
    """
    a, b = division_of(ours), division_of(theirs)
    if a == b:
        return True
    if a is None and b == 'premier':
        return True
    if b is None and a == 'premier':
        return True
    return False
_DIACRITICS = '\u064b-\u0652\u0640\u0670'


def normalise(text):
    """Arabic to comparable words. Alef/ya/ta-marbuta unified, diacritics and tatweel gone, leading «ال» gone."""
    import re
    s = str(text or '').lower()
    s = re.sub('[' + _DIACRITICS + ']', '', s)
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ٱ', 'ا'), ('ى', 'ي'), ('ة', 'ه'), ('ؤ', 'و'), ('ئ', 'ي')):
        s = s.replace(a, b)
    s = re.sub(r'[^\u0600-\u06ffa-z0-9 ]', ' ', s)
    out = []
    for w in s.split():
        if w.startswith('ال') and len(w) > 3:
            w = w[2:]
        if len(w) > 1 and w not in _DROP:
            out.append(w)
    return out


def _contains(big, small):
    """Is `small` a contiguous run inside `big`? Word for word, so «اهلي مصري» does not contain «بنك اهلي»."""
    if not small or len(small) > len(big):
        return False
    for i in range(len(big) - len(small) + 1):
        if big[i:i + len(small)] == small:
            return True
    return False


def _similar(a, b):
    """0..1 on the shorter of the two words. «جينت» / «جنت» = 0.857, «اهلي» / «بنك» = 0."""
    if a == b:
        return 1.0
    if len(a) < 3 or len(b) < 3:
        return 0.0
    if a in b or b in a:
        return min(len(a), len(b)) / max(len(a), len(b))
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return 1.0 - prev[-1] / max(len(a), len(b))


def _nearest(word, ours, floor=0.8):
    """The spelling of `word` we would write, when one of ours is close enough to be the same word."""
    best, score = word, 0.0
    for w in ours:
        r = _similar(w, word)
        if r > score:
            best, score = w, r
    return best if score >= floor else word


# Age and level are part of which team this is, and a name cannot say them. Measured 2026-12-10 on the 82 clubs
# the resolver searched that day: four of them keep a youth, reserve or women's side of the right club, and the
# senior side of AZ Alkmaar never appeared in the search at all. «ألكمار» kept VV Alkmaar (female), Jong AZ and
# AZ U20. A sheet from one of those is another team's players on a senior men's card.
#
# The markers below are the ones a team name states. «شباب» and «ناشئين» are NOT markers: الشباب and شباب الأردن
# are senior clubs, and a marker that fires on a healthy name is worse than no marker.
_LEVEL_MARKERS = (
    (re.compile(r'تحت\s*-?\s*(\d{2})'), lambda m: 'u' + m.group(1)),
    (re.compile(r'سيدات|نسائي|نساء'), lambda m: 'women'),
    (re.compile(r'رديف'), lambda m: 'reserve'),
    (re.compile(r'(?i)\bu\s*-?\s*(1[3-9]|2[0-3])\b'), lambda m: 'u' + m.group(1)),
    (re.compile(r"(?i)\b(women'?s?|ladies)\b"), lambda m: 'women'),
    (re.compile(r'(?i)\b(jong|reserves?)\b'), lambda m: 'reserve'),
    (re.compile(r'(?i)\b(youth|academy)\b'), lambda m: 'youth'),
    (re.compile(r'\bII\b'), lambda m: 'reserve'),
    (re.compile(r'\sB\s*$'), lambda m: 'reserve'),
    (re.compile(r'\s(?:[2-9]|C|III)\s*$'), lambda m: 'reserve'),
    (re.compile(r'(?i)\bXI\b'), lambda m: 'reserve'),
)


def level_of(text):
    """The age or level a name states, or None for a senior side."""
    t = str(text or '')
    for rx, tag in _LEVEL_MARKERS:
        m = rx.search(t)
        if m:
            return tag(m)
    return None


def entity_sport(entity):
    """The sport the source states for this team, or None when it does not say."""
    return (((entity or {}).get('sport') or {}).get('name') or '').strip().lower() or None


def entity_gender(entity):
    """The gender the source states for this team, or None when it does not say."""
    return (((entity or {}).get('gender') or '').strip().upper() or None)


def _club_key(name):
    """The English name with its club words gone, so «Abha» and «Abha Club» are one club."""
    words = [w for w in re.split(r'[^a-z0-9]+', str(name or '').lower()) if w and w not in _DROP]
    return ' '.join(words)


def level_verdict(our_name, entity):
    """The level, gender and sport of a candidate, or (None, '') when they are ours.

    This is the part of the guard that a map entry may NOT overrule: an entry says two names are one club, it does
    not say a futsal side is the football club or a reserve side is the first team.
    """
    ours_level = level_of(our_name)
    theirs_level = level_of((entity or {}).get('name')) or level_of(arabic_name(entity))
    if ours_level != theirs_level:
        return LEVEL_MISMATCH, ('a different level: ours is %s, the source calls it %r (%s)'
                                % (ours_level or 'senior', (entity or {}).get('name'),
                                   theirs_level or 'senior'))
    if entity_gender(entity) == 'F' and ours_level != 'women':
        return LEVEL_MISMATCH, 'the source marks this team female: %r' % (entity or {}).get('name')
    sport = entity_sport(entity)
    if sport and sport != 'football' and sport_of(our_name) in (None, 'football'):
        return LEVEL_MISMATCH, 'a different sport: the source says %r is %s' % ((entity or {}).get('name'), sport)
    return None, ''


def arabic_name(entity):
    """The source's own Arabic for this team, or None. Never a transliteration of ours."""
    tr = ((entity or {}).get('fieldTranslations') or {}).get('nameTranslation') or {}
    ar = tr.get('ar')
    return ar.strip() if isinstance(ar, str) and ar.strip() else None


def judge(our_name, entity):
    """One team candidate against one Arabic name of ours."""
    verdict = {'our_name': our_name, 'decision': NO_CANDIDATE, 'id': None, 'candidate_en': None,
               'candidate_ar': None, 'shared': [], 'why': ''}
    if not entity or not entity.get('id'):
        verdict['why'] = 'no team candidate came back'
        return verdict
    verdict['id'] = entity.get('id')
    verdict['candidate_en'] = entity.get('name')
    verdict['candidate_ar'] = arabic_name(entity)
    level, why = level_verdict(our_name, entity)
    if level:
        verdict['decision'] = level
        verdict['why'] = why
        return verdict
    ours = normalise(our_name)
    if not verdict['candidate_ar']:
        verdict['why'] = 'the source gave no Arabic for this candidate, so there is nothing to compare it to'
        return verdict
    theirs = normalise(verdict['candidate_ar'])
    verdict['shared'] = sorted({w for w in ours for v in theirs if w == v or _similar(w, v) >= 0.75})
    # «بلباو» / «بيلباو» is one word spelled two ways, so a near word counts as the same word before the
    # containment test runs. Anything less alike is left alone: «بنك» must never become «اهلي».
    # Sport and division are facts about the candidate, not about how close the name is: a basketball league
    # that shares our words is a different thing whether or not the words line up, and the reason it is refused
    # has to say which of the two it was.
    if not same_sport(our_name, verdict['candidate_ar']):
        verdict['decision'] = NEEDS_MAP
        verdict['why'] = ('a different sport: ours %r, the source says %r'
                          % (sport_of(our_name), sport_of(verdict['candidate_ar'])))
        return verdict
    if not same_division(our_name, verdict['candidate_ar']):
        verdict['decision'] = NEEDS_MAP
        verdict['why'] = ('the division qualifier is different: ours %r, the source says %r'
                          % (division_of(our_name), division_of(verdict['candidate_ar'])))
        return verdict
    merged = [_nearest(w, ours) for w in theirs]
    if name_covers(our_name, ' '.join(merged)):
        verdict['decision'] = ACCEPT
        verdict['why'] = 'the source\'s own Arabic for this team carries our name'
        return verdict
    if verdict['shared']:
        verdict['decision'] = NEEDS_MAP
        verdict['why'] = ('shares %s but is not the same name; the map decides, the guard does not'
                          % ', '.join(verdict['shared']))
        return verdict
    verdict['decision'] = NEEDS_MAP
    verdict['why'] = 'shares no word with our name; needs a map entry or stays unresolved'
    return verdict


def pick_accepted(our_name, entities):
    """The ids one name may use, and the clubs it could not choose between.

    Two different clubs answering to our name is an ambiguity to record, not a choice to make: the resolver used
    to take the first two ids it kept, and on the 2026-12-10 run «ليون» kept Olympique Lyonnais and Club León.
    Measured that day over the 82 clubs searched: 11 names keep more than one club and the right one is among
    them for 10, so each of those is a map entry whose witness is the fixture's own 365 page - not a pick by
    order, and not a pick by which name looks closer.
    """
    kept = [v for v in (judge(our_name, e) for e in (entities or [])) if v['decision'] == ACCEPT]
    clubs = sorted({_club_key(v['candidate_en']) for v in kept})
    if len(clubs) > 1:
        return [], clubs
    return [v['id'] for v in kept], []


def classify_miss(searched, candidates):
    """Two empty results, two different facts. `candidates` are the teams the search returned before the guard.

    A search that came back with clubs we refused is NOT "the source does not have this club": the source
    answered, it just did not answer with our club. Only a search that came back with nothing may say
    searched_and_absent, and until the search has actually run the answer is that it has not run.
    """
    if candidates:
        return NO_MATCH_OTHER_CLUB
    if not searched:
        return None
    return NO_MATCH_SEARCHED
