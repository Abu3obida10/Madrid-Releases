#!/usr/bin/env python3
"""data/city_names_ar.json: the Arabic name of a city, taken from the article the world already links to it.

The rule is the one the player map follows: nothing is transliterated and nothing is guessed. A city's Arabic name
is the title of the Arabic Wikipedia article that Wikidata links to the English article for that same city - the
link is the attestation, and a city with no such link keeps no Arabic and says why in one written line.

The key is the city string the documents print (`Utrecht`, `St. Louis, Missouri`), because no layer of this repo
carries a city id: measured 2026-12-11, the served match_details documents carry `city`, `city_ar`,
`city_ar_source` and `city_ar_absent`, and no id of any kind. A slug id is written beside each row so a row can be
named without spelling the city.

Usage: build_city_names_ar.py [--write] [--limit N] [--only NAME]
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'city_names_ar.json')
UA = 'madrid-live-names/1 (city names from Wikidata sitelinks)'
LANGLINKS = ('https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1&prop=langlinks&lllang=ar'
             '&titles=%s')
AR = re.compile(r'[\u0600-\u06FF]')


def get_json(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + 3 * i)
    raise last


def slug(name):
    return re.sub(r'[^a-z0-9]+', '-', (name or '').casefold()).strip('-')


THREE_SIXTY_FIVE = ('365scores was tried once for a city and does not carry one: the game payload '
                    '(web/game/?gameId=) prints the venue - id, Arabic stadium name, shortName, capacity, country - '
                    'and no city, and web/venues/ and web/stadiums/ answer 404. Measured 2026-12-11.')


def on_screen_cities(root):
    """The cities the served centre actually shows: its own rows plus the venue city of the matches it carries."""
    import glob
    try:
        with open(os.path.join(root, 'match_center.json'), encoding='utf-8') as fh:
            mc = json.load(fh)
    except (OSError, ValueError):
        return set()
    out = set()
    keys = set()
    for m in mc.get('matches') or []:
        keys.add(m.get('match_key'))
        for k in ('stadium_city', 'city'):
            v = m.get(k)
            if isinstance(v, str) and v.strip():
                out.add(v.strip())
    for path in glob.glob(os.path.join(root, 'match_details', '*.json')):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if doc.get('match_key') not in keys:
            continue
        city = (doc.get('venue') or {}).get('city')
        if isinstance(city, str) and city.strip():
            out.add(city.strip())
    return out


def served_cities(root):
    """Every distinct city string in the served documents, with how many rows print it."""
    import glob
    seen = {}
    for path in glob.glob(os.path.join(root, 'match_details', '*.json')):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                city = node.get('city')
                if isinstance(city, str) and city.strip():
                    rec = seen.setdefault(city.strip(), {'rows': 0, 'has_arabic': 0})
                    rec['rows'] += 1
                    if node.get('city_ar'):
                        rec['has_arabic'] += 1
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    return seen


def arabic_titles(titles):
    """{english title -> arabic title} for up to 50 titles a request, plus the ones with no Arabic link.

    Asking Wikidata once per city cost 1.8 seconds a city and answered 429 half the time; the English Wikipedia
    answers fifty titles a request with the Arabic article linked to each, which is the same attestation.
    """
    out, missing = {}, {}
    titles = list(titles)
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        url = LANGLINKS % urllib.parse.quote('|'.join(chunk))
        try:
            d = get_json(url)
        except Exception as e:  # noqa: BLE001
            # 2026-12-11 (parent): a batch that fails as a whole must be split, or the failure looks like absence.
            # A 429 on one request marked fifty cities "no Arabic article", and four of them had one all along -
            # the tool reported a source gap that was its own. Halve the chunk until a request answers or holds a
            # single title, and only then record the failure against that title.
            if len(chunk) > 1:
                half = len(chunk) // 2
                sub_out, sub_missing = arabic_titles(chunk[:half] + chunk[half:])
                out.update(sub_out)
                missing.update(sub_missing)
            else:
                missing[chunk[0]] = 'the English Wikipedia lookup failed for this one title (%r)' % (e,)
            continue
        q = d.get('query') or {}
        norm = {}
        for n in q.get('normalized') or []:
            norm[n.get('to')] = n.get('from')
        for n in q.get('redirects') or []:
            norm[n.get('to')] = norm.get(n.get('from'), n.get('from'))
        for page in (q.get('pages') or {}).values():
            title = page.get('title')
            asked = norm.get(title, title)
            links = page.get('langlinks') or []
            ar = next((l.get('*') or l.get('title') for l in links if (l.get('lang') or '') == 'ar'), None)
            if ar and AR.search(ar):
                out[asked] = ar
            else:
                missing[asked] = ('no English Wikipedia article is titled %r' % title
                                  if page.get('missing') is not None else
                                  '%r has an English article and no Arabic one linked to it' % title)
    return out, missing


def article_for(city):
    """(arabic title, evidence, None) or (None, None, reason). The link is the attestation."""
    tries = [city]
    head = city.split(',')[0].strip()
    if head and head != city:
        tries.append(head)
    reasons = []
    for title in tries:
        try:
            d = get_json(WIKIDATA % urllib.parse.quote(title))
        except Exception as e:  # noqa: BLE001
            reasons.append('the Wikidata lookup for %r failed (%r)' % (title, e))
            continue
        ents = d.get('entities') or {}
        ent = next(iter(ents.values()), None) if ents else None
        if not ent or ent.get('missing') is not None:
            reasons.append('no English Wikipedia article is titled %r' % title)
            continue
        link = ((ent.get('sitelinks') or {}).get('arwiki') or {}).get('title')
        if not link:
            reasons.append('%r has an English article and no Arabic one linked to it' % title)
            continue
        if not AR.search(link):
            reasons.append('%r is linked to the Arabic article %r, which is not an Arabic title' % (title, link))
            continue
        desc = ((ent.get('descriptions') or {}).get('en') or {}).get('value')
        return link, {'matched_enwiki': title, 'wikidata_id': ent.get('id'), 'enwiki_description': desc}, None
    return None, None, '; '.join(reasons[-2:]) or 'no English Wikipedia article answers for this city'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--only', default='')
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    try:
        with open(OUT, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        doc = {'schema': 'city-names-ar/2', 'block': 'city_names_ar', 'rows': [], 'reasons': {}}
    rows = {r['from']: r for r in doc.get('rows') or []}
    reasons = dict(doc.get('reasons') or {})
    cities = served_cities(root)

    todo = [c for c in sorted(cities) if c not in rows and (not a.only or c == a.only)]
    if a.limit:
        todo = todo[:a.limit]
    candidates = []
    for city in todo:
        candidates.append(city)
        head = city.split(',')[0].strip()
        if head and head != city:
            candidates.append(head)
    found, missing = arabic_titles(candidates)
    added = 0
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for city in todo:
        head = city.split(',')[0].strip()
        title = found.get(city) or (found.get(head) if head and head != city else None)
        if title:
            rows[city] = {'id': slug(city), 'from': city, 'to': title,
                          'source_url': 'https://ar.wikipedia.org/wiki/%s' % urllib.parse.quote(title.replace(' ', '_')),
                          'read_at_utc': now,
                          'note': ('the Arabic Wikipedia article the English article for this city links to; its '
                                   'title is the name the page gives it'),
                          'evidence': {'matched_enwiki': city if city in found else head}}
            reasons.pop(city, None)
            added += 1
        else:
            # 2026-12-11: prefer the reason for the name the world actually knows (the part before the comma)
            # over the reason for the whole label. 'no article is titled "Cleethorpes, North East Lincolns"' says
            # the lookup failed on a truncated label, not that the town has no Arabic; the second try answered that.
            head_why = missing.get(head) if head and head != city else None
            why = head_why or missing.get(city) or 'no English Wikipedia article answers for this city'
            if head_why and city in missing and missing[city] != head_why:
                why = '%s; the whole label %r was asked too: %s' % (head_why, city, missing[city])
            reasons[city] = {'reason': why, 'rows': cities[city]['rows'], 'at': now,
                             'tried_365scores': THREE_SIXTY_FIVE}

    out = {'schema': 'city-names-ar/2',
           'block': 'city_names_ar',
           'note': ('Key is the city string the served documents print, because no layer of this repo carries a '
                    'city id; `id` is a slug of that string so a row can be named. `to` is the title of the Arabic '
                    'Wikipedia article Wikidata links to the English article for the same city. Nothing is '
                    'transliterated and nothing is guessed: a city with no such link is listed in `reasons` with '
                    'the reason that was measured, and its rows publish no Arabic.'),
           'counts': {},
           'sources_tried': {'arabic_wikipedia_via_enwiki_langlinks': 'the attestation a row uses',
                             '365scores': THREE_SIXTY_FIVE},
           'rows': [rows[k] for k in sorted(rows)],
           'reasons': {k: reasons[k] for k in sorted(reasons)}}
    screen = on_screen_cities(root)
    without = [c for c in cities if not any(r['from'] == c for r in out['rows'])]
    out['counts'] = {'cities_in_served_documents': len(cities),
                     'cities_with_arabic_in_the_table': len(out['rows']),
                     'cities_without_arabic': len(without),
                     'cities_with_a_written_reason': len([c for c in without if c in out['reasons']]),
                     'cities_arabic_guessed': 0,
                     'cities_on_screen': len(screen),
                     'cities_on_screen_with_arabic': len([c for c in screen
                                                          if any(r['from'] == c for r in out['rows'])]),
                     'cities_on_screen_without_arabic': len([c for c in screen
                                                             if not any(r['from'] == c for r in out['rows'])]),
                     'rows_printing_a_city': sum(v['rows'] for v in cities.values())}
    print('cities %(cities_in_served_documents)d | table %(cities_with_arabic_in_the_table)d | '
          'without arabic %(cities_without_arabic)d | with a written reason %(cities_with_a_written_reason)d | '
          'guessed %(cities_arabic_guessed)d' % out['counts'])
    print('added this run: %d' % added)
    if not a.write:
        print('report only (pass --write to write %s)' % os.path.relpath(OUT, ROOT))
        return 0
    with open(OUT + '.tmp', 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(OUT + '.tmp', OUT)
    print('written', os.path.relpath(OUT, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
