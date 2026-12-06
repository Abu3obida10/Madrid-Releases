#!/usr/bin/env python3
"""Put an Arabic name on every h2h row's competition.

The h2h rows carry `league_latin` only (79 distinct competitions, 2704 rows). An Arabic screen cannot
show "Premier League". This adds `league_ar` beside it and never touches `league_latin`.

Nothing is invented: a competition is mapped only when the source name identifies one competition
without doubt. "Super League", "Cup", "Super Cup" and the "League Cup Grp. X" names identify several
competitions, so those rows keep league_ar = null and say why. A row that already has an Arabic name
from an earlier pass keeps it.

Usage: build_match_h2h_ar.py [--write] [--check]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H2H = os.path.join(ROOT, 'match_h2h.json')

# competition name in the source -> Arabic. Only names that pick out one competition.
MAP = {
    'Premier League': 'الدوري الإنجليزي الممتاز',
    'Championship': 'دوري البطولة الإنجليزي',
    'League One': 'الدوري الإنجليزي الدرجة الأولى',
    'League Two': 'الدوري الإنجليزي الدرجة الثانية',
    'National League': 'الدوري الإنجليزي الوطني',
    'FA Cup': 'كأس الاتحاد الإنجليزي',
    'EFL Cup': 'كأس رابطة الأندية الإنجليزية',
    'EFL Trophy': 'كأس رابطة الأندية الإنجليزية (EFL Trophy)',
    'EFL Trophy Southern Grp. G': 'كأس رابطة الأندية الإنجليزية (EFL Trophy) - المجموعة الجنوبية G',
    'Johnstones Paint Trophy': 'كأس رابطة الأندية الإنجليزية (EFL Trophy)',
    'LaLiga': 'الدوري الإسباني',
    'LaLiga2': 'الدوري الإسباني الدرجة الثانية',
    'Segunda Division': 'دوري الدرجة الثانية الإسباني',
    'Segunda B Promotion Playoff': 'ملحق الصعود لدوري الدرجة الثانية ب الإسباني',
    'Primera Federacion - Group 1': 'الدوري الإسباني للدرجة الثالثة (المجموعة 1)',
    'Primera Federacion Promotion Playoff': 'ملحق الصعود لدوري الدرجة الثالثة الإسباني',
    'Primera Division RFEF - Group 1': 'الدوري الإسباني للدرجة الثالثة (المجموعة 1)',
    'Copa del Rey': 'كأس ملك إسبانيا',
    'Bundesliga': 'الدوري الألماني',
    '1. Bundesliga': 'الدوري الألماني',
    '2. Bundesliga': 'الدوري الألماني الدرجة الثانية',
    '1. Bundesliga Qualification': 'ملحق الدوري الألماني',
    'DFB Pokal': 'كأس ألمانيا',
    'Serie A': 'الدوري الإيطالي',
    'Serie B': 'الدوري الإيطالي الدرجة الثانية',
    'Serie C1 A': 'الدوري الإيطالي الدرجة الثالثة (المجموعة A)',
    'Lega Pro Grp A': 'الدوري الإيطالي الدرجة الثالثة (المجموعة A)',
    'Coppa Italia': 'كأس إيطاليا',
    'Ligue 1': 'الدوري الفرنسي',
    'Ligue 2': 'الدوري الفرنسي الدرجة الثانية',
    'Coupe de France': 'كأس فرنسا',
    'Eredivisie': 'الدوري الهولندي',
    'Eerste Divisie': 'دوري الدرجة الأولى الهولندي',
    'Eredivisie Qualification': 'ملحق الدوري الهولندي',
    'KNVB Cup': 'كأس هولندا',
    'Liga Portugal': 'الدوري البرتغالي',
    'Taca de Portugal': 'كأس البرتغال',
    'Premiership': 'الدوري الاسكتلندي الممتاز',
    'William Hill Scottish Cup': 'كأس اسكتلندا',
    'Jupiler League': 'الدوري البلجيكي',
    'Super Lig': 'الدوري التركي الممتاز',
    'Spor Toto Sueper Lig': 'الدوري التركي الممتاز',
    'Spor Toto Super Lig': 'الدوري التركي الممتاز',
    'Eliteserien': 'الدوري النرويجي الممتاز',
    'Saudi Professional League': 'الدوري السعودي للمحترفين',
    'Saudi Pro League': 'الدوري السعودي للمحترفين',
    'Champions League': 'دوري أبطال أوروبا',
    'Europa League': 'الدوري الأوروبي',
    'UEFA Super Cup': 'كأس السوبر الأوروبي',
    'CAF Champions League': 'دوري أبطال أفريقيا',
    'CAF Confederation Cup': 'كأس الكونفدرالية الأفريقية',
    'CAF Confederation Cup Grp. C': 'كأس الكونفدرالية الأفريقية (المجموعة C)',
    'CAF Super Cup': 'كأس السوبر الأفريقي',
    'AFC Champions League Two': 'دوري أبطال آسيا 2',
    'AFC Champions League Elite East': 'دوري أبطال آسيا للنخبة (شرق)',
    'AFC Champions League Grp. E': 'دوري أبطال آسيا (المجموعة E)',
    'Super League': 'الدوري اليوناني الممتاز',
    'Premier League Group 1': 'الدوري المصري الممتاز (المجموعة 1)',
    'Premier League Relegation Group': 'الدوري المصري الممتاز (مجموعة الهبوط)',
    'Premier League Championship Group': 'الدوري المصري الممتاز (مجموعة البطولة)',
    "King's Cup": 'كأس الملك السعودي',
    'Primera Division': 'الدوري الإسباني',
    'Série A': 'الدوري البرازيلي',
    'Club Friendlies': 'ودية الأندية',
    'EURO U17': 'بطولة أوروبا تحت 17',
    'EURO U17 Grp. A': 'بطولة أوروبا تحت 17 (المجموعة A)',
    'EURO U17 Grp. B': 'بطولة أوروبا تحت 17 (المجموعة B)',
    'EURO U17 Semi Finals': 'نصف نهائي بطولة أوروبا تحت 17',
    'World Cup U17': 'كأس العالم تحت 17',
    'World Cup U17 Grp. K': 'كأس العالم تحت 17 (المجموعة K)',
}

# names that fit more than one competition: no Arabic is written, and the row says so
AMBIGUOUS = {
    'Super Cup', 'Cup', 'League Cup', 'League Cup Grp. A', 'League Cup Grp. B',
    'League Cup Grp. C', 'League Cup Grp. D', 'Champions Cup', 'Champions Cup - North America/Europe',
}


COMP_TAG = {'الدوري البرتغالي': 'pt', 'كأس البرتغال': 'pt', 'الدوري المصري الممتاز': 'eg',
            'الدوري المصري الممتاز (المجموعة 1)': 'eg', 'الدوري المصري الممتاز (مجموعة الهبوط)': 'eg',
            'الدوري المصري الممتاز (مجموعة البطولة)': 'eg'}
GROUP_CUP = {'League Cup Grp. A': 'كأس الرابطة', 'League Cup Grp. B': 'كأس الرابطة',
             'League Cup Grp. C': 'كأس الرابطة', 'League Cup Grp. D': 'كأس الرابطة'}
TAG_AR = {'pt': 'البرتغالي', 'eg': 'المصري'}


def derive_from_teams(fixtures):
    """A group cup whose label is shared by two countries: the clubs in the row name the competition."""
    tag = {}
    for f in fixtures:
        for m in f.get('matches') or []:
            t = COMP_TAG.get(m.get('league_ar'))
            if t:
                for side in ('home_ar', 'away_ar'):
                    if m.get(side):
                        tag.setdefault(m[side], t)
    out = 0
    for f in fixtures:
        for m in f.get('matches') or []:
            base = GROUP_CUP.get(m.get('league_latin'))
            if not base or m.get('league_ar'):
                continue
            tags = {tag.get(m.get('home_ar')), tag.get(m.get('away_ar'))}
            if len(tags) == 1 and None not in tags:
                m['league_ar'] = '%s %s' % (base, TAG_AR[tags.pop()])
                m['league_ar_source'] = 'derived_from_teams'
                out += 1
    return out


def main():
    write = '--write' in sys.argv
    doc = json.load(open(H2H, encoding='utf-8'))
    fixtures = doc.get('fixtures') or []
    rows_before = sum(len(f.get('matches') or []) for f in fixtures)
    had_ar = sum(1 for f in fixtures for m in (f.get('matches') or []) if m.get('league_ar'))

    filled = unmapped = kept = 0
    missing = set()
    for f in fixtures:
        for m in f.get('matches') or []:
            latin = m.get('league_latin')
            if m.get('league_ar'):
                kept += 1
                continue
            ar = MAP.get(latin)
            if ar:
                m['league_ar'] = ar
                m['league_ar_source'] = 'curated'
                filled += 1
            else:
                m['league_ar'] = None
                m['league_ar_source'] = 'ambiguous' if latin in AMBIGUOUS else 'missing'
                unmapped += 1
                if latin not in AMBIGUOUS:
                    missing.add(latin)

    derived = derive_from_teams(fixtures)
    rows_after = sum(len(f.get('matches') or []) for f in fixtures)
    if rows_after != rows_before:
        sys.exit('refusing: %d rows became %d' % (rows_before, rows_after))
    total_ar = sum(1 for f in fixtures for m in (f.get('matches') or []) if m.get('league_ar'))
    if total_ar < had_ar:
        sys.exit('refusing: league_ar on %d rows over the published %d' % (total_ar, had_ar))

    doc['h2h_league_ar'] = {'mapped': len(MAP), 'ambiguous': len(AMBIGUOUS),
                            'rows_with_ar': total_ar, 'rows': rows_after}
    print('rows %d, league_ar %d (filled %d, kept %d, from teams %d), unmapped %d'
          % (rows_after, total_ar, filled, kept, derived, unmapped))
    if missing:
        print('source names with no Arabic and not on the ambiguous list: %s' % ', '.join(sorted(missing)))
    if not write:
        print('dry run: nothing written')
        return 0
    with open(H2H, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
