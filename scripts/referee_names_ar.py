#!/usr/bin/env python3
"""The Arabic referee name, from the 365 game's own two fields, and a written reason for every row without one.

Owner 2026-12-15 10:34 Cairo (parent): the 154 rows the coverage counted as missing a referee all had a Latin name
published in `referee.name_latin` and not one of them had `name_ar`. So the gap was never "no referee": it was no
Arabic. Two things are wrong on those rows and they are different defects:

  - the Latin name on 112 of them was read off a host the owner excludes, so `_referee_name_is_publishable` refuses
    it and the block counts as `missing` - a defect - while the row says nothing about why. The Latin spelling this
    source can publish is the one 365 prints as `nameForURL`, which is a permitted read and has to say so in
    `provenance` instead of the FotMob page it used to name;
  - the Arabic this source prints is `officials[0].name`, and a row that never took it kept no reason for not
    having it. `state_a_reason_where_none_was_written` skips a block that holds anything, and these blocks hold an
    unusable Latin name, so they fall between the two passes and land in the index as "no written reason".

The rule here is the builder's rule, not a new one: the field is decided by the script the source wrote (Arabic
under `name` goes to `name_ar`, a Latin slug under `nameForURL` goes to `name_latin`), a value is never copied from
one field to another, and a row that ends up with no Arabic says which source was asked and what it answered.

Nothing here invents a spelling. The curated table (`data/referee_names_ar.json`) is the one place a transliteration
is allowed, and it says on the entry that it is a transliteration.
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(ROOT, 'data', 'referee_names_ar.json')
DETAILS = os.path.join(ROOT, 'match_details')

ARABIC = re.compile(r'[\u0600-\u06FF]')
S_365 = '365scores game endpoint'
S_TABLE = 'data/referee_names_ar.json (curated referee Arabic table)'

# The three answers a row with no Arabic may give, and no fourth. The first two are the builder's own words
# (`REFEREE_ABSENT_NOT_READ`, `REFEREE_ABSENT_READ_NONE`); the third is the one this pass needs: the source was read
# and named a referee in a script that is not Arabic, so the row has a name a reader can use in Latin and no Arabic.
NO_ARABIC_LATIN_ONLY = 'source_named_a_referee_in_latin_only'
NO_ARABIC_READ_NONE = 'source_read_none_named_one'
NO_ARABIC_NOT_READ = 'source_not_read'


def _key(name):
    """A name folded to the key the curated table is stored under: lower case, single spaces, no punctuation."""
    s = str(name or '').strip().casefold()
    s = re.sub(r'[.\u2019\']', '', s)
    return re.sub(r'\s+', ' ', s)


_TABLE_CACHE = {}


def load_table(path=TABLE):
    """The curated Arabic table, keyed so a published Latin name finds its entry.

    Read once per process: a build settles 1,332 documents and the table is the same file for every one of them.
    """
    if path in _TABLE_CACHE:
        return _TABLE_CACHE[path]
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        _TABLE_CACHE[path] = {}
        return {}
    entries = doc.get('entries') or {}
    _TABLE_CACHE[path] = {_key(k): v for k, v in entries.items() if isinstance(v, dict)}
    return _TABLE_CACHE[path]


def latin_from_name_for_url(slug):
    """The Latin spelling 365 prints as `nameForURL`, back in the shape of a name.

    365 writes the slug lower case with the accents dropped and the words joined by hyphens
    (`victor-manuel-rivas`), which is the same rule `build_competition_tables` reads it with. Hyphens are the word
    breaks; the accents are not recoverable from the slug and are not invented.
    """
    s = str(slug or '').strip()
    if not s:
        return None
    return ' '.join(part.capitalize() for part in s.replace('_', '-').split('-') if part)


def official_fields(official):
    """What one 365 `officials` row states, in the field each script belongs to."""
    if not isinstance(official, dict):
        return {'name_ar': None, 'name_latin': None}
    name = str(official.get('name') or '').strip()
    slug = str(official.get('nameForURL') or '').strip()
    out = {'name_ar': None, 'name_latin': None}
    if name and ARABIC.search(name):
        out['name_ar'] = name
    elif name and not slug:
        # A Latin name with no slug is still a name the source stated; it goes to the Latin field, never to the
        # Arabic one, and the Arabic stays empty with its reason.
        out['name_latin'] = name
    if slug:
        out['name_latin'] = latin_from_name_for_url(slug)
    return out


def _prov(source, url, read_at, **extra):
    out = {'source': source, 'source_url': url, 'read_at_utc': read_at}
    out.update(extra)
    return out


def _sentence_start(text):
    """Capitalise the first letter of a sentence without touching the rest.

    `str.capitalize()` lower-cases everything after the first character, and the first thing this sentence carries
    is a 365 url - `?appTypeId=` came out as `?apptypeid=` and the sentence no longer named the read it made.
    """
    text = str(text or '')
    return text[:1].upper() + text[1:]


def _asked(game_url, read_at):
    if game_url:
        return 'the 365 game %s read at %s' % (game_url, read_at or 'an unrecorded time')
    return 'no 365 game id was resolvable for this fixture'


def reason_for_no_arabic(doc, official=None, game_url=None, read_at=None):
    """The sentence a row with no Arabic carries, naming the source that was asked and what it answered."""
    fields = official_fields(official)
    if fields['name_latin']:
        return ('%s named this referee in Latin only ("%s") and states no Arabic for it'
                % (_sentence_start(_asked(game_url, read_at)), fields['name_latin']))
    if official is not None:
        return ('%s carried no official for this fixture, so no Arabic referee name exists to publish'
                % _sentence_start(_asked(game_url, read_at)))
    latin = str(((doc.get('referee') or {}).get('name_latin')) or '').strip()
    if latin:
        return ('the referee this row publishes in Latin ("%s") was read from a source this build may not publish '
                'and no read this cycle stated an Arabic name for it; %s'
                % (latin, _asked(game_url, read_at)))
    return ('no source read for this fixture stated a referee at all; %s' % _asked(game_url, read_at))


def settle(doc, official=None, game_url=None, read_at=None, table=None):
    """Give one document the best referee it can have, and a reason when that is not an Arabic name.

    Returns what happened, so a build can print the split instead of one total: `arabic_from_365`,
    `arabic_from_table`, `latin_from_365`, `reason_written`, `kept` or `nothing`.
    """
    if not isinstance(doc, dict):
        return 'nothing'
    table = load_table() if table is None else table
    ref = doc.get('referee')
    if not isinstance(ref, dict):
        ref = {}
    fields = official_fields(official)
    prov = dict(ref.get('provenance') or {})
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = doc['absent'] = {}
    action = 'kept'

    if fields['name_ar'] and not str(ref.get('name_ar') or '').strip():
        ref['name_ar'] = fields['name_ar']
        ref['name_ar_source'] = 'source'
        prov['name_ar'] = _prov(S_365, game_url, read_at)
        absent.pop('referee.name_ar', None)
        ref.pop('name_ar_absent', None)
        action = 'arabic_from_365'

    if fields['name_latin'] and not str(ref.get('name_latin') or '').strip():
        ref['name_latin'] = fields['name_latin']
        prov['name_latin'] = _prov(S_365 + ' (nameForURL)', game_url, read_at,
                                   stated_as='nameForURL')
        absent.pop('referee.name_latin', None)
        action = 'latin_from_365' if action == 'kept' else action

    # The curated table is not read here on purpose. It has its own pass in the builder (the
    # `data/referee_names_ar.json` block in `build_match_details_feed`), which decides what a transliteration may say
    # and on which rows; a second fill here would put a table spelling on a row that pass had already declined, and
    # the name would depend on which of the two ran first.

    if not str(ref.get('name_ar') or '').strip():
        sentence = reason_for_no_arabic(doc, official, game_url, read_at)
        # A sentence another pass already wrote stands: it is that pass's account of the same fact, and rewriting it
        # here would make the wording depend on which pass ran last. Only a row that says nothing gets this one.
        if not str(absent.get('referee.name_ar') or '').strip():
            absent['referee.name_ar'] = sentence
            if action == 'kept':
                action = 'reason_written'
        if not str(ref.get('name_ar_absent') or '').strip():
            ref['name_ar_absent'] = NO_ARABIC_LATIN_ONLY if str(ref.get('name_latin') or '').strip() else (
                NO_ARABIC_READ_NONE if (official is not None or game_url) else NO_ARABIC_NOT_READ)
        ref.setdefault('name_ar_absent_reason', sentence)

    if ref:
        if prov:
            ref['provenance'] = prov
        doc['referee'] = ref
    return action


def state_the_block(doc, table=None):
    """A row with no publishable referee says at block level which of the three facts is true.

    `coverage_missing_reasons` counts a block `missing` - the index's word for a defect of ours - when the block
    publishes nothing and the row says nothing about why. A block that carries a Latin name off a host this build
    may not publish is exactly that case: `state_a_reason_where_none_was_written` skips it because the block is
    not empty, and the referee pass only speaks when it finds something. This writes the block reason from the
    coverage entry the same build just computed, so the count has a fact behind it instead of a blank.
    """
    if not isinstance(doc, dict):
        return False
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = doc['absent'] = {}
    if str(absent.get('referee') or '').strip():
        return False
    ref = doc.get('referee')
    latin = str((ref or {}).get('name_latin') or '').strip()
    arabic = str((ref or {}).get('name_ar') or '').strip()
    if arabic:
        return False
    if latin:
        src = ((ref.get('provenance') or {}).get('name_latin') or {}).get('source_url')
        if src and src != 'not_permitted_source':
            return False
        absent['referee'] = NO_ARABIC_LATIN_ONLY
        # The token is what `coverage_missing_reasons` groups by, so it stays one word; the sentence a reader needs
        # rides in `absent_reason`, where the build already keeps the prose for a field's state.
        doc.setdefault('absent_reason', {})['referee'] = (
            'this row publishes a referee named in Latin (%s) and no Arabic name for him: the Latin spelling came '
            'from a source this build may not publish and no read stated an Arabic one' % latin)
        return True
    cov = (doc.get('coverage') or {}).get('referee') or {}
    absent['referee'] = NO_ARABIC_NOT_READ if cov.get('not_read') else NO_ARABIC_READ_NONE
    doc.setdefault('absent_reason', {})['referee'] = (
        'no source read for this fixture stated a referee'
        if absent['referee'] == NO_ARABIC_READ_NONE else
        'no source for this field was read for this fixture')
    return True


def settle_a_file(path, table=None, official=None, game_url=None, read_at=None, write=False):
    """One document on disk, settled. Returns (action, wrote)."""
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    action = settle(doc, official=official, game_url=game_url, read_at=read_at, table=table)
    st = state_the_block(doc, table)
    if write and (action != 'kept' or st):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        return action, True
    return action, False


def main(argv=None):
    ap = argparse.ArgumentParser(description='Arabic referee names, with a written reason for every row without one.')
    ap.add_argument('--dir', default=DETAILS, help='the match_details directory to walk')
    ap.add_argument('--write', action='store_true', help='write the documents (default: measure only)')
    args = ap.parse_args(argv)
    table = load_table()
    counts = {}
    rows = 0
    for path in sorted(glob.glob(os.path.join(args.dir, '*.json'))):
        if os.path.basename(path) == 'index.json':
            continue
        rows += 1
        action, _ = settle_a_file(path, table=table, write=args.write)
        counts[action] = counts.get(action, 0) + 1
    print('referee_names_ar: %d document(s) walked in %s' % (rows, os.path.relpath(args.dir, ROOT)))
    for k in sorted(counts):
        print('  %-18s %d' % (k, counts[k]))
    print('  table entries     %d' % len(table))
    return 0


if __name__ == '__main__':
    sys.exit(main())
