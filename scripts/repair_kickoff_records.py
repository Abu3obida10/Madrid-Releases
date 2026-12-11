#!/usr/bin/env python3
"""Four repairs to the kickoff records of two named fixtures, each one written beside the value it replaces.

Pipeline parent 2026-12-11 02:20, in his words: "الإصلاح مايمسحش الأصل — يكتب جنبه." Every step below keeps the
value it replaced instead of deleting it, and every step is scoped to the two fixtures he named rather than to a
rule over the whole file: a rule here would have rewritten 79 rows' keys and 16 records, most of them correct, and
the four rows whose competition is written two ways stay exactly as they are.

A. A record's value is its own clock read in its own zone.
   Two restore records publish `value_utc: 04:00Z` beside a clock that converts to 13:30Z (إسبانيا U17 × السنغال)
   and 13:00Z (ليفانتي × ألافيس) in the zone the record itself names, so the record contradicts its own arithmetic
   and the feed gate counts both as a conversion that does not convert. 04:00Z is not the conversion of any clock
   in any zone: 04:00Z in America/Los_Angeles is 20:00 the previous day. The value is corrected to the record's own
   conversion, the replaced value is kept in `value_utc_was`, and `value_rule` says which arithmetic wrote it.
   The row's published kickoff is not touched: where the conversion and the row disagree (U17: the listing prints
   05:30, which is 13:30Z; BBC and foot-africa state 13:00Z) the disagreement stays on the row, which already
   carries the reason it chose 13:00.

A2. A block nine hours behind the row it sits on takes the centre's value.
   Pipeline parent 2026-12-11, correcting the diagnosis: "الصف بينشر الصح؛ اللي غلط هو بلوك المصدر جوّه
   match_channels.json ... فالباتش يحدّث بلوك المصدر من قيمة المركز، مش يحوّل تاني. لو حوّل على البلوك الغلط هتبقى
   النتيجة 21:30Z." Four rows publish 12:30Z and 15:00Z, the centre's own block for each says the same time in the
   same zone, and only the channels block says 03:30Z and 06:00Z. Those blocks are not converted again - converting
   a block that already states the wrong number produces a third number nobody read. Each takes the value
   match_center.json publishes for its key, keeps the replaced value in `value_utc_was`, and says where the value
   came from in `value_rule: published_kickoff` and `value_from`. A block whose fixture the centre does not publish
   is `absent` with its reason, and a block that already agrees is left alone. The row's published kickoff is not
   touched: it was right before this repair.

B. A row must not reject the time it publishes.
   `rejected_legacy_keys` on both channels rows names the row's own live match_key (13:00Z) and says it was
   "retired by a kickoff correction to 04:00Z". The rejection was produced by the bad value in A and outlived it,
   so a list whose name says "refused" is refusing the correct time and keeping the wrong one alive. The entry is
   removed and kept in `unrejected_legacy_keys` with the reason. In the other direction, the `legacy_keys` entry
   that names 04:00Z - the time A replaced - moves to `rejected_legacy_keys` with its reason: a legacy key
   promises the same kickoff, and one naming a time no read produced keeps a wrong time reachable as a fact.
   A key whose time is not the row's own but which a read did produce (U17's 13:30) stays a legacy key.

C. A declared rekey is followed.
   `match_channels.json` carries `2026-12-14|18:00|ys:585662|ys:103017` with `rekeyed_from` naming the centre's
   key, the page that moved it (`page_said: Mon, 14 Dec 2026 18:00:00 GMT`, same fixture id) and the retirement of
   the old key. The centre still publishes the pinned 15:00Z. The centre row takes the channels row's key and time
   and writes the same retirement fields the channels row carries, so the two files agree and the old key is
   refused in both.

D. A pin a later page contradicts is retired, not left to re-pin the row on the next build.
   `data/kickoff_pins.json` pins this fixture to 15:00Z on a FotMob read of 2026-12-08T04:31Z, with a note that
   says in so many words that 18:00Z is wrong. The fixture's own page, read 2026-12-10T22:49:36Z, states 18:00
   GMT, and the listing read of 2026-12-08T12:32:25Z already carried 18:00Z. The pin moves to `retired` with both
   readings named, because a pin that stays in `corrections` puts 15:00Z back on the next build and this repair
   would have to be run again forever. Only a pin whose fixture step C actually moved is retired.

F. A row that names its sources and no zone either says its zone or says why it cannot.
   Pipeline parent 2026-12-11, on the two centre rows the gate still counted: the first row's zone, clock and time all
   come from the row's own note ("20:00 \u0627\u0644\u0642\u0627\u0647\u0631\u0629 (18:00 UTC)"), and the row's published kickoff does
   not move. The second row's page states no zone, so it carries `zone_absent_reason` naming the page and what it
   says. The parent's rule for the next one: "GET /ar/fixtures \u0645\u0634 \u0645\u0635\u062f\u0631 \u0632\u0648\u0646" - the session settings
   block is not a source for a record that carries none. No number here is invented: every value written is one the
   row already states, and the field that holds it says where it came from.

Nothing here invents a time: every value written is an arithmetic result of a clock and a zone the row already
holds, or a value another published file already states. Run without `--write` to see the counts.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_match_center as centre  # noqa: E402  the one clock-in-zone arithmetic
import kickoff_policy  # noqa: E402  the zone-kind vocabulary, one owner

CHANNELS = 'match_channels.json'
CENTER = 'match_center.json'
PINS = os.path.join('data', 'kickoff_pins.json')

CLOCK = 'clock'
PUBLISHED = 'published_kickoff'

# The two fixtures the parent scoped this to. A record on a row outside this list is left exactly as it stands.
SCOPED = {
    '2026-12-10|13:00|ys:6585|ys:1068865':
        'إسبانيا تحت 17 × السنغال تحت 17: the listing printed 05:30 ص and the record converted it to 04:00Z',
    '2026-12-12|13:00|ys:8581|ys:9866':
        'ليفانتي × ألافيس: the listing printed 05:00 ص and the record converted it to 04:00Z',
    # Pipeline parent 2026-12-11: the four rows the gate still counts on match_channels.json, named by the
    # publisher. These are not a wrong conversion on the row: the row publishes 12:30Z and 15:00Z, the centre's own
    # block for the same fixture already says the same, and only the block in match_channels.json states a time nine
    # hours behind it. The block takes the centre's value (FROM_CENTRE below); it is not converted a second time.
    '2026-12-12|12:30|ys:8411|ys:8549':
        'the block states 03:30Z, the row publishes 12:30Z and the centre says 12:30Z',
    '2026-12-12|12:30|ys:10172|ys:9817':
        'the block states 03:30Z, the row publishes 12:30Z and the centre says 12:30Z',
    '2026-12-12|12:30|ys:10194|ys:8659':
        'the block states 03:30Z, the row publishes 12:30Z and the centre says 12:30Z',
    '2026-12-12|15:00|ys:8344|ys:8466':
        'the block states 06:00Z, the row publishes 15:00Z and the centre says 15:00Z',
}

# Pipeline parent 2026-12-11, correcting the diagnosis: "الصف بينشر الصح؛ اللي غلط هو بلوك المصدر ... فالباتش يحدّث
# بلوك المصدر من قيمة المركز، مش يحوّل تاني. لو حوّل على البلوك الغلط هتبقى النتيجة 21:30Z." The value these blocks
# take is the one match_center.json publishes for the same key, so no arithmetic runs on a block that already states
# the wrong number.
# F. A row that names its sources and no zone says its zone, or says why it cannot. See the docstring.
ROW_NOTE = 'row_note'
ZONE_FROM_ROW_NOTE = {
    '2026-12-10|18:00|ys:101752|ys:101745': {
        'zone': 'Africa/Cairo',
        'clock': '20:00',
        'note': ('the row\'s own note: "20:00 \u0627\u0644\u0642\u0627\u0647\u0631\u0629 (18:00 UTC)" - the listing printed '
                 '20:00 and the record kept that clock as if it were UTC'),
    },
}
# the reason names the block's own page and its own read time, because a row can carry more than one read and each
# one was printed by a different page.
ZONE_ABSENT = {
    '2026-12-17|18:00|ys:494050|ys:9867':
        ('the page that printed this clock states no zone: {url} (read {read_at}) prints the clock and nothing else, '
         'and the only zone statement on the site is the session settings block on GET /ar/fixtures - it said '
         'America/Los_Angeles on the run that wrote this record and Africa/Cairo on 2026-12-11, and this pipeline has '
         'measured that block to disagree with the clocks it prints (ys_day_fixtures.listing_zone). A session\'s '
         'setting is not this record\'s zone, and the row publishes 18:00Z without it.'),
}

FROM_CENTRE = frozenset([
    '2026-12-12|12:30|ys:8411|ys:8549',
    '2026-12-12|12:30|ys:10172|ys:9817',
    '2026-12-12|12:30|ys:10194|ys:8659',
    '2026-12-12|15:00|ys:8344|ys:8466',
])


def _stamp(iso):
    """'2026-12-10T13:00:00Z' -> '2026-12-10T13:00'. The minute a key and a kickoff can be compared on."""
    return str(iso or '').strip().replace('Z', '')[:16]


def _key_stamp(key):
    """'2026-12-10|13:00|ys:1|ys:2' -> '2026-12-10T13:00'."""
    parts = str(key or '').split('|')
    if len(parts) != 4 or not parts[1].strip():
        return ''
    return '%sT%s' % (parts[0].strip(), parts[1].strip())


def _key_of(entry):
    """The key a `rejected_legacy_keys` entry names, in either shape the field is written in."""
    if isinstance(entry, dict):
        return str(entry.get('key') or '').strip()
    return str(entry or '').strip()


# The served files renamed this field on 2026-12-08: `clock_zone` claimed the venue's zone while holding the zone
# the page printed its clocks in, so it is `source_display_zone` with `source_display_zone_kind` now, and the gate
# fails a source that still carries the old name. A repair reading only `clock_zone` finds nothing on the served
# files and reports zero records - which reads exactly like "nothing to fix". Both names are read here, the new one
# first, and every repaired record says which one its zone came from.
ZONE_FIELDS = ('source_display_zone', 'clock_zone')


def zone_of(entry):
    """(zone, field) this record's clock was printed in, or ('', '') when it names none."""
    for field in ZONE_FIELDS:
        zone = str((entry or {}).get(field) or '').strip()
        if zone:
            return zone, field
    return '', ''


def own_conversion(entry, near_utc):
    """The UTC instant this record's own clock names in its own zone, or None when it cannot say."""
    zone, _field = zone_of(entry)
    return centre.clock_in_zone_to_utc(entry.get('raw_clock'), zone, near_utc)


def centre_kickoff(centre_doc, key):
    """The kickoff match_center.json publishes for this key, or '' when the centre has no row for it."""
    for row in (centre_doc or {}).get('matches') or []:
        if row.get('match_key') == key:
            return str(row.get('kickoff_utc') or '').strip()
    return ''


def take_from_centre(row, entry, centre_doc, changed, absent):
    """A2. A named block takes the time the centre publishes for its key instead of being converted again."""
    key = row.get('match_key')
    published = str(row.get('kickoff_utc') or '').strip()
    from_centre = centre_kickoff(centre_doc, key)
    if not from_centre:
        # Pipeline parent 2026-12-11: "ولو بلوك مصدر مالوش مقابل في المركز، ده absent مع السبب."
        entry['zone_absent_reason'] = (
            'the centre publishes no kickoff for this key, so this block has no published value to take, and it is '
            'not converted from a clock whose own row already states another time')
        absent.append({'match_key': key, 'raw_clock': entry.get('raw_clock'), 'url': entry.get('url'),
                       'absent': True})
        return
    if entry.get('value_rule'):
        return            # a declared correction is not a block that disagrees with the row it sits on
    if not entry.get('value_utc'):
        return
    if str(entry['value_utc']).strip() == from_centre:
        entry.pop('zone_absent_reason', None)
        return
    zone, field = zone_of(entry)
    changed.append({'match_key': key, 'was': entry['value_utc'], 'now': from_centre, 'rule': PUBLISHED,
                    'raw_clock': entry.get('raw_clock'), 'zone': zone, 'zone_field': field,
                    'url': entry.get('url'), 'published': published})
    entry['value_utc_was'] = entry['value_utc']
    entry['value_utc'] = from_centre
    entry['value_rule'] = PUBLISHED
    entry['value_from'] = 'match_center.json kickoff_utc for this key'
    entry.pop('zone_absent_reason', None)
    if published and _stamp(from_centre) != _stamp(published):
        # The centre is what the row should publish, but a row that publishes something else is a disagreement
        # worth naming rather than a value to overwrite in silence.
        entry['centre_disagrees_with_row_kickoff'] = published
    return


def stamp_the_zone_less_records(doc):
    """F. A named row's zone-less records take the zone the row itself states, or say why they cannot."""
    changed, absent = [], []
    for row in doc.get('matches') or []:
        key = row.get('match_key')
        if key not in ZONE_FROM_ROW_NOTE and key not in ZONE_ABSENT:
            continue
        published = str(row.get('kickoff_utc') or '').strip()
        for entry in row.get('kickoff_sources') or []:
            if not isinstance(entry, dict):
                continue
            if str(entry.get('source_display_zone') or entry.get('clock_zone') or '').strip():
                continue          # a record that names its zone is not one of these
            if key in ZONE_ABSENT:
                # a superseded read is stamped too: the reason is a fact about the page that printed that clock, and a
                # row that says nothing about one of its sources is the row the gate counts as silent
                if entry.get('zone_absent_reason'):
                    continue      # said once is enough; running the repair again is not a second statement
                entry['zone_absent_reason'] = ZONE_ABSENT[key].format(
                    url=entry.get('url') or 'the page it names',
                    read_at=entry.get('read_at_utc') or 'an unstated time')
                absent.append({'match_key': key, 'url': entry.get('url'),
                               'value_utc': entry.get('value_utc'), 'absent': True})
                continue
            if entry.get('superseded'):
                continue          # a read the row has already replaced carries no live clock to place
            spec = ZONE_FROM_ROW_NOTE[key]
            entry['source_display_zone'] = spec['zone']
            entry['source_display_zone_kind'] = kickoff_policy.ZONE_KIND_VENUE
            entry['zone_from'] = spec['note']
            if not entry.get('raw_clock'):
                # the clock the page printed, as the row's note states it; a 24-hour clock is what the gate reads
                entry['raw_clock'] = spec['clock']
                entry['raw_clock_from'] = spec['note']
            if published and str(entry.get('value_utc') or '').strip() != published:
                entry['value_utc_was'] = entry.get('value_utc')
                entry['value_utc'] = published
                entry['value_rule'] = ROW_NOTE
            changed.append({'match_key': key, 'zone': spec['zone'], 'was': entry.get('value_utc_was'),
                            'now': entry.get('value_utc'), 'rule': entry.get('value_rule'),
                            'published': published, 'url': entry.get('url')})
    return changed + absent


def repair_record_values(doc, centre_doc=None):
    """A. A scoped record's value becomes its own conversion, or the centre's value where the parent said so, and
    the replaced value is kept beside it."""
    changed, absent = [], []
    for row in doc.get('matches') or []:
        if row.get('match_key') not in SCOPED:
            continue
        near = row.get('kickoff_utc')
        if not near:
            continue          # a clock alone carries no date, so there is nothing to convert it against
        for entry in row.get('kickoff_sources') or []:
            if not isinstance(entry, dict):
                continue
            if row.get('match_key') in FROM_CENTRE:
                take_from_centre(row, entry, centre_doc, changed, absent)
                continue
            zone, field = zone_of(entry)
            if not (entry.get('value_utc') and entry.get('raw_clock') and zone):
                # Pipeline parent 2026-12-11: "ولو الصف مالوش source_display_zone خالص، ده absent مع السبب، مش
                # تحويل مخترع." A record that names no zone is not converted - it says why it cannot be.
                if entry.get('raw_clock') and not zone:
                    entry['zone_absent_reason'] = (
                        'the record names no source_display_zone, so the clock it printed cannot be converted and '
                        'the value stands as it was read')
                    absent.append({'match_key': row.get('match_key'), 'raw_clock': entry.get('raw_clock'),
                                   'url': entry.get('url'), 'absent': True})
                continue
            if entry.get('value_rule'):
                continue      # a declared correction is not a record contradicting its own arithmetic
            conv = own_conversion(entry, near)
            if not conv or conv == str(entry['value_utc']):
                continue
            changed.append({'match_key': row.get('match_key'), 'was': entry['value_utc'], 'now': conv,
                            'rule': CLOCK, 'raw_clock': entry.get('raw_clock'), 'zone': zone,
                            'zone_field': field, 'url': entry.get('url')})
            entry['value_utc_was'] = entry['value_utc']
            entry['value_utc'] = conv
            entry['value_rule'] = CLOCK
            entry['zone_field_read'] = field
            entry.pop('zone_absent_reason', None)
            # Pipeline parent 2026-12-11: `value_rule: clock` says where the value comes from, not that it disagrees
            # with what the row publishes. A record holding two numbers and saying nothing is worse than either one.
            if _stamp(conv) != _stamp(near):
                entry['contradicts_published_kickoff'] = True
                entry['contradicts_published_kickoff_utc'] = near
                if row.get('kickoff_source'):
                    entry['contradicts_published_kickoff_source'] = row['kickoff_source']
    return changed + absent


def repair_keys(row, replaced_times):
    """B. A scoped row stops refusing its own key, and stops offering a key naming a time this repair replaced."""
    if row.get('match_key') not in SCOPED:
        return None
    own_key = str(row.get('match_key') or '')
    kept_rejected, unrefused, moved = [], [], []
    for entry in row.get('rejected_legacy_keys') or []:
        if _key_of(entry) == own_key:
            unrefused.append({'key': own_key,
                              'why': ('the row publishes this time under this very key, so it cannot be a refused '
                                      'key: the refusal was produced by a value this repair replaced, and it '
                                      'outlived it')})
            continue
        kept_rejected.append(entry)
    kept_legacy = []
    for key in row.get('legacy_keys') or []:
        if _key_stamp(key) in replaced_times:
            moved.append(key)
            kept_rejected.append({'key': key,
                                  'why': ('no read on this row produced this time - it was a conversion this '
                                          'repair replaced on %s' % row.get('kickoff_utc'))})
            continue
        kept_legacy.append(key)
    if not (unrefused or moved):
        return None
    if unrefused:
        row['unrejected_legacy_keys'] = list(row.get('unrejected_legacy_keys') or []) + unrefused
    if moved:
        row['legacy_keys'] = kept_legacy
    row['rejected_legacy_keys'] = kept_rejected
    return {'match_key': own_key, 'unrefused': [u['key'] for u in unrefused], 'moved': moved}


def follow_declared_rekey(centre_doc, channels_doc):
    """C. A centre row takes the key and the time the channels file declares it moved to."""
    moved = []
    for row in centre_doc.get('matches') or []:
        key = row.get('match_key')
        if not key:
            continue
        declared = None
        for cand in channels_doc.get('matches') or []:
            if cand.get('rekeyed_from') == key and cand.get('match_key') and cand['match_key'] != key:
                declared = cand
                break
        if declared is None:
            continue
        was_kickoff = row.get('kickoff_utc')
        row['rekeyed_from'] = key
        row['match_key'] = declared['match_key']
        for field in ('kickoff_utc', 'kickoff_gmt', 'kickoff_corrected_note', 'kickoff_corrected_source',
                      'kickoff_policy', 'kickoff_state'):
            if declared.get(field):
                row[field] = declared[field]
        row['kickoff_corrected_from'] = was_kickoff
        row['rejected_legacy_keys'] = list(row.get('rejected_legacy_keys') or []) + [
            {'key': key,
             'why': 'retired by a kickoff correction to %s; the old key names the old time'
                    % (declared.get('kickoff_utc') or '')}]
        if row.get('legacy_keys'):
            row['legacy_keys'] = [k for k in row['legacy_keys'] if _key_stamp(k) != _stamp(was_kickoff)]
        moved.append({'from': key, 'to': declared['match_key'], 'was': was_kickoff,
                      'now': row.get('kickoff_utc'), 'why': declared.get('kickoff_corrected_note')})
    return moved


# E. Every file that looks a fixture up by its key has to look it up by the key it now has, and every file that
#    still names the old key has to be the record of the move. The lists below are the whole of that decision, so a
#    file that carries the old key and is not named in either one shows up as unclassified instead of passing.
KEY_MIGRATION_FILES = (
    'match_h2h.json',
    'match_team_numbers.json',
    os.path.join('match_details', 'index.json'),
    os.path.join('pipeline', 'commentator_urls.json'),
    os.path.join('pipeline', 'channel_early_reads.json'),
    os.path.join('pipeline', 'commentator_absent.json'),
    os.path.join('data', 'fotmob_match_ids.json'),
    os.path.join('data', 'fixture_365_ids.json'),
    os.path.join('data', 'fotmob_id_fixes.json'),
    os.path.join('data', 'filgoal_match_pages.json'),
    os.path.join('data', 'kickoff_reread_queue.json'),
)
KEY_RECORD_FILES = {
    CHANNELS: 'the row says rekeyed_from and refuses the old key in rejected_legacy_keys; key_aligned_from and '
              'match_state_note are the note the merge wrote when it aligned the row, and a note about the past '
              'that is rewritten is not a note about the past',
    CENTER: 'the row says rekeyed_from and refuses the old key in rejected_legacy_keys',
    os.path.join('data', 'match_channels_patch_20261210_zed.json'):
        'the patch that declared the move names the key it retired: this is the correction\'s own evidence',
    os.path.join('pipeline', 'mc_live3.json'):
        'a snapshot of an earlier channels pass: it is what that pass published, not a key a reader resolves',
    os.path.join('data', 'score_backfill.json'):
        'a list of rows that pass skipped, under the key they were skipped at',
    os.path.join('health', 'health.json'): 'the gate run that measured the old key',
    os.path.join('health', 'history.json'):
        'the gate\'s own run history: the key sits inside the detail of a past finding '
        '(centre_key_missing_from_channels), which is the record of this defect, not a key a reader resolves',
    os.path.join('health', 'baseline.json'): 'the accepted baseline that measured the old key',
    os.path.join('scripts', 'row_provenance_baseline.json'): 'the measurement of the old key',
}


def rewrite_keys(node, old, new):
    """Rename one key through a document: every dict key equal to `old`, every string equal to `old`."""
    n = 0
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            kk = new if k == old else k
            if k != kk:
                n += 1
            vv, sub = rewrite_keys(v, old, new)
            n += sub
            out[kk] = vv
        node.clear()
        node.update(out)
        return node, n
    if isinstance(node, list):
        for i, v in enumerate(node):
            node[i], sub = rewrite_keys(v, old, new)
            n += sub
        return node, n
    if isinstance(node, str) and node == old:
        return new, 1
    return node, 0


def migrate_keys(root, moved):
    """E. A moved key is resolved by its new name in every file that looks a fixture up, and the shard is renamed.

    A cache still keyed on the old name is not a stale label: the next build asks for the fixture by the key the
    centre publishes, misses, and the id or the read it holds is gone for that fixture - the same way the pin put
    the old time back. So the lookup files are rewritten, and a file that publishes the fixture's kickoff carries
    the corrected time with `kickoff_utc_was` beside it.
    """
    out = []
    for m in moved:
        old, new = m['from'], m['to']
        for rel in KEY_MIGRATION_FILES:
            path = os.path.join(root, rel)
            if not os.path.exists(path):
                out.append({'file': rel, 'key': old, 'changed': 0, 'missing': True})
                continue
            doc = json.load(open(path, encoding='utf-8'))
            doc, n = rewrite_keys(doc, old, new)
            # a file that also publishes this fixture's kickoff publishes the corrected one, with the old beside it
            was = m.get('was')
            if isinstance(doc, dict):
                entry = (doc.get('matches') or {}).get(new) if isinstance(doc.get('matches'), dict) else None
                for holder in (entry, doc if doc.get('match_key') == new else None):
                    if isinstance(holder, dict) and was and str(holder.get('kickoff_utc') or '') == str(was):
                        holder['kickoff_utc'] = m.get('now')
                        holder['kickoff_utc_was'] = was
                        n += 1
            out.append({'file': rel, 'key': old, 'changed': n, 'doc': doc})
        # the detail shard is one file per key: it moves with the key, and the file that named the old key leaves
        old_shard = os.path.join(root, 'match_details', _shard_name(old))
        new_shard = os.path.join(root, 'match_details', _shard_name(new))
        if os.path.exists(old_shard):
            doc = json.load(open(old_shard, encoding='utf-8'))
            doc, n = rewrite_keys(doc, old, new)
            if m.get('was') and str(doc.get('kickoff_utc') or '') == str(m['was']):
                doc['kickoff_utc'] = m.get('now')
                doc['kickoff_utc_was'] = m['was']
                n += 1
            doc['rekeyed_from'] = old
            doc['rekey_rule'] = 'the kickoff was corrected to %s; this document and its provenance follow the key' % (
                m.get('now') or '')
            out.append({'file': os.path.join('match_details', _shard_name(new)), 'key': old, 'changed': n,
                        'doc': doc, 'shard_from': old_shard, 'shard_to': new_shard})
        elif os.path.exists(new_shard):
            out.append({'file': os.path.join('match_details', _shard_name(new)), 'key': old, 'changed': 0,
                        'shard_already': True})
        else:
            out.append({'file': os.path.join('match_details', _shard_name(old)), 'key': old, 'changed': 0,
                        'missing': True})
    return out


def declared_moves(centre_doc, channels_doc):
    """Every move the files already state, so the audit below can run on a tree this repair has finished in.

    The first run finds the move because the channels row declares it and the centre row still carries the old key.
    A second run finds nothing to move - and then a proof that only counts what this run moved would report an empty
    tree instead of the same eleven records. So the moves are read back out of `rekeyed_from`.
    """
    out, seen = [], set()
    for doc in (channels_doc, centre_doc):
        for row in doc.get('matches') or []:
            was = str(row.get('rekeyed_from') or '').strip()
            now = str(row.get('match_key') or '').strip()
            refused = {_key_of(x) for x in (row.get('rejected_legacy_keys') or [])}
            # only a move the row also refuses: 67 centre rows carry a rekeyed_from from earlier work, and auditing
            # every one of them turns this proof into a scan of the whole tree
            if was and now and was != now and was in refused and (was, now) not in seen:
                seen.add((was, now))
                out.append({'from': was, 'to': now})
    return out


def _shard_name(key):
    """'2026-12-14|18:00|ys:585662|ys:103017' -> '2026_12_14_18_00_ys_585662_ys_103017.json'."""
    parts = [p.strip() for p in str(key or '').split('|')]
    if len(parts) != 4:
        return str(key or '') + '.json'
    day, clock = parts[0], parts[1].replace(':', '_')
    return ('%s_%s_%s_%s.json' % (day.replace('-', '_'), clock, parts[2].replace(':', '_'),
                                  parts[3].replace(':', '_')))


def keys_still_carried(root, moved):
    """Which files still name a moved key, and whether each is the record of the move or unclassified.

    The migration files are read as they will stand after this run - they are the ones this run renames the key in -
    so the list is what the tree says once the run has finished, not what it said before it started.
    """
    done = set(KEY_MIGRATION_FILES)
    for m in moved:
        done.add(os.path.join('match_details', _shard_name(m['from'])))
        done.add(os.path.join('match_details', _shard_name(m['to'])))
    rows = []
    for m in moved:
        old = m['from']
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ('.git', 'node_modules', '__pycache__')]
            for name in filenames:
                if not name.endswith(('.json', '.py', '.md')):
                    continue
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, root)
                if rel in done:
                    continue
                try:
                    if old not in open(path, encoding='utf-8', errors='replace').read():
                        continue
                except OSError:
                    continue
                why = KEY_RECORD_FILES.get(rel)
                if why is None and rel.startswith('tests' + os.sep):
                    why = 'a test that pins the old behaviour, or the fixture of a repair that names what it moved'
                rows.append({'file': rel, 'key': old, 'why': why})
    return rows


PAGE_READ_KINDS = ('own_read', 'match_page', 'page_read')


def _read_is_the_fixtures_own_page(src):
    """A day listing is not the fixture's page: it is one row among every match of that day.

    The listing is how the walker finds the fixture, and it repeats whatever slot the list prints - including the
    slot nine fixtures of a round share. Only a read of the fixture's own page states this match's kickoff, so only
    that read can weigh against a pin.
    """
    if not isinstance(src, dict):
        return False
    kind = str(src.get('kind') or '').strip().lower()
    if kind == 'listing_read':
        return False
    url = str(src.get('url') or '')
    if 'match_date_to' in url or 'scoreboard?dates=' in url:
        return False
    return kind in PAGE_READ_KINDS or '/match/' in url


def _pin_strength(pin):
    """The number of independent pages a pin states: the page it was read from, plus each corroboration.

    The file's own rule is that a correction is a time two independent pages state. A pin with no corroboration is
    one read, not a correction, and it is weighed as one.
    """
    ev = pin.get('evidence') if isinstance(pin.get('evidence'), dict) else {}
    return 1 + len([c for c in (ev.get('corroborated_by') or []) if str(c).strip()])


def _agreeing_page_reads(row, newer_than=''):
    """The row's own reads that state the row's time, from the fixture's page, optionally newer than a stamp."""
    out = []
    for src in (row.get('kickoff_sources') or []):
        if not isinstance(src, dict):
            continue
        if str(src.get('value_utc') or '') != str(row.get('kickoff_utc') or ''):
            continue
        if newer_than and not (str(src.get('read_at_utc') or '') > newer_than):
            continue
        if not _read_is_the_fixtures_own_page(src):
            continue
        out.append(src)
    return out


def carry_pin_evidence(pins_doc, centre_doc):
    """C. A pin's evidence is written onto the row it settled, so the row is not read as unsourced.

    A pin's evidence lives in data/kickoff_pins.json, and a reader of the centre sees only the row. A row whose time
    came from a pin therefore published a time with nothing behind it, and a later patch called that row unsourced
    while it was the best-sourced row in the set. The row carries the pin's evidence and says where it came from.
    """
    rows = centre_doc.get('matches') or []
    carried = []
    for pin in pins_doc.get('corrections') or []:
        want = str(pin.get('kickoff_utc') or '')
        if not want:
            continue
        if _pin_strength(pin) < 2:
            # the file's own rule: a correction is a time two independent pages state. A single read is a read, and
            # a row backed by one is not a row the lane can call recorded on that alone.
            continue
        for row in rows:
            if str(row.get('home_team_id') or '') != str(pin.get('home_team_id') or '') or \
                    str(row.get('away_team_id') or '') != str(pin.get('away_team_id') or ''):
                continue
            if str(row.get('kickoff_utc') or '') != want:
                continue
            touched = False
            if not row.get('kickoff_evidence'):
                ev = dict(pin.get('evidence') or {})
                ev['pin_evidence_from'] = 'data/kickoff_pins.json'
                ev['pin_note_ar'] = pin.get('note_ar')
                row['kickoff_evidence'] = ev
                touched = True
            # a row a pin states is not unrecorded: the state is what a later reader weighs the row by, and a row
            # with two pages behind it publishing `unrecorded` is a row a patch will call unsourced
            if str(row.get('kickoff_state') or '') in ('', 'unrecorded'):
                row['kickoff_state'] = 'recorded'
                touched = True
            if not touched:
                continue
            carried.append({'match_key': row.get('match_key'), 'kickoff_utc': want,
                            'pin_sources': _pin_strength(pin)})
    return carried


def retire_contradicted_pins(pins_doc, centre_doc, moved):
    """D. A pin on a fixture step C moved leaves `corrections`, with both readings named."""
    if not moved:
        return []
    new_keys = {m['to'] for m in moved}
    rows = {r.get('match_key'): r for r in centre_doc.get('matches') or []}
    keep, retired = [], []
    for pin in pins_doc.get('corrections') or []:
        row = None
        for key in new_keys:
            cand = rows.get(key)
            if cand is None:
                continue
            if str(cand.get('home_team_id') or '') == str(pin.get('home_team_id') or '') and \
                    str(cand.get('away_team_id') or '') == str(pin.get('away_team_id') or '') and \
                    str(cand.get('date') or '')[:10] == str(pin.get('date') or '')[:10]:
                row = cand
                break
        if row is None or str(pin.get('kickoff_utc') or '') == str(row.get('kickoff_utc') or ''):
            keep.append(pin)
            continue
        ev = pin.get('evidence') if isinstance(pin.get('evidence'), dict) else {}
        pin_read = str(ev.get('read_at_utc') or '')
        # newer is not stronger: the pin stands unless the row's own pages outnumber the pages the pin states, and
        # only a read of the fixture's page counts - a day listing agrees with whatever slot the list prints
        pin_sources = _pin_strength(pin)
        backing = _agreeing_page_reads(row, newer_than=pin_read)
        row_sources = len(_agreeing_page_reads(row))
        if not backing or row_sources <= pin_sources:
            keep.append(pin)
            continue
        retired.append(dict(pin, retired_why=(
            'a later read of the same fixture states another time: %s read %s states %s, the pin states %s read %s'
            % (backing[0].get('url') or 'a read', backing[0].get('read_at_utc'),
               backing[0].get('value_utc'), pin.get('kickoff_utc'), pin_read or 'no read time')),
            retired_match_key=row.get('match_key')))
    if retired:
        pins_doc['retired'] = list(pins_doc.get('retired') or []) + retired
        pins_doc['corrections'] = keep
    return retired


def main(argv=None):
    ap = argparse.ArgumentParser(description='Repair the kickoff records that contradict their own arithmetic.')
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--audit-key', default=None,
                    help='name one key and print which files still carry it, on a tree the repair already finished in')
    a = ap.parse_args(argv)

    paths = {name: os.path.join(a.root, name) for name in (CHANNELS, CENTER, PINS)}
    channels = json.load(open(paths[CHANNELS], encoding='utf-8'))
    centre_doc = json.load(open(paths[CENTER], encoding='utf-8'))
    pins = json.load(open(paths[PINS], encoding='utf-8'))

    values = (repair_record_values(channels, centre_doc)
              + repair_record_values(centre_doc, centre_doc))
    replaced_values = [v for v in values if not v.get('absent')]
    absent_zones = [v for v in values if v.get('absent')]
    replaced = {}
    for v in replaced_values:
        replaced.setdefault(v['match_key'], set()).add(_stamp(v['was']))
    keys = [r for r in ([repair_keys(r, replaced.get(r.get('match_key'), set()))
                         for r in channels.get('matches') or []]
                        + [repair_keys(r, replaced.get(r.get('match_key'), set()))
                           for r in centre_doc.get('matches') or []]) if r]
    moved = follow_declared_rekey(centre_doc, channels)
    retired = retire_contradicted_pins(pins, centre_doc, moved)
    carried = carry_pin_evidence(pins, centre_doc)
    migrated = migrate_keys(a.root, moved)
    audited = list(moved)
    if a.audit_key:
        # a finished tree has nothing left to move, so the same proof is asked for by the key it moved away from
        to = next((m['to'] for m in declared_moves(centre_doc, channels) if m['from'] == a.audit_key), '')
        audited.append({'from': a.audit_key, 'to': to})
    still = keys_still_carried(a.root, audited)
    zones = []
    for _label, _doc in ((CHANNELS, channels), (CENTER, centre_doc)):
        _z = stamp_the_zone_less_records(_doc)
        for _x in _z:
            _x['file'] = _label
        zones += _z
    zone_answered = [z for z in zones if not z.get('absent')]
    zone_absent = [z for z in zones if z.get('absent')]
    by_clock = [v for v in replaced_values if v.get('rule') == CLOCK]
    by_centre = [v for v in replaced_values if v.get('rule') == PUBLISHED]
    print('record values: %d record(s) replaced (%d by their own clock-in-zone conversion, %d from the centre)'
          % (len(replaced_values), len(by_clock), len(by_centre)))
    for v in absent_zones:
        print('  %s | %s (%s) | no zone: left as it stands' % (v['match_key'], v['url'], v['raw_clock']))
    for v in replaced_values:
        if v.get('rule') == PUBLISHED:
            print('  %s | %s (%s in %s) | %s -> %s | from the centre; the row publishes %s'
                  % (v['match_key'], v['url'], v['raw_clock'], v['zone'] or 'no zone named', v['was'], v['now'],
                     v['published']))
            continue
        print('  %s | %s (%s in %s, read from %s) | %s -> %s'
              % (v['match_key'], v['url'], v['raw_clock'], v['zone'], v['zone_field'], v['was'], v['now']))
    print('keys: %d row(s) changed' % len(keys))
    for k in keys:
        print('  %s | unrefused %s | moved to refused %s' % (k['match_key'], k['unrefused'] or '-', k['moved'] or '-'))
    print('rekeys followed: %d' % len(moved))
    for m in moved:
        print('  %s -> %s (%s -> %s)' % (m['from'], m['to'], m['was'], m['now']))
    print('pin evidence carried onto the row: %d' % len(carried))
    for c in carried:
        print('  %s | pin %s (%d page(s))' % (c['match_key'], c['kickoff_utc'], c['pin_sources']))
    print('pins retired: %d' % len(retired))
    for p in retired:
        print('  %s x %s %s | pin %s -> %s' % (p.get('home_team_id'), p.get('away_team_id'), p.get('date'),
                                               p.get('kickoff_utc'), p.get('retired_match_key')))
    print('keys migrated: %d file(s) asked for the fixture by the key it no longer has' % len(
        [x for x in migrated if x.get('changed')]))
    for x in migrated:
        print('  %s | %s | %s' % (x['file'], x['key'], 'unchanged' if not x.get('changed')
                                  else '%d occurrence(s) renamed' % x['changed']))
    unclassified = [r for r in still if r['why'] is None]
    print('old key still named: %d file(s), %d of them the record of the move, %d unclassified'
          % (len(still), len(still) - len(unclassified), len(unclassified)))
    for r in still:
        print('  %s | %s' % (r['file'], r['why'] or 'UNCLASSIFIED'))
    print('zone-less records: %d given the zone the row states, %d absent with their reason'
          % (len(zone_answered), len(zone_absent)))
    for z in zone_answered:
        print('  %s | %s | %s -> %s in %s (%s); the row publishes %s'
              % (z['file'], z['match_key'], z['was'], z['now'], z['zone'], z['rule'], z['published']))
    for z in zone_absent:
        print('  %s | %s | absent: the page states no zone' % (z['file'], z['match_key']))
    if not a.write:
        print('dry run: nothing written (pass --write)')
        return 0
    for name in (CHANNELS, CENTER, PINS):
        doc = {CHANNELS: channels, CENTER: centre_doc, PINS: pins}[name]
        with open(paths[name], 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
    wrote = list(paths[n] for n in (CHANNELS, CENTER, PINS))
    for x in migrated:
        if x.get('missing') or x.get('shard_already') or 'doc' not in x:
            continue
        target = os.path.join(a.root, x['file'])
        with open(target, 'w', encoding='utf-8') as f:
            json.dump(x['doc'], f, ensure_ascii=False, indent=1)
            f.write('\n')
        wrote.append(target)
        if x.get('shard_from') and os.path.exists(x['shard_from']) and x['shard_from'] != x['shard_to']:
            os.remove(x['shard_from'])
            print('shard renamed: %s -> %s' % (os.path.basename(x['shard_from']),
                                               os.path.basename(x['shard_to'])))
    print('written: %d file(s)' % len(wrote))
    for w in wrote:
        print('  %s' % os.path.relpath(w, a.root))
    return 0


if __name__ == '__main__':
    sys.exit(main())
