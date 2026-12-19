#!/usr/bin/env python3
"""Merge the yla-shoot channel fill into match_channels.json, one row at a time, without inventing a channel.

2026-12-07: 15 fixtures served with no channel were published on yla shoot all along, so the gap is the
reader, not the world. This reads data/channel_fill.json (each row carries its own source, source_url and
checked_at) and fills only the rows that have no channel yet.

Rules, in the order they matter:
  * a network is never a channel: network_ar is recorded as a note and never written into channel_ar, because a
    network's frequency is not the fixture's channel;
  * a row whose channel_state is needs_channel_id names a channel too vague to join (MBC, المغربية الرياضية), so it
    writes the name as a note with no id and no tuning number;
  * where the row already carries a channel, the fill never overwrites it: the same channel adds its source, a
    different one is recorded as a conflict on the row and the existing value stays;
  * every value written keeps its source, source_url and checked_at on the pair it came from;
  * channel_kind comes from the row (`channel_kind`), and defaults to tv only when the row does not say, so an app
    platform going through this path is not recorded as a satellite channel (2026-12-07);
  * alternative_channel_ar / alternative_channel_id / alternative_channel_kind (a backup broadcaster) are read and
    carried on the pair and on its broadcast as `alternative_channel`, `alternative_channel_id`,
    `alternative_channel_kind`, so a backup channel can reach the data. A row that already carries a channel still
    gains its alternative when it has none, and never loses one it has.

Usage: merge_channel_fill.py [--write]
"""
import json
import feed_stamp
from build_broadcasts import short_source
from placeholder_values import is_a_time  # noqa: E402
import os
import sys
import unicodedata
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILL = os.path.join(ROOT, 'data', 'channel_fill.json')
CH = os.path.join(ROOT, 'match_channels.json')
FILLABLE = ('announced', 'announced_tv_id')
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')


def registry_ids():
    """The ids channels_frequencies.json actually holds. An id outside this set is a name wearing an id's clothes
    (the channels lane used to write the Arabic channel name into the id field), so it is never written as an id."""
    try:
        doc = json.load(open(REGISTRY, encoding='utf-8'))
    except Exception:                      # noqa: BLE001 - no registry, no id check
        return set()
    chans = doc.get('channels') or []
    return {c.get('channel_id') for c in chans if c.get('channel_id')}


def norm(s):
    return ar.fold(s, marks='', tatweel=False, keep='all')


FAMILY_VERIFICATIONS = ('blanket_single_family', 'blanket_two_families', 'per_match_single_family',
                       'per_match_two_families')


def level_of_row(r):
    """What the fill rested on: 'network' when a broadcaster family was named, 'numbered' when a channel was.

    2026-12-07: level and verification describe the claim behind the row, not the row's channel and
    not a re-verification of it - blanket_single_family beside a numbered channel means the claim behind that
    channel was a blanket family claim, not that the channel is unverified. So they are carried onto the row as
    documentation and never used to remove a channel: the decision to render no channel belongs to the matcher's
    own list (data/family_only_rows.json), which names the rows it applies to.
    """
    lvl = str(r.get('level') or '').strip().lower()
    if r.get('network_ar') or lvl in ('network', 'family'):
        return 'network'
    if lvl:
        return lvl
    if str(r.get('verification') or '').strip().lower() in FAMILY_VERIFICATIONS:
        return 'network'
    return None


def has_channel(m):
    return bool(m.get('broadcasts')) or bool(m.get('channel')) or any(p.get('channel') for p in m.get('pairs') or [])


def _ids_on(m, channel):
    """Every registry id this row already carries for a channel name."""
    out = set()
    for p in m.get('pairs') or []:
        if p.get('channel') and norm(p.get('channel')) == norm(channel) and p.get('channel_id'):
            out.add(p['channel_id'])
    for b in m.get('broadcasts') or []:
        if b.get('channel') and norm(b.get('channel')) == norm(channel) and b.get('channel_id'):
            out.add(b['channel_id'])
    if m.get('channel_id') and norm(m.get('channel_ar')) == norm(channel):
        out.add(m['channel_id'])
    return out


def _same_channel(m, cur, offered, offered_id, ids):
    """2026-12-07: the resolved registry id decides, and the name only when either side has no id.

    «أون سبورت» and «ON Sport» are one channel and the registry says so on both sides; comparing display strings
    called that a dispute and put a doubt on a card that has none. A rename is not a disagreement, and a name
    comparison can never see one. An id the registry does not hold is a name wearing an id's clothes, so it never
    decides anything and the name comparison still gets its turn.
    """
    cur_ids = {i for i in _ids_on(m, cur) if i in ids}
    if cur_ids and offered_id and offered_id in ids:
        return offered_id in cur_ids
    return norm(cur) == norm(offered)


def current_channel(m):
    for b in m.get('broadcasts') or []:
        if b.get('channel'):
            return b['channel']
    for p in m.get('pairs') or []:
        if p.get('channel'):
            return p['channel']
    return m.get('channel')


def alternative_of(r):
    ch = (r.get('alternative_channel_ar') or '').strip()
    if not ch:
        return {}
    return {'alternative_channel': ch, 'alternative_channel_id': r.get('alternative_channel_id') or None,
            'alternative_channel_kind': r.get('alternative_channel_kind') or 'tv'}


def _same_page(m, url):
    """True when this row already carries a value read from the same page the fill row names.

    One ysscores match page lists every channel carrying the fixture (beIN 7 with its commentator, الكأس 8 with
    another). Two rows from one page are two lines of one answer, not two sources disagreeing.
    """
    if not url:
        return False
    for p in m.get('pairs') or []:
        if (p.get('source_url') or '') == url:
            return True
    for b in m.get('broadcasts') or []:
        if (b.get('source_url') or '') == url:
            return True
    return False


def attach_alternative(m, alt):
    """Put the alternative on the first pair and the first broadcast that name a channel, never over an existing one."""
    if not alt:
        return False
    done = False
    for p in (m.get('pairs') or [])[:1] + (m.get('broadcasts') or [])[:1]:
        if p.get('channel') and not p.get('alternative_channel'):
            p.update(alt)
            done = True
    return done


def fix_ids(m, ch, fill_id, ids, src):
    """Write a resolvable channel id where the row carries none or carries a name in its place.

    The name never changes: this only repairs the id space, so a pair whose channel_id is the Arabic name (or
    nothing) gains the registry id, and the value it had is kept beside it rather than lost."""
    if not fill_id or fill_id not in ids:
        return 0
    fixed = 0
    for p in (m.get('pairs') or []) + (m.get('broadcasts') or []):
        if norm(p.get('channel')) != norm(ch):
            continue
        cur = p.get('channel_id')
        if cur == fill_id or cur in ids:
            continue
        if cur:
            p['channel_id_previous'] = cur
        p['channel_id'] = fill_id
        p['channel_id_source'] = src
        fixed += 1
    return fixed


NOTE_PENDING = '\u0627\u0644\u0642\u0646\u0627\u0629 \u0644\u0633\u0647 \u0645\u0627 \u0627\u062a\u0639\u0644\u0646\u062a\u0634'
NOTE_NO_CHANNEL = '\u0627\u0644\u0645\u0635\u062f\u0631 \u0627\u0644\u0644\u064a \u0642\u0631\u064a\u0646\u0627\u0647 \u0645\u0627\u0644\u0648\u0634 \u0642\u0646\u0627\u0629 \u0644\u0644\u0645\u0627\u062a\u0634 \u062f\u0647'
NOTE_NOT_IN_SOURCE = '\u0627\u0644\u0645\u0627\u062a\u0634 \u0645\u0634 \u0645\u0648\u062c\u0648\u062f \u0641\u064a \u0627\u0644\u0645\u0635\u062f\u0631'
SERVED_NOTES = (NOTE_PENDING, NOTE_NO_CHANNEL, NOTE_NOT_IN_SOURCE)


def channel_note_for(row, ch=''):
    """The sentence the card shows when a source was read and produced no channel, or None.

    2026-12-07: four cases, and they are not the same defect. "The source says it is not
    announced yet" is something the user can wait for; "the source carries no channel for this match" is a
    fact about the match; "the match is not in the source" is a fact about the source. A read that FAILED is
    none of them - it is our fault, and a note would tell the user there is no channel when there may be one.
    So a failed read returns None and the row carries no note at all.
    """
    state = str(row.get('channel_state') or '').strip().lower()
    if not state or state in ('not_read', 'read_error', 'error', 'failed'):
        return None
    if state in ('pending', 'pending_announcement', 'not_announced', 'for_announcement'):
        return NOTE_PENDING
    if state in ('not_in_source', 'match_absent', 'absent'):
        return NOTE_NOT_IN_SOURCE
    if state == 'source_has_none' or not ch:
        return NOTE_NO_CHANNEL
    return NOTE_NO_CHANNEL


COMMENTATOR_NOT_ANNOUNCED = 'لم يُعلن المعلق بعد'
# 2026-12-13 (parent): three findings the page can make, and they are not one finding. A page that was never read for
# a date did not say "not announced yet"; a page that was read and listed nobody did not say that either. Serving
# either as «لم يُعلن المعلق بعد» is a claim the source never made, and it is the same distinction the whole day was
# about: not asked is not asked-and-empty, and asked-and-empty is not pending.
COMMENTATOR_NOT_LISTED = 'مفيش معلق مدرج على الصفحة'
# 2026-12-19 (parent 03:19): `source_page_has_no_field` is the state a page that carries no commentator block at
# all supports. It is not `not_published_yet`: one is answered by time, the other never will be. An unlisted state
# raises here, so the word has to be named before the fill can carry it.
COMMENTATOR_STATES = ('announced', 'not_announced_yet', 'not_listed', 'beyond_source_horizon',
                      'source_page_has_no_field')


def _row_has_a_name(m):
    """True when the centre row already carries a commentator name, on the row or on any pair."""
    if str(m.get('commentator_ar') or '').strip():
        return True
    return any(str(p.get('commentator') or '').strip() for p in (m.get('pairs') or []))


def _record_suppressed_status(m, r, url, read_at, state):
    """Keep the finding in data when the screen may not print it: a name and a status sentence fight."""
    m.setdefault('read_evidence', {})
    ev = m['read_evidence']
    ev['commentator_named'] = True
    ev['lane_page_printed_no_name'] = True
    ev['lane_status_withheld'] = state
    ev['lane_status_withheld_reason'] = 'a row that carries a name does not print a status sentence under it'
    ev['lane_source_url'] = url
    ev['lane_read_at_utc'] = read_at


def _record_the_check(m, r, url, read_at):
    """The lane's own check - the page and the moment it printed nobody - goes on the row.

    2026-12-14 06:54 Cairo (parent): a row with no name has to say it was read, not only look empty. The lane
    records the check in `name_checked_no_name`; the row the card reads carried the state and the read clock but
    not the block, so "read and printed nobody" and "nobody looked" were told apart only by a clock a reader had to
    interpret. The block is copied as it is, and built from the page and the moment when the lane did not send one.
    """
    block = r.get('name_checked_no_name') if isinstance(r.get('name_checked_no_name'), dict) else {}
    block = dict(block) or {'source_url': url, 'read_at_utc': read_at, 'read_from': 'commentator_lane'}
    if m.get('name_checked_no_name') != block:
        m['name_checked_no_name'] = block


def merge_commentator_fill_row(m, r):
    """The commentators lane's own verdict on the row the card reads. Returns the fields it wrote.

    Owner 2026-12-11 (parent), three points, all of them about a row saying one true thing:
      * a Thmanyah page names a commentator for each of two channels. Both are recorded - the first as the row's
        commentator and the second beside it, with its channel - and neither is called the truth;
      * a page that names a different man from the one the centre carried does not overwrite him without a trace:
        the old name and the moment it changed are kept on the row;
      * a page that names nobody says «لم يُعلن المعلق بعد» with its sources. An empty row and an invented name are
        both forbidden, and a page that carries no channel block at all says that too.
    """
    wrote = []
    # 2026-12-13 (parent): the commentators lane writes the finer verdict in `commentator_state` and keeps `state`
    # as the coarse announced/not_published_yet pair. Reading `state` alone folded 296 rows the lane never read and
    # 26 rows whose page listed nobody into «لم يُعلن المعلق بعد». The finer field wins when it is there.
    state = str(r.get('commentator_state') or r.get('state') or r.get('note_state') or '').strip().lower()
    if state and state not in COMMENTATOR_STATES and state != 'not_published_yet':
        raise ValueError('merge_commentator_fill_row: unknown commentator state %r on %s - an unknown state folded '
                         'into a known one is how a wrong answer stops showing' % (state, r.get('match_key')))
    srcs = [x for x in (r.get('sources') or []) if isinstance(x, dict)]
    url = r.get('page_url') or (srcs[0].get('url') if srcs else None)
    read_at = r.get('read_at') or (srcs[0].get('read_at') if srcs else None)
    primary = r.get('primary') if isinstance(r.get('primary'), dict) else None
    secondary = [x for x in (r.get('secondary') or []) if isinstance(x, dict) and str(x.get('commentator_ar') or '').strip()]

    if state == 'announced':
        name = str((primary or {}).get('commentator_ar') or r.get('commentator_ar') or '').strip()
        if name:
            held = str(m.get('commentator_ar') or '').strip()
            if held and held != name:
                m['commentator_previous'] = held
                m['commentator_changed_at'] = r.get('commentator_changed_at') or read_at
                m['commentator_previous_source'] = m.get('commentator_source')
                wrote.append('changed')
            m['commentator_ar'] = name
            m['commentator_state'] = 'announced'
            m['commentator_source'] = 'commentators lane'
            m['commentator_source_url'] = url
            m['commentator_read_at_utc'] = read_at
            wrote.append('name')
        if secondary:
            m['commentator_secondary'] = [{'channel_ar': x.get('channel_ar'), 'commentator_ar': x.get('commentator_ar'),
                                           'source_url': url, 'read_at_utc': read_at} for x in secondary]
            for x in secondary:
                for p in m.get('pairs') or []:
                    if norm(p.get('channel')) == norm(x.get('channel_ar')) and not str(p.get('commentator') or '').strip():
                        p['commentator'] = x['commentator_ar']
                        p['commentator_source'] = 'commentators lane'
                        p['commentator_read_at_utc'] = read_at
            wrote.append('secondary')
    elif state == 'beyond_source_horizon':
        # the page does not reach this date: nothing was read, so nothing is claimed and no state is written
        pass
    elif state == 'source_page_has_no_field':
        # the page was read and has no commentator block: five blocks only (competition, round, ground, time, date).
        # Waiting will not change it, so the row says so instead of saying "not announced yet".
        if not _row_has_a_name(m):
            m['commentator_state'] = 'source_page_has_no_field'
            m['commentator_note_ar'] = (str(r.get('display') or r.get('note_ar') or '').strip()
                                        or 'صفحة المباراة مفيهاش خانة معلق أصلًا، فالسكوت عنها ليس «لسه ما اتعلنش»')
            m['commentator_source_url'] = url
            m['commentator_read_at_utc'] = read_at
            _record_the_check(m, r, url, read_at)
            wrote.append('source_page_has_no_field')
    elif state == 'not_listed':
        # 2026-12-13 (parent): a status sentence is forbidden on a row that carries a name - not outweighed by the
        # name, forbidden. The card prints the name and the sentence under it, and the reader takes the sentence.
        # Four centre rows carry a name from the weekly page while their own match page printed "not listed"; the
        # finding is kept in data for whoever asks, and nothing is printed over the name.
        if not _row_has_a_name(m):
            m['commentator_state'] = 'not_listed'
            m['commentator_note_ar'] = str(r.get('display') or r.get('note_ar') or '').strip() or COMMENTATOR_NOT_LISTED
            m['commentator_source_url'] = url
            m['commentator_read_at_utc'] = read_at
            _record_the_check(m, r, url, read_at)
            wrote.append('not_listed')
        else:
            _record_suppressed_status(m, r, url, read_at, 'not_listed')
    elif state in ('not_published_yet', 'not_announced_yet'):
        named = _row_has_a_name(m)
        if not named:
            # `display` first: merge takes display or note_ar, and display is what reaches the card
            note = str(r.get('display') or r.get('note_ar') or '').strip() or COMMENTATOR_NOT_ANNOUNCED
            ev = r.get('read_evidence') or {}
            if ev.get('channel_rows') == 0:
                note += ' (والصفحة نفسها مفيهاش بلوك قناة)'
            m['commentator_state'] = 'not_published_yet'
            m['commentator_note_ar'] = note
            m['commentator_source_url'] = url
            m['commentator_read_at_utc'] = read_at
            _record_the_check(m, r, url, read_at)
            wrote.append('pending')
        else:
            _record_suppressed_status(m, r, url, read_at, 'not_announced_yet')
    # the name the fill itself recorded as replaced travels with the row even when this row already moved on
    if r.get('commentator_previous') and not m.get('commentator_previous'):
        m['commentator_previous'] = r['commentator_previous']
        m['commentator_changed_at'] = r.get('commentator_changed_at')
        wrote.append('previous')
    return wrote


COMMENTATOR_FILL = os.path.join(ROOT, 'pipeline', 'commentator_fill.json')


def load_commentator_notes():
    """{match_key: row} from the commentators lane's fill, or {} when it is not there.

    2026-12-07: the note is not one source's sentence. A row can be missing the channel, the
    commentator, or both, and the four statements say which. The commentators lane reads the same match page and
    publishes its own verdict with the sentence already written (note_ar/display/note_state), so that sentence is
    used as it stands rather than assembled a second time here - two assemblers would drift. When the file is
    absent every row falls back to the channel-side sentence, which is what it says on its own evidence.
    """
    try:
        doc = json.load(open(COMMENTATOR_FILL, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for r in doc.get('rows') or []:
        k = r.get('match_key')
        if k:
            out[k] = r
    return out


PENDING_STATES = ('not_published_yet', 'pending', 'pending_announcement', 'for_announcement')

# The words that say a commentator has not been named yet. A row that carries a name cannot use one of them: the
# name is on the row, so the row is not waiting for it. `not_announced_yet` is the word the fill writes and the one
# this rule is about; the four above are the same statement in the other spellings the lanes use.
WAITING_FOR_A_NAME = ('not_announced_yet',) + PENDING_STATES



# 2026-12-09: `pairs` and `broadcasts` are written by different lanes and nothing joined them, so a row could
# say `channel_state: none` with `broadcasts: []` while its own `pairs` named a channel. The reader reads
# `broadcasts` and `channel_state`, so the channel silently disappeared from the card - that is the row
# 2026-12-09|13:00|ys:8153|ys:2015789, and it is what holds the centre build.
#
# One row says one thing. The row's own channel list is the truth, and every field a reader switches on is derived
# from it - never the other way round.
def one_truth_per_row(doc):
    """Make each row's broadcasts, channel_state, channel_kind and commentator_state agree with its own pairs.

    Returns the counts so the run says what it changed instead of changing it silently.
    """
    derived = stated = kinded = unresolved = notes_dropped = commentator_stated = 0
    for m in doc.get('matches') or []:
        pairs = [p for p in (m.get('pairs') or []) if str(p.get('channel') or '').strip()]
        boots = [b for b in (m.get('broadcasts') or []) if str(b.get('channel') or '').strip()]
        if pairs and not boots:
            for p in pairs:
                m.setdefault('broadcasts', []).append({
                    'platform': p.get('platform') or None,
                    'channel': p['channel'],
                    'channel_id': p.get('channel_id') or None,
                    'commentator_ar': p.get('commentator') or p.get('commentator_ar') or None,
                    'channel_kind': p.get('channel_kind') or 'tv',
                    'broadcast_scope': None, 'region': None, 'state': 'single',
                    'origin': p.get('origin') or 'pair',
                    'source': (p.get('sources') or [None])[0],
                    'source_url': p.get('source_url'), 'checked_at': p.get('checked_at'),
                    'commentator_state': p.get('commentator_state') or None})
            derived += 1
            boots = [b for b in m['broadcasts'] if str(b.get('channel') or '').strip()]
        if not boots:
            continue
        # 2026-12-09: a row whose state is not_yet while its broadcasts name a channel was never
        # reconciled. not_yet is the state a row is born with (fixture_layer_merge.py), so leaving it out of this
        # set meant the row said "no channel yet" for good: 2026-12-09|20:00|ys:316652|ys:102035 carried
        # arryadia and still read not_yet. The row's own broadcast list is the truth, and a state that
        # disagrees with it is stale, whichever of the three ways it is stale.
        if str(m.get('channel_state') or '').strip().lower() in ('', 'none', 'not_yet'):
            m['channel_state'] = 'announced'
            stated += 1
        # 2026-12-10: the same rule one field over. A row that carries a commentator and a state saying nobody has
        # been named yet contradicts itself, and the reader switches on the state. Four published rows read
        # `not_announced_yet` with the name on the row: the fill wrote the state off its own row, which carries no
        # name, onto a row another lane had already named. The name stays and the state follows it, whichever field
        # the name arrived in. A row with no name at all keeps the word it has, so "nothing announced" is still
        # something a row can say.
        names = [str(m.get('commentator_ar') or '').strip()]
        names += [str(b.get('commentator_ar') or '').strip() for b in boots]
        names += [str(p.get('commentator') or '').strip() for p in pairs]
        if any(names) and str(m.get('commentator_state') or '').strip().lower() in WAITING_FOR_A_NAME:
            m['commentator_state'] = 'announced'
            commentator_stated += 1
        if str(m.get('channel_kind') or '').strip().lower() in ('', 'none'):
            kinds = sorted({str(b.get('channel_kind') or '').strip().lower() for b in boots
                            if str(b.get('channel_kind') or '').strip()})
            if len(kinds) == 1:
                m['channel_kind'] = kinds[0]
                kinded += 1
            else:
                unresolved += 1
        # A served note says there is no channel. Beside a broadcast it says the opposite of the row it sits on,
        # and a reader that switches on it prints "no channel" over a channel it is already holding. Only the
        # three served sentences are dropped: a note that says something else is not this function's to delete.
        if str(m.get('channel_note') or '').strip() in SERVED_NOTES:
            m.pop('channel_note', None)
            notes_dropped += 1
    return {'derived': derived, 'stated': stated, 'kinded': kinded, 'kind_unresolved': unresolved,
            'notes_dropped': notes_dropped, 'commentator_stated': commentator_stated}


def record_page(pair, src, r):
    """The page the name on this pair was read from, recorded where the pair has none.

    2026-12-10: never write over a page that is already there. A pair that carries a page has a
    witness, and replacing it with a second witness erases the first - the defect this lane has been about, one
    layer down. A different page is kept beside it as a confirmation, and the moment recorded as the name's read
    time is only ever the moment of the page that supplied that name.
    """
    want = norm(r.get('commentator_ar') or '')
    if not want or norm(pair.get('commentator') or '') != want:
        return 0
    url, at = src.get('url'), src.get('checked_at')
    # 2026-12-10: `checked_at` is when the page was read. Two rows carried a sentence there, and this line
    # copied it onto the pair as the name's read time. A value that is not a time is a note; it goes beside the
    # page and never into the field that promises a moment.
    note = ''
    if at and not is_a_time(at):
        note, at = at, None
    if not url:
        return 0
    n = 0
    if not pair.get('source_url'):
        pair['source_url'] = url
        if at:
            pair['checked_at'] = at
        if note:
            pair['read_at_note'] = note
        n = 1
    elif pair.get('source_url') != url:
        conf = pair.setdefault('commentator_confirmed_by', [])
        if not any(c.get('source_url') == url for c in conf):
            conf.append({'source': src.get('source'), 'source_url': url, 'read_at_utc': at})
            n = 1
    if n and at and not pair.get('commentator_read_at_utc'):
        # the name on this pair is the one this page printed, so this is the moment it was read
        pair['commentator_read_at_utc'] = at
    return n


def main():
    write = '--write' in sys.argv
    if '--reconcile-only' in sys.argv:
        # 2026-12-09: this file's reconcile ran only in the fill, and the lane runs the fill BEFORE
        # build_broadcasts.py and channel_merge.py. So a broadcast the merge added in the same run was published
        # beside a state that still said not_yet, and the next run's reconcile ran on a file the merge had not yet
        # touched again. The same reconcile runs here on the file as it stands after the last writer, so a row
        # cannot be published with a channel and a state, kind or note that says it has none.
        doc = json.load(open(CH, encoding='utf-8'))
        _one = one_truth_per_row(doc)
        print('reconcile only: %d states set | %d kinds derived | %d notes dropped | %d kind unresolved'
              % (_one['stated'], _one['kinded'], _one['notes_dropped'], _one['kind_unresolved']))
        if write:
            changed, stamp = feed_stamp.save_feed(CH, doc, scope={'merged': False, 'by': 'merge_channel_fill'})
            print('wrote match_channels.json, version marker %s (%s)'
                  % (stamp, 'moved' if changed else 'unchanged: the write changed nothing'))
        return 0
    fill = json.load(open(FILL, encoding='utf-8'))
    doc = json.load(open(CH, encoding='utf-8'))
    idx = {}
    for m in doc.get('matches') or []:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, m)
    ids = registry_ids()
    filled = agreed = conflicted = noted = missing = alternatives = idfix = 0
    pages = 0
    families = 0
    for r in fill.get('rows') or []:
        m = idx.get(r.get('match_key'))
        if m is None:
            missing += 1
            continue
        state = r.get('channel_state')
        src = {'source': r.get('source'), 'url': r.get('source_url') or None, 'checked_at': r.get('checked_at') or None}
        ch = (r.get('channel_ar') or '').strip()
        if state not in FILLABLE or not ch:
            # a name too vague to join, or no name at all: a note, never a channel
            note = channel_note_for(r, ch)
            if note:
                m['channel_note'] = note
            elif m.get('channel_note') in SERVED_NOTES:
                m.pop('channel_note', None)
            if r.get('commentator_state') and not m.get('commentator_ar'):
                # 2026-12-07: «غير مدرج» is not a name. The read happened and found nobody, and that
                # finding is worth serving as a state, so a card can say "no commentator listed" instead of "yet".
                m['commentator_state'] = r['commentator_state']
            if r.get('network_ar'):
                m['channel_note'] += ' (network only: %s)' % r['network_ar']
            noted += 1
            continue
        alt = alternative_of(r)
        cur = current_channel(m)
        if cur:
            if attach_alternative(m, alt):
                alternatives += 1
            if _same_channel(m, cur, ch, r.get('channel_id'), ids):
                for p in m.get('pairs') or []:
                    if p.get('channel') == cur:
                        if (src['source'] or 'yla shoot') not in p.setdefault('sources', []):
                            p['sources'].append(src['source'] or 'yla shoot')   # idempotent: a re-run adds nothing
                        # the pair already existed, so the page the name came from had nowhere to go. Filled here,
                        # only where it is empty; a second page is a confirmation, never a replacement.
                        pages += record_page(p, src, r)
                agreed += 1
                idfix += fix_ids(m, cur, r.get('channel_id'), ids, r.get('channel_id_source') or src['source'])
            elif _same_page(m, src['url']) and attach_alternative(
                    m, {'alternative_channel': ch, 'alternative_channel_id': r.get('channel_id') or None,
                        'alternative_channel_kind': r.get('channel_kind') or 'tv'}):
                # 2026-12-07: the same page listed a second channel for this fixture, each with its own
                # commentator. Both are true, so the second becomes the alternative instead of a dispute - a
                # disputed card would say the channel is in doubt when the source names two.
                alternatives += 1
                for p in m.get('pairs') or []:
                    if p.get('channel') == cur:
                        if (src['source'] or 'yla shoot') not in p.setdefault('sources', []):
                            p['sources'].append(src['source'] or 'yla shoot')
                        pages += record_page(p, src, r)
                m['channel_second_line'] = {'primary': cur, 'second': ch, 'source': src['source'],
                                            'source_url': src['url'], 'checked_at': src['checked_at'],
                                            'rule': 'one page named both; the row keeps the channel it already served '
                                                    'and records the other as the alternative'}
                agreed += 1
            else:
                m['channel_disputed'] = True
                m['channel_conflict'] = {'kept': cur, 'offered': ch, 'source': src['source'],
                                         'source_url': src['url'], 'checked_at': src['checked_at'],
                                         'rule': 'the row already carried a channel; a second source never overwrites it'}
                conflicted += 1
            continue
        kind = r.get('channel_kind') or 'tv'
        pair = {'channel': ch, 'commentator': r.get('commentator_ar') or None, 'sources': [src['source'] or 'yla shoot'],
                'platform': None, 'tags': [{'origin': 'yla_shoot', 'source': src['source']}],
                'origin': 'yla_shoot', 'origin_set': ['yla_shoot'], 'source_label': src['source'],
                'channel_id': r.get('channel_id') or None, 'channel_id_source': r.get('channel_id_source') or None,
                'source_url': src['url'], 'checked_at': src['checked_at'], 'channel_kind': kind,
                'commentator_state': ('announced' if (r.get('commentator_ar') or '').strip()
                                      else (r.get('commentator_state') or None))}
        if (r.get('commentator_ar') or '').strip() and src['source']:
            # 2026-12-07: this row is the page the name was read off, so it is the one place the source is
            # known for certain. The name was written down and where it came from was not, so a wrong name on a
            # card could not be traced back. The field carries the short key; the raw string stays beside it on
            # the pair, so nothing is lost by shortening. Provenance only: the name above is untouched.
            pair['commentator_source'] = short_source(src['source'])
            seen = pair.setdefault('commentator_sources', [])
            if src['source'] not in seen:
                seen.append(src['source'])
        pair.update(alt)
        m.setdefault('pairs', []).append(pair)
        m.setdefault('broadcasts', []).append({'platform': None, 'channel': ch, 'channel_id': r.get('channel_id') or None,
                                               'commentator_ar': r.get('commentator_ar') or None,
                                               'channel_kind': kind, 'broadcast_scope': None, 'region': None,
                                               'state': 'single', 'origin': 'yla_shoot',
                                               'source': src['source'], 'source_url': src['url'],
                                               'checked_at': src['checked_at'],
                                               'commentator_state': ('announced' if (r.get('commentator_ar') or '').strip()
                                                                     else (r.get('commentator_state') or None)), **alt})
        m['channel_state'] = 'announced'
        # the claim behind the channel travels with it, so the number never arrives without the claim
        _lvl = level_of_row(r)
        if _lvl:
            m['channel_level'] = _lvl
            m['channel_verification'] = r.get('verification')
            m['channel_level_source'] = r.get('level_source')
            m['channel_level_evidence_ar'] = r.get('level_evidence_channel_ar')
        if (r.get('commentator_ar') or '').strip():
            m['commentator_state'] = 'announced'
        elif r.get('commentator_state'):
            # 2026-12-10: this line wrote the fill's word onto a row it had never looked at. When the row already
            # names a commentator - on the row or on a pair - a word saying nobody has been named yet is false on
            # that row, so it is not written. The fill row is a statement about the fill, not about the row.
            named = str(m.get('commentator_ar') or '').strip() or any(
                str(p.get('commentator') or '').strip() for p in (m.get('pairs') or []))
            if named and str(r['commentator_state']).strip().lower() in WAITING_FOR_A_NAME:
                m['commentator_state'] = 'announced'
            else:
                m['commentator_state'] = r['commentator_state']
        filled += 1
        if pair.get('channel_id') and pair['channel_id'] not in ids:
            m['channel_id_note'] = 'fill offered an id channels_frequencies.json does not hold; kept as channel_id_unresolved'
            pair['channel_id_unresolved'] = pair.pop('channel_id')
            for b in m.get('broadcasts') or []:
                if norm(b.get('channel')) == norm(ch) and b.get('channel_id') not in ids:
                    b['channel_id_unresolved'] = b.pop('channel_id')
        if alt:
            alternatives += 1
    print('fill: %d written | %d already agreed | %d conflicted | %d noted only | %d rows not found | %d alternatives | %d ids fixed | %d pair pages recorded'
          % (filled, agreed, conflicted, noted, missing, alternatives, idfix, pages))
    # 2026-12-07: the commentators lane's verdict on the same match, merged on the row the card
    # reads. A pending verdict wins over the channel-side sentence because it was written from the same page
    # with the channel and the commentator both in view. A row whose two sources disagree is counted and named
    # in the run output: that is a defect to look at, not something to settle by preferring one silently.
    notes_merged = notes_conflict = names_merged = 0
    conflicts = []
    for key, r in load_commentator_notes().items():
        m = idx.get(key)
        if m is None:
            continue
        state = str(r.get('note_state') or r.get('state') or '').strip().lower()
        display = str(r.get('display') or r.get('note_ar') or '').strip()
        # the name, the second channel's name and the replaced name are merged whatever the note says: the note is
        # the sentence under the row, the names are the row
        wrote = merge_commentator_fill_row(m, r)
        if wrote:
            names_merged += 1
        if not display:
            continue
        cur = m.get('channel_note')
        if state in PENDING_STATES:
            if cur and cur != display:
                notes_conflict += 1
                conflicts.append({'match_key': key, 'kept': display, 'dropped': cur})
            m['channel_note'] = display
            notes_merged += 1
        elif state == 'announced' and cur in SERVED_NOTES:
            # a channel-side "not announced" beside a commentator the page names is a contradiction
            m.pop('channel_note', None)
            notes_conflict += 1
            conflicts.append({'match_key': key, 'kept': None, 'dropped': cur})
    print('commentator notes merged: %d, conflicts: %d, rows that took a name or a replaced name: %d'
          % (notes_merged, notes_conflict, names_merged))
    for c in conflicts[:10]:
        print('  conflict %s kept=%r dropped=%r' % (c['match_key'], c['kept'], c['dropped']))
    if write:
        # 2026-12-07: the fill adds pairs after refresh_channels.py has already reconciled kinds, so a row
        # that read 'none' when it had no channel line keeps that stale kind and a filter would hide it. The
        # reconcile runs here, in the writer, before the single save.
        _one = one_truth_per_row(doc)
        print('one truth per row: %d rows had a channel in pairs and no broadcast | %d states set from the channel '
              'list | %d kinds derived | %d rows carry more than one kind | %d stale notes dropped | %d '
              'commentator states set from the name on the row'
              % (_one['derived'], _one['stated'], _one['kinded'], _one['kind_unresolved'],
                 _one['notes_dropped'], _one['commentator_stated']))
        try:
            import refresh_channels as _rc
            _k = _rc.reconcile_channel_kinds(doc)
            print('channel_kind reconciled after fill: %d changed, %d labels unresolved'
                  % (_k.get('changed', 0), len(_k.get('unresolved') or [])))
        except Exception as e:
            print('channel_kind reconcile after fill failed: %s' % e)
        changed, stamp = feed_stamp.save_feed(CH, doc, scope={'merged': False, 'by': 'merge_channel_fill'})
        print('wrote match_channels.json, version marker %s (%s)'
              % (stamp, 'moved' if changed else 'unchanged: the write changed nothing'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
