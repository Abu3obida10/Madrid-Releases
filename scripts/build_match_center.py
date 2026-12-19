#!/usr/bin/env python3
"""match_center.json rebuilt from the lanes that already carry the truth.

Why this exists (2026-12-06): the centre used to be written by the publisher's cycle on a machine. When
that cycle stopped at 08:01Z nothing could rebuild the file, because the source reader lived on the
machine and not in this repo. The published file then held 38 fixtures that had kicked off while still
reading not_started, every score snapshot from 2026-12-05T23:06:52Z. A workflow cannot die with a machine.

What it reads, and what each source is allowed to overwrite:
  match_channels.json      fixtures: kickoff (canonical), competition, round, canon, channels, legacy keys
  the worker's live route  status, score, minute, referee, stadium, state, source_url, read_at_utc
  the worker's live ticks  the minute as a number and the goal events behind the scorers
  match_scorers.json       scorer names and minutes when the tick events carry none
  match_center.json        the previous row is the BASE of every row: rec = dict(old), then overwrite only
                           what a source proves. Curation fields (channel_disputed lineage, fix, alias_patch,
                           merged_keys, note, stats) and the proof fields on score (verified_url, verified_at,
                           ticks_agree) survive untouched unless a source replaces them.

Rules it follows (docs/publishing-rules.md):
  * a source that fails does not fail the build: the row keeps its published state and the run names the
    source it could not read;
  * rows are never removed, and the file never publishes fewer rows than the one already published;
  * identity is the centre's own key: a source row is matched by match_key, then by the centre row's
    legacy_keys, then by canon, then by (date, normalised home, normalised away). The centre key wins, and a
    kickoff correction re-keys the row instead of leaving a key that names the old time;
  * a field no source carries keeps the published value, or stays null when it was never known.

Usage: build_match_center.py [--no-network] [--print-summary]
"""
import name_script
import status_vocab  # one status vocabulary for every lane and every comparison (2026-12-13)
import pass_order  # a pass may not read a field this build computes later (2026-12-13)
import read_attempts  # one read record for every lane: {at, url, outcome, lane} (2026-12-13)
import argparse

import apply_follow_flags  # the follow flag and its stamp, one owner for the rule
import competition_display  # one name per competition, one owner for the rule
import kickoff_policy  # which kickoff times a row may publish, one owner for the rule
import name_corrections  # the Arabic name table and the rule that applies it, one owner for both lanes
import person_name  # one matcher for a person's name, shared with the details lane
from person_name import norm as person_norm, same_name  # the same rule under the names the call sites read
import publish_guard  # a claim may not cite a page the owner forbids, and the row says what it held
import strip_banned_residue  # 2026-12-13 (owner): a placeholder row does not name the host it lost
import team_names  # one name per team id, decided once
import team_display_names  # the qualifier when two ids print the same name
import carry_mark  # a carried value says which file it came from and how old its read is
import feed_stamp  # the one owner of a feed's markers: the write clock and the read clock
from fix_competition_names import round_shape as shape_round  # one shape for a round, one owner for the rule
import channel_name_key as _name_key  # noqa: E402  one key for a channel name, the registry's own fold
import channel_early_reads  # the page read taken days ahead: the channel and the read time, never a commentator
import derived_fields  # one place lists every field derived from a stamp
import commentator_absence  # 2026-12-14: only a read of the name's own page may take a name off a row
import elgoal_weekly  # one aggregator's weekly table, as one source, never over a value a window read produced
import datetime as dt
import hashlib
import json

import arabic_fields
import os
import re
from zoneinfo import ZoneInfo
import sys
import unicodedata
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity  # noqa: E402
from freq_sources import measured_sources

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CENTER = os.path.join(ROOT, 'match_center.json')
# Owner 2026-12-15 (parent 23:27 Cairo): a build that exits 0 and writes nothing is invisible. bab8103 put a
# function definition in the middle of main(), so main() ended early and returned None - and sys.exit(None) is exit
# 0. Every run of this lane for three hours printed a hundred lines, wrote no file and reported success, while the
# app served a centre stamped 18:28:40Z. The build now says what it did in a record beside the file, and
# scripts/the_centre_says_what_it_did.py fails the run when that record and the published file disagree - or when
# "no content change" is claimed while the worker's live route carries a match this file still calls not_started.
OUTCOME = os.path.join(ROOT, 'health', 'centre_build_outcome.json')
# what this build refused and dropped, filled by derived_fields.drop_refused and carried into the outcome record
DERIVED_REFUSED = {'this_run': 0, 'total': None, 'fields': []}
# what this build cleared because the field carries a value (owner, 2026-12-18 02:11 Cairo), carried into the outcome
ABSENT_REASON = {'cleared': 0, 'fields': {}, 'remaining': 0, 'remaining_keys': []}
# goals this build typed `disallowed` from a source's own cancellation event, and rows whose list does not add up
GOALS_CANCELLED = {'typed': 0, 'without_a_goal_row': 0}
# Owner 2026-12-19 (parent 06:29 EET): `without_a_goal_row` counted what THIS build appended, so a row
# carrying 95 entries reported 0 and a reader would close the item on a file that was still wrong. The
# counters below describe the file that is about to be published: entries, the distinct events behind
# them, and how many rows carry the field.
SHRUNK_CANCELLED = {'entries': 0, 'rows': 0}
GOALS_MISMATCH = {'rows': 0, 'by_field': {}}
# a source's own event word where a player's name belongs, refused before it reaches the card as a scorer
SCORER_NAMES_REFUSED = {'labels': 0}


def record_build_outcome(kind, rows=None, marker=None, changed=None, note=None):
    """Say, in a file, what this run did to the centre. A green exit is not a statement about the file."""
    # Owner 2026-12-17 (parent 21:52 Cairo): the dropped-values file publishes, so it needs a reader and a counter in
    # the same report that already speaks for the build - otherwise it is a bin that hides a defect instead of naming
    # it. `derived_refused` is this run's count, the running total and the field names, on every exit path.
    doc = {'at': now_utc(), 'outcome': kind, 'rows': rows, 'marker': marker, 'changed': changed, 'note': note,
           'derived_refused': dict(DERIVED_REFUSED),
           'absent_reason_with_a_value': dict(ABSENT_REASON),
           'goals_cancelled': dict(GOALS_CANCELLED),
           'goals_mismatch': dict(GOALS_MISMATCH),
           'scorer_names_refused': dict(SCORER_NAMES_REFUSED)}
    try:
        os.makedirs(os.path.dirname(OUTCOME), exist_ok=True)
        with open(OUTCOME, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
    except OSError as e:
        print('::warning:: the build could not write its outcome record: %r' % (e,))
    return doc

CANDIDATES = os.path.join(ROOT, 'pipeline', 'commentator_urls.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')
VENUE_REF = os.path.join(ROOT, 'data', 'match_venue_ref.json')
# the commentators/details lane's own read of each fixture's page: a build input read from the tree
VENUE_FILL = os.path.join(ROOT, 'pipeline', 'venue_fill.json')
REFEREE_FILL = os.path.join(ROOT, 'pipeline', 'referee_fill.json')
# The one place an Arabic spelling for a referee is kept (`scripts/build_referee_names.py` writes it). Every entry
# names how the spelling was obtained (`name_ar_source`), and a reviewed one names who reviewed it and when.
REFEREE_AR_TABLE = os.path.join(ROOT, 'data', 'referee_names_ar.json')
COMMENTATOR_ABSENT = os.path.join(ROOT, 'pipeline', 'commentator_absent.json')
# the review's own decisions on fixtures whose published commentator the page does not support. A build applies
# them every cycle, so a rebuild cannot put a name back that a read took off: see
# `settle_commentator_against_its_own_page`.
COMMENTATOR_REVIEW = os.path.join(ROOT, 'pipeline', 'commentator_review.json')
# the fixtures review's own kickoff decisions: two independent hosts agreeing on a time the row does not
# publish. Applied on every build - see `settle_kickoff_against_the_review`.
KICKOFF_REVIEW = os.path.join(ROOT, 'pipeline', 'kickoff_review.json')
# `read_not_delivered` is our own gap - a page this repo read printed a name the row
# does not carry. It says nothing about the commentator, so it never becomes the card's sentence: a card reading
# "not announced yet" while a page in this repo names him is a lie the file itself disproves.
NOT_A_ROW_REASON = ('read_not_delivered', 'read_no_commentator_field')
SCORERS = os.path.join(ROOT, 'match_scorers.json')
YS_LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
# Pipeline parent 2026-12-10: the centre reads the lane that reads the page, not a copy of it. The old
# `ys_match_page.json` has no write site in the repo and stamped all 222 pages with one time.
YS_CHANNEL_LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
# The two rows that file mapped to a page on its own lowest scores (1.47 on 2026-12-10|13:30|ys:6585|ys:1068865,
# 1.4 on 2026-12-10|16:00|ys:74659|ys:5936). A page read for one fixture and filed under another gives its
# stadium and its referee to the wrong row, so those two witness nothing.
DOUBTFUL_MATCH_SCORES = (1.47, 1.4)
# The frozen copy: a file with no write site in the repo, kept only for the fields that cannot rot.
YS_FROZEN_MATCH_PAGE = os.path.join(ROOT, 'ys_match_page.json')
MATCH_DETAILS_DIR = os.path.join(ROOT, 'match_details')
FILGOAL_PAGES = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')
SCORE_BACKFILL = os.path.join(ROOT, 'data', 'score_backfill.json')
SCORE_CORRECTIONS = os.path.join(ROOT, 'data', 'score_corrections.json')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
sys.path.insert(0, os.path.join(HERE))
import score_corrections  # noqa: E402  (local module, same directory)
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from placeholder_values import not_a_placeholder, is_a_time  # noqa: E402
import channel_slot_guard
# every path this build writes. The lane that commits the result checks this list: a file a build writes and
# the lane does not commit is a file nobody will ever see, and the commit still succeeds.
WRITES = (CENTER,)

# two finished rows published a score read while the match was still being played -
# 0-1 at minute 75 (the result was 2-1) and 1-1 at minute 84 (the result was 3-2). The row was moved to finished
# after the final whistle without the score being read again, so the mid-match value stayed published. A finished
# row's score has to be a read taken at or after this minute; anything earlier is written on the row as a fact and
# counted, and the gate refuses a rise above the recorded number.
SCORE_READ_FLOOR_MIN = 95
CORRECTIONS = os.path.join(ROOT, 'data', 'channel_corrections.json')
SAT_LAYER = os.path.join(ROOT, 'match_satellite_verified.json')
FREQ = os.path.join(ROOT, 'channels_frequencies.json')

# the per-match channels[] array is drafted behind this flag. Off, every row carries exactly
# the fields it publishes today; on, a row that can prove a broadcaster carries it with its transponders.
CHANNELS_ARRAY = True

UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
LIVE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/match_live.json'
TICKS_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json'
# the worker is the first source, not the only one. While it answers 429 the file the
# app is actually reading is the published one on main, and that is newer than this checkout's copy, so the same
# two files are asked for on raw before the working tree is used.
RAW_BASE = 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/'
RAW_LIVE_URL = RAW_BASE + 'match_live.json'
RAW_TICKS_URL = RAW_BASE + 'live_ticks.json'
TIMEOUT = 30

# match_scorers types -> the vocabulary match_center already uses
SCORER_TYPE = {'normal': 'goal', 'penalty': 'penalty_goal', 'own': 'own_goal', 'disallowed': 'disallowed',
               'missed_penalty': 'penalty_missed', 'penalty_missed': 'penalty_missed'}
PROOF_FIELDS = ('source', 'side_basis', 'ticks_agree', 'verified_url', 'verified_at')


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# One identity for every lane: scripts/match_identity.py. The names below are kept so call sites do not move.
norm = match_identity.norm_team
ident = match_identity.fixture_key


class Index:
    """Resolve a source row to the centre row it belongs to, in a fixed order of evidence."""

    def __init__(self, rows):
        self.by_key = {}
        self.by_legacy = {}
        self.by_canon = {}
        self.by_ident = {}
        for r in rows:
            if r.get('match_key'):
                self.by_key.setdefault(r['match_key'], r)
            for a in (r.get('legacy_keys') or []):
                self.by_legacy.setdefault(a, r)
            if r.get('canon'):
                self.by_canon.setdefault(r['canon'], r)
            k = ident(r.get('date') or (r.get('kickoff_utc') or '')[:10], r.get('home_ar'), r.get('away_ar'))
            if k:
                self.by_ident.setdefault(k, r)

    def resolve(self, row):
        mk = row.get('match_key')
        if mk and mk in self.by_key:
            return self.by_key[mk]
        if mk and mk in self.by_legacy:
            return self.by_legacy[mk]
        if row.get('canon') and row['canon'] in self.by_canon:
            return self.by_canon[row['canon']]
        k = ident(row.get('date') or (row.get('kickoff_utc') or '')[:10],
                  row.get('home_ar') or row.get('home_name_ar'),
                  row.get('away_ar') or row.get('away_name_ar'))
        if k and k in self.by_ident:
            return self.by_ident[k]
        return None


def channel_display(ch):
    # 2026-12-07: the card shows the merged result (channel_merge.py), not one source's pair.
    for b in ch.get('broadcasts') or []:
        if b.get('channel'):
            return b['channel']
    if ch.get('channel'):
        return ch['channel']
    for p in ch.get('pairs') or []:
        if p.get('channel'):
            return p['channel']
    return None


REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')

_REGISTRY_DISPLAY = None


def registry_display_names():
    """normalised registry name -> the registry's own channel_ar, built once from the registry and nothing else.

    2026-12-07: where channel_ar is written for a resolved channel, write the registry's name, not
    the listing's string. One id was published three ways (BEIN SPORTS XTRA 1 / beIN SPORTS XTRA 1 / beIN Xtra 1)
    and 23 of the 70 registry names were Latin, so a display string was doing an identity's work.
    """
    global _REGISTRY_DISPLAY
    if _REGISTRY_DISPLAY is None:
        out = {}
        try:
            rows = json.load(open(REGISTRY, encoding='utf-8')).get('channels') or []
        except (OSError, ValueError):
            rows = []
        for c in rows:
            name = c.get('channel_ar')
            if not name:
                continue
            for s in [c.get('channel_id'), name, c.get('ledger_name')] + list(c.get('aliases_ar') or []):
                if s:
                    out.setdefault(norm_channel(s), name)
                    # 2026-12-17 (parent 01:00 EET): `norm_channel` keeps a trailing «| رياضة» segment, so the
                    # spelling «MBC شاهد | رياضة» missed the alias «MBC شاهد» and kept a name of its own on the
                    # card. `channel_name_key.key` is the repo's one fold for a channel name and it strips that
                    # segment; the index carries both keys so neither reader has to know which spelling it holds.
                    k = _name_key.key(s)
                    if k:
                        out.setdefault(k, name)
        _REGISTRY_DISPLAY = out
    return _REGISTRY_DISPLAY


# The picture-quality suffix a listing hangs on a name: «بي إن سبورت HD» and «بي إن سبورت» are one channel, and
# the registry publishes the bare name. It is stripped only when the full label is not itself in the registry, so a
# channel whose own name ends that way (`One HD`) keeps it.
QUALITY_SUFFIX_RE = re.compile(r'\s+(?:FHD|UHD|HD|SD)$', re.I)


CENTRE_NAMES_AR = os.path.join(ROOT, 'data', 'centre_channel_names_ar.json')
_CENTRE_NAMES = {}


def centre_names_ar():
    """{label key: arabic name} from data/centre_channel_names_ar.json - the centre lane's own book of names.

    Owner 2026-12-18 (parent 03:09 Cairo): the registry (`channels_frequencies.json`) belongs to the feed lane, and
    two writers on one file is how a value gets overwritten. The names this lane has a published source for live in
    its own file and are read FIRST: a name here is one a source printed, with that source beside it, and the
    registry answers for everything else. Nothing in this file is a translation - `read_at_utc` and `source_url` are
    the evidence, and an entry without both is not read.
    """
    global _CENTRE_NAMES
    if _CENTRE_NAMES:
        return _CENTRE_NAMES
    out = {}
    try:
        with open(CENTRE_NAMES_AR, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        _CENTRE_NAMES = out
        return out
    for ch in doc.get('channels') or []:
        name = str(ch.get('channel_ar') or '').strip()
        if not name or not str(ch.get('source_url') or '').strip():
            continue
        label = str(ch.get('label') or '').strip()
        if label:
            out.setdefault(norm_channel(label), name)
            out.setdefault(_name_key.key(label), name)
        # an alias is a spelling of the name the source printed, so it answers with the base name and never with a
        # numbered channel: «إيليفن سبورت» is Eleven's name, not Eleven Sports 1.
        base = str(ch.get('base_ar') or name).strip()
        for alias in ch.get('aliases') or []:
            alias = str(alias or '').strip()
            if alias:
                out.setdefault(norm_channel(alias), base)
                out.setdefault(_name_key.key(alias), base)
    _CENTRE_NAMES = out
    return out


def registry_channel_name(name):
    """The registry's channel_ar for a name the registry resolves; the name unchanged when it does not.

    2026-12-17 (parent 06:50 EET): a label that carries a picture-quality suffix is the same channel as the label
    without it. Measured on the 364 labels the lane writes: exactly one (`بي إن سبورت HD`, 2 entries) resolves this
    way and no other label changes, because the full label is tried first.
    """
    if not name:
        return name
    own = centre_names_ar()
    hit = own.get(norm_channel(name)) or own.get(_name_key.key(name))
    if hit:
        return hit
    idx = registry_display_names()
    hit = idx.get(norm_channel(name)) or idx.get(_name_key.key(name))
    if hit:
        return hit
    bare = QUALITY_SUFFIX_RE.sub('', name).strip()
    if bare and bare != name:
        return idx.get(norm_channel(bare)) or idx.get(_name_key.key(bare)) or name
    return name


def norm_channel(s):
    return ar.fold(s, marks=ar.MARKS_FULL, keep='all')


# a value that says "we do not know" is not a value: the gate lists these as placeholders and fails them
PLACEHOLDER_STATES = {'unknown', 'n/a', 'na', 'none', 'null', '-', 'غير معروف', 'غير محدد'}
# The states that say a row has no channel. They describe an absence, so a row that holds a channel cannot carry
# one: `label_channel_gaps` labels only rows without a channel, so a state written in the cycle before the channel
# arrived stayed on the row for good. Measured 2026-12-10: 17 published rows said «لم يُعلن ناقل هذه المباراة بعد»
# beside a channel name.
GAP_STATES = ('not_published_yet', 'no_broadcaster_named', 'box_overdue', 'lookup_failed', 'named_not_in_registry')

# A channel the centre publishes because an earlier build read it, written into the channels file marked
# `source: carried_forward` (channel_merge's `centre_carried`). The two files agree about the card and the row says
# what the value is, so nobody reads it as a channel a source named this cycle.
CARRIED_CHANNEL_STATE = 'carried_forward'
CARRIED_CHANNEL_NOTE = 'القناة محمولة من قراءة أقدم ولا يذكرها مصدر حيّ في هذه الدورة، والملفان متطابقان عليها'


ARABIC_RE = re.compile(r'[\u0600-\u06ff]')
LATIN_RE = re.compile(r'[A-Za-z]')
# the separators a round is written with: «الجولة 14 - مباراة الذهاب» and «الجولة 14 (مباراة الذهاب)» are one round
ROUND_SEP_RE = re.compile(r'[\-–—()\[\]]')
DESCRIPTOR_RE = re.compile(r'^(?P<brand>.*?)\s*[\(（](?P<desc>[^\)）]*)[\)）]\s*$')


def channel_brand(name):
    """The name a channel prints under, and the descriptor the feed hung on it.

    2026-12-07: some feed names arrive as "TIME Sport (free terrestrial, Egypt)". The parenthetical
    describes the platform - terrestrial, a country - and is not part of the name, so the published channel
    field carries the brand only and the descriptor keeps its own field beside it. Nothing is dropped and no
    brand is translated. A name with no trailing parenthetical is returned unchanged.
    """
    s = (name or '').strip()
    m = DESCRIPTOR_RE.match(s)
    if m and m.group('brand').strip():
        desc = m.group('desc').strip()
        # Only an English descriptor is a platform note rather than part of the name. «الوطنية (بث أرضي)» is a
        # terrestrial feed of its own in the registry, with الوطنية 1 and الوطنية 2 as separate channels, so its
 # parenthetical is what tells it apart and stays.
        if desc and ARABIC_RE.search(desc) is None and LATIN_RE.search(desc):
            return m.group('brand').strip(), desc
    return s, None


# 2026-12-17 (parent 06:47 EET): the registry lists `Premier Sports 1` as an alias of `Premier Sports 1 UK`
# (`premiersports1uk.aliases_ar`), and it also carries `premiersport1` («Premier Sport 1») as a channel of its own.
# «UK» names a different feed, not another spelling of the same one, so renaming three entries on the strength of
# that alias is a decision for the channel owner. Until the registry settles which row owns the label, it keeps the
# spelling it was published with.
NAMES_THE_REGISTRY_HAS_NOT_SETTLED = {'premier sports 1'}


def name_the_channels_from_the_registry(rec):
    """Every channel entry the card prints carries the registry's name for that channel.

    Parent 2026-12-17 06:45 EET: the first patch for this went into `project_center_from_channels.py`, which never
    writes `channels[]` - it changed nothing on a 1285-row run, and a run of this build showed the same zero: the
    entry's name is written once, when the row is first built, and then carried. `channels_for.add` reads the
    registry now, but a name that already reached the published file stays, exactly as `channel_ar` did before
    2026-12-07. This runs last, over every row, so both a carried name and a fresh one end as the registry's name.
    A name the registry does not hold is left alone, and the old spelling stays on the entry as `name_previous`.
    """
    changed = 0
    for c in rec.get('channels') or []:
        cur = c.get('name')
        if not cur or ' '.join(cur.split()).lower() in NAMES_THE_REGISTRY_HAS_NOT_SETTLED:
            continue
        got = registry_channel_name(cur)
        if got != cur:
            c['name'] = got
            if not c.get('name_previous'):
                c['name_previous'] = cur
            changed += 1
    return changed


def strip_channel_descriptors(rec):
    """A published channel field carries the brand; the descriptor the feed hung on it sits beside it.

    2026-12-07: apply_channels only fills empty fields, so a name that reached the published file once
    stays there however the source is corrected. This runs last, over every row, so both a name carried forward
    from the published file and one read from match_channels end up as the brand, and the descriptor is kept in
    channel_descriptors keyed by the brand instead of being dropped. A row with no descriptor loses the field.
    """
    descs = {}
    for fld in ('channel_ar', 'channel_primary', 'channel_alt'):
        v = rec.get(fld)
        if isinstance(v, str) and v.strip():
            brand, desc = channel_brand(v)
            if desc:
                rec[fld] = brand
                descs[brand] = desc
    others = rec.get('channel_others')
    if isinstance(others, list) and others:
        kept = []
        for v in others:
            if isinstance(v, str) and v.strip():
                brand, desc = channel_brand(v)
                if desc:
                    descs[brand] = desc
                kept.append(brand)
            else:
                kept.append(v)
        rec['channel_others'] = kept
    for e in rec.get('channels') or []:
        if isinstance(e, dict) and isinstance(e.get('name'), str):
            brand, desc = channel_brand(e['name'])
            if desc:
                e['name'] = brand
                e['descriptor'] = desc
    if descs:
        rec['channel_descriptors'] = descs
    else:
        rec.pop('channel_descriptors', None)
    return rec


def channel_ranks(ch, fallback=None):
    """The first two channels in the source's own order, and the rest kept aside.

    2026-12-07: the order is the ysscores match page order, which is the order the pairs carry and the
    order the merged broadcasts keep. First channel is channel_primary, second is channel_alt, and anything
    from the third on is stored in channel_others and never printed on the card. A row with one channel gets
    an explicit null alt; a row with no channel at all gets a null primary.
    """
    seq = []
    for b in ch.get('broadcasts') or []:
        if b.get('channel'):
            seq.append(b['channel'])
    if not seq:
        for p in ch.get('pairs') or []:
            if p.get('channel'):
                seq.append(p['channel'])
    if not seq and fallback:
        seq = [fallback]
    seen, ordered = set(), []
    for c in seq:
        k = norm_channel(c)
        if k and k not in seen:
            seen.add(k)
            ordered.append(c)
    if len(ordered) < 2:
        # the alternative broadcaster is recorded on the broadcast/pair the card prints
        # (الكأس 5 beside بي إن سبورت 3 on the AFC rows) and was never ranked, so the card lost its second line.
        for src in list(ch.get('broadcasts') or []) + list(ch.get('pairs') or []):
            alt = src.get('alternative_channel')
            k = norm_channel(alt or '')
            if alt and k and k not in seen:
                seen.add(k)
                ordered.append(alt)
                break
    return (ordered[0] if ordered else None,
            ordered[1] if len(ordered) > 1 else None,
            ordered[2:])


def channel_is_disputed(ch):
    return any(b.get('state') == 'disputed' for b in ch.get('broadcasts') or [])


def channel_dispute(ch):
    """The channel dispute as the sources stand in THIS build: a lineage, or None when they agree.

    2026-12-07: the flag was written only when empty, so a dispute raised once never
    cleared - four rows still carried it after every source had agreed, one of them a bare `true`
    with no lineage at all, which nobody could trace back to a source. A dispute is now recomputed
    on every build: it names the entries that disagree while they disagree, and it goes away the
    moment they stop. A bare true is never written - a flag that cannot name its source is not a
    finding, it is a rumour.
    """
    lineage = ch.get('channel_disputed')
    if isinstance(lineage, list) and lineage:
        return lineage
    conflict = ch.get('channel_conflict')
    if isinstance(conflict, dict) and (conflict.get('kept') or conflict.get('offered')):
        src = conflict.get('source') or None
        out = []
        if conflict.get('kept'):
            out.append({'channel': conflict['kept'], 'source': src, 'role': 'selected'})
        if conflict.get('offered'):
            out.append({'channel': conflict['offered'], 'source': src, 'role': 'conflicting'})
        return out
    out = []
    for b in ch.get('broadcasts') or []:
        if b.get('state') == 'disputed' and b.get('channel'):
            src = b.get('source_label') or ', '.join(b.get('sources') or []) or None
            out.append({'channel': b['channel'], 'source': src, 'role': 'conflicting'})
    return out or None


def set_channel_dispute(rec, ch):
    """Recompute the dispute every build, keeping a lineage that was replaced."""
    dispute = channel_dispute(ch)
    if dispute == rec.get('channel_disputed'):
        return
    previous = rec.get('channel_disputed')
    if isinstance(previous, list) and previous:
        rec['channel_disputed_previous'] = previous
    rec['channel_disputed'] = dispute


def channel_scope(ch):
    if ch.get('broadcast_scope'):
        return ch['broadcast_scope']
    for p in ch.get('pairs') or []:
        if p.get('broadcast_scope'):
            return p['broadcast_scope']
    return None


def team_id_from_canon(canon, side):
    """`2026-12-06T15:15:00Z|ys:8315|ys:8633` -> 8315 for home, 8633 for away."""
    parts = (canon or '').split('|')
    if len(parts) != 3:
        return None
    m = re.match(r'^(?:ys|365):(\d+)$', parts[1 if side == 'home' else 2].strip())
    return int(m.group(1)) if m else None


def key_side_id(match_key, side):
    """The team id the row's own key names for a side: `date|HH:MM|home|away`, `ys:102769` -> 102769.

    Only a numeric source id is read: a slug, a name or a hash names no id and returns None.
    """
    parts = str(match_key or '').split('|')
    if len(parts) != 4:
        return None
    m = re.match(r'^(?:ys|365):(\d+)$', parts[2 if side == 'home' else 3].strip())
    return int(m.group(1)) if m else None



# a row's base is the previous published row (`rec = dict(old)`), and the id fill writes only
# when the field is None - so a string id written once survived every later build, and the guard meant to correct
# it treated it as present. Ten centre rows carried '7730' instead of 7730. The published file was inheriting its
# own mistakes, and this is where that stops for the team ids.
def drop_inherited_bad_ids(rec):
    """Remove a team id that is not an int, with the reason on the row. Never coerced.

    A silent int() would let a string through looking like an id, and the evidence that it arrived wrong would be
    gone with it. The canon and key paths fill the field again, as an int, on the same pass.
    """
    dropped = {}
    for side in ('home', 'away'):
        key = '%s_team_id' % side
        val = rec.get(key)
        if val is None:
            continue
        if isinstance(val, bool) or not isinstance(val, int):
            dropped[side] = val
            rec.pop(key, None)
    if dropped:
        rec['team_id_not_int'] = {'fields': dropped,
                                  'rule': 'an id that is not an int is dropped and refilled from the canon or the '
                                          'key, never coerced'}
    return dropped


def team_id_refusal(rec):
    """Where the row's key and its canon name different clubs, and no id may be written.

    2026-12-07: a CAF fixture carried home_team_id 2529, the Saudi Al Hilal, because its canon said 2529 while
    its own key said ys:102769 (الهلال السوداني, Omdurman). The key had been corrected and the canon never was, and
    the id was filled from the stale side, so the card drew a Saudi badge on an African fixture. When the two
    disagree the id is left empty with the reason on the row: nothing drawn beats the wrong badge, and the
    disagreement is the thing that has to be fixed. This is the refusal path, not a general applier.
    """
    out = {}
    for side in ('home', 'away'):
        k = key_side_id(rec.get('match_key'), side)
        c = team_id_from_canon(rec.get('canon'), side)
        if k is not None and c is not None and k != c:
            out[side] = ('match_key names ys:%d, canon names ys:%d: team id left empty until the two agree'
                         % (k, c))
    return out


def canon_for(kickoff, canon):
    """`canon` is `<kickoff>|<side>|<side>`, so its time must be the kickoff this row publishes."""
    parts = (canon or '').split('|')
    if len(parts) != 3 or not kickoff:
        return canon
    return '|'.join([kickoff] + parts[1:])


def rekey(rec, kickoff):
    """A kickoff correction re-keys the row: the key names the time, so leaving it would name the old one."""
    old = rec.get('match_key') or ''
    parts = old.split('|')
    if rec.get('canon'):
        rec['canon'] = canon_for(kickoff, rec['canon'])
    if len(parts) != 4 or not kickoff:
        return
    hhmm = kickoff[11:16]
    if parts[1] == hhmm:
        return
    new = '|'.join([kickoff[:10], hhmm, parts[2], parts[3]])
    if new == old:
        return
    legacy = list(rec.get('legacy_keys') or [])
    if old not in legacy:
        legacy.append(old)
    rec['legacy_keys'] = legacy
    rec['match_key_previous'] = old
    rec['match_key'] = new


def rekey_unknown(rec):
    """A row whose kickoff is not known is keyed `date|NA|home|away`: the key names a time, and this row has none.

    The published file already carries rows keyed that way - nine of them, all `kickoff_time_unknown` - so the app
    reads the shape. What it must never carry is a key that names 15:00 on a row whose `kickoff_utc` is null: that
    is two answers to one question, and the key is the one a screen sorts and deeplinks by. The key it leaves stays
    in `legacy_keys` and `match_key_previous`, the same record a kickoff correction keeps.
    """
    old = rec.get('match_key') or ''
    parts = old.split('|')
    if len(parts) != 4 or parts[1] == 'NA':
        return old
    legacy = list(rec.get('legacy_keys') or [])
    if old not in legacy:
        legacy.append(old)
    rec['legacy_keys'] = legacy
    rec['match_key_previous'] = old
    rec['match_key'] = '|'.join([parts[0], 'NA', parts[2], parts[3]])
    # `canon` for a row with no time is the key itself: measured on the nine rows the file already publishes as
    # `not_announced`, every one of them carries canon `date|NA|id|id` - the same string as its match_key, not the
    # `instant|id|id` form a timed row carries. A canon that kept the old instant would name a time the row has just
    # said it does not know.
    rec['canon'] = rec['match_key']
    # Owner 2026-12-18 (parent 02:41 Cairo): the NA key is honest and the reason is already on the row, but the row
    # did not carry the two fields the gate's shape rule reads to excuse it (`kickoff_time_unknown`,
    # `kickoff_state: not_announced`), so `2027-01-08|NA|ys:102049|ys:101745` was reported as a key the app cannot
    # split. The row now states the same thing in the fields the rule reads, instead of the rule being widened.
    rec['kickoff_time_unknown'] = True
    rec['kickoff_state'] = 'not_announced'
    # Owner 2026-12-18 (parent 13:19 Cairo): «ولو المصدر بيقول «الموعد لم يعلن» — ده سبب مسمّى، ويتكتب. ولو المصدر
    # عنده وقت ونحن مش قادرين نقراه — ده عيبنا، ويتصلح.» The row said `not_announced` and named nothing that said so.
    # `kickoff_source` carries the reader's own words for this row, or `no_source_states_a_time` when nothing did - the
    # difference between "the page has no time" and "we could not read the time it has" is the difference between a
    # closed item and ours.
    rec['kickoff_source'] = (rec.get('kickoff_source') or rec.get('kickoff_read_from')
                             or rec.get('source') or 'no_source_states_a_time')
    return rec['match_key']


def apply_channels(rec, ch):
    """Fixtures, kickoff, canon and channels. Only fills what is empty; a kickoff correction re-keys."""
    k = ch.get('kickoff_utc')
    if k and k != rec.get('kickoff_utc'):
        rec['kickoff_utc'] = k
        rekey(rec, k)
    if not rec.get('competition_ar'):
        rec['competition_ar'] = competition_display.display_ar(ch.get('competition'))
    if not rec.get('competition_full_ar'):
        rec['competition_full_ar'] = ch.get('competition_full_ar')
    if not rec.get('round_ar'):
        # A round comes from a page that states it. Never from where the row sits in the file, and never from the
        # match date: an invented round number is worse than no round at all. A row whose round nobody can point at
        # is drawn with no round header and says why in `round_ar_absent`.
        rec['round_ar'] = ch.get('round_ar')
        # 2026-12-18 (parent 16:42 Cairo): the round and the word for where it came from are one write. Measured on
        # the served centre (903 rows, 14:33:00Z): round_ar empty on 495 and round_source on 0 rows, so a row that
        # has no round and a row whose round was dropped look identical in the file - the split the owner asked for
        # ("correctly empty" against "a defect") could not be made at all. A fill that names the file it read is a
        # row a reader can check; a fill that leaves it blank is the same silence as a removal.
        if rec.get('round_ar'):
            rec['round_source'] = ch.get('round_source') or 'match_channels.json'
    if not rec.get('canon'):
        rec['canon'] = canon_for(rec.get('kickoff_utc'), ch.get('canon'))
    listed = channel_display(ch)
    resolved = registry_channel_name(listed)
    if not rec.get('channel_ar'):
        rec['channel_ar'] = resolved
        if listed and listed != rec['channel_ar']:
            rec['channel_as_listed'] = listed
    elif rec.get('channel_ar'):
        # the registry rename never reached a row that already had a name, because the
        # name was only ever written when the field was empty. A Latin label on an Arabic bar is a display defect,
        # so the row takes the registry's Arabic name for the channel it already resolves to, and keeps the label it
        # replaced.
        #
 #, same day: an Arabic name the registry lists as another spelling of a channel it
        # has a canonical name for is the same defect in Arabic. The row printed «دبي الرياضية» where the registry's
        # channel is «دبي الرياضية 1», and both spellings are the one channel, so the card printed a name the app's
        # own registry does not use. The rule here is narrow on purpose: the row's own name is resolved through the
        # registry, so the change is a spelling the registry itself declares, never a guess at which channel the row
        # means. A name the registry does not know is left alone, and a name a correction set stays as corrected.
        cur = rec['channel_ar']
        own = registry_channel_name(cur)
        target = None
        if not rec.get('channel_ar_renamed_from'):
            # a name data/name_corrections.json set is a written judgement, not a spelling the registry can
            # overrule: the correction keeps the field and this rule leaves it alone
            if own and own != cur:
                target = own
            elif LATIN_RE.search(cur) and resolved and not LATIN_RE.search(resolved):
                target = resolved
        if target:
            rec['channel_ar_previous'] = cur
            rec['channel_ar'] = target
            if listed and listed != target:
                rec['channel_as_listed'] = listed
    # the card said «لم يعلن المعلق بعد» on every fixture while the pair record and
    # broadcasts[] carried the name. A blank that means "we have it and do not serve it" is the same defect as a
    # wrong value, so the row takes the commentator from the broadcast the card prints, then from the pair.
    # the object the name came from travels with it, because that object is where the page and the read time
    # live - and until 2026-12-10 the name was taken out of it and the page left behind.
    ch_comm, ch_comm_from = None, None
    if ch.get('commentator_ar'):
        ch_comm, ch_comm_from = ch['commentator_ar'], ch
    else:
        for b in ch.get('broadcasts') or []:
            if b.get('commentator_ar'):
                ch_comm, ch_comm_from = b['commentator_ar'], b
                break
        if ch_comm is None:
            for p in ch.get('pairs') or []:
                if p.get('commentator'):
                    ch_comm, ch_comm_from = p['commentator'], p
                    break
    # commentator_ar carried the channel on one row - the card read «StarzPlay» as the
    # commentator beside the channel «ستارزبلاي» - and the value survived every rebuild because a row only ever took
    # a commentator into an empty field, so a wrong one was never looked at again. A channel name, a platform or a
    # registry name is not a person: the value is dropped, kept as the value it replaced, and the source's own
    # commentator is read instead.
    channel_words = {norm_channel(x) for x in (
        listed, resolved, ch.get('channel'), rec.get('channel_ar'),
        *(b.get('platform') for b in ch.get('broadcasts') or []),
        *(b.get('channel') for b in ch.get('broadcasts') or [])) if x}
    if rec.get('commentator_ar') and norm_channel(rec['commentator_ar']) in channel_words:
        rec['commentator_ar_previous'] = rec['commentator_ar']
        rec['commentator_ar'] = None
    if ch_comm and norm_channel(ch_comm) in channel_words:
        ch_comm = None
    # the channel lane is asked again on every build. Its commentator reaches a row that
    # already carries one, and the name it replaces stays visible as commentator_ar_previous.
    set_commentator(rec, ch_comm, 'match_channels', 'match_channels.json',
                    witness=channel_commentator_witness(ch_comm_from))
    # 2026-12-10 (parent): «غير مدرج» is a sentence about absence, and it was served inside `commentators` as if
    # it were a name - 12 of 699 rows on the centre. The entry keeps the channel it belongs to, because "this
    # channel listed nobody" is the finding, and its name becomes None. The word never leaves this function.
    if rec.get('commentators'):
        scrubbed = []
        for _entry in rec['commentators']:
            if not isinstance(_entry, dict):
                scrubbed.append(_entry)
                continue
            _e = dict(_entry)
            if _e.get('commentator_ar') and not not_a_placeholder(_e.get('commentator_ar')):
                _e['commentator_ar'] = None
            scrubbed.append(_e)
        rec['commentators'] = scrubbed
    # the row served an empty commentator with no word on why, so a card could not tell "nobody
    # listed one" from "not announced yet". The state travels with the pair that was read; a row that has a name has
    # an announced commentator whatever the pair said before.
    #
    # 2026-12-10 (parent): a state is derived from the name, never inherited. Six served rows said
    # `commentator_state: announced` with `commentator_ar` null, and the row's own `commentators` entry said
    # «غير مدرج» - the field contradicted the evidence printed beside it. The rule above only ever wrote a state
    # into an empty one, so an `announced` set by an earlier build outlived every rebuild that had no name for the
    # row: a state that is only written where there is none is a state nobody re-reads. `announced` is not
    # inheritable - a row without a name takes the state its read supports, and `not_listed` when a list was read
    # and named nobody.
    # 2026-12-10: a name read from goal.com is a real name off a real site, so it stays on the
    # card - and it says on the row that the site it came from is not one this repo reads any more, so nobody
    # counts it as confirmed by a source we can re-check. Dropping the name would be a lie the other way.
    if rec.get('commentator_ar') and goal_com_sourced(ch, rec['commentator_ar'],
                                                      rec.get('commentator_provenance')):
        rec['commentator_source_state'] = 'source_not_currently_readable'
    elif rec.get('commentator_source_state') == 'source_not_currently_readable':
        rec.pop('commentator_source_state', None)
    # 2026-12-12 (parent): a name in the list is a name. `commentator_ar` is null by design when commentators[]
    # holds more than one entry, so the state was derived from a field that is empty on purpose, and six rows went
    # out saying `not_listed` with a commentator printed beside them - the field contradicting the evidence next to
    # it, which is the exact defect the 2026-12-10 note above this block was written for.
    _list_names = [c.get('commentator_ar') for c in (rec.get('commentators') or []) if isinstance(c, dict)]
    named_commentator = (not_a_placeholder(rec.get('commentator_ar'))
                         or any(not_a_placeholder(n) for n in _list_names))
    if named_commentator:
        rec['commentator_state'] = 'announced'
        # a reason that says the page printed no name cannot sit beside a name. The page's own answer belongs in
        # commentator_page_state, which is the field that holds it; state_reason says why the STATE is what it is.
        if str(rec.get('state_reason') or '').strip():
            if not rec.get('commentator_page_state'):
                rec['commentator_page_state'] = 'page_read_no_name'
            rec.pop('state_reason', None)
    else:
        source_state = str(ch.get('commentator_state') or '').strip()
        carried_state = str(rec.get('commentator_state') or '').strip()
        # 2026-12-13: `beyond_source_horizon` is a property of the kickoff, not an answer any lane gave, so it may
        # not be inherited as one. It was, and the word outlived the horizon it describes: 25 rows on the 18:41
        # build carried it with a kickoff 144 to 167 hours out, inside the 7-day horizon this build already uses.
        # A derived word that is also inheritable can only move one way, which is the defect `announced` had on
        # 2026-12-10. The carried word is skipped here and the row takes back the word its own evidence supports.
        kept_state = next((s for s in (source_state, carried_state)
                           if s and s.lower() != 'announced' and s.lower() not in PLACEHOLDER_STATES
                           and s != 'beyond_source_horizon'), None)
        if kept_state and carried_state == 'beyond_source_horizon':
            rec['commentator_state_was_outside_horizon'] = True
        if kept_state:
            rec['commentator_state'] = kept_state
        elif rec.get('commentators') or (ch or {}).get('pairs'):
            # a list was read and printed nobody: that finding is worth serving as a state, so a card can say
            # "no commentator listed" instead of "yet"
            rec['commentator_state'] = 'not_listed'
        else:
            rec['commentator_state'] = None
            # a placeholder is not a value the row replaced, so it is not kept as one either. The rule is the
            # 2026-12-07 one; it runs here because a state that is not a placeholder leaves this branch before the
            # placeholder block below can see it.
            if (carried_state or source_state).lower() in PLACEHOLDER_STATES:
                rec.pop('commentator_state_previous', None)
    # the served centre carried commentator_state "unknown" on 18 rows and the gate is
    # right to fail a placeholder. A word that says nothing is not a state: it becomes null, and the card says
    # nothing rather than a placeholder.
    if str(rec.get('commentator_state') or '').strip().lower() in PLACEHOLDER_STATES:
        # a placeholder is not a value the row replaced, so it is not kept as one either.
        # Recording it under commentator_state_previous put "unknown" back into a rendered field and the feed gate
        # failed the whole centre on 18 rows - the same placeholder one key over. It is dropped, and the row says
        # nothing about a state it never had.
        rec['commentator_state'] = None
        rec.pop('commentator_state_previous', None)
    # 2026-12-12 (parent): the channel layer's word was winning over the row's own, so a fixture 8 to 12 days out
    # came back `not_announced_yet` on the next build - 26 rows on the 16:31:45Z build, every one of them outside
    # the 7-day horizon. The horizon word is a property of the fixture's kickoff, not of what any lane last said
    # about the page, so it is derived here on every build and it wins.
    if not named_commentator and _outside_commentator_horizon(rec):
        rec['commentator_state'] = 'beyond_source_horizon'
    if not rec.get('broadcast_scope'):
        rec['broadcast_scope'] = channel_scope(ch)
    # the source is authoritative for the channel line, so the ranks are recomputed on
    # every build. Filling only what was empty let a stale alternative survive: أبها kept «ثمانية» beside
    # «قنوات ثمانية» after the source had one row. A line that changes keeps the one it replaced.
    _p, _a, _o = channel_ranks(ch, rec.get('channel_ar') or channel_display(ch))
    if _p and (_p, _a, _o) != (rec.get('channel_primary'), rec.get('channel_alt'), rec.get('channel_others')):
        if rec.get('channel_primary') or rec.get('channel_alt') or rec.get('channel_others'):
            rec['channel_line_previous'] = {'channel_primary': rec.get('channel_primary'),
                                            'channel_alt': rec.get('channel_alt'),
                                            'channel_others': rec.get('channel_others')}
        rec['channel_primary'], rec['channel_alt'], rec['channel_others'] = _p, _a, _o
    set_channel_dispute(rec, ch)
    # a row that holds a channel cannot also say no channel was named, and a name we
    # have resolved is not still unresolved. The gap state and its note belong to a row without a channel, so they
    # are cleared when one arrives; the name the source printed moves to `channel_as_listed`, where the row records
    # what it was called, instead of sitting in `channel_name_unresolved` as if the question were still open.
    if (rec.get('channel_ar') or '').strip():
        if str(rec.get('channel_state') or '').strip() in GAP_STATES:
            rec.pop('channel_state', None)
            rec.pop('channel_state_note_ar', None)
        listed_name = str(rec.get('channel_name_unresolved') or '').strip()
        if listed_name:
            if not (rec.get('channel_as_listed') or '').strip():
                rec['channel_as_listed'] = listed_name
            rec.pop('channel_name_unresolved', None)
    # the channel lane reads the stadium and the referee off the page it already reads
    # for the channels, so it owns these two fields and may replace its own older value - a correction on that page
    # could never reach a row that already had a name. ch['stadium'] is the Latin name: a Latin string is never
    # written into an Arabic field, so an empty field is the honest answer there.
    set_venue_name(rec, 'stadium_ar', ch.get('venue_ar'), 'match_channels', 'match_channels.json')
    set_venue_name(rec, 'referee_ar', ch.get('referee_ar'), 'match_channels', 'match_channels.json')
    if rec.get('home_team_id') is None:
        rec['home_team_id'] = team_id_from_canon(rec.get('canon') or ch.get('canon'), 'home')
    if rec.get('away_team_id') is None:
        rec['away_team_id'] = team_id_from_canon(rec.get('canon') or ch.get('canon'), 'away')
    if rec.get('home_fotmob_id') is None:
        rec['home_fotmob_id'] = ch.get('fotmob_home_id')
    if rec.get('away_fotmob_id') is None:
        rec['away_fotmob_id'] = ch.get('fotmob_away_id')
    # the channel row carries this field on 37 of 1,065 rows, so a fixture with no
    # id on a side is filled from the club map, never overwritten, and the row says where the id came from.
    _fm_map = fotmob_team_map()
    for _side in ('home', 'away'):
        fill_fotmob_team_id(rec, _side, _fm_map)
    legacy = list(rec.get('legacy_keys') or [])
    for a in ([ch.get('match_key')] + list(ch.get('legacy_keys') or [])):
        if a and a != rec.get('match_key') and a not in legacy:
            legacy.append(a)
    rec['legacy_keys'] = legacy or None


FOTMOB_TEAM_MAP = 'data/fotmob_team_ids.json'
_FOTMOB_MAP_CACHE = None
_FOTMOB_MAP_PATH = None


def fotmob_team_map():
    """ys team id -> FotMob team id, from the club map the resolver writes.

    2026-12-09: the centre copied `fotmob_home_id` off the channel row and read nothing else, so
    503 of the 740 followed fixtures carried no FotMob team id on one side or both and form and h2h could not be
    read for them - the channel file has that field on 37 of 1,065 rows. The map binds a club's ys id to its FotMob
    id from a match page the repo has already proved is the fixture. A map that is not there is not a failed build:
    the centre works without it and says so, because the match list must not stop for a file it can do without.
    """
    global _FOTMOB_MAP_CACHE, _FOTMOB_MAP_PATH
    # The cache is keyed by the path it was read from, not just by "already read once": a build reads it once per row,
    # but the same process is also used to prove that a missing map is not a failed build, and an unkeyed cache handed
    # that check the map it had just loaded. One read per path, not one read per process.
    path = os.path.join(ROOT, FOTMOB_TEAM_MAP)
    if _FOTMOB_MAP_CACHE is not None and _FOTMOB_MAP_PATH == path:
        return _FOTMOB_MAP_CACHE
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except Exception:
        print('FOTMOB_TEAM_MAP missing: no FotMob team id is filled from %s this run' % FOTMOB_TEAM_MAP)
        return {}
    out = {}
    for ys_id, row in (doc.get('teams') or {}).items():
        if isinstance(row, dict) and row.get('status') == 'bound' and str(row.get('fotmob_team_id') or '').isdigit():
            out[str(ys_id)] = row
    _FOTMOB_MAP_CACHE = out
    _FOTMOB_MAP_PATH = path
    return out


def fill_fotmob_team_id(rec, side, mapping):
    """Fill one side's FotMob team id from the map when nothing else set it.

    The owner's three rules (2026-12-09 01:47): never write over an id that is already there, say where a filled id
    came from and when it was read, and never fail when the map is missing.
    """
    key = '%s_fotmob_id' % side
    if rec.get(key) not in (None, ''):
        return False
    row = mapping.get(str(rec.get('%s_team_id' % side) or ''))
    if not row:
        return False
    rec[key] = int(row['fotmob_team_id'])
    rec['%s_fotmob_id_source' % side] = 'map'
    rec['%s_fotmob_id_read_at_utc' % side] = row.get('read_at_utc')
    return True


def no_negative(v):
    """A goal count, or None. A source prints -1 for 'no score', and a served card must never show minus one.

    2026-12-07 (gate): a postponed fixture reached the centre with -1 folded into its score. Refused here
    as well as at the mirror writer, because this file is also built from a published copy.
    """
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    return None


# a match decided on penalties says so in words. The minute the kicks began
# ("120'") is where the clock stopped, not how the match ended, and a card that prints it as the result's note
# tells the reader the match was still going.
SHOOTOUT_DECIDED_AR = 'انتهت بركلات الترجيح %d-%d'

POSTPONED_WORDS = ('postponed', 'postponement', 'مؤجل', 'مؤجلة', 'تأجيل', 'تأجلت', 'تم التأجيل')
CANCELLED_WORDS = ('cancelled', 'canceled', 'abandoned', 'ملغاة', 'ملغي', 'ألغيت', 'إلغاء')


def _whole(v):
    """True for a whole number, False for True/False, a float, a string or None."""
    return isinstance(v, int) and not isinstance(v, bool)


def tick_void_state(tick):
    """postponed / cancelled when the tick's own status text says so, else None.

    2026-12-07 (gate): the lane's `status` read FT while its status text read Postponed, so the card said
    finished for a match that never kicked off. The text is the source's own word and it wins over the folded
    status, because a folded status has no value for 'did not happen'.
    """
    if not isinstance(tick, dict):
        return None
    text = str(tick.get('status_text') or '').strip().lower()
    for w in POSTPONED_WORDS:
        if w in text:
            return 'postponed'
    for w in CANCELLED_WORDS:
        if w in text:
            return 'cancelled'
    return None


def merge_score(rec, lv):
    """Keep the published snapshot when the live row has no score; keep the proof fields either way."""
    old = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    new = lv.get('score') if isinstance(lv.get('score'), dict) else {}
    home = no_negative(new.get('home', lv.get('score_home')))
    away = no_negative(new.get('away', lv.get('score_away')))
    if home is None and away is None:
        return
    s = dict(old)
    s['home'] = home
    s['away'] = away
    s['as_of'] = new.get('as_of') or lv.get('score_as_of_utc') or lv.get('read_at_utc')
    for f in PROOF_FIELDS:
        if s.get(f) is None and new.get(f) is not None:
            s[f] = new[f]
    # a published score has to name who published it, and source is a proof field.
    # A live row that carries numbers but no proof block was landing as a score with an empty source. The numbers are
    # the live lane's, so the block names the lane - and the source the lane itself names when it names one - rather
    # than publishing a result nobody can check or dropping a result the card needs.
    if not s.get('source'):
        _src = str(lv.get('status_source') or '').strip()
        s['source'] = 'live-lane/' + (_src or 'unstated')
    rec['score'] = s


def clock_in_zone_to_utc(raw, zone, near_utc=None):
    """A clock a page printed, read in the zone it was read in, as the UTC instant it names.

    The centre carries the read that backs a kickoff, and it has to be able to ask the one question that decides
    whether a record's value or its clock is the field that moved. `near_utc` is the instant the answer is expected
    near - the row's own kickoff - because a clock alone carries no date and a fixed day would put every answer in
    January. The nearest of the three candidate days is returned, so a clock that crosses midnight in UTC still lands
    on the right one.

    Returns None when it cannot answer - no clock, no zone, a zone this box does not know, a clock it cannot parse -
    and a None is never treated as agreement. The feed gate asks the same question of the same fields
    (`check_clock_zone`), so this is the same arithmetic; a test holds the two to each other on the real rows.
    """
    if not raw or not zone:
        return None
    s = str(raw).strip()
    low = s.lower()
    if low == 'noon':
        minutes = 12 * 60
    elif low == 'midnight':
        minutes = 0
    else:
        m = re.match(r'^(\d{1,2}):(\d{2})\s*(ص|م|AM|PM|am|pm)?$', s)
        if not m:
            return None
        h, mi = int(m.group(1)), int(m.group(2))
        ap = m.group(3)
        if ap in ('م', 'PM', 'pm') and h != 12:
            h += 12
        if ap in ('ص', 'AM', 'am') and h == 12:
            h = 0
        minutes = h * 60 + mi
    try:
        tz = ZoneInfo(str(zone))
    except Exception:
        return None
    anchor = None
    if near_utc:
        try:
            anchor = dt.datetime.fromisoformat(str(near_utc).replace('Z', '+00:00'))
        except ValueError:
            anchor = None
    anchor = anchor or dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    best = None
    for shift in (-1, 0, 1):
        day = (anchor + dt.timedelta(days=shift)).date()
        local = dt.datetime(day.year, day.month, day.day, tzinfo=tz) + dt.timedelta(minutes=minutes)
        cand = local.astimezone(dt.timezone.utc)
        if best is None or abs((cand - anchor).total_seconds()) < abs((best - anchor).total_seconds()):
            best = cand
    return best.strftime('%Y-%m-%dT%H:%M:%SZ')


# A family, not a proof. Eleven rows carried a record whose clock and value agreed with each other and whose value sat
# exactly eight hours behind the kickoff the row publishes, with the clock stored in Asia/Riyadh - and in every one that
# was read against a second source the row was right and the record was the thing that was wrong. Eight hours is also
# the December offset of America/Los_Angeles, which is the shape of writing a Los Angeles wall clock down as UTC, and
# the clock beside it then agrees because it was drawn from the same wrong value. That mechanism is a hypothesis; the
# condition below is the family as measured, which is why it names the zone rather than trying to infer a writer.
RIYADH_8H_ZONE = 'Asia/Riyadh'
RIYADH_8H_GAP_S = 8 * 3600

# Rows the family would take and evidence has not reached. A rule that quietly corrects a row nobody read is how a
# number gets made up, so the row is named here and stays uncorrected until a second source for it is in hand.
RIYADH_8H_HELD = {
    '2026-12-12|19:00|ys:101633|ys:102134':
        'no second source yet: the CAF Confederation Cup is not on ESPN or fbref, and 365 alone is one origin',
}


def _riyadh_eight_hours(x, kickoff_utc):
    """A record whose own clock agrees with its value, eight hours behind the row, in the one zone we measured.

    It has to be self-consistent first: a record whose clock does not reach its own value is a different defect and it
    is not this rule's business. Anything outside the family is left alone, including the two rows that are nine and
    one hours out and the one whose clock is half an hour off - those are individual and stay individual.
    """
    if str(x.get('source_display_zone') or '') != RIYADH_8H_ZONE:
        return False
    value = str(x.get('value_utc') or '')
    kickoff = str(kickoff_utc or '')
    if not value or not kickoff:
        return False
    if clock_in_zone_to_utc(x.get('raw_clock'), x.get('source_display_zone'), value) != value:
        return False
    try:
        gap = (dt.datetime.fromisoformat(kickoff.replace('Z', '+00:00'))
               - dt.datetime.fromisoformat(value.replace('Z', '+00:00'))).total_seconds()
    except ValueError:
        return False
    return gap == RIYADH_8H_GAP_S


def _settled_kind_fields(x):
    """The kind a corrected record carries, and the word it replaced when that word was not one the policy defines.

    Pipeline parent 2026-12-11: `test_a_value_the_clock_proves_wrong_is_corrected_and_its_kind_is_named` errored with
    `KeyError: 'kind_was'`. Two branches below can change the kind - a correction that settles the value on the row's
    clock, and the branch that renames a word outside `kickoff_policy.KINDS` - and only the second recorded what the
    word was. When the first fired on a record whose kind was undefined it replaced the word before the second branch
    could read it, so the row said `listing_read` and never said it used to say `restore`: the correction erased the
    evidence of the defect it corrected. Both branches now go through here, so a kind that changes says what it was.
    """
    was = str(x.get('kind') or '')
    out = {'kind': _kind_for_a_settled_record(x)}
    if was and was not in kickoff_policy.KINDS:
        out['kind_was'] = was
    return out


def _kind_for_a_settled_record(x):
    """The kind a record carries once its own clock has settled it.

    Owner 2026-12-11: "الـentry اللي بيقول اتصلحت لازم يقول من فين جه الوقت بعد التصليح، مش قبله." A settled record is the
    read whose clock and zone reach the published time, so it names that read's kind. A word outside
    `kickoff_policy.KINDS` - the `restore` a repair that no longer exists in this tree wrote - is not a kind at all,
    and a row that carries one says where its time came from in a vocabulary nobody can read.
    """
    kind = str(x.get('kind') or '')
    if kind in kickoff_policy.KINDS:
        return kind
    feed = str(x.get('feed') or '')
    url = str(x.get('url') or '')
    if feed.startswith('ys_day') or 'match_date_to' in url:
        return kickoff_policy.KIND_LISTING_READ
    return kickoff_policy.KIND_OWN_READ


def settle_carried_sources(rec):
    """Correct a carried record whose own clock proves its value moved. Returns True when one moved.

    Only the provable case: the entry's clock, read in the entry's zone, is the kickoff the row publishes while the
    value beside it is something else. Then the value is the field that is wrong and the correction is arithmetic on
    the row's own record, with the old value kept so the correction can be checked. A read whose clock and value agree
    with each other and not with the row is a disagreement between sources, and it is left exactly as it stands.
    """
    moved = False
    out = []
    for x in (rec.get('kickoff_sources') or []):
        # A record the first shape of the rule already moved: put its value back where the page left it and keep the
        # correction beside it. Without this the rows it touched stay self-contradictory, because the value it wrote
        # is not the value its own clock reaches.
        # A value that was moved and put back leaves `value_utc_was` saying what the value already says. It is not a
        # record of anything then, and a field that repeats its neighbour is how a reader learns to skip fields.
        if isinstance(x, dict) and x.get('value_utc_was') and str(x.get('value_utc')) == str(x['value_utc_was']):
            x = {k: v for k, v in x.items() if k != 'value_utc_was'}
        if isinstance(x, dict) and x.get('value_rule') == 'riyadh_8h' and x.get('value_utc_was') \
                and str(x.get('value_utc')) != str(x['value_utc_was']):
            _back = x['value_utc_was']
            x = {k: v for k, v in x.items() if k != 'value_utc_was'}
            x = dict(x, value_utc=_back, value_utc_expected=str(rec.get('kickoff_utc')))
            moved = True
        if isinstance(x, dict) and x.get('value_utc') and rec.get('kickoff_utc') \
                and str(x['value_utc']) != str(rec['kickoff_utc']):
            conv = clock_in_zone_to_utc(x.get('raw_clock'), x.get('source_display_zone'), rec.get('kickoff_utc'))
            if conv and conv == str(rec['kickoff_utc']):
                x = dict(x, value_utc=conv, value_utc_was=x['value_utc'], value_rule='clock',
                         **_settled_kind_fields(x))
                moved = True
            elif str(rec.get('match_key') or '') not in RIYADH_8H_HELD \
                    and _riyadh_eight_hours(x, rec.get('kickoff_utc')):
                # The value is NOT rewritten. It agrees with the clock beside it, and moving it alone leaves a record
                # whose clock no longer converts to its own value - which is the check that named these rows in the
                # first place. Measured after the first shape of this rule ran: eleven records corrected, and the
                # gate's conversion count went from six to twelve because every corrected row now contradicted
                # itself. The correction is recorded as what the kickoff should have been, beside the read as read.
                x = dict(x, value_utc_expected=str(rec['kickoff_utc']), value_rule='riyadh_8h',
                         **_settled_kind_fields(x))
                moved = True
        if isinstance(x, dict) and str(x.get('kind') or '') and str(x.get('kind')) not in kickoff_policy.KINDS:
            # An unknown word is a defect on its own, whether or not the value moved: the row says where its time came
            # from in a vocabulary nobody can read. Three of the seven carried a value that already agreed with the
            # row, so the correction branches above never reached them.
            x = dict(x, kind=_kind_for_a_settled_record(x), kind_was=str(x.get('kind')))
            moved = True
        out.append(x)
    if moved:
        rec['kickoff_sources'] = out
    return moved


def carry_fixture_source(rec, src):
    """Move the record of the read behind this kickoff from the lane's row onto the centre row.

    2026-12-08: the record travels with the row. When a lane publishes the read behind the
    time - `fixture_layer_source` for the one listing it came from, or a `kickoff_sources` list when more than one
    source spoke - the centre carries it unchanged and `kickoff_policy.record_source` names the kind from it. When
    the lane publishes nothing, nothing is invented here and the row stays `unrecorded` exactly as published.

    Measured 2026-12-08: `match_channels.json` already carries that record on 38 rows - feed ys_day, the day
    listing's url, its read time and match id - and the centre never read it, so all 38 published `unrecorded`
    while a published file named the read. Both lanes are read here for that reason, the live row first.

    A record whose own value disagrees with the row's kickoff is not carried: the row's time then came from
    somewhere other than that read, and naming the read as its source would be the wrong pointer. It is counted
    as `disagree` so the number is visible rather than silent.
    """
    if rec.get('kickoff_sources'):
        # A row that already carries a list is the one a later rule never reaches: `prev_doc` carries it forward and
        # this function returns before it looks at it, so a value the row's own clock proves wrong would sit there
        # for good. Settle what the row carries, every build, and say when a value moved.
        return 'kept_corrected' if settle_carried_sources(rec) else 'kept'
    fl = (src or {}).get('fixture_layer_source')
    if isinstance(fl, dict) and fl.get('url') and fl.get('read_at_utc'):
        value = fl.get('value_utc') or (src or {}).get('kickoff_utc')
        if value and rec.get('kickoff_utc') and str(value) != str(rec['kickoff_utc']):
            return 'disagree'
        entry = dict(fl, value_utc=value or rec.get('kickoff_utc'))
        # the record the fixture layer wrote before this change names its feed and not its kind; a ys_day listing
        # is a listing read by definition, and a record whose kind cannot be named is not carried at all.
        entry.setdefault('kind', 'listing_read' if str(fl.get('feed') or '').startswith('ys_day') else None)
        if not entry.get('kind'):
            return 'none'
        rec['kickoff_sources'] = [entry]
        return 'carried'
    listed = (src or {}).get('kickoff_sources')
    if isinstance(listed, list):
        # The list path is the sibling of the single-record path above, and it carried every entry with a url and a
        # read time without ever comparing the value - so the agreement rule that guards one branch did not guard
        # this one. Six rows carried a record whose value_utc sat 9 h from the kickoff they publish, five of them
        # with a clock and zone that convert to that kickoff exactly, and the gate named the six as a conversion
        # that does not convert.
        kept = []
        for x in listed:
            if not (isinstance(x, dict) and x.get('url') and x.get('read_at_utc')):
                continue
            v = x.get('value_utc')
            if v and rec.get('kickoff_utc') and str(v) != str(rec['kickoff_utc']):
                conv = clock_in_zone_to_utc(x.get('raw_clock'), x.get('source_display_zone'), rec.get('kickoff_utc'))
                if conv and conv == str(rec['kickoff_utc']):
                    # The page's own clock, read in the zone it was read in, is the kickoff the row publishes: the
                    # value beside it is the field that is wrong, and the correction is arithmetic on the row's own
                    # record, not a new read. The old value is kept so the correction can be checked.
                    x = dict(x, value_utc=conv, value_utc_was=v)
                # Else the clock and the value agree with each other and not with the row: this read says the row's
                # time came from somewhere else. That is evidence of a disagreement, not an arithmetic slip, and
                # dropping it here would destroy the only record of it. Kept as it stands; counted, not corrected.
            kept.append(x)
        if kept:
            rec['kickoff_sources'] = kept
            return 'carried'
    return 'none'


REPAIRS_PATH = os.path.join(ROOT, 'data', 'kickoff_record_repairs.json')


def load_kickoff_record_repairs(path=None):
    """The transcribed records, by match_key, from data/kickoff_record_repairs.json.

    2026-12-09: a lane wrote the page and the read time into the channels row's
    `kickoff_source` prose ("ysscores match page 6050107 JSON-LD startDate ... (read 2026-12-07 06:31Z)"), and
    `record_source` moves that sentence to `kickoff_source_note` because the field may not carry prose - so a row
    with a real read behind it published `unrecorded`. The sentence is a record; this file is that record
    transcribed once, with the page and the read time typed out, instead of a parser guessing at prose.

    An entry that does not name a page, a read time and the value it read is dropped here, so a half-transcribed
    record never reaches a row. Nothing else is inferred.
    """
    path = path or REPAIRS_PATH
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for e in (doc.get('repairs') or []):
        if not isinstance(e, dict):
            continue
        key = str(e.get('match_key') or '').strip()
        url = str(e.get('url') or '').strip()
        if not key or not url.lower().startswith('http'):
            continue
        if not e.get('read_at_utc') or not e.get('value_utc'):
            continue
        out[key] = dict(e, match_key=key, url=url)
    return out


def apply_kickoff_record_repairs(rows, repairs):
    """Put a transcribed record on the row it belongs to, and count every reason it was not put there.

    A repair never overwrites a record a row already carries, and never lands on a row whose published time is not
    the time the page was read for: that row's time came from somewhere else, and naming this page as its source
    would be the wrong pointer. Both refusals are counted and published, so a repair that stops applying after a
    kickoff moves is visible in the file instead of silent.
    """
    counts = {'file': 'data/kickoff_record_repairs.json', 'entries': len(repairs), 'applied': 0,
              'skipped_already_recorded': 0, 'carried_repaired': 0, 'restored': 0,
              'skipped_value_differs': 0, 'skipped_no_row': 0}
    seen = set()
    for rec in rows:
        key = str(rec.get('match_key') or '')
        rep = repairs.get(key)
        if not rep:
            continue
        seen.add(key)
        # Owner 2026-12-12 (parent 17:47): a time that published wrong has to come back, and this file is where a
        # data repair belongs. `restore_time` is the one kind allowed to move a published kickoff, and it moves only
        # the row still sitting on the exact value the entry names as wrong - so a row already repaired, or moved by
        # a lane since, is left alone. The key is rebuilt from the restored time because the key carries the time: a
        # row whose key still said 07:00 while its kickoff said 18:00 would be a second row, not a repair. Measured
        # 2026-12-12 on three fixtures that moved eleven hours when a stored clock was re-read in another zone.
        if str(rep.get('kind') or '') == 'restore_time':
            if str(rec.get('kickoff_utc') or '') != str(rep.get('wrong_value_utc') or ''):
                counts['skipped_value_differs'] += 1
                continue
            _ko = str(rep['value_utc'])
            _tail = key.split('|')[-2:]
            rec['kickoff_utc'] = _ko
            rec['match_key'] = '|'.join([_ko[:10], _ko[11:16]] + _tail)
            # the record that moved the time is the one that was wrong, so it goes with the move; the entry below
            # writes the record the row carried before it
            rec['kickoff_sources'] = []
            # Owner 2026-12-12 (parent 18:16): the time was corrected and its source was not, so the row said
            # `listing_read` about a value no listing read this cycle. The whole kickoff work rests on every time
            # saying where it came from; a restore that keeps the old kind solves it on paper and breaks it in fact.
            # `kickoff_source_conflicts.rule_breaks` went 0 -> 3 on exactly these rows.
            rec['kickoff_source_kind'] = RESTORED_KIND
            rec['restored_from_utc'] = rep.get('read_at_utc')
            rec['restored_from_commit'] = rep.get('restored_from_commit')
            counts['restored'] += 1
        if rec.get('kickoff_sources'):
            # A row that already carries this very transcription was not recorded by a lane: the previous build put
            # it there and `prev_doc` carries it forward. Measured 2026-12-09T11:23Z, the first build after this
            # landed: applied 0, skipped_already_recorded 3 - which reads as if the repair never worked, while all
            # three rows publish the page it wrote. The two reasons are counted apart for that reason.
            if any(isinstance(x, dict) and x.get('repaired_from_prose') for x in rec['kickoff_sources']):
                # The row already carries this transcription, and `prev_doc` carried it forward, so nothing here
                # re-writes it - which means a field added to the repair entry later never reaches the row that
                # most needs it. The zone is exactly that field: the entries gained one, the rows kept the shape
                # from before it, and the clock-zone check went on naming them. Fill only what is absent.
                for x in rec['kickoff_sources']:
                    if not isinstance(x, dict) or not x.get('repaired_from_prose'):
                        continue
                    for _k in ('source_display_zone', 'raw_clock', 'page_said', 'source_display_zone_kind'):
                        if rep.get(_k) and not x.get(_k):
                            x[_k] = rep[_k]
                    if not x.get('source_display_zone_kind'):
                        _kind = kickoff_policy.zone_kind_from_page_said(x.get('page_said'))
                        if _kind:
                            x['source_display_zone_kind'] = _kind
                counts['carried_repaired'] += 1
            else:
                counts['skipped_already_recorded'] += 1
            continue
        if not rec.get('kickoff_utc') or str(rep['value_utc']) != str(rec['kickoff_utc']):
            counts['skipped_value_differs'] += 1
            continue
        entry = {'kind': rep.get('kind') or 'own_read', 'url': rep['url'],
                 'read_at_utc': rep['read_at_utc'], 'value_utc': rep['value_utc'],
                 'repaired_from_prose': True}
        if rep.get('source'):
            entry['source'] = rep['source']
        # The zone and the clock as the page printed them. A transcription that names a page and a read time but
        # not the zone the time was read in leaves the row unjudged by the clock-zone check: it has sources, so it
        # is asked which zone, and it has no answer. Measured on the tree at 237c11d33: 6 rows named their sources
        # and carried no zone, 3 of them repairs written by this file. Carried through only when the entry states
        # them - a repair that says nothing about its zone stays a row the check can name.
        for _k in ('source_display_zone', 'raw_clock', 'page_said', 'source_display_zone_kind'):
            if rep.get(_k):
                entry[_k] = rep[_k]
        if not entry.get('source_display_zone_kind'):
            _kind = kickoff_policy.zone_kind_from_page_said(entry.get('page_said'))
            if _kind:
                entry['source_display_zone_kind'] = _kind
        rec['kickoff_sources'] = [entry]
        # The field itself may already be there holding None: record_source moved this row's prose into
        # kickoff_source_note, and its `setdefault` would leave the empty value in place - a kind that says "this row
        # names a page" would then sit on a row with no page, and source_kind_conflicts would flag it. Measured on
        # the served file 2026-12-09: 2 of the 3 repaired rows came out own_read with kickoff_source null.
        if not rec.get('kickoff_source'):
            rec['kickoff_source'] = rep['url']
        if not rec.get('kickoff_source_read_at'):
            rec['kickoff_source_read_at'] = rep['read_at_utc']
        counts['applied'] += 1
    counts['skipped_no_row'] = len([k for k in repairs if k not in seen])
    return counts


def apply_live(rec, lv, tick, now=None):
    void = tick_void_state(tick)
    # finished is final here too, and this is the same rule the channels lane
    # already runs. The live row is a mirror and it lags: 2026-12-07|13:45|ys:102141|ys:176352 was recorded
    # finished with the score filgoal published, then a live read at 19:10Z came back 'scheduled' with
    # status_note 'delayed' and the card drew "not started" over a result the row was still carrying. The score
    # beside a finished row is the proof the fixture was played, so nothing the live row says moves it back -
    # not scheduled, not postponed, not a void tick.
    _word = str(lv.get('status') or '').strip().lower()
    _src = str(lv.get('status_source') or '').strip().lower()
    _verified_result = (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)
                        and bool((rec.get('score') or {}).get('verified_url')))
    if str(rec.get('status') or '').strip().lower() == 'finished':
        final = True
    elif (_verified_result and status_vocab.canonical(_word) in ('not_started', 'delayed')
          and _src in ('', 'schedule')):
        # The row carries a result a source page confirmed (score_home/away with a verified_url), and the word
        # that would demote it was produced by the schedule - the tick says status_source 'schedule' - not by a
        # live read. A schedule cannot unplay a match whose result is already on the row, so it is restored to
        # finished here instead of waiting for a source that has nothing left to say.
        rec['status'] = 'finished'
        # 2026-12-11 (parent): the transition to finished did not clear the live minute, so 111 finished rows on the
        # served file carried the last minute a tick had reported - 86, 92, 3, 93 - beside a result that ended hours
        # earlier. A finished match has no live minute; the display text it came with stays in status_note, which is
        # the source's own words.
        rec['minute'] = None
        if str(rec.get('status_note') or '').strip().lower() == 'delayed':
            rec.pop('status_note', None)
        final = True
    else:
        final = False
    if void and not final:
        rec['status'] = void
        rec['minute'] = None
        text = str((tick or {}).get('status_text') or '').strip()
        if text:
            rec['status_note'] = text
    elif lv.get('status') and not final:
        # The mirror's word is not the app's word. The tick lane writes 'NS' (scripts/live_job.py TICK_STATUS) and
        # the app has no chip for it, so a row with no proved result used to carry 'NS' to the screen. The row now
        # carries the state the word names; a word nobody has seen still goes on as written, because dropping it
        # would hide what the source said, and it is marked so a reader can find it instead of guessing.
        _state = status_vocab.canonical(lv.get('status'))
        if _state == 'unknown':
            rec['status'] = lv['status']
            rec['status_unknown_word'] = str(lv.get('status')).strip()
        else:
            rec['status'] = _state
        # the mirror records the lane's own word for a kick-off that is late -
        # status 'scheduled' with status_note 'delayed'. 'scheduled' is not one of the four states the app knows, so
        # on its own it would be folded into an unknown chip and the source's statement lost with it. The app's word
        # for a fixture that has not been played is not_started, and the source's word rides beside it. Only that one
        # word is carried from the live row: its other notes are the mirror's own diagnostics, not something a source
        # said, and they belong on the mirror's row rather than on the card.
        if (str(lv.get('status')).strip().lower() == 'scheduled'
                and str(lv.get('status_note') or '').strip().lower() == 'delayed'):
            rec['status'] = 'not_started'
            rec['status_note'] = 'delayed'
    # A tick that says the match is being played outranks a row that says it has not started. The tick is read from
    # the source watching the match, so a row that says not_started beside a live minute is the row that is wrong -
    # measured on 2026-12-09 at 13:53Z: a fixture 37 minutes before its published kickoff, tick LIVE at minute 15,
    # the centre still not_started. The published kickoff is left alone; this changes the status only.
    _tick_live = isinstance(tick, dict) and str(tick.get('status') or '').strip().upper() in ('LIVE', 'HT')
    _says_upcoming = str(rec.get('status') or '').strip().lower() in ('', 'not_started', 'scheduled', 'none')
    if _tick_live and not final and not void and _says_upcoming:
        rec['status'] = 'live'

    # How far the published kickoff sits from the one the tick's own minute implies. Published beside the row and
    # never used to move kickoff_utc: the arithmetic depends on where in the match the read landed, so it is
    # evidence to look at, not a correction. kickoff_source keeps its meaning, a page, and is not touched.
    if _tick_live and isinstance(rec.get('kickoff_utc'), str) and rec.get('kickoff_utc'):
        _minute = tick.get('minute')
        _at = str(tick.get('minute_at') or '')
        if isinstance(_minute, int) and _at:
            try:
                _read = dt.datetime.strptime(_at[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
                _ko = dt.datetime.strptime(rec['kickoff_utc'][:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
                # the break is not match time: a second-half minute counts 15 minutes later than the same minute in
                # the first half, so it is added back before the start is derived
                _implied = _read - dt.timedelta(minutes=_minute + (15 if _minute > 45 else 0))
                rec['kickoff_implied_utc'] = _implied.strftime('%Y-%m-%dT%H:%M:%SZ')
                rec['kickoff_disagreement_minutes'] = round((_implied - _ko).total_seconds() / 60, 1)
                # The sign is the finding, not the size. A negative disagreement says the minute-implied start is
                # EARLIER than the published kickoff, so the clock on the page and the time we publish do not line
                # up - a break that ran short, a long stoppage, or a match that started before the published time.
                # 2026-12-10: measured 2026-12-09|19:00|ys:8370|ys:8315 at -13.6 minutes, and its own match page
                # prints 19:00Z exactly, so the published kickoff is the one to keep and the implied value is the
                # outlier. The row is marked, never corrected: a reader has to be able to find the row that
                # disagreed instead of the disagreement being averaged away with the nineteen that agreed.
                _sign = 'negative' if rec['kickoff_disagreement_minutes'] < 0 else 'positive'
                rec['kickoff_implied_sign'] = _sign
                if _sign == 'negative':
                    rec['kickoff_implied_note'] = ('the minute-implied start is earlier than the published kickoff, '
                                                   'so the clock and the published time do not line up; the '
                                                   'published kickoff is unchanged')
            except (TypeError, ValueError):
                pass

    if not void:
        h, a = no_negative(lv.get('score_home')), no_negative(lv.get('score_away'))
        if h is not None:
            rec['score_home'] = h
        if a is not None:
            rec['score_away'] = a
        merge_score(rec, lv)
    if lv.get('state'):
        rec['state'] = lv['state']
    # the live lane read the fixture's page this cycle and carries that page and its read time on the row
    _live_page = {'source_url': lv.get('source_url'), 'read_at_utc': lv.get('read_at_utc')}
    set_venue_name(rec, 'referee_ar', lv.get('referee_ar'), 'live_lane', 'match_live.json', witness=_live_page)
    set_venue_name(rec, 'stadium_ar', lv.get('stadium_ar'), 'live_lane', 'match_live.json', witness=_live_page)
    if lv.get('source_url'):
        rec['source_url'] = lv['source_url']
    if lv.get('read_at_utc'):
        rec['read_at_utc'] = lv['read_at_utc']
    carry_fixture_source(rec, lv)
    # a row the row guard held says so on itself in live_ticks.json, and the mark
    # has to reach the file a reader looks at - otherwise the hold lives in the lane's log for one cycle and nothing
    # counts it. Copied as it is; this file does not decide what the guard held, and invents no mark for a row the
    # guard never touched.
    if isinstance(lv.get('lane_guard'), dict):
        rec['lane_guard'] = dict(lv['lane_guard'])
    # the live lane is a second source for the channel and the commentator, and a field
    # with two owners has to say which one supplied the value. The labels are the live lane's own - live_lane and
    # live_lane_commentator with source_label match_live.json - so the origin reads the same in both lanes.
    if not rec.get('channel_ar') and lv.get('channel_ar'):
        rec['channel_ar'] = lv['channel_ar']
        rec['channel_provenance'] = {'source': 'live_lane', 'source_label': 'match_live.json'}
    # 2026-12-10 04:03: NO witness here. The live
    # lane never parses a commentator off the page - `live_job.row_from_feed` copies it from
    # `match_channels.pairs[0].commentator`, and the `source_url`/`read_at_utc` on the live row are the page it
    # fetched for the score and the status. Passing those as the name's page would put 146 pages on the card that
    # never printed the name, which is the same lie this whole night has been about, only newer. The witness for a
    # name belongs to the pair that carried it, and that is the channels call site below.
    set_commentator(rec, lv.get('commentator_ar'), 'live_lane_commentator', 'match_live.json')
    # the minute belongs on a match that is being played: a finished row keeps its own display text
    playing = (not void) and isinstance(tick, dict) and tick.get('status') in ('LIVE', 'HT')
    minute = tick.get('minute') if playing else None
    if isinstance(minute, int):
        rec['minute'] = minute
    text = (tick or {}).get('minute_text') if isinstance(tick, dict) else None
    if not text and isinstance(lv.get('minute'), str) and lv['minute'].strip() and not lv['minute'].strip().isdigit():
        text = lv['minute'].strip()
    if text:
        rec['status_note'] = text
    # a final decided on penalties carries the kicks. The mirror refuses a shootout
    # that cannot name the source that published them, so the only value that reaches here names one; this copies it
    # with that source and marks the phase, because 2-2 with no shootout is a wrong result on the card. The note is
    # then worded: the minute the kicks began is not a statement about how the match ended.
    shot = lv.get('shootout')
    if (isinstance(shot, dict) and _whole(shot.get('home')) and _whole(shot.get('away'))
            and str(shot.get('source') or '').strip()):
        rec['shootout'] = {'home': shot['home'], 'away': shot['away'],
                           'source': str(shot['source']).strip(), 'phase': 'pens'}
        rec.pop('shootout_refused', None)
        if rec['shootout']['home'] != rec['shootout']['away']:
            rec['status_note'] = SHOOTOUT_DECIDED_AR % (rec['shootout']['home'], rec['shootout']['away'])
    elif lv.get('shootout_refused'):
        # a refusal rides along, so a reader can see the kicks were seen and not carried, rather than absent
        # the two fields clear each other. The accept branch pops the refusal and this
        # branch used to leave the accepted shootout in place, so a row could carry a shootout from an older cycle
        # next to a fresh refusal - two opposite statements in one row, and the card reads whichever it finds first.
        rec.pop('shootout', None)
        rec['shootout_refused'] = lv['shootout_refused']


# The tick's own words for a goal it took off: 365 answers a cancelled goal as eventType id 11, subTypeId 25, and
# writes its event word where a player's name belongs - the athlete record behind the cancelled goal reads
# name "الهدف الغي" with nameForURL "y.-ayari". Parent 2026-12-18 02:18 Cairo: a label is not a name, so a goal whose
# only name is a label keeps player None instead of putting "the cancelled goal" on the card as a scorer.
CANCELLED_GOAL_SUBTYPES = (25,)
CANCELLED_GOAL_WORDS = ('الغي', 'الغى', 'ملغي', 'ملغى')


def is_a_label_not_a_name(value):
    """Whether a source put its own event word where a player's name belongs."""
    text = str(value or '').strip()
    if not text:
        return False
    folded = text.casefold()
    if any(w in folded for w in CANCELLED_GOAL_WORDS):
        return True
    return folded in ('هدف', 'goal', 'var', 'penalty')


def tick_scorers(tick):
    """Every goal the tick reports, named where the tick knows the name.

    2026-12-07: a partially named tick is better than nothing on the card. This used to return nothing unless
    every event carried a player name AND the event count matched the score, so one unnamed goal threw away the
    named ones beside it. A goal the tick cannot name keeps player None - never a placeholder - and the row still
    shows its minute.
    """
    if not isinstance(tick, dict):
        return None
    events = [e for e in (tick.get('events') or []) if e.get('type') == 'goal']
    if not events:
        return None
    out = {'home': [], 'away': []}
    for e in events:
        side = 'away' if e.get('team') == 'away' else 'home'
        # the tick is the 365 game detail, which is the provenance match_scorers.json already publishes for the
        # entries it backfilled from the same feed - the same label, not a new one
        name = e.get('player_name') or None
        if name and is_a_label_not_a_name(name):
            name = None
            SCORER_NAMES_REFUSED['labels'] += 1
        out[side].append({'player': name, 'minute': e.get('minute'),
                          'player_script': name_script.script_of(name),
                          'type': 'goal', 'photo': e.get('player_photo'),
                          'state': 'live_ticks_365'})
    return out


def scorer_file_scorers(sc_row):
    """match_scorers rows: player name, side, minute and type, mapped onto the centre's vocabulary."""
    if not sc_row:
        return None
    out = {'home': [], 'away': []}
    for e in (sc_row.get('scorers') or []):
        t = SCORER_TYPE.get(e.get('type'))
        if e.get('type') is None:
            t = 'goal'
        if t is None:
            continue  # a type this vocabulary does not name: not published rather than published as a goal
        side = 'away' if e.get('side') == 'away' else 'home'
        entry = {'player': e.get('player_name_ar'), 'minute': e.get('minute'),
                 'type': t, 'photo': e.get('photo')}
        # every goal in match_scorers.json carries the state it was obtained by
        # (two_source_agree | single_source_ysscores | single_source_filgoal_only) and the centre dropped it, so the
        # card could not say where a goal came from. Copied when the source states one; never invented.
        if e.get('state'):
            entry['state'] = e['state']
        out[side].append(entry)
    if not out['home'] and not out['away']:
        return None
    return out


def sort_scorers(sc):
    for side in ('home', 'away'):
        sc[side].sort(key=lambda e: (e.get('minute') is None, e.get('minute') or 0))
    return sc


def finalise_scorers(sc, label=''):
    """What the card is allowed to print: no goal row without a name, no goal listed twice, and never more rows
    for a side than its goals.

    2026-12-07 (audit): Juventus 2-1 with three home goal rows, El Dakhlia 2-2 with four, and goal rows whose
    player is null printing a minute with nothing after it. A row no source could name is dropped rather than shown
    blank, and when a side still carries more rows than its score the extras are dropped, earliest goals surviving.
    A side with fewer rows than goals is left alone: that is a missing goal, not a contradiction.

    2026-12-07: the same goal twice is one goal. A 6-2 fixture arrived with eight rows and six names
    because the source printed two goals twice, copies identical down to the player, the minute and the photo. The
    real fix is at the source, where an event with no event_id needs a stand-in key; this is the last line of
    defence, because the builder that writes that file is not this one and can regress. A brace is two different
    minutes, so the same player at the same minute is one goal. A row with no minute cannot be told apart from a
    second goal by the same player and is left alone.
    """
    for side in ('home', 'away'):
        for e in (sc.get(side) or []):
            if isinstance(e, dict) and e.get('player') and is_a_label_not_a_name(e.get('player')):
                # whatever source chose this list, its event word is not a name: the row keeps the goal and loses
                # the label, which is the rule this function already applies to a goal no source could name.
                e['player_label_refused'] = str(e.get('player'))
                e['player'] = None
                SCORER_NAMES_REFUSED['labels'] += 1
        rows = [e for e in (sc.get(side) or []) if e.get('player')]
        kept, seen = [], set()
        for e in rows:
            minute = e.get('minute')
            key = (str(e.get('player')).strip().casefold(), minute, e.get('type') or 'goal')
            if minute is not None and key in seen:
                continue
            if minute is not None:
                seen.add(key)
            kept.append(e)
        dropped = len(rows) - len(kept)
        if dropped:
            print('scorers %s %s: dropped %d duplicate row(s)' % (label or '?', side, dropped))
        sc[side] = kept
    return sc


def cap_scorers_to_score(sc, score, label=''):
    """Never more goal rows for a side than that side's goals - measured on the final score.

    2026-12-08: this cap used to run inside finalise_scorers(), which runs before
    apply_score_corrections() - about a hundred lines earlier - so it cut real goals down to a live read taken at
    minute 84 and the corrected score arrived afterwards. Two finished matches lost five goals that way: 3-2 printed
    1-1 and 2-1 printed 0-1, both rows carrying a superseded live read in data/score_corrections.json. The cap
    belongs after the score is final, so it is called from the end of the build instead.

    A side with fewer rows than its goals is a missing name: it is said out loud and never filled.
    """
    for side in ('home', 'away'):
        rows = list((sc or {}).get(side) or [])
        n = (score or {}).get(side)
        goals = [e for e in rows if counts_as_a_goal(e)]
        # a disallowed goal is published beside the goals and is never what the cap is about: it is not one of the
        # n, so it is not counted and it is not one of the rows that gets dropped.
        rest = [e for e in rows if not counts_as_a_goal(e)]
        if isinstance(n, int) and len(goals) > n:
            print('scorers %s %s: %d rows for %d goals, extras dropped' % (label or '?', side, len(goals), n))
            goals = goals[:n]
        elif isinstance(n, int) and len(goals) < n:
            print('scorers %s %s: %d rows for %d goals (missing name)' % (label or '?', side, len(goals), n))
        sc[side] = sorted(goals + rest, key=lambda e: (e.get('minute') is None, e.get('minute') or 0))
    return sc


# 2026-12-13 (audit): a goal the row credits to a side, by a player the same match puts in the other side's XI, is
# an own goal. Measured on main 6c0d5ef: five rows credited a goal to a side with a player who started for the other
# one and none of them said own_goal - 2026-12-12|17:30|ys:8456|ys:8455 put ليفي كولويل on Manchester City at 84' and
# on Chelsea at 20', and 2026-12-09|18:00|ys:80591|ys:101762 credited الزمالك's keeper محمد عواد with المصري's goal.
# Eighteen rows in this file already publish own_goal, so the type exists and the scorer lanes do not set it: the
# side is right and the label is not, and a label never moves the score.
DETAILS = os.path.join(ROOT, 'match_details')
DETAIL_NAME = re.compile(r'^(\d{4})_(\d{2})_(\d{2})_(\d{2})_(\d{2})_ys_(\d+)_ys_(\d+)\.json$')
GOAL_TYPES = ('goal', 'penalty_goal', 'own_goal')


def norm_player(name):
    """One spelling per Arabic name: no diacritics, one alef, one ya, one ta."""
    s = unicodedata.normalize('NFKC', str(name or ''))
    s = re.sub('[\u0617-\u061A\u064B-\u0652\u0670\u0640]', '', s)
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ى', 'ي'), ('ة', 'ه'), ('ؤ', 'و'), ('ئ', 'ي')):
        s = s.replace(a, b)
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', s)).strip().casefold()


def load_lineup_sides(keys):
    """match_key -> {'home': {names}, 'away': {names}} from the published detail documents.

    Only a document whose file name carries one of these keys is opened - the name is the key with its separators
    folded - and the document's own match_key is checked before anything is read out of it. A fixture keyed by a slug
    has no match here and carries no evidence, which is the honest answer for it.
    """
    wanted = {k for k in (keys or []) if k}
    out = {}
    if not wanted or not os.path.isdir(DETAILS):
        return out
    for fn in os.listdir(DETAILS):
        m = DETAIL_NAME.match(fn)
        if not m:
            continue
        y, mo, d, hh, mm, a, b = m.groups()
        key = '%s-%s-%s|%s:%s|ys:%s|ys:%s' % (y, mo, d, hh, mm, a, b)
        if key not in wanted:
            continue
        try:
            with open(os.path.join(DETAILS, fn), encoding='utf-8') as f:
                doc = json.load(f)
        except Exception:  # noqa: BLE001 - an unreadable document is no evidence, not a failed build
            continue
        if doc.get('match_key') != key:
            continue
        lu = doc.get('lineups') or {}
        sides = {}
        for side in ('home', 'away'):
            sides[side] = {norm_player(r.get('name_ar'))
                           for r in ((lu.get(side) or {}).get('rows') or [])
                           if isinstance(r, dict) and r.get('name_ar')}
        if sides['home'] or sides['away']:
            out[key] = sides
    return out


def label_own_goals(rec, sides):
    """Type a goal own_goal when the same document puts its scorer in the other side's XI.

    Only the type changes. The row already credits the goal to the side that benefits from it - the shape every
    own_goal in this file is written in - so the score cannot move here, and a side whose goal rows would then
    outnumber its own score keeps the type it had and says why on the row instead of deciding it quietly.
    """
    sc = rec.get('scorers')
    if not isinstance(sc, dict) or not sides:
        return 0
    mine = {'home': sides.get('home') or set(), 'away': sides.get('away') or set()}
    flipped = []
    for side in ('home', 'away'):
        theirs = mine['away' if side == 'home' else 'home']
        for e in (sc.get(side) or []):
            if not isinstance(e, dict) or str(e.get('type') or 'goal') not in ('goal', 'penalty_goal'):
                continue
            n = norm_player(e.get('player'))
            if not n or n not in theirs or n in mine[side]:
                continue
            e['own_goal_was'] = str(e.get('type') or 'goal')
            e['type'] = 'own_goal'
            e['own_goal_basis'] = 'lineup_other_side'
            flipped.append((side, e))
    if not flipped:
        return 0
    score = rec.get('score') or {'home': rec.get('score_home'), 'away': rec.get('score_away')}
    kept = 0
    for side, e in flipped:
        goals = score.get(side)
        rows = sc.get(side) or []
        counted = [x for x in rows if isinstance(x, dict) and str(x.get('type') or 'goal') in GOAL_TYPES]
        if isinstance(goals, int) and len(counted) > goals:
            e['type'] = e.pop('own_goal_was', 'goal')
            e.pop('own_goal_basis', None)
            absent = dict(rec.get('absent') or {})
            absent['goals_own_goal'] = ("lineup_contradiction: the other side's XI names this scorer, and labelling "
                                        "it own_goal would put more goals on %s than its score states" % side)
            rec['absent'] = absent
            continue
        kept += 1
    return kept


# 2026-12-12 (parent): a missed penalty was published by both sources and reached no screen. 365scores files it as
# event type 6 and the ysscores match page prints the same event as event_name="ضربة جزاء ضائعة" status="6" - the same
# code in both. build_match_events.py already keeps every one of them in match_events.json (as other_6, with the
# minute, the side and the player), so the zero the centre published against 61 penalty_goal was a field nothing read,
# not a fact about the match.
EVENTS = os.path.join(ROOT, 'match_events.json')
MISSED_PENALTY_EVENT_TYPE = 6


def merge_missed_penalties(rec, events_row):
    """Put the missed penalties the events file holds onto the row, beside the goals and never counted as one.

    A missed penalty is an event like a disallowed goal: it is not one of the n in the score, so counts_as_a_goal says
    no and cap_scorers_to_score leaves it alone. match_events.json keeps its events as one flat list per fixture with
    the side on each event (team), so the side is read from the event and never inferred from position. A row already
    carrying the same player at the same minute is not added twice.
    """
    if not isinstance(rec.get('scorers'), dict) or not isinstance(events_row, dict):
        return 0
    events = events_row.get('events')
    if isinstance(events, dict):
        flat = [dict(e, team=(e.get('team') or side)) for side, rows in events.items() for e in (rows or [])]
    elif isinstance(events, list):
        flat = [e for e in events if isinstance(e, dict)]
    else:
        return 0
    added = 0
    for e in flat:
        if str(e.get('event_type_365')) != str(MISSED_PENALTY_EVENT_TYPE):
            continue
        side = str(e.get('team') or '')
        rows = rec['scorers'].get(side)
        if side not in ('home', 'away') or not isinstance(rows, list):
            continue
        # 2026-12-12 (parent): the source stated a name for every one of the eight, and one reached the screen
        # with none because only `player_ar` was read. A row with no Arabic still has the Latin the page printed -
        # Charlie Lakin is better than an empty box and far better than an invented name - and it says which
        # script it is in, the same way every other name on this row does.
        name = e.get('player_ar')
        name_script = 'ar' if name else None
        if not name:
            name = e.get('player_latin')
            name_script = 'latin' if name else None
        minute = e.get('minute')
        if any(str(x.get('type')) == 'penalty_missed' and x.get('player') == name
               and x.get('minute') == minute for x in rows if isinstance(x, dict)):
            continue
        row = {'player': name, 'minute': minute, 'type': 'penalty_missed',
               'photo': e.get('player_photo'), 'state': e.get('state')}
        if name_script:
            row['player_script'] = name_script
        if not e.get('player_ar') and e.get('player_latin'):
            row['name_state'] = e.get('name_state') or 'untranslated'
        rows.append(row)
        added += 1
    if added:
        for side in ('home', 'away'):
            rows = rec['scorers'].get(side)
            if isinstance(rows, list):
                rows.sort(key=lambda x: (x.get('minute') is None, x.get('minute') or 0))
    return added


def counts_as_a_goal(entry):
    """Whether a scorer row is a goal. A disallowed goal is an event, not a goal, so no count may include it.

    Every number in this file that means "goals" goes through here: a cancelled goal added to a count inflates it,
    and a count that decides how many rows to keep would then drop a real goal to make room for one that never
    counted.
    """
    return str((entry or {}).get('type') or 'goal') not in ('disallowed', 'penalty_missed')


def named_goal_count(sc):
    return sum(1 for side in ('home', 'away') for e in (sc.get(side) or [])
               if e.get('player') and counts_as_a_goal(e))


def scorer_row_names(sc_row):
    """How many goals a match_scorers row can name.

    One fixture can appear twice in match_scorers.json - the tick lane's row and the merged ysscores/FilGoal
    row both claim it - and the two do not carry the same list. 2026-12-08: the builder used to keep
    whichever row came first in the file, which published 4 named goals on Shrewsbury 3-2 Burton while the
    other row for the same fixture named 5. Counting the names is how the two rows are told apart.
    """
    # 2026-12-13 (parent 05:10Z, decision): this counted a missed penalty as a named goal, because it excluded
    # `disallowed` by hand and nothing else. counts_as_a_goal is the repo's one answer - a disallowed goal and a
    # missed penalty are events, not goals - and this function chooses which of two rows for the same fixture the
    # centre prints, so the older rule let a row carrying a missed penalty outrank a correct one. Measured on the
    # published file before the change: 404 rows, 404 fixtures, 0 with more than one candidate row, 0
    # penalty_missed entries - so the selection does not move on today's data; this only stops the two rules
    # drifting apart the day one of them changes.
    return sum(1 for e in ((sc_row or {}).get('scorers') or [])
               if e.get('player_name_ar') and counts_as_a_goal(e))


# The scorer lane's own three words for why it has no list, said as a sentence a person can read. Owner
# 2026-12-08 (parent): the absent entry carries the lane's state first, so a machine can switch on it, and the
# reason after, so a person can read it.
GOALS_ABSENT_REASON = {
    'needs_review': 'the goal list the scorer lane read does not add up to the score, so the row is held for a person',
    'not_parsed': "no source has parsed this match's goals yet",
    'parsed': 'the goal list the scorer lane parsed names no goal on this side, though the score says there were some',
    'no_source': 'no scorer source covers this fixture',
    # a fixture with no FilGoal page is absence with a name, not a hole. It reads
    # not_recorded with the reason on the row instead of sitting in the missing count nobody wrote.
    'no_filgoal_page': 'no FilGoal match page exists for this fixture, so its goals cannot be read from it',
}


def row_score(rec, side):
    """The goals a row says a side scored, read from the two places the rest of the build reads them."""
    v = rec.get('score_' + side)
    if isinstance(v, int):
        return v
    s = rec.get('score') or {}
    return s.get(side) if isinstance(s.get(side), int) else None


def mark_absent_goals(rec, sc_row):
    """A side the score says scored, with no name under it, must not read as 'there were none'.

    2026-12-08: docs/publishing-rules.md:257 already says an empty scorers object is not a claim
    of no goals, but the rule only ran where a score was backfilled, so a row the scorer lane held published
    {home: [], away: []} and the card showed a 2-2 with nobody under it. The shape is the details lane's own:
    the lane's state word, then its reason, in an absent map keyed by the field. Names that exist are never
    dropped, a side whose score really is 0 keeps its empty list because empty has to keep meaning none, and a
    side with fewer names than goals is marked too: a short list is not an absent one, but it is not a full one
    either, and it carries the count (expected, found) under goals_incomplete.
    """
    sc = rec.get('scorers')
    if not isinstance(sc, dict):
        # the row carries no list at all, and the lane may still know why: a reason is not the same thing as a
        # list, and a row that says nothing is the debt goals_state calls missing.
        state = str((sc_row or {}).get('scorers_state') or '').strip()
        scored = (row_score(rec, 'home') or 0) + (row_score(rec, 'away') or 0)
        if state in GOALS_ABSENT_REASON and scored > 0:
            absent = dict(rec.get('absent') or {})
            absent['goals'] = '%s: %s' % (state, GOALS_ABSENT_REASON[state])
            rec['absent'] = absent
            return 1
        return 0
    named = any(e.get('player') for side in ('home', 'away') for e in (sc.get(side) or []))
    sides = [side for side in ('home', 'away')
             if (row_score(rec, side) or 0) > 0
             and not [e for e in (sc.get(side) or []) if e.get('player')]]
    # a list with fewer names than the score is not a short list to leave
    # alone - it reads as "this is what happened" and is missing a goal, which is worse than an empty list that
    # says the goals were never read. Three rows shipped that way (2-4 with one home name, 2-0 with one, 2-2 with
    # one) with nothing on them saying so. The names are the stats lane's own, so one meaning keeps one name
    # across the two files: goals_incomplete carries expected and found, and the never-read case stays `goals`.
    short = []
    for side in ('home', 'away'):
        goals = row_score(rec, side) or 0
        if goals <= 0 or side in sides:
            continue
        have = len([e for e in (sc.get(side) or []) if e.get('player')])
        if have < goals:
            short.append((side, goals, have))
    if not sides and not short:
        return 0
    state = str((sc_row or {}).get('scorers_state') or '').strip() or 'no_source'
    said = '%s: %s' % (state, GOALS_ABSENT_REASON.get(state)
                       or 'the scorer lane reports %s for this fixture' % state)
    absent = dict(rec.get('absent') or {})
    if sides and not named:
        # nothing on this row can be named: the object itself becomes unknown, the value this file already uses
        # for that, and the absent entry says which lane state left it that way
        rec['scorers'] = None
        absent['goals'] = said
    elif sides:
        for side in sides:
            absent['goals.' + side] = said
    if short:
        if len(short) == 1:
            side, goals, have = short[0]
            absent['goals_incomplete.' + side] = {'expected': goals, 'found': have}
        else:
            absent['goals_incomplete'] = {'expected': sum(g for _s, g, _h in short),
                                          'found': sum(h for _s, _g, h in short)}
    rec['absent'] = absent
    return len(sides) + len(short)


CANCEL_TOLERANCE_MIN = 5


def cancelled_goals_of_tick(tick):
    """The goals this tick says a source cancelled: the side, the minute the cancellation was seen, and why.

    The same cancellation arrives in two shapes on the same tick: a `goal_disallowed` event in `events` (with the
    minute it was ruled) and a row in `vars` (sub_type_id 25, label "الهدف الغي", the player id). Measured on
    2026-12-17|20:00|ys:10200|ys:10204: both present, minute 85, away. Either one alone is enough to type the goal,
    so both are read.
    """
    out = []
    for v in ((tick or {}).get('vars') or []):
        if not isinstance(v, dict):
            continue
        label = str(v.get('label') or '')
        if str(v.get('sub_type_id')) not in tuple(str(x) for x in CANCELLED_GOAL_SUBTYPES) \
                and not any(w in label for w in CANCELLED_GOAL_WORDS):
            continue
        team = str(v.get('team') or '').strip().lower()
        if team not in ('home', 'away'):
            continue
        minute = v.get('minute')
        if isinstance(minute, bool) or not isinstance(minute, (int, float)):
            minute = None
        out.append({'team': team, 'minute': None if minute is None else int(minute),
                    'reason_ar': v.get('reason_ar'), 'reason_label': label,
                    'seen_at': v.get('first_seen_utc') or v.get('seen_at_utc'),
                    'sources': list(v.get('sources') or [])})
    for e in ((tick or {}).get('events') or []):
        if not isinstance(e, dict) or str(e.get('type')) != 'goal_disallowed':
            continue
        team = str(e.get('team') or '').strip().lower()
        if team not in ('home', 'away'):
            continue
        minute = e.get('minute')
        if isinstance(minute, bool) or not isinstance(minute, int):
            minute = None
        out.append({'team': team, 'minute': minute, 'reason_ar': e.get('reason_ar'),
                    'reason_label': e.get('reason_label'), 'seen_at': e.get('first_seen_utc'),
                    'sources': list(e.get('sources') or [])})
    # one cancellation, one entry: the same ruling arrives as an event AND as a vars row on the same tick, and
    # counting it twice would report a second cancellation with no goal behind it.
    merged = {}
    for ev in out:
        key = (ev['team'], ev['minute'])
        if key not in merged:
            merged[key] = dict(ev)
            continue
        for field in ('reason_ar', 'reason_label', 'seen_at'):
            if not merged[key].get(field) and ev.get(field):
                merged[key][field] = ev[field]
        if not merged[key].get('sources') and ev.get('sources'):
            merged[key]['sources'] = ev['sources']
    return list(merged.values())


def shrink_the_cancelled_events(rec):
    """One cancellation is one entry, however many builds wrote it.

    Owner 2026-12-19 (parent 06:29 EET): the dedupe above stopped the growth but left the 94 entries already in the
    published row - `2026-12-17|20:00|ys:8524|ys:8127` carried 95 copies of one event with one and the same
    `seen_at`, and the row is carried forward between builds, so nothing was ever going to take them out. The
    identity is team + minute + seen_at, the same key the append uses: a re-read event is not a new event, and
    shrinking loses nothing.
    """
    entries = rec.get('goals_cancelled_without_a_goal')
    if not isinstance(entries, list) or len(entries) < 2:
        return 0
    kept, seen = [], set()
    for e in entries:
        if not isinstance(e, dict):
            kept.append(e)
            continue
        key = (str(e.get('team')), e.get('minute'), str(e.get('seen_at')))
        if key in seen:
            continue
        seen.add(key)
        kept.append(e)
    removed = len(entries) - len(kept)
    if removed:
        rec['goals_cancelled_without_a_goal'] = kept
    return removed


def type_the_cancelled_goals(rec, tick):
    """A goal a source cancelled keeps its place in the list and carries its real type.

    Owner 2026-12-18 (parent 02:15 Cairo): the centre published 2026-12-17|20:00|ys:10200|ys:10204 as 1-2 with three
    goals while the source's own page reads 1-1 with two events, and the tick carried `goal_disallowed` at 85' for the
    83' goal (`reason_ar: Var`). The event was in the tick and the list never used it, so the third goal looked like a
    goal that counted. A cancelled goal is a thing somebody saw: it stays in the list, typed `disallowed`, carrying the
    event that cancelled it - and the count that feeds the score leaves it out, which `counts_as_a_goal` already does.
    The cancellation lands a minute or two after the goal (83' goal, 85' ruling), so the match is the latest goal on
    that side at or before the event within CANCEL_TOLERANCE_MIN.
    """
    _shrunk = shrink_the_cancelled_events(rec)
    if _shrunk:
        SHRUNK_CANCELLED['entries'] += _shrunk
        SHRUNK_CANCELLED['rows'] += 1
    events = cancelled_goals_of_tick(tick)
    if not events or not isinstance(rec.get('scorers'), dict):
        return 0
    typed = 0
    for ev in events:
        if ev['minute'] is None:
            continue
        best = None
        for e in (rec['scorers'].get(ev['team']) or []):
            if not isinstance(e, dict) or str(e.get('type')) in ('disallowed', 'penalty_missed'):
                continue
            m = e.get('minute')
            if not isinstance(m, int) or isinstance(m, bool):
                continue
            if 0 <= ev['minute'] - m <= CANCEL_TOLERANCE_MIN and (best is None or m > best.get('minute')):
                best = e
        if best is None:
            # 2026-12-19 (parent 05:28): the same event was appended again on every build. Measured on the centre at
            # 03:14:55Z: one row, 2026-12-17|20:00|ys:8524|ys:8127, carrying 94 entries with one and the same
            # `seen_at` (2026-12-17T21:56:53.305Z) - a single cancellation, written once per build because this line
            # appended without asking whether the event was already there and the row is carried forward between
            # builds. The event's own identity is team + minute + seen_at; an event seen again is not a new event.
            _key = (str(ev.get('team')), ev.get('minute'), str(ev.get('seen_at')))
            _had = rec.setdefault('goals_cancelled_without_a_goal', [])
            if not any((str(e.get('team')), e.get('minute'), str(e.get('seen_at'))) == _key for e in _had):
                _had.append(dict(ev))
                GOALS_CANCELLED['without_a_goal_row'] += 1
            continue
        best['type'] = 'disallowed'
        best['disallowed_basis'] = {'event': 'goal_disallowed', 'event_minute': ev['minute'],
                                    'goal_minute': best.get('minute'), 'reason_ar': ev['reason_ar'],
                                    'reason_label': ev['reason_label'], 'seen_at': ev['seen_at'],
                                    'sources': ev['sources']}
        typed += 1
    GOALS_CANCELLED['typed'] += typed
    return typed


def counting_goals_of(rec):
    """The goals that count towards the score: everything the row lists except a cancelled or missed one."""
    scorers = rec.get('scorers') or {}
    return {side: len([e for e in (scorers.get(side) or []) if counts_as_a_goal(e)])
            for side in ('home', 'away')}


def mark_the_goal_lists_that_do_not_add_up(rows):
    """A row whose goal list does not add up to its score says so on itself.

    Owner 2026-12-18 (parent 02:15 Cairo): "صف فيه سكور وأهداف مش متسقة من غير علامة = عدّاد بيفشل." Measured on the
    served centre (2026-12-18T00:03:32Z): 35 of the 435 rows that carry goals had a score their counting goals did not
    reach, and none of them said so. A list may legitimately be short - a partial read, a page that names two of five -
    but a reader must not have to subtract two numbers to find out, and a counter cannot count what nothing marks.
    """
    marked = {}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        score = rec.get('score') or {}
        home, away = score.get('home'), score.get('away')
        if home is None or away is None:
            continue
        scorers = rec.get('scorers') or {}
        if not (scorers.get('home') or scorers.get('away')):
            continue
        counted = counting_goals_of(rec)
        if (counted['home'], counted['away']) == (home, away):
            rec.pop('goals_mismatch', None)
            continue
        # 2026-12-19 (parent morning list #3): all 40 marked rows carried one identical sentence saying the
        # cancelled goal "is typed disallowed rather than removed", and 0 of the 40 had such a row. A reason that
        # describes a cause the row does not hold is a guess wearing a measurement's clothes. This one names the
        # numbers the row actually carries, and says `unrecorded` for the cause - there is no third state.
        _typed_disallowed = sum(1 for side in ('home', 'away')
                                for e in (scorers.get(side) or [])
                                if isinstance(e, dict) and str(e.get('type')) == 'disallowed')
        _short_home, _short_away = home - counted['home'], away - counted['away']
        _sides = [s for s, n in (('home', _short_home), ('away', _short_away)) if n]
        if _typed_disallowed:
            _why = ('the list counts %d and %d against a score of %d and %d; %d goal(s) on this row are typed '
                    'disallowed and are left out of the count' % (counted['home'], counted['away'], home, away,
                                                                  _typed_disallowed))
        else:
            _why = ('the list counts %d and %d against a score of %d and %d: %s short, and this row records no '
                    'cancelled goal, so the missing goal(s) are unrecorded'
                    % (counted['home'], counted['away'], home, away,
                       ' and '.join('%s by %d' % (s, abs(home - counted['home']) if s == 'home'
                                                  else abs(away - counted['away'])) for s in _sides)))
        rec['goals_mismatch'] = {
            'score': [home, away], 'counting_goals': [counted['home'], counted['away']],
            'short_by': [_short_home, _short_away],
            'disallowed_on_the_row': _typed_disallowed,
            'cause': 'disallowed_goal' if _typed_disallowed else 'unrecorded',
            'why': _why}
        key = 'short' if (home > counted['home'] or away > counted['away']) else 'over'
        marked[key] = marked.get(key, 0) + 1
    GOALS_MISMATCH.update(rows=sum(marked.values()), by_field=dict(sorted(marked.items())))
    print('goal lists: %d row(s) carry a score their counting goals do not reach (%s) - each one marked goals_mismatch'
          % (sum(marked.values()), ', '.join('%s %d' % kv for kv in sorted(marked.items())) or 'none'))
    return sum(marked.values())


def fill_the_goal_list_from_the_other_sources(rows, sources=None):
    """A goal ysscores or FilGoal prints is a real event: when the row's list is short, add it and say who named it.

    Owner 2026-12-19 (parent 18:47 Cairo): "املأ الـ48 من أحداث حقيقية من ys/filgoal" and "مفيش هدف بيتولّد من رقم".
    Measured on the served centre (2026-12-19T16:44:58Z): 48 rows carry a score their counting goals do not reach;
    13 of them have a page in data/live_goals_sources.json and 35 have none. So this fills what a page prints and
    says nothing about the rest - the row keeps goals_state incomplete and its goals_missing count.

    Two rules, both measured rather than assumed:
      * only goals a page prints are added, and each carries `state` naming the page it came from;
      * never more than the row is short - a page that prints five goals against a 1-4 score does not raise the score.
    """
    if sources is None:
        path = os.path.join(ROOT, 'data', 'live_goals_sources.json')
        try:
            sources = (json.load(open(path, encoding='utf-8')).get('matches') or {})
        except Exception:
            sources = {}
    counts = {'added': 0, 'rows_filled': 0, 'rows_still_short': 0, 'no_source_page': 0, 'source_printed_none': 0}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        gm = rec.get('goals_mismatch') or {}
        score = gm.get('score') or [None, None]
        counted = gm.get('counting_goals') or [None, None]
        if None in score or None in counted:
            continue
        gap = {'home': max(0, (score[0] or 0) - (counted[0] or 0)),
               'away': max(0, (score[1] or 0) - (counted[1] or 0))}
        if not (gap['home'] or gap['away']):
            continue
        src = sources.get(rec.get('match_key')) or {}
        if not src:
            counts['no_source_page'] += 1
            continue
        scorers = rec.setdefault('scorers', {})
        added_here = 0
        for side in ('home', 'away'):
            need = gap[side]
            if not need:
                continue
            have = scorers.get(side) or []
            for page_name, page_key in (('ys_page', 'ys'), ('filgoal_page', 'filgoal')):
                page = src.get(page_key) or {}
                goals = page.get('goals') or []
                if not goals:
                    continue
                for g in sorted((g for g in goals if isinstance(g, dict) and g.get('side') == side),
                                key=lambda g: (g.get('minute') or 0)):
                    if need <= 0:
                        break
                    player = (g.get('player') or '').strip()
                    if not player:
                        continue
                    minute = g.get('minute')
                    same = False
                    for e in have:
                        if not isinstance(e, dict):
                            continue
                        if (e.get('player') or '').strip() == player:
                            same = True
                            break
                        if minute is not None and e.get('minute') is not None and abs(int(e['minute']) - int(minute)) <= 1:
                            same = True
                            break
                    if same:
                        continue
                    entry = {'player': player, 'minute': minute, 'type': 'goal',
                             'state': 'named_by_' + page_name, 'source_url': page.get('url'),
                             'source_event_id': g.get('event_id')}
                    if g.get('photo'):
                        entry['photo'] = g.get('photo')
                    if g.get('assist'):
                        entry['assist'] = g.get('assist')
                    have.append(entry)
                    need -= 1
                    added_here += 1
            scorers[side] = have
        if added_here:
            counts['added'] += added_here
            rec['goals_filled_from_pages'] = added_here
            counted_now = counting_goals_of(rec)
            if (counted_now['home'], counted_now['away']) == (score[0] or 0, score[1] or 0):
                counts['rows_filled'] += 1
            else:
                counts['rows_still_short'] += 1
        else:
            counts['source_printed_none'] += 1
    print('goal lists filled from the pages: %d goal(s) added | rows the page closed %d | rows still short %d | '
          'rows whose page printed none %d | rows with no source page %d'
          % (counts['added'], counts['rows_filled'], counts['rows_still_short'],
             counts['source_printed_none'], counts['no_source_page']))
    return counts


def apply_scorers(rec, sc_row, tick):
    """The named goals never go backwards.

    Whichever source names more goals wins; on a tie the file wins, because it keeps own goals and penalties apart
    and a tick goal event does not. 2026-12-07: a tick may now be partial, so counting its entries instead of
    its names would let a longer but nameless tick replace named scorers.
    """
    from_file = scorer_file_scorers(sc_row)
    from_tick = tick_scorers(tick)
    # the scorer lane publishes scorers_state on every row and the centre published none
    # of them (495 rows, all None), so a reader could not tell a match that has no goals from a match nobody parsed.
    # The lane's own value is copied verbatim when the lane has the row; a row the lane never wrote is left absent
    # rather than given a value the lane did not state.
    _lane_state = str((sc_row or {}).get('scorers_state') or '').strip()
    if _lane_state:
        rec['scorers_state'] = _lane_state
    if from_file and from_tick:
        chosen = from_tick if named_goal_count(from_tick) > named_goal_count(from_file) else from_file
    else:
        chosen = from_tick or from_file
    if chosen:
        score = rec.get('score') or {'home': rec.get('score_home'), 'away': rec.get('score_away')}
        rec['scorers'] = finalise_scorers(sort_scorers(chosen), label=rec.get('match_key') or '')
    else:
        # the previous published row is the base of every row, so a fixture no lane names
        # this run keeps the goals the last build printed. Those goals were obtained by that earlier build, not by a
        # lane in this one, and leaving them without a state asks the same question every week. They are labelled by
        # where the value came from - carried_from_previous_centre - which is a source label and not a goal type:
        # every entry keeps the type the previous row published for it, and no type is invented here.
        old = rec.get('scorers')
        if isinstance(old, dict):
            rec['scorers'] = {k: ([dict(e) if isinstance(e, dict) else e for e in v] if isinstance(v, list) else v)
                              for k, v in old.items()}
            for side in ('home', 'away'):
                for e in (rec['scorers'].get(side) or []):
                    if isinstance(e, dict) and not e.get('state'):
                        e['state'] = 'carried_from_previous_centre'
    # Owner 2026-12-18 (parent 02:15 Cairo): last, so it covers the list whichever source chose it - the file, the
    # tick, or the previous centre. A cancelled goal is typed here and never removed.
    type_the_cancelled_goals(rec, tick)


def key_has_time(match_key):
    """True when the key's second field is a real HH:MM.

    2026-12-07 (gate): one fixture was keyed `2026-12-05|NA|...` in the centre and `2026-12-08|NA|...` in
    match_stats, and the app splits match_key on the pipe, so the row was unusable in both files.
    """
    parts = str(match_key or '').split('|')
    return len(parts) >= 2 and bool(re.match(r'^\d{1,2}:\d{2}$', parts[1].strip()))


# The app's own vocabulary for a match's state, from its code, and nothing else. It lowercases status and treats
# any value it does not recognise as not_started, so a stray word does not fail loudly - it hides the fixture.
APP_STATUSES = ('live', 'finished', 'not_started', 'postponed')
# a status_note that is the lane's status word folded into the state, nothing more.
# `delayed` is the word live_from_lane.lane_status maps and apply_live carries onto the row. A note that says
# where a row came from is provenance, not a state, and is not in here - it stays when the status goes.
STATUS_WORD_NOTES = ('delayed',)

# A match is over roughly three hours after kickoff. That is a clock fact, used only to decide whether a result
# read proves the match ended, never to invent one.
# the code a row carries when a stored `finished` could not be proved by its own kickoff.
FINISHED_WITHOUT_PROOF = 'no_kickoff_to_prove_it_finished'
PLAY_WINDOW = dt.timedelta(hours=3)

# The corroboration labels the channels layer carries in its own status field. They are not a match state; they
# belong in kickoff_state, where whoever wants them can read them and everyone else can ignore them.
# 2026-12-11 (state contract §4.2): one spelling, `single_source`, and every writer emits it. The hyphenated key
# stays in this table until every lane has republished once: a table that translates a legacy spelling into the one
# word is not a second spelling in the output, and dropping the key now would drop the translation for rows still
# served from a file built before the change. It goes in the commit after the last lane republishes.
KICKOFF_LABELS = {'single-source': 'single_source', 'two-source': 'corroborated',
                  'single_source': 'single_source', 'corroborated': 'corroborated'}


def agreement_from_label(label, rec):
    """`corroborated` has to be earned by two named sources that agree; a label alone is a claim with no witness.

    2026-12-08: "any row marked `corroborated` has to name its two sources and the read time of
    each; a row that cannot name them falls to `single_source`". 22 rows published `corroborated` while naming no
    source at all - all of them also `unrecorded`, with no kickoff_source and no read_at - so the word was describing
    a label upstream handed down, not a reading anyone could check. A row that names two sources with one value keeps
    the word; a row that names fewer, or names two that disagree, does not get to use it.
    """
    if label != 'corroborated':
        return label
    # a read that disagrees is recorded on the row with `dissent: true` and
    # does not win, so it is not one of the agreeing sources either - it is the note that a third reader differs.
    sources = [x for x in (rec.get('kickoff_sources') or [])
               if isinstance(x, dict) and x.get('url') and x.get('read_at_utc') and x.get('value_utc')
               and not x.get('dissent')]
    values = {str(x.get('value_utc')) for x in sources}
    return 'corroborated' if len(sources) >= 2 and len(values) == 1 else 'single_source'
# kickoff_state carries two jobs - source agreement on rows with a time, time
# certainty on rows without one - and seven postponed rows carry 'single_source' with no time at all. The
# agreement vocabulary moves to kickoff_source_agreement; a certainty label is not an agreement and stays
# out of it, so the new field never repeats the ambiguity it exists to remove.
KICKOFF_AGREEMENT = ('single_source', 'corroborated', 'corrected')


def kickoff_instant(rec):
    raw = str(rec.get('kickoff_utc') or '')
    try:
        return dt.datetime.strptime(raw[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


def score_pair(rec):
    s = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    home = s.get('home', rec.get('score_home'))
    away = s.get('away', rec.get('score_away'))
    return home, away


def resolve_status(rec, now):
    """Return (status, kickoff_state, unresolved_reason) for one row, in the app's vocabulary.

    2026-12-07: the app knows exactly live, finished, not_started and postponed. The channels layer
    had been writing its kickoff-corroboration label into status ('single-source', 'two-source'), and a consumer that
    switches on status then sees a value it was never taught - which is how today's fixtures dropped out of an
    upcoming list. status is the match's state. The label moves to kickoff_state.

    A state is only written when the row proves it: a result read plus a kickoff beyond the play window is finished,
    a kickoff still ahead is not_started, and anything the row cannot settle stays null with its reason named, because
    a guessed not_started on a match that has ended is a card showing a kickoff time for a game that is over.
    """
    # 2026-12-11 (state contract §4.1b): the channels lane's corroboration axis is `kickoff_time_sources` - a
    # `status` is the lifecycle, and this is not one. The old field name is still read for one cycle, because a
    # row served from a file built before the rename carries the label under `status`, and dropping the read
    # would silently stop translating those rows. It goes when the last lane has republished.
    raw = str(rec.get('kickoff_time_sources') or rec.get('status') or '').strip()
    low = raw.lower()
    label = KICKOFF_LABELS.get(low) or rec.get('kickoff_state')
    if low in APP_STATUSES:
        # 2026-12-15: a stored `finished` on a row whose own clock cannot support it. The return leg of
        # Raja/Al Ahly (`2027-01-15|17:00|ys:101667|ys:101745`) carried `finished` - the same two clubs as the
        # first leg, reversed, and that leg did finish - while its own kickoff was not even announced. A fixture
        # that has not kicked off cannot have finished: the word would put a match from January on the screen
        # marked as over, with no result. The word goes, the reason stays, and `status_as_of` is left untouched so
        # the read that claimed it is still on the row. The absence refuses; it does not pass.
        _ko_finished = kickoff_instant(rec)
        if low == 'finished' and (_ko_finished is None or _ko_finished > now):
            rec['status_unresolved_code'] = FINISHED_WITHOUT_PROOF
            return None, label, (
                'the row says finished but its own kickoff is %s, so nothing on the row proves it finished'
                % ('missing' if _ko_finished is None else 'still ahead'))
        # a stored `not_started` on a kickoff that has already passed is a stored
        # value outliving the fact it described - the same defect as carried_forward, one word over. A preseeded row
        # carries not_started because the match had not started when the row was written, and the app draws it as a
        # match still to come. The state is computed from the time; the stored value is a proposal, not a verdict.
        ko0 = kickoff_instant(rec)
        if not (low == 'not_started' and ko0 is not None and ko0 <= now):
            return low, label, None
    if low in ('cancelled', 'canceled', 'abandoned'):
        return None, label, ('the source says the match was cancelled, and the app has no value for that: '
                             'postponed would draw it as a match that is coming back')
    ko = kickoff_instant(rec)
    if ko is None:
        return None, label, 'no kickoff time on the row, so the state cannot be derived'
    home, away = score_pair(rec)
    scored = home is not None and away is not None
    if scored:
        if now - ko > PLAY_WINDOW:
            return 'finished', label, None
        return 'live', label, None
    if ko > now:
        return 'not_started', label, None
    if now - ko > PLAY_WINDOW:
        return None, label, ('kickoff passed more than three hours ago and no result was read: the row cannot say '
                             'whether the match was played')
    return None, label, ('kickoff passed inside the play window and no result was read: in play and not started '
                         'cannot be told apart from this row')


def refuse_team_ids(rows):
    """Clear a team id the key and canon disagree about, and say why a side has no id at all.

    Two cases, one pass, because both end with a side the card cannot draw:
      * the key and the canon name different clubs - the id is cleared and the disagreement is the reason;
      * neither names the side - the id stays empty and the row says the club is unidentified, instead of drawing
        nothing and leaving the reader to guess whether the badge failed or the club is unknown.
    2026-12-07: two finished rows (تشيلي v المغرب, عجمان v يونايتد إف سي) carried a blank side and
    nothing marked it.
    """
    n = 0
    for rec in rows:
        bad = team_id_refusal(rec)
        for side in ('home', 'away'):
            why = bad.get(side)
            if why:
                if rec.get(side + '_team_id') is not None or rec.get(side + '_team_id_refused'):
                    rec[side + '_team_id_refused'] = why
                    n += 1
                rec[side + '_team_id'] = None
                continue
            if rec.get(side + '_team_id') is None and not rec.get(side + '_team_id_refused'):
                rec[side + '_team_id_refused'] = (
                    'no id from the match_key or the canon: this club is unidentified, so no badge is drawn')
                n += 1
    return n


def relabel_seeded_states(rows):
    """A row that began as a channel row stops calling itself a stub once it carries a real score.

    2026-12-07: 25 served rows still said stub_channel_only (21) or stub_saudi_fd (4) while 23 of
    them were finished with a score object, both team ids and, on 14, a channel. The label was describing how the
    row was created yesterday and a reader had no way to tell a finished 2-2 from a placeholder. So the state says
    what the row is now: `seeded_from_channel_scored` when it carries a score with a source, `seeded_from_channel`
    when it does not. The old label is kept in `state_origin`, because which channel row seeded it is still true
    and the provenance should not be lost with the word. No row may keep a `stub_` state in the served file.
    """
    n = 0
    for rec in rows:
        st = str(rec.get('state') or '')
        if not st.startswith('stub'):
            continue
        sc = rec.get('score') or {}
        scored = bool(sc.get('source')) and sc.get('home') is not None and sc.get('away') is not None
        rec['state_origin'] = st
        rec['state'] = 'seeded_from_channel_scored' if scored else 'seeded_from_channel'
        n += 1
    return n


def seeded_label(rec):
    """What a row seeded from a channels row says about itself: the two words the stub relabel already uses.

    `seeded_from_channel_scored` when it carries a score with a source, `seeded_from_channel` when it does not.
    """
    sc = rec.get('score') or {}
    scored = bool(sc.get('source')) and sc.get('home') is not None and sc.get('away') is not None
    return 'seeded_from_channel_scored' if scored else 'seeded_from_channel'


def normalise_statuses(rows, now):
    """Apply the app's vocabulary to every row, and return what could not be settled.

    Runs on every row whatever path built it, because the leak was a field copied from another file: a rule applied
    only to the rows one path builds would let the next path write the old vocabulary back in.
    """
    unresolved = []
    moved = 0
    for rec in rows:
        before = str(rec.get('status') or '').strip().lower()
        status, label, why = resolve_status(rec, now)
        if before and before not in APP_STATUSES:
            rec['status_raw'] = rec.get('status')
        rec['status'] = status
        if label:
            if rec.get('kickoff_state') != label:
                moved += 1
            # one field, one meaning. The agreement vocabulary lives in
            # kickoff_source_agreement and nowhere else, and kickoff_state is left to say whether a time exists
            # at all - so no reader has to work out which of two jobs a value in it is doing. The additive pass
            # that wrote the label into both fields is what left seven postponed rows saying single_source with
            # no time at all.
            if label in KICKOFF_AGREEMENT:
                rec['kickoff_source_agreement'] = label
                if str(rec.get('kickoff_state') or '') in KICKOFF_AGREEMENT or not rec.get('kickoff_state'):
                    rec.pop('kickoff_state', None)
            else:
                rec['kickoff_state'] = label
                rec['kickoff_source_agreement'] = None
        if status is None:
            rec['status_unresolved'] = why
            # the note leaves with the status it described. A row that could not be
            # settled kept `status_note: delayed`, so the card read "delayed" about a row whose own status_unresolved
            # says it cannot tell in play from not started - the note was the status word the state had just dropped.
            # apply_live already runs this rule when a verified result restores finished; this is the second place a
            # status can leave a row, so it runs here too. A note about the row's provenance is not that word and
            # stays, because it is still true after the state goes.
            if str(rec.get('status_note') or '').strip().lower() in STATUS_WORD_NOTES:
                rec.pop('status_note', None)
            unresolved.append({'match_key': rec.get('match_key'), 'kickoff_utc': rec.get('kickoff_utc'),
                               'was': rec.get('status_raw'), 'reason': why})
        else:
            rec.pop('status_unresolved', None)
            rec.pop('status_unresolved_code', None)
    return {'unresolved': unresolved, 'labels_moved': moved}


def key_kickoff(key):
    """The (date, time) a match key names, in the centre's own date|HH:MM form.

    A legacy key reaches the centre in more than one shape: the usual date|HH:MM|home|away, and an ISO form
    (2026-12-07T18:15:00Z|ys:101614|n:...) that names the same kickoff in a different notation. Comparing the
    raw first field would read the ISO key as a different date and retire a key that is telling the truth.
    """
    parts = str(key or '').split('|')
    first = parts[0]
    if first.strip().lower() == 'postponed':
        # the postponed shape names no kickoff at all - its first field is the word,
        # not a date - so there is no date and time to compare. Saying ('', '') out loud stops 'postponed' being
        # read as a date and 'ys:7866' as a time.
        return '', ''
    if len(first) >= 16 and first[4] == '-' and first[7] == '-' and first[10] == 'T':
        return first[:10], first[11:16]
    if len(parts) > 1:
        return first, parts[1]
    return first, ''



def rekey_to_id_pair(rows):
    """A row that carries both team ids is keyed by them. Returns the number of keys that moved.

    2026-12-07: the app builds its stats key from the kickoff and the two ys ids and compares it to
    matches[].match_key as a plain string. A fixture the centre keys by slug therefore opens a detail screen with
    no numbers - nine of them did. The slug key moves to legacy_keys, so a reader still holding it finds the row,
    and the row now carries the key the app computes.
    """
    moved = 0
    taken = {r.get('match_key') for r in rows}
    for rec in rows:
        # a postponed fixture has no kickoff to name, so the app's own key cannot be
        # formed; it takes the documented third shape instead of the hash fallback with NA in the time field.
        # Only the row whose key carries no time moves: a postponed fixture that still names its scheduled
        # kickoff keeps that dated key, because apply_postponements says a postponed fixture keeps its key, and
        # every other file that joins this one (stats, events, h2h, details) is keyed on the dated form.
        want = match_identity.app_stats_key(rec)
        if not want and not key_has_time(rec.get('match_key')):
            want = match_identity.postponed_key(rec)
        old = rec.get('match_key')
        if not want or not old or want == old or want in taken:
            continue
        rec['legacy_keys'] = sorted(set(rec.get('legacy_keys') or []) | {old})
        rec['match_key'] = want
        taken.discard(old)
        taken.add(want)
        moved += 1
    return moved


def split_legacy_keys(rows):
    """A legacy key must name the same kickoff as the row that carries it. Returns (kept, rejected).

    2026-12-07: dedupe_matches unions the loser's keys onto the survivor, and the loser can be another
    fixture - a merged duplicate whose kickoff moved. A key like 2027-01-08|17:00|raja-club-athletic|al-ahly-egypt
    sitting on a 2026-12-20 row passes every shape check and silently joins a reader to a different match; that is
    how a referee disappeared from the 12-20 row. So a key that disagrees on date or time leaves legacy_keys and is
    kept, with its value and the reason, in rejected_legacy_keys. Nothing is deleted without a record of it.
    """
    kept = rejected = dropped_own = 0
    for rec in rows:
        keys = list(rec.get('legacy_keys') or [])
        if not keys:
            # a row whose bad keys were already dropped keeps the record of them: the keys are gone from
            # legacy_keys, so this pass can no longer recompute the list, and deleting it would erase the only
            # trace of a key that used to point here.
            # a row with no legacy_keys keeps the record of the keys it lost, but never a refusal naming the key
            # it sits on: that is the shape the gate cannot see and the owner's rule forbids.
            _keep_declared_refusals(rec, [])
            _keep_rekeyed(rec)
            continue
        od, ot = key_kickoff(rec.get('match_key'))
        # a row keyed on the postponed shape names no kickoff, so "same date and same
        # time" cannot be applied to it. The fact to hold a legacy key to is the row's own date, which survives the
        # postponement by design; a key from another day still leaves for rejected_legacy_keys.
        names_no_kickoff = not od and not ot
        own_date = str(rec.get('date') or '')[:10]
        keep, reject = [], []
        own_key = str(rec.get('match_key') or '')
        own_prefix = '|'.join(own_key.split('|')[:2])
        for k in keys:
            # 2026-12-10 (owner): the row's own current key is not a legacy key. 595 of 699 rows carried their own
            # key inside `legacy_keys` - a list whose name says "the keys this row used to have" claiming the key it
            # has now. Nothing downstream broke on it (same_fixture_key matches the own key first), which is exactly
            # why it survived: a field that describes one thing and describes another is only found by asking what
            # the field is for. It is dropped here and the count is printed.
            if k == own_key:
                dropped_own += 1
                continue
            kd, kt = key_kickoff(k)
            if names_no_kickoff:
                if kd and kd == own_date:
                    keep.append(k)
                else:
                    reject.append({'key': k,
                                   'why': "the row's key names no kickoff, so the date was compared instead: "
                                          "%s is not the row's %s" % (kd or '(none)', own_date)})
                continue
            if kd == od and kt == ot:
                # 2026-12-10 (owner): the ISO shape stays. `key_kickoff` reads it as the same kickoff, so the key
                # is a truthful alias and `centre_legacy_map` can still resolve a reader holding it. It is NOT
                # reachable through `same_fixture_key`, which compares the raw `date|HH:MM` prefix - two keys on
                # the served centre are in that state, and the gate counts them (legacy_key_unmatchable) instead of
                # the builder deleting a resolution path to make one reader's comparison look clean.
                keep.append(k)
            else:
                reject.append({'key': k,
                               'why': "kickoff %s %s is not the row's %s %s" % (kd, kt, od, ot)})
        kept += len(keep)
        rejected += len(reject)
        if keep:
            rec['legacy_keys'] = keep
        else:
            rec.pop('legacy_keys', None)
        if reject:
            rec['rejected_legacy_keys'] = reject
        else:
            rec.pop('rejected_legacy_keys', None)
        _keep_declared_refusals(rec, keep)
        _keep_rekeyed(rec)
    return kept, rejected, dropped_own


def _keep_declared_refusals(rec, kept_legacy):
    """A refusal a writer declared stays on the row, even when this pass can no longer recompute it.

    2026-12-11 (Pipeline parent): "الرفض المعلن لازم يفضل بعد البناء". `split_legacy_keys` rebuilds
    `rejected_legacy_keys` from `legacy_keys`, so a row whose refused key is not in `legacy_keys` - the shape every
    declared refusal has once its key left - lost the record on the next build. That is the same loss the `not keys`
    branch already refuses to cause, and the same one `_keep_rekeyed` was written for. A key that has become the
    row's own key, or a key the row now lists as a live alias, is not kept: `drop_self_keys` removes the first, and
    the second is a legacy key, not a refusal.
    """
    declared = [e for e in (rec.get('rejected_legacy_keys') or []) if isinstance(e, dict)]
    if not declared:
        return
    own = str(rec.get('match_key') or '').strip()
    live = {str(k).strip() for k in (kept_legacy or [])}
    fresh = []
    for entry in declared:
        key = str(entry.get('key') or '').strip()
        if not key or key == own or key in live:
            continue
        fresh.append(entry)
    if fresh:
        rec['rejected_legacy_keys'] = fresh
    else:
        rec.pop('rejected_legacy_keys', None)


def _keep_rekeyed(rec):
    """A declared rekey refuses its own old key, and this pass cannot recompute that refusal.

    2026-12-11 (Pipeline parent): a row whose kickoff was corrected carries `rekeyed_from`, the key it used to
    answer to. The old key is gone from `legacy_keys` by design, so the recompute above finds nothing to reject
    and popped the record - the build erased the only trace of a key that used to point at this fixture, which is
    the same loss the `not keys` branch already refuses to cause. The refusal is written here instead: the old key
    is named, with the row's kickoff as the reason it no longer resolves.
    """
    rekeyed = str(rec.get('rekeyed_from') or '').strip()
    if not rekeyed or rekeyed == str(rec.get('match_key') or '').strip():
        return      # a row that says it was rekeyed to itself names no move, and its own key is not a dead one
    have = match_identity.rejected_keys(rec)
    if rekeyed in have:
        return
    entry = {'key': rekeyed,
             'why': "the row was rekeyed to %s: this key names the kickoff before the correction (%s)"
                    % (rec.get('match_key'), rec.get('kickoff_corrected_from') or 'the corrected time')}
    rec['rejected_legacy_keys'] = list(rec.get('rejected_legacy_keys') or []) + [entry]
    match_identity.drop_self_keys(rec)   # the one owner of "a key is not its own retired key"


def no_team_id_rows(rows):
    """The rows that cannot carry a ys key, each with the side that has no id.

    2026-12-07: the app's stats key is date|HH:MM|ys:HOME|ys:AWAY, so a row missing a team id has
    no key at all - and it was serving the hash fallback while saying nothing about why. A match that quietly has
    no key is the silent empty row; one that says which side has no id is a gap somebody can close. So the row
    stays in matches[] so the card can show it by name, it carries key_state 'no_team_id', and it is listed here.
    """
    listed = []
    for rec in rows:
        home, away = rec.get('home_team_id'), rec.get('away_team_id')
        missing = [side for side, val in (('home', home), ('away', away)) if val in (None, '')]
        if not missing:
            rec.pop('key_state', None)
            continue
        rec['key_state'] = 'no_team_id'
        listed.append({'match_key': rec.get('match_key'),
                       'home_ar': rec.get('home_ar'),
                       'away_ar': rec.get('away_ar'),
                       'competition_ar': rec.get('competition_ar'),
                       'status': rec.get('status'),
                       'missing': missing,
                       'reason': 'no_team_id: no ys id for the %s side, so the row has no ys key and the app can '
                                 'form no stats key for it; the card shows it by name' % ' and '.join(missing)})
    return listed


SCOPE_TABLE = os.path.join(ROOT, 'data', 'competition_alias_table.json')
STANDINGS_FILE = os.path.join(ROOT, 'competition_standings.json')
FAVORITES_FILE = os.path.join(ROOT, 'favorites_fixtures.json')
SCOPE_DROPPED_FILE = os.path.join(ROOT, 'data', 'scope_dropped.json')
CENTRE_GAP_FILE = os.path.join(ROOT, 'data', 'centre_gap.json')


def merge_scope_dropped(prev_rows, dropped, centre_keys):
    """Why a row is not here is kept and extended, never regenerated from this cycle's inputs.

    Owner 2026-12-11 (parent): a cycle at 22:11:46Z regenerated this file from its own inputs and lost the 135 rows
    recorded at 11:07:25Z. `stats_guard.py` could then not tell a row outside the competition fence from a row that
    vanished, it failed with "135 row(s) have no match_center row and no scope_dropped record either", and
    match_stats did not publish for twelve cycles - a guard that closes the road to its own repair.

    The rule: the new file = (rows already recorded that are still outside the centre) UNION (rows dropped this
    cycle), and a row that came back to the centre leaves the file. Rows are ordered by match_key, so two cycles with
    the same inputs produce the same bytes and not merely the same set - an unordered union would rewrite the file
    every cycle and `push.sh` would refuse it, the same defect this fix is next to.
    """
    merged = {}
    for row in list(prev_rows or []) + list(dropped or []):
        if not isinstance(row, dict):
            continue
        key = row.get('match_key')
        if not key or key in (centre_keys or ()):
            continue
        # Owner 2026-12-13 (parent 03:39): `at_utc` is when the row was dropped, not when this cycle ran. The row is
        # re-dropped every cycle, so taking the new row wholesale moved 246 timestamps and `generated_at` on every
        # build - the file changed on every run while nothing about it had changed, which leaves the tree dirty and
        # makes every diff noise. The first drop time stands; the rest of the row still comes from this cycle, so a
        # corrected reason or competition name still lands.
        fresh = row
        kept_at = (merged.get(key) or {}).get('at_utc')
        if kept_at and fresh.get('at_utc') != kept_at:
            fresh = dict(fresh)
            fresh['at_utc'] = kept_at
        merged[key] = fresh
    return [merged[k] for k in sorted(merged)]


def load_one_name_per_competition(path=None):
    """competition label -> the one name his own list publishes for that competition, or {} when there is no file.

    the screen printed one competition under two names. Measured on the served centre
    (tip 5414d06, 699 rows): «كأس الكونفدرالية الإفريقية» on 3 rows and «كأس الكونفدرالية» on 21, and
    «الدوري السعودي» on 39 rows while his list names that league «دوري روشن السعودي».

    The name is not this lane's decision to make: competition_standings.json already records the name his list
    publishes (`his_list_name`, decided by the feed-and-centre-then-his-list order in build_competition_tables.py),
    and the tables screen draws that name. Reading it here instead of keeping a second copy of the rule is what makes
    a competition one name with one owner. A label the file does not carry is left exactly as it is, and a missing
    or unreadable file changes nothing.
    """
    try:
        with open(path or STANDINGS_FILE, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for label, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict) or not rec.get('in_his_list'):
            continue
        name = (rec.get('his_list_name') or '').strip()
        if name and name != label:
            out[label] = name
    return out


def one_name_for_the_screen(standings_path=None, table_path=None):
    """`load_one_name_per_competition`, plus the labels the record never classified, answered by the alias table.

    Pipeline parent 2026-12-11: the record speaks for every label it carries and says nothing about the labels it
    never classified. «الدوري السعودي» is mapped to «دوري روشن السعودي» in data/competition_alias_table.json by an
    exact entry, and competition_standings.json carries no row for that label at all - so nine rows published one
    league under a second name and could not inherit the channel the league is read under. Measured on the served
    centre: «دوري روشن السعودي» 39 rows, 24 with a channel; «الدوري السعودي» 9 rows, none.

    Three limits keep the record in charge:
      * a label the record classified is never re-decided here;
      * a hidden string is never folded onto a shown name (that would walk a hidden competition onto the screen);
      * a chain is not walked - a label whose target the record has already re-labelled is left as it is, so the two
        spellings cannot trade places.
    """
    out = load_one_name_per_competition(standings_path)
    if standings_path and not out:
        return out
    try:
        with open(table_path or SCOPE_TABLE, encoding='utf-8') as f:
            table = json.load(f) or {}
    except (OSError, ValueError):
        return out
    for e in table.get('entries') or []:
        label = (e.get('centre_string') or '').strip()
        mapped = (e.get('maps_to') or '').strip()
        if not label or not mapped or mapped == label or e.get('render') != 'show':
            continue
        if label in out or mapped in out:
            continue
        out[label] = mapped
    return out


def load_scope(table_path=None, favorites_path=None):
    """(in_scope, hidden, favourite ids): his 34 by name, the strings the table marks hidden, his three clubs.

    the 34 competitions are the ceiling. The alias table is the classifier, and
    only an explicit `render: hide` puts a string outside: a string the table has never classified is a question,
    not a verdict, and this function never turns silence into a deletion. `followed` is read as well as the entries,
    because a competition named in his own list is inside the ceiling whatever the table's index happens to cover.
    """
    in_scope, hidden = set(), set()
    try:
        with open(table_path or SCOPE_TABLE, encoding='utf-8') as f:
            doc = json.load(f) or {}
        for name in doc.get('followed') or []:
            if (name or '').strip():
                in_scope.add(name.strip())
        for e in doc.get('entries') or []:
            name = (e.get('centre_string') or '').strip()
            if not name:
                continue
            if e.get('render') == 'show':
                in_scope.add(name)
            elif e.get('render') == 'hide':
                hidden.add(name)
    except Exception as e:                 # noqa: BLE001 - an unreadable scope table drops no row
        print('scope: alias table unreadable (%s) - no row is dropped for being out of scope' % e)
        return None, set(), set()
    hidden -= in_scope                     # a name in his own list is never hidden by the index
    fav_ids = set()
    try:
        with open(favorites_path or FAVORITES_FILE, encoding='utf-8') as f:
            for v in ((json.load(f) or {}).get('team_ids') or {}).values():
                if v:
                    fav_ids.add(str(v))
    except Exception:                      # noqa: BLE001 - no favourites file, no exception to apply
        pass
    return in_scope, hidden, fav_ids


def is_favourite(rec, fav_ids):
    """His three clubs, matched by the team ids in the match key - never by a name.

    الأهلي is both an Egyptian and a Saudi club, so a name match would keep the wrong one. The key carries the
    ysscores team ids, and favorites_fixtures.json carries the three clubs as those same ids.
    """
    if not fav_ids:
        return False
    return bool(fav_ids & set(str(rec.get('match_key') or '').split('|')))


def drop_out_of_scope(rows, in_scope, fav_ids, hidden=()):
    """Remove the rows outside his 34. Returns (kept, dropped records, unknown strings).

    A row is deleted only when its competition is explicitly hidden and is not one of his clubs' matches. A string
    the table has never classified is KEPT and returned in the third value, so the run can say out loud what it
    could not decide instead of deleting it: silence is not a verdict.
    """
    if in_scope is None:
        return rows, [], []
    hidden = set(hidden or ())
    kept, dropped, unknown = [], [], set()
    for rec in rows:
        comp = competition_display.competition_of(rec)
        if comp in in_scope or is_favourite(rec, fav_ids):
            kept.append(rec)
            continue
        if comp in hidden:
            dropped.append({'match_key': rec.get('match_key'), 'competition_ar': comp,
                            'reason': 'out_of_scope_34', 'at_utc': now_utc()})
            continue
        unknown.add(comp)
        rec['scope_unresolved'] = ('this competition string is not in his 34 and the alias table has never classified '
                                   'it, so the row is kept and flagged rather than deleted (checked %s)' % now_utc())
        kept.append(rec)
    return kept, dropped, sorted(unknown)


def _fixture_pair(rec):
    """(date, home id, away id) for a row, whichever spelling of the key it carries. None when it cannot be read."""
    if not isinstance(rec, dict):
        return None
    parts = str(rec.get('match_key') or '').split('|')
    date = rec.get('date') or (parts[0] if parts else None)
    ids = []
    for part in parts[2:4]:
        ids.append(part[3:] if str(part).startswith('ys:') else str(part))
    if len(ids) < 2 or not all(ids) or ids == ['', '']:
        ids = [str(rec.get('home_team_id') or rec.get('home_ys_id') or ''),
               str(rec.get('away_team_id') or rec.get('away_ys_id') or '')]
    if not date or not all(ids):
        return None
    return (str(date), ids[0], ids[1])


def channels_rows_not_in_the_centre(channels_rows, centre_rows, hidden=(), in_scope=None):
    """Every fixture match_channels.json publishes that this file does not carry, with the reason it is not here.

    Owner 2026-12-17 (parent 16:56 Cairo): eight fixtures were in match_channels.json with their names and their
    competition and were in no centre row at all - three Egyptian second-division matches that had finished, two the
    channels layer marks delayed, and three more - and the only way to find them was to open two files and compare
    them by hand. A gap between two published files is not something anyone can act on until it is on the file, by
    name, with the reason behind it:

      out_of_scope_34   his own decision: the competition is hidden in data/competition_alias_table.json and the
                        fixture is not one of his three clubs, so the centre deletes it on purpose
      not_built         the competition IS one of his 34 and there is still no row: a defect in this builder
      not_in_the_table  the table has never classified the string, so the row is kept and flagged - and a fixture
                        the channels layer carries with no centre row is then also a defect
      no_kickoff        the row exists but publishes no kickoff time and is held out of matches[]

    The join is on match_key plus the row's own legacy_keys: a centre row that was re-keyed still answers for the
    channels key it used to carry, so a re-key cannot read as a missing fixture.
    """
    keys, pairs = set(), set()
    for rec in centre_rows or []:
        if not isinstance(rec, dict):
            continue
        if rec.get('match_key'):
            keys.add(rec['match_key'])
        for k in rec.get('legacy_keys') or ():
            if isinstance(k, str) and k:
                keys.add(k)
        pair = _fixture_pair(rec)
        if pair:
            pairs.add(pair)
    out = []
    for rec in channels_rows or []:
        if not isinstance(rec, dict):
            continue
        key = rec.get('match_key')
        if not key or key in keys:
            continue
        # A channels row whose key carries no kickoff time (`date|NA|...`) is the same fixture as the centre row
        # whose key does: the time is what the centre found and the channels row did not. Comparing the two keys
        # alone read 23 Spanish fixtures as "in the channels file and not in the centre" when every one of them was
        # published with its time - a false gap is worse than no counter, so the date and the two team ids answer
        # for it as well.
        pair = _fixture_pair(rec)
        if pair and pair in pairs:
            continue
        comp = competition_display.competition_of(rec)
        if not rec.get('kickoff_utc'):
            # a channels row with no time is a placeholder for a matchday the source has not timed yet: it is not a
            # fixture that should have a result, and calling it a builder defect would hide the real ones
            why = 'no_kickoff'
        elif comp in set(hidden or ()):
            why = 'out_of_scope_34'
        elif in_scope is not None and comp in in_scope:
            why = 'not_built'
        else:
            why = 'not_in_the_table'
        out.append({'match_key': key, 'competition_ar': comp,
                    'home_ar': rec.get('home_name_ar') or rec.get('home_ar'),
                    'away_ar': rec.get('away_name_ar') or rec.get('away_ar'),
                    'kickoff_utc': rec.get('kickoff_utc'),
                    'match_state': rec.get('match_state'),
                    'why': why})
    out.sort(key=lambda r: (str(r.get('kickoff_utc') or ''), str(r.get('match_key') or '')))
    return out


def guard_rows(out, prev_rows, merged=(), held=(), out_of_scope=()):
    """The file never publishes fewer rows than the one already published - two exceptions, proved row by row.

    2026-12-07: the canon layer registers one team under both the ys: and the fm: id, so the same match was
    published twice. Merging those is not a shrink, and it is allowed only when every dropped key is now on the
    surviving row's legacy_keys, so nothing disappears without a key that still finds it.

    2026-12-07 (gate): a row whose match_key carries no kickoff time is unusable - the app splits the key on
    the pipe and reads the second field as a time. Such a row is held out of matches[] and kept whole in held[],
    and that is allowed only for keys that still carry no time at all, never as a way to drop a real row.
    """
    lost = len(prev_rows) - len(out)
    if lost <= 0:
        return
    # a row outside his 34 competitions is deleted from the outputs, not hidden
    # on a screen. That is a deliberate loss, so it is allowed only when EVERY missing row is declared by key with
    # the reason out_of_scope_34: one missing row without that declaration and the guard stops as it always did.
    out_keys = {r.get('match_key') for r in out}
    lost_keys = {r.get('match_key') for r in prev_rows} - out_keys
    if lost_keys and lost_keys <= set(out_of_scope):
        return
    kept_keys = {k for r in out
                 for k in list(r.get('legacy_keys') or []) + match_identity.rejected_keys(r)}
    if (lost <= len(merged) + len(held) and all(k in kept_keys for k in merged)
            and all(not key_has_time(k) for k in held)):
        return
    raise ValueError('refusing to publish %d rows over the published %d' % (len(out), len(prev_rows)))


def guard_fields(out, prev_rows, merged_rows=(), family_keys=(), held_rows=(), dropped_rows=()):
    """A field never goes backwards: if the published file carried a stadium on 171 rows, the new one must too.

    A row merged into another takes its values with it, so that much is allowed and nothing more. 2026-12-07
    (parent): a channel also goes backwards on purpose when the source named a broadcaster family and no channel -
    that row is on the matcher's own decision list and carries the family as a lead - so exactly those rows may
    lose it, proved row by row, and nothing else may.

    2026-12-08: a justified drop
    passes and a silent one stops. Two shapes are justified, and both are named rather than assumed. A row held out
    of matches[] is still published whole in held[] with its reason written on it, so its field has not
    disappeared from the file - the guard read only matches[] and called that a shrink. And a row that stays in
    matches[] and loses the field must carry <field>_dropped with a reason written on the row itself. Everything
    else is unaccounted, and one unaccounted row stops the publish. The three counts print every cycle:
    kept | dropped_justified | unaccounted.
    """
    held_whole = [(h.get('row') or {}) for h in held_rows if h.get('match_key')]
    # the Latin spellings are published fields too: a build that stops carrying one has dropped a name the
    # screen can print, and that is the same loss as an Arabic field going backwards
    for f in ('stadium_ar', 'referee_ar', 'channel_primary', 'stadium_latin', 'referee_latin'):
        before = sum(1 for r in prev_rows if r.get(f))
        after = sum(1 for r in out if r.get(f))
        allowed = sum(1 for r in merged_rows if r.get(f))
        if f == 'channel_primary':
            allowed += sum(1 for r in out if r.get('match_key') in family_keys
                           and r.get('channel_state') == 'family_only')
        allowed += sum(1 for r in held_whole if r.get(f))
        # a row dropped on purpose (stale_unknown_dropped) takes its fields with it; the drop is named in the
        # document, so its fields are accounted for and not the silent shrink this guard refuses
        allowed += sum(1 for r in dropped_rows if r.get(f))
        # the parent's own names for the written reason: stadium_dropped / stadium_refused on the row
        reason_keys = (f.replace('_ar', '') + '_dropped', f.replace('_ar', '') + '_refused', f + '_dropped')
        allowed += sum(1 for r in out if not r.get(f) and any(
            isinstance(r.get(rk), dict) and str((r.get(rk) or {}).get('reason') or '').strip()
            for rk in reason_keys))
        unaccounted = max(0, before - after - allowed)
        print('%s kept %d | dropped_justified %d | unaccounted %d' % (f, after, allowed, unaccounted))
        if after < before - allowed:
            raise ValueError('refusing to publish %s on %d rows over the published %d (unaccounted %d)'
                             % (f, after, before, unaccounted))


def canon_key(rec):
    """The canon with the source prefix taken off each id, so ys:1799393 and fm:1799393 are one team.

    2026-12-07: the canon layer registers one team under both prefixes; the prefix says where the id was
    read, it is not part of the identity.
    """
    c = rec.get('canon') or ''
    return '|'.join(re.sub(r'^(?:ys|fm|n|x):', '', part) for part in c.split('|'))


def richness(rec):
    return sum(1 for v in rec.values() if v not in (None, '', [], {}))


def dedupe_matches(rows):
    """One match, one row. Returns (rows, dropped_keys, dropped_rows).

    Two rows with the same kickoff and the same canon identity are one match: the richer row survives and the
    other's key stays on it as a legacy key, so the app finds the match by either key and prints it once.
    """
    best, order, dropped_keys, dropped_rows = {}, [], [], []
    for rec in rows:
        if not rec.get('canon'):
            k = ('no-canon', id(rec))
            best[k] = rec
            order.append(k)
            continue
        k = (rec.get('kickoff_utc'), canon_key(rec))
        if k not in best:
            best[k] = rec
            order.append(k)
            continue
        cur = best[k]
        winner, loser = (rec, cur) if richness(rec) > richness(cur) else (cur, rec)
        keys = set(winner.get('legacy_keys') or []) | {loser.get('match_key')} | set(loser.get('legacy_keys') or [])
        keys.discard(winner.get('match_key'))
        winner['legacy_keys'] = sorted(k for k in keys if k)
        best[k] = winner
        dropped_keys.append(loser.get('match_key'))
        dropped_rows.append(loser)
    return [best[k] for k in order], dropped_keys, dropped_rows


def load_corrections():
    """The reader lane's verdict on the ysscores page, keyed by the match it was proven at."""
    try:
        out = {}
        for c in load(CORRECTIONS).get('corrections') or []:
            if c.get('match_key') and c.get('channels'):
                out[c['match_key']] = c
        return out
    except Exception:  # noqa: BLE001 - no corrections file is not an error
        return {}


def apply_corrections(rec, corr_by_key):
    """Set the channel fields from the verdict, only on the row whose kickoff matches the recorded one."""
    c = None
    for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
        if k and k in corr_by_key:
            c = corr_by_key[k]
            break
    if not c:
        return 0
    if c.get('kickoff_utc') and rec.get('kickoff_utc') and c['kickoff_utc'] != rec.get('kickoff_utc'):
        return 0
    # a label that names the broadcaster's platform is not a channel. Bare «ثمانية» is the
    # app and the family name, so it never takes the alt slot beside one of its own channels.
    platform_only = {norm_channel('ثمانية')}
    chans = [x for x in c['channels'] if x and norm_channel(x) not in platform_only]
    if not chans:
        return 0
    rec['channel_primary'] = chans[0]
    rec['channel_alt'] = chans[1] if len(chans) > 1 else None
    rec['channel_others'] = chans[2:]
    rec['channel_ar'] = registry_channel_name(chans[0])
    if chans[0] != rec['channel_ar']:
        rec['channel_as_listed'] = chans[0]
    return 1


def load_sat_layer():
    """The verified satellite layer, keyed by the canon identity - never by match_key.

    2026-12-07: match_center and match_channels share 77 match_keys out of 405 rows, so the identity that
    joins them is (date, normalised home, normalised away), which is what the centre already uses everywhere.
    """
    try:
        rows = load(SAT_LAYER).get('matches') or []
    except Exception:  # noqa: BLE001 - a missing layer fills nothing, it is not an error
        return {}
    out = {}
    for r in rows:
        k = ident(r.get('date'), r.get('home'), r.get('away'))
        if k:
            out.setdefault(k, []).extend(r.get('broadcasts') or [])
    return out


# 2026-12-13 (parent): the states in which the registry holds a line open beside a conflict, with no source of
# its own. They stay in `channels_frequencies.json`, where the conflict is visible, and never reach a card.
FREQ_HELD_OPEN = ('contradicted_by_listing', 'unverified', 'open_alternative', 'unconfirmed_alt_candidate')
# and the order a reader should meet them in: the strongest first.
FREQ_ORDER = {'confirmed': 0, 'broadcaster_confirmed': 0, 'recorded': 2, 'single_witness': 3, 'single_source': 3}


def _freq_line(s):
    """One transponder as the card carries it: its own status, and whether the registry marks it primary."""
    return {'satellite': s.get('satellite'), 'position': s.get('position'),
            'frequency_mhz': s.get('frequency_mhz', s.get('frequency')),
            'polarity': s.get('polarity'),
            'symbol_rate_ksps': s.get('symbol_rate_ksps', s.get('symbol_rate')),
            'fec': s.get('fec'),
            'encryption': s.get('encryption'),
            'status': s.get('status') or 'recorded',
            'primary_line': bool(s.get('primary_line')),
            'source_count': len(measured_sources(s)) if 'sources' in s else s.get('source_count')}


def _frequency_primary(sats):
    """The one line a reader should tune to, or None when the registry does not say which.

    Owner 2026-12-13 (parent): `primary_line` first; with no line marked, the single `confirmed` line and only
    when it is the only one; otherwise nothing. A field that is absent says "the registry does not say", and an
    invented first entry would say the opposite.
    """
    marked = [s for s in sats or [] if s.get('primary_line')]
    if len(marked) == 1:
        return dict(marked[0])
    if marked:
        return None
    confirmed = [s for s in sats or [] if s.get('status') in ('confirmed', 'broadcaster_confirmed')]
    if len(confirmed) == 1:
        return dict(confirmed[0])
    return None


def load_freq_index():
    """Every transponder we know for a channel, reachable by the name the sources use or any recorded spelling."""
    try:
        doc = load(FREQ)
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for c in doc.get('channels') or []:
        # 2026-12-13 (parent): this kept only the lines whose status is exactly `recorded` and dropped the ones
        # whose status is `confirmed` - the weaker line, on purpose. Measured on ON Sport: the card carried
        # 12015 V (`recorded`, one source) while the registry's primary line is 11977 V (`confirmed`, two
        # sources). The intent was to keep a line with a source behind it and leave out the ones the registry
        # holds open beside a conflict, so the exclusion is now the held-open states, not everything but one.
        sats = [_freq_line(s) for s in c.get('satellites') or []
                if (s.get('status') or 'recorded') not in FREQ_HELD_OPEN]
        # the primary line first, then a confirmed one, then a recorded one: whoever reads the first entry of
        # `satellites` without knowing what `primary_line` means still reads the right transponder.
        sats.sort(key=lambda l: (0 if l.get('primary_line') else 1, FREQ_ORDER.get(l.get('status'), 4)))
        rec = {'channel_id': c.get('channel_id'), 'kind': c.get('kind'), 'platform': c.get('platform'),
               'app_only': bool(c.get('app_only')), 'satellites': sats}
        primary = _frequency_primary(sats)
        if primary is not None:
            rec['frequency_primary'] = primary
        for n in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if n:
                out.setdefault(norm(n), rec)
    return out


ARABIC_RE = re.compile(r'[\u0600-\u06FF]')


def settle_channel_entries(rows, freq_idx=None, drop_undrawn=True):
    """One entry per channel and one line per satellite, on the row the app draws.

    Owner 2026-12-14 (parent), reading the published centre on 2026-12-01|15:00|ys:687954|ys:205189: `channels[]`
    carried «أون سبورت ماكس» with TWO lines on 7.0W (11977 and 12015) and the same channel again as «On Sport Max»
    with no id - which is the "unknown satellite" line the screen drew. Measured on the 15:44:36Z centre: of 395 rows
    carrying channels[], 87 repeated a channel, 80 carried a null channel_id somewhere, and 55 had two lines on one
    position.

    Three rules, the same three the registry already applies:
      * a null channel_id is filled from the registry when the name resolves - the app cannot merge what has no id;
      * entries that resolve to one channel_id are ONE entry, and the Arabic name is the one that stays;
      * one line per (channel, position): confirmed first, then primary_line, then the registry's own order, and every
        line that is dropped is named with its value and its source in `channels_lines_dropped`.
    Nothing is invented: a line enters only from what the row already carries, and an entry with no id and no
    resolvable name stays as it is, counted.
    """
    idx = freq_idx if freq_idx is not None else load_freq_index()
    st = {'rows': 0, 'merged': 0, 'id_filled': 0, 'lines_dropped': 0, 'unresolved': 0, 'dropped': [],
          'carried_moved': 0, 'entries_not_drawn': 0, 'not_drawn': [], 'same_line_twice': 0}
    for rec in rows or []:
        chans = [c for c in (rec.get('channels') or []) if isinstance(c, dict)]
        if not chans:
            continue
        st['rows'] += 1
        for c in chans:
            if not c.get('channel_id'):
                hit = idx.get(norm(c.get('name'))) or idx.get(norm(str(c.get('name') or '').split(' ')[0]))
                if hit and hit.get('channel_id'):
                    c['channel_id'] = hit['channel_id']
                    c['channel_id_source'] = 'registry name match'
                    st['id_filled'] += 1
        groups, order = {}, []
        for c in chans:
            key = c.get('channel_id') or ('name:' + norm(c.get('name')))
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(c)
        merged = []
        for key in order:
            group = groups[key]
            if len(group) > 1:
                st['merged'] += len(group) - 1
            winner = next((c for c in group if ARABIC_RE.search(str(c.get('name') or ''))), group[0])
            lines = []
            for c in group:
                lines.extend([x for x in (c.get('satellites') or []) if isinstance(x, dict)])
            by_pos, pos_order = {}, []
            for ln in lines:
                pos = (ln.get('position') or '').strip()
                if pos not in by_pos:
                    by_pos[pos] = []
                    pos_order.append(pos)
                # 2026-12-15: the same transponder reaches this pass twice - once from the registry line and once
                # from the card the layer read - and the counter called the second copy a dropped line. Measured on
                # the 08:39Z build: 23 of the 23 "lines dropped on one position" were the same frequency on the
                # same position as the line that was kept. A copy is not a loss, so it is counted as a copy.
                twin = next((x for x in by_pos[pos]
                             if same_transponder(x, ln) and x.get('frequency_mhz') == ln.get('frequency_mhz')
                             and x.get('polarity') == ln.get('polarity')), None)
                if twin is not None:
                    st['same_line_twice'] += 1
                    if (ln.get('status') in ('confirmed', 'broadcaster_confirmed')
                            and twin.get('status') not in ('confirmed', 'broadcaster_confirmed')):
                        twin.update({k: v for k, v in ln.items() if v not in (None, '', [], {})})
                    continue
                by_pos[pos].append(ln)
            kept = []
            for pos in pos_order:
                cands = by_pos[pos]
                # 2026-12-14 (parent): a carried line is a record of a read, not a listing. `state: not_listed` is
                # the guard saying "this transponder was published and the source stopped listing it" - collapsing
                # it against a live line on the same position would delete that record, which is the one thing the
                # guard exists to prevent. Carried lines stay beside the live one and never displace it.
                carried = [l for l in cands if l.get('state') == 'not_listed']
                cands = [l for l in cands if l.get('state') != 'not_listed']
                if not cands:
                    # nothing live holds this position, so the carried line is the only record of it and the
                    # drawn array keeps it: losing it would be the deletion the guard exists to prevent.
                    kept.extend(carried)
                    continue
                cands.sort(key=lambda l: (0 if (l.get('status') in ('confirmed', 'broadcaster_confirmed')) else 1,
                                          0 if l.get('primary_line') else 1))
                kept.append(cands[0])
                for lost in cands[1:]:
                    st['lines_dropped'] += 1
                    st['dropped'].append({'match_key': rec.get('match_key'), 'channel': winner.get('name'),
                                          'position': pos, 'dropped_mhz': lost.get('frequency_mhz'),
                                          'kept_mhz': cands[0].get('frequency_mhz'),
                                          'dropped_status': lost.get('status'),
                                          'dropped_sources': lost.get('sources')})
                # 2026-12-15 (owner, through parent): a carried line beside a live one is a record of a read the
                # source stopped listing, not a second transponder - and the card drew it as a second line
                # («أون سبورت بلس» 11977 and 12015 on one row, with the second one stale since 2026-12-05). The
                # record stays in the file, beside the entry, where nothing draws it.
                if carried:
                    held = winner.setdefault('satellites_not_listed', [])
                    for l in carried:
                        if not any(same_transponder(l, x) for x in held):
                            held.append(l)
                            st['carried_moved'] += 1
            winner['satellites'] = kept
            merged.append(winner)
        # 2026-12-15 (owner, through parent): "السطر اللي قمره مش معروف مايتعرضش". An entry with no id and no
        # transponder is the line the screen drew as «قمر غير معروف»: the app cannot merge it, no source gave it a
        # satellite, and drawing it beside a channel that has both says nothing a reader can use. It is not
        # deleted - it is written on the row as `channels_not_drawn` with the reason, so the next reader sees it.
        drawn, not_drawn = [], []
        for c in merged:
            if drop_undrawn and not c.get('channel_id') and not (c.get('satellites') or []):
                st['entries_not_drawn'] += 1
                not_drawn.append({'name': c.get('name'),
                                  'why': 'no channel_id the app can merge and no transponder any source named'})
                continue
            drawn.append(c)
        merged = drawn
        if not_drawn:
            rec['channels_not_drawn'] = not_drawn
            st['not_drawn'].extend([dict(x, match_key=rec.get('match_key')) for x in not_drawn])
        else:
            rec.pop('channels_not_drawn', None)
        if not any(c.get('channel_id') for c in merged):
            st['unresolved'] += 1
        rec['channels'] = merged
        if not merged:
            rec.pop('channels', None)
    return st


def channels_for(rec, sat_by_ident, freq_idx):
    """The broadcasters this match carries, each with the transponders of its channel.

    2026-12-07, reading B: the tab asks which channel carries the match, then the others on other
    satellites. A row whose own channel fields name a broadcaster keeps that broadcaster as an entry even when no
    source proves which transponder it sits on - the card shows the channel and no satellite line, which is what
    the row already says. Nothing is invented either way: a satellite enters satellites[] only when a source gave
    it, a platform carries no frequency at all, and an entry with nothing known keeps an empty satellites[].
    """
    k = ident(rec.get('date'), rec.get('home_ar'), rec.get('away_ar'))
    entries, by_name = [], {}

    def add(name, sats, channel_id=None, kind=None, platform=None, scope=None, commentator=None,
            frequency_primary=None):
        raw = name
        name, descriptor = channel_brand(name)
        # 2026-12-17 (parent 06:45 EET): this is the line the card prints. It copied the listing's spelling, so
        # one channel reached the centre as `إم بي سي شاهد رياضة` (50), `MBC شاهد | رياضة` (5), `MBC Shahid منصة
        # شاهد` (1) and `شاهد` (1). The registry publishes one name for the channel, and `registry_channel_name`
        # is the function that already answers it - it was wired into `channel_ar` and never into this entry.
        name = registry_channel_name(name)
        n = norm(name)
        if not n:
            return
        cur = by_name.get(n)
        if cur is None:
            cur = {'name': name, 'channel_id': channel_id, 'kind': kind, 'platform': platform,
                   'scope': scope, 'commentator_ar': commentator, 'satellites': []}
            if descriptor:
                cur['descriptor'] = descriptor
            by_name[n] = cur
            entries.append(cur)
        elif descriptor and not cur.get('descriptor'):
            cur['descriptor'] = descriptor
        for s in sats:
            sig = (s.get('satellite'), s.get('position'), s.get('frequency_mhz'), s.get('polarity'))
            if not any((x.get('satellite'), x.get('position'), x.get('frequency_mhz'), x.get('polarity')) == sig
                       for x in cur['satellites']):
                cur['satellites'].append(s)
        for fld, val in (('channel_id', channel_id), ('kind', kind), ('platform', platform),
                         ('scope', scope), ('commentator_ar', commentator)):
            if cur.get(fld) in (None, '') and val not in (None, ''):
                cur[fld] = val
        if frequency_primary and not cur.get('frequency_primary'):
            cur['frequency_primary'] = frequency_primary

    for b in sat_by_ident.get(k) or []:
        name = (b.get('channel') or '').strip()
        if not name:
            continue
        f = freq_idx.get(norm(name)) or freq_idx.get(norm(channel_brand(name)[0])) or {}
        sats = list(f.get('satellites') or [])
        if not sats and b.get('frequency_mhz') and b.get('satellite'):
            sats = [{'satellite': b.get('satellite'), 'position': b.get('position'),
                     'frequency_mhz': b.get('frequency_mhz'), 'polarity': b.get('polarity'),
                     'encryption': b.get('encryption')}]
        add(name, sats, b.get('channel_id') or f.get('channel_id'), b.get('channel_kind') or f.get('kind'),
            b.get('platform') or f.get('platform'), b.get('broadcast_scope'), b.get('commentator_ar'),
            f.get('frequency_primary'))

    primary = rec.get('channel_primary') if isinstance(rec.get('channel_primary'), str) else ''
    named = [primary]
    for fld in ('channel_alt', 'channel_others'):
        v = rec.get(fld)
        named += [v] if isinstance(v, str) else [x for x in (v or []) if isinstance(x, str)]
    for name in named:
        name = (name or '').strip()
        if not name:
            continue
        f = freq_idx.get(norm(name)) or {}
        add(name, list(f.get('satellites') or []), f.get('channel_id'), f.get('kind'), f.get('platform'), None,
            rec.get('commentator_ar') if norm(name) == norm(primary) else None, f.get('frequency_primary'))
    return entries


# Two satellites 0.3 degrees apart share one dish, and the matching layer already treats the 7 slot as one
# position. The guard compares the same way: a transponder that moves between those two spellings is the same
# transponder, but one that disappears is a loss.
POS_SAME = {'7.3W': '7.0W'}


def same_transponder(a, b):
    if a.get('polarity') != b.get('polarity'):
        return False
    if POS_SAME.get(a.get('position'), a.get('position')) != POS_SAME.get(b.get('position'), b.get('position')):
        return False
    fa, fb = a.get('frequency_mhz'), b.get('frequency_mhz')
    if fa is None or fb is None:
        return a.get('satellite') == b.get('satellite')
    return abs(float(fa) - float(fb)) <= 1


# A time that came back from a published file is not a read of any page this cycle: it says so, and it names
# the file and the commit it came from.
RESTORED_KIND = 'restored_from_published'


def _settled_entries(entries, freq_idx=None):
    """`settle_channel_entries` over a copy of one row's array - the shape a comparison may read.

    2026-12-14 (parent): the published file still carries arrays written before the settle pass existed (one channel
    written twice, two lines on one position), so a guard that compares a settled read against an unsettled floor
    reads a merge as a lost broadcaster and puts the duplicates back. Measured on the 16:36:54Z centre: the Al Ahly
    row kept «أون سبورت onsport» with 11977 and 12015 beside «ON Sport» with no id, after the settle had merged them.
    The floor is settled on a copy, so `prev_rows` is never mutated and the guard still holds the same rule over the
    same shape. With no index the merge still runs on ids and names, and no id is invented.
    """
    # 2026-12-15: the carried records travel with the copy. They are the guard's own memory of a transponder the
    # source stopped listing; dropping them here made the guard forget a line it had carried, so the record left the
    # file instead of moving beside the entry where nothing draws it.
    rows = [{'channels': [dict(e, satellites=[dict(s) for s in (e.get('satellites') or [])],
                               **({'satellites_not_listed': [dict(s) for s in (e.get('satellites_not_listed') or [])]}
                                  if e.get('satellites_not_listed') else {}))
                          for e in (entries or []) if isinstance(e, dict)]}]
    if not rows[0]['channels']:
        return list(entries or [])
    # `drop_undrawn=False`: the comparison is about broadcasters, and a broadcaster that published no line is
    # still a broadcaster the row published. Dropping it here would hide a real loss from the guard.
    settle_channel_entries(rows, freq_idx if freq_idx is not None else {}, drop_undrawn=False)
    return rows[0]['channels']


def guard_channels_array(out, prev_rows, freq_idx=None):
    """A row never loses a broadcaster it already published, and an entry never loses its transponder.

    Same rule as every other guard in this file: the published file is the floor. A row that had two broadcasters
    keeps two.

    2026-12-12 (parent): "مفيش حاجة تتشال - الحالة تتكتب". A channel that stops listing a transponder has not
    deleted it, so the transponder stays on the row carrying the time it was last read and `state: not_listed`,
    and the build goes on. When the source states a different transponder for that channel, the new one is the
    row's and the old one is carried beside it with `replaced_by` naming what took its place. The screen shows
    the last known frequency and says it is not confirmed - not an empty row and not a stopped build. What still
    stops the build is a broadcaster that disappears from the row, because that is a row losing something it had.

    This block was lost once: a whole-file replacement of this script (54523084) carried the version from
    before the change, so the guard went back to raising and the centre stopped again at 23:22Z. A patch that
    replaces a file replaces its history too.
    """
    conflicts = []
    floor_settled = 0
    prev = {}
    for r in prev_rows:
        for k in [r.get('match_key')] + list(r.get('legacy_keys') or []):
            if k:
                prev[k] = r
    for r in out:
        old = None
        for k in [r.get('match_key')] + list(r.get('legacy_keys') or []):
            if k in prev:
                old = prev[k]
                break
        if not old:
            continue
        old_entries = old.get('channels') or []
        if not old_entries:
            continue
        # The floor is compared as the row will be drawn: an array the settle pass would merge is not a bigger
        # array, and reading it as one put the duplicates back (see `_settled_entries`).
        _settled_floor = _settled_entries(old_entries, freq_idx)
        if len(_settled_floor) != len(old_entries):
            floor_settled += 1
        old_entries = _settled_floor
        new_entries = r.get('channels') or []
        if len(new_entries) < len(old_entries):
            # Owner 2026-12-12 (parent 18:00): the rule is right, the reach was wrong. One row of 806 stopped the
            # whole centre - and with it the kickoff repair, the coverage fix and everything behind them. The row
            # keeps the broadcasters it published, the disagreement is written beside it, and the build goes on.
            conflicts.append({'match_key': r.get('match_key'), 'kind': 'fewer_broadcasters',
                              'published': len(old_entries), 'read_this_cycle': len(new_entries),
                              'read_at_utc': r.get('channels_read_at') or old.get('channels_read_at'),
                              'kept': 'the published array'})
            r['channels'] = old_entries
            continue
        by_name = {e.get('name'): e for e in new_entries}
        for e in old_entries:
            cur = by_name.get(e.get('name'))
            if cur is None:
                # same rule, same reach: the row keeps what it published and says which name went missing
                conflicts.append({'match_key': r.get('match_key'), 'kind': 'broadcaster_missing',
                                  'name': e.get('name'), 'published': len(old_entries),
                                  'read_this_cycle': len(new_entries),
                                  'read_at_utc': r.get('channels_read_at') or old.get('channels_read_at'),
                                  'kept': 'the published array'})
                r['channels'] = old_entries
                break
            cur_sats = cur.setdefault('satellites', [])
            # a record the row already keeps counts as a transponder it already published: it must not be lost
            # because the drawn array moved it beside the entry.
            old_sats = (e.get('satellites') or []) + [x for x in (e.get('satellites_not_listed') or [])
                                                      if not any(same_transponder(x, y)
                                                                 for y in (e.get('satellites') or []))]
            new_ones = [t for t in cur_sats if not any(same_transponder(t, p) for p in old_sats)]
            carried = []
            for sat in old_sats:
                if any(same_transponder(sat, t) for t in cur_sats):
                    continue
                gone = dict(sat)
                gone['state'] = 'not_listed'
                gone['last_seen'] = (sat.get('last_seen') or e.get('last_seen')
                                     or old.get('read_at_utc') or old.get('channels_read_at'))
                if len(new_ones) == 1:
                    gone['replaced_by'] = {'position': new_ones[0].get('position'),
                                           'frequency_mhz': new_ones[0].get('frequency_mhz')}
                carried.append(gone)
            if carried:
                cur_sats.extend(carried)
    print('broadcaster conflicts: %d row(s) kept their published array, of %d row(s) walked | the floor was settled '
          'first: %d published array(s) carried a duplicate the settle pass merged'
          % (len(conflicts), len(out or []), floor_settled))
    return conflicts


def load_venue_ref():
    """Stadium and referee in Arabic, read off the FotMob match page by the match-details lane."""
    try:
        return load(VENUE_REF).get('matches') or {}
    except Exception:  # noqa: BLE001 - no layer is not an error, it just fills nothing
        return {}


def load_ys_ref():
    """The referee the ysscores match page carries, from the channel lane's own layer.

    2026-12-07: the referee comes from the page we already read for the channels, and it fills a row only
    where nothing else gave one. Keyed by the current match_key and every older key the layer keeps for it.

    the whole row, not just the name. The row carries the page (`url`) and the moment it
    was read (`fetched_at`), and a name that goes out without them cannot be re-checked against the page it came
    from. `apply_ys_ref` reads those two off the row.
    """
    out = {}
    try:
        for m in load(YS_LAYER).get('matches') or []:
            ref = (m.get('referee') or '').strip()
            if not ref:
                continue
            for k in [m.get('match_key')] + list(m.get('key_history') or []):
                if k:
                    out.setdefault(k, m)
    except Exception:  # noqa: BLE001 - no layer is not an error, it fills nothing
        return {}
    return out


def load_score_corrections():
    """({match_key: record}) from data/score_corrections.json, through the shared reader.

    The file, the schema and the refusal live in scripts/score_corrections.py because match_scorers.json is built from
    the same records: one corrections file feeds every builder that writes a score, and a builder that carried its own
    copy of the rule is how two files end up publishing two different results for one match.
    """
    return score_corrections.load(SCORE_CORRECTIONS)


def apply_score_corrections(rec, corr):
    """Write a proved correction over a published score, keeping the superseded values on the row.

    The row keeps the page and the read time the corrected score came from, in the same fields a live read uses, so a
    reader cannot tell a corrected score from any other proved one - and `score_superseded` says what it used to say,
    which is what makes the change auditable instead of silent.
    """
    if not corr:
        return 0
    old = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    rec['score_home'] = corr['home']
    rec['score_away'] = corr['away']
    score = dict(old)
    score['home'] = corr['home']
    score['away'] = corr['away']
    # The source stays the site the value was read from, not the file that carried the decision: a block whose
    # source and source_url name different sites is a block a reader cannot check. The correction says so itself.
    score['source'] = corr.get('source') or old.get('source') or 'unstated'
    score['corrected_by'] = 'data/score_corrections.json'
    score['superseded'] = corr['superseded']
    score['as_of'] = corr['read_at_utc']
    score['verified_url'] = corr['source_url']
    score['verified_at'] = corr['read_at_utc']
    score.setdefault('side_basis', old.get('side_basis') or 'page_side_order')
    rec['score'] = score
    rec['source_url'] = corr['source_url']
    rec['read_at_utc'] = corr['read_at_utc']
    # A corrected score makes the published goal list a list for the old score. Saying nothing would publish 3-2
    # with two goalscorers under it, which is the short list this lane already treats as a defect - so the row says
    # out loud which score its list belongs to, and goals_state reads not_recorded instead of recorded.
    sc = rec.get('scorers') if isinstance(rec.get('scorers'), dict) else {}
    # 2026-12-18 (parent 16:20 Cairo): a correction that lowers a side's score IS a cancelled goal. The row's own
    # score_correction_note_ar promised the goal was still in the list typed «ملغي», and the list carried it as a
    # goal that counted - two opposite statements on one row, and the note is what reaches the screen.
    # type_the_cancelled_goals() reads the tick; this cancellation came from data/score_corrections.json, which
    # that function never saw. One rule, two sources, and only one of them was wired. The latest counting goal on
    # the side that lost a goal is the one that was cancelled - the same rule the tick path uses.
    _sup = corr.get('superseded') if isinstance(corr.get('superseded'), dict) else {}
    for _side in ('home', 'away'):
        try:
            _lost = int(_sup.get(_side)) - int(corr[_side])
        except (TypeError, ValueError):
            _lost = 0
        if _lost <= 0:
            continue
        _entries = [e for e in (sc.get(_side) or [])
                    if isinstance(e, dict) and counts_as_a_goal(e)
                    and isinstance(e.get('minute'), int) and not isinstance(e.get('minute'), bool)]
        if not _entries:
            continue
        _best = max(_entries, key=lambda e: e.get('minute'))
        _best['type'] = 'disallowed'
        _best['disallowed_basis'] = {'event': 'score_correction', 'goal_minute': _best.get('minute'),
                                     'seen_at': corr.get('read_at_utc'),
                                     'sources': [corr.get('source') or 'unstated'],
                                     'says': corr.get('says'),
                                     'superseded': _sup}
    # The "short list" marks apply_scorers wrote were measured against the score that was just replaced, because the
    # corrections run later in the build. A row whose list now matches its corrected score said the list was short
    # (Aalesund 1-4 carried goals_incomplete expected 2, found 1 under a complete 1-4 list). They are measured again
    # against the corrected score, so a list that is really short keeps its mark and a complete one loses it.
    stale = [k for k in (rec.get('absent') or {}) if str(k).startswith('goals_incomplete')]
    if stale:
        absent = dict(rec['absent'])
        for k in stale:
            absent.pop(k)
        short = []
        for side in ('home', 'away'):
            goals = corr[side]
            have = len([e for e in (sc.get(side) or []) if e.get('player')])
            if goals > 0 and have < goals:
                short.append((side, goals, have))
        if len(short) == 1:
            absent['goals_incomplete.' + short[0][0]] = {'expected': short[0][1], 'found': short[0][2]}
        elif short:
            absent['goals_incomplete'] = {'expected': sum(g for _s, g, _h in short),
                                          'found': sum(h for _s, _g, h in short)}
        if absent:
            rec['absent'] = absent
        else:
            rec.pop('absent', None)
    # Counted, not listed: a goal typed disallowed stays in the list and does not count, so a list that adds up to
    # the corrected score after the typing above must not be told it belongs to the superseded score.
    _counted = counting_goals_of(rec)
    if (_counted.get('home'), _counted.get('away')) != (corr['home'], corr['away']):
        absent = rec.get('absent') if isinstance(rec.get('absent'), dict) else {}
        _sup_pair = (corr['superseded'].get('home'), corr['superseded'].get('away'))
        if isinstance(_sup_pair[0], int) and isinstance(_sup_pair[1], int):
            absent['goals'] = ('the published score was corrected to %d-%d from %d-%d: the goal list on this row '
                               'belongs to the superseded score and does not add up to the corrected one'
                               % (corr['home'], corr['away'], _sup_pair[0], _sup_pair[1]))
        else:
            # Owner 2026-12-19 (parent 16:37 Cairo): a correction can fill a score the row never had - two finished
            # fixtures from 2026-12-10 carried no score at all and read `score_unreadable` for nine days. There is no
            # superseded pair to print, and `%d` on None is a crash in the middle of a build, so the sentence says
            # what actually happened instead.
            absent['goals'] = ('the published score was corrected to %d-%d and the row carried no score before it: '
                               'the goal list on this row was never measured against a score and does not add up to '
                               'the corrected one' % (corr['home'], corr['away']))
        rec['absent'] = absent
    rec['score_superseded'] = corr['superseded']
    rec['score_correction_note_ar'] = corr.get('note_ar')
    if corr.get('corroborated_by'):
        rec['score_correction_corroborated_by'] = list(corr['corroborated_by'])
    return 1


def score_read_instant(rec):
    s = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    raw = str(s.get('as_of') or '')
    try:
        return dt.datetime.strptime(raw[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


COMMENTATOR_FILL = os.path.join(ROOT, 'pipeline', 'commentator_fill.json')


def apply_announced_commentators(rows, path=None):
    """The commentator the commentator lane announced, read by its own path.

    The fill file reaches the centre through merge_channel_fill, which gates on a row's channel_state and
    channel_ar - and a commentator row carries neither, so it was recorded 'noted only' and the name never landed:
    eight names announced in the 15:39 round were still missing from the 16:08 and 16:36 builds while
    pipeline/commentator_fill.json held them. Asking the commentator lane to stamp channel fields on its rows would
    make its rows claim to come from the channels pass, which is not true. So the centre reads the file itself, and
    only the rows the lane marked `announced`: a row the lane has not published says nothing about the commentator.
    """
    try:
        with open(path or COMMENTATOR_FILL, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return 0
    said, absence_for, channel_said = {}, {}, {}
    for r in doc.get('rows') or []:
        key = str(r.get('match_key') or '').strip()
        if not key:
            continue
        # 2026-12-18 (parent 17:58 Cairo): the batch names the carrier as well as the commentator, and the centre
        # takes the channel line from match_channels.json only. Measured on 2026-12-20|16:00|ys:101745|ys:102049:
        # the fill carried primary.channel_ar «بي إن سبورت 2» and match_channels.json carried channel_ar null, so
        # a channel the source printed was lost between two files. The name comes from the page, not from a guess,
        # so it fills an empty slot and never replaces a value the channels lane wrote.
        _p = r.get('primary') if isinstance(r.get('primary'), dict) else {}
        _ch = str(_p.get('channel_ar') or r.get('channel_ar') or '').strip()
        if _ch:
            channel_said[key] = _ch
        name = str(r.get('commentator_ar') or '').strip()
        if str(r.get('state') or '') == 'announced' and name:
            said[key] = name
            continue
        # 2026-12-14 06:46 Cairo (parent): a row with no name is not a withdrawal. Four names written at 18:45Z
        # and 20:44Z were gone by the 04:39Z build while their own pages still printed them at 04:45Z, because
        # this branch read any nameless row as "the lane has withdrawn it". The absence is kept here and judged
        # against the row it would change, below: only a read of that row's own page may take its name off.
        absence_for[key] = commentator_absence.read_from_a_fill_row(r)
    filled = stated = cleared = held = verdicts = 0
    for rec in rows:
        key = str(rec.get('match_key') or '')
        _fill_ch = channel_said.get(key)
        if _fill_ch and not str(rec.get('channel_ar') or '').strip():
            rec['channel_ar'] = _fill_ch
            rec['channel_source'] = 'commentator_fill.json:primary'
            filled += 1
        name = said.get(key)
        if name:
            if str(rec.get('commentator_ar') or '').strip() != name:
                if rec.get('commentator_ar'):
                    rec['commentator_was'] = rec['commentator_ar']
                rec['commentator_ar'] = name
                rec['commentator_source'] = 'commentator_fill.json:announced'
                filled += 1
            elif not rec.get('commentator_source'):
                rec['commentator_source'] = 'commentator_fill.json:announced'
            # 2026-12-14 (parent): where on the page the name sat is a fact about the page, so it is written
            # whether or not this build moved the name. A row that already carried the right name still learns
            # that the page printed it in a table rather than in a block.
            _layout = str(r.get('layout') or r.get('page_layout') or '').strip().lower()
            if _layout in ('block', 'table') and rec.get('commentator_page_layout') != _layout:
                rec['commentator_page_layout'] = _layout
                stated += 1
            # 2026-12-13 (parent): the state and the name left this build apart. The name was written here and the
            # state was decided before this pass ran, so a row took an announced name and kept `not_listed`. A name
            # is an announcement: the state is written beside it, and `disputed` is the one word that stays.
            state = str(rec.get('commentator_state') or '').strip().lower()
            if state not in ('announced', 'disputed'):
                rec['commentator_state'] = 'announced'
                stated += 1
            continue
        if key in absence_for and str(rec.get('commentator_source') or '').startswith('commentator_fill.json'):
            # 2026-12-14 (parent): silence is not a result. The absence the fill row carries may take this name off
            # only when it is a read of the page that gave the name, it kept the commentator box, and it is newer
            # than the read that gave the name. Anything else is an attempt, written on the row as one, and the
            # name the fill put there stays.
            _prov = rec.get('commentator_provenance')
            _prov = _prov if isinstance(_prov, dict) else {}
            absence = absence_for[key]
            may, why = commentator_absence.may_remove_a_name(
                absence, name_page=str(_prov.get('source_url') or rec.get('commentator_page_url') or '').strip() or None,
                name_read_at=str(_prov.get('read_at_utc') or rec.get('commentator_read_at_utc') or '').strip() or None)
            if not may:
                if str(rec.get('commentator_ar') or '').strip():
                    note = {'why': why, 'read_at_utc': absence.get('read_at_utc') or None,
                            'source_url': absence.get('source_url') or None,
                            'read_in': 'pipeline/commentator_fill.json'}
                    if rec.get('commentator_absence_refused') != note:
                        rec['commentator_absence_refused'] = note
                        held += 1
                continue
            # the fill said `announced` on an earlier build and says so no longer. The name it wrote goes with the
            # word that said where it came from, so the row stops claiming a name nobody is announcing.
            if rec.get('commentator_ar'):
                rec['commentator_was'] = rec['commentator_ar']
            rec['commentator_ar'] = None
            rec['commentator_source_was'] = rec.pop('commentator_source')
            # 2026-12-13 (parent): same rule as `a_language_is_not_a_name` - a step that edits a field edits the
            # state that describes it in the same step. This branch took the name off and left `announced` beside
            # an empty field, which is the impossible pair the guard was written for. A withdrawal is the lane
            # saying nobody is announced for this fixture, so the state says `not_listed`, and the page state stops
            # claiming it printed a name, by the same derivation `settle_commentator_page_state` uses for a row
            # with no name: a read clock means a page was read and printed nobody, no clock means nobody looked.
            was_state = str(rec.get('commentator_state') or '').strip()
            if was_state and was_state != 'not_listed':
                # written the way `commentator_was` is written beside it: the word this step took off, not the
                # first word that ever disagreed. A field that keeps an older disagreement cannot say what moved.
                rec['commentator_state_was'] = was_state
            rec['commentator_state'] = 'not_listed'
            if str(rec.get('commentator_page_state') or '').strip() == 'page_printed_the_name':
                rec['commentator_page_state'] = (
                    'page_read_no_name'
                    if str(rec.get('commentator_read_at_utc') or rec.get('read_at_utc') or '').strip()
                    else 'never_attempted')
            cleared += 1
            continue
        absence = absence_for.get(key)
        if absence is not None and not str(rec.get('commentator_ar') or '').strip():
            # 2026-12-14 08:45 Cairo (parent): a page that printed nobody is a result, and the centre has to say so
            # on the row - three fixtures sat at a 62.7h read clock with `not_announced_yet` while their pages had
            # been read at 04:48Z and printed «غير مدرج». This function is the centre's own reader of this file;
            # until now it took the announced rows and dropped every other verdict on the floor.
            may, why = commentator_absence.may_remove_a_name(absence)
            verdict = str(absence.get('verdict_state') or '').strip().lower()
            if may and verdict in ('not_listed', 'not_published_yet', 'not_announced_yet'):
                changed = 0
                if str(rec.get('commentator_state') or '').strip() != verdict:
                    rec['commentator_state'] = verdict
                    changed += 1
                note = str(absence.get('note') or '').strip()
                if note and str(rec.get('commentator_note_ar') or '').strip() != note:
                    rec['commentator_note_ar'] = note
                    changed += 1
                for field, value in (('commentator_source_url', absence.get('source_url') or None),
                                     ('commentator_read_at_utc', absence.get('read_at_utc') or None)):
                    if rec.get(field) != value:
                        rec[field] = value
                        changed += 1
                block = {'source_url': absence.get('source_url'), 'read_at_utc': absence.get('read_at_utc'),
                         'read_from': absence.get('read_in') or 'commentator_lane'}
                if rec.get('name_checked_no_name') != block:
                    rec['name_checked_no_name'] = block
                    changed += 1
                if changed:
                    verdicts += 1
    print('commentator: %d row(s) took an announced name from commentator_fill.json (%d announced in the file), '
          '%d row(s) had its state written beside the name, %d row(s) had a name withdrawn, '
          '%d name(s) held because the row that would have withdrawn them read no page, '
          '%d row(s) with no name took the verdict of a page that was read and printed nobody'
          % (filled, len(said), stated, cleared, held, verdicts))
    return filled


def photo_athlete_id(url):
    """The athlete id inside a photo URL, or None. Both lanes build it into the path."""
    m = re.search(r'/player/\d+/(\d+)\.png', str(url or '')) or re.search(r'Athletes/(\d+)', str(url or ''))
    return m.group(1) if m else None


# The pairs a name is written with on one page and with the other on the next: the same sound, two letters.
# 2026-12-13 (parent): بيتر كوركيس and بيتر جورجيس are one player, and a rule that cannot see that removes a correct
# photo. This is normalisation, not tolerance: after the fold the two names must be equal character for character.
PHONETIC_FOLDS = (('\u067e', '\u0628'),   # پ -> ب
                  ('\u06a4', '\u0641'),   # ڤ -> ف
                  ('\u062c', '\u0643'),   # ج -> ك
                  ('\u0642', '\u0643'))   # ق -> ك


def photo_name_key(name):
    """The comparison key for a player name: the shared folds, then the phonetic pairs collapsed to one letter."""
    s = norm_player(name)
    for a, b in PHONETIC_FOLDS:
        s = s.replace(a, b)
    return re.sub(r'\s+', '', s)


def a_photo_belongs_to_the_name_beside_it(rows, events_rows=None):
    """A photo is published only when the id inside it resolves to the player the row names.

    Owner 2026-12-13 (parent): the first rule here asked whether the photo came from the same source as the name,
    and that withheld 250 photos of 1,130 to fix four - the sources differ over rights, not over identity. The
    question that matters is whether this photo is this player's.

    The id in the URL is the answer: `.../player/48/621690289075.png` is one athlete, and the events lane prints
    that id beside the name its own source gave. So the id is resolved against that lane and compared with the name
    on the row, after [photo_name_key] folds the spellings one player is written with. Equal: the photo stays, and a
    row whose two spellings differ is recorded in `name_variant` - two names for one player is a fact worth having.
    Different: the photo goes and the row says which name the id belongs to. No id in the URL, or an id the lane
    never names: the photo stays, and the row records that the id was not resolved.

    Measured on the served centre at 2026-12-13T15:06Z: 1,130 scorer rows - 746 resolved to the same name, 2 to a
    different one, 1 resolved to the same player under another spelling, 350 unresolved, 30 with no id.
    """
    index = {}
    for rec in (events_rows or []):
        if not isinstance(rec, dict):
            continue
        e = rec.get('events')
        if isinstance(e, dict):
            flat = [g for v in e.values() for g in (v or [])]
        elif isinstance(e, list):
            flat = e
        else:
            flat = []
        for g in flat:
            if not isinstance(g, dict):
                continue
            aid = photo_athlete_id(g.get('player_photo'))
            name = g.get('player_ar') or g.get('player')
            if aid and name:
                index.setdefault(aid, {})[photo_name_key(name)] = name
    withheld = unresolved = variants = 0
    for rec in (rows or []):
        sc = rec.get('scorers') if isinstance(rec, dict) else None
        if not isinstance(sc, dict):
            continue
        for side in ('home', 'away'):
            for r in sc.get(side) or []:
                if not isinstance(r, dict) or not r.get('photo'):
                    continue
                aid = photo_athlete_id(r.get('photo'))
                if not aid:
                    continue
                names = index.get(aid)
                if not names:
                    r['photo_id_state'] = 'unresolved'
                    unresolved += 1
                    continue
                key = photo_name_key(r.get('player'))
                if key in names:
                    if (r.get('player') or '').strip() != (names[key] or '').strip():
                        r['name_variant'] = {'row': r.get('player'), 'photo_id_name': names[key]}
                        variants += 1
                    continue
                r['photo_withheld'] = {
                    'photo_id': aid, 'id_belongs_to': sorted(names.values())[:3],
                    'why': 'the id inside this photo belongs to another player in the source that read it, and a '
                           'photo of another player is worse than no photo'}
                r['photo'] = None
                withheld += 1
    return withheld, unresolved, variants


def take_a_score_the_document_derived_from_its_goals(rows, details_dir=None):
    """A row whose score the centre could not prove takes the score its document read off its own goal list.

    Owner 2026-12-13 (parent): 6 finished matches published `score: null` and 3 of them had a document that states
    the score from its own goals (`score_state: from_goals`). A finished match with null on the card is a screen
    defect the reader sees; the document's number is arithmetic on rows it publishes, and it says so.

    Only a document that derives the number from its goals is taken - never a document's own unproven value - and
    the row records `score_source: goals_derived` with the document it came from. Returns how many rows took one.
    """
    directory = details_dir or DETAILS
    if not isinstance(rows, list) or not os.path.isdir(directory):
        return 0
    by_key = {}
    for fn in os.listdir(directory):
        m = DETAIL_NAME.match(fn)
        if not m:
            continue
        y, mo, d, hh, mm, a, b = m.groups()
        by_key['%s-%s-%s|%s:%s|ys:%s|ys:%s' % (y, mo, d, hh, mm, a, b)] = fn
    taken = 0
    for rec in rows:
        if not isinstance(rec, dict) or rec.get('score_home') is not None:
            continue
        fn = by_key.get(str(rec.get('match_key') or ''))
        if not fn:
            continue
        try:
            with open(os.path.join(directory, fn), encoding='utf-8') as f:
                doc = json.load(f)
        except Exception:  # noqa: BLE001 - an unreadable document is no evidence, not a failed build
            continue
        if doc.get('match_key') != rec.get('match_key'):
            continue
        score = doc.get('score')
        if not isinstance(score, dict) or score.get('score_state') != 'from_goals':
            continue
        home, away = score.get('home'), score.get('away')
        if home is None or away is None:
            continue
        rec['score_home'] = int(home)
        rec['score_away'] = int(away)
        rec['score'] = {'home': int(home), 'away': int(away)}
        rec['score_source'] = 'goals_derived'
        rec['score_source_document'] = {'match_key': doc.get('match_key'), 'file': fn,
                                        'score_state': 'from_goals',
                                        'why': ('the centre could prove no score for this fixture and its document '
                                                'states one from the goal list it publishes')}
        rec.pop('score_absent', None)
        taken += 1
    return taken


READ_CARRIED_NOTHING = 'read_carried_nothing'
READ_RETURNED_NO_PAGE = 'read_returned_no_page'
NO_READ_ISSUED = 'no_read_issued'

CLAIMS_THE_PAGE_WAS_READ = ('sources_read_none_named_one', 'page_has_no_stadium', 'named_in_latin_only',                            'not_published')


def every_empty_venue_or_referee_says_whether_a_read_was_attempted(rows, reads=None):
    """An empty stadium or referee carries the state that says whether anyone tried, and the attempt beside it.

    Owner 2026-12-13 (parent): "لو venue/referee فاضيين ومفيش read_attempt مسجّل، ده فشل مش null". Measured on the
    served centre at 16:37Z: 39 rows with no stadium and no state at all, 58 with no referee and no state, and 367
    rows saying `not_read` - one word for "the lane stopped reading" and for "nobody ever asked".

    The attempt comes from the unified record (`scripts/read_attempts.py`), not from one lane's file: a guard that
    can only see the 365scores reads cannot decide about a cell an ysscores or filgoal read answered, and a cell it
    cannot decide about is a cell it treats as unread.
    """
    reads = reads if reads is not None else read_attempts.attempts()
    counts = {'stadium': 0, 'referee': 0, 'attempts_written': 0, 'claims_a_read_with_no_attempt': 0}
    for rec in rows:
        _attempts = reads.get(str(rec.get('match_key') or '')) or []
        if isinstance(_attempts, dict):
            _attempts = [_attempts.get('read_attempt') or {}]
        attempt = next((a for a in _attempts if a.get('at')), None)
        for field, absent in (('stadium_ar', 'stadium_ar_absent'), ('referee_ar', 'referee_ar_absent')):
            if str(rec.get(field) or '').strip():
                continue
            state = str(rec.get(absent) or '').strip()
            if not state:
                if attempt and attempt.get('outcome') == 'read':
                    rec[absent] = 'sources_read_none_named_one'
                    # 2026-12-13 (parent): a screen reads this field, so the value is a key, not a sentence. The
                    # sentence moves to `_note` beside it - the reader who wants the page and the lane still has
                    # them, and the code that branches on the reason compares one token.
                    rec[absent + '_reason'] = READ_CARRIED_NOTHING
                    rec[absent + '_note'] = ('the page was read on %s (%s) and carried nothing for this field'
                                             % (attempt.get('at'), attempt.get('lane')))
                elif attempt:
                    rec[absent] = 'not_read'
                    rec[absent + '_reason'] = READ_RETURNED_NO_PAGE
                    rec[absent + '_note'] = ('a read was issued on %s (%s) and did not return a page'
                                             % (attempt.get('at'), attempt.get('lane')))
                else:
                    rec[absent] = 'not_probed'
                    rec[absent + '_reason'] = NO_READ_ISSUED
                    rec[absent + '_note'] = 'no read was ever issued for this field on this row'
                counts['stadium' if field == 'stadium_ar' else 'referee'] += 1
                state = rec[absent]
            if attempt:
                rec[field + '_read_attempt'] = attempt
                counts['attempts_written'] += 1
                if attempt.get('outcome') == 'read' and state in ('not_read', 'not_probed'):
                    # the state was written before this record existed: the page has since been read and carried
                    # nothing for this field, which is a different fact from "nobody asked".
                    rec[absent] = 'sources_read_none_named_one'
                    # 2026-12-13 (parent): a screen reads this field, so the value is a key, not a sentence. The
                    # sentence moves to `_note` beside it - the reader who wants the page and the lane still has
                    # them, and the code that branches on the reason compares one token.
                    rec[absent + '_reason'] = READ_CARRIED_NOTHING
                    rec[absent + '_note'] = ('the page was read on %s (%s) and carried nothing for this field'
                                             % (attempt.get('at'), attempt.get('lane')))
                    counts['states_corrected'] = counts.get('states_corrected', 0) + 1
                    state = rec[absent]
            elif state in CLAIMS_THE_PAGE_WAS_READ:
                counts['claims_a_read_with_no_attempt'] += 1
            else:
                # 2026-12-14 (parent): the unified record's window moved past this row's attempt, but the row
                # itself still carries it (`referee_ar_read_attempt`). A state saying `not_read` beside a
                # carried record of a successful read is the same contradiction as one beside a fresh record,
                # and it is settled here by naming the fact, never by raising the guard's budget. Measured on
                # the served centre: 14 rows, every one `not_read` with an attempt whose outcome was `read`.
                own = rec.get(field + '_read_attempt') or {}
                if own.get('at') and own.get('outcome') == 'read' and state in ('not_read', 'not_probed'):
                    rec[absent] = 'sources_read_none_named_one'
                    rec[absent + '_reason'] = READ_CARRIED_NOTHING
                    rec[absent + '_note'] = ('the page was read on %s (%s) and carried nothing for this field'
                                             % (own.get('at'), own.get('lane')))
                    counts['states_corrected'] = counts.get('states_corrected', 0) + 1
                    state = rec[absent]
    print('empty venue or referee: %d stadium state(s) and %d referee state(s) written, %d attempt(s) copied from '
          'the unified read record, %d state(s) corrected from "nobody asked" to "read and carried nothing", '
          '%d cell(s) say the page was read and the record holds no attempt for them'
          % (counts['stadium'], counts['referee'], counts['attempts_written'],
             counts.get('states_corrected', 0), counts['claims_a_read_with_no_attempt']))
    return counts


def _append_absence_conflict(rec, entry):
    """Record one conflict on the row, whether the row carries no list, a list, or `null`.

    2026-12-14: the centre lane died on `rec.setdefault('absence_conflicts', []).append(...)` with
    `AttributeError: 'NoneType' object has no attribute 'append'` - setdefault returns the value that is stored,
    and a row that carries `absence_conflicts: null` stores None, so the guard that exists to name an absence took
    the whole publish down instead. Two runs in a row (2877 and 2878) and match_center.json stood still behind it.
    """
    conflicts = rec.get('absence_conflicts')
    if not isinstance(conflicts, list):
        conflicts = []
        rec['absence_conflicts'] = conflicts
    conflicts.append(entry)
    return conflicts


def refuse_an_absence_that_contradicts_the_attempt_record(rows, budget=20):
    """An empty field that contradicts its own read record is marked on the row; a pattern of them fails the run.

    2026-12-13 (parent): this raised on the first bad row, so two fixtures on 27 and 29 December stopped the whole
    centre - every fixture off the screen for a row that is itself the defect. A guard that halts the run over one
    row is the defect. The contradiction is written on the row now (`absence_conflict`: what the absence says, what
    the read record says, and when), the build carries on, and only a run whose count passes the budget fails - a
    guard on the pattern, not on the row. Same shape as `score_conflict`.
    """
    bad = []
    for rec in rows:
        for field, absent in (('stadium_ar', 'stadium_ar_absent'), ('referee_ar', 'referee_ar_absent')):
            if str(rec.get(field) or '').strip():
                continue
            state = str(rec.get(absent) or '').strip()
            attempt = rec.get(field + '_read_attempt') or {}
            now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            if not state:
                bad.append((rec.get('match_key'), field, 'no state'))
                _append_absence_conflict(rec, {'field': field, 'absent_says': None,
                                               'read_attempt_says': attempt or None, 'at': now})
            elif attempt.get('at') and attempt.get('outcome') == 'read' and state in ('not_read', 'not_probed'):
                # `not_read` covers a read that was due and failed, so only a successful read contradicts it
                bad.append((rec.get('match_key'), field, 'says nobody read it, and a read is recorded'))
                _append_absence_conflict(rec, {'field': field, 'absent_says': state,
                                               'read_attempt_says': {'at': attempt.get('at'),
                                                                     'outcome': attempt.get('outcome'),
                                                                     'lane': attempt.get('lane')},
                                               'at': now})
    if len(bad) > budget:
        raise RuntimeError('%d empty field(s) contradict their read record, past the budget of %d: %s'
                           % (len(bad), budget, '; '.join('%s %s %s' % b for b in bad[:10])))
    return len(bad)


def no_row_is_published_without_a_state(rows, now=None):
    """A row with no status read says so with a null and a reason, never with a word the app was not taught.

    Measured 2026-12-13 on the built centre: 2 rows carried status null - both `appended_by_mirror`, both with a
    kickoff three days past and no score. This function answered that by publishing them as `unknown`, and `unknown`
    is not one of the four words the app knows: it reads any value it was never taught as not_started, so two
    fixtures from 2026-12-10 sat in the lists as matches still to come, and the feed gate refused the file for it
    (`status_not_in_app_vocabulary - 2`, health.json 2026-12-14T14:49:02Z).

    Owner 2026-12-14 (parent): a row whose kickoff passed more than three hours ago, with no score and no word the app
    knows, is dropped from the centre and named in `stale_unknown_dropped` - see drop_rows_the_app_cannot_place. A
    kickoff still ahead is not_started, which is true. A kickoff inside the play window keeps the null and the reason
    resolve_status wrote, because in play and not started cannot be told apart from that row.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    counts = {'not_started': 0, 'finished': 0}
    for rec in rows:
        if str(rec.get('status') or '').strip():
            continue
        ko = kickoff_instant(rec)
        if ko is not None and ko.tzinfo is None:
            ko = ko.replace(tzinfo=dt.timezone.utc)
        if ko is not None and ko > now:
            rec['status'] = 'not_started'
            rec['status_absent'] = {'state': 'not_started',
                                    'reason': 'no lane read a state for this row and its kickoff has not passed, '
                                              'so the fixture has not started'}
            counts['not_started'] += 1
        else:
            # 2026-12-14: this branch briefly left the row null with its reason, and the drop rule below then took
            # 179 rows out of the published centre - every one of them a row that names its reason and that the gate
            # already calls a legal shape.
            # Owner 2026-12-18 (parent 02:41 Cairo): "ممنوع توسيع القاموس بـunknown وممنوع postponed كتخمين. قيمة
            # واحدة مشتركة، والغياب يبقى في السكور مش في الحالة." The app knows exactly live/finished/not_started/
            # postponed and reads any other word as not_started, so `unknown` on a fixture whose kickoff passed a week
            # ago drew it as an upcoming match (measured: 2 rows, 2026-12-10|17:45|ys:480291|ys:8687 and
            # 2026-12-10|20:00|ys:10039|ys:439132). A kickoff that has passed is a fixture that is over: the state is
            # `finished` and the part that is missing is the score, which the row now says in its own words.
            rec['status'] = 'finished'
            rec['status_absent'] = {'state': 'finished',
                                    'reason': 'no lane read a state for this row; its kickoff has passed, so the '
                                              'fixture is over. The state is finished and the score is the part '
                                              'that is missing'}
            counts['finished'] = counts.get('finished', 0) + 1
            if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
                rec['score_absent_reason'] = (
                    'no lane read a score for this fixture and its kickoff has passed. scripts/resolve_365_fixtures '
                    'looked for it and its own record says so (state not_found); the row is finished with no score '
                    'rather than an invented one')
    if counts['not_started'] or counts['finished']:
        print('a row with no state read: %d published as not_started (kickoff ahead), %d as finished with its reason '
              '(kickoff passed and nothing was read - the state is over, the score is what is missing)'
              % (counts['not_started'], counts['finished']))
    return counts


STALE_UNKNOWN_AFTER = dt.timedelta(hours=3)
STALE_UNKNOWN_MAX = 10
STALE_UNKNOWN_DROPPED = {'count': 0, 'rows': [], 'full': []}


def drop_rows_the_app_cannot_place(rows, now=None):
    """A fixture long over that cannot say what happened is dropped from the centre, and the drop is published.

    Owner 2026-12-14 (parent): "صف كيكوفه عدّى أكتر من ٣ ساعات، ومفيش سكور، وstatus مش في قاموس التطبيق -> يتشال من
    المركز، ويتكتب في health.json باسم stale_unknown_dropped مع عدّاد وأسماء الصفوف. الشيل مش كدب - إحنا بنقول
    بالظبط إننا شيلناه وليه."

    All four words are claims this row cannot support: finished claims a result nobody read, not_started claims a
    fixture still to come four days after its kickoff, postponed claims a postponement no source stated, and the word
    `unknown` is honest in the file and a lie on the screen, because the app reads any word it was not taught as
    not_started. So the row leaves the file and the drop is named, with the key and the reason, in the document and
    from there in the gate's health.json. This is a rule over every row, not a repair of the two that were caught.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    kept, dropped = [], []
    rows_original = list(rows)
    for rec in rows:
        raw = str(rec.get('status') or '').strip().lower()
        # a null status is not this rule's business: the gate's own contract keeps a row that names its reason in
        # status_unresolved legal, and 179 of those were taken out of the published centre by a condition that read
        # "not in the vocabulary" as "not a word". Only a WORD outside the four is refused here.
        #
        # 2026-12-14 (run 3023, 16:03:44Z): restoring the word `unknown` for a passed kickoff with nothing read made
        # this rule see 185 rows, and the ceiling stopped the publish - correctly, but it also meant the rows never
        # came back. A row whose word is EXPLAINED on the row itself - status_absent with its state and reason, or
        # status_unresolved with a sentence - is not a word the app was never taught dropped in by a source; it is
        # this build saying it does not know, in the only vocabulary the app has. It stays in the file.
        explained = bool(str(rec.get('status_unresolved') or '').strip()) or bool(rec.get('status_absent'))
        placed = (not raw) or raw in APP_STATUSES or explained
        home, away = score_pair(rec)
        scored = home is not None and away is not None
        ko = kickoff_instant(rec)
        if ko is not None and ko.tzinfo is None:
            ko = ko.replace(tzinfo=dt.timezone.utc)
        if (not placed) and (not scored) and ko is not None and (now - ko) > STALE_UNKNOWN_AFTER:
            dropped.append({
                'match_key': rec.get('match_key'),
                'kickoff_utc': rec.get('kickoff_utc'),
                'status_raw': rec.get('status_raw') or rec.get('status'),
                'status_unresolved': rec.get('status_unresolved'),
                'appended_by': rec.get('source') or rec.get('state'),
                'reason': 'kickoff passed more than three hours ago, no score was read, and the row carries no word '
                          'the app knows: every one of the four would be a claim this row cannot support, so the row '
                          'is dropped and named here',
            })
            continue
        kept.append(rec)
    # Owner 2026-12-14 (parent): "لو الشيل أكتر من ١٠ أضعاف المتوقع، الرن يفشل وميكوميتش." The approved set was two
    # rows; a rule that takes ten times that is a rule that is wrong, and the centre must not publish its mistake. This
    # fires before the file is written, so the published centre keeps the rows it had and the run goes red instead.
    if len(dropped) > STALE_UNKNOWN_MAX:
        raise RuntimeError('refusing to publish: %d row(s) would be dropped as stale_unknown, over the ceiling of %d '
                           '(the approved set was two). The rule is wrong, not the rows: %s'
                           % (len(dropped), STALE_UNKNOWN_MAX,
                              ', '.join(str(d.get('match_key')) for d in dropped[:8])))
    if dropped:
        rows[:] = kept
    STALE_UNKNOWN_DROPPED['count'] = len(dropped)
    STALE_UNKNOWN_DROPPED['rows'] = dropped
    # the whole row, not the published record: the coverage guard counts the fields that left with it, and a field
    # that vanished because its row was dropped on purpose is not the silent shrink that guard exists to stop.
    STALE_UNKNOWN_DROPPED['full'] = [r for r in rows_original if r.get('match_key') in
                                     set(d.get('match_key') for d in dropped)] if dropped else []
    if dropped:
        print('dropped %d row(s) the app cannot place: %s'
              % (len(dropped), ', '.join(str(d.get('match_key')) for d in dropped[:6])))
    return dropped


def mark_an_unverified_score_in_the_centre(rows):
    """A score with no page behind it keeps its number and says so on the row.

    Owner 2026-12-13 (parent): "انشر الرقم ومعاه score_verified: false ... العلامة تبان على الشاشة". Until this,
    the number was removed and the reason recorded, and the result was 52 of the 388 finished rows on the served
    centre carrying no result at all (measured 18:39Z: 30 of them from 12-10, 13 from 12-07, 7 from 12-11), while
    the score sat on the same row's own live mirror. Hiding a number the feed did read is a claim too, and "finished
    with nothing" is the claim a viewer reads as broken.

    The row keeps the number, carries score_verified: false, and keeps the reason under score_unproven - what it says
    and how well it is backed, on the same row. A row whose score names the page it was read from carries
    score_verified: true, so the field is never absent on a scored row and nobody has to guess what absence means.
    """
    marked = 0
    for rec in rows:
        state = str(rec.get('score_source_state') or '').strip()
        # A number, not a container that could hold one: 42 upcoming rows carry an empty score dict, and counting
        # those as a published score put `score_verified: false` on a card with no number on it at all.
        _s = rec.get('score') if isinstance(rec.get('score'), dict) else {}
        has = (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)) \
            or (isinstance(_s.get('home'), int) and isinstance(_s.get('away'), int))
        if not has:
            continue
        # The number is published, so the row may not carry a block that says the number is not published. Measured
        # 2026-12-13 on the deployed document: 57 finished rows carried `score_absent` beside a score, two of them
        # with `score_verified: true` - the file told the app both things about the same value.
        rec.pop('score_absent', None)
        # Owner 2026-12-17 (parent 20:30 Cairo): "الصف اللي score_verified: true و score_read_url: None بيدّعي تحقق
        # مش موجود". `sourced` only says the score block named a source; it does not say anybody can go and read that
        # number. A row claims verification only when it also carries the page the number can be checked on -
        # score_read_url, the correction's verified_url, or the row's own source_url - and a row without one is
        # published as unproven with the reason, not as verified.
        _page = (rec.get('score_read_url') or rec.get('verified_url') or rec.get('source_url')
                 or (_s.get('verified_url') if isinstance(_s, dict) else None)
                 or (_s.get('source_url') if isinstance(_s, dict) else None))
        if state == 'sourced' and _page:
            rec['score_verified'] = True
            # a marker from an earlier build is not this build's finding: the row that now names its page must not
            # carry yesterday's "unproven" beside it
            rec.pop('score_unproven', None)
            rec.pop('score_note_ar', None)
        elif state == 'sourced':
            rec['score_verified'] = False
            rec['score_unproven'] = {
                'state': 'sourced_without_a_page',
                'reason': ('the score names a source but no page a reader can check it on, so it is published as '
                           'unproven'),
            }
            rec['score_note_ar'] = 'النتيجة مش مؤكدة'
            marked += 1
        elif state == 'contradicted':
            # 2026-12-18 (parent 23:23 EET): the state and the sentence said two different things. Measured on
            # 2026-12-18|13:00|ys:550433|ys:1787233: score_source_state `contradicted`, score_verification carrying
            # 1-5 from the 365 game endpoint read at 20:01:52Z, and the reason below reading "the score on this row
            # names no page it was read from" - which is not what happened. A contradiction names both values and
            # the page that said the other one, or it is not a contradiction.
            _v = rec.get('score_verification') if isinstance(rec.get('score_verification'), dict) else {}
            _page_named = _v.get('source_url') or _v.get('source') or ''
            rec['score_verified'] = False
            rec['score_unproven'] = {
                'state': 'contradicted',
                'reason': ('this row says %s-%s and %s read at %s says %s-%s, so the two do not agree'
                           % (rec.get('score_home'), rec.get('score_away'),
                              _page_named or 'a source the row does not name', _v.get('read_at_utc') or 'no time',
                              _v.get('home'), _v.get('away'))),
                'by': {'source': _v.get('source'), 'source_url': _v.get('source_url'),
                       'read_at_utc': _v.get('read_at_utc'),
                       'home': _v.get('home'), 'away': _v.get('away')},
            }
            rec['score_note_ar'] = 'النتيجة مش مؤكدة'
            marked += 1
        else:
            # 'unverified' and the missing annotation are the same fact about the row: nothing names the page the
            # number was read from. The 52 rows this rule was written for carried no annotation at all, so a test
            # for the word 'unverified' alone would have published them with no marker and no reason.
            rec['score_verified'] = False
            rec['score_unproven'] = {
                'state': state or 'unannotated',
                'reason': 'the score on this row names no page it was read from, so it is published as unproven',
            }
            # The marker has to be words a screen can draw, not only a boolean: `score_unproven.reason` is a sentence
            # for a person reading the file. Same field name shape the app already draws for a note beside a value.
            rec['score_note_ar'] = 'النتيجة مش مؤكدة'
            marked += 1
    print('score: %d row(s) carry a score with no page behind it; the number is published and marked '
          'score_verified: false' % marked)
    return marked


def mark_a_score_its_events_contradict(rows, events_rows):
    """A finished row whose own events do not add up to its score says so, when no page was read for the score.

    2026-12-13 (parent 22:37): "الـ١٢ اللي ملهمش صفحة: السكور ينشر بعلامة إنه مش متأكد". Measured on the served
    document at 22:40 Cairo: 37 finished rows carry a goal list whose count is not the score (11 of them name a
    page they were read from, 26 name none). Where a page exists the page is the judge and it agreed with the
    centre in all 3 that could be read, so those rows keep `score_verified: true` and the events lane is what
    gets held back. Where no page exists there is nothing to settle the disagreement: the number is still
    published - hiding it is a claim too - and it carries `score_verified: false` with both numbers on the row.
    """
    by_key = {r.get('match_key'): r for r in (events_rows or []) if isinstance(r, dict) and r.get('match_key')}
    marked = 0
    for rec in rows:
        if str(rec.get('status') or '').strip().lower() != 'finished':
            continue
        sh, sa = rec.get('score_home'), rec.get('score_away')
        if not (isinstance(sh, int) and isinstance(sa, int)):
            continue
        if rec.get('score_read_url'):
            # the page was read, so the disagreement is settled in the score's favour
            continue
        ev = by_key.get(rec.get('match_key')) or {}
        goals = sum(1 for x in (ev.get('events') or []) if isinstance(x, dict) and x.get('type') == 'goal')
        want = sh + sa
        if not goals or goals == want:
            continue
        rec['score_verified'] = False
        rec['score_unproven'] = {
            'state': 'events_disagree',
            'reason': ('the goal events on this fixture do not add up to its score and no page was read for the '
                       'score, so the number is published unproven'),
            'events_total': goals,
            'score_total': want,
            'score': [sh, sa],
        }
        rec['score_note_ar'] = 'النتيجة مش مؤكدة'
        marked += 1
    print('score: %d row(s) whose goal events do not add up to the score, with no page read for it: the number is '
          'published and marked score_verified: false' % marked)
    return marked


def carries_a_written_no_time_reason(rec):
    """True for a row whose own kickoff contract says, in words, that the source announced no time.

    Owner 2026-12-15 (parent 02:00 Cairo) asked where Raja v Al Ahly went: the fixture oscillated between
    `2027-01-08|17:00`, `2027-01-08|NA` and held, one cycle apart. It carries `kickoff_time_unknown: true`,
    `kickoff_state: not_announced` and `kickoff_reason_ar` - the documented `date|NA|home|away` shape - and the
    branch above this one publishes exactly that shape on purpose ("A row with a written reason is not a row to
    hide", where Raja v Al Ahly is named among the five fixtures that holding had deleted). This predicate is that
    same rule, in one place, so the two passes cannot disagree again.
    """
    return bool(rec.get('kickoff_time_unknown')
                or str(rec.get('kickoff_state') or '') == 'not_announced'
                or str(rec.get('kickoff_reason_ar') or '').strip())


def drop_rows_without_a_kickoff(rows):
    """A row with no kickoff_utc and no written reason for it is not published; the keys travel with the document.

    2026-12-13 (parent 22:37): "الـ١٤ صف اللي ملهاش kickoff_utc: تشيلهم من المنشور". Their keys read `|NA|` in
    the date slot, so the app cannot place them on a day, and a card with no time is not a fixture anyone can
    follow. They are dropped here, named in the document, and nothing else about them is guessed.

    The row that says in words why it has no time is the exception, and it is the owner's own ruling: the branch
    above publishes it with its reason on it. Until 2026-12-15 this pass dropped those rows as well, so the
    exemption was written and then undone one pass later, and a fixture whose date was known and whose time was not
    disappeared and came back from one cycle to the next.
    """
    keep, dropped = [], []
    for rec in rows:
        if rec.get('kickoff_utc') or carries_a_written_no_time_reason(rec):
            keep.append(rec)
        else:
            dropped.append({'match_key': rec.get('match_key'), 'date': rec.get('date'),
                            'status': rec.get('status'),
                            'home': rec.get('home_ar') or rec.get('home'),
                            'away': rec.get('away_ar') or rec.get('away')})
    if dropped:
        rows[:] = keep
    print('rows with no kickoff_utc and no written reason not published: %d' % len(dropped))
    return dropped


def annotate_score_read(rows):
    """score_read_minutes and score_read_before_end on every row that carries a result.

    Measured from kickoff to the score's own read time. A row with no read time gets null in both fields and is not
    guessed at. On a finished row a read before SCORE_READ_FLOOR_MIN is the defect: the state moved to finished after
    the whistle, the score did not move with it. The flag is the fact on the row; the gate is what stops the next one.
    """
    counts = {'finished': 0, 'before_end': 0, 'no_read_time': 0}
    for rec in rows:
        rec['score_read_minutes'] = None
        rec['score_read_before_end'] = None
        if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
            continue
        finished = str(rec.get('status') or '').strip().lower() == 'finished'
        if finished:
            counts['finished'] += 1
        ko = kickoff_instant(rec)
        read = score_read_instant(rec)
        if ko is None or read is None:
            if finished:
                counts['no_read_time'] += 1
            continue
        minutes = int(round((read - ko).total_seconds() / 60.0))
        rec['score_read_minutes'] = minutes
        if finished:
            rec['score_read_before_end'] = minutes < SCORE_READ_FLOOR_MIN
            if rec['score_read_before_end']:
                counts['before_end'] += 1
    # A row seeded from the channels file did not get its result from a live tick, whatever the score's own label
    # says. Measured on the served centre at 2026-12-11T14:38Z: 29 rows carried state preseeded_from_channels and a
    # score stamped live-lane/365scores, read 1,253 minutes after kickoff - a published row claiming a source that
    # cannot have produced it. `source` describes the read that produced the value, never the read that should have.
    mislabelled = 0
    for rec in rows:
        if str(rec.get('state') or '') != 'preseeded_from_channels':
            continue
        score = rec.get('score')
        if not isinstance(score, dict):
            continue
        claimed = str(score.get('source') or '')
        if not claimed.startswith('live-lane/'):
            continue
        if rec.get('score_read_before_end') is True:
            continue
        score['source_was'] = claimed
        score['source'] = 'unverified'
        rec['score_source_claims_live_but_row_is_preseeded'] = claimed
        mislabelled += 1
    print('score source: %d preseeded rows claimed live-lane and were relabelled unverified' % mislabelled)
    # 2026-12-12 (parent): `state: preseeded_from_channels` is written once by the pre-seed and never removed, so a
    # row that has since been fed a status and a score still calls itself seeded. Measured on the centre at
    # 2026-12-12T16:55:05Z: 36 rows carried the marker, all 36 carried a `read_at_utc`, and 6 carried a score.
    # A marker written once and never cleared describes the past; it is an archive, and nothing tells the two apart
    # until a reader acts on it. `score_source.take_preseed_marker` owns that rule on the live lane; this is the
    # same rule on the centre, and it is called here rather than copied.
    _unseeded = 0
    _seeded_scores = []
    _new_unverified = []
    for rec in rows:
        if str(rec.get('state') or '') != 'preseeded_from_channels':
            continue
        _fed = (rec.get('score_home') is not None or rec.get('score_away') is not None
                or str(rec.get('status') or '') in ('live', 'finished', 'HT'))
        if not _fed:
            continue
        rec.pop('state', None)
        rec['state_cleared'] = 'the pre-seed marker goes once the row has been fed a status or a score'
        _unseeded += 1
        _score = rec.get('score') if isinstance(rec.get('score'), dict) else {}
        if rec.get('score_home') is not None and not _score.get('verified_url'):
            # The module's rule is that a score with no page behind it carries no score. Emptying six finished
            # matches from 2026-12-11 would tell the screen there was no result on a match that has one, and a
            # number nobody verified is a different claim from a number that is wrong. So the row is marked
            # unverified instead, and the six keys below are the whole of the exception: a scored row without a
            # `verified_url` that is not on this list is a new case and is printed loudly, because an exception
            # that grows is how a rule stops existing.
            rec['score_verified'] = False
            rec['unverified_reason'] = 'no_url_recorded'
            _seeded_scores.append(rec.get('match_key'))
            if rec.get('match_key') not in SCORE_UNVERIFIED_ALLOWED:
                _new_unverified.append(rec.get('match_key'))
    print('pre-seed marker: %d row(s) cleared of %d walked; %d scored row(s) marked unverified for no page behind '
          'the score%s' % (_unseeded, len(rows), len(_seeded_scores),
                           (' (' + ', '.join(_seeded_scores[:5]) + ')') if _seeded_scores else ''))
    if _new_unverified:
        print('NEW unverified score: %d row(s) carry a score and no page and are not in the recorded exception - '
              'a score from now on needs a verified_url: %s'
              % (len(_new_unverified), ', '.join(_new_unverified[:5])))
    print('score read: %d finished rows, %d read before the final whistle (floor %d min), %d finished rows with no '
          'read time' % (counts['finished'], counts['before_end'], SCORE_READ_FLOOR_MIN, counts['no_read_time']))
    counts['source_claims_live_but_preseeded'] = mislabelled
    return counts


def annotate_score_verification(rows):
    """score_verification on the rows a later read proved: the page, when it was read, and whether it agreed.

    2026-12-08: 22 finished rows carried a score whose source was 'none' or 'unstated'. Sixteen had
    a match page in the details file and were checked against it; the other six had none and were checked against
    365scores. All 22 agreed. The record is not a correction - no value moved - it is the page that lets the row say
    where the value can be checked, and a record that disagrees is written with agrees false and printed, never dropped.
    """
    records = score_corrections.load_verified(SCORE_CORRECTIONS)
    counts = {'agrees': 0, 'disagrees': 0, 'no_row': 0}
    for rec in rows:
        ver = records.get(rec.get('match_key'))
        if not ver:
            continue
        if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
            counts['no_row'] += 1
            continue
        agrees = (rec['score_home'], rec['score_away']) == (ver['home'], ver['away'])
        # 2026-12-12 (parent): the record says whether the page agreed and, until now, not what the page said. A
        # reader told "disagrees" with no second number has to go and find it, and the row that says `unverified`
        # reads as "nobody knows" when the truth is "the source says something else".
        rec['score_verification'] = {'source': ver.get('source'), 'source_url': ver['source_url'],
                                     'read_at_utc': ver['read_at_utc'], 'agrees': agrees,
                                     'home': ver.get('home'), 'away': ver.get('away')}
        counts['agrees' if agrees else 'disagrees'] += 1
        if not agrees:
            print('SCORE VERIFICATION DISAGREES %s: row says %d-%d, %s says %d-%d'
                  % (rec.get('match_key'), rec['score_home'], rec['score_away'], ver.get('source'),
                     ver['home'], ver['away']))
    print('score verification: %d agree, %d disagree, %d record(s) with no row'
          % (counts['agrees'], counts['disagrees'], counts['no_row']))
    return counts


# A field with no writer in this repo can only go stale, and a reader cannot tell it from a live one.
# `stats_gap` is the measured case: `rg stats_gap scripts/` returns no line, so nothing has written it since the
# build that was removed, and the three served rows that still carry it say "no stats row under either key at plan
# time" on rows that publish 17 stat rows. Owner's rule (2026-12-10): a field nobody writes is removed, not repaired.
# 2026-12-11 (parent): a field nothing in this repo writes is not a value withheld, it is a field that does not
# exist. `minute_stale` is empty on all 806 served rows and no script, test or workflow names it at all - measured
# 2026-12-11 with a grep over scripts/, tests/ and .github/: zero mentions. Rows are carried from build to build, so
# it would have sat in the file looking like a decision. 735 rows carried it.
DEAD_FIELDS = ('stats_gap', 'minute_stale')


def drop_fields_with_no_writer(rows):
    """Remove the published fields nothing in this repo writes. Returns the number of values removed."""
    dropped = 0
    for rec in rows:
        for f in DEAD_FIELDS:
            if f in rec:
                rec.pop(f, None)
                dropped += 1
    return dropped


# The whole of the "score with no page behind it" exception, as of 2026-12-12. Six finished matches from
# 2026-12-11 were fed a score by the pre-seed and carry `source: unverified` and no `verified_url`. They keep the
# number and say they are unverified; a scored row outside this list is a new case and is printed loudly.
SCORE_UNVERIFIED_ALLOWED = frozenset((
    '2026-12-11|20:00|ys:10268|ys:8302',
    '2026-12-11|19:45|ys:8600|ys:9891',
    '2026-12-11|19:30|ys:9790|ys:10189',
    '2026-12-11|19:45|ys:8583|ys:9941',
    '2026-12-11|17:30|ys:8577|ys:2530',
    '2026-12-11|20:00|ys:8559|ys:9841',
))


# 2026-12-12 (parent): the channels lane owns the channel state and publishes it as an export
# (`channel-state-export/1`). The centre copies it and never invents one. Measured on the centre at 16:55:05Z:
# 392 of 441 rows carried a `channel_state` with no read time behind it, and 382 disagreed with the lane - so
# `not_published_yet` sat on 369 rows that either had been read or had never been read, and a screen cannot tell
# "not announced yet" from "nobody looked" when the row itself does not know.
# 2026-12-13 (parent): `source_stale` written over a whole file is not a state, it is a blanket. The export's own age
# was the only thing consulted, so one late write could turn every fixture into "I am not sure about the channel".
# Staleness is a fact about a row's read, so it is measured on the row's own stamp. Six hours is the lane's own retry
# interval with margin: a row inside the window is re-read every four hours, so six means it was missed.
CHANNEL_ROW_STALE_HOURS = 6
# Owner 2026-12-13 (parent): the export above is not in the repo at all, so every row fell to `source_stale` and 442
# of 806 rows carried one word where the lane held four different answers - 354 `not_yet`, 55 `not_checked`,
# 32 `not_listed` and 1 `announced`. The lane's own file is in the repo and is rebuilt every cycle, so the state is
# read from there when the export is not the file we have. The lane's words are published as the lane writes them:
# a word the centre renames is a word the reader has to translate, and the owner asked for `not_yet` to stay `not_yet`.
CHANNEL_STATE_FALLBACK = os.path.join(ROOT, 'match_channels.json')
CHANNEL_STATE_WORDS = ('announced', 'not_announced_yet', 'foreign_only', 'no_source_page', 'not_read', 'source_stale',
                       'source_has_no_broadcaster')
# Owner 2026-12-13 (parent): the lane's words become the centre's words, one for one, and the two vocabularies stop
# being two. `not_listed` is `source_has_no_broadcaster` - the source was read and named no broadcaster - and it is
# never `no_source_page`: that word already means "we hold channel values with no page behind them", and collapsing
# the two brings back the defect that was just fixed.
CHANNEL_STATE_FROM_LANE = {
    'announced': 'announced',
    'not_yet': 'not_announced_yet',
    'not_checked': 'not_read',
    'not_listed': 'source_has_no_broadcaster',
}


CHANNEL_READ_WINDOW_BACK_HOURS = 24
CHANNEL_READ_WINDOW_AHEAD_HOURS = 48


# Owner 2026-12-15 (parent 16:07): the 5325 repair writes `announced` from `channel_ar`, which the settle below
# then overrides. Kept for now, and counted, so a run can say whether it still does anything: a count of zero
# over a cycle means it is dead and can go in the next patch.
CHANNEL_AR_PROMOTIONS = []


def settle_channel_state_from_the_primary(rows):
    """`channel_state` is a function of `channel_primary`, and the lane file keeps the timing, not the value.

    Owner 2026-12-15 (parent 16:06): the state was read off the lane's word at 4143 and `channel_primary` off the
    row's own broadcasts at 2632 - two sources for one fact, with nothing comparing them. A row the lane called
    `announced` and whose broadcasts named nothing published `announced` with an empty `channel_primary`, and the
    card reads both: it says a channel was announced and prints no name. The value now comes from the row, and the
    lane's read time (`channel_state_read_at`) still says how old that knowledge is.
    """
    changed = 0
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        primary = str(rec.get('channel_primary') or '').strip()
        state = str(rec.get('channel_state') or '').strip()
        if primary:
            if state != 'announced':
                rec['channel_state'] = 'announced'
                rec['channel_state_from'] = 'channel_primary'
                changed += 1
            # Parent 2026-12-16 14:53 (Cairo): the state was settled from channel_primary and the name the card
            # reads was not. Measured on origin/main:match_center.json at 12:46:11Z, 872 rows - 12 carried
            # channel_state 'announced' with a real channel_primary and an empty channel_ar, so the card said "no
            # channel" while the row knew the channel. One of them was 2026-12-16|14:30|ys:177356|ys:1523706.
            # channel_state itself is not among the card's keys, so the state was never what reached the screen.
            if not str(rec.get('channel_ar') or '').strip():
                rec['channel_ar'] = primary
                rec['channel_ar_from'] = 'channel_primary'
                changed += 1
            continue
        if state == 'announced':
            # a name is what `announced` means, and this row has none. The lane's own word for the row is the
            # honest fallback: if it also said `announced`, no source names a channel, which is `not_listed`.
            lane = str(rec.get('channel_state_lane_word') or '').strip()
            rec['channel_state'] = lane if lane and lane != 'announced' else 'not_listed'
            rec['channel_state_from'] = 'channel_primary'
            changed += 1
    return changed


def _in_channel_read_window(rec, now, doc=None):
    """Whether this fixture's kickoff is inside the window the channels lane reads.

    The export states its own bounds when it carries them (`window_from_utc` / `window_to_utc`); otherwise the
    lane's 48-hour window is used. A fixture outside it was never due a read, which is a different fact from a
    fixture inside it that nobody read.
    """
    lo = (doc or {}).get('window_from_utc')
    hi = (doc or {}).get('window_to_utc')
    kick = str((rec or {}).get('kickoff_utc') or '')
    if len(kick) < 19:
        return False
    if lo and hi and len(str(lo)) >= 19 and len(str(hi)) >= 19:
        return str(lo)[:19] <= kick[:19] <= str(hi)[:19]
    try:
        when = dt.datetime.strptime(kick[:19], '%Y-%m-%dT%H:%M:%S')
        at = dt.datetime.strptime(str(now)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return False
    return (at - dt.timedelta(hours=CHANNEL_READ_WINDOW_BACK_HOURS)
            <= when
            <= at + dt.timedelta(hours=CHANNEL_READ_WINDOW_AHEAD_HOURS))


def load_channel_states_from_the_lane(now=None):
    """match_key and every alias -> (state, read stamp, the lane row) from match_channels.json.

    The centre reads a state the lane wrote and never invents one. This is the fallback for the export that is not in
    the repo: the lane's own published file carries `channel_state` per row, and the moment the lane checked it
    (`state_as_of` on the row, else the file's own `checked_at`), so a state copied from here has a read behind it.
    """
    try:
        with open(CHANNEL_STATE_FALLBACK, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}, None
    if not isinstance(doc, dict):
        return {}, None
    at = (doc.get('checked_at') or doc.get('last_read_at') or doc.get('updated')
          or doc.get('updated_at') or doc.get('generated_at'))
    out = {}
    for r in (doc.get('matches') or []):
        if not isinstance(r, dict):
            continue
        raw = str(r.get('channel_state') or '').strip()
        word = CHANNEL_STATE_FROM_LANE.get(raw)
        if not word:
            continue
        stamp = r.get('state_as_of') or at
        for k in [r.get('match_key')] + list(r.get('aliases') or []) + list(r.get('legacy_keys') or []):
            if k:
                out.setdefault(str(k), (word, stamp, r))
    return out, at


def apply_channel_state_export(rows, now=None):
    """Copy `channel_state` and its read stamp from the lane's own published file. One path, no fallback.

    Owner 2026-12-13 (parent 04:10Z): the export branch went. It read `data/channel_state_export.json`, a file nobody
    committed - nine hours old, three commits in its whole life - and it ran *instead of* the path that works. A
    branch that reads a file nobody writes is a trap for the next reader, and the answer is not to commit it more
    often: it is to delete it. `match_channels.json` is the lane's own published file and it carries the state and the
    moment the lane checked it, so it is the only source this function reads.
    """
    now = now or now_utc()
    lane_states, lane_at = load_channel_states_from_the_lane(now)
    counts = {'from_lane_file': 0, 'not_read': 0, 'outside_window': 0, 'source_stale': 0, 'no_stamp': 0,
              'stale_but_known': 0}
    missing_stamp = []
    for rec in rows:
        got = None
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and str(k) in lane_states:
                got = lane_states[str(k)]
                break
        if not got:
            # the lane's file does not carry this fixture: the lane never placed it, and no other file can say.
            rec['channel_state'] = 'not_read' if _in_channel_read_window(rec, now, {}) else 'outside_window'
            rec['channel_state_read_at'] = None
            counts[rec['channel_state']] += 1
            rec['channel_state_source'] = 'match_channels'
            continue
        word, stamp, _lane = got
        rec['channel_state'] = word
        rec['channel_state_read_at'] = None if word == 'not_read' else stamp
        rec['channel_state_source'] = 'match_channels'
        rec['channel_state_lane_word'] = str(_lane.get('channel_state') or '')
        counts['from_lane_file'] += 1
        if word != 'not_read' and not str(stamp or '').strip():
            counts['no_stamp'] += 1
            missing_stamp.append(rec.get('match_key'))
        if rec['channel_state'] == 'source_has_no_broadcaster':
            elsewhere = str(_lane.get('channel') or '').strip()
            if elsewhere:
                rec['channel_state_known_elsewhere'] = elsewhere
                rec['channel_state_known_elsewhere_source'] = 'match_channels'
                counts['channel_not_listed_but_known_elsewhere'] = (
                    counts.get('channel_not_listed_but_known_elsewhere', 0) + 1)
        row_age = _hours_since(now, stamp) if stamp else None
        # 2026-12-13 (parent 04:10Z): the window test went with the export. It was there to keep a fixture the lane
        # never read from being called `not_read` - but a row the lane's file carries HAS been read, and asking the
        # window about it turned 693 read fixtures into `outside_window` on the first honest run. The window now
        # decides only for rows the lane file does not carry, in the branch above.
        if word != 'not_read' and (row_age is None or row_age > CHANNEL_ROW_STALE_HOURS):
            # 2026-12-13 (parent): `source_stale` is not a description of a channel, it is a description of the age
            # of a read - and a reader treats it as silence, so a channel we know and publish left the card because
            # time passed. Measured on the built file: 358 of the 360 rows carrying a `channel_ar` were published
            # `source_stale`, and every one of them names a channel. The state describes what we know; the age
            # describes the age and stays in `channel_state_read_at` (and now `channel_state_age_hours`).
            # `source_stale` is kept for the row we cannot describe: the one with no channel.
            if (rec.get('channel_ar') or '').strip():
                rec['channel_state_age_hours'] = (round(row_age, 1) if row_age is not None else None)
                counts['stale_but_known'] += 1
            else:
                rec['channel_state'] = 'source_stale'
                counts['source_stale'] += 1
    dist = {}
    for rec in rows:
        w = str(rec.get('channel_state') or 'none')
        dist[w] = dist.get(w, 0) + 1
    counts['distribution'] = dist
    counts['lane_checked_at'] = lane_at
    print('channel_state from match_channels.json (checked %s): %d row(s) of %d walked, not_read %d, '
          'outside_window %d, source_stale %d, stale read but the channel is known %d'
          % (lane_at or 'at no stated time', counts['from_lane_file'], len(rows), counts['not_read'],
             counts['outside_window'], counts['source_stale'], counts['stale_but_known']))
    # 2026-12-13 (parent): a counter names the file and the full field path, so no reader has to guess which field a
    # number belongs to. Three "contradictions" tonight were two similarly named fields counted by two readers.
    import field_path  # noqa: PLC0415 - one rule for naming a counted field
    print('%s: ' % field_path.path('match_center.json', 'matches[].channel_state')
          + ', '.join('%s %d' % (k, v) for k, v in sorted(dist.items())))
    print('channel_state guard: %d row(s) carry a state with no read stamp%s'
          % (counts['no_stamp'], (' (' + ', '.join(missing_stamp[:5]) + ')') if missing_stamp else ''))
    return counts, missing_stamp


def annotate_score_state(rows, now=None):
    """`score_state` on every row, in the worker's own vocabulary: null when the score is readable.

    Owner 2026-12-18 (parent 21:19 EET). The app reads `score_state` (build 701, commit 59e67095) to say "النتيجة مش
    مقروءة" instead of showing the kickoff time where the result belongs - and the centre published no such key at
    all, so that screen code was dead on the home screen while the worker was already writing it on `live_ticks`
    (`disputed` 4, `pin_unverified` 1).

    The rule is the worker's, word for word, because two vocabularies for one fact in two files is how a contradiction
    is born:
      * null - the score is readable. The worker has no positive word for this and neither does this: a field that
        says "fine" on 468 rows is a field every reader has to know the spelling of before it can answer anything.
      * `score_unreadable` - no score, and the fixture kicked off more than 130 minutes ago. No upper bound: a row
        that says nothing reads on the screen as the kickoff time in the result slot, which is a lie about a match
        that has finished.
    A row that has not kicked off is NOT unreadable: 441 of the 911 rows are `not_started`, they have no score because
    the match has not begun, and calling that "unreadable" would be a lie on 441 rows.

    `score_source_state` is a different question (is there a page behind the number) and is left exactly as it is.
    """
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    counts = {'readable': 0, 'score_unreadable': 0}
    for rec in rows:
        home, away = rec.get('score_home'), rec.get('score_away')
        if isinstance(home, int) and isinstance(away, int):
            rec['score_state'] = None
            counts['readable'] += 1
            continue
        ko = rec.get('kickoff_utc')
        started = None
        if ko:
            try:
                started = dt.datetime.fromisoformat(str(ko).replace('Z', '+00:00'))
            except ValueError:
                started = None
        age_min = None if started is None else (now - started).total_seconds() / 60.0
        # Owner 2026-12-18 (parent 21:22 EET, withdrawn 21:22:50): a seven-day ceiling was the wrong call and it is
        # not here. A `null` row is not a quiet row - the screen shows the kickoff time where the result belongs - so
        # the ceiling did not silence an old fixture, it made the screen lie about one that has finished. "النتيجة مش
        # مقروءة" on a fixture from 2026-12-10 is true, and true beats tidy. No upper bound: past 130 minutes with no
        # score, the row says so however old it is.
        if age_min is not None and age_min > 130:
            rec['score_state'] = 'score_unreadable'
            counts['score_unreadable'] += 1
        else:
            rec['score_state'] = None
            counts['readable'] += 1
    print('score_state: readable(null)=%d score_unreadable=%d' % (counts['readable'], counts['score_unreadable']))
    return counts


def annotate_score_source_state(rows):
    """score_source_state on every row: sourced | unverified | none.

    sourced - the row names a source and carries the page it was read from, so the value can be checked.
    unverified - there is a value and no page behind it: six finished rows on 2026-12-08 could not be checked against
    any source at all, and 'none' would have read as "this match has no score" instead of "nobody can prove this one".
    none - the row carries no score, and the field says nothing: the value is null. A row used to spell it 'none',
    which is a word where a missing value belongs - a reader asking "does this row have a score" has to know the word
    to answer, and the field then carries a claim that looks like data.
    The live lane's own word for its source is left alone: it also appears in match_details.json, so renaming it there
    would change two files in one commit for a distinction that belongs on the centre's row.
    """
    counts = {'sourced': 0, 'contradicted': 0, 'unverified': 0, 'none': 0}
    for rec in rows:
        sc = rec.get('score') if isinstance(rec.get('score'), dict) else {}
        ver = rec.get('score_verification') or {}
        if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
            rec['score_source_state'] = None
        elif ver.get('agrees') is False:
            # 2026-12-12 (parent): a page was read and it says a different score. `unverified` means nobody can say;
            # this row is the other thing - somebody said, and said otherwise - and the number they said travels with
            # it so a reader can act on the contradiction without leaving the row.
            rec['score_source_state'] = 'contradicted'
            rec['score_contradicted_by'] = {'home': ver.get('home'), 'away': ver.get('away'),
                                            'source': ver.get('source'), 'source_url': ver.get('source_url'),
                                            'read_at_utc': ver.get('read_at_utc')}
        elif sc.get('verified_url') or rec.get('source_url') or rec.get('score_read_url') or ver.get('agrees'):
            rec['score_source_state'] = 'sourced'
        else:
            rec['score_source_state'] = 'unverified'
        counts[rec['score_source_state'] or 'none'] += 1
    print('score_source_state: sourced=%d contradicted=%d unverified=%d none=%d'
          % (counts['sourced'], counts['contradicted'], counts['unverified'], counts['none']))
    return counts


GOALS_STATES = ('recorded', 'not_recorded', 'zero_zero', 'missing', 'incomplete')
# Owner 2026-12-15 12:12 Cairo (parent): a goal that did not count is not a goal, and an event that is not a goal at
# all (a missed penalty) must not be counted against the score. Measured on the published files: the scorer lists
# carry `goal`, `penalty_goal`, `own_goal` and `penalty_missed` - three entries of the last kind - and a count that
# includes a non-goal makes a list look longer than the score and gets the whole list withheld.
SCORING_GOAL_TYPES = ('goal', 'penalty_goal', 'own_goal')


def load_filgoal_page_keys():
    """The fixtures that have a FilGoal match page, or None when the index is not in the tree."""
    path = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            matches = (json.load(f) or {}).get('matches') or {}
        # only a page that was actually attached counts: the index also carries a row for every fixture it tried
        # and failed to match, and treating that as a page would call a fixture readable when nothing was read
        return {k for k, v in matches.items()
                if (v or {}).get('filgoal_match_id') and not (v or {}).get('error')}
    except Exception as e:  # noqa: BLE001 - an unreadable index must not invent an absence
        print('goals_state: filgoal page index unreadable (%s) - no row is marked no_filgoal_page' % e)
        return None


MATCH_DETAILS_INDEX = os.path.join('match_details', 'index.json')


def scoring_entries(entries):
    """The entries that are goals. An entry whose `type` is a string this file does not count is not a goal.

    2026-12-15 (owner via parent 12:12 Cairo): the scorer lists carry `penalty_missed` beside `goal`, `penalty_goal`
    and `own_goal`, and a count that includes the missed one makes a list look longer than the score - which withheld
    the whole list. An entry with no `type` at all is counted: absence of a type is not evidence that it is not a goal.
    """
    out = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        kind = e.get('type')
        if isinstance(kind, str) and kind.strip() and kind.strip() not in SCORING_GOAL_TYPES:
            continue
        out.append(e)
    return out


def the_documents_goal_list(doc):
    """The document's `goals` as the centre's `{home: [], away: []}`, or None when it is not a whole list.

    `match_details/<key>.json` carries its goals as one list, each entry naming the side in `team`. The centre
    publishes them split by side, with `player` and `photo` where the document says `player_ar` and `player_photo`.
    An entry that names no side, or a list that is not a list, returns None: a shape this pass cannot read is a
    shape it does not guess at.
    """
    goals = (doc or {}).get('goals')
    if not isinstance(goals, list) or not goals:
        return None
    out = {'home': [], 'away': []}
    for e in goals:
        if not isinstance(e, dict):
            return None
        side = str(e.get('team') or '').strip().lower()
        if side not in ('home', 'away'):
            return None
        out[side].append({
            'player': e.get('player_ar'),
            'minute': e.get('minute'),
            'type': e.get('type'),
            'photo': e.get('player_photo'),
            'assist': e.get('assist_ar'),
            'state': 'single_source_match_details',
            'source_urls': list(e.get('source_urls') or []),
        })
    return out


def a_withheld_goal_list_gives_way_to_the_documents(rows, index_doc=None, root=None):
    """A list withheld for exceeding its own score gives way to the document's list when the document agrees.

    Owner 2026-12-15 11:34 Cairo (parent): 50 finished rows published a score and an empty list. The row was not
    silent - 43 of them carried `goals_withheld.reason = goals_exceed_the_score`, the centre's list holding one
    goal more than the score on 38 of them and two more on 5 - and the guard that withholds such a list is right.
    What was missing was the second witness: the fixture's own `match_details` document states the same score and a
    list that adds up to it, on all 50.

    The rule is the one the parent set, and it needs all three facts before it moves anything:

      - the row withheld a list for exceeding its score;
      - the document's score is the row's score, both sides;
      - the document's list adds up to that score.

    When all three hold the document's list is published, the withheld totals stay on the row with the reason they
    were withheld (`scorers_source`), and `goals_state` is recomputed by the pass that owns it. A document whose
    score disagrees is not used at all: a disagreement about the score is a question nobody here settles.
    """
    if index_doc is None:
        try:
            index_doc = load(MATCH_DETAILS_INDEX) or {}
        except Exception:  # noqa: BLE001 - no index is not an error, it fills nothing
            index_doc = {}
    index = (index_doc or {}).get('matches') or {}
    base = root or ROOT
    out = {'taken': 0, 'score_disagrees': 0, 'list_short': 0, 'no_document': 0}
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        withheld = rec.get('goals_withheld') or {}
        if withheld.get('reason') != 'goals_exceed_the_score':
            continue
        if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
            continue
        entry = index.get(rec.get('match_key')) or {}
        path = entry.get('file')
        doc = None
        if path:
            full = path if os.path.isabs(path) else os.path.join(base, path)
            try:
                with open(full, encoding='utf-8') as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                doc = None
        if not isinstance(doc, dict):
            out['no_document'] += 1
            continue
        dscore = doc.get('score') if isinstance(doc.get('score'), dict) else {}
        if not (isinstance(dscore.get('home'), int) and isinstance(dscore.get('away'), int)):
            out['no_document'] += 1
            continue
        if (dscore.get('home'), dscore.get('away')) != (rec.get('score_home'), rec.get('score_away')):
            out['score_disagrees'] += 1
            continue
        listed = the_documents_goal_list(doc)
        if listed is None:
            out['list_short'] += 1
            continue
        total = len(listed['home']) + len(listed['away'])
        want = int(rec.get('score_home') or 0) + int(rec.get('score_away') or 0)
        if total != want:
            out['list_short'] += 1
            continue
        absent = dict(rec.get('absent') or {})
        for key in [k for k in absent if str(k).startswith('goals')]:
            absent.pop(key, None)
        rec['absent'] = absent
        rec['scorers'] = listed
        rec['scorers_source'] = {
            'source': 'match_details',
            'document': path,
            'reason': 'the list this row withheld held %s goals against a score of %s; the document states the '
                      'same score and a list that adds up to it' % (withheld.get('list_total'), want),
            'withheld_list_total': withheld.get('list_total'),
            'withheld_reason': withheld.get('reason'),
            # the entries that were withheld travel with the reason: the extra goal has to be nameable, and it was
            # never published anywhere before this.
            'withheld_entries': withheld.get('entries'),
        }
        rec.pop('goals_withheld', None)
        out['taken'] += 1
    return out


def annotate_goals_state(rows, page_keys=None):
    """goals_state on every finished row that carries a result: the difference between "no goals" and "not known".

    A published score with an empty goal list said nothing at all, and a reader could not tell a 0-0 from a list
    nobody read: 36 finished rows on 2026-12-08 carried a score, no goals and no reason. Four values, never absent -
    recorded (the list is there), not_recorded (the row carries a reason the goals are not all there), zero_zero (a
    0-0 needs no list), missing (no list and no reason, which is the debt this field exists to name).
    """
    counts = {v: 0 for v in GOALS_STATES}
    for rec in rows:
        rec.pop('goals_state', None)
        _status = str(rec.get('status') or '').strip().lower()
        _scored = isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)
        # Owner 2026-12-19 (parent 20:03 EET): 8 live rows carried a score and no goals_state at all - the field was
        # written for finished rows only, so a match in play with a 1-1 and a one-goal list said nothing, and a
        # reader could not tell it from a row nobody had counted. A live row with a score gets the same four values.
        if _status != 'finished' and not (_status == 'live' and _scored):
            continue
        if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
            # 2026-12-19 (parent 12:43 EET): two finished rows carried no goals_state at all - no list, no reason,
            # no state - which is the debt this field exists to name. A finished row with no score cannot be
            # counted, but it can still say why: silence here is what the todo calls `missing`.
            absent = dict(rec.get('absent') or {})
            absent['goals'] = ('no_result: the row is finished and carries no score from any source read, so its '
                               'goal list cannot be counted (checked %s)' % now_utc())
            rec['absent'] = absent
            rec['goals_state'] = 'not_recorded'
            rec['goals_withheld'] = {'reason': absent['goals'], 'score_total': 0, 'list_total': 0}
            counts['not_recorded'] += 1
            continue
        sc = rec.get('scorers') if isinstance(rec.get('scorers'), dict) else {}
        # 2026-12-15 12:12 Cairo (parent): drop the entries that are not goals before anything is counted, so a
        # missed penalty (or a goal that did not count) cannot make a list look longer than its own score. What was
        # dropped is written on the row: a list that loses an entry silently is the same lie in the other direction.
        _not_goals = 0
        for _side in ('home', 'away'):
            _kept = [e for e in (sc.get(_side) or [])
                     if not isinstance(e, dict) or str(e.get('type') or 'goal') in SCORING_GOAL_TYPES]
            if len(_kept) != len(sc.get(_side) or []):
                _not_goals += len(sc.get(_side) or []) - len(_kept)
                sc[_side] = _kept
        if _not_goals:
            rec['goals_not_goals_removed'] = _not_goals
        has_list = bool(sc.get('home') or sc.get('away'))
        # A list shorter than the score is a list that lies: it prints four goals under a 6-0 and the screen has
        # no way to say the other two are missing. Measured 2026-12-12 on مالقا × برشلونة, score 0-6 with four
        # goals carried from the live tick. The score stays, the list is withheld with its own numbers, and what
        # was withheld is written on the row so nothing leaves the file unrecorded.
        _want = int(rec.get('score_home') or 0) + int(rec.get('score_away') or 0)
        # 2026-12-15 (owner via parent): a missed penalty in the list is not a goal, and counting it made the list
        # look longer than the score, which withheld the whole list. Only entries that are goals are counted.
        _got = len(scoring_entries(sc.get('home'))) + len(scoring_entries(sc.get('away')))
        # 2026-12-13 (parent 22:41): the same rule in both directions. The branch below handles a list SHORTER
        # than the score; a list LONGER than it was published as it stood. Measured on the served centre at 22:40
        # Cairo: 112 of the finished rows carried a list that did not add up to their score, and the short branch
        # only knew about the ones that were missing goals. A list that prints four goals under a 2-0 is the same
        # lie in the other direction, so it is withheld the same way and the numbers are written on the row.
        if has_list and _want and _got > _want:
            absent = dict(rec.get('absent') or {})
            absent.pop('goals', None)
            for _side in ('home', 'away'):
                _exp = int(rec.get('score_' + _side) or 0)
                _side_got = len(sc.get(_side) or [])
                if _side_got != _exp:
                    absent['goals.' + _side] = ('goals_exceed_the_score: the score says %d for this side and the '
                                                'list holds %d' % (_exp, _side_got))
            rec['absent'] = absent
            rec['goals_state'] = 'incomplete'
            # 2026-12-15 11:35 Cairo (parent): the withheld entries were dropped with no record of WHICH goal was
            # the extra one, so nobody could say whether the source counted one player twice or named two players.
            # Measured on 22 published builds: not one carried a list for these fixtures, so the duplicate lives in
            # the source and was never visible anywhere. The names and minutes are kept here, which is what makes
            # the next question answerable from the published file instead of from a guess.
            rec['goals_withheld'] = {'score_total': _want, 'list_total': _got,
                                     'reason': 'goals_exceed_the_score',
                                     'entries': {_s: [{'player': (e or {}).get('player'),
                                                       'minute': (e or {}).get('minute'),
                                                       'type': (e or {}).get('type')}
                                                      for e in (sc.get(_s) or []) if isinstance(e, dict)]
                                                 for _s in ('home', 'away')}}
            rec['scorers'] = {'home': [], 'away': []}
            sc = rec['scorers']
            has_list = False
        if has_list and _want and (len(sc.get('home') or []) + len(sc.get('away') or [])) < _want:
            # 2026-12-13 (parent 01:27): `absent` means the field is NOT THERE, and this list is there and short -
            # writing absent.goals made a reader understand there were no goals at all, which is the card the owner
            # complained about: a score with nobody who scored it. The state and its counts go where the rest of the
            # goal state lives: goals_state = incomplete plus goals_incomplete.{side} = {expected, found}.
            absent = dict(rec.get('absent') or {})
            absent.pop('goals', None)
            # 2026-12-15 (parent 16:44 Cairo, rule 2 of the goal-list decision): a list that is there and short is
            # published with what it has and a mark, instead of being withheld whole. Withholding it printed a score
            # with nobody who scored it, which is the card the owner complains about, and it did that to 130 finished
            # rows in the served centre. `goals_partial` says the list is not the whole story and `goals_missing`
            # says by how much, per side, so a reader can print the names it has and say the rest are missing.
            _kept = {'home': scoring_entries(sc.get('home')), 'away': scoring_entries(sc.get('away'))}
            _missing = {}
            for _side in ('home', 'away'):
                _exp = int(rec.get('score_' + _side) or 0)
                _got_side = len(_kept[_side])
                if _got_side < _exp:
                    _missing[_side] = _exp - _got_side
            rec['absent'] = absent
            rec['goals_partial'] = True
            rec['goals_missing'] = _missing
            rec['goals_withheld'] = {'score_total': _want, 'list_total': _got,
                                     'reason': 'goals_partial', 'missing': _missing}
            rec['scorers'] = _kept
            sc = rec['scorers']
            has_list = False
        # 2026-12-16 (parent, 20:11 Cairo): a list that is on the row and adds up to the score is not an absence.
        # The mark was written on a build where no source had the goals, and it outlived that reason: `الفتح ×
        # الخلود` published three named goals (35', 71', 89') under a 1-2 and still carried `not_recorded`, with
        # `goals_withheld.list_total: 0` beside a list of three. Measured on the served centre at 18:11Z: one of the
        # three fixtures that finished that day. The mark belongs to a row without a list; when the list arrives
        # whole, the mark and the withheld record go with the reason that wrote them.
        if has_list and _want and _got == _want:
            absent = dict(rec.get('absent') or {})
            for _k in [k for k in absent if str(k).startswith('goals')]:
                absent.pop(_k, None)
            rec['absent'] = absent
            rec.pop('goals_withheld', None)
            # Owner 2026-12-19 (parent 20:42 EET): 4 of the 55 rows carrying `goals_missing` had a list that already
            # added up. `goals_partial` and `goals_missing` were written by an earlier pass and never taken back, so
            # the state stayed `incomplete` on a row whose list reached its score - the same defect the comment above
            # records for `not_recorded` and `goals_withheld`. A mark belongs to a condition; when the condition ends
            # the mark goes with it.
            rec.pop('goals_partial', None)
            rec.pop('goals_missing', None)
        marked = any(str(k).startswith('goals') for k in (rec.get('absent') or {}))
        if marked:
            state = 'not_recorded'
        elif has_list:
            state = 'recorded'
        elif rec.get('score_home') == 0 and rec.get('score_away') == 0:
            state = 'zero_zero'
        elif page_keys is not None and rec.get('match_key') and rec['match_key'] not in page_keys:
            # no page exists for this fixture: absence with a name, written on the row with the date it was checked
            absent = dict(rec.get('absent') or {})
            absent['goals'] = ('no_filgoal_page: no FilGoal match page exists for this fixture, so its goals '
                               'cannot be read from it (checked %s)' % now_utc())
            rec['absent'] = absent
            state = 'not_recorded'
        else:
            state = 'missing'
        # a published list that is short is not `recorded`: the state says so, and `goals_partial` carries the mark
        if rec.get('goals_partial'):
            state = 'incomplete'
        rec['goals_state'] = state
        # 2026-12-15 12:12 Cairo (parent): absence without a reason is the complaint itself. Every finished row that
        # publishes no list says why in `goals_withheld.reason`, even when the reason is that no source stated one.
        if state in ('not_recorded', 'missing') and not (rec.get('goals_withheld') or {}).get('reason'):
            absent_keys = [k for k in (rec.get('absent') or {}) if str(k).startswith('goals')]
            rec['goals_withheld'] = {
                'reason': (str((rec.get('absent') or {}).get(absent_keys[0])) if absent_keys
                           else 'no_goal_list_stated_by_any_source_read'),
                'score_total': int(rec.get('score_home') or 0) + int(rec.get('score_away') or 0),
                'list_total': 0,
            }
        counts[state] += 1
    print('goals_state: %s' % ' '.join('%s=%d' % (v, counts[v]) for v in GOALS_STATES))
    return counts


def load_score_backfill():
    """Scores read off a source page for fixtures the live window left behind, from scripts/backfill_scores.py.

    Why (parent 2026-12-07): 100 of the 342 past fixtures on the centre had no score. A score arrives from the
    live lane, from a correction, or from the filgoal/ysscores read around kickoff, so a fixture added after its
    matchday never got one. That reader goes back to the page and writes what it read here, with the page URL and
    the read time; this builder is still the only writer of match_center.json. Keyed by the row's own key.
    """
    out = {}
    try:
        doc = load(SCORE_BACKFILL)
    except Exception:  # noqa: BLE001 - no backfill is not an error, it fills nothing
        return {}
    for k, r in (doc.get('rows') or {}).items():
        if not isinstance(r, dict):
            continue
        if not (isinstance(r.get('home'), int) and isinstance(r.get('away'), int)):
            continue
        if not r.get('source_url') or not r.get('read_at_utc'):
            continue        # a score with no page behind it is not evidence and is not applied
        out[k] = r
    return out


def apply_score_backfill(rec, sb):
    """Fill a score that no lane gave. Never overwrites one, never fills a void fixture, and keeps the proof.

    The row keeps the page URL and the read time the score came from, in the same fields a live-lane score uses
    (source_url / read_at_utc on the row, verified_url / verified_at on score), so a reader cannot tell a
    backfilled score from any other proved score - and can still find the page it came from.
    """
    if not sb:
        return 0
    old = rec.get('score') if isinstance(rec.get('score'), dict) else {}
    # Owner 2026-12-17 (parent 19:39 Cairo): a score the live lane wrote mid-match and no page proved is not a
    # result, and it was final for ever - `live-lane/unstated` 0-0 at 20:53Z stood on USA x Jamaica while the source
    # carried 4-0. That score may be replaced by a page read; a score a page proved is never touched here.
    _provisional = (isinstance(old.get('home'), int) and isinstance(old.get('away'), int)
                    and not old.get('verified_url')
                    and str(old.get('source') or '').startswith('live-lane/'))
    if isinstance(old.get('home'), int) and isinstance(old.get('away'), int) and not _provisional:
        return 0
    if isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int) and not _provisional:
        return 0
    if str(rec.get('status') or '').strip().lower() in ('postponed', 'cancelled', 'canceled', 'abandoned'):
        return 0
    if _provisional:
        rec['score_replaced'] = {
            'home': old.get('home'), 'away': old.get('away'), 'source': old.get('source'),
            'as_of': old.get('as_of'),
            'why': ('the live lane wrote this score while the match was being played and no page proved it; the page '
                    'read at %s says %s-%s' % (sb.get('read_at_utc'), sb.get('home'), sb.get('away')))}
    rec['score_home'] = sb['home']
    rec['score_away'] = sb['away']
    score = dict(old)
    score['home'] = sb['home']
    score['away'] = sb['away']
    # a score block must name its source. A backfill record that carries the
    # source under another key, or names none at all, used to publish a block with an empty source - a result
    # nobody can check. It is named here, and 'unstated' says out loud that the record did not name one.
    score['source'] = sb.get('source') or sb.get('source_url_source') or 'unstated'
    score['side_basis'] = sb.get('side_basis') or 'page_side_order'
    score['as_of'] = sb['read_at_utc']
    score['verified_url'] = sb.get('verified_url') or sb['source_url']
    score['verified_at'] = sb.get('verified_at') or sb['read_at_utc']
    if 'ticks_agree' not in score:
        score['ticks_agree'] = None
    rec['score'] = score
    rec['source_url'] = sb['source_url']
    rec['read_at_utc'] = sb['read_at_utc']
    # A score filled here did not read the goals. An empty scorers object says 'there were none' on a finished
    # row, which would put a 2-2 on the card with no goalscorer under it - so an empty one becomes unknown
    # (null), the value the file already uses for 'genuinely unknown'.
    sc = rec.get('scorers')
    if isinstance(sc, dict) and not (sc.get('home') or sc.get('away')):
        rec['scorers'] = None
    rec['state'] = sb.get('state') or rec.get('state')
    if sb.get('status') == 'finished' and str(rec.get('status') or '').strip().lower() not in ('finished', 'live'):
        rec['status'] = 'finished'
        rec['minute'] = None
    return 1


# Which lane gave a stadium or a referee name, and how strong that evidence is. both
# fields were written only into an empty one, so the page correcting its own referee never reached a row that
# already carried the old name. A name a page printed outranks a transliteration generated by rule from the Latin
# name, and a value with no record of where it came from sits between them: a generated transliteration never
# rewrites it, a page read may correct it.
# the commentator had the same defect as the club name in the scorers lane and as the
# stadium and referee here - it was written only into an empty field, so the first name a row was given was the name
# it kept, and a source that corrected it could never reach the card. A commentator is the one name on the card a
# viewer will call wrong out loud. The lane that read the name is recorded on the row, that lane is asked again on
# every build and may replace its own older value, and a lower lane never overwrites a higher one. The ranks are the
# venue ranks: a page read outranks a carried value, and the live lane's read of today's page outranks the channel
# lane's.
COMMENTATOR_RANK = {'name_correction': 5, 'live_lane_commentator': 4, 'match_channels': 3, 'ysscores_ref': 3,
                    'carried_forward': 1}
COMMENTATOR_RANK_UNKNOWN = 2


def commentator_rank(rec):
    prov = rec.get('commentator_provenance') or {}
    return COMMENTATOR_RANK.get(prov.get('source'), COMMENTATOR_RANK_UNKNOWN)


# the fields a source fills with text, scrubbed of placeholder words before the centre is published
TEXT_FIELDS = ('commentator_ar', 'channel_ar', 'referee_ar', 'stadium_ar', 'competition_ar',
               'round_ar', 'status_note')


def _commentator_prov(source, source_label, witness):
    """The provenance a name goes out with: the lane, and the page it was read from when the lane holds one.

    2026-12-10: 225 of 270 names on the card named a file and no page, and the page was in the
    caller's hand at both call sites - `match_channels.pairs[]` and `match_live.rows[]` both carry `source_url` and
    a read time. The function had no parameter for it, so every name was written with the page thrown away. A
    witness is only recorded when the caller has one: an invented page is worse than a named gap.
    """
    prov = {'source': source, 'source_label': source_label}
    if isinstance(witness, dict):
        for k in ('source_url', 'read_at_utc'):
            if witness.get(k):
                prov[k] = witness[k]
        for k in ('source_host', 'read_at_label', 'why'):
            if witness.get(k):
                prov[k] = witness[k]
    return prov


_HOST_RE = re.compile(r'\b((?:[a-z0-9][a-z0-9-]*\.)+(?:com|net|org|app|info|ssouq|co))\b', re.I)
_READ_LABEL_RE = re.compile(r'\bread\s+(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2})')


def goal_com_sourced(ch, name, prov=None):
    """True when the row's own name came from a goal.com label and no page was recorded for it.

    goal.com is closed for new reads (2026-12-10), so a name from it can be kept and cannot be re-checked
    there. The label is the only place that says so: `sources` on the pair, prose and all. The provenance has to
    name the channel lane: a row whose name the live lane read off a ysscores page is not a goal.com name just
    because a pair on the same row names the same man from there.
    """
    want = norm_channel(name or '')
    if not want:
        return False
    if isinstance(prov, dict) and prov.get('source') and prov.get('source') != 'match_channels':
        return False
    for p in (ch.get('pairs') or []):
        if norm_channel(p.get('commentator') or '') != want:
            continue
        page = p.get('source_url') or ''
        if page:
            # 2026-12-10: the page is recorded now, so "no page" can no longer be what makes a name
            # goal.com's. What makes it is the page being goal.com - a site this repo no longer reads - while the
            # name stays on the card. A page elsewhere that carries the same name is a readable witness.
            if re.search(r'(^|//|@)([a-z0-9-]+\.)*goal\.com', page, re.I):
                return True
            continue
        if any(re.search(r'goal\.com', str(x), re.I) for x in (p.get('sources') or [])):
            return True
    return False


def channel_commentator_witness(src):
    """The page a channel-lane commentator came from, as fields where the writer kept them as fields.

    2026-12-10: 15 of the names that had no page carried the site and even the moment inside the
    label's own words - «elgoal.net — جدول معلقي مباريات الأسبوع…», «goal.com/ar Dec 5 daily table (read
    2026-12-04 23:…)". Reading them out is not a guess: the writer stated them, only in prose. What is read out
    stays labelled as prose - a host is not a page URL, and a label's clock is not a `read_at_utc` until the
    writer records one - so nothing here invents a page that was never read.
    """
    if not isinstance(src, dict):
        return None
    out = {}
    if src.get('source_url'):
        out['source_url'] = src['source_url']
    # 2026-12-10: two moments are not one moment. `checked_at` is when the PAGE was read;
    # `commentator_read_at_utc` is when the NAME on it was read. A writer that knows the second says so and it wins.
    # Where only the page's moment exists it is still published - the read happened - and the provenance says which
    # of the two it is, so nobody counts a page's clock as the moment the name was learned.
    read_at = src.get('commentator_read_at_utc')
    if read_at and not is_a_time(read_at):
        # the same shape check as everywhere else: a sentence in a field named for a moment is a note, and the
        # provenance must not publish it as the moment the name was learned
        out['read_at_note'] = read_at
        read_at = ''
    if read_at:
        out['read_at_utc'] = read_at
        out['read_at_source'] = 'commentator_read_at_utc'
    else:
        read_at = src.get('checked_at') or src.get('read_time') or src.get('read_at_utc')
        if read_at and not is_a_time(read_at):
            out.setdefault('read_at_note', read_at)
            read_at = ''
        if read_at:
            out['read_at_utc'] = read_at
            out['read_at_source'] = 'page_checked_at'
    if not out:
        label = ' '.join(str(x) for x in (src.get('sources') or []) if x)
        m = _HOST_RE.search(label)
        if m:
            out['source_host'] = m.group(1).lower()
        t = _READ_LABEL_RE.search(label)
        if t:
            out['read_at_label'] = t.group(1)
        if out:
            out['why'] = 'label_names_a_host'
            if re.search(r'goal\.com', label, re.I):
                out['why'] = 'label_names_goal_com'
    return out or None


def set_commentator(rec, value, source, source_label, witness=None):
    """Write a commentator from the lane that read it, and keep the name it replaced.

    Returns 1 when the value moved, 0 when it did not.
    """
    # a word for having nothing is not a name: «غير مدرج» counted as a commentator in nine served rows
    value = not_a_placeholder(value)
    if not value:
        return 0
    cur = (rec.get('commentator_ar') or '').strip()
    if cur == value:
        if not rec.get('commentator_provenance'):
            rec['commentator_provenance'] = _commentator_prov(source, source_label, witness)
        return 0
    prov = rec.get('commentator_provenance') or {}
    same_lane = prov.get('source') == source
    if cur and not same_lane and COMMENTATOR_RANK.get(source, COMMENTATOR_RANK_UNKNOWN) <= commentator_rank(rec):
        return 0
    if cur:
        rec['commentator_ar_previous'] = cur
    rec['commentator_ar'] = value
    rec['commentator_provenance'] = _commentator_prov(source, source_label, witness)
    return 1


VENUE_RANK = {'name_correction': 5, 'live_lane': 4, 'match_channels': 3, 'ysscores_ref': 3, 'match_details': 3,
              'ysscores_page': 3, '365scores_game': 3,
              'venue_ref': 1}
VENUE_RANK_UNKNOWN = 2


def venue_rank(rec, field):
    prov = rec.get(field + '_provenance') or {}
    return VENUE_RANK.get(prov.get('source'), VENUE_RANK_UNKNOWN)


def _merge_witness(rec, field, source, witness):
    """Put the page and the read time behind a name on its provenance, when the lane that gave it has them.

    measured on the served centre (tip 5414d06) 263 rows carried a referee whose
    provenance named a file and stopped there - no page, no read time - while the files that gave them carried both.
    The name was reachable and the proof was not, so the proof is copied with the name. Only the lane that supplied
    the value may add to its provenance: a second lane's page does not prove a name it did not give.
    """
    if not isinstance(witness, dict):
        return 0
    w = {k: witness[k] for k in ('source_url', 'read_at_utc', 'referee_id_ys', 'name_source') if witness.get(k)}
    prov = rec.get(field + '_provenance')
    if not w or not isinstance(prov, dict) or prov.get('source') != source:
        return 0
    n = 0
    for k, v in w.items():
        if prov.get(k) != v:
            prov[k] = v
            n += 1
    return n


def set_latin_name(rec, field, value, source, source_label, witness=None):
    """Write the page's own Latin spelling of a name beside the Arabic one, and never overwrite it.

    The centre publishes a stadium's Arabic name and nothing else, so a row whose Arabic was built by rule had no
    honest value to draw: `stadium_ar` either carried a transliteration ("ملعب إيل ماهالا" for El Mahalla Stadium)
    or carried nothing. The Latin original was already read off the same page and thrown away. It is kept here under
    its own field, with its own provenance - the page and the read time when the lane has them - so a screen can
    print the name the page printed when there is no Arabic to print.
    """
    value = (value or '').strip()
    if not value or ARABIC_RE.search(value):
        # a Latin field holds Latin: an Arabic string in it is not a fallback, it is the same field twice
        return 0
    prov = {'source': source, 'source_label': source_label}
    if isinstance(witness, dict):
        for k in ('source_url', 'read_at_utc'):
            if witness.get(k):
                prov[k] = witness[k]
    cur = (rec.get(field) or '').strip()
    if cur:
        if cur == value and not rec.get(field + '_provenance'):
            rec[field + '_provenance'] = prov
        return 0
    rec[field] = value
    rec[field + '_provenance'] = prov
    return 1


def set_venue_name(rec, field, value, source, source_label, witness=None):
    """Write a stadium or referee name from the lane that owns it, and keep the value it replaced.

    2026-12-07: five referees on the served centre named a man the channel lane's page had already
    replaced, because the field only ever took a value when it was empty. Three rules: a name a page printed
    outranks a transliteration generated by rule; the lane that gave a value may replace its own older value; and
    a Latin string is never written into an Arabic field.

    `witness` is the page and the read time the name came off, when the lane has them: source_url, read_at_utc and
    the source's own id for the thing it named. A name without them is still written - the lane did read it - and
    `settle_referee` is where the file decides whether a name nobody can re-check belongs on the card.
    """
    value = not_a_placeholder(value)
    if not value or not ARABIC_RE.search(value):
        return 0
    cur = (rec.get(field) or '').strip()
    if cur == value:
        if not rec.get(field + '_provenance'):
            rec[field + '_provenance'] = {'source': source, 'source_label': source_label}
        _merge_witness(rec, field, source, witness)
        return 0
    prov = rec.get(field + '_provenance') or {}
    same_lane = prov.get('source') == source
    latin_now = bool(cur) and not ARABIC_RE.search(cur)
    if cur and not same_lane and not latin_now and VENUE_RANK.get(source, VENUE_RANK_UNKNOWN) <= venue_rank(rec, field):
        return 0
    if cur:
        rec[field + '_previous'] = cur
    rec[field] = value
    rec[field + '_provenance'] = {'source': source, 'source_label': source_label}
    _merge_witness(rec, field, source, witness)
    return 1


def load_referee_fill():
    """match_key -> the referee the referee lane read off the fixture's own page, or {} when the file is absent."""
    try:
        with open(REFEREE_FILL, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}


def load_referee_ar_table(path=None):
    """Folded Latin referee name -> the curated Arabic entry, or {} when the table is absent.

    2026-12-12 (parent): `referee_ar_filled.json` sat beside the curated table and disagreed with it. It was a flat
    map with no page and no read time behind any entry, while its own docstring said each entry "was read from a page
    today and carries that page". Measured on the served centre: 13 rows published a name from it, every one of them
    also marked `referee_ar_unwitnessed`, and 6 of the 11 spellings it held contradicted the curated table - including
    one where the curated table says a source stated the other spelling. One truth, so this reads the curated table
    and nothing else.

    The table's own key is the folded Latin name and `name_latin` holds the spelling as read, so the lookup folds.
    An entry whose two sources disagree (`state: conflict`) is skipped: a name no source agrees on is not published.
    """
    path = path or REFEREE_AR_TABLE
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for key, entry in (doc.get('entries') or {}).items():
        if not isinstance(entry, dict) or entry.get('state') == 'conflict':
            continue
        if (entry.get('name_ar_source') or '').strip() != 'source':
            # Owner rule 2026-12-12 (parent): a spelling built by transliteration is a guess written in Arabic, and a
            # guessed referee name on screen is worse than an empty cell because nobody can tell it is wrong. The
            # entry stays in the table as the record of what was refused; it is never published from here.
            continue
        name_ar = (entry.get('name_ar') or '').strip()
        if not name_ar or not ARABIC_RE.search(name_ar):
            continue
        out[str(key).strip().lower()] = {
            'name_ar': name_ar,
            'name_ar_source': entry.get('name_ar_source'),
            'source_url': entry.get('source_url'),
            'read_at_utc': entry.get('read_at_utc'),
            'reviewed_at': entry.get('reviewed_at'),
            'reviewed_by': entry.get('reviewed_by'),
            'name_latin': entry.get('name_latin'),
        }
    return out


def apply_curated_referee_ar(rec, table):
    """Fill an empty `referee_ar` from the curated table, with how the spelling was obtained on the row.

    It fills an empty field and never replaces a name that is already there. The provenance it writes is what the
    entry actually holds: a page and a read time for a spelling a source stated, and the reviewer and the review date
    for a spelling a person reviewed. It never writes a read time the entry does not carry, and `name_ar_source` says
    which of the two the row got, so a count of "names with a source" can be split instead of claimed.
    """
    if (rec.get('referee_ar') or '').strip():
        return 0
    latin = (rec.get('referee_latin') or '').strip()
    if not latin:
        return 0
    entry = table.get(latin.lower())
    if not entry:
        return 0
    if (entry.get('name_ar_source') or '').strip() != 'source':
        # Owner rule 2026-12-12 (parent): only a spelling a source stated is published. Checked here as well as in
        # load_referee_ar_table, because this function is the point where a name is put on a row.
        return 0
    rec['referee_ar'] = entry['name_ar']
    prov = {'source': 'data/referee_names_ar.json', 'source_label': 'data/referee_names_ar.json',
            'key': latin, 'name_ar_source': entry.get('name_ar_source')}
    for k in ('source_url', 'read_at_utc', 'reviewed_at', 'reviewed_by'):
        if entry.get(k):
            prov[k] = entry[k]
    rec['referee_ar_provenance'] = prov
    return 1


def apply_referee_fill(rec, rf):
    """A referee read off the fixture's own page, written with the page it came from and the page's referee id.

    2026-12-08: a referee named wrong is worse than a referee absent, because nobody can tell it is
    wrong. So three limits, and no fourth: it fills an empty referee_ar and never replaces a name that is already
    there, it never writes a Latin string into an Arabic field, and it writes the provenance only on a row it
    actually filled, so a row nobody could source keeps a null referee and no provenance claiming one.
    """
    if not rf:
        return 0
    value = (rf.get('referee_ar') or '').strip()
    if not value or not ARABIC_RE.search(value):
        return 0
    if (rec.get('referee_ar') or '').strip():
        return 0
    prov = rf.get('referee_provenance') or {}
    rec['referee_ar'] = value
    rec['referee_ar_provenance'] = {k: prov[k] for k in ('source', 'source_label', 'source_url', 'read_at_utc')
                                   if prov.get(k)}
    if prov.get('referee_id_ys'):
        rec['referee_ar_provenance']['referee_id_ys'] = prov['referee_id_ys']
    return 1


def load_commentator_absent():
    """match_key -> the recorded reason a fixture carries no commentator, or {} when the file is absent."""
    try:
        with open(COMMENTATOR_ABSENT, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}


def fill_commentator_from_pairs(rec):
    """The commentator the row's own channel pairs name, where the card field holds none.

    Measured on the served centre at tip 6003edec (806 rows): 6 rows said `commentator_state: announced` and
    published no name, and every one of them carried the name in `commentators[]` with the page and the read time
    beside it - «خليل البلوشي» on a page read 2026-12-11T15:36:19Z. The card field was written from the channel
    lane only, so a name the row already held never reached it: a state that says a commentator was announced
    beside a cell that shows nobody, which is the pair the owner called out on 2026-12-12.

    Only when the pairs name one man. Napoli x Milan carries two (عامر عبدالله and مشاري القرني) on three pairs, and
    which of them belongs to the channel the card prints is a judgement this fill does not make: a name for the
    wrong channel is worse than none, and the row keeps both pairs for the screen that draws per channel.
    """
    if (rec.get('commentator_ar') or '').strip():
        return 0
    names = {}
    for e in rec.get('commentators') or []:
        if not isinstance(e, dict):
            continue
        n = (e.get('commentator_ar') or '').strip()
        url = (e.get('source_url') or '').strip()
        when = (e.get('read_at') or e.get('read_at_utc') or '').strip()
        if not (n and url and is_a_time(when)):
            continue
        names.setdefault(person_norm(n), (n, url, when))
    if len(names) != 1:
        return 0
    n, url, when = list(names.values())[0]
    rec['commentator_ar'] = n
    rec['commentator_provenance'] = {'source': 'ysscores', 'source_url': url, 'read_at_utc': when}
    # 2026-12-13 (parent): a name written here lands after the state was decided, so the row carried a name beside
    # `not_listed`. The state travels with the name it describes.
    if str(rec.get('commentator_state') or '').strip().lower() not in ('announced', 'disputed'):
        rec['commentator_state'] = 'announced'
    for k in ('commentator_ar_absent', 'commentator_absent_reason', 'commentator_absent_provenance'):
        rec.pop(k, None)
    return 1


def settle_commentators_from_the_name(rows):
    """A row that carries a name carries it in `commentators[]` too, so the two fields cannot disagree about who is named.

    2026-12-13: two served rows carried `commentator_ar` and an empty `commentators[]` - the list every detail
    screen reads per channel. One name reached the card field from `match_channels.json`, the other from the elgoal
    weekly overlay, and neither writer fills the list, so the row said one thing in the field the card prints and
    nothing in the field the screen reads. `fill_commentator_from_pairs` already walks the other direction, from
    the list to the field; this is the same order applied backwards, and it only ever runs on an empty list, so it
    can never overwrite a per-channel pair a source printed.

    The entry is built from the row's own provenance and marked `derived_from_the_row`, because it is one name the
    row already asserts, not a channel breakdown anybody read.
    """
    written = 0
    for rec in rows:
        name = (rec.get('commentator_ar') or '').strip()
        if not name or rec.get('commentators'):
            continue
        prov = rec.get('commentator_provenance') or {}
        rec['commentators'] = [{
            'channel_ar': rec.get('channel_ar'),
            'commentator_ar': name,
            'source_url': prov.get('source_url'),
            'read_at': prov.get('read_at_utc'),
            'derived_from_the_row': True,
        }]
        written += 1
    if written:
        print('commentators: %d row(s) carried a name and an empty list - the name is now in the list, marked '
              'derived_from_the_row' % written)
    return written


COMMENTATOR_READ_FRESH_HOURS = 6
COMMENTATOR_SAYS_NOBODY = ('not_announced_yet', 'not_listed', 'not_published_yet')


def _as_utc_moment(value):
    """A clock reading as a datetime. `now_utc()` returns a string and callers pass it around, so both are read."""
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    try:
        return dt.datetime.strptime(str(value).strip(), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        return dt.datetime.now(dt.timezone.utc)


def settle_commentator_read_state(rows, now=None):
    """A row that says nobody named a commentator is closed only while its read is recent.

    2026-12-13 (parent): five rows said `not_announced_yet` on a read two days old. "The source has not announced"
    and "nobody has looked since" read the same on the card and are different work. The read age goes on the row as
    `commentator_read_state`: `fresh` inside six hours, `stale_read` past it, `never_read` with no read at all.
    `commentator_state` is not touched - it is the word the screens read.

    2026-12-13: the first version defaulted `now` to `now_utc()`, which returns a string, and the subtraction raised
    on the first build - the five tests all passed a datetime, so none of them walked the path the build walks.
    """
    now = _as_utc_moment(now) if now is not None else dt.datetime.now(dt.timezone.utc)
    fresh = stale = never = 0
    for rec in rows:
        if str(rec.get('commentator_state') or '') not in COMMENTATOR_SAYS_NOBODY:
            rec.pop('commentator_read_state', None)
            continue
        # 2026-12-14 10:45 Cairo (parent): the age is the newest read of this fixture, not the provenance clock.
        # Three rows carried `commentator_read_at_utc` 2026-12-14T04:48:10Z and a provenance read from
        # 2026-12-11T15:53Z, and this line took the provenance because it came first in the `or` - so a page read
        # four hours earlier was published as `stale_read` at 64.5 hours, and the lane's own queue sent it back to
        # be read again. The newest moment on the row is when it was last looked at, whichever field carries it.
        moments = []
        for value in ((rec.get('commentator_provenance') or {}).get('read_at_utc'),
                      rec.get('commentator_read_at_utc'),
                      (rec.get('name_checked_no_name') or {}).get('read_at_utc')):
            try:
                moments.append(dt.datetime.strptime(str(value or '').strip(), '%Y-%m-%dT%H:%M:%SZ')
                               .replace(tzinfo=dt.timezone.utc))
            except ValueError:
                continue
        age = None
        if moments:
            age = (now - max(moments)).total_seconds() / 3600.0
        if age is None:
            state = 'never_read'
            never += 1
        elif age <= COMMENTATOR_READ_FRESH_HOURS:
            state = 'fresh'
            fresh += 1
        else:
            state = 'stale_read'
            stale += 1
        rec['commentator_read_state'] = state
        if age is not None:
            rec['commentator_read_age_hours'] = round(age, 1)
    print('commentator reads: %d fresh | %d stale_read | %d never_read' % (fresh, stale, never))
    return {'fresh': fresh, 'stale_read': stale, 'never_read': never}


def settle_commentator_source(rows):
    """A field that says where a name came from, on a row that carries no name.

    2026-12-13 (parent): two rows carried `commentator_source: commentator_fill.json:announced` with no name in
    `commentator_ar` and none in `commentators[]`, beside a state that says nobody is listed - a source field
    saying "announced" next to a state saying "nobody". The name and the word about where it came from are written
    together and removed together, so a row with no name keeps no claim that one was announced. The value is kept
    under `commentator_source_was` for the build that removed it, and the state is not touched: it already says
    what the row holds.
    """
    dropped = 0
    for rec in rows:
        if not rec.get('commentator_source'):
            continue
        if (rec.get('commentator_ar') or '').strip():
            continue
        if any((c or {}).get('commentator_ar') for c in (rec.get('commentators') or []) if isinstance(c, dict)):
            continue
        rec['commentator_source_was'] = rec.pop('commentator_source')
        dropped += 1
    if dropped:
        print('commentator_source: %d row(s) said where a name came from and carried none - removed' % dropped)
    return dropped


def settle_commentator_state_from_the_name(rows):
    """The commentator state is a function of the name, not a second fact stored beside it.

    Owner 2026-12-13 (parent): two rows carried a name and a state that said there is none - هوفنهايم x بايرن ميونخ
    and فيردر بريمن x باير ليفركوزن - and the same pair had been failing the lane since before tonight. The two rows
    are not the defect: the defect is that a state can be stored at all, so any writer can leave it disagreeing with
    the name it describes. A value that is derived cannot disagree with what it is derived from.

    `disputed` is the one state this does not overwrite: it records that two sources named different men, and a name
    beside it is the evidence of the disagreement, not a contradiction. Everything else is read off the row:
    a name (in `commentator_ar` or in any `commentators[]` entry) is `announced`, no name is `none`, and the word
    that was there before is kept in `commentator_state_was` only when it disagreed.

    Returns (derived, disagreed).
    """
    derived = disagreed = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        named = bool(not_a_placeholder(rec.get('commentator_ar'))) or any(
            not_a_placeholder((c or {}).get('commentator_ar'))
            for c in (rec.get('commentators') or []) if isinstance(c, dict))
        was = str(rec.get('commentator_state') or '').strip().lower()
        if was == 'disputed':
            continue
        # Only the contradiction is derived: a row with a name says `announced`, whatever it said before. A row
        # with no name keeps the word it carries, because those words are not the same fact - `beyond_source_horizon`
        # is not `not_announced_yet`, and `not_listed` is not either. Flattening them into one word is the defect this
        # file spent the night undoing on `channel_state`; a state is derived from the name where the name decides it
        # and left alone where it does not.
        if named and was != 'announced':
            if was:
                rec['commentator_state_was'] = rec.get('commentator_state')
                disagreed += 1
            rec['commentator_state'] = 'announced'
            derived += 1
    print('commentator_state from the name: %d row(s) derived, %d disagreed with the name and were rewritten'
          % (derived, disagreed))
    return derived, disagreed


def apply_commentator_absent(rec, ca):
    """Why there is no commentator, written on the row as a decision instead of left as a blank.

    2026-12-08: an empty commentator is a decision that has to be readable, not a hole. The reason is
    written only where commentator_ar is empty - a reason beside a name is a contradiction, and the contradiction
    would be believed. 'no source read' and 'confirmed there is none' stay different words.
    """
    if not ca:
        return 0
    if (rec.get('commentator_ar') or '').strip():
        return 0
    reason = (ca.get('reason') or '').strip()
    if not reason or reason in NOT_A_ROW_REASON:
        return 0
    rec['commentator_absent_reason'] = reason
    prov = ca.get('provenance') or {}
    if prov:
        rec['commentator_absent_provenance'] = {k: prov[k] for k in ('source', 'source_url', 'read_at_utc')
                                                if prov.get(k)}
    return 1


def load_kickoff_review():
    """({'match_key': decision}, {'match_key': alternative}, reviewed_at) from the review file, or empty."""
    try:
        with open(KICKOFF_REVIEW, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}, {}, ''
    rows = {r['match_key']: r for r in (doc.get('rows') or []) if isinstance(r, dict) and r.get('match_key')}
    rec = {r['match_key']: r for r in (doc.get('recorded_only_not_applied') or [])
           if isinstance(r, dict) and r.get('match_key')}
    return rows, rec, str(doc.get('reviewed_at') or '')


def settle_kickoff_against_the_review(rows, review, recorded, reviewed_at):
    """The time two independent hosts state, where the review found the row publishing another.

    Owner 2026-12-13 (parent): three FA Cup third-round ties were published at 15:00Z from one read of one day
    listing while 365scores and btolat agree on 12:15Z, 17:15Z and 20:00Z for them. The pipeline holds neither of
    those two pages, so the review is the evidence, and it is applied by the build on every cycle - a patch to the
    published file is undone by the next one.

    What the row keeps: the time it published before, in `kickoff_replaced_from` with the two sources that
    outvoted it; the key it carried, in `legacy_keys`. What it does not do: touch a row the review did not name, or
    a row whose time already equals the corrected one, so a second build changes nothing.

    `recorded_only_not_applied` is the case the parent kept deliberately: one other source disagreeing is not two
    sources agreeing, and a fixture that has already been played is not made unknown to satisfy a rule. The
    alternative is written beside the published time as `kickoff_alternative`, with the source that states it.
    """
    changed = recorded_n = 0
    by_legacy = {}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        for k in rec.get('legacy_keys') or []:
            by_legacy.setdefault(k, rec)
    for key, decision in sorted((review or {}).items()):
        rec = next((r for r in rows or () if isinstance(r, dict) and r.get('match_key') == key), None) or by_legacy.get(key)
        if rec is None:
            continue
        want = str(decision.get('corrected_kickoff_utc') or '')
        published = str(decision.get('published_kickoff_utc') or '')
        have = str(rec.get('kickoff_utc') or '')
        if not want:
            continue
        if have == want:
            continue
        if published and have and have != published:
            # the row has moved since the review (another lane read it again): the decision was about the time the
            # review saw, and this row no longer publishes it
            rec['kickoff_review_not_applied'] = {'why': 'the row no longer publishes the time the review judged',
                                                 'reviewed': published, 'found': have, 'at': reviewed_at}
            continue
        rec['kickoff_replaced_from'] = {
            'value_utc': have or published,
            'why': 'two independent hosts state another time for this fixture',
            'at': reviewed_at,
            'sources': decision.get('independent_sources') or [],
            'reviewed_in': 'pipeline/kickoff_review.json',
        }
        rec['kickoff_utc'] = want
        rec['kickoff_source_count'] = len(decision.get('independent_sources') or [])
        rec['kickoff_source_agreement'] = 'two_independent_sources'
        rec['kickoff_source_kind'] = 'two_sources'
        rec['kickoff_source_time'] = want
        rec['kickoff_time_unknown'] = False
        rec['kickoff_state'] = 'recorded'
        rec.pop('kickoff_reason_ar', None)
        rekey(rec, want)
        changed += 1
    for key, alt in sorted((recorded or {}).items()):
        rec = next((r for r in rows or () if isinstance(r, dict) and r.get('match_key') == key), None) or by_legacy.get(key)
        if rec is None:
            continue
        if str(rec.get('kickoff_utc') or '') == str(alt.get('alternative_kickoff_utc') or ''):
            continue
        rec['kickoff_alternative'] = {
            'value_utc': alt.get('alternative_kickoff_utc'),
            'sources': alt.get('independent_sources') or [],
            'why': 'one other source states another time; one source against one is not a decision, so the '
                   'published time stands and the alternative is written beside it',
            'at': reviewed_at,
            'reviewed_in': 'pipeline/kickoff_review.json',
        }
        recorded_n += 1
    print('kickoff review: %d row(s) walked, %d took the time two sources state, %d kept their time with the '
          'alternative recorded beside it' % (len(rows or ()), changed, recorded_n))
    return changed, recorded_n


def load_commentator_review():
    """(match_key -> the review's decision, the review's own timestamp), or ({}, '') when the file is absent."""
    try:
        with open(COMMENTATOR_REVIEW, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}, ''
    by_key = {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}
    return by_key, str(doc.get('reviewed_at') or '')


def load_commentator_fill_reads(path=None):
    """{match_key: {read_at, name, page_url, sources}} - the newest read the fill itself stands on, per fixture.

    2026-12-13 (parent 23:21): a rejection in `commentator_review.json` is a decision with a date on its evidence,
    and it was applied forever - a name read again, later, on its own source could never win because the build
    compared nothing. This is the other side of that comparison: what the fill read, when, and off which page.
    """
    try:
        with open(path or COMMENTATOR_FILL, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for r in doc.get('rows') or []:
        key = str(r.get('match_key') or '').strip()
        if not key:
            continue
        reads = [str(r.get('read_at') or '')] + [str(x.get('read_at') or '') for x in (r.get('sources') or [])]
        reads = [x for x in reads if x]
        out[key] = {'read_at': max(reads) if reads else '',
                    'name': str(r.get('commentator_ar') or '').strip() or None,
                    'page_url': r.get('page_url'),
                    'state': r.get('state'),
                    'sources': [x.get('name') for x in (r.get('sources') or []) if x.get('name')]}
    return out


def settle_derived_fields_from_their_stamps(rows, channels=None):
    """The last pass before the derived guard: a derived value is recomputed from the stamp beside it.

    2026-12-14 (parent): the guard found four values that outlived their stamp - `said_by` on two rows where the
    channel lane's pair names a source and the row named none, and `channel_state` on two rows that say `announced`
    with no channel line on the row. Both are ordering, not bad data: the state and the credit are written before
    the channel line they describe, and a row inherited from the previous centre keeps the older value.

    Nothing here is invented. The channel line comes off the lane's own `pairs[].channel`, the credit off
    `pairs[].commentator_source`, and a row the lane cannot supply is counted and printed instead of being given a
    word this file made up.
    """
    by_key = {}
    for r in (channels or []):
        if isinstance(r, dict) and r.get('match_key'):
            by_key[str(r['match_key'])] = r
    counts = {'channel_line_restored': 0, 'credit_restored': 0}
    for rec in rows or []:
        lane = by_key.get(str(rec.get('match_key') or '')) or {}
        pairs = [p for p in (lane.get('pairs') or []) if isinstance(p, dict)]
        if not str(rec.get('channel_ar') or '').strip():
            for p in pairs:
                ch = str(p.get('channel') or '').strip()
                if ch:
                    rec['channel_ar'] = ch
                    rec['channel_ar_from'] = 'match_channels.pairs'
                    counts['channel_line_restored'] += 1
                    break
            else:
                # Owner 2026-12-15 (parent 16:07): the counter that stood here counted a contradiction instead
                # of preventing it - "announced" with no name on the row or in the lane. The guard before
                # save_feed now refuses that row, so a count of it would only reassure a reader about a state
                # that can no longer be published.
                pass
        if str(rec.get('channel_ar') or '').strip() and \
                str(rec.get('channel_state') or '').strip().lower() in derived_fields.NO_CHANNEL_STATES:
            # 2026-12-14: the line names a channel and the state still says none - the state is a function of the
            # line, so it is recomputed here rather than marked stale.
            rec['channel_state'] = 'announced'
            rec['channel_state_from'] = 'channel_ar'
            counts['state_recomputed'] = counts.get('state_recomputed', 0) + 1
            CHANNEL_AR_PROMOTIONS.append(rec.get('match_key'))
        prov = rec.get('commentator_provenance')
        if not isinstance(prov, dict):
            # the guard reads `said_by` off the row whether or not a provenance block exists, so a row with a pair
            # that names a source and no block at all was stuck with `said_by = None`. The block is written from the
            # lane's own pair, which is where the credit comes from.
            _only = pair_credit_for(rec, pairs)
            if _only:
                prov = {'said_by': _only, 'said_by_from': 'match_channels.pairs'}
                rec['commentator_provenance'] = prov
                counts['credit_restored'] += 1
        if isinstance(prov, dict):
            # 2026-12-14: the kind is a pure function of the url and the build already derives it after the join,
            # but a lane that replaces `source_url` later in the run leaves the kind behind - two rows said
            # `match_page` over a list page. Same function, run once more at the end, so the pair agrees.
            kind = commentator_source_kind(prov.get('source_url'))
            if prov.get('source_kind') != kind:
                if kind:
                    prov['source_kind'] = kind
                else:
                    prov.pop('source_kind', None)
                counts['kind_recomputed'] = counts.get('kind_recomputed', 0) + 1
            # Owner 2026-12-17 (parent 21:49 Cairo): the reconciliation only FILLED an empty credit, so a wrong one
            # already on the row survived every build - الهلال x أبها carried `said_by: commentators lane` with
            # `said_by_page_mismatch: true` while its own pair says `commentator_source: ysscores`, and nine centre
            # runs stopped on it. The credit is re-derived from the pair that matches BOTH the name on the row and
            # its channel (a fixture can carry two pairs, one of them for another commentator on the app), and a
            # mismatched credit is replaced with the old evidence kept on the row.
            src = pair_credit_for(rec, pairs)
            if src:
                now_said = str(prov.get('said_by') or '').strip()
                if not now_said:
                    prov['said_by'] = src
                    prov['said_by_from'] = 'match_channels.pairs'
                    counts['credit_restored'] += 1
                elif now_said.lower() != src.lower() and prov.get('said_by_page_mismatch'):
                    prov['said_by_superseded'] = {
                        'said_by': now_said,
                        'said_by_from': prov.get('said_by_from'),
                        'why': ('said_by_page_mismatch: the credited source is not the page host, and the pair that '
                                'matches this row name and channel credits ' + src),
                    }
                    prov['said_by'] = src
                    prov['said_by_from'] = 'match_channels.pairs'
                    prov.pop('said_by_page_mismatch', None)
                    counts['credit_replaced'] = counts.get('credit_replaced', 0) + 1
    if any(counts.values()):
        print('derived from their stamps: %d channel line(s) restored from the lane pair, %d credit(s) restored, '
              '%d credit(s) replaced from a mismatched pair, %d source kind(s) recomputed from the url, '
              '%d channel state(s) recomputed from the line'
              % (counts['channel_line_restored'], counts['credit_restored'], counts.get('credit_replaced', 0),
                 counts.get('kind_recomputed', 0), counts.get('state_recomputed', 0)))
    return counts


def settle_commentators_from_the_name(rows):
    """A row that publishes a name fills its `commentators` list from that name before the derived guard runs.

    2026-12-14 (parent): the build stopped on `commentators` at `2026-12-16|15:00|ys:101757|ys:797212`, where the
    name had appeared and the list the detail screen reads was still empty. The cause was ordering, not a bad value:
    the list is built early and `commentator_ar` is filled by a later lane, so the pair disagreed by the time the
    guard looked. The registry in `derived_fields` already carries this field and this rule; what was missing was
    running the rule's own consequence after every lane had written the name.

    This fills an empty list and nothing else: a row with an entry keeps it, and every field on the entry comes off
    the row's own provenance or is left out - a source this file does not hold is not a source it invents.
    """
    filled = 0
    for rec in rows or []:
        if rec.get('commentators'):
            continue
        name = str(rec.get('commentator_ar') or '').strip()
        if not name:
            continue
        prov = rec.get('commentator_provenance') or {}
        entry = {'commentator_ar': name}
        channel = str(rec.get('channel_ar') or '').strip()
        if channel:
            entry['channel_ar'] = channel
        for key, src in (('source_url', 'source_url'), ('read_at', 'read_at_utc')):
            v = str(prov.get(src) or '').strip()
            if v:
                entry[key] = v
        rec['commentators'] = [entry]
        rec['commentators_from'] = 'commentator_ar'
        filled += 1
    if filled:
        print('commentators: %d row(s) had the name and an empty list - the list is filled from the name before '
              'the derived guard reads it' % filled)
    return filled


def settle_commentator_against_its_own_page(rows, review, fill_reads=None):
    """A name the fixture's own page does not print does not publish, and the name it displaced stays readable.

    Owner 2026-12-13 (parent): 27 fixtures published a commentator that the page the row itself cites for it does
    not print - 11 of them read and printing no name at all, 16 on a source that publishes no page for the fixture.
    The reviewer's decisions are the input (`pipeline/commentator_review.json`) and the build applies them on every
    cycle, so a rebuild cannot put a name back that a read took off. A key the file does not list is not touched,
    and a row that already carries no name is left alone, so the second build changes nothing.

    The list is the review's, not a predicate over the row: eight rows carry the same page state and the same
    source as these 27 and their names were verified on their own pages, so a build that re-derived the list from
    the row would take a verified name off a card. A decision read from a file is a decision; a rule that guesses
    which rows the reviewer meant is not.

    The blank is written as a decision, not a hole: `commentator_state` says nobody is announced yet,
    `commentator_replaced` keeps the name that was there with the page and the read time behind the removal, and
    `commentator_page_state` keeps the state the review found - 16 of the 27 were never read, and writing
    `page_read_no_name` on them would put a read on a row that had none.
    """
    walked = len(rows or ())
    blanked = 0
    moved = 0
    restored = 0
    undated = 0
    refused = 0
    reinstated = 0
    held_back = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        # the review was written against the key the row carried when it was reviewed, and a row can be re-keyed
        # afterwards (a shared clock that turned out to be a page default takes the time out of the key). The
        # decision follows the fixture, not the string: a key that moved is still the fixture the review judged,
        # and its old key is on the row in `legacy_keys`.
        rv = review.get(rec.get('match_key')) or next(
            (review[k] for k in (rec.get('legacy_keys') or []) if k in review), None)
        if not rv:
            continue
        old = (rec.get('commentator_ar') or '').strip()
        prov = rec.get('commentator_provenance') if isinstance(rec.get('commentator_provenance'), dict) else {}
        name_page = str(prov.get('source_url') or rec.get('commentator_page_url') or '').strip()
        name_read = str(prov.get('read_at_utc') or rec.get('commentator_read_at_utc') or '').strip()
        # 2026-12-14 06:46 Cairo (parent): silence is not a result. Four names written at 18:45Z and 20:44Z were
        # gone by the 04:39Z build while their own pages still printed them at 04:45Z: the review behind the
        # removal stood on a filgoal page for a name read off ysscores (11 of its 27 decisions) or on no page at
        # all (16). A decision may take a name off only when its evidence is a read of the page that gave the
        # name, kept the commentator box, and is newer than that read. Everything else is an attempt, and the row
        # says so instead of going quiet.
        may, why = commentator_absence.may_remove_a_name(
            commentator_absence.read_from_a_review(rv), name_page=name_page or None,
            name_read_at=name_read or None)
        if not may:
            refused += 1
            note = {'reviewed_at': rv.get('reviewed_at'), 'reason': rv.get('reason'), 'why': why,
                    'evidence_url': rv.get('evidence_url'), 'evidence_read_at': rv.get('evidence_read_at'),
                    'read_in': 'pipeline/commentator_review.json'}
            if rec.get('commentator_review_refused') != note:
                rec['commentator_review_refused'] = note
            rep = rec.get('commentator_replaced')
            if (not old and isinstance(rep, dict) and str(rep.get('from') or '').strip()
                    and name_page and is_a_time(name_read)):
                # 2026-12-14 06:52 Cairo (parent): the newest read of the same page wins, not the rule that a
                # decision with no read is wrong. A row can hold both - its page printed the name at 20:44 and
                # printed nobody at 02:00 - and the later read is the later fact. Such a row is not put back here;
                # it is reported so a person settles it, because a page that changed its mind twice is not
                # something a rule decides.
                later = commentator_absence.newest_absence_on_the_same_page(rec, name_page, name_read)
                if later:
                    rec['commentator_restore_held'] = {
                        'from': rep['from'], 'why': 'a later read of the same page says the name is gone',
                        'name_read_at': name_read, 'page': name_page, 'later_read': later,
                        'for_a_person': True,
                    }
                    held_back += 1
                    continue
                # an earlier build already took the name off on this same evidence: put it back with the page
                # and the moment it stands on, so the row is a decision someone can check rather than a blank
                rec['commentator_ar'] = rep['from']
                rec['commentator_state'] = 'announced'
                rec['commentator_page_state'] = 'page_printed_the_name'
                rec['commentator_restored'] = {
                    'from': rep['from'], 'why': why, 'at': name_read, 'page': name_page,
                    'removed_at': rep.get('at'), 'removed_on': rep.get('evidence_url'),
                    'read_in': 'pipeline/commentator_review.json',
                }
                rec.pop('commentator_recheck', None)
                reinstated += 1
            continue
        if not old:
            continue
        # 2026-12-13 (parent 23:21): a decision with no date on its evidence is not applied at all - an undated
        # rejection is a permanent one by accident, and six names were held off the card by evidence read on
        # 2026-12-11 and 2026-12-12 while the fill had read the same fixtures again on 2026-12-13 at 18:45 and 20:44.
        evidence_at = str(rv.get('evidence_read_at') or '')
        if not evidence_at:
            undated += 1
            continue
        # The other side of the comparison: the newest read the fill stands on, for this fixture, on its own
        # source. When that read is NEWER than the evidence behind the rejection and states the same name off a
        # page, the rejection rested on an older read and the name goes back on the card with the reason written.
        newer = (fill_reads or {}).get(rec.get('match_key')) or {}
        if (newer.get('read_at') and newer['read_at'] > evidence_at and newer.get('name')
                and newer.get('name') == old and newer.get('page_url')):
            rec['commentator_recheck'] = {
                'restored': True,
                'read_at': newer['read_at'],
                'source': ', '.join(newer.get('sources') or []) or None,
                'page_url': newer.get('page_url'),
                'why': ('the rejection rested on a read at %s; this fixture was read again on its own source at %s '
                        'and the page states the name, so the newer read stands' % (evidence_at, newer['read_at'])),
            }
            restored += 1
            continue
        rec['commentator_replaced'] = {
            'from': old,
            'reason': (rv.get('reason') or 'unverified_on_own_source'),
            'at': rv.get('reviewed_at'),
            'evidence_url': rv.get('evidence_url'),
            'evidence_read_at': rv.get('evidence_read_at'),
            'evidence_note': rv.get('evidence_note'),
            # 2026-12-13 (parent 23:21): a rejection that stands says when it was last checked, so a rejection
            # with no recheck is not one that was never looked at again by accident.
            'rechecked_at': (fill_reads or {}).get(rec.get('match_key'), {}).get('read_at'),
        }
        rec['commentator_recheck'] = {
            'restored': False,
            'read_at': (fill_reads or {}).get(rec.get('match_key'), {}).get('read_at'),
            'why': 'the newest read of this fixture still does not confirm the name on its own source',
        }
        # 2026-12-13 (parent): "any step that edits a field edits the state that describes it in the same step".
        # The two numbers are printed together because they can only be equal when that holds: a name off the
        # card with its state left where it was is the impossible pair, and a counter that prints one number
        # cannot say whether the second step happened.
        was_state = str(rec.get('commentator_state') or '').strip()
        rec['commentator_ar'] = None
        rec['commentator_state'] = 'not_announced_yet'
        rec['commentators'] = []
        if was_state != 'not_announced_yet':
            moved += 1
        if rv.get('page_state'):
            rec['commentator_page_state'] = rv['page_state']
        blanked += 1
    print('commentator_review: %d row(s) walked, %d key(s) in the review, %d name(s) taken off the card and kept '
          'in commentator_replaced, %d of their states moved with them | %d restored by a newer read of the same '
          'source, %d decision(s) not applied because they carry no evidence date, %d decision(s) refused because '
          'the absence they stand on is not a read of the name\'s own page, %d name(s) put back by that refusal, '
          '%d held back because the same page was read again and said the name is gone'
          % (walked, len(review or {}), blanked, moved, restored, undated, refused, reinstated, held_back))
    return blanked


def settle_commentator_joined_by_middle_dot(rows, reviewed_at):
    """One field, two men, two channels: the card prints the man of the channel it prints.

    Owner 2026-12-13 (parent): 13 rows carried `commentator_ar` as two names joined by «·», because the fill joined
    a fixture's per-channel pairs into one cell, so the card named both men beside one channel. The field keeps the
    first name (the pair the channel lane wrote for the row's own `channel_ar`), the string that was there stays in
    `commentator_split_from`, and the other man's `commentators[]` entry is marked
    `display: only_with_this_channel` so the per-channel screen still draws him and the card does not.
    """
    walked = len(rows or ())
    split = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        cur = rec.get('commentator_ar') or ''
        if '·' not in cur:
            continue
        parts = [x.strip() for x in cur.split('·') if x.strip()]
        if len(parts) < 2:
            continue
        keep, rest = parts[0], parts[1:]
        rec['commentator_ar'] = keep
        rec['commentator_split_from'] = {
            'field': cur,
            'kept': keep,
            'moved': rest,
            'at': reviewed_at,
            'rule': ('a second name belongs to another channel; it is not shown while that channel is not the one '
                     'displayed'),
        }
        for nm in rest:
            for c in (rec.get('commentators') or []):
                if not isinstance(c, dict):
                    continue
                if ((c.get('commentator_ar') or '').strip() == nm and c.get('channel_ar')
                        and c.get('channel_ar') != rec.get('channel_ar')):
                    c['display'] = 'only_with_this_channel'
        split += 1
    print('commentator_split: %d row(s) walked, %d carried two names in one field' % (walked, split))
    return split


def load_commentator_spellings():
    """{from: (to, evidence)} from the review file - the one place a spelling correction is written.

    Owner 2026-12-13 (parent): "مصدر واحد للحقيقة" - `pipeline/commentator_review.json` is read by the centre
    builder and by the channels builder, and neither keeps a copy of the table in its own code. A spelling that
    lives in two files is two answers to one question, and the day one is corrected the other keeps publishing the
    old name. `محمد المبروكي`, `نوفل باشي` and `عبدالله الغامدي` are not in the file: the review found nothing to
    correct on them, and a name that is not in the table is never rewritten.
    """
    try:
        with open(COMMENTATOR_REVIEW, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for s in doc.get('spellings') or []:
        if not isinstance(s, dict):
            continue
        a = str(s.get('from') or '').strip()
        b = str(s.get('to') or '').strip()
        if a and b and a != b:
            out[a] = (b, str(s.get('evidence') or ''))
    return out


def settle_commentator_spelling(rows, reviewed_at, spellings=None):
    """A name is written the way the page that prints it writes it.

    Owner 2026-12-13 (parent): six rows carried a spelling the pages do not print. The correction changes the
    spelling only - it is the same man, so the row keeps `commentator_normalized` with what it said before and the
    page behind the correction, and no name leaves a card here.
    """
    walked = len(rows or ())
    spellings = load_commentator_spellings() if spellings is None else spellings
    renamed = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        cur = rec.get('commentator_ar') or ''
        key = cur.strip()
        if not key:
            continue
        to, why = spellings.get(key, (key, ''))
        if to == key:
            continue
        rec['commentator_normalized'] = {'from': cur, 'to': to, 'kind': 'normalized_typo',
                                         'at': reviewed_at, 'evidence': why}
        rec['commentator_ar'] = to
        for c in (rec.get('commentators') or []):
            if isinstance(c, dict) and (c.get('commentator_ar') or '').strip():
                c['commentator_ar'] = spellings.get(c['commentator_ar'].strip(),
                                                    (c['commentator_ar'],))[0]
        renamed += 1
    print('commentator_spelling: %d row(s) walked, %d renamed, %d spelling(s) in the review'
          % (walked, renamed, len(spellings)))
    return renamed


FILGOAL_PAGES = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')
SOURCE_PAGE_READS = os.path.join(ROOT, 'data', 'source_page_reads.json')

def load_filgoal_pages():
    """match_key -> what the filgoal match page itself says about a commentator: the name it printed, or nothing.

    A row that has no page for its name can say which of five things
    happened, and the difference between them is a different page and a different fact. `load_filgoal_commentators`
    only returns the pages that printed a name; this one returns every page that was read, so a page that printed
    nobody (`aux` with no commentator), a page that failed to read (`error`) and a page that printed a different
    name are three different answers instead of one empty field.
    """
    try:
        with open(FILGOAL_PAGES, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for mk, e in (doc.get('matches') or {}).items():
        if not isinstance(e, dict):
            continue
        out[mk] = {'name_ar': ((e.get('aux') or {}).get('commentator') or '').strip(),
                   'source_url': (e.get('source_url') or '').strip(),
                   'read_at_utc': (e.get('read_at_utc') or '').strip(),
                   'error': (e.get('error') or '').strip() if isinstance(e.get('error'), str) else bool(e.get('error')),
                   'read_from': 'data/filgoal_match_pages.json'}
    return out


_source_page_reads = {}


def load_source_page_reads():
    """host -> the finding that a source's own match page carries no commentator, with the pages it was read on.

    A page read in full and walked for a commentator field is a different kind of fact from a page nobody read:
    the store keeps the size of the evidence (how many nodes the walk covered, how many keys matched, and a
    positive control that proves the walk reached nested facts) and the fixture each page belongs to. A row
    borrows the finding only for a fixture whose page is listed in here.
    """
    if 'v' in _source_page_reads:
        return _source_page_reads['v']
    try:
        with open(SOURCE_PAGE_READS, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    out = {}
    for host, f in (doc.get('findings') or {}).items():
        if not isinstance(f, dict) or not (f.get('claim') or '').strip():
            continue
        pages = {}
        for p in (f.get('pages') or []):
            if isinstance(p, dict) and (p.get('match_key') or '').strip() and (p.get('read_at_utc') or '').strip():
                pages[p['match_key']] = p
        if pages:
            out[host.lower()] = {'claim': f['claim'].strip(),
                                 'evidence': (f.get('evidence') or '').strip(),
                                 'pages': pages}
    _source_page_reads['v'] = out
    return out


def _game_id_of(url):
    """The 365scores game id in a page URL, so a read is tied to the page it was taken from."""
    m = re.search(r'[?&]gameId=(\d+)', url or '', re.I)
    return m.group(1) if m else ''


def _page_is_a_result(entry):
    """A page entry that carries what the page printed or when it was read - not a failed attempt.

    An entry that says only `error` is not a result, it is the absence of one. The lookup below used to stop at
    the first key that had any entry at all, so an error filed under a row's own key ended the search before a
    page that was actually read under one of its legacy keys, and the row reported a page it could not attach
    while the confirmation sat in `commentator_provenance` on the same row.
    """
    return bool((entry.get('name_ar') or '').strip() or (entry.get('read_at_utc') or '').strip())


def _source_page_read_for(rec, page_reads=None):
    """The finding and the page read for this row's own match page, when a store holds one.

    A fixture whose page is not in the store gets nothing here: the finding was measured on named pages, and a
    row with no page read would be borrowing a claim measured on another fixture.
    """
    reads = page_reads if page_reads is not None else load_source_page_reads()
    f = (reads or {}).get(_host_of(rec.get('source_url') or ''))
    if not f or str(rec.get('status') or '') != 'finished':
        return None, None
    gid = _game_id_of(rec.get('source_url') or '')
    for mk in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
        p = f['pages'].get(mk)
        if not p:
            continue
        if gid and p.get('game_id') and gid != p['game_id']:
            continue
        return f, p
    return None, None


def load_filgoal_commentators():
    """match_key -> the commentator a filgoal match page printed, with the page and the moment it was read."""
    try:
        with open(FILGOAL_PAGES, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for mk, e in (doc.get('matches') or {}).items():
        if not isinstance(e, dict) or e.get('error'):
            continue
        name = ((e.get('aux') or {}).get('commentator') or '').strip()
        if not name or not e.get('read_at_utc'):
            continue
        out[mk] = {'name_ar': name, 'source': 'filgoal_match_page', 'source_label': 'data/filgoal_match_pages.json',
                   'source_url': e.get('source_url'), 'read_at_utc': e.get('read_at_utc')}
    # 2026-12-10 04:24: a filgoal page is filed under the key the lane had when it read it, and the
    # centre's key for that fixture has moved since. Measured on the served centre: 47 rows have a filgoal page
    # that prints their name, and the dispute rule could only see 11 of them because the other 36 sat under a
    # legacy key. The bridge is the row's own `legacy_keys`, so no key is guessed and no name is matched across
    # fixtures.
    for row in (load(CHANNELS).get('matches') or []):
        mk = row.get('match_key')
        if not mk or mk in out:
            continue
        for legacy in row.get('legacy_keys') or []:
            if legacy in out:
                out[mk] = dict(out[legacy], read_from_legacy_key=legacy)
                break
    return out


def apply_commentator_dispute(rec, fg):
    """Two sources, one match, two names: both are kept and neither is chosen.

    platforms for one match is not a conflict ... both kept": the row keeps the name it carries, and the second
    name goes beside it with the page it came from and the moment it was read. A spelling difference is not a
    conflict either - the card is the only writer of a spelling, so its form wins and the other is recorded as a
    variant, not buried. Nothing here ever overwrites `commentator_ar`: a build that picked one would be a
    decision nobody asked this lane to make, and a wrong pick is trusted less than a visible disagreement.
    """
    if not fg:
        return 0
    cur = (rec.get('commentator_ar') or '').strip()
    other = (fg.get('name_ar') or '').strip()
    if not cur or not other:
        return 0
    changed = 0
    if cur == other:
        for k in ('commentator_dispute', 'commentator_name_variant'):
            if k in rec:
                rec.pop(k, None)
                changed += 1
        if rec.get('commentator_state') == 'disputed':
            rec['commentator_state'] = rec.pop('commentator_state_before_dispute', None)
            changed += 1
        return changed
    if same_name(cur, other):
        variant = {'kept': cur, 'other': other, 'source': fg.get('source'),
                   'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc'),
                   'rule': 'one person, two spellings; the card is the only writer of a spelling'}
        if rec.get('commentator_name_variant') != variant:
            rec['commentator_name_variant'] = variant
            changed += 1
        if 'commentator_dispute' in rec:
            rec.pop('commentator_dispute', None)
            changed += 1
        return changed
    prov = rec.get('commentator_provenance') or {}
    dispute = {'status': 'both kept: two sources name two people',
               'rule': 'neither name is chosen and neither is dropped; a detail pane reads both with their pages',
               'values': [{'name_ar': cur, 'source': prov.get('source'), 'source_label': prov.get('source_label'),
                           'source_url': prov.get('source_url'), 'read_at_utc': prov.get('read_at_utc')},
                          {'name_ar': other, 'source': fg.get('source'), 'source_label': fg.get('source_label'),
                           'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')}]}
    if rec.get('commentator_dispute') != dispute:
        rec['commentator_dispute'] = dispute
        changed += 1
    # 2026-12-10 04:24: "the five that differ get `disputed`, not `confirmed`, and the card keeps
    # the name it carries". A dispute block nobody reads is the same as no dispute, so the row's own state says it.
    if rec.get('commentator_state') != 'disputed':
        if rec.get('commentator_state'):
            rec['commentator_state_before_dispute'] = rec['commentator_state']
        rec['commentator_state'] = 'disputed'
        changed += 1
    if 'commentator_name_variant' in rec:
        rec.pop('commentator_name_variant', None)
        changed += 1
    return changed


COMMENTATOR_SAID_BY_ABSENT = 'pair_carries_no_commentator_source'


def pair_credit_for(rec, pairs):
    """The credit of the pair that is THIS row's pair: same commentator name and same channel.

    Owner 2026-12-17 (parent 21:49 Cairo): the pair that matches the commentator name AND the channel, not the first
    source on the list - a fixture can carry a second pair (another commentator on the app), and taking whichever
    came first would credit a name to a lane that never said it. No match returns None and the row keeps what it has.
    """
    name = str((rec or {}).get('commentator_ar') or '').strip()
    line = str((rec or {}).get('channel_ar') or '').strip()
    # Measured 2026-12-17: at the moment this pass runs, a fixture with two commentators on two channels carries them
    # joined in one field ('خالد المديفر · فهد العتيبي'), so matching the whole string against one pair's name matched
    # nothing and the wrong credit survived. The names are compared one by one.
    names = [n.strip() for n in re.split(r'[·/,،]', name) if n.strip()]
    with_src = []
    for p in pairs or []:
        if not isinstance(p, dict):
            continue
        src = str(p.get('commentator_source') or '').strip()
        if not src:
            continue
        with_src.append((str(p.get('commentator') or '').strip(), str(p.get('channel') or '').strip(), src))
    if not names:
        # a row that names nobody still has to agree with a pair that names a source: with one source there is nothing
        # to choose between, so the credit is the pair's; with more than one the row keeps what it has.
        sources = {src for _pn, _pc, src in with_src}
        return sources.pop() if len(sources) == 1 else None
    cands = [(pc, src) for pn, pc, src in with_src if pn and any(same_name(pn, n) for n in names)]
    if not cands:
        return None
    # Measured 2026-12-17 on الهلال x أبها: the row says channel «ثمانية» and its pair says «ثمانية 1», while the other
    # pair on the same fixture («تطبيق ثمانية», فهد العتيبي) is a different commentator on the app. The NAME picks the
    # pair; the channel only breaks a tie between two pairs that name the same commentator, and a name match whose
    # channel disagrees is not used at all rather than credited to whichever came first.
    exact = [src for pc, src in cands if line and pc == line]
    if exact:
        return exact[0]
    soft = [src for pc, src in cands if line and pc and (pc.startswith(line) or line.startswith(pc))]
    if soft:
        return soft[0]
    if len({src for _pc, src in cands}) == 1:
        return cands[0][1]
    return None


def commentator_said_by(pair):
    """(the source that said this pair's name, why it cannot be named) - read from the pair, nothing else.

    2026-12-10 04:24: ten names on the card were traced to the file that carried them and stopped
    there - `match_channels.json` says which lane copied the pair, not who said the name. The pair itself records
    that in `commentator_source` (written by all four pair writers: `channel_listing_layer`, `ys_channel_layer`,
    `merge_channel_fill`, `commentator_lane`), and `build_broadcasts.commentator_source_of` derives it from
    `commentator_sources`/`commentator_evidence` when only those exist. The centre never read it, so the row could
    not answer the one question a wrong name raises. `sources`/`source_label` are deliberately not read here: they
    name where the row's CHANNEL came from, and on rows that carry both they name a different source than the
    name's own record does.
    """
    if not isinstance(pair, dict):
        return None, 'no_pair'
    one = str(pair.get('commentator_source') or '').strip()
    if one:
        return one, None
    seen = pair.get('commentator_sources')
    if isinstance(seen, str):
        seen = [seen]
    seen = [x.strip() for x in (seen or []) if isinstance(x, str) and x.strip()]
    if len(seen) == 1:
        return seen[0], None
    if len(seen) > 1:
        return None, 'several_sources_named'
    ev = pair.get('commentator_evidence')
    if isinstance(ev, dict) and len(ev) == 1:
        only = next(iter(ev))
        entry = ev[only] if isinstance(ev[only], dict) else {}
        shown = (entry.get('name') or '').strip()
        # a source whose evidence carries a different name did not supply this one
        if only and (not shown or same_name(shown, pair.get('commentator'))):
            return only.strip(), None
    return None, COMMENTATOR_SAID_BY_ABSENT


EVIDENCE_FILE = os.path.join(ROOT, 'pipeline', 'channel_evidence.json')
CHANNEL_FILL_FILE = os.path.join(ROOT, 'data', 'channel_fill.json')


def load_commentator_page_index():
    """match_key -> [(folded name, page, read time, the file that holds them)] for pages already read.

    2026-12-10 04:24: 35 of the 225 names on the card had the fixture, the name, the page and the
    read time in a committed file - `pipeline/channel_evidence.json`, `data/channel_fill.json`,
    `channel_ys_layer.json` - and the centre carried none of it. Those pages were read; joining them is not a new
    read, it is the hop the row was missing. Only a page whose own record carries the same name counts.

    Each entry also says which question its page was fetched to answer (`page_kind`): `commentator` or `channel`.
    The channel files hold both - a broadcaster page and an article that names the commentator - and an empty
    name reads the same for either, which is how a channel page came to be reported as a commentator page that
    was read and printed nobody.
    """
    out = {}

    def put(mk, name, page, when, label, kind='source', page_kind='commentator'):
        name = (name or '').strip() if isinstance(name, str) else ''
        page = (page or '').strip() if isinstance(page, str) else ''
        when = (when or '').strip() if isinstance(when, str) else ''
        # 2026-12-10: the door every store walks through. A field named for a moment can hold a sentence - two
        # rows carried «منصتان على نفس الماتش…» in `checked_at` - and this line used to accept it because a
        # non-empty string is truthy. The page is kept (the read happened) and the text is kept as the note it
        # really is; the field that promises a moment stays empty so nothing downstream can read it as a time.
        note = ''
        if when and not is_a_time(when):
            note, when = when, ''
        if not (mk and page and (when or note)):
            return
        # `page_kind` says which question the page was fetched to answer, because the same store holds both and
        # an empty name does not tell them apart. A channel file is read for the channel question, so its entries
        # are channel pages - unless the entry carries the name, because then that page did print a commentator
        # and it answers this question too.
        if page_kind == 'channel' and name:
            page_kind = 'commentator'
        # an empty name is kept, as the record that a check happened and printed nobody - never as a page for a name
        out.setdefault(mk, []).append((person_norm(name) if name else '', page, when, label, kind, page_kind,
                                      note))

    for r in (load(EVIDENCE_FILE).get('channels') or []):
        if isinstance(r, dict):
            put(r.get('match_key'), r.get('commentator_ar'), r.get('source_url'), r.get('read_at_utc'),
                'pipeline/channel_evidence.json', page_kind='channel')
    for r in (load(CHANNEL_FILL_FILE).get('rows') or []):
        if isinstance(r, dict):
            put(r.get('match_key'), r.get('commentator_ar'), r.get('source_url'), r.get('checked_at'),
                'data/channel_fill.json', page_kind='channel')
    for r in (load(YS_LAYER).get('matches') or []):
        if isinstance(r, dict):
            put(r.get('match_key'), r.get('commentator') or r.get('commentator_ar'), r.get('url'),
                r.get('fetched_at'), 'channel_ys_layer.json', page_kind='channel')
    # filgoal pages are read only for what they did NOT print here: a filgoal page that prints the same name is a
    # confirmation, and a confirmation is not the page the name came from.
    # Joining it as `source_url` would answer "who said this" with "someone else also says it".
    # The page is put with the name it printed, not with an empty name.
    # An empty name in this index means "a page was read and printed nobody", and settle_commentator_provenance
    # records that on the row as `name_checked_no_name`. Writing an empty name for a filgoal page that DID print a
    # commentator said "checked, printed nobody" about 42 rows whose page printed a name - 39 the same man, 3 a
    # different one. The name is kept and marked `confirmation`, so it is never joined as the page the name came
    # from, and it is never read as an empty check.
    for mk, e in (load(FILGOAL_PAGES).get('matches') or {}).items():
        if isinstance(e, dict) and not e.get('error'):
            printed = ((e.get('aux') or {}).get('commentator') or '').strip()
            put(mk, printed, e.get('source_url'), e.get('read_at_utc'), 'data/filgoal_match_pages.json',
                'confirmation' if printed else 'checked')
    return out


def commentator_provenance_line(rows):
    """One line for the four states a published name can be in - the reader every one of those fields needs."""
    named = [r for r in rows or [] if (r.get('commentator_ar') or '').strip()]
    with_page = [r for r in named if ((r.get('commentator_provenance') or {}).get('source_url')
                                      and (r.get('commentator_provenance') or {}).get('read_at_utc'))]
    no_page = [r for r in named if r not in with_page]
    checked = [r for r in no_page if (r.get('commentator_provenance') or {}).get('name_checked_no_name')]
    confirmed = [r for r in named if (r.get('commentator_provenance') or {}).get('commentator_confirmed_by')]
    said = [r for r in named if (r.get('commentator_provenance') or {}).get('said_by')]
    from_a_list = [r for r in named
                   if (r.get('commentator_provenance') or {}).get('source_kind') == 'list_page']
    mismatched = [r for r in named if (r.get('commentator_provenance') or {}).get('said_by_page_mismatch')]
    # The number that matters is not "how many have no page" - it is which
    # of the eight things is true about each one. A count nobody can act on is not a report; the states are.
    states = {}
    for st in COMMENTATOR_PAGE_STATES:
        # counted over every named row, not only the ones with no page: a row whose page printed the name carries
        # `page_printed_the_name` too, and a line that skipped it would report 38 where the file holds 146.
        n = sum(1 for r in (rows or []) if r.get('commentator_page_state') == st)
        if n:
            states[st] = n
    breakdown = ' | '.join('%s %d' % (k, v) for k, v in states.items()) or 'no state written'
    return ('commentators: %d named | %d with a page and a read time | %d with no page (%d of them checked and '
            'printed nobody) | %d confirmed by another page | %d with a named source | %d from a list page | '
            '%d whose credited source is not the page host\n'
            'commentator pages: %s' % (len(named), len(with_page), len(no_page), len(checked), len(confirmed),
                                        len(said), len(from_a_list), len(mismatched), breakdown))


def settle_commentator_provenance(rec, ch, page_index=None, fg=None):
    """Say who said the name, and put the page behind it when a committed file already holds that page.

    2026-12-10 04:24, two orders in one pass:
      * the source of a name goes on the row as `said_by`; when the pair names none, the row says so in
        `said_by_absent` instead of leaving a field that reads like provenance and is not. `source` stays the
        LANE key (it drives COMMENTATOR_RANK and six tests assert it) and `source_label`/`read_from` stay the file
        that lane read - neither of them ever claimed to be the source of the name.
      * a page a committed file already holds for this fixture and this name is joined onto the row, marked with
        the file it came from, and never over a page the row already carries.
    """
    name = (rec.get('commentator_ar') or '').strip()
    if not name:
        return 0
    prov = rec.get('commentator_provenance')
    if not isinstance(prov, dict):
        prov = {}
    pair = None
    for p in ((ch or {}).get('pairs') or []):
        if isinstance(p, dict) and same_name(p.get('commentator'), name):
            pair = p
            break
    changed = 0
    # 2026-12-10: a row published before this check carries the sentence in `read_at_utc`, and because the field
    # is truthy the join below never replaced it - the sentence outlived every rebuild. A value that is not a
    # time is not a read time: it is kept as the note it is, the field is dropped, and the join then fills the
    # moment from the file that has one. Nothing is lost and the row stops claiming a time it never had.
    if prov.get('read_at_utc') and not is_a_time(prov.get('read_at_utc')):
        prov.setdefault('read_at_note', prov['read_at_utc'])
        prov.pop('read_at_utc', None)
        changed += 1
    said, absent = commentator_said_by(pair)
    if said:
        if prov.get('said_by') != said:
            prov['said_by'] = said
            changed += 1
        if 'said_by_absent' in prov:
            prov.pop('said_by_absent', None)
            changed += 1
    else:
        if prov.get('said_by_absent') != absent:
            prov['said_by_absent'] = absent
            changed += 1
        if 'said_by' in prov:
            prov.pop('said_by', None)
            changed += 1
    if not (prov.get('source_url') and prov.get('read_at_utc')):
        page = None
        ev = (pair or {}).get('commentator_evidence')
        if isinstance(ev, dict):
            for src, entry in ev.items():
                if not isinstance(entry, dict):
                    continue
                shown = (entry.get('name') or '').strip()
                url, when = (entry.get('url') or '').strip(), (entry.get('read_at') or '').strip()
                note = ''
                if when and not is_a_time(when):
                    note, when = when, ''
                if shown and url and (when or note) and same_name(shown, name):
                    page = (url, when, 'pairs[].commentator_evidence.' + str(src), note)
                    break
        if page is None:
            for cand in (page_index or {}).get(rec.get('match_key') or '', []):
                # a page that printed the same name is a confirmation, not the page the name came from
                if cand[0] == person_norm(name) and (len(cand) < 5 or cand[4] != 'confirmation'):
                    page = (cand[1], cand[2], cand[3], cand[6] if len(cand) > 6 else '')
                    break
        if page:
            # each field on its own, so a page whose moment is only a note does not read as a change every cycle
            for k, v in (('source_url', page[0]), ('read_at_source', 'joined_from_' + page[2]),
                         ('page_joined_from', page[2])):
                if prov.get(k) != v:
                    prov[k] = v
                    changed += 1
            if page[1] and prov.get('read_at_utc') != page[1]:
                prov['read_at_utc'] = page[1]
                changed += 1
            note = page[3] if len(page) > 3 else ''
            if note and prov.get('read_at_note') != note:
                prov['read_at_note'] = note
                changed += 1
            for k in ('page_not_recorded', 'name_checked_no_name'):
                if k in prov:
                    prov.pop(k, None)
                    changed += 1
        else:
            # 65 of the 225 names have a page that was read and printed no
            # commentator. The row said `said_by_absent` - "nobody said this name" - which reads the same as
            # "nobody looked". A page read for this fixture whose own record carries no name is a check that
            # happened and came back empty, and the page, its read time and the file that holds it go on the row.
            # only a page whose own record carries no name is a check that printed nobody; a page that printed a
            # name carries that name in the index and is not this
            empty = next((c for c in (page_index or {}).get(rec.get('match_key') or '', [])
                          if c[0] == '' and (c[5] if len(c) > 5 else 'commentator') == 'commentator'), None)
            if empty:
                block = {'source_url': empty[1], 'read_at_utc': empty[2], 'read_from': empty[3]}
                if prov.get('name_checked_no_name') != block:
                    prov['name_checked_no_name'] = block
                    changed += 1
    # The page that CONFIRMS a name is not the page the name came from. A filgoal
    # page that prints the same name is recorded as a confirmation - source, page, read time and the name as the
    # page printed it - and `page_not_recorded` stays where it is, because it asks a different question.
    if isinstance(fg, dict):
        shown = (fg.get('name_ar') or '').strip()
        if shown and same_name(shown, name):
            block = {'source': fg.get('source'), 'source_url': fg.get('source_url'),
                     'read_at_utc': fg.get('read_at_utc'), 'name_ar': shown,
                     'read_from': fg.get('source_label')}
            if prov.get('commentator_confirmed_by') != block:
                prov['commentator_confirmed_by'] = block
                changed += 1
    # 2026-12-13: the page a name rests on says what kind of page it is. A weekly list, a channel guide and a
    # scores index are not the fixture's own page, and a row that pointed at one read exactly like a row read off
    # the fixture. The kind is derived here, after the join, so a page joined in this build is classified too.
    kind = commentator_source_kind(prov.get('source_url'))
    if prov.get('source_kind') != kind:
        if kind:
            prov['source_kind'] = kind
        else:
            prov.pop('source_kind', None)
        changed += 1
    # 2026-12-13: the source credited with the name and the page the name rests on are two fields, and they
    # disagree on 40 served rows. Neither field is wrong alone; the pair is a contradiction a reader cannot see,
    # because both look like provenance. The host goes on the row beside the credit, and the row says the two do
    # not match. The counter reads 40 and is NOT narrowed to a slice - a narrow number hides the rest of the defect.
    #
    # The 40 are two different things, and only the first is the contradiction this flag exists for:
    #   15  a credited SITE that is not the page host. `ysscores` 14 (elgoal.net 7, api.madplay.app 3,
    #       btolat.com 2, goal.com 1, live-feed.net 1) and `btolat` 1 (goal.com). Read these as "the name is
    #       credited to one site and rests on another".
    #   25  `tvguide`, which is not a site name at all: it is the lane label whose page is
    #       `live-feed.net/tv-guide` (channel_listing_layer.SOURCE_NAME), written into `said_by` as a lane and
    #       not as a credit. 22 of the 25 sit on a ysscores.com page the label says nothing about, so the
    #       comparison flags them by construction, not by a contradiction. They stay in the count because the
    #       count is the count; what they are is written here so nobody reads 40 as 40 contradictions.
    # By page host the 40 are: ysscores.com 22, elgoal.net 9, api.madplay.app 3, goal.com 2, btolat.com 2,
    # live-feed.net 2.
    _said = str(prov.get('said_by') or '').strip().lower()
    _host = _host_of(prov.get('source_url') or '')
    _mismatch = bool(_said and _host and _said not in _host)
    if _mismatch:
        if prov.get('said_by_page_mismatch') is not True:
            prov['said_by_page_mismatch'] = True
            changed += 1
        if prov.get('said_by_page_host') != _host:
            prov['said_by_page_host'] = _host
            changed += 1
    else:
        for _k in ('said_by_page_mismatch', 'said_by_page_host'):
            if _k in prov:
                prov.pop(_k, None)
                changed += 1
    if changed or rec.get('commentator_provenance') is not prov:
        rec['commentator_provenance'] = prov
    return changed


def fg_record_for(fg_map, rec):
    """The filgoal record for this row, under the row's own key and then under the keys it used to have."""
    if not fg_map:
        return None
    hit = fg_map.get(rec.get('match_key'))
    if hit:
        return hit
    for legacy in rec.get('legacy_keys') or []:
        if legacy in fg_map:
            return fg_map[legacy]
    return None


def mark_commentator_page_not_recorded(rec):
    """A name on the card with no page behind it says so, instead of leaving the field quiet.

    a value nobody can trace reads exactly like a value with nothing wrong with it.
    Eight of the eleven names that differ from another source came from `match_channels.json` or the live lane
    with no page and no read time, and the provenance they carried named a file - which looks like evidence and
    is not. The gap is written where the gap is, so it can be counted instead of sitting in an empty field.
    """
    if not (rec.get('commentator_ar') or '').strip():
        return 0
    prov = rec.get('commentator_provenance')
    if not isinstance(prov, dict):
        prov = {}
    missing = not (prov.get('source_url') and prov.get('read_at_utc'))
    if missing and not prov.get('page_not_recorded'):
        prov['page_not_recorded'] = True
        rec['commentator_provenance'] = prov
        return 1
    if not missing and prov.get('page_not_recorded'):
        prov.pop('page_not_recorded', None)
        rec['commentator_provenance'] = prov
        return 1
    return 0


def _host_of(url):
    """The bare host of a page, so a state can be decided on the site rather than on a substring of the URL."""
    m = re.match(r'^[a-z]+://([^/?#]+)', (url or '').strip(), re.I)
    host = (m.group(1) if m else (url or '').strip()).lower()
    return host[4:] if host.startswith('www.') else host


def _ys_finished(rec):
    """A finished match whose own page is the ysscores one, the source the sampled finding covers."""
    return _host_of(rec.get('source_url') or '') == 'ysscores.com' and \
        str(rec.get('status') or '') == 'finished'


COMMENTATOR_MATCH_PAGE_ID = re.compile(r'/(match|matches)/\d{4,}')


def commentator_source_kind(url):
    """'match_page' when the url is one fixture's page, 'list_page' when it is a page of many, None with no url.

    2026-12-13: 55 of 329 named rows pointed their `source_url` at a page of many fixtures - a weekly list, a
    channel guide, a scores index - and the row said nothing about it. A name read off the fixture's own page and
    a name taken from a list are not the same claim, and a reader could not tell them apart. The kind is derived
    from the url on every build rather than stored, so a row whose page is replaced cannot keep a stale kind: a
    fixture page carries the fixture's own id in its path, a page of many does not.
    """
    u = (url or '').strip()
    if not u:
        return None
    return 'match_page' if COMMENTATOR_MATCH_PAGE_ID.search(u) else 'list_page'


COMMENTATOR_PAGE_STATES = (
    'page_printed_the_name',          # a page we read printed this name and the row does not say where on the page
    # 2026-12-14 14:47 Cairo (parent): one word was saying "the page printed nobody" about two different pages - one
    # with no name anywhere, and one whose name sits in the channels table instead of a `match-info-item` block.
    # أتالانتا × جنوى carried `page_read_no_name` while its page printed «أحمد خير» in the table. The state now says
    # which of the three a read came back with, and the layout comes from the read that recorded the name.
    'page_read_name_in_block',        # the page printed this name inside a `match-info-item` block
    'page_read_name_in_table',        # the page printed this name in the «القنوات الناقلة والمعلقين» table
    'sources_disagree',               # a page we read printed another name: both names, both pages
    'page_read_no_name',              # a page was read for this fixture and printed nobody
    'page_read_failed',               # the read failed
    'page_in_store_not_attached',     # a committed file holds a page for this fixture that we could not attach
    'source_publishes_no_commentator',  # the source's own page carries no commentator for a finished
                                      # match, on a sampled finding recorded in channel_ys_layer.json
    'fixture_page_carries_no_name',   # the fixture's own page exists and carries no name for this row
    'no_link',                        # the fixture has no page at all
    # 2026-12-13 (parent): `not_attempted` carried 353 rows on the served file, 344 of them with a read clock on
    # them - a fixture that was read and printed nobody counted as "nobody tried", which is a gap of ours. The read
    # case keeps the word this file already had for it, `page_read_no_name`; only the gap is renamed, so one fact
    # does not get two names.
    'never_attempted',                # nothing on the row says a page was ever opened: a gap with a reader to fix
    # `not_attempted` is gone from this tuple: it said one thing about two situations and no build writes it now.
    # Files built before 2026-12-13 still carry it, and published_state.py still maps it.
                                      # that says so instead of borrowing `no_link`, which claims a page is absent
                                      # when what is absent is the attempt
)


def _held_commentator_page(page_index, keys):
    """The first committed page for this fixture that is evidence about a commentator.

    A page fetched to answer the channel question (`page_kind` = `channel`) says nothing about a commentator: its
    empty name is not a page that printed nobody, and it may not leave a row saying a page sits in the store
    unattached. Skipping it leaves the row in the state it would have had if that page had never been fetched.
    An entry with no name is not a page for a name either - `page_in_store_not_attached` means the store holds
    the page for this fixture AND this name, and a nameless entry does not say which name it printed.
    """
    for k in keys:
        for cand in (page_index or {}).get(k) or []:
            kind = cand[5] if len(cand) > 5 else 'commentator'
            if kind != 'commentator' or not cand[0]:
                continue
            return cand
    return None


MOMENT_STATES = ('not_announced_yet', 'not_listed')


def expire_commentator_state(rec, now=None):
    """Re-derive a state that described a moment once that moment has passed, and date the new one.

    Parent 2026-12-10: `not_announced_yet` says a sentence about the future, and after kickoff the future is gone -
    yet seven rows on matches played on 5, 6 and 7 December still carried it. A field that describes a moment and
    stays as it was after the moment passes is the same defect as score_is_current, max_age_minutes,
    compared_against: stale and a freshness stamp written by a fill. This fixes it in the shape, not in the value:
    a moment state carries state_valid_until (its kickoff) and state_as_of (when it was derived), and once kickoff
    has passed the state is derived again from what the row actually knows.

    Returns 1 when the row changed.
    """
    state = str(rec.get('commentator_state') or '').strip()
    if state not in MOMENT_STATES:
        return 0
    kickoff = str(rec.get('kickoff_utc') or rec.get('kickoff_gmt') or '').strip()
    if kickoff:
        rec['state_valid_until'] = kickoff
    now = now or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    # Pipeline parent 2026-12-11: measured on the served file at 22:10:57Z, 21 rows carried state_valid_until and 19
    # carried state_as_of - the two rows without it were fixtures that had not kicked off, because this line
    # used to sit after the early return below. A state that is still valid says how long it is good for, so it
    # must say when it was derived too: both stamps are written on the same path.
    rec['state_as_of'] = now
    if not kickoff or kickoff > now:
        return 0
    rec.pop('commentator_state', None)
    rec['state_expired'] = state
    want = 'page_read_no_name' if str(rec.get('read_at_utc') or '').strip() else 'never_attempted'
    if rec.get('commentator_page_state') != want:
        rec['commentator_page_state'] = want
        return 1
    return 0


PAGE_LAYOUT_WORDS = {
    'block': 'page_read_name_in_block',
    'table': 'page_read_name_in_table',
}


def _the_word_for_where_the_name_sat(rec):
    """Which of the three a read of this row's own page came back with.

    The layout is what the read recorded (`commentator_page_layout`, written by the lane that opened the page). A
    row whose read never said where the name sat keeps `page_printed_the_name`: a page that printed the name is
    still the truth, and a word invented for a layout nobody recorded would be a second guess.
    """
    layout = str(rec.get('commentator_page_layout') or '').strip().lower()
    evidence = rec.get('commentator_page_evidence')
    if not layout and isinstance(evidence, dict):
        layout = str(evidence.get('layout') or '').strip().lower()
    return PAGE_LAYOUT_WORDS.get(layout, 'page_printed_the_name')


def settle_commentator_page_state(rec, page_index=None, fg_pages=None, page_reads=None):
    """Say which of the eight things is true about the page behind a name, and keep the page that says it.

    One label - `page_not_recorded` - was saying "no page" about eight
    different situations, and the situations are not the same absence. A page that was read and printed nobody is
    a check that happened. A page that failed to read is a check that did not. A page a committed file holds but
    whose name or channel does not match the pair is a defect in matching, not missing data. A source that does
    not publish a commentator for a finished match is the source's own rule. A fixture with no page at all is
    neither. The row carries the state and the page behind it, so the next question - "why has this match no
    commentator?" - has an answer on the row instead of in someone's memory of a measurement.

    A row that already carries the page for its name is `page_printed_the_name`: the page is the statement, and a
    statement is a fact to write into the field, not a reason to remove the field.
    """
    name = (rec.get('commentator_ar') or '').strip()
    if not name:
        # 2026-12-10: this state was written only for rows that carried a name, so 425 rows with no name could not
        # say whether anybody had looked - "nobody looked" and "looked, printed nobody" were the same shape in the
        # file. A row with its own `commentator_state` already says which it is and is left alone; otherwise the
        # row's read clock decides, and a row with no read clock says `not_attempted` rather than borrowing a reason.
        changed = expire_commentator_state(rec)
        # 2026-12-13 (parent): a row that already carried a `commentator_state` returned here and kept whatever
        # label an earlier build had put on it - before the page read landed - so the served file held 344 rows
        # saying `not_attempted` with a read clock on them (276 beyond_source_horizon, 48 not_announced_yet,
        # 17 not_listed, 3 not_published_yet). The label belongs to the page and it is recomputed on every build
        # from the read evidence the row carries, state or no state. `not_attempted` is left for the one case it
        # names: nothing on the row says a page was ever opened.
        _prov = rec.get('commentator_provenance')
        _prov = _prov if isinstance(_prov, dict) else {}
        _read = str(rec.get('commentator_read_at_utc') or rec.get('read_at_utc')
                    or _prov.get('read_at_utc') or '').strip()
        want = 'page_read_no_name' if _read else 'never_attempted'
        if rec.get('commentator_page_state') != want:
            rec['commentator_page_state'] = want
            changed += 1
        return changed
    prov = rec.get('commentator_provenance')
    prov = prov if isinstance(prov, dict) else {}
    changed = 0
    if prov.get('source_url') and prov.get('read_at_utc'):
        # 2026-12-10: this used to pop the state, and 108 named rows were published with no state at all - a reader
        # could not tell a row whose page had been read from a row nobody had looked at. The rule was right (the
        # page is the statement); removing the field was the wrong way to say it.
        # 2026-12-12 (parent): `commentator_page_state` belongs to the page, so it may only say the page printed the
        # name when the page IS the source of the name. كولن × لايبزيج carried the ys page and a name from
        # elgoal_weekly, and this line published `page_printed_the_name` about a page that said «غير مدرج». Two
        # fields, two facts: the state is the collector's, this one is the page's.
        _page_url = str(rec.get('commentator_page_url') or '').strip()
        # 2026-12-14 (parent): the comparison is the page, not the string. `/5749780/x` and
        # `/5749780/Atalanta-BC-vs-Genoa-CFC` are one page, and reading them as two published `page_read_no_name`
        # over a name that page printed.
        if _page_url and not commentator_absence.same_page(prov.get('source_url'), _page_url):
            # the page's own clock is commentator_read_at_utc; the row's read_at_utc is the match page's clock and
            # says nothing about whether this page was opened.
            _read = str(rec.get('commentator_read_at_utc') or rec.get('read_at_utc') or '').strip()
            want = 'page_read_no_name' if _read else 'never_attempted'
            if rec.get('commentator_page_state') != want:
                rec['commentator_page_state'] = want
                changed += 1
            return changed
        want = _the_word_for_where_the_name_sat(rec)
        if rec.get('commentator_page_state') != want:
            rec['commentator_page_state'] = want
            changed += 1
        if rec.pop('commentator_page_evidence', None) is not None:
            changed += 1
        return changed
    page = None
    for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
        cand = (fg_pages or {}).get(k)
        if not cand:
            continue
        if _page_is_a_result(cand):
            page = cand
            break
        if page is None:
            page = cand
    src_finding, src_page = _source_page_read_for(rec, page_reads)
    state, ev = None, {}
    # A page we actually read: it carries a time and no error. A failed attempt is not a read, and the
    # difference decides the state, because one of them says the source printed nobody and the other says
    # we never got the page.
    read = page if (page and (page.get('read_at_utc') or '').strip() and not page.get('error')) else None
    held = _held_commentator_page(page_index, [rec.get('match_key')] + list(rec.get('legacy_keys') or []))
    if page and page.get('name_ar'):
        if same_name(page['name_ar'], name):
            state = 'page_printed_the_name'
            ev = {'source_url': page['source_url'], 'read_at_utc': page['read_at_utc'],
                  'name_ar': page['name_ar'], 'read_from': page['read_from']}
        else:
            state = 'sources_disagree'
            ev = {'name_on_the_card': name, 'name_on_the_page': page['name_ar'],
                  'source_url': page['source_url'], 'read_at_utc': page['read_at_utc'],
                  'read_from': page['read_from']}
    elif read:
        state = 'page_read_no_name'
        ev = {'source_url': read['source_url'], 'read_at_utc': read['read_at_utc'],
              'read_from': read['read_from']}
    elif held:
        state = 'page_in_store_not_attached'
        ev = {'source_url': held[1], 'read_at_utc': held[2], 'read_from': held[3],
              'name_in_store': held[0] or None}
    elif _ys_finished(rec):
        state = 'source_publishes_no_commentator'
        ev = {'source_url': rec.get('source_url'),
              'why': 'ysscores publishes no broadcaster for a finished match '
                     '(channel_ys_layer.json, backfill_finding: a sampled finding, not a read of this page)'}
        if page and page.get('error'):
            ev['page_store_error'] = page['error']
            ev['page_store_read_from'] = page.get('read_from')
    elif src_finding:
        state = 'source_publishes_no_commentator'
        ev = {'source_url': rec.get('source_url'), 'read_at_utc': src_page['read_at_utc'],
              'read_from': 'data/source_page_reads.json', 'why': src_finding['claim'],
              'evidence': src_finding['evidence']}
    elif not (rec.get('source_url') or '').strip() and not (page or {}).get('source_url'):
        state = 'no_link'
    elif page and page.get('error'):
        state = 'page_read_failed'
        ev = {'source_url': page['source_url'], 'read_at_utc': page['read_at_utc'],
              'error': page['error'], 'read_from': page['read_from']}
    else:
        state = 'fixture_page_carries_no_name'
        ev = {'source_url': rec.get('source_url')}
    # The ysscores page for a finished match carries no broadcaster at all,
    # and that is a fact about that page whichever other page answered the question. It is noted on the evidence
    # instead of becoming a second state: the state says what we know about the name, this says what the row's own
    # page does not print.
    if ev and _host_of(rec.get('source_url') or '') == 'ysscores.com' \
            and str(rec.get('status') or '') == 'finished':
        ev['source_page_publishes_no_commentator'] = True
    if rec.get('commentator_page_state') != state:
        rec['commentator_page_state'] = state
        changed += 1
    if ev and rec.get('commentator_page_evidence') != ev:
        rec['commentator_page_evidence'] = ev
        changed += 1
    elif not ev and rec.pop('commentator_page_evidence', None) is not None:
        changed += 1
    return changed


def apply_ys_ref(rec, ys_ref):
    """The referee the ysscores match page carries, read by the channel lane. It may replace its own older name.

    the layer row carries the page (`url`) and the moment it was read (`fetched_at`), so
    the name goes out with both. A plain string still works: the name alone is what the older callers hold.
    """
    if not isinstance(ys_ref, dict):
        ys_ref = {'referee': ys_ref}
    return set_venue_name(rec, 'referee_ar', ys_ref.get('referee'), 'ysscores_ref', 'channel_ys_layer.json',
                          witness={'source_url': ys_ref.get('url'), 'read_at_utc': ys_ref.get('fetched_at')})


REFEREE_SOURCE = os.path.join(ROOT, 'data', 'referee_source.json')


def load_referee_source(path=None):
    """match_key -> the row `scripts/write_referee_from_ys.py` wrote for it, or {} when the file is absent.

    2026-12-13 (parent 03:23): the referee lane had a writer and no reader, so 210 names sat in a file the centre
    never opened and the screen drew an empty cell. The file is the one place a referee is stated together with the
    page it came off and the moment it was read, so the centre reads it here rather than re-deriving a name from
    another store: one row per fixture, and a row that is not `present` writes no name.
    """
    try:
        with open(path or REFEREE_SOURCE, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(r.get('match_key')): r for r in (doc.get('rows') or []) if isinstance(r, dict) and r.get('match_key')}


def apply_referee_source(rec, row):
    """The referee this file states for the fixture, with the page and the read time it was read from.

    A row that is not `present` is a statement about why there is no referee, and this lane does not write it over
    the cell: the reason travels in `referee_source_absent`, so a card can say "not published yet" instead of
    drawing a blank. A name with no page or no read time is refused here as well as in the writer, because a name
    nobody can re-check is the thing this repo refuses everywhere else.
    """
    if not isinstance(row, dict):
        return 0
    if str(row.get('state') or '') == 'named_latin_only':
        # 2026-12-13 (parent 04:18): the page named the referee in Latin letters and the Arabic cell refuses a Latin
        # string. The man is known, so the name goes in its own field with its page behind it and the cell says
        # `named_in_latin_only` - an empty cell would read "no referee" when the truth is "we know who, in Latin".
        latin = (row.get('name_latin') or '').strip()
        latin_url = (row.get('source_url') or '').strip()
        latin_when = (row.get('read_at_utc') or '').strip()
        if latin and latin_url and latin_when:
            return set_latin_name(rec, 'referee_latin', latin, 'ysscores', 'data/referee_source.json',
                                  witness={'source_url': latin_url, 'read_at_utc': latin_when})
        return 0
    if str(row.get('state') or '') != 'present':
        # the writer states an absent row's reason in `why`; older rows carried `reason`. Contract 2 of the owner's
        # nine is that the reason reaches `referee_source_absent`, so both names are read - reading only `reason`
        # left the field empty on every row the current writer produces.
        why = row.get('why') or row.get('reason')
        if why:
            rec['referee_source_absent'] = why
        return 0
    name = (row.get('referee') or '').strip()
    if not name or str(row.get('referee_source') or '') != 'ysscores':
        return 0
    url = (row.get('source_url') or '').strip()
    when = (row.get('read_at_utc') or '').strip()
    if not (url and when):
        return 0
    prov = rec.get('referee_ar_provenance') if isinstance(rec.get('referee_ar_provenance'), dict) else {}
    cur = (rec.get('referee_ar') or '').strip()
    if cur == name:
        # 2026-12-13 (parent 04:18): the same name is not the same evidence. Seven rows carried the right referee
        # from `match_channels` with no page behind it, so `settle_referee_line` took the name off the card as
        # unwitnessed while this file held that very name with the page and the read time. The witness is upgraded
        # here; the name is not touched, so nothing is invented and nothing is replaced.
        if not (prov.get('source_url') and prov.get('read_at_utc')):
            rec['referee_ar_provenance'] = {'source': 'ysscores', 'source_label': 'data/referee_source.json',
                                            'source_url': url, 'read_at_utc': when}
            # contract 7 counts this row as filled: a witness was promoted even though no name changed. Returning 0
            # left the promotion out of the printed count, so the pass that brings the seven back reported zero.
            return 1
        return 0
    if cur:
        # 2026-12-13 (parent 03:26): a page read with both teams, the kickoff and a read time behind it outranks a
        # name that came from one of our own lanes or from nowhere. But two reads that disagree are not a ranking
        # problem: the current name stays and the disagreement is recorded, because a conflict written down is a
        # fact and a conflict overwritten is a lie. `referee_conflicts` carries both sides with their times.
        other_url = (prov.get('source_url') or '').strip()
        other_when = (prov.get('read_at_utc') or '').strip()
        if other_url and other_when:
            rec.setdefault('referee_conflicts', []).append({
                'kept': {'referee': cur, 'source': prov.get('source') or None,
                         'source_url': other_url or None, 'read_at_utc': other_when or None},
                'ysscores': {'referee': name, 'source': 'ysscores', 'source_url': url, 'read_at_utc': when}})
            return 0
        rec['referee_ar_previous'] = cur
    rec['referee_ar'] = name
    rec['referee_ar_provenance'] = {'source': 'ysscores', 'source_label': 'data/referee_source.json',
                                    'source_url': url, 'read_at_utc': when}
    return 1


def apply_ys_page_stadium(rec, page):
    """The stadium the fixture's own ysscores page prints, written with that page and its read time behind it.

    2026-12-10 (parent): the centre classified the blank and never filled it, so a row could say
    `stadium_ar_absent: not_read` while the page this same build had read for that fixture printed the name in
    Arabic. A row that says nothing is better than one that says the name was not read when it was.

    Two refusals, both the parent's: a name a page stated (`name_source: source`) is never overwritten by this one,
    and when this page and the venue pin name two different stadiums both are kept and `stadium_ar_disagreement`
    says so. The file records the disagreement instead of picking the name it prefers. A generated transliteration
    is the one thing the page does outrank, which is the rule the referee field already follows.
    """
    if not isinstance(page, dict):
        return 0
    name = not_a_placeholder(page.get('stadium_ar') or page.get('stadium') or '')
    if not name or not ARABIC_RE.search(name):
        return 0
    witness = {'source_url': page.get('read_url'), 'read_at_utc': page.get('read_at_utc')}
    held = (rec.get('stadium_ar') or '').strip()
    prov = rec.get('stadium_ar_provenance') or {}
    if held and held != name:
        if prov.get('name_source') != 'generated':
            rec['stadium_ar_disagreement'] = {
                'kept': {'value': held, 'named_by': prov.get('source') or 'unrecorded',
                         'source_url': prov.get('source_url'), 'read_at_utc': prov.get('read_at_utc')},
                'page': {'value': name, 'named_by': 'ysscores_page',
                         'source_url': witness.get('source_url'), 'read_at_utc': witness.get('read_at_utc')}}
            return 0
    if held == name:
        rec.pop('stadium_ar_disagreement', None)
        _merge_witness(rec, 'stadium_ar', 'ysscores_page', witness)
        return 0
    n = set_venue_name(rec, 'stadium_ar', name, 'ysscores_page', 'channel_ys_layer.json', witness=witness)
    if n:
        rec.pop('stadium_ar_disagreement', None)
    return n


VENUE_REFEREE_365_READS = os.path.join(ROOT, 'data', 'venue_referee_365_reads.json')
GAME_365_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27'
                '&timezoneName=Africa/Cairo&userCountryId=21&gameId=%s')


def load_venue_referee_365_pages():
    """match_key -> the stadium and the referee a 365scores game page stated, with that page and its read time.

    The record is written by scripts/backfill_venue_referee_365.py, which reads the public game endpoint and never
    edits the centre; this is the lane that owns match_center.json applying it. Every entry names the game id it read
    and the moment it read it, so the url is rebuilt from the id rather than stored twice.
    """
    try:
        with open(VENUE_REFEREE_365_READS, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for key, r in (doc.get('reads') or {}).items():
        if not isinstance(r, dict) or not key:
            continue
        gid = r.get('game_365_id')
        at = r.get('read_at_utc')
        if not gid or not at:
            continue
        page = {'page_id': str(gid), 'source_url': GAME_365_URL % gid, 'read_at_utc': at,
                'stadium': r.get('venue_ar'), 'referee': r.get('referee_raw'),
                'score_home': r.get('score_home'), 'score_away': r.get('score_away'),
                'read_attempt': r.get('read_attempt')}
        out[str(key)] = {k: v for k, v in page.items() if v not in (None, '')}
    return out


SCORE_SWEEP_READS = os.path.join(ROOT, 'data', 'score_sweep_reads.json')


def load_score_sweep_pages():
    """match_key -> the page a finished-score sweep read stated, with the moment it was read.

    The record is written by scripts/sweep_finished_scores.py, which spends the last two slots of the cycle on
    finished rows that carry no read stamp of their own and never edits the centre. This is the lane that owns
    match_center.json applying it, through `name_the_page_a_lane_score_was_read_from` - the one function that writes
    `score_read_at_utc` - and only when the page states the same score the row already publishes. A read that does not
    agree with the row proves nothing about the row, so it writes nothing.
    """
    try:
        with open(SCORE_SWEEP_READS, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for key, r in (doc.get('reads') or {}).items():
        if not isinstance(r, dict) or not key:
            continue
        gid = r.get('game_365_id')
        at = r.get('read_at_utc')
        if not gid or not at:
            continue
        page = {'page_id': str(gid), 'source_url': r.get('source_url') or (GAME_365_URL % gid),
                'read_at_utc': at, 'score_home': r.get('score_home'), 'score_away': r.get('score_away')}
        out[str(key)] = {k: v for k, v in page.items() if v not in (None, '')}
    return out


def name_the_page_a_lane_score_was_read_from(rec, page):
    """score_read_url on a row whose number the 365scores game page states as well.

    Owner 2026-12-13 (parent), (ج): a score the live lane folded from a tick names no page, so the centre published
    the number as unproven - 52 of 388 finished rows. The same public game endpoint the venue and referee come from
    carries the score of the row's own game, and the read record is written by the lane that reads it.

    Measured 2026-12-13 on those 52 rows against the endpoint itself: 32 pages carried exactly the score on the row,
    20 did not (16 with no number on the page, 4 with one side missing). Only a page that states the same number is
    claimed here; the rest keep no page and stay unproven, because a url that does not carry the number proves
    nothing.
    """
    if not isinstance(page, dict):
        return False
    ph, pa = page.get('score_home'), page.get('score_away')
    if not isinstance(ph, int) or not isinstance(pa, int):
        return False
    if not (isinstance(rec.get('score_home'), int) and isinstance(rec.get('score_away'), int)):
        return False
    if (ph, pa) != (rec['score_home'], rec['score_away']):
        return False
    rec['score_read_url'] = page.get('source_url')
    rec['score_read_at_utc'] = page.get('read_at_utc')
    rec['score_read_url_source'] = 'webws.365scores.com/web/game (game %s)' % page.get('page_id')
    return True


def apply_365_page(rec, page):
    """Fill the stadium and the referee from the 365scores game page, with that page and the read time behind them.

    Owner 2026-12-13 (parent), ordering the work: apply the read record to the centre in the lane. The record holds
    190 reads over the rows that had neither a stadium nor a referee, and the script that wrote it deliberately
    leaves an upcoming fixture's referee alone: an appointment lands 24-48 hours before kickoff and the page had one
    for 1 of 10 rows tested.

    What it may write, and the order it defers to:
      * the Arabic stadium and the Arabic referee through `set_venue_name`, so a name a better-ranked lane already
        published is not replaced, and the value it does replace stays on the row;
      * a Latin-only name into `<field>_latin` with the same page and read time, never into an Arabic field
        (LATIN_FALLBACK_FIELDS: the Arabic first, the Latin in its own field, the state when there is neither).

    No freshness cap, and that is a decision rather than an omission. The ysscores fill refuses a referee read past
    VALUE_FRESH_HOURS because that read is taken for a fixture that has not been played yet, where the appointment is
    still open. These reads are the other case: all 96 referee targets are finished matches, whose appointment cannot
    change, and the stadium is the value this file already treats as one that does not rot
    (`load_frozen_ys_match_pages`). Every value still carries the game id and the read time, so a reader can re-check
    it at any date.

    Returns (stadium_filled, referee_filled, latin_written).
    """
    if not isinstance(page, dict):
        return 0, 0, 0
    witness = {'source_url': page.get('source_url'), 'read_at_utc': page.get('read_at_utc')}
    if not (witness['source_url'] and witness['read_at_utc']):
        return 0, 0, 0
    label = 'data/venue_referee_365_reads.json'
    stadium_filled = referee_filled = latin_written = 0
    venue = not_a_placeholder(page.get('stadium') or '')
    if venue:
        if ARABIC_RE.search(venue):
            stadium_filled += set_venue_name(rec, 'stadium_ar', venue, '365scores_game', label, witness=witness)
        elif not (rec.get('stadium_ar') or '').strip() and not (rec.get('stadium_latin') or '').strip():
            rec['stadium_latin'] = venue
            rec['stadium_latin_provenance'] = {'source': '365scores_game', 'source_label': label,
                                               'source_url': witness['source_url'],
                                               'read_at_utc': witness['read_at_utc']}
            latin_written += 1
    ref = not_a_placeholder(page.get('referee') or '')
    if ref:
        if ARABIC_RE.search(ref):
            referee_filled += set_venue_name(rec, 'referee_ar', ref, '365scores_game', label, witness=witness)
        elif not (rec.get('referee_ar') or '').strip() and not (rec.get('referee_latin') or '').strip():
            rec['referee_latin'] = ref
            rec['referee_latin_provenance'] = {'source': '365scores_game', 'source_label': label,
                                               'source_url': witness['source_url'],
                                               'read_at_utc': witness['read_at_utc']}
            latin_written += 1
    return stadium_filled, referee_filled, latin_written


def apply_ys_page_referee(rec, page):
    """The referee the fixture's ysscores page states in Arabic, where the row has none of its own.

    Owner 2026-12-12 (parent): «حكم صفحة ys يتسمح له يغذّي المركز — أيوه. بوقت قراءته هو + نفس حد الطزاجة الواحد.
    الحكم اللي جاي من الصفحة مايتكتبش لو عمر قرايته عدّى الحد — وميتكتبش null فوق قيمة موجودة.»

    Measured on the served centre at tip 6b0e159 (806 rows): 164 rows said `named_in_latin_only` and 348 `not_read`
    while a page this build had already read named a referee in Arabic on 29 of them - the card drew an empty
    referee cell on a fixture whose page stated one. The name was refused for a reason that stopped being true on
    2026-12-10: the file used to stamp all 222 pages with one five-day-old time, so a name out of it was a name
    nobody could date. Every page carries its own `read_at_utc` now, and this fill publishes the name with that read
    and only while the read is inside `VALUE_FRESH_HOURS` - the same one threshold the row's own
    `values.referee.value_state` is judged by, so the row cannot say `fresh` about a read this fill refused.

    Three refusals: a name the row already publishes is never replaced (this fills an empty cell and nothing else),
    a read past the threshold is not published at all, and a name with no url or no read time behind it witnesses
    nothing. Returns (filled, refused_stale) so the build can print both by name.
    """
    if not isinstance(page, dict):
        return 0, 0
    held = (rec.get('referee_ar') or '').strip()
    held_prov = rec.get('referee_ar_provenance') or {}
    if held and referee_witnessed(rec) and held_prov.get('name_source') != 'generated':
        # a name with a page and a read time behind it is the row's own and is never replaced. A name with nothing
        # a reader can re-check is not a value this fill may not outrank - the settle below takes it off the row
        # anyway, and leaving it here would block the page's name and then leave the cell empty. Same rule the
        # stadium follows: a generated transliteration is the one thing the page outranks.
        return 0, 0
    name = not_a_placeholder(page.get('referee_ar') or page.get('referee') or '')
    if not name or not ARABIC_RE.search(name):
        return 0, 0
    witness = {'source_url': page.get('source_url') or page.get('read_url'),
               'read_at_utc': page.get('read_at_utc')}
    if not (witness['source_url'] and witness['read_at_utc']):
        return 0, 0
    age = _hours_since(now_utc(), witness['read_at_utc'])
    if age is None or age > VALUE_FRESH_HOURS:
        return 0, 1
    if held and held != name:
        # the words this fill replaced stay on the row with the lane that gave them, the shape a dropped name
        # already leaves behind
        rec['referee_dropped'] = {'reason': 'replaced_by_a_witnessed_read', 'value': held,
                                  'named_by': held_prov.get('source') or 'unrecorded',
                                  'provenance': dict(held_prov)}
    rec['referee_ar'] = name
    rec['referee_ar_provenance'] = {'source': 'ysscores_page',
                                    'source_label': round_source_label(page),
                                    'source_url': witness['source_url'],
                                    'read_at_utc': witness['read_at_utc'], 'name_source': 'source'}
    rec.pop('referee_ar_absent', None)
    return 1, 0


def apply_venue_ref(rec, vr):
    """Stadium and referee in Arabic off the FotMob page, at the strength of a generated transliteration.

    It fills an empty field and may replace a Latin name or its own earlier value; it never overwrites an Arabic
    name another lane read off a page.
    """
    if not vr:
        return 0
    # the row carries the page it was read off and the moment, for the stadium and the referee alike, so both go
    # out with them; `name_source` says whether the Arabic was stated by the page or generated from the Latin name
    page = {'source_url': vr.get('source_url'), 'read_at_utc': vr.get('read_at_utc')}
    n = 0
    n += set_venue_name(rec, 'stadium_ar', vr.get('stadium_ar'), 'venue_ref', 'data/match_venue_ref.json',
                        witness=dict(page, name_source=vr.get('stadium_ar_source')))
    # a referee name built by rule is not published as if a page stated it: the Arabic goes on the row only when a
    # page stated it, and the page's own Latin spelling rides along either way
    _ref_ar = None if vr.get('referee_ar_source') == 'generated' else vr.get('referee_ar')
    n += set_venue_name(rec, 'referee_ar', _ref_ar, 'venue_ref', 'data/match_venue_ref.json',
                        witness=dict(page, name_source=vr.get('referee_ar_source')))
    # the same page's own Latin spelling of the ground, kept so the row has something to draw when the Arabic name
    # is a rule-built transliteration that this pipeline no longer publishes
    n += set_latin_name(rec, 'stadium_latin', vr.get('stadium'), 'venue_ref', 'data/match_venue_ref.json',
                        witness=page)
    n += set_latin_name(rec, 'referee_latin', vr.get('referee'), 'venue_ref', 'data/match_venue_ref.json',
                        witness=page)
    return n


def load_venue_fill():
    """match_key -> the lane's venue row, or {} when the file is not there yet."""
    try:
        with open(VENUE_FILL, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}


def _fill_provenance(rec, field, vf):
    """Name where a filled value came from: the row's own page read when it carries one, else the file itself."""
    key = field + '_provenance'
    prov = vf.get(field[:-3] + '_provenance')
    if isinstance(prov, dict) and prov.get('source'):
        rec[key] = {k: prov[k] for k in ('source', 'source_label', 'source_url', 'read_at_utc') if prov.get(k)}
        # The source's own id for the thing it named, when the read carried one: a referee is identified by the
        # ysscores id the block gives, and a provenance without it cannot be re-checked against the page.
        if prov.get('referee_id_ys'):
            rec[key]['referee_id_ys'] = prov['referee_id_ys']
    else:
        rec.setdefault(key, {'source': 'venue_fill', 'source_label': 'pipeline/venue_fill.json'})


def apply_venue_fill(rec, vf):
    """Stadium and referee from the lane's page read: fills an empty field and never overwrites one.

    2026-12-07: pipeline/venue_fill.json carries the stadium and referee the details lane read off
    each fixture's own page. The rule is one line - fill what is empty, touch nothing that is already there - so a
    value another lane published wins even where this one disagrees, because a wrong stadium on the card is worse
    than a missing one. A Latin string is never written into an Arabic field.

    2026-12-08: the value goes out with its source named - source, source_label, source_url,
    read_at_utc. So a row that already holds this file's own value coming back around has its provenance lifted from
    the file pointer to the page read that produced it; a row holding anybody else's value is left alone entirely.
    """
    if not vf:
        return 0
    n = 0
    for field in ('stadium_ar', 'referee_ar'):
        value = (vf.get(field) or '').strip()
        cur = (rec.get(field) or '').strip()
        if cur:
            if cur == value:
                _fill_provenance(rec, field, vf)
            continue
        if not value or not ARABIC_RE.search(value):
            continue
        rec[field] = value
        _fill_provenance(rec, field, vf)
        n += 1
    return n


# The four things a row can say about its referee. A name with a page and a read time is published; a name nobody
# can re-check comes off the card; and an empty field says which kind of empty it is, because a blank reads as
# "no referee" when the truth is "nobody read one".
REFEREE_REMOVED = 'removed_unwitnessed'
REFEREE_NOT_READ = 'not_read'
# 2026-12-12 (parent): the word said "the page" about a row two or three sources had been read for. The state is
# about every source read for the field, so it names them.
REFEREE_PAGE_HAS_NONE = 'sources_read_none_named_one'
REFEREE_LATIN_ONLY = 'named_in_latin_only'


def referee_witnessed(rec):
    """A referee name is witnessed when the row can say where it came from.

    Two kinds, and the row says which: a spelling a page stated carries the page and the read time, and a spelling a
    person reviewed carries the reviewer and the review date. A name with neither is not witnessed - that is what the
    flat map was, and a count that mixes the two is not a count of names read off a page.
    """
    prov = rec.get('referee_ar_provenance') or {}
    if prov.get('source_url') and prov.get('read_at_utc'):
        return True
    return bool(prov.get('name_ar_source') == 'reviewed_transliteration'
                and prov.get('reviewed_by') and prov.get('reviewed_at'))


def referee_witness_kind(rec):
    """'page' when a page stated the name, 'review' when a person reviewed the spelling, else None."""
    prov = rec.get('referee_ar_provenance') or {}
    if prov.get('source_url') and prov.get('read_at_utc'):
        return 'page'
    if prov.get('name_ar_source') == 'reviewed_transliteration' and prov.get('reviewed_by') and prov.get('reviewed_at'):
        return 'review'
    return None


def _set_absent(rec, field, state):
    ab = rec.get('absent')
    if not isinstance(ab, dict):
        ab = rec['absent'] = {}
    ab[field] = state


def _clear_absent(rec, field):
    ab = rec.get('absent')
    if isinstance(ab, dict) and field in ab:
        ab.pop(field)
        if not ab:
            rec.pop('absent', None)


def referee_page_state(pages):
    """What the pages read for this fixture said about the referee, when the row holds no name.

    Returns named_in_latin_only when a page names a referee and no page names one in Arabic (a Latin name is not a
    name this file may print), sources_read_none_named_one when every source read was read and none of them names one, and not_read when
    no page was read at all.
    """
    read = False
    latin = False
    for p in pages or ():
        if not isinstance(p, dict):
            continue
        read = True
        v = (p.get('referee_ar') or p.get('referee') or '').strip()
        if not v:
            continue
        if ARABIC_RE.search(v):
            # a page names a referee in Arabic and the row is empty: the fill path did not reach this row. It is not
            # a reason to call the field read, so it stays not_read and the build counts the gap.
            return REFEREE_NOT_READ
        latin = True
    if latin:
        return REFEREE_LATIN_ONLY
    return REFEREE_PAGE_HAS_NONE if read else REFEREE_NOT_READ


def settle_referee(rec, pages=()):
    """A referee publishes only with the page it was read off; anything else is a state written on the row.

    . Measured on the served centre at tip 5414d06 (699 rows): 307 rows carried a referee
    and 28 of those carried the page and the read time. 263 carried a label naming a file and nothing a reader could
    re-check, and 16 carried neither - the shape that once put a replaced referee on five cards and could not be
    caught, because nothing on the row said which page the name came from. So a name nobody can re-check is not
    published: it comes off the card, `referee_dropped` keeps the name and the lane that gave it (the same
    `<field>_dropped` record `guard_fields` reads as a justified drop), and `referee_ar_absent` says why.

    The other half of the rule is the blank: an empty referee_ar on its own reads as "this match has no referee".
    So an empty field carries one of three states instead - not_read, sources_read_none_named_one, or named_in_latin_only.

    Returns the state written to referee_ar_absent, or 'witnessed' when the row keeps its name.

    the general rule: `absent` on a match row holds the goals vocabulary and nothing
    else (`not_probed`, `not_played`, `not_read_this_cycle`, `probed_empty`). A referee state is not a goal fact, so
    it gets its own field - the same shape the stadium uses. Writing it into `absent` was the collision that took
    the goals read down in the gate.
    """
    name = (rec.get('referee_ar') or '').strip()
    prov = rec.get('referee_ar_provenance') or {}
    # a row inherited from an earlier build carries the old key: `absent` is the goals map, so the referee state is
    # taken out of it here, not left to be read as a goal fact by anything downstream
    _ab = rec.get('absent')
    if isinstance(_ab, dict) and 'referee' in _ab:
        _ab.pop('referee', None)
        if not _ab:
            rec.pop('absent', None)
    if name and referee_witnessed(rec):
        rec.pop('referee_ar_absent', None)
        rec.pop('referee_dropped', None)
        return 'witnessed'
    if name:
        # The rule that governs this field: a value the centre already publishes is the
        # centre's own, and the details lane fills only what is missing. So a name with no page recorded behind it is
        # not taken off the card - it stays, and the row says the page was never recorded, so a screen can choose not
        # to draw it and nothing downstream has to guess. Measured on the served centre: all 27 names this rule used to
        # remove were the centre's own published values (19 from the channel feed, 7 from 365scores, 1 from a
        # newspaper), and none of them had a page recorded - a gap in the record, not proof the name is wrong.
        kept = dict(prov)
        kept['witness'] = 'none'
        rec['referee_ar_provenance'] = kept
        rec['referee_ar_unwitnessed'] = True
        rec.pop('referee_dropped', None)
        rec.pop('referee_ar_absent', None)
        return 'unwitnessed_kept'
    rec.pop('referee_dropped', None)
    state = referee_page_state(pages)
    rec['referee_ar_absent'] = state
    return state


# The pipeline rule for a name the Arabic record does not hold, and it is one rule for the stadium and the referee
# (parent 2026-12-10, 13:30, after the referee count showed 151 fixtures with a page-witnessed name and no Arabic one):
#   1. the Arabic name is always drawn first when the row has it;
#   2. a name we hold only in Latin goes in its own field (`<field>_latin`) with the page and the read time beside it,
#      so the screen draws it as Latin and nobody mistakes it for an Arabic name;
#   3. a row with neither says which empty it is in its own `<field>_absent` word, never a blank cell - a blank on the
#      television reads "this match has no referee", and the truth is that we do not have the Arabic one.
# The alternative to a Latin name is not a better Arabic name; it is an empty cell. Deciding this once, here, is the
# point: two fields that answer the same question the same way should not be decided twice.
LATIN_FALLBACK_FIELDS = ('stadium', 'referee')

# The three states an empty stadium or round can be in, in the same words the referee uses, plus the one the owner
# named for a name that came off the card. A blank reads as "this match has no stadium"; the truth is one of these.
STADIUM_REMOVED = 'generated_name_not_published'
STADIUM_NOT_PUBLISHED = 'not_published'
STADIUM_NOT_READ = 'not_read'
STADIUM_PAGE_HAS_NONE = 'page_has_no_stadium'
ROUND_NOT_READ = 'not_read'
ROUND_PAGE_HAS_NONE = 'page_has_no_round'
LATIN_ONLY = 'named_in_latin_only'
# the ysscores match page the channel lane reads for the channels, the stadium and the referee, by its own id
YS_PAGE_URL = 'https://www.ysscores.com/ar/match/%s/x'


def load_ys_match_pages():
    """ys match id -> what that fixture's page carried, with the page and the moment it was read.

    Pipeline parent 2026-12-10: this read `ys_match_page.json`, a file with no write site in the repo
    (`scripts/archived_files.py` says so), one `generated_at` for all 222 pages, and five days on it when the move
    was asked for. Every row that took its round or its stadium witness from it carried the same read time
    (`2026-12-06T01:11:48Z` on 104 rows), which is a stamp and not a read: a row that says "read at" has to name the
    moment somebody looked. The lane that looks is `channel_ys_layer.json`, one GET per fixture 62 s apart, and it
    writes each row with its own `url` and `fetched_at`.

    So the index is built from the layer, and three things are taken as the row states them:
      * `url` verbatim. The id in that url is the site's own page id (`/ar/match/85338667/x`) and is not the
        fixture's ids in `match_key` (`ys:165213|ys:1788842`), so a url built from the key opens another match:
        0 of 17 checked match. `YS_PAGE_URL % mid` built exactly that.
      * `fetched_at` as the read time. A row with no read time witnesses nothing and is not an entry.
      * a row the lane's own mapping scored 1.47 or 1.4 is left out: that is the lane saying it is not sure this
        page is this fixture, and a stadium or a referee off the wrong page is worse than none.

    The page dict keeps the keys the centre already reads (`round`, `stadium`, `referee`, `comp`), so no caller
    changes.
    """
    try:
        with open(YS_CHANNEL_LAYER, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for row in (doc.get('matches') or []):
        if not isinstance(row, dict):
            continue
        mid = str(row.get('ys_match_id') or '')
        url = row.get('url')
        at = row.get('fetched_at')
        if not mid or not url or not at:
            continue
        if row.get('match_score') in DOUBTFUL_MATCH_SCORES:
            continue
        page = {'page_id': mid, 'source_url': url, 'read_at_utc': at,
                'round': row.get('round'), 'stadium': row.get('stadium'),
                'referee': row.get('referee'), 'comp': row.get('competition')}
        out[mid] = {k: v for k, v in page.items() if v not in (None, '')}
    return out


def load_frozen_ys_match_pages():
    """The same index built from `ys_match_page.json`, kept for the two fields that do not change.

    Pipeline parent 2026-12-10: the referee comes off the live layer only - it is written after the match and a
    five-day-old stamp on it is a wrong or missing name - but a round and a stadium are the same value whenever they
    were read: «الجولة 16» does not change. So the frozen file is not thrown away in one move; it stands behind the
    two fields that cannot rot, every row it supplies says which read it came from (`round_source`,
    `stadium_source`), and the run counts how many rows still rest on it. When that number reaches zero the file can
    go.

    Pipeline parent 2026-12-10 (15:13): the file carries ONE `generated_at` for all of its pages, and taking that as
    every page's read time made the file's own stamp into a witness. Measured on the build at 2737b7f9 (797 rows):
    189 round cells named `ys_match_page.json#<id> (frozen_…)` with `read_at_utc` = that single stamp and no url, so a
    re-read of one page would have moved the read time of all 222. Each page now carries the read it came from -
    `read_at_utc` and `read_url`, written by `scripts/read_ys_match_pages.py` - and the entry states those, not the
    file's stamp. A page with no read time of its own is not an entry: it witnesses nothing, and the round it would
    have carried comes off the cell with its reason written, which is the rule everywhere else. `page_source` names
    the date of the page's own read, so the row still says which read stands behind it.
    """
    try:
        with open(YS_FROZEN_MATCH_PAGE, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for mid, page in (doc.get('pages') or {}).items():
        if not isinstance(page, dict):
            continue
        at = page.get('read_at_utc')
        if not at:
            continue
        entry = dict(page, page_id=str(mid), read_at_utc=at, page_source='frozen_%s' % str(at)[:10])
        url = page.get('read_url')
        if url:
            entry['source_url'] = url
        out[str(mid)] = entry
    return out


def round_source_label(page):
    """The file and the read behind a round: the live layer, or the frozen copy with the date of its stamp."""
    _src = (page or {}).get('page_source') or 'live'
    if _src == 'live':
        return 'channel_ys_layer.json#%s' % (page or {}).get('page_id')
    return 'ys_match_page.json#%s (%s)' % ((page or {}).get('page_id'), _src)


def _round_words(v):
    """The words of a round with the separators dropped, for asking whether two strings are the same round."""
    return [w for w in ROUND_SEP_RE.sub(' ', v or '').split() if w]


def same_round(a, b):
    """True when two strings say the same round in different punctuation."""
    return bool(_round_words(a)) and _round_words(a) == _round_words(b)


def settle_round(rec, page=None):
    """One shape for the round, and the page the row's round was read off.

    measured on the served centre (tip 5414d06) 40 of its 146 rounds differed from the
    channel lane's own string for the same fixture - «الجولة 14 - مباراة الذهاب» against «الجولة 14 (مباراة الذهاب)» -
    because a row only ever took a round into an empty field and kept the older spelling forever. The owner's reading:
    the difference is formatting, not a data conflict. So the row keeps the words and takes one shape (the same
    `round_shape` the channel feed is shaped with, so there is one rule), the value it replaced stays on the row, and
    `round_note` says the two were the same round. Two strings that do not share their words are not formatted at all:
    they are left as they are and counted, because two different rounds is a question for a person.

    Returns 'named' when the row keeps a round, or the absent state written when it has none.
    """
    cur = (rec.get('round_ar') or '').strip()
    if cur:
        shaped = shape_round(cur)
        if shaped and shaped != cur and same_round(shaped, cur):
            rec['round_ar_previous'] = cur
            rec['round_ar'] = shaped
            rec['round_note'] = 'the same round in one shape: was "%s"' % cur
            cur = shaped
    prov = None
    if page:
        listed = (page.get('round') or '').strip()
        if listed and cur and same_round(listed, cur):
            prov = {'source': 'ys_match_page',
                    'source_label': round_source_label(page),
                    'source_url': page.get('source_url'), 'read_at_utc': page.get('read_at_utc'),
                    'as_listed': listed}
            rec['round_source'] = page.get('page_source') or 'live'
    if cur:
        # 2026-12-16 (parent 11:45 Cairo): a provenance the row already carries is never replaced. This line wrote
        # {'source': 'unrecorded', 'witness': 'none'} whenever no page was passed, so a later pass with no page threw
        # away the witness a fill had just written; round_witnessed then read no read_at_utc and the cell removed the
        # round in the same cycle. Measured on origin/main 68eb9033: 23 rows carry round_ar_previous and a round_note
        # saying the page states this one, with round_ar null and round_ar_provenance absent on all 23.
        # A round whose fill named its file is not 'unrecorded': the default only stands for a round nothing can
        # point at (parent 2026-12-18 16:42 Cairo).
        _src = rec.get('round_source')
        rec['round_ar_provenance'] = prov or rec.get('round_ar_provenance') or (
            {'source': _src, 'source_label': _src, 'witness': 'none'} if _src else
            {'source': 'unrecorded', 'source_label': 'match_center.json', 'witness': 'none'})
        rec.pop('round_ar_absent', None)
        return 'named'
    rec.pop('round_ar_provenance', None)
    read = latin = False
    for p in ([page] if page else []):
        if not isinstance(p, dict):
            continue
        read = True
        v = (p.get('round') or '').strip()
        if not v:
            continue
        if ARABIC_RE.search(v):
            rec['round_ar_absent'] = ROUND_NOT_READ
            return ROUND_NOT_READ
        latin = True
    state = LATIN_ONLY if latin else (ROUND_PAGE_HAS_NONE if read else ROUND_NOT_READ)
    rec['round_ar_absent'] = state
    return state


# The round cell the screen draws, and the reason a row draws none. Same rule as the referee cell: the field holds a
# round a page stated, and a round nobody can re-check comes off the cell with its reason written where it was.
ROUND_NAMED = 'named'
ROUND_ABSENT_REMOVED = 'removed_unwitnessed'


ROUND_SOURCE_EMPTY = ('not_read', 'no_source_id', 'no_data_at_source', 'latin_only', 'removed_unwitnessed')


def _has_a_source_id(rec):
    """Whether this row carries an id a page can be read by: its own field, or the two ids in its match key.

    Measured 2026-12-18 23:09 EET on the centre this pass had just published: 489 rows were written `no_source_id`
    and all 489 carried `ys:<id>|ys:<id>` in their own match_key - the check read `ys_match_id`/`ys_home_team_id`,
    which most rows do not carry as fields. A row whose key names two ysscores ids has an id to read by; the honest
    state for it is `not_read`, not a reason that is not true.
    """
    if rec.get('ys_match_id') or rec.get('ys_home_team_id') or rec.get('ys_away_team_id'):
        return True
    return bool(re.search(r'ys:\d+', str(rec.get('match_key') or '')))


def settle_round_source(rec):
    """Why this row's round cell says what it says, in one closed vocabulary - on every row, empty or not.

    Measured on the served centre 2026-12-18T20:39:12Z (911 rows): `round_ar` was empty on 503 (55.2%), `round_source`
    was present on 911, and it was null on all 503 empty rows and on 221 of the 408 filled ones. A field that exists
    with a null value reads like a field that was measured and found empty; the owner's rule is that no row says a
    source that is not its own, and a state has to be written rather than left silent.

    A row that draws a round keeps the source it was read off (live, the frozen copy with its date, or the lane that
    filled it). A row that draws none says which of the reasons stopped it: the page was never read (`not_read`), the
    row carries no id to read a page by (`no_source_id`), the page was read and printed no round (`no_data_at_source`),
    it printed one in Latin letters only (`latin_only`), or a round arrived with no page behind it and came off the
    cell (`removed_unwitnessed`). `unrecorded` is kept for a round whose own provenance names nothing - it is the
    honest name for that, not a value to fill with a guess.
    """
    if (rec.get('round_ar') or '').strip():
        src = str(rec.get('round_source') or '').strip()
        if src:
            return src
        prov = rec.get('round_ar_provenance') or {}
        rec['round_source'] = str(prov.get('source') or '').strip() or 'unrecorded'
        return rec['round_source']
    state = str(rec.get('round_ar_absent') or '').strip()
    if state == ROUND_ABSENT_REMOVED:
        rec['round_source'] = 'removed_unwitnessed'
    elif state == LATIN_ONLY:
        rec['round_source'] = 'latin_only'
    elif state == ROUND_PAGE_HAS_NONE:
        rec['round_source'] = 'no_data_at_source'
    elif not _has_a_source_id(rec):
        rec['round_source'] = 'no_source_id'
    else:
        rec['round_source'] = ROUND_NOT_READ
    return rec['round_source']


def round_witnessed(rec):
    """A round is witnessed when the row says which page it was read off and when that read happened.

    Pipeline parent 2026-12-10: a round read out of the frozen `ys_match_page.json` has a file and a stamp but no
    url - the file never stored one, and a url built from its page id opens another match (0 of 17 checked) - so a
    witness is the read time plus either the page it was read off or the file it was read through. A round with no
    read time is still not witnessed, which is the case this rule was written for.
    """
    prov = rec.get('round_ar_provenance') or {}
    if not prov.get('read_at_utc'):
        return False
    return bool(prov.get('source_url') or str(prov.get('source_label') or '').startswith('ys_match_page.json'))


def settle_round_line(rec):
    """What the round cell shows: a round a page stated, or a state that takes the cell off the card.

    2026-12-10: measured on the served centre at tip 27f4ea18 (699 rows), `round_ar` carried a round on 146 rows and
    only 69 of them named the page it was read off - the other 77 carried `source: unrecorded, witness: none`, a round
    that arrived in the row and nobody can re-check. The rule here for a field that is not certain is the same one
    the referee cell follows: it comes off the screen and the row says why, because a blank reads "this match has no
    round" when the truth is that no page was recorded.

    So the cell holds a round only when a page stated it. Anything else is taken off the field and kept on the row:
    `round_dropped` holds the words with the lane that gave them (the `<field>_dropped` shape `guard_fields` reads as
    a justified drop). Returns 'named', 'removed_unwitnessed', or the state the row already carried.
    """
    name = (rec.get('round_ar') or '').strip()
    if not name:
        if not rec.get('round_ar_absent'):
            rec['round_ar_absent'] = ROUND_NOT_READ
        return rec['round_ar_absent']
    if round_witnessed(rec):
        rec.pop('round_ar_absent', None)
        held = rec.get('round_dropped')
        if isinstance(held, dict) and (held.get('value') or '').strip() == name:
            # the words this row once dropped are the words it now draws off a page: the drop is superseded, and a
            # kept record would say "no witness" about a value that has one (37 rows did that at 2737b7f9)
            rec.pop('round_dropped', None)
        return ROUND_NAMED
    prov = rec.get('round_ar_provenance') or {}
    held = rec.get('round_dropped') if isinstance(rec.get('round_dropped'), dict) else {}
    if (held.get('value') or '').strip() != name:
        kept = {'reason': ROUND_ABSENT_REMOVED, 'value': name,
                'named_by': prov.get('source') or held.get('named_by') or 'unrecorded'}
        if prov.get('source_label'):
            kept['source_label'] = prov['source_label']
        if prov:
            kept['provenance'] = dict(prov)
        rec['round_dropped'] = kept
    rec['round_ar'] = None
    rec.pop('round_ar_provenance', None)
    rec['round_ar_absent'] = ROUND_ABSENT_REMOVED
    return ROUND_ABSENT_REMOVED


# The two labels that say which page read stands behind a cell, and the row they sit on. A label is this run's
# judgement, never a property of the row.
PAGE_READ_LABELS = ('round_source', 'stadium_source')


def clear_page_labels(rec):
    """Start the pass with no page label on the row, so a label can only describe a judgement this run made.

    Pipeline parent 2026-12-10 (15:21): a row the build does not judge again keeps the label of an older build, and
    the label then names a read that never happened for that row - the same defect as a state word standing in for
    evidence, one field over. Measured on the build at 2737b7f9 (797 rows): 10 `stadium_source` rows and 1
    `round_source` row named `frozen_2026-12-06` while every one of the 222 pages in the file was read on
    2026-12-10. `stadium_source` holds 13 values on that file and 10 of them were wrong, so the wrong ones were the
    whole bad part of the field, not a sample.

    Cleared here; the lanes that judge the cell this run (settle_round, apply_ys_page_round, apply_filgoal_round,
    and the stadium judgement below) write it back with the page they used. Returns the labels it removed.
    """
    gone = []
    for field in PAGE_READ_LABELS:
        if field in rec:
            rec.pop(field)
            gone.append(field)
    return gone


# The two coach cells on the centre row. Until 2026-12-10 the row had no coach field at all: the names were built by
# the details lane into match_details/*.json under coaches.home / coaches.away, and a screen drawing the centre could
# never find one. Measured on the served centre at tip 28c16cfa (699 rows, 1398 sides): 422 sides carried a coach with
# the page and the read time behind the name, 527 said `not_published`, 121 said `missing`, and 328 had never been read.
COACH_FIELDS = (('home', 'coach_home_ar'), ('away', 'coach_away_ar'))


def load_match_details_coaches():
    """match_key -> the two coaches the details lane read, each with the page and the read time behind the name."""
    out = {}
    try:
        names = sorted(os.listdir(MATCH_DETAILS_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(MATCH_DETAILS_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        k = d.get('match_key')
        c = d.get('coaches')
        if not k or not isinstance(c, dict):
            continue
        sides = {}
        for side, _field in COACH_FIELDS:
            one = c.get(side) if isinstance(c.get(side), dict) else {}
            pv = (one.get('provenance') or {}).get('name_ar') or {}
            _src = one.get('name_ar_source')
            _name = (one.get('name_ar') or '').strip() or None
            _absent = one.get('name_ar_absent')
            if _src != 'source':
                # only a name a page stated is carried. The details row's own marker says what it found instead:
                # `missing` when the page was read and named nobody, `not_published` when the name it had was not
                # one this file prints (built by rule).
                _name = None
                if not _absent and _src == 'missing':
                    _absent = 'missing'
                if not _absent and _src == 'generated':
                    _absent = 'not_published'
            sides[side] = {'name_ar': _name,
                           'name_ar_source': _src,
                           'absent': _absent,
                           'source_url': pv.get('source_url'), 'read_at_utc': pv.get('read_at_utc'),
                           'source': pv.get('source'),
                           'source_label': 'match_details/%s' % fn}
        out[k] = sides
    return out


def coach_witnessed(rec, field):
    """A coach name is witnessed when the row says which page it was read off and when that read happened."""
    prov = rec.get(field + '_provenance') or {}
    return bool(prov.get('source_url') and prov.get('read_at_utc'))


def apply_details_coaches(rec, dc):
    """Both coaches the details lane read off a page, where the row has none of its own.

    Only a name the details row says a page stated, and only with the page and the read time recorded beside it: the
    settle below would take an unbacked name off the cell again, so it is never carried in the first place.
    """
    n = 0
    for side, field in COACH_FIELDS:
        one = (dc or {}).get(side) or {}
        if (rec.get(field) or '').strip():
            continue
        name = one.get('name_ar')
        if not name or one.get('name_ar_source') != 'source' or not ARABIC_RE.search(name):
            continue
        if not (one.get('source_url') and one.get('read_at_utc')):
            continue
        rec[field] = name
        rec[field + '_provenance'] = {'source': 'match_details', 'source_label': one.get('source_label'),
                                      'source_url': one['source_url'], 'read_at_utc': one['read_at_utc']}
        rec.pop(field + '_absent', None)
        n += 1
    return n


# 2026-12-12: the lane reads a fixture's commentator page inside a 7-day horizon (the furthest lead that ever
# carried a name was 7.1 days; 2 of 326 fixtures beyond 7 days carried one; 0 of 244 beyond 14 days did). Outside
# it, `beyond_source_horizon` is the honest word, and it is derived from the kickoff on every build.
COMMENTATOR_HORIZON_DAYS = 7


# A field that names a language is not a name. Measured on the centre at 16:31:45Z: `commentator_ar` held
# «تعليق انجليزي» on one row - a description of the broadcast, printed in the slot where a person's name goes, so
# the card read "commentator: English commentary". The value is a finding worth keeping, in the field that says what
# it is; the name field goes empty and the row says no Arabic commentator was listed.
COMMENTATOR_LANGUAGE_WORDS = ('تعليق انجليزي', 'تعليق إنجليزي', 'تعليق انجل', 'تعليق عربي', 'بدون تعليق',
                              'لا يوجد معلق', 'غير معروف', 'english commentary', 'arabic commentary')


def a_language_is_not_a_name(rec):
    """Move a language description out of the name field. Returns 1 when the row changed."""
    value = str(rec.get('commentator_ar') or '').strip()
    if not value:
        return 0
    low = value.lower()
    if not any(w in low for w in COMMENTATOR_LANGUAGE_WORDS):
        return 0
    rec['commentator_language_note'] = value
    rec['commentator_ar'] = None
    # 2026-12-13 (parent): "announced + اسم فاضي = حالة مستحيلة". The state was written only when the row carried
    # no state at all, so a row that had been called `announced` - because the language sat in the name field and
    # looked like a name - kept saying `announced` after the name left the field. Measured on the served file: one
    # row, `2026-12-10|17:45|ys:9754|ys:9885`. A step that edits a field edits the state that describes it in the
    # same step: nobody is listed, and the page that printed the language printed no person's name. `not_listed`
    # is the word this row's own expiry had already recorded in `state_expired`.
    was = str(rec.get('commentator_state') or '').strip()
    if was and was != 'not_listed' and not str(rec.get('commentator_state_was') or '').strip():
        rec['commentator_state_was'] = was
    rec['commentator_state'] = 'not_listed'
    if str(rec.get('commentator_page_state') or '').strip() == 'page_printed_the_name':
        # the page did print something in the name slot; it was a language, so it printed no person. Same
        # derivation `settle_commentator_page_state` uses for a row with no name, so one fact keeps one word.
        rec['commentator_page_state'] = (
            'page_read_no_name'
            if str(rec.get('commentator_read_at_utc') or rec.get('read_at_utc') or '').strip()
            else 'never_attempted')
    rec['commentator_name_refused'] = ('the source named a language, not a person: kept in '
                                       'commentator_language_note, removed from the name field')
    return 1


def _outside_commentator_horizon(rec, now=None):
    """Whether this fixture's kickoff is further out than the horizon the commentator lane reads."""
    k = str((rec or {}).get('kickoff_utc') or '')
    if len(k) < 19:
        return False
    try:
        when = dt.datetime.strptime(k[:19], '%Y-%m-%dT%H:%M:%S')
        at = dt.datetime.strptime(str(now or now_utc())[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return False
    return (when - at) > dt.timedelta(days=COMMENTATOR_HORIZON_DAYS)


def settle_coach_line(rec, dc):
    """What each coach cell shows: a name a page stated, or a state that says why there is none.

    Same rule as the referee and the round: a name nobody can re-check comes off the cell and stays on the row in
    `<field>_dropped`. A side the details lane never read says `not_read`; a side it marked `missing` or
    `not_published` keeps that word, because those are different answers about different matches.
    """
    states = {}
    for side, field in COACH_FIELDS:
        name = (rec.get(field) or '').strip()
        if name and coach_witnessed(rec, field):
            rec.pop(field + '_absent', None)
            states[side] = 'named'
            continue
        if name:
            prov = rec.get(field + '_provenance') or {}
            rec[field + '_dropped'] = {'reason': REFEREE_ABSENT_REMOVED, 'value': name,
                                       'named_by': prov.get('source') or 'unrecorded',
                                       'provenance': dict(prov)}
            rec[field] = None
            rec.pop(field + '_provenance', None)
            rec[field + '_absent'] = REFEREE_ABSENT_REMOVED
            states[side] = REFEREE_ABSENT_REMOVED
            continue
        one = (dc or {}).get(side) or {}
        if one.get('absent'):
            state = one['absent']
        elif one.get('name_ar'):
            state = REFEREE_ABSENT_REMOVED
        else:
            state = 'not_read'
        rec[field + '_absent'] = state
        states[side] = state
    return states
def split_filgoal_stage(header):
    """The stage out of a filgoal page header: 'الدوري السعودي للمحترفين - الأسبوع 14' -> 'الأسبوع 14'.

    2026-12-10: the header names the competition and the stage in one string, and the row already carries the
    competition, so a header written whole would read «الدوري السعودي للمحترفين - الأسبوع 14» above a row that says the
    same competition. The stage is what follows the first ' - '. A header whose stage holds another ' - ' is not split
    at all: where the dash belongs is then a guess, and a guessed header is worse than no header.
    """
    parts = [p.strip() for p in (header or '').split(' - ')]
    if len(parts) < 2:
        return None
    stage = ' - '.join(parts[1:])
    if ' - ' in stage:
        return None
    return stage or None


def load_filgoal_rounds():
    """match_key -> the stage the filgoal match page named, with the page and the moment it was read.

    2026-12-10: measured on the served centre at tip 69416483 (699 rows), `round_ar` named a round on 69 rows and the
    filgoal match pages held a stage for 264 rows, 244 of them on rows that drew no round at all - including 10 of the
    36 Conference League fixtures and 8 of the 18 Europa League ones, where the channel lane has no round and the
    ysscores page is not read. The page, its URL and the read time travel with the stage, so a filled row can be
    re-checked exactly like a row the channel lane gave the round to.

    Returns (rounds, ambiguous): `ambiguous` counts headers whose stage could not be separated from the competition.
    """
    try:
        with open(FILGOAL_PAGES, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}, 0
    out, ambiguous = {}, 0
    for k, p in (doc.get('matches') or {}).items():
        if not isinstance(p, dict):
            continue
        header = (p.get('competition_round_ar') or '').strip()
        if not header:
            continue
        stage = split_filgoal_stage(header)
        if not stage or not ARABIC_RE.search(stage):
            ambiguous += 1
            continue
        if not (p.get('source_url') and p.get('read_at_utc')):
            continue
        out[str(k)] = {'stage': stage, 'as_listed': header, 'source_url': p.get('source_url'),
                       'read_at_utc': p.get('read_at_utc'),
                       'source_label': 'data/filgoal_match_pages.json#%s' % (p.get('filgoal_match_id') or k)}
    return out, ambiguous


def apply_ys_page_round(rec, page):
    """The round the ysscores page states, where the row has none of its own.

    The page and the run stamp travel with the round exactly as `settle_round` writes them for a row that already held
    it, so a filled row is held to the same rule as any other: a reader can open the page and re-check the words.
    """
    if not isinstance(page, dict):
        return 0
    cur = (rec.get('round_ar') or '').strip()
    if cur and round_witnessed(rec):
        return 0
    listed = (page.get('round') or '').strip()
    if not listed or not ARABIC_RE.search(listed):
        return 0
    if not (page.get('read_at_utc') and (page.get('source_url')
                                        or str(page.get('page_source') or '').startswith('frozen'))):
        return 0
    if cur:
        # the row carried a round with no page behind it: the page states one, so the page's words replace it and the
        # words it replaced stay on the row. Repair before removal - a round the cell was about to drop is the one
        # case where a fill may write over a value.
        rec['round_ar_previous'] = cur
        rec['round_note'] = 'the row carried "%s" with no page behind it; the page states this one' % cur
    rec['round_ar'] = shape_round(listed) or listed
    rec['round_ar_provenance'] = {'source': 'ys_match_page',
                                  'source_label': round_source_label(page),
                                  'source_url': page.get('source_url'),
                                  'read_at_utc': page.get('read_at_utc'), 'as_listed': listed}
    rec['round_source'] = page.get('page_source') or 'live'
    rec.pop('round_ar_absent', None)
    return 1


def apply_filgoal_round(rec, fr):
    """The stage the filgoal page named, where the row still has no round.

    Fills an empty field and never replaces a round the centre already publishes.
    """
    if not fr:
        return 0
    cur = (rec.get('round_ar') or '').strip()
    if cur and round_witnessed(rec):
        return 0
    if cur:
        rec['round_ar_previous'] = cur
        rec['round_note'] = 'the row carried "%s" with no page behind it; the page states this one' % cur
    rec['round_ar'] = shape_round(fr['stage']) or fr['stage']
    rec['round_ar_provenance'] = {'source': 'filgoal_match_page', 'source_label': fr['source_label'],
                                  'source_url': fr['source_url'], 'read_at_utc': fr['read_at_utc'],
                                  'as_listed': fr['as_listed']}
    rec.pop('round_ar_absent', None)
    return 1


def stadium_latin_alternative(rec, dv=None):
    """The Latin name the screen can print where the Arabic came off, when it is on the row the screen draws.

    the rule this exists for: a centre row may not carry an empty stadium line while a
    Latin alternative is available - a generated name is better than a blank, and the screen prints the Latin when the
    Arabic is not there. The owner's second rule, same day: this patch must not depend on another lane landing first.
    A Latin name that only sits in match_details is not on the row the screen draws, so it does not count as an
    alternative here: until the row itself carries the Latin, the generated name stays and says it was built by rule.
    """
    for k in ('stadium_latin', 'stadium'):
        v = (rec.get(k) or '').strip()
        if v:
            return {'where': 'row', 'field': k, 'value': v}
    return None


def settle_stadium(rec, pages=(), latin=None):
    """A stadium name publishes only when the row can say how it got it, and a rule-built Arabic name never does.

    `stadium_ar_provenance.source == "venue_ref"` with the name built by rule
    (`name_source: generated`) is a transliteration of the Latin name, not a name a page stated, and the row already
    carries the Latin. The name comes off the card, `stadium_dropped` keeps it and the lane that gave it for the
    record, and `stadium_ar_absent: "not_published"` stands where it was - the cell reads "not published" instead of
    empty, because a blank reads as "this match has no stadium".

    The same rule for a blank as the referee's: not_read, page_has_no_stadium, or named_in_latin_only.

    Returns 'named' or the state written to stadium_ar_absent.
    """
    name = (rec.get('stadium_ar') or '').strip()
    prov = rec.get('stadium_ar_provenance') or {}
    # derived at write time, never carried: this marker describes the build that wrote it, so a row that no longer
    # holds a generated name cannot keep the marker an earlier build left behind (2026-12-10, parent)
    rec.pop('stadium_generated_kept', None)
    if name and prov.get('name_source') == 'generated':
        if not latin:
            # a generated name is better than an empty stadium line: the row keeps the name, the row says the Arabic
            # was built by rule and that nothing Latin stands in the cell if it comes off
            rec['stadium_generated_kept'] = 'no_latin_on_the_row'
            rec.pop('stadium_ar_absent', None)
            rec.pop('stadium_dropped', None)  # a drop from an earlier build does not describe this row any more
            return 'named'
        dropped = {'reason': STADIUM_REMOVED, 'value': name,
                   'named_by': prov.get('source') or 'unrecorded', 'name_source': 'generated',
                   'latin_alternative': latin}
        if prov.get('source_label'):
            dropped['source_label'] = prov['source_label']
        if prov:
            dropped['provenance'] = dict(prov)
        rec['stadium_dropped'] = dropped
        rec['stadium_ar'] = None
        rec.pop('stadium_ar_provenance', None)
        rec['stadium_ar_absent'] = STADIUM_NOT_PUBLISHED
        return STADIUM_NOT_PUBLISHED
    if name:
        if not isinstance(rec.get('stadium_ar_provenance'), dict):
            # a name with no owner at all: the row says so rather than leaving the question unasked
            rec['stadium_ar_provenance'] = {'source': 'unrecorded'}
        elif not prov.get('name_source'):
            # the lane that wrote it does not say whether the page stated the Arabic or it was built from the Latin.
            # It stays on the card and the row says the question is open, so it can be counted and closed later.
            prov['name_source'] = 'unrecorded'
            rec['stadium_ar_provenance'] = prov
        # a name the row holds now is not a name that came off the card: a drop recorded by an earlier build does not
        # outlive the lane that refilled the field from a page
        rec.pop('stadium_dropped', None)
        rec.pop('stadium_ar_absent', None)
        rec.pop('stadium_generated_kept', None)
        return 'named'
    rec.pop('stadium_dropped', None)
    read = latin = False
    for p in pages or ():
        if not isinstance(p, dict):
            continue
        read = True
        v = (p.get('stadium_ar') or p.get('stadium') or '').strip()
        if not v:
            continue
        if ARABIC_RE.search(v):
            rec['stadium_ar_absent'] = STADIUM_NOT_READ
            return STADIUM_NOT_READ
        latin = True
    state = LATIN_ONLY if latin else (STADIUM_PAGE_HAS_NONE if read else STADIUM_NOT_READ)
    rec['stadium_ar_absent'] = state
    return state


REFEREE_REASON_BY_STATE = {
    REFEREE_NOT_READ: 'no_source',
    REFEREE_LATIN_ONLY: 'no_source',
    'sources_read_none_named_one': 'no_source',
    # the two states below are defined further down the file; the values are the contract either way
    'removed_unwitnessed': 'name_not_witnessed',
    'removed_generated': 'name_generated_not_published',
}
STADIUM_REASON_BY_STATE = {
    STADIUM_NOT_READ: 'no_source',
    STADIUM_PAGE_HAS_NONE: 'source_has_no_name',
    LATIN_ONLY: 'arabic_name_not_published',
    STADIUM_NOT_PUBLISHED: 'not_published',
}


def settle_absent_reasons(rows, quiet=False):
    """Every absent field carries a reason. A blank reason reads as "nobody knows" when the truth is "not yet".

    Owner 2026-12-13 (parent): measured on the served centre, 394 of the 504 rows with `referee_ar_absent` had no
    `referee_ar_absent_reason` at all, and all 111 rows with `stadium_ar_absent` carried none. The state said what
    the cell shows and nothing said why, so "the referee has not been appointed yet" and "no source has it" were
    one blank to every reader - including the owner, whose complaint was that the match information is missing the
    referee and the coaches.

    A future fixture's referee is not a gap: an appointment lands 24-48 hours before kickoff, and measured on the
    ten soonest upcoming rows with no referee, 365scores had one for 1 of 10. So a `not_read` state on a match that
    has not started is `not_appointed_yet`, and the same state on a match that has finished is `no_source`. The
    reason is written only where it is missing: a reason a lane already wrote is a decision and is left alone.
    """
    looked = filled = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        if rec.get('referee_ar_absent'):
            looked += 1
            if not rec.get('referee_ar_absent_reason'):
                state = str(rec.get('referee_ar_absent'))
                reason = REFEREE_REASON_BY_STATE.get(state, 'no_source')
                if state == REFEREE_NOT_READ and str(rec.get('status') or '') != 'finished':
                    reason = 'not_appointed_yet'
                rec['referee_ar_absent_reason'] = reason
                filled += 1
        if rec.get('stadium_ar_absent'):
            looked += 1
            if not rec.get('stadium_ar_absent_reason'):
                rec['stadium_ar_absent_reason'] = STADIUM_REASON_BY_STATE.get(
                    str(rec.get('stadium_ar_absent')), 'no_source')
                filled += 1
    if not quiet:
        print('absent reasons: looked at %d absent field(s) · wrote a reason on %d · %d already carried one'
              % (looked, filled, looked - filled))
    return filled


def rows_with_a_value_and_a_reason(rows):
    """{field: [match_key, ...]} for every row whose field has a value AND the reason it was absent.

    Owner 2026-12-18 (parent 02:11 Cairo): the two fields contradict each other on the served centre - `referee_ar`
    filled on 363 rows with `referee_ar_absent_reason` still on 103 of them, `stadium_ar` filled on 773 with the reason
    still on 76 - and every coverage counter that reads these fields counted a gap the file had already closed.
    """
    out = {}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        for key in list(rec):
            if not key.endswith('_absent_reason'):
                continue
            field = key[:-len('_absent_reason')]
            if rec.get(field) in (None, '', [], {}):
                continue
            out.setdefault(field, []).append(rec.get('match_key'))
    return out


def state_every_row(rows):
    """Every row says what it knows about its channel and its commentator, or why it knows nothing.

    Owner 2026-12-19 (parent 09:18 EET): the centre was silent on a row with no channel - `channel_ar: null`,
    `commentator: null`, no state - and silence is an absence with no reason, which the dictionary contract forbids.
    The value is `absent`, not `source_page_has_no_field`: `source_page_has_no_field` is a MEASUREMENT, it means
    match_channels read the page and the field was not there. A centre row that carries no channel never had a page
    read for it, so publishing that word would claim a read that did not happen. Two different facts, two words.
    """
    filled = {'channel': 0, 'commentator': 0}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        if not str(rec.get('channel_ar') or '').strip() and not str(rec.get('channel_state') or '').strip():
            rec['channel_state'] = 'absent'
            rec['channel_absent_reason'] = ('no channel is carried on this row in the centre, so no source page '
                                            'was read for its channel')
            filled['channel'] += 1
        if (not str(rec.get('commentator_ar') or '').strip()
                and not str(rec.get('commentator_state') or '').strip()):
            rec['commentator_state'] = 'absent'
            rec['commentator_absent_reason'] = ('no commentator is carried on this row in the centre, so no source '
                                                'page was read for it')
            filled['commentator'] += 1
    print('states written for rows that carried none: channel %d, commentator %d (absent with a reason; a page that '
          'was read and had no field is source_page_has_no_field, which only match_channels can say)'
          % (filled['channel'], filled['commentator']))
    return filled


def clear_the_reason_the_value_answered(rows, quiet=False):
    """A field that carries a value may not also carry the reason it was absent.

    The reason is written by whichever pass found nothing and the value by a later pass that found it, and nothing
    removed the reason - so the file said "no source has this referee" about a row whose referee is published. The
    provenance is a different field and is already written (`referee_ar_provenance`, `stadium_ar_provenance`, each
    with its own source and URL), so the stale reason is not a second meaning: it is the first meaning, left behind.
    Where a value exists, the reason, the absent state and the absent note go in the same write.
    """
    cleared = {}
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        for key in [k for k in rec if k.endswith('_absent_reason')]:
            field = key[:-len('_absent_reason')]
            if rec.get(field) in (None, '', [], {}):
                continue
            rec.pop(key, None)
            rec.pop(field + '_absent', None)
            rec.pop(field + '_absent_note', None)
            cleared[field] = cleared.get(field, 0) + 1
    left = rows_with_a_value_and_a_reason(rows)
    ABSENT_REASON.update(cleared=sum(cleared.values()), fields=dict(sorted(cleared.items())),
                         remaining=sum(len(v) for v in left.values()),
                         remaining_keys=sorted({k for v in left.values() for k in v})[:5])
    if not quiet:
        print('absent reasons: cleared %d reason(s) left on a field that carries a value%s · %d row(s) still carry both'
              % (sum(cleared.values()),
                 '' if not cleared else ' (' + ', '.join('%s %d' % kv for kv in sorted(cleared.items())) + ')',
                 ABSENT_REASON['remaining']))
    return cleared


def _player_names(d):
    """Every name the details file gives a player, folded, for the guard that keeps a player out of the stadium."""
    out = set()
    for side in ('home', 'away'):
        for p in (((d.get('players') or {}).get(side) or {}).get('stars') or []):
            if not isinstance(p, dict):
                continue
            for k in ('name_ar', 'name_ar_generated', 'name_latin'):
                v = (p.get(k) or '').strip()
                if v:
                    out.add(v.casefold())
    return out


def load_match_details_venues():
    """match_key -> the venue the details lane read for it, only when a page stated the Arabic.

    measured on the served centre (tip 5414d06) 498 rows carried no stadium and 299 of them
    had a page-stated Arabic name in match_details, read by the details lane off filgoal and the ysscores page. The
    centre never reached it. Only a name that row says was stated (`name_ar_source: source`) is carried, and it
    travels with the page it was read off, so the centre's cell holds a name a reader can re-check - never the
    rule-built transliteration this build takes off the card.
    """
    out = {}
    try:
        names = sorted(os.listdir(MATCH_DETAILS_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(MATCH_DETAILS_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        v = d.get('venue') or {}
        k = d.get('match_key')
        if not k:
            continue
        stated = v.get('name_ar_source') == 'source' and bool((v.get('name_ar') or '').strip())
        latin = (v.get('name_latin') or '').strip() or None
        # The details lane's venue field has carried a player's name once (a served row
        # printed «موديبو كيتا» where the stadium goes), so a name the same file gives a player is not a stadium here.
        # The guard sits on the carry only: a stadium the centre already publishes never passes through this path.
        if stated or latin:
            _players = _player_names(d)
            if stated and v['name_ar'].strip().casefold() in _players:
                stated = False
            if latin and latin.casefold() in _players:
                latin = None
        # the Latin name is a fact of its own: a row whose Arabic the details lane did not get from a page still has
        # a Latin name the screen can print, and the rule that takes a generated Arabic off the card needs to see it
        if not stated and not latin:
            continue
        pv = (v.get('provenance') or {}).get('name_ar') or {}
        out[k] = {'stadium_ar': v['name_ar'].strip() if stated else None,
                  'source_url': pv.get('source_url') if stated else None,
                  'read_at_utc': pv.get('read_at_utc') if stated else None,
                  'source_label': 'match_details/%s' % fn, 'name_latin': latin}
    return out


def apply_details_venue(rec, dv):
    """The stadium the details lane read off a page, where the centre has none of its own."""
    if not dv:
        return 0
    return set_venue_name(rec, 'stadium_ar', dv.get('stadium_ar'), 'match_details', dv.get('source_label'),
                          witness={'source_url': dv.get('source_url'), 'read_at_utc': dv.get('read_at_utc'),
                                   'name_source': 'source'})


def load_match_details_referees():
    """match_key -> the referee the details lane read for it, only when a page stated the Arabic and the page is kept.

    2026-12-10: measured on the served centre at tip 527f5b4b, 508 rows carried no referee and 16 of them had a
    page-stated Arabic referee in match_details the centre never reached (5 of the 16 Egyptian: two in the Egyptian
    league, three in the Egyptian League Cup). The details row says where the name came from per field
    (`provenance.name_ar.source_url` + `read_at_utc`), and that is the only shape carried here: a name whose details
    row records no page is not filled at all, because the centre would only take it off the card again.
    """
    out = {}
    try:
        names = sorted(os.listdir(MATCH_DETAILS_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(MATCH_DETAILS_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        k = d.get('match_key')
        r = d.get('referee') or {}
        if not k or not isinstance(r, dict):
            continue
        if r.get('name_ar_source') != 'source':
            continue
        ar = (r.get('name_ar') or '').strip()
        if not ar:
            continue
        pv = (r.get('provenance') or {}).get('name_ar') or {}
        if not (pv.get('source_url') and pv.get('read_at_utc')):
            continue
        out[k] = {'referee_ar': ar, 'source_url': pv.get('source_url'), 'read_at_utc': pv.get('read_at_utc'),
                  'source_label': 'match_details/%s' % fn}
    return out


def load_match_details_referee_unread():
    """match_key -> the sources the details lane records as never read for that fixture's referee.

    A state that says "no source named one" is only true when every source was read. The details row records which
    ones were not (`coverage.referee.not_read`), and a row with one of those carries `not_read` instead - the gap is
    ours, and saying "none named one" would blame the sources for it.
    """
    out = set()
    try:
        names = sorted(os.listdir(MATCH_DETAILS_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(MATCH_DETAILS_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        k = d.get('match_key')
        cov = (d.get('coverage') or {}).get('referee') or {}
        if k and (cov.get('not_read') or []):
            out.add(k)
    return out


def apply_details_referee(rec, dr):
    """The referee the details lane read off a page, where the centre has none of its own.

    Fills an empty field and never replaces a name the centre already publishes; the page and the read time travel
    with the name, so the row can be re-checked and `settle_referee` keeps it.
    """
    if not dr:
        return 0
    if (rec.get('referee_ar') or '').strip():
        # a name the centre already publishes is the centre's own: this carry fills an empty field and nothing else,
        # whatever rank the lane that gave it has. Measured while wiring this: without the guard, two rows carrying a
        # name from a lane the rank table does not list were overwritten by the details lane.
        return 0
    return set_venue_name(rec, 'referee_ar', dr.get('referee_ar'), 'match_details', dr.get('source_label'),
                          witness={'source_url': dr.get('source_url'), 'read_at_utc': dr.get('read_at_utc'),
                                   'name_source': 'source'})


def apply_details_referee_latin(rec, dr):
    """The Latin spelling of the referee, where the row has no Arabic name and no Latin one of its own.

    The rule is LATIN_FALLBACK_FIELDS above: the Arabic first, the Latin in its own field with the page behind it, and
    a row with neither says so. This carries only the middle case - a row that already shows an Arabic referee needs
    nothing from here, and a Latin name the row already holds is the row's own, so it is never replaced.
    """
    if not dr:
        return 0
    if (rec.get('referee_ar') or '').strip():
        return 0
    if (rec.get('referee_latin') or '').strip():
        return 0
    latin = (dr.get('name_latin') or '').strip()
    if not latin or not (dr.get('source_url') and dr.get('read_at_utc')):
        return 0
    rec['referee_latin'] = latin
    rec['referee_latin_provenance'] = {'source': 'match_details', 'source_label': dr.get('source_label'),
                                       'source_url': dr.get('source_url'), 'read_at_utc': dr.get('read_at_utc')}
    return 1


def load_match_details_referee_latin():
    """match_key -> the Latin referee a page stated, with the page and the read time behind it.

    Separate from load_match_details_referees, which carries only a source-stated Arabic name: the Latin spelling is
    not a substitute for the Arabic one, it is the other half of LATIN_FALLBACK_FIELDS.
    """
    out = {}
    try:
        names = sorted(os.listdir(MATCH_DETAILS_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(MATCH_DETAILS_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        k = d.get('match_key')
        r = d.get('referee') or {}
        if not k or not isinstance(r, dict):
            continue
        latin = (r.get('name_latin') or '').strip()
        pv = (r.get('provenance') or {}).get('name_latin') or {}
        if not latin or not (pv.get('source_url') and pv.get('read_at_utc')):
            continue
        out[k] = {'name_latin': latin, 'source_url': pv.get('source_url'), 'read_at_utc': pv.get('read_at_utc'),
                  'source_label': 'match_details/%s' % fn}
    return out


def annotate_competition_provenance(rec, ch=None, page=None):
    """Where the competition name on the row came from, so the label is not a value with no owner.

    The name itself is decided by competition_display and, after it, by the one name his own list publishes; this
    only records the file the row's label arrived in and the page that listed the same competition, when one was read.
    """
    name = (rec.get('competition_ar') or '').strip()
    if not name:
        return 'none'
    listed = ((ch or {}).get('competition') or '').strip()
    if listed:
        prov = {'source': 'match_channels', 'source_label': 'match_channels.json', 'as_listed': listed}
    else:
        prov = {'source': 'carried_forward', 'source_label': 'match_center.json'}
    if page:
        pl = (page.get('comp') or '').strip()
        if pl:
            prov['page_listed'] = pl
            prov['page_source_url'] = page.get('source_url')
            prov['page_read_at_utc'] = page.get('read_at_utc')
    # a row renamed to the name his list publishes in an earlier build carries the label it replaced, and the label it
    # prints now is his list's name for the competition. Rebuilt every build, so the record does not depend on the
    # build that first made the move.
    if rec.get('competition_ar_renamed_from'):
        prov['display_name_from'] = 'competition_standings.json#his_list_name'
        prov['renamed_from'] = rec['competition_ar_renamed_from']
    rec['competition_ar_provenance'] = prov
    return prov['source']


def drop_generated_referee(rec):
    """A referee name built by rule comes off the card, and the row says so where the name was.

    A transliteration of the Latin name is not a name a page stated, and the referee field is read as a fact about who
    takes the match, so a reader can build on it. The row's own provenance says which kind of name it holds
    (`name_source: generated`); where it does, the name comes off, `referee_dropped` keeps it with that reason (the
    shape `guard_fields` reads as a justified drop), `referee_ar_absent: not_published` stands where it was so the cell
    does not read as "this match has no referee", and `referee_latin` carries the page's own spelling so the card still
    has a name to print.

    A row with no Latin alternative keeps its name and says on the row that the Arabic was built by rule: an empty
    referee line is worse than a transliteration that is labelled.

    Runs after `settle_referee`, which clears `referee_dropped` on a row whose field is empty - the record of a drop
    belongs on a row that has no name, and that is the state this leaves behind.

    Returns 1 when the row lost a name.
    """
    name = (rec.get('referee_ar') or '').strip()
    prov = rec.get('referee_ar_provenance') or {}
    if not name or prov.get('name_source') != 'generated':
        return 0
    latin = (rec.get('referee_latin') or '').strip()
    if not latin:
        rec['referee_generated_kept'] = 'no_latin_on_the_row'
        return 0
    dropped = {'reason': 'generated_name_not_published', 'value': name,
               'named_by': prov.get('source') or 'unrecorded', 'name_source': 'generated',
               'latin_alternative': {'where': 'row', 'field': 'referee_latin', 'value': latin}}
    if prov.get('source_label'):
        dropped['source_label'] = prov['source_label']
    if prov:
        dropped['provenance'] = dict(prov)
    rec['referee_dropped'] = dropped
    rec['referee_ar'] = None
    rec.pop('referee_ar_provenance', None)
    rec['referee_ar_absent'] = 'not_published'
    rec.pop('referee_generated_kept', None)
    return 1


# The referee cell the screen draws, and the reasons a row draws none. The field is the one the app already reads,
# `referee_ar`; a row that has no name to show says why in `referee_ar_absent` (the same `<field>_absent` shape the
# stadium and the round use), so the cell comes off the card instead of reading as "this match has no referee".
REFEREE_NAMED = 'named'
REFEREE_ABSENT_REMOVED = 'removed_unwitnessed'
REFEREE_ABSENT_GENERATED = 'removed_generated'


def settle_referee_line(rec):
    """What the referee cell shows: a name a page stated, or a state that takes the cell off the card.

    2026-12-10: measured on the served centre at tip 527f5b4b (699 rows), `referee_ar` carried a name on 191 rows -
    164 with the page and the read time behind it, 27 with nothing a reader could re-check - and 0 built by rule.
    The rule the owner set for the screen: a name that is not certain comes off the screen, and so does a name built
    by rule (a transliteration is not the man's name), because a blank cell reads "this match has no referee" when
    the truth is that nobody knows.

    So the cell holds a name only when a page stated it (`referee_witnessed`). Everything else is taken off the field
    and kept on the row, not deleted: `referee_dropped` holds the name with the lane that gave it and its provenance,
    the shape `guard_fields` reads as a justified drop and the shape a generated stadium name already leaves behind.
    Returns 'named', 'removed_unwitnessed', 'removed_generated', or the state the row already carried.
    """
    name = (rec.get('referee_ar') or '').strip()
    prov = rec.get('referee_ar_provenance') or {}
    generated = prov.get('name_source') == 'generated' or bool(rec.get('referee_generated_kept'))
    if not name:
        dropped = rec.get('referee_dropped')
        if isinstance(dropped, dict) and dropped.get('reason') == 'generated_name_not_published':
            rec['referee_ar_absent'] = REFEREE_ABSENT_GENERATED
        elif not rec.get('referee_ar_absent'):
            rec['referee_ar_absent'] = REFEREE_NOT_READ
        return rec['referee_ar_absent']
    if not generated and referee_witnessed(rec):
        rec.pop('referee_ar_absent', None)
        rec['referee_ar_witness'] = referee_witness_kind(rec)
        return REFEREE_NAMED
    reason = REFEREE_ABSENT_GENERATED if generated else REFEREE_ABSENT_REMOVED
    held = rec.get('referee_dropped') if isinstance(rec.get('referee_dropped'), dict) else {}
    if (held.get('value') or '').strip() != name:
        kept = {'reason': 'generated_name_not_published' if generated else REFEREE_ABSENT_REMOVED,
                'value': name,
                'named_by': prov.get('source') or held.get('named_by') or 'unrecorded'}
        if prov.get('source_label'):
            kept['source_label'] = prov['source_label']
        if prov:
            kept['provenance'] = dict(prov)
        rec['referee_dropped'] = kept
    rec['referee_ar'] = None
    rec.pop('referee_ar_provenance', None)
    # the Latin spelling is not the name that came off: when the row holds one with a page behind it, the cell says
    # so (`named_in_latin_only`) and the screen draws it, instead of a state that reads "a name was taken off here"
    # while a witnessed one is still on the row. Rule 2 and 3 of LATIN_FALLBACK_FIELDS.
    if (rec.get('referee_latin') or '').strip() and ((rec.get('referee_latin_provenance') or {}).get('source_url')):
        reason = REFEREE_LATIN_ONLY
    rec['referee_ar_absent'] = reason
    return reason


def apply_name_corrections(rows):
    """Write the Arabic form of a team, competition or stadium name, and say how it was obtained.

    2026-12-07: a Latin name on an Arabic card is the same defect as a Latin channel name one field
    over. data/name_corrections.json holds each replacement with its method - a numeral, an attested Arabic name, or
    a transliteration - so a judgement is written down as a judgement. The value it replaced stays on the row.

    2026-12-08: the table is applied by every lane that prints a name, so the rule lives in
    scripts/name_corrections.py and this is the centre lane's call into it. It used to be the only caller, which is
    how the same fixture came to print a corrected name here and the old spelling on the channels row.
    """
    return name_corrections.apply(rows)


def apply_team_ids(rows):
    """Write a team id the source's own competitor record established, and keep the evidence on the row.

    2026-12-07: a blank side on a past fixture keeps its score and says the team could not be
    identified; it is never filled from a name that looks close. Each id here comes from a record read at a stated
    URL, bound by the exact club name and by the club's main competition matching the fixture's competition.
    """
    try:
        corr = json.load(open(os.path.join(ROOT, 'data', 'team_ids.json'), encoding='utf-8')).get('rows') or []
    except (OSError, ValueError):
        return 0
    by = {c['match_key']: c for c in corr if c.get('match_key')}
    canons = {}
    for r in rows:
        if r.get('canon'):
            canons.setdefault(r['canon'], set()).add(r.get('match_key'))
    fixed = 0
    for r in rows:
        c = by.get(r.get('match_key'))
        if not c:
            continue
        # the id is written into the field its own id space owns. A 365 competitor
        # record used to land in home_team_id, and the canon rewrite below then built a key reading
        # `ys:90073|ys:149599` out of two 365 ids - a key that claims a space the ids never came from, and that
        # nothing at the source answers to. The label decides the field: 365 goes to home_365_id, ys stays here.
        src_label = str(c.get('source') or '')
        space = '365' if '365' in src_label else 'ys'
        for side in ('home', 'away'):
            tid = c.get(side + '_id')
            field = '%s_365_id' % side if space == '365' else '%s_team_id' % side
            if tid and r.get(field) in (None, ''):
                r[field] = tid
                r.setdefault('team_id_sources', {})[side] = {'id': tid, 'id_space': space,
                                                             'name': (c.get('names') or {}).get(side),
                                                             'source': c.get('source'), 'url': c.get('url'),
                                                             'checked_at': c.get('checked_at'),
                                                             'method': c.get('method')}
                fixed += 1
        h, a = r.get('home_team_id'), r.get('away_team_id')
        ko = r.get('kickoff_utc') or ''
        if h and a and ko:
            want = '%s|ys:%s|ys:%s' % (ko, h, a)
            owners = canons.get(want) or set()
            if r.get('canon') != want and not (owners - {r.get('match_key')}):
                if r.get('canon'):
                    r['canon_previous'] = r['canon']
                r['canon'] = want
                fixed += 1
    return fixed


def family_keys():
    """The match keys the matcher's family-only decision list names, read once for the shrink guard."""
    try:
        doc = json.load(open(os.path.join(ROOT, 'data', 'family_only_rows.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return set()
    return {r['match_key'] for r in (doc.get('rows') or []) if r.get('match_key')}


def apply_family_only(rows):
    """A row whose source named a broadcaster family and no channel renders no channel.

    2026-12-07: data/family_only_rows.json is the matcher's own decision list, regenerated with the
    table it describes so the two cannot drift. The family stays on the row as a lead with the source that named it,
    so a later source naming a real channel promotes the row without anyone re-reading the fixture. A family name is
    never a channel: «بي إن سبورت» beside «بي إن سبورت 3» is the same family, not a second channel.
    """
    try:
        doc = json.load(open(os.path.join(ROOT, 'data', 'family_only_rows.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return 0
    idx = {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}
    n = 0
    for rec in rows:
        fam = idx.get(rec.get('match_key'))
        if not fam:
            continue
        if rec.get('channel_ar'):
            rec['channel_ar_previous'] = rec['channel_ar']
        rec['channel_ar'] = None
        rec['channel_primary'] = None
        rec['channel_alt'] = None
        rec['channel_others'] = None
        rec['channel_state'] = 'family_only'
        rec['channel_lead'] = fam.get('family_lead') or []
        rec['channel_family_rule'] = ('the source names the broadcaster family, not a channel: recorded as a lead, '
                                      'never rendered')
        n += 1
    return n


def apply_postponements(rows):
    """A postponed fixture keeps its row, its key, its date and its identity; only the kickoff goes.

    2026-12-07: the rule is written down here so no later build re-derives it. A postponed fixture
    is excluded from day lists by its STATUS, never by losing its date. The date stays the originally scheduled
    day, kickoff_utc becomes null, status is postponed, and the reason and the source that said so stay on the
    row. A null date would have done the same job and is refused: the guard, the gate and the app all expect a
    date, and a row they reject is worse than a row on the wrong day. When the competition announces a new date
    the row moves to it and appears there normally; until then nothing may render it as an upcoming fixture and
    nothing may render a kickoff time it does not have.

    data/postponements.json is the record, one entry per match_key, each with the reason and the source. A row
    that is not named there is never touched, so a postponement that is read back from a source later still wins.
    """
    try:
        doc = json.load(open(os.path.join(ROOT, 'data', 'postponements.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return 0
    idx = {r['match_key']: r for r in (doc.get('rows') or []) if r.get('match_key')}
    n = 0
    for rec in rows:
        p = idx.get(rec.get('match_key'))
        if not p:
            continue
        rec['status'] = 'postponed'
        # the note says why and who said so. It used to repeat the label the card already prints,
        # which told a reader nothing the status had not already said. Both halves come from the record; a note is
        # never invented and never falls back to the word postponed.
        _reason = (p.get('reason_ar') or '').strip()
        _label = (p.get('source_label') or '').strip()
        rec['status_note'] = ('%s - %s' % (_reason, _label)) if (_reason and _label) else (_reason or _label or None)
        was_kickoff = rec.get('kickoff_utc')
        rec['kickoff_utc'] = None
        if was_kickoff:
            # the old time stays on the row: a postponed fixture really had a kickoff, and match_key is a key,
            # not a record of it
            rec['kickoff_utc_previous'] = was_kickoff
        rec['postponed_reason_ar'] = p.get('reason_ar')
        rec['postponed_source_label'] = p.get('source_label')
        rec['postponed_source_url'] = p.get('source_url')
        rec['postponed_source_date'] = p.get('source_date')
        rec['postponed_announced_date'] = p.get('announced_date')
        rec['postponed_recorded_at'] = p.get('recorded_at')
        n += 1
    return n


def enforce_postponed_support(rows):
    """postponed requires a reason from a named source, or the row is not postponed.

    2026-12-07: the rule is the status's own condition, not a note style. A row can reach this file with
    status postponed from a tick status word or from a channel row's match_state, with nothing behind it that says
    who postponed the fixture or why - and a card that says مؤجلة about a match tomorrow, on no source at all, is
    the file asserting something nobody published. Those rows keep their key, their identity and their place; only
    the unsupported status goes, and the note says what the row actually is.

    Runs on every row at the end of the build, so no later path can write the status past it.
    """
    n = 0
    for rec in rows:
        if (rec.get('status') or '') != 'postponed':
            continue
        reason = (rec.get('postponed_reason_ar') or '').strip()
        label = (rec.get('postponed_source_label') or '').strip()
        if reason and label:
            continue
        seeded = str(rec.get('state') or '').startswith('seeded_from_channel')
        why = ('صف قناة بلا صف مركز ولا مصدر يذكر التأجيل' if seeded
               else 'لا يوجد مصدر يذكر التأجيل')
        rec['status'] = None
        rec['postponed_unsupported'] = True
        rec['status_note'] = why
        # The row now carries no status, and the served-file rule is that a row with no status names its
        # reason in status_unresolved. resolve_status wrote one only while the status was still set, and it
        # popped it here because postponed is a known word; clearing the status without writing the reason
        # leaves a row the vocabulary test rejects, which failed every centre rebuild from 21:09Z on.
        rec['status_unresolved'] = why
        n += 1
    return n


def channel_box_competitions():
    """The competitions that publish a broadcaster box, from data/channel_boxes_by_competition.json.

    2026-12-07: this list is hand-maintained and is therefore the weakest evidence in the pipeline.
    It is read as entries, not bare names, so the file has to say when each entry was added, what it rests on, and
    whether anyone has since checked that competition's own page (page_checked_at null means not yet). It exists
    because the file itself cannot tell: a competition with one fixture today shows no other row carrying a
    channel, so "publishes a box" has to be recorded rather than inferred.
    """
    path = os.path.join(ROOT, 'data', 'channel_boxes_by_competition.json')
    try:
        raw = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for e in raw.get('competitions') or []:
        if isinstance(e, dict):
            name = str(e.get('competition') or '').strip()
            if name:
                out[name] = e
        elif str(e).strip():            # schema 1: bare names
            out[str(e).strip()] = {}
    return out


def _kickoff_passed(kickoff_utc, now):
    """True when the fixture's own kickoff is behind `now`. Unparsable or missing means we cannot say, so False."""
    if not kickoff_utc:
        return False
    try:
        ko = dt.datetime.strptime(str(kickoff_utc)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
        cur = dt.datetime.strptime(str(now)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return False
    return ko < cur


def _kickoff_passed_s(kickoff_utc, now):
    """Seconds since the fixture's own kickoff, or None while the time is still ahead.

    A row that never gets a result has nothing else in it that says its time has moved, so it reads as upcoming for
    as long as it exists. This is the fact a surface needs to say the time passed; it is not a status, and no status
    value is added for it - the values in this file are the ones the app already understands.
    """
    if not kickoff_utc:
        return None
    try:
        ko = dt.datetime.strptime(str(kickoff_utc)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
        cur = dt.datetime.strptime(str(now)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None
    d = int((cur - ko).total_seconds())
    return d if d > 0 else None


def label_channel_gaps(rows, lanes_failed, now=None):
    """A row with no channel says which kind of gap it is, and a channel is never invented to fill it.

    2026-12-07: 14 fixtures on 7 December carry no channel, and they are not one thing:
      * 7 are postponed. Status already says so and they never render as upcoming, so they need no channel state.
      * 6 play in competitions that do publish a channel box and have not published this fixture's yet. They will
        name one later today, and a dash there reads as a claim we cannot back.
      * 1 has no broadcaster named by any source.
    So the state has five values, and the failed lookup stays separate from all of them:
      not_published_yet     this competition publishes a channel box and this fixture's is not out yet
      no_broadcaster_named  nothing in this competition carries a channel, so no source has named one
      box_overdue           a box was expected and kickoff has passed with still none: the expectation was wrong
      lookup_failed         a channel lane could not be read this cycle, so the absence proves nothing
      named_not_in_registry the source named a broadcaster and the name has no Arabic row in the book yet
      postponed             left alone: the status covers it
    "Publishes a box" is read twice: from the file itself when another row in the same competition carries a
    channel, and otherwise from data/channel_boxes_by_competition.json, because one fixture today shows no such
    row. `box_overdue` is what keeps a wrong entry on that list visible instead of waiting forever.
    """
    try:
        canon = apply_follow_flags.canonical_map(apply_follow_flags.load(apply_follow_flags.ALIAS_TABLE))
    except (OSError, ValueError):
        canon = {}

    def one_competition(name):
        return canon.get(str(name or '').strip(), str(name or '').strip())

    comp_has_channel = {}
    for rec in rows:
        if rec.get('channel_ar'):
            comp_has_channel[one_competition(rec.get('competition_ar'))] = True
    boxes = channel_box_competitions()
    now = now or now_utc()
    n, counts = 0, {}
    for rec in rows:
        if rec.get('channel_ar'):
            continue
        if (rec.get('status') or '') == 'postponed':
            continue
        if rec.get('channel_state') == 'family_only':
            continue
        # A row whose source named a broadcaster is not a gap, and the name is already
        # on the row in channel_name_unresolved. A Latin label cannot fill the Arabic field (centre_row_checks
        # LATIN_CHANNEL), so quarantine_centre_rows._fill_the_field empties channel_ar and keeps the name it has;
        # this function then read the empty field and called the row no_broadcaster_named. Ten rows on 2026-12-10
        # carried both, one of them stating «لم يذكر أي مصدر ناقلاً لهذه المباراة» beside «beIN Xtra 5»: a row that
        # contradicts itself. The name stays where it is, nothing is invented into channel_ar, and the state says
        # the fact the row already holds. It outranks the competition box and a failed lane for the same reason -
        # a name we hold is not an absence, and a lane we could not read this cycle did not take it away.
        named = str(rec.get('channel_name_unresolved') or '').strip()
        if named:
            rec['channel_state'] = 'named_not_in_registry'
            rec['channel_state_note_ar'] = ('المصدر سمّى ناقلاً لهذه المباراة، وليس له اسم عربي في دفتر القنوات بعد')
            counts['named_not_in_registry'] = counts.get('named_not_in_registry', 0) + 1
            n += 1
            continue
        comp = one_competition(rec.get('competition_ar'))
        if lanes_failed:
            state, note = 'lookup_failed', 'تعذر قراءة مصدر القنوات في هذه الدورة، فغياب الناقل ليس خبراً'
        elif comp_has_channel.get(comp) or comp in boxes:
            if _kickoff_passed(rec.get('kickoff_utc'), now):
                state = 'box_overdue'
                note = 'كان المتوقع إعلان ناقل هذه المباراة ولم يُعلن حتى انقضاء موعد بدايتها'
                if comp in boxes and not comp_has_channel.get(comp):
                    note += '، ويحتاج إدخال هذه المسابقة في data/channel_boxes_by_competition.json إلى مراجعة من صفحتها'
            else:
                state, note = 'not_published_yet', 'لم يُعلن ناقل هذه المباراة بعد، والمسابقة تنشر خانة الناقل'
        else:
            state, note = 'no_broadcaster_named', 'لم يذكر أي مصدر ناقلاً لهذه المباراة'
        rec['channel_state'] = state
        rec['channel_state_note_ar'] = note
        counts[state] = counts.get(state, 0) + 1
        n += 1
    label_channel_gaps.counts = counts
    return n


def refuse_an_announced_channel_with_no_name(rows, now=None):
    """A row may not say the channel was announced and carry no channel. Returns how many were corrected.

    2026-12-13 (parent): the served 08:32Z centre carried four rows with `channel_state: announced` and an empty
    `channel_ar` (الفيحاء × النصر, الرياض × الاتحاد, الهلال × أبها, إسبانيا ١٧ × إيطاليا ١٧). The card draws the
    channel slot from that pair of fields, so an empty name beside an announced state is the app telling the owner
    "this match has no channel" - a claim the row never made. `announced` means a broadcaster was named; if no name
    is on the row then the state is wrong, not the field.

    The replacement is read off the row's own evidence, never guessed: a row whose channel page was read says
    `source_has_no_broadcaster` (the source was read and named none), and a row with no read behind it says
    `not_announced_yet` (nobody has told us yet). The state it replaced is kept in `channel_state_was` so the
    correction is visible on the row rather than silently rewritten.

    After this pass the count of `announced` with no name is zero by construction, and the caller fails the build
    if it is not - the guard is that count, not a promise.
    """
    fixed = 0
    for rec in rows or []:
        if str(rec.get('channel_state') or '').strip() != 'announced':
            continue
        if str(rec.get('channel_ar') or '').strip():
            continue
        if (rec.get('status') or '') == 'postponed':
            continue
        read = str(rec.get('channel_read_at_utc') or rec.get('channel_state_read_at') or '').strip()
        if read:
            state = 'source_has_no_broadcaster'
            note = 'الصفحة اتقرت (%s) ومسمّتش ناقلاً، والصف كان بيقول إن الناقل معلن' % read
        else:
            state = 'not_announced_yet'
            note = 'الصف كان بيقول إن الناقل معلن ومفيش ناقل مسجّل ومفيش قراية وراه'
        if rec.get('channel_state') != state:
            rec['channel_state_was'] = rec.get('channel_state')
            rec['channel_state'] = state
        rec['channel_state_note_ar'] = note
        fixed += 1
    return fixed


def fill_the_display_name_from_the_primary(rows, stats=None):
    """A row that names its channel in `channel_primary` and has no display name gets that name, marked.

    Owner 2026-12-17 (parent 11:23 Cairo): nine rows on the published centre carried `channel_primary` and an empty
    `channel_ar`, which is the field the card draws - real channels (تطبيق ثمانية x6, ثمانية 1 x2, ثمانية 2 x1) that
    showed as nothing at all. `channel_ar` is the display name and `channel_primary` is the channel; when the first
    is empty and the second is there, the name is copied and `channel_ar_source` says `primary_fallback`. The mark is
    what separates a name a registry confirmed from the nearest name the row holds, and it is what the next build
    looks at when a real Arabic name arrives.

    Parent 2026-12-18 01:38 Cairo: the Arabic spelling is tried first (`registry_channel_name`), and a name the
    registry cannot answer in Arabic leaves the slot empty with the name stated in `channel_name_unresolved`. The
    row's state says `named_not_in_registry` instead of `announced`, so nothing claims a channel was announced with
    no name, and `centre_row_checks` no longer refuses the row for a Latin `_ar` field.
    """
    filled = 0
    named = 0
    for rec in rows or []:
        cur = str(rec.get('channel_ar') or '').strip()
        if cur and not re.search(r'[A-Za-z]', cur):
            continue  # a real Arabic display name: nothing to settle
        primary = str(rec.get('channel_primary') or '').strip() or cur
        if not primary:
            # Owner 2026-12-18 (parent 03:09): the row can carry a second broadcaster - `channel_alt` holds the
            # Arabic one on the rows whose `channel_primary` is an international channel (Kayo Sports beside
            # «إس تي سي تي في», DAZN 1 ITA beside «منصة شاشا», Eleven Sports 2 beside «ستارزبلاي»). A row that states
            # a channel in Arabic on its own face and draws nothing is the same defect one field over.
            for other in ('channel_alt', 'channel_app'):
                cand = str(rec.get(other) or '').strip()
                if cand and not re.search(r'[A-Za-z]', cand):
                    primary = cand
                    break
        if not primary:
            continue
        # Parent 2026-12-18 01:38 Cairo: the order is the registry's Arabic name first, then a stated absence.
        # `channel_ar` is the field the card draws and it is an `_ar` field: a Latin spelling never goes in it
        # (owner rule 2026-12-11, `arabic_fields`). Measured on the 23:29:21Z centre: 30 rows carried a Latin
        # `channel_ar` after the build, `centre_row_checks` refused them (LATIN_CHANNEL), the quarantine emptied
        # the field and wrote `channel_name_unresolved`, and this pass then put the Latin name straight back - the
        # row kept no channel line for good. A name the registry can answer in Arabic is written; one it cannot
        # stays in `channel_name_unresolved` as the evidence, and the row says so in its state.
        arabic = registry_channel_name(primary) or primary
        if re.search(r'[A-Za-z]', arabic):
            # Owner 2026-12-18 (parent 03:09): before a row is called nameless, the other channel it carries is
            # asked. `channel_alt` holds the Arabic broadcaster on the rows whose `channel_primary` is an
            # international one - Kayo Sports beside «إس تي سي تي في», DAZN 1 ITA beside «منصة شاشا», Eleven Sports 2
            # beside «ستارزبلاي» - and the card drew nothing while the row stated a channel in Arabic on its face.
            for other in ('channel_alt', 'channel_app', 'channel_others'):
                cand = rec.get(other)
                if isinstance(cand, list):
                    cand = next((c for c in cand if str(c or '').strip()), '')
                cand = str(cand or '').strip()
                if not cand:
                    continue
                alt_ar = registry_channel_name(cand) or cand
                if re.search(r'[A-Za-z]', alt_ar):
                    continue
                rec['channel_ar'] = alt_ar
                rec['channel_ar_source'] = 'alt_fallback'
                rec.pop('channel_name_unresolved', None)
                if str(rec.get('channel_state') or '').strip() == 'named_not_in_registry':
                    rec['channel_state'] = 'announced'
                arabic = None
                break
        if arabic is None:
            # the other channel the row carries answered in Arabic; the card has its name and the row keeps its state
            filled += 1
            continue
        if re.search(r'[A-Za-z]', arabic):
            if not str(rec.get('channel_name_unresolved') or '').strip():
                rec['channel_name_unresolved'] = arabic
            if not str(rec.get('channel_as_listed') or '').strip():
                rec['channel_as_listed'] = arabic
            if not str(rec.get('channel_latin') or '').strip():
                rec['channel_latin'] = arabic
            if cur:
                rec['channel_ar_previous'] = cur
            rec['channel_ar'] = None
            rec['channel_ar_source'] = 'named_not_in_registry'
            if str(rec.get('channel_state') or '').strip() == 'announced':
                rec['channel_state'] = 'named_not_in_registry'
                rec['channel_state_note_ar'] = ('المصدر سمّى ناقلاً لهذه المباراة، وليس له اسم عربي في دفتر القنوات بعد')
            named += 1
            continue
        rec['channel_ar'] = arabic
        rec['channel_ar_source'] = 'primary_fallback'
        # a row that carries its name in Arabic is not an unresolved name: the flag says the registry has no
        # Arabic name for the channel, so it cannot sit on a row that just took one (ثمانية 1 x2, ثمانية 2 on the
        # 23:29:21Z centre said unresolved while holding an Arabic label).
        if not re.search(r'[A-Za-z]', str(rec.get('channel_name_unresolved') or '').strip()):
            rec.pop('channel_name_unresolved', None)
        # 2026-12-18 (parent 03:09): and the state cannot keep saying the book has no name for it. Measured with the
        # overlay in place: 17 rows would have held an Arabic channel_ar while still reading `named_not_in_registry`,
        # which is the row contradicting its own field.
        if str(rec.get('channel_state') or '').strip() == 'named_not_in_registry':
            rec['channel_state'] = 'announced'
            rec.pop('channel_state_note_ar', None)
        filled += 1
    # The return stays the count the caller and the tests already read; the rows that were left empty
    # with a stated name are reported through `stats` when the caller asks for them.
    if stats is not None:
        stats['named'] = named
    return filled


def announced_with_no_channel(rows):
    """The guard's number: the match keys of rows that still say announced and name no channel."""
    return [r.get('match_key') for r in (rows or [])
            if str(r.get('channel_state') or '').strip() == 'announced'
            and not str(r.get('channel_ar') or '').strip()
            and (r.get('status') or '') != 'postponed']


def label_provenance(rec, lv, ch):
    """Which lane supplied the channel and the commentator, readable on the row.

    2026-12-07: the live lane is a second source for both fields, so a row has to say which lane the
    value came from - a value whose origin is unknown is the defect we keep hitting. The labels are the live lane's
    own (live_lane, live_lane_commentator, source_label match_live.json) so the two lanes read the same. A value
    that neither lane states today came from an earlier build and is labelled carried_forward rather than guessed.
    """
    def same(a, b):
        return a and b and norm_channel(a) == norm_channel(b)

    def carried_entry(name):
        """The channel-file entry that stated `name`, when that entry is a carried value rather than a fresh read.

        Pipeline parent 2026-12-11 02:05: the centre carries a channel forward when no source names it this build.
        Once that value is also written into match_channels (channel_merge's `centre_carried`), the row's channel
        matches the file and would be labelled `match_channels` - a fresh read it never was. The entry carries
        `source: carried_forward` so the label can follow it back, and the row keeps saying it is carried.
        """
        for b in (ch or {}).get('broadcasts') or []:
            if b.get('channel') and same(b['channel'], name) and \
                    str(b.get('source') or '') == CARRIED_CHANNEL_STATE:
                return b
        return None

    if rec.get('channel_ar') and not rec.get('channel_provenance'):
        if same(rec['channel_ar'], (lv or {}).get('channel_ar')):
            rec['channel_provenance'] = {'source': 'live_lane', 'source_label': 'match_live.json'}
        elif ch and any(same(rec['channel_ar'], x) for x in (channel_display(ch), registry_channel_name(channel_display(ch)))):
            held = carried_entry(rec['channel_ar'])
            if held is not None:
                rec['channel_provenance'] = {'source': CARRIED_CHANNEL_STATE, 'source_label': 'match_channels.json',
                                             'read_at': held.get('read_at')}
                rec['channel_state'] = CARRIED_CHANNEL_STATE
                rec['channel_state_note_ar'] = CARRIED_CHANNEL_NOTE
            else:
                rec['channel_provenance'] = {'source': 'match_channels', 'source_label': 'match_channels.json'}
        else:
            rec['channel_provenance'] = {'source': 'carried_forward', 'source_label': None}
    if rec.get('commentator_ar') and not rec.get('commentator_provenance'):
        if same(rec['commentator_ar'], (lv or {}).get('commentator_ar')):
            rec['commentator_provenance'] = {'source': 'live_lane_commentator', 'source_label': 'match_live.json'}
        else:
            said = [ch.get('commentator_ar')] if ch else []
            said += [p.get('commentator') for p in (ch or {}).get('pairs') or []]
            said += [b.get('commentator_ar') for b in (ch or {}).get('broadcasts') or []]
            if any(same(rec['commentator_ar'], x) for x in said):
                rec['commentator_provenance'] = {'source': 'match_channels', 'source_label': 'match_channels.json'}
            else:
                rec['commentator_provenance'] = {'source': 'carried_forward', 'source_label': None}
    # a state with no read behind it is not a state. The served centre carried 108
    # rows with a `commentator_state` and no `commentator_provenance`: 86 named no source at all (`pairs: []`, the
    # default `fill_channels_from_centre` wrote unconditionally) and 22 did name sources. A row that names its
    # sources keeps the state and gets the provenance back from them; a row that names none loses the state, because
    # "nobody read this" must never render as "the source said not yet".
    back_commentator_state(rec, ch)


COMMENTATOR_STATE_CLEARED = {'rows': 0, 'with_evidence': 0, 'kept_by_own_evidence': 0}


def commentator_own_evidence(rec):
    """The read a row's own state names, as provenance, or None when the row names no read.

    2026-12-12 (parent): 414 rows lost their `commentator_state` at 23:50Z and 411 of them went to null. The states
    had been written by the 22:15Z commentator pass with their own evidence on the row - the page, when it was read,
    and why the state is what it is - and none of it was `commentator_provenance`, which is the one key
    `back_commentator_state` looked for. So a row that could prove its state was cleared exactly like the 2026-12-09
    defaults that rule was written for. A state with its own read behind it is not a default: the read is the
    provenance, and the rule's job is to find it, not to require one particular spelling of it.
    """
    if not isinstance(rec, dict):
        return None
    page = str(rec.get('commentator_page_url') or '').strip()
    read_at = str(rec.get('commentator_read_at_utc') or '').strip()
    why = str(rec.get('state_reason') or '').strip()
    if not (page or read_at or why):
        return None
    prov = {'source': str(rec.get('source') or 'the row\'s own read')[:120], 'source_label': page[:200] or None}
    if read_at:
        prov['read_at_utc'] = read_at
    if why:
        prov['state_reason'] = why[:200]
    return prov


def back_commentator_state(rec, ch):
    """Give a state its provenance back, or take the state away when there is no read behind it.

    2026-12-09 08:03: 108 rows carried a `commentator_state` and no `commentator_provenance`. The
    sources a row names are its own evidence: `pairs[].sources` lists the pages and tables the row was reconciled
    from. With sources, the state stands and the provenance is written from them. With none, the state was a
    default, and a default is not something a page said - the field is cleared, so the row reads "no state" rather
    than a claim nobody made.
    """
    if not (rec or {}).get('commentator_state') or (rec or {}).get('commentator_provenance'):
        return rec
    own = commentator_own_evidence(rec)
    if own:
        rec['commentator_provenance'] = own
        rec.pop('commentator_state_absent', None)
        COMMENTATOR_STATE_CLEARED['kept_by_own_evidence'] += 1
        return rec
    srcs = sorted({str(s) for p in ((ch or {}).get('pairs') or []) for s in (p.get('sources') or []) if s})
    if srcs:
        rec['commentator_provenance'] = {'source': 'match_channels_pairs',
                                         'source_label': ', '.join(srcs)[:200]}
    else:
        COMMENTATOR_STATE_CLEARED['rows'] += 1
        rec['commentator_state'] = None
        # a state that goes away names why it went. "no state" and "cleared" are two different rows, and a reader
        # that sees only the null cannot tell them apart. 0100: this line cleared the state and wrote nothing
        # beside it, while every other clearing in this file keeps the value it removed.
        rec['commentator_state_absent'] = (
            'the row named no source for its commentator: the match_channels pairs carry no sources, so the '
            'state it arrived with was a default and not something a page said')
    return rec


def _read_stamp(raw):
    """A source's own checked_at as a UTC datetime, or None. An unparseable stamp is None, never now."""
    raw = str(raw or '').strip()
    if not raw:
        return None
    try:
        value = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def channel_read_evidence(ch):
    """What a channels row says it read, when it read it, and from which page.

    2026-12-08: four rows read on 8 December were served as carried_forward with no read time,
    because a value was only labelled when it matched a lane read inside the same build. The channels row carries
    checked_at and source_url per pair, so the label follows the latest read of the page, not the last successful
    read of one lane. No checked_at anywhere means no read time: the row says match_channels and stays silent about
    when, rather than borrowing the build's clock.
    """
    if not ch:
        return None
    names, commentators = set(), set()
    for value in (ch.get('channel'), ch.get('channel_ar'), channel_display(ch),
                  registry_channel_name(channel_display(ch))):
        if value:
            names.add(norm_channel(value))
    for value in (ch.get('commentator_ar'),):
        if value:
            commentators.add(norm_channel(value))
    best = None
    for part in list(ch.get('pairs') or []) + list(ch.get('broadcasts') or []):
        for value in (part.get('channel'), part.get('channel_ar')):
            if value:
                names.add(norm_channel(value))
        for value in (part.get('commentator'), part.get('commentator_ar')):
            if value:
                commentators.add(norm_channel(value))
        stamp = _read_stamp(part.get('checked_at') or part.get('read_at_utc'))
        if stamp and (best is None or stamp > best[0]):
            best = (stamp, part.get('source_url'))
    return {'channels': names, 'commentators': commentators,
            'read_at_utc': best[0].strftime('%Y-%m-%dT%H:%M:%SZ') if best else None,
            'source_url': best[1] if best else None}


def carried_statement(ch, value):
    """The channel-file entry that states `value` when that entry is a carried value rather than a fresh read."""
    for entry in (ch or {}).get('broadcasts') or []:
        if entry.get('channel') and norm_channel(entry['channel']) == value and \
                str(entry.get('source') or '') == CARRIED_CHANNEL_STATE:
            return entry
    return None


def apply_channel_read(rec, ch):
    """Label the channel and the commentator with the channels row that states them, and stamp its read time.

    2026-12-08: the served centre called a value carried_forward while the channels file stated
    it six minutes earlier, and carried no read time at all. A wrong label is worse than a missing one here: it tells
    the next reader to re-read a page that was already read, and it invites doubt about a value that is right. So a
    value the channels row states is labelled match_channels with that row's page and read time; a value it does not
    state keeps carried_forward and gets no timestamp.
    """
    ev = channel_read_evidence(ch)
    if not ev:
        return 0
    changed = 0
    pairs = (('channel_provenance', norm_channel(rec.get('channel_ar') or rec.get('channel_primary') or ''),
              ev['channels']),
             ('commentator_provenance', norm_channel(rec.get('commentator_ar') or ''), ev['commentators']))
    for field, value, stated in pairs:
        if not value or value not in stated:
            continue
        held = carried_statement(ch, value) if field == 'channel_provenance' else None
        if held is not None:
            # Pipeline parent 2026-12-11 02:05: the channels file states this channel because the centre carried it
            # there, not because a lane read it. Upgrading the label here would turn a value no source named this
            # cycle into one that was - the exact defect this function exists to stop, one step over. The label
            # stays carried, the read time is the last real read or nothing at all, and the row says so on the card.
            prov = dict(rec.get('channel_provenance') or {})
            before = dict(prov)
            prov['source'] = CARRIED_CHANNEL_STATE
            if not prov.get('source_label'):
                prov['source_label'] = 'match_channels.json'
            prov['read_at'] = held.get('read_at')
            if prov != before:
                rec['channel_provenance'] = prov
                changed += 1
            rec['channel_state'] = CARRIED_CHANNEL_STATE
            rec['channel_state_note_ar'] = CARRIED_CHANNEL_NOTE
            continue
        prov = dict(rec.get(field) or {})
        before = dict(prov)
        if prov.get('source') in (None, '', 'carried_forward'):
            prov['source'] = 'match_channels'
        if not prov.get('source_label'):
            prov['source_label'] = 'match_channels.json'
        if ev['source_url'] and not prov.get('source_url'):
            prov['source_url'] = ev['source_url']
        if ev['read_at_utc']:
            prov['read_at_utc'] = ev['read_at_utc']
        if prov != before:
            rec[field] = prov
            changed += 1
    return changed


def _take_kickoff_source(rec, ch):
    """Carry a channels row's own kickoff-source record onto the centre row, keeping URLs and prose apart.

    2026-12-08: match_channels records where it got a kickoff on some rows, and 12 of the 148
    rows the centre cannot source carry that text. A field named kickoff_source holds a URL only - prose in it lies to
    whoever reads it - so the prose lands in kickoff_source_note and the two never mix.
    """
    src = str((ch or {}).get('kickoff_source') or '').strip()
    if not src:
        return
    if src.startswith('http'):
        if not rec.get('kickoff_source'):
            rec['kickoff_source'] = src
    elif not rec.get('kickoff_source_note'):
        rec['kickoff_source_note'] = src


def attach_candidate_urls(rows, path=None):
    """Give a followed row the page prep resolved for it, in a field of its own.

    2026-12-09: a fixture whose page nobody resolved and a fixture whose page was read and named
    nobody both reached the card as "no commentator", so a coverage figure could not tell "we never read" from
    "there is nothing to read". `source_url` keeps its one meaning - this row was read from that page - and the
    page that is known but unread goes to `candidate_url` with where it came from and when it was resolved.
    Nothing is invented here: a row without a resolved candidate is left exactly as it was.
    """
    path = path or CANDIDATES
    try:
        with open(path, encoding='utf8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {'attached': 0, 'reason': 'no candidate file'}
    cands = doc.get('matches') or {}
    attached = 0
    for rec in rows:
        if (rec.get('source_url') or '').strip() or not rec.get('followed'):
            continue
        row = cands.get(rec.get('match_key')) or {}
        best = (row.get('best') or '').strip()
        if not best:
            continue
        rec['candidate_url'] = best
        rec['candidate_from'] = 'pipeline/commentator_urls.json'
        rec['candidate_at_utc'] = row.get('resolved_at_utc')
        attached += 1
    return {'attached': attached, 'reason': None}


def build(prev_doc, channels_rows, live_rows, scorers_rows, ticks, stamp, channels_array=False,
          events_rows=None):
    # the live lane is where the fixtures outside his 34 came from, so the scope
    # is applied here, before a row is built out of them. The drop after the rows are assembled still runs: this is
    # the fence that stops the source, that one is the record of what was deleted.
    _in_scope, _hidden, _fav = load_scope()
    if _in_scope is not None:
        _before = len(live_rows)
        live_rows = [lv for lv in live_rows
                     if (lv.get('competition_ar') or lv.get('competition') or '').strip() not in _hidden
                     or is_favourite(lv, _fav)]
        if _before != len(live_rows):
            print('scope: %d live row(s) never entered the build (outside his 34, not one of his three clubs)'
                  % (_before - len(live_rows)))
    carry_counts = {}
    """Pure merge: returns (new document, summary). Raises ValueError if the result would shrink."""
    prev_rows = prev_doc.get('matches') or []
    pass_order.reset()
    pass_order.ran('row_base_is_the_previous_published_row',
                   reads_previous=('every field no lane writes in this build',))
    pass_order.ran('per_row_fill (apply_live, the 365 page, channels, referee, commentators)',
                   reads_previous=('status', 'score_home', 'score_away', 'score', 'minute', 'channel_ar', 'state'),
                   writes=('status', 'score', 'score_home', 'score_away', 'minute', 'score_read_url',
                           'score_read_at_utc', 'kickoff_disagreement_minutes', 'status_unknown_word',
                           'stadium_ar', 'referee_ar'))
    idx = Index(prev_rows)
    vf_by_key = load_venue_fill()
    _ref_ar_table = load_referee_ar_table()
    rf_by_key = load_referee_fill()
    # the referee lane's own file: one row per fixture, with the page and the read time behind every name
    _refsrc_by_key = load_referee_source()
    ca_by_key = load_commentator_absent()
    fg_commentators = load_filgoal_commentators()
    fg_pages = load_filgoal_pages()
    page_index = load_commentator_page_index()

    ch_for = {}
    added_from_channels = []
    for ch in channels_rows:
        t = idx.resolve(ch)
        if t is None:
            added_from_channels.append(ch)
        elif id(t) not in ch_for:
            ch_for[id(t)] = ch

    live_for = {}
    for lv in live_rows:
        t = idx.resolve(lv)
        if t is not None and id(t) not in live_for:
            live_for[id(t)] = lv

    sc_for = {}
    for sc in scorers_rows:
        t = idx.resolve(sc)
        if t is None:
            continue
        held = sc_for.get(id(t))
        # two rows for one fixture is normal in match_scorers.json and they disagree. Keeping
        # the first row threw the fuller one away, so the centre printed a shorter list than the file holds.
        # The row that names more goals wins; on a tie the first row still wins, so the file's own order decides
        # the cases where nothing is lost either way.
        if held is None or scorer_row_names(sc) > scorer_row_names(held):
            sc_for[id(t)] = sc

    template = sorted({k for r in prev_rows for k in r}
                      | {'channel_primary', 'channel_alt', 'channel_others', 'lane_guard'})

    vr_rows = load_venue_ref()
    ys_rows = load_ys_ref()
    v365_rows = load_venue_referee_365_pages()
    sweep_rows = load_score_sweep_pages()
    sb_rows = load_score_backfill()
    venue_filled = [0]
    ys_ref_filled = [0]
    v365_counts = [0, 0, 0, 0]
    score_proof = [0]
    sweep_stamped = [0]
    score_filled = [0]
    goals_absent = [0]

    def sb_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in sb_rows:
                return sb_rows[k]
        return None

    def ys_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in ys_rows:
                return ys_rows[k]
        return None

    def vr_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in vr_rows:
                return vr_rows[k]
        return None

    def v365_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in v365_rows:
                return v365_rows[k]
        return None

    def sweep_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in sweep_rows:
                return sweep_rows[k]
        return None

    def tick_for(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in ticks:
                return ticks[k]
        return None

    out = []
    for old in prev_rows:
        rec = dict(old)
        # A dropped id is refilled on the same pass, from the canon when the canon carries one and from the row's
        # own key otherwise - the key is where nine of the ten string ids actually came from (`ys:7730`). The value
        # was right and the type was wrong, so the fix must not cost the row its badge: it is dropped, said out
        # loud, and written again as an int from a source that names it.
        if drop_inherited_bad_ids(rec):
            for _side in ('home', 'away'):
                _k = '%s_team_id' % _side
                if rec.get(_k) is None:
                    _v = team_id_from_canon(rec.get('canon'), _side)
                    if _v is None:
                        _v = key_side_id(rec.get('match_key'), _side)
                    if _v is not None:
                        rec[_k] = _v
                        rec.setdefault('team_id_refilled', {})[_side] = 'canon' if team_id_from_canon(
                            rec.get('canon'), _side) is not None else 'key'
        # a provenance field filled on some rows and null on others looks trustworthy
        # and is not. A row that exists because a channels row did says so on every pass, scored or not - the same
        # two words the stub relabel already uses, so no new vocabulary arrives on the screen.
        if not rec.get('state') and rec.get('source') == 'match_channels_projection':
            rec['state'] = seeded_label(rec)
        ch = ch_for.get(id(old))
        lv = live_for.get(id(old))
        if ch:
            apply_channels(rec, ch)
            _take_kickoff_source(rec, ch)
        if lv:
            apply_live(rec, lv, tick_for(rec))
        elif ch and not rec.get('status') and ch.get('match_state'):
            rec['status'] = ch['match_state']
        if ch:
            # the channels lane carries the same record for the rows the live lane does not cover, so the centre
            # reads it there too instead of publishing `unrecorded` over a published record of the read.
            _carry = carry_fixture_source(rec, ch)
            carry_counts[_carry] = carry_counts.get(_carry, 0) + 1
        if ch and not rec.get('kickoff_source_agreement'):
            label = KICKOFF_LABELS.get(str(ch.get('status') or '').strip().lower())
            # a channels status is an agreement label, so it lands in
            # kickoff_source_agreement; kickoff_state carries time certainty only and is not written here.
            if label in KICKOFF_AGREEMENT:
                rec['kickoff_source_agreement'] = label
        label_provenance(rec, lv, ch)
        apply_channel_read(rec, ch)
        apply_scorers(rec, sc_for.get(id(old)), tick_for(rec))
        venue_filled[0] += apply_venue_ref(rec, vr_of(rec))
        venue_filled[0] += apply_venue_fill(rec, vf_by_key.get(rec.get('match_key')))
        apply_referee_fill(rec, rf_by_key.get(rec.get('match_key')))
        _v365 = v365_of(rec)
        if _v365:
            _s365, _r365, _l365 = apply_365_page(rec, _v365)
            if name_the_page_a_lane_score_was_read_from(rec, _v365):
                score_proof[0] += 1
            v365_counts[0] += _s365
            v365_counts[1] += _r365
            v365_counts[2] += _l365
            v365_counts[3] += 1
        # the sweeper's two reads a cycle: the stamp lands on the row that was read, which is the number the owner
        # measures. Nothing else in this file writes score_read_at_utc for a finished row.
        _sw = sweep_of(rec)
        if _sw and name_the_page_a_lane_score_was_read_from(rec, _sw):
            sweep_stamped[0] += 1
        apply_curated_referee_ar(rec, _ref_ar_table)
        fill_commentator_from_pairs(rec)
        apply_commentator_absent(rec, ca_by_key.get(rec.get('match_key')))
        apply_commentator_dispute(rec, fg_record_for(fg_commentators, rec))
        settle_commentator_provenance(rec, ch, page_index, fg_record_for(fg_commentators, rec))
        mark_commentator_page_not_recorded(rec)
        settle_commentator_page_state(rec, page_index, fg_pages)
        ys_ref_filled[0] += apply_ys_ref(rec, ys_of(rec))
        apply_referee_source(rec, _refsrc_by_key.get(rec.get('match_key')))
        score_filled[0] += apply_score_backfill(rec, sb_of(rec))
        goals_absent[0] += mark_absent_goals(rec, sc_for.get(id(old)))
        out.append(rec)

    for ch in added_from_channels:
        rec = {k: None for k in template}
        rec['match_key'] = ch.get('match_key')
        rec['date'] = (ch.get('date') or '')[:10]
        rec['kickoff_utc'] = ch.get('kickoff_utc')
        rec['home_ar'] = ch.get('home_name_ar')
        rec['away_ar'] = ch.get('away_name_ar')
        rec['competition_ar'] = competition_display.display_ar(ch.get('competition'))
        rec['competition_full_ar'] = ch.get('competition_full_ar')
        rec['round_ar'] = ch.get('round_ar')
        # 2026-12-18 (parent 16:42 Cairo): the round and the word for where it came from are one write. Measured on
        # the served centre (903 rows, 14:33:00Z): round_ar empty on 495 and round_source on 0 rows, so a row that
        # has no round and a row whose round was dropped look identical in the file - the split the owner asked for
        # ("correctly empty" against "a defect") could not be made at all. A fill that names the file it read is a
        # row a reader can check; a fill that leaves it blank is the same silence as a removal.
        if rec.get('round_ar'):
            rec['round_source'] = ch.get('round_source') or 'match_channels.json'
        rec['canon'] = canon_for(ch.get('kickoff_utc'), ch.get('canon'))
        listed = channel_display(ch)
        rec['channel_ar'] = registry_channel_name(listed)
        if listed and listed != rec['channel_ar']:
            rec['channel_as_listed'] = listed
        rec['commentator_ar'] = ch.get('commentator_ar')
        rec['broadcast_scope'] = channel_scope(ch)
        rec['channel_primary'], rec['channel_alt'], rec['channel_others'] = channel_ranks(ch)
        set_channel_dispute(rec, ch)
        set_venue_name(rec, 'stadium_ar', ch.get('venue_ar'), 'match_channels', 'match_channels.json')
        set_venue_name(rec, 'referee_ar', ch.get('referee_ar'), 'match_channels', 'match_channels.json')
        rec['home_team_id'] = team_id_from_canon(ch.get('canon'), 'home')
        rec['away_team_id'] = team_id_from_canon(ch.get('canon'), 'away')
        rec['home_fotmob_id'] = ch.get('fotmob_home_id')
        rec['away_fotmob_id'] = ch.get('fotmob_away_id')
        _fm_map = fotmob_team_map()
        for _side in ('home', 'away'):
            fill_fotmob_team_id(rec, _side, _fm_map)
        # a row added here carries the same fields every other row carries. status is the
        # match's state, so only the live state may fill it - ch['status'] is the channels lane's kickoff
        # corroboration label, and it goes to kickoff_source_agreement, never to a field the app switches on and
        # never to kickoff_state.
        rec['status'] = ch.get('match_state')
        rec['kickoff_source_agreement'] = KICKOFF_LABELS.get(str(ch.get('status') or '').strip().lower())
        _take_kickoff_source(rec, ch)
        _carry = carry_fixture_source(rec, ch)
        carry_counts[_carry] = carry_counts.get(_carry, 0) + 1
        # a row added here exists because a channels row did, so it says that even when the channels row carries
        # no state_default: the null it used to write is what made the field look untrustworthy
        rec['state'] = ch.get('state_default') or 'seeded_from_channel'
        rec['source'] = 'match_channels_projection'
        label_provenance(rec, None, ch)
        apply_channel_read(rec, ch)
        rec['scorers'] = {'home': [], 'away': []}
        rec['legacy_keys'] = [a for a in ([ch.get('match_key')] + list(ch.get('legacy_keys') or [])) if a] or None
        venue_filled[0] += apply_venue_ref(rec, vr_of(rec))
        venue_filled[0] += apply_venue_fill(rec, vf_by_key.get(rec.get('match_key')))
        apply_referee_fill(rec, rf_by_key.get(rec.get('match_key')))
        _v365 = v365_of(rec)
        if _v365:
            _s365, _r365, _l365 = apply_365_page(rec, _v365)
            if name_the_page_a_lane_score_was_read_from(rec, _v365):
                score_proof[0] += 1
            v365_counts[0] += _s365
            v365_counts[1] += _r365
            v365_counts[2] += _l365
            v365_counts[3] += 1
        # the sweeper's two reads a cycle: the stamp lands on the row that was read, which is the number the owner
        # measures. Nothing else in this file writes score_read_at_utc for a finished row.
        _sw = sweep_of(rec)
        if _sw and name_the_page_a_lane_score_was_read_from(rec, _sw):
            sweep_stamped[0] += 1
        apply_curated_referee_ar(rec, _ref_ar_table)
        fill_commentator_from_pairs(rec)
        apply_commentator_absent(rec, ca_by_key.get(rec.get('match_key')))
        apply_commentator_dispute(rec, fg_record_for(fg_commentators, rec))
        settle_commentator_provenance(rec, ch, page_index, fg_record_for(fg_commentators, rec))
        mark_commentator_page_not_recorded(rec)
        settle_commentator_page_state(rec, page_index, fg_pages)
        ys_ref_filled[0] += apply_ys_ref(rec, ys_of(rec))
        apply_referee_source(rec, _refsrc_by_key.get(rec.get('match_key')))
        score_filled[0] += apply_score_backfill(rec, sb_of(rec))
        out.append(rec)

    # every row carries the three channel fields explicitly, whatever path built it: a row with no channel has
    # a null primary, a row with one channel a null alt, and channel_others is always a list.
    print('sides the score says scored and the scorers cannot name: %d' % goals_absent[0])
    for rec in out:
        # a row is one day. The key is UTC and the date some sources answer is Cairo's,
        # so one row shipped `2026-12-02|23:00|...` with `date = 2026-12-03`. The key wins and the old value stays.
        match_identity.date_from_key(rec)
        if 'channel_primary' not in rec:
            rec['channel_primary'] = rec.get('channel_ar')
        if 'channel_alt' not in rec:
            rec['channel_alt'] = None
        if not isinstance(rec.get('channel_others'), list):
            rec['channel_others'] = []

    # ids from data/team_ids.json are written before the refusal pass, so the refusal judges them and the rekey
    # below computes the app's key from them in the same build that the stats lane aligns to.
    _ids = apply_team_ids(out)
    if _ids:
        print('team ids written from data/team_ids.json: %d' % _ids)
    _fam = apply_family_only(out)
    if _fam:
        print('rows rendering no channel (family only, data/family_only_rows.json): %d' % _fam)
    _post = apply_postponements(out)
    if _post:
        print('rows marked postponed (data/postponements.json): %d' % _post)

    # an id is written only where the key and the canon agree about which club the side is
    refused_ids = refuse_team_ids(out)
    corr = load_corrections()
    corrections_applied = sum(apply_corrections(rec, corr) for rec in out)
    out, merged_keys, merged_rows = dedupe_matches(out)
    # the id pair is the identity the app computes; a slug key is a legacy key on the same row
    rekeyed_to_ids = rekey_to_id_pair(out)
    legacy_kept, legacy_rejected, legacy_own_dropped = split_legacy_keys(out)
    legacy_self_dropped = match_identity.drop_keys_a_row_calls_dead(out)
    _zone_kinds_stamped = sum(kickoff_policy.stamp_zone_kind(rec.get('kickoff_sources'))
                              for rec in out if isinstance(rec, dict))
    if _zone_kinds_stamped:
        print('zone kind written from what the page said: %d block(s) (a page that printed GMT made its block '
              '`page_zone`, not `reader_locale`)' % _zone_kinds_stamped)
    if legacy_self_dropped:
        print('a row named its own live key as dead or as a legacy alias: %d row(s) cleared (the key a row sits on '
              'is not a retired key and not a key it used to have)' % legacy_self_dropped)
    if legacy_own_dropped:
        print('LEGACY_KEYS a row\'s own current key dropped from legacy_keys: %d (a legacy key is a key the row used '
              'to have, not the one it has)' % legacy_own_dropped)

    # the served vocabulary is the app's four values, applied last so no path can write another word into it
    try:
        now = dt.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        now = dt.datetime.utcnow()
    statuses = normalise_statuses(out, now)
    _seeded = relabel_seeded_states(out)
    if _seeded:
        print('rows relabelled from a stub state to what they are: %d' % _seeded)

    # A proved correction lands before the read-time annotation, so the row is measured on the read that now backs it.
    _score_corr = load_score_corrections()
    _score_corrected = sum(apply_score_corrections(rec, _score_corr.get(rec.get('match_key'))) for rec in out)
    if _score_corrected:
        print('scores corrected from data/score_corrections.json: %d (superseded values kept on the row)'
              % _score_corrected)
    # the score is final here, so the cap on goal rows runs here. It used to run inside
    # finalise_scorers(), before this correction, and cut real goals to a superseded live read: 3-2 printed 1-1 and
    # 2-1 printed 0-1 on two finished matches.
    for rec in out:
        if isinstance(rec.get('scorers'), dict):
            _final_score = rec.get('score') or {'home': rec.get('score_home'), 'away': rec.get('score_away')}
            rec['scorers'] = cap_scorers_to_score(rec['scorers'], _final_score, label=rec.get('match_key') or '')
    # own goals: the label the scorer lanes do not set. Loaded once from the published detail documents and applied
    # on the final score, so this rule and the cap above read the same number.
    _og_sides = load_lineup_sides({r.get('match_key') for r in out if isinstance(r.get('scorers'), dict)})
    _og = 0
    for rec in out:
        if isinstance(rec.get('scorers'), dict):
            _og += label_own_goals(rec, _og_sides.get(rec.get('match_key')))
    if _og:
        print('own goals labelled from the other side\'s XI: %d' % _og)
    # a missed penalty is an event, not a goal, so it is added after the cap: the cap counts goals against the score
    _ev_by_key = {str((r or {}).get('match_key')): r for r in (events_rows or []) if isinstance(r, dict)}
    _missed = 0
    for rec in out:
        _missed += merge_missed_penalties(rec, _ev_by_key.get(str(rec.get('match_key'))))
    if _missed:
        print('missed penalties published from match_events.json: %d' % _missed)
    apply_announced_commentators(out)
    _photos_withheld, _photo_ids_unresolved, _name_variants = \
        a_photo_belongs_to_the_name_beside_it(out, events_rows)
    if _photos_withheld or _photo_ids_unresolved or _name_variants:
        print('a photo whose id names another player withheld: %d (photo ids not resolved: %d, one player under '
              'two spellings: %d)' % (_photos_withheld, _photo_ids_unresolved, _name_variants))
    _goals_derived = take_a_score_the_document_derived_from_its_goals(out)
    pass_order.ran('take_a_score_the_document_derived_from_its_goals',
                   reads_computed=('score_home', 'score_away'),
                   writes=('score', 'score_home', 'score_away'))
    if _goals_derived:
        print("a score read off the document's own goal list taken by the centre: %d" % _goals_derived)
    # below the goals pass on purpose: a score taken from the goal list arrived after this pass had already run, so
    # those rows were never measured for how long before the whistle their score was read.
    annotate_score_read(out)
    pass_order.ran('annotate_score_read', reads_computed=('score_home', 'score_away'),
                   writes=('score_read_minutes', 'score_read_before_end'))
    # 2026-12-15 11:34 Cairo (parent): the second witness for a list the row withheld. Runs before the pass that
    # owns `goals_state`, so a row that takes the document's list is counted `recorded` by the same rule as any
    # other row - the state is never written by this pass.
    _doc_goals = a_withheld_goal_list_gives_way_to_the_documents(out)
    print('goals from the document: %d row(s) took the list their own document states (score disagreed on %d, '
          'document list short on %d, no document on %d)'
          % (_doc_goals['taken'], _doc_goals['score_disagrees'], _doc_goals['list_short'], _doc_goals['no_document']))
    annotate_goals_state(out, page_keys=load_filgoal_page_keys())
    pass_order.ran('annotate_goals_state', reads_computed=('score',), writes=('goals_state',))
    annotate_score_verification(out)
    pass_order.ran('annotate_score_verification', reads_computed=('score',), writes=('score_verification',))
    score_state_counts = annotate_score_state(out)
    # `kickoff_utc` and `status` are carried from the source, not computed by a pass in this build, and `pass_order`
    # refuses a pass that claims to read a field nobody computes. Run 50371387125 failed the centre twice with
    # "annotate_score_state reads kickoff_utc, computed by no pass in this build". Only the two fields a pass writes
    # are declared here.
    pass_order.ran('annotate_score_state', reads_computed=('score_home', 'score_away'),
                   writes=('score_state',))
    score_source_counts = annotate_score_source_state(out)
    pass_order.ran('annotate_score_source_state',
                   reads_computed=('score', 'score_verification', 'score_read_url'),
                   writes=('score_source_state',))
    # The marking reads score_source_state, so it runs after the pass that computes it. It used to sit eleven lines
    # above it, and the field it read was the value the previous build left in the document: the rows it hid were
    # the previous build's verdict, one build behind. That is why the same code hid 52 finished rows on the worker's
    # document and 8 on the repo copy at the same minute - different previous documents, not different data.
    mark_an_unverified_score_in_the_centre(out)
    pass_order.ran('mark_an_unverified_score_in_the_centre', reads_computed=('score_source_state',),
                   writes=('score_verified', 'score_unproven', 'score_note_ar'))
    _events_disagree = mark_a_score_its_events_contradict(out, events_rows)
    pass_order.ran('mark_a_score_its_events_contradict',
                   reads_computed=('score', 'score_read_url'),
                   writes=('score_verified', 'score_unproven', 'score_note_ar'))
    no_row_is_published_without_a_state(out)
    pass_order.ran('no_row_is_published_without_a_state', reads_computed=('status',), writes=('status',))
    drop_rows_the_app_cannot_place(out)
    pass_order.ran('drop_rows_the_app_cannot_place', reads_computed=('status', 'score'),
                   writes=('stale_unknown_dropped',))
    # a field nothing writes is a value from a build that no longer runs, and it reads like a live one
    _dead = drop_fields_with_no_writer(out)
    if _dead:
        print('a field nothing writes removed from the served rows: %d value(s) (%s)'
              % (_dead, ', '.join(DEAD_FIELDS)))

    # A referee name publishes only with the page it was read off. The wiring above gives every lane that has a page
    # the chance to carry it; this is where the file decides what a name without one is worth, and where an empty
    # field stops reading as "no referee". Runs on the final row set, before the guards read the rows.
    _lv_by_key = {}
    for _lv in live_rows or []:
        for _k in [_lv.get('match_key')] + list(_lv.get('legacy_keys') or []):
            if _k:
                _lv_by_key.setdefault(_k, _lv)

    def lv_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k in _lv_by_key:
                return _lv_by_key[k]
        return None

    _ref = {}
    # the referee the details lane read off the fixture's own page fills a row the centre has no name for: the same
    # carry the stadium already takes from that lane, with the page and the read time behind the name. Runs before the
    # settle, so a filled name is held to the same rule as every other referee the wiring above wrote.
    _dr_by_key = load_match_details_referees()
    _ref_filled = 0
    for rec in out:
        _dr = _dr_by_key.get(rec.get('match_key'))
        if _dr:
            _ref_filled += apply_details_referee(rec, _dr)
    if _ref_filled:
        print('referee: %d name(s) filled from match_details, each with the page and the read time behind it'
              % _ref_filled)
    for rec in out:
        _pages = [p for p in (vr_of(rec), ys_of(rec), lv_of(rec), v365_of(rec)) if isinstance(p, dict)]
        _state = settle_referee(rec, _pages)
        _ref[_state] = _ref.get(_state, 0) + 1
    print('referee: witnessed %d | removed_unwitnessed %d | not_read %d | sources_read_none_named_one %d | '
          'named_in_latin_only %d' % (_ref.get('witnessed', 0), _ref.get(REFEREE_REMOVED, 0),
                                      _ref.get(REFEREE_NOT_READ, 0), _ref.get(REFEREE_PAGE_HAS_NONE, 0),
                                      _ref.get(REFEREE_LATIN_ONLY, 0)))
    print('365scores game page: read for %d row(s) · stadium filled %d · referee filled %d · latin-only name kept on the row %d'
          ' · score proved by the same page %d' % (v365_counts[3], v365_counts[0], v365_counts[1], v365_counts[2],
                                                  score_proof[0]))
    _sw_rows = sum(1 for rec in out if str(rec.get('status') or '').lower() == 'finished'
                   and str(rec.get('score_read_at_utc') or '').strip())
    print('finished score sweep: stamped %d row(s) from the sweep record · finished rows carrying a read stamp %d'
          % (sweep_stamped[0], _sw_rows))
    # and the name the row says was built by rule comes off, after the settle above has finished reading the field
    _gen_ref = sum(drop_generated_referee(rec) for rec in out)
    if _gen_ref:
        print('referee: %d name(s) built by rule not published (the Latin spelling stays on the row)' % _gen_ref)
    _kept_ref = sum(1 for rec in out if rec.get('referee_generated_kept'))
    if _kept_ref:
        print('referee generated kept for want of a Latin alternative: %d row(s)' % _kept_ref)

    # the round and the stadium take the same discipline: one form, and the page behind the value. Both are written
    # on the final row set, next to the referee, so no lane can leave either in the shape it arrived in.
    _ys_pages = load_ys_match_pages()
    _ys_frozen_pages = load_frozen_ys_match_pages()
    _ch_by_key = {}
    for _ch in channels_rows or []:
        for _k in [_ch.get('match_key')] + list(_ch.get('legacy_keys') or []):
            if _k:
                _ch_by_key.setdefault(_k, _ch)

    def ch_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in _ch_by_key:
                return _ch_by_key[k]
        return None

    def ys_page_of(rec):
        """The live layer's page for this row, or the frozen read when the layer has none.

        Pipeline parent 2026-12-10: the referee never comes from here (it is read off the live layer by
        `apply_ys_ref`), so this index only feeds the round and the stadium, and those two may fall back to the
        frozen copy. Every page carries `page_source` so the row can say which read stands behind it.
        """
        _ch = ch_of(rec)
        if not _ch:
            return None
        _mid = str(_ch.get('ys_match_id') or '')
        _live = _ys_pages.get(_mid)
        if _live:
            return dict(_live, page_source='live')
        _frozen = _ys_frozen_pages.get(_mid)
        return dict(_frozen) if _frozen else None

    _fg_rounds = load_filgoal_rounds()[0]
    _dv_by_key = load_match_details_venues()
    _dc_by_key = load_match_details_coaches()

    def dv_of(rec):
        for k in [rec.get('match_key')] + list(rec.get('legacy_keys') or []):
            if k and k in _dv_by_key:
                return _dv_by_key[k]
        return None

    _ref_page = [0, 0]
    for rec in out:
        _page = ys_page_of(rec)
        clear_page_labels(rec)
        apply_details_venue(rec, dv_of(rec))
        apply_ys_page_stadium(rec, _page)
        _ref_fill, _ref_stale = apply_ys_page_referee(rec, _page)
        _ref_page[0] += _ref_fill
        _ref_page[1] += _ref_stale
        settle_round(rec, _page)
        # The round the lanes already hold and the row does not draw: the ysscores page first, because it is the page
        # this build already read and the one every other round on the file is shaped to, then the filgoal page.
        apply_ys_page_round(rec, _page)
        apply_filgoal_round(rec, _fg_rounds.get(rec.get('match_key')))
        _fg_here = _fg_rounds.get(rec.get('match_key'))
        if _fg_here and (rec.get('round_ar') or '').strip() and round_witnessed(rec) \
                and not same_round(_fg_here['stage'], rec['round_ar']):
            # two dated sources naming the stage differently is recorded, not resolved in silence: the page's round
            # stays on the row because it is the one the file shapes every round to, and the other is kept.
            rec['round_alt'] = {'value': _fg_here['stage'], 'source': 'filgoal_match_page',
                                'source_url': _fg_here['source_url'], 'read_at_utc': _fg_here['read_at_utc']}
        settle_round_line(rec)
        settle_round_source(rec)
        _stad_state = settle_stadium(
            rec, [p for p in (vr_of(rec), ys_of(rec), lv_of(rec), _page, v365_of(rec)) if isinstance(p, dict)],
            latin=stadium_latin_alternative(rec, dv_of(rec)))
        # which page read stands behind the stadium field on this row: the fill lanes are named in
        # stadium_ar_provenance, and this says whether the page that judged the blank was the live one or the frozen copy
        if _page is not None and _stad_state in (STADIUM_PAGE_HAS_NONE, LATIN_ONLY):
            rec['stadium_source'] = _page.get('page_source') or 'live'
        _dc = _dc_by_key.get(rec.get('match_key'))
        apply_details_coaches(rec, _dc)
        settle_coach_line(rec, _dc)
        annotate_competition_provenance(rec, ch_of(rec), _page)

    # Pipeline parent 2026-12-10: the number that says when the frozen copy can go. A row whose round or stadium
    # rests on it is a row that would lose the value when the file is removed, so the file stays until both are zero.
    _rnd_src, _stad_src = {}, {}
    for rec in out:
        _rnd_src[rec.get('round_source') or 'no_page'] = _rnd_src.get(rec.get('round_source') or 'no_page', 0) + 1
        _stad_src[rec.get('stadium_source') or 'no_page'] = _stad_src.get(rec.get('stadium_source') or 'no_page', 0) + 1
    print('round source on the published rows: %s' % ', '.join('%s %d' % kv for kv in sorted(_rnd_src.items())))
    print('stadium source on the published rows: %s' % ', '.join('%s %d' % kv for kv in sorted(_stad_src.items())))
    # Pipeline parent 2026-12-12: the referee now comes from the page as well, so the line says which page and how
    # many names a stale read kept off the card. A refusal counted here is the threshold working, not a gap.
    _ref_src = {}
    for rec in out:
        _p = rec.get('referee_ar_provenance') or {}
        _ref_src[_p.get('source') or 'no_referee'] = _ref_src.get(_p.get('source') or 'no_referee', 0) + 1
    print('referee source on the published rows: %s'
          % ', '.join('%s %d' % kv for kv in sorted(_ref_src.items())))
    print('referee from the ysscores page: filled %d | refused_stale %d (a read older than %d hours is not '
          'published; the page lane re-reads every page inside 2 days)'
          % (_ref_page[0], _ref_page[1], VALUE_FRESH_HOURS))

    # a key with no kickoff time is not a match key: hold the row out of matches[] with its reason instead of
    # serving a row the app cannot place. A row comes back on its own once its key carries a time.
    # a row that publishes a kickoff cannot also claim the time is unknown. The
    # not_announced contract is written while the source has no time, and when the source announced one the claim
    # stayed behind - eight rows carried both, so the centre served a real kickoff next to a card saying the time
    # was not announced. The pair is broken here, where the file is written, so no upstream path can leave it.
    for rec in out:
        if rec.get('kickoff_utc') and (rec.get('kickoff_time_unknown')
                                       or rec.get('kickoff_state') == 'not_announced'):
            rec['kickoff_time_unknown'] = False
            rec.pop('kickoff_state', None)
            rec.pop('kickoff_reason_ar', None)
            rec.pop('kickoff_date_unknown', None)
            rec.pop('kickoff_date_window', None)
    # a derived record is rebuilt, never inherited. This list used to start from the
    # previous file's held[], so it carried keys from builds whose rows no longer exist - and it went to zero
    # whenever the previous doc came from the worker's route, which has no held key at all. A record that
    # disappears when the source changes is not a record, and its zero reads as "nothing held" when it means
    # "no record". Every entry below is written by this build, for a row this build saw.
    held = []
    usable = []
    for rec in out:
        if key_has_time(rec.get('match_key')):
            usable.append(rec)
            continue
        _prev_row = {r.get('match_key'): r for r in prev_rows}.get(rec.get('match_key')) or {}
        if (rec.get('kickoff_time_unknown') or rec.get('kickoff_state') == 'not_announced'
                or _prev_row.get('kickoff_time_unknown') or _prev_row.get('kickoff_state') == 'not_announced'):
            for _f, _v in _prev_row.items():
                if _f.startswith('kickoff_') and _v not in (None, '') and rec.get(_f) in (None, ''):
                    rec[_f] = _v
            # a row the kickoff contract already publishes as not_announced carries its
            # reason on it (kickoff_time_unknown, kickoff_reason_ar) and the documented date|NA|home|away key. Holding
            # it here deleted a real fixture from the file - Raja v Al Ahly, Real Madrid v Levante, Malaga v Real
            # Madrid, Agosto v Al Ahly, Real Madrid v Betis - and the published file had carried all five. A row with
            # a written reason is not a row to hide.
            usable.append(rec)
            # A row this branch publishes is not held: `held` means "this build kept the row out", and an entry for
            # a row that is in matches[] says the opposite of what happened. The reason belongs on the row, and the
            # row carries it (kickoff_time_unknown, kickoff_state, kickoff_reason_ar), so nothing is lost by not
            # repeating it here.
            continue
        if (rec.get('status') or '') == 'postponed':
            # a postponed fixture with no announced kickoff is a real match with a real
            # state, and holding it out of matches[] does not protect the app from an odd key - it deletes a match the
            # user is looking for. He knows it is postponed; what he must not find is nothing at all. So it is
            # published, flagged, and the reason stays in held[] as a record rather than as a gate.
            rec['kickoff_time_unknown'] = True
            usable.append(rec)
            # Published, so not held: same rule as the branch above. The postponed state is on the row itself.
            continue
        held = [h for h in held if h.get('match_key') != rec.get('match_key')]
        held.append({'match_key': rec.get('match_key'),
                     'reason': 'match_key carries no kickoff time (the source has not announced one)',
                     'row': rec})
    held_keys = [h['match_key'] for h in held if not any(r.get('match_key') == h['match_key'] for r in usable)]
    out = usable

    in_scope, hidden, fav_ids = load_scope()
    out, scope_dropped, scope_unknown = drop_out_of_scope(out, in_scope, fav_ids, hidden)
    if scope_unknown:
        print('scope: %d competition string(s) the table has never classified - kept, not deleted: %s'
              % (len(scope_unknown), '; '.join(scope_unknown)))
    # the floor every guard compares against is the published rows that are still in scope: a row deleted for being
    # outside his 34 cannot be a field that "went backwards", or the drop could never publish
    dropped_keys = {d['match_key'] for d in scope_dropped}
    prev_in_scope = [r for r in prev_rows if r.get('match_key') not in dropped_keys]
    # 2026-12-13 (parent 22:37): a row with no kickoff_utc is not published in matches[]. It is dropped HERE, before
    # the shrink guard, and it goes into held[] whole with its reason - the shape the guard already allows for a key
    # that carries no time. Dropping it after the guard is what stopped the lane: the first build refused with
    # "refusing to publish 792 rows over the published 806" and four runs in a row published nothing, because the
    # guard could not tell a deliberate drop from a lost row.
    _no_kickoff = drop_rows_without_a_kickoff(out)
    # kickoff_utc is not computed by any pass in this build - it arrives on the row base - so the declaration
    # says reads_previous, which is what it is. Declaring it as reads_computed stopped the lane a second time:
    # 'drop_rows_without_a_kickoff reads kickoff_utc, computed by no pass in this build' (run 49163238698).
    pass_order.ran('drop_rows_without_a_kickoff', reads_previous=('kickoff_utc',), writes=())
    if _no_kickoff:
        held.extend({'match_key': d['match_key'],
                     'reason': 'kickoff_utc is null: the row has no kickoff time to publish',
                     'row': next((r for r in prev_rows if r.get('match_key') == d['match_key']), d)}
                    for d in _no_kickoff)
        held_keys = [h['match_key'] for h in held if h['match_key'] not in {r.get('match_key') for r in out}]
    guard_rows(out, prev_in_scope, merged_keys, held_keys, [d['match_key'] for d in scope_dropped])
    guard_fields(out, prev_in_scope, merged_rows, family_keys(), held,
                 dropped_rows=STALE_UNKNOWN_DROPPED.get('full') or ())
    # 2026-12-11 (parent): this block used to write the cycle's own drop list over the file, and a cycle that dropped
    # 216 rows while a record of 365 stood on disk left 135 rows unexplained. The record is merged, not regenerated,
    # and it is written whenever the merge differs from what is on disk - including when a row came back in.
    try:
        with open(SCOPE_DROPPED_FILE, encoding='utf-8') as f:
            prev_dropped = (json.load(f) or {}).get('rows') or []
    except (OSError, ValueError):
        prev_dropped = []
    centre_keys_now = {r.get('match_key') for r in out if isinstance(r, dict)}
    merged_dropped = merge_scope_dropped(prev_dropped, scope_dropped, centre_keys_now)
    # Owner 2026-12-17 (parent 16:56 Cairo): the gap between the two published files, named. Computed here because
    # this is the first point where the centre's row set is final, and written to data/centre_gap.json by main().
    _gap = channels_rows_not_in_the_centre(channels_rows, out, hidden, in_scope)
    # Owner 2026-12-17 (parent 17:07 Cairo): one number for the gap mixed a defect with a decision. A fixture in one
    # of his 34 with no row here is a defect and must be zero; a fixture in a competition he told us to leave alone
    # is the fence working, and printing it beside the defect as one "gap" made 405 rows of expected silence read as
    # a shortfall. Three numbers, never one:
    #   in_scope_gap        a fixture in his 34 (or a string the table has never classified, which is kept by rule)
    #                       with no row here - this is the defect, and it must read 0
    #   out_of_scope        hidden in the alias table and not one of his three clubs: deleted on purpose
    #   channels_no_kickoff a channels row for a matchday with no time announced yet: a state of that file, not a
    #                       missing row here
    _gap_past = [g for g in _gap if _kickoff_passed(g.get('kickoff_utc'), stamp)]
    _in_scope_gap = [g for g in _gap if g['why'] in ('not_built', 'not_in_the_table')]
    _in_scope_gap_past = [g for g in _in_scope_gap if _kickoff_passed(g.get('kickoff_utc'), stamp)]
    _out_of_scope = [g for g in _gap if g['why'] == 'out_of_scope_34']
    _no_kickoff = [g for g in _gap if g['why'] == 'no_kickoff']
    _gap_by_why = {}
    for _g in _gap:
        _gap_by_why[_g['why']] = _gap_by_why.get(_g['why'], 0) + 1
    if scope_dropped:
        print('out of scope: %d row(s) deleted from the outputs (outside his 34, not one of his three clubs)'
              % len(scope_dropped))
    if merged_dropped != prev_dropped:
        try:
            with open(SCOPE_DROPPED_FILE, 'w', encoding='utf-8') as f:
                json.dump({'schema': 1, 'generated_at': now_utc(),
                           'note': ('rows deleted from match_center.json for being outside his 34 competitions. '
                                    'A match of Al Ahly, Real Madrid or Manchester United is never in this list: '
                                    'that exception is applied before the drop, by team id.'),
                           'rows': merged_dropped}, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print('scope: could not record the dropped rows (%s)' % e)

    # the cell the screen draws: a name a page stated, and a state on every row that has none. Runs after the scope
    # drop and after every guard that can take a name off a row, on the final row set, so the counts are the served
    # file's own and a name a guard removed cannot reappear here.
    # 2026-12-12 (parent): the Arabic spelling comes from the curated table, and it is applied here - after every
    # pass that writes `referee_latin` (the venue reference and the details feed) and before the cell settle, so the
    # state the row publishes follows the name it publishes instead of contradicting it.
    _ref_ar_table = load_referee_ar_table()
    _ref_curated = 0
    _ref_cells_fixed = [0]
    for rec in out:
        _ref_curated += apply_curated_referee_ar(rec, _ref_ar_table)
    if _ref_curated:
        print('referee_ar filled from data/referee_names_ar.json: %d row(s) of %d' % (_ref_curated, len(out)))

    # 2026-12-13 (parent 04:18): the early call runs before the passes that can put another lane's name back on the
    # row, and the cell settle then takes that name off as unwitnessed - which is how seven fixtures the referee file
    # names ended up with an empty cell. The file is read again here, where the row is otherwise final, so the name it
    # can prove is the name the settle sees.
    _refsrc_late = load_referee_source()
    _refsrc_filled = 0
    for rec in out:
        _refsrc_filled += apply_referee_source(rec, _refsrc_late.get(rec.get('match_key')))
    if _refsrc_filled:
        print('referee from data/referee_source.json, last pass: %d row(s) of %d walked' % (_refsrc_filled, len(out)))

    _pub = {}
    _ref_repaired = 0
    _ref_latin = 0
    _drl_by_key = load_match_details_referee_latin()
    _ref_unread = load_match_details_referee_unread()
    for rec in out:
        # the repair is decided on the row as it arrives, not on the state the settle returns: a row that also holds a
        # witnessed Latin name comes back as `named_in_latin_only`, and reading that as "nothing to repair" would
        # leave the Arabic name the details lane holds unused.
        _had_unwitnessed = bool((rec.get('referee_ar') or '').strip()) and not referee_witnessed(rec)
        _st = settle_referee_line(rec)
        if _had_unwitnessed:
            # a name the row carried with no page behind it comes off the cell. When the details lane holds this
            # fixture's referee with the page and the read time, the cell is repaired instead of left empty: the fill
            # above runs before the settle, so it saw the field occupied and skipped it, and the page-stated name
            # would otherwise never reach the row. What came off stays on the row in referee_dropped, so the repair
            # is visible next to the value it replaced.
            _dr = _dr_by_key.get(rec.get('match_key'))
            if _dr and apply_details_referee(rec, _dr):
                _ref_repaired += 1
                _st = settle_referee_line(rec)
            elif apply_curated_referee_ar(rec, _ref_ar_table):
                # the name came off because nothing on the row could say where it came from, and the curated table
                # holds this referee with its source on the entry: the row takes that one instead of going empty.
                _ref_curated += 1
                _st = settle_referee_line(rec)
        if not (rec.get('referee_ar') or '').strip():
            if apply_details_referee_latin(rec, _drl_by_key.get(rec.get('match_key'))):
                _ref_latin += 1
                _st = settle_referee_line(rec)
            # the state follows the names on the row, not the page that was read last: a row that holds a Latin name
            # with a page behind it says `named_in_latin_only`, whatever an earlier read of another page said. Rule 2
            # and 3 of LATIN_FALLBACK_FIELDS - the cell is not blank, and it is not "nobody knows" either.
            if (rec.get('referee_latin') or '').strip() and \
                    ((rec.get('referee_latin_provenance') or {}).get('source_url')):
                rec['referee_ar_absent'] = REFEREE_LATIN_ONLY
                _st = REFEREE_LATIN_ONLY
                # 2026-12-12 (parent): the row says which gap it is. `named_in_latin_only` on its own leaves a reader
                # unable to tell a referee nobody has an Arabic spelling for from one the build has not looked up,
                # so a Latin name the curated table does not hold says `no_source` beside the state.
                if not _ref_ar_table.get(((rec.get('referee_latin') or '').strip()).lower()):
                    rec['referee_ar_absent_reason'] = 'no_source'
                else:
                    rec.pop('referee_ar_absent_reason', None)
            elif rec.get('match_key') in _ref_unread:
                # a source for this field was never read, so "none named one" is not something this build can say
                rec['referee_ar_absent'] = REFEREE_NOT_READ
                _st = REFEREE_NOT_READ
        # the cell holds a name or a state, never both: a row that publishes a name and says the name is absent is
        # the contradiction the late map fill left behind on 13 rows of the served centre.
        if (rec.get('referee_ar') or '').strip() and rec.get('referee_ar_absent'):
            rec.pop('referee_ar_absent', None)
            _ref_cells_fixed[0] += 1
            _st = REFEREE_NAMED
        _pub[_st] = _pub.get(_st, 0) + 1
    if _ref_repaired:
        print('referee cell: %d row(s) repaired from match_details after an unwitnessed name came off the cell'
              % _ref_repaired)
    if _ref_latin:
        print('referee cell: %d Latin name(s) carried from match_details for a row with no Arabic name, each with the '
              'page and the read time behind it' % _ref_latin)
    if _ref_cells_fixed[0]:
        print('referee cell: %d row(s) carried a name and an absence at once, the absence came off' % _ref_cells_fixed[0])
    print('referee cell: named %d | removed_unwitnessed %d | removed_generated %d | not_read %d | '
          'sources_read_none_named_one %d | named_in_latin_only %d | not_published %d' % (
              _pub.get(REFEREE_NAMED, 0), _pub.get(REFEREE_ABSENT_REMOVED, 0), _pub.get(REFEREE_ABSENT_GENERATED, 0),
              _pub.get(REFEREE_NOT_READ, 0), _pub.get(REFEREE_PAGE_HAS_NONE, 0), _pub.get(REFEREE_LATIN_ONLY, 0),
              _pub.get('not_published', 0)))

    _bc_conflicts = []
    if channels_array:
        sat_by_ident = load_sat_layer()
        freq_idx = load_freq_index()
        for rec in out:
            chans = channels_for(rec, sat_by_ident, freq_idx)
            if chans:
                rec['channels'] = chans
            else:
                rec.pop('channels', None)
        _bc_conflicts = guard_channels_array(out, prev_rows, freq_idx)
        # 2026-12-15 (parent): the settle runs LAST, after the guard. It ran before it, and the guard - which
        # compares against the published array - put back what the settle had merged, so the served centre kept
        # drawing the same channel twice. The guard still runs over the same rule and the same floor; what changes
        # is that nothing after the settle can undo it. 2026-12-14 (parent): one entry per channel, one line per
        # satellite, and no null id the app cannot merge.
        _chan_settled = settle_channel_entries(out, freq_idx)
        print('channels[] settled: %d row(s) | %d duplicate entr(y/ies) merged | %d id(s) filled from the registry | '
              '%d line(s) dropped on one position | %d same line read twice | '
              '%d carried line(s) moved beside the entry | %d entr(y/ies) not drawn (no id, no line) | '
              '%d row(s) with no resolvable id'
              % (_chan_settled['rows'], _chan_settled['merged'], _chan_settled['id_filled'],
                 _chan_settled['lines_dropped'], _chan_settled['same_line_twice'],
                 _chan_settled['carried_moved'], _chan_settled['entries_not_drawn'],
                 _chan_settled['unresolved']))
        # 2026-12-12 (parent): `channel_ar` is the field the card shows and `channels` is the list the same row
        # publishes, and nothing made the first follow the second. Measured on the served file at 16:09:55Z: 445 of
        # 806 rows had an empty `channel_ar`, and 1 of them had a channel named in `channels` - so this derivation
        # fills one row, not 445, and the other 444 are a source gap rather than a missing derivation. It runs here,
        # after every path that can set a channel has run, so the flat field can never contradict the list beside
        # it. The row says where the name came from, because a derived name is not a name a page stated.
        _derived = 0
        for rec in out:
            if (rec.get('channel_ar') or '').strip():
                continue
            _first = next((c for c in (rec.get('channels') or [])
                           if isinstance(c, dict) and (c.get('name') or '').strip()), None)
            if not _first:
                continue
            # 2026-12-12: `registry_channel_name` returns None for a name it does not know, and an app name
            # ("تطبيق ثمانية") is not in the transponder registry - so the derivation wrote null over a row that
            # had a channel named on it. Measured on the 16:31:45Z build: 7 app-only rows came back with an empty
            # channel_ar after this line ran. The name the source wrote is the fallback.
            rec['channel_ar'] = registry_channel_name(_first['name']) or _first['name'].strip()
            rec['channel_ar_derived_from'] = 'channels[0]'
            _derived += 1
        print('channel_ar derived from channels[]: %d row(s) of %d walked' % (_derived, len(out)))
    else:
        for rec in out:  # off: the row carries exactly the fields it publishes today
            rec.pop('channels', None)

    # 2026-12-12 (parent): `commentator_ar` is null by design when `commentators[]` holds more than one entry, and
    # the card reads `commentator_ar` (LiveMatch.kt:920). Measured against the served centre at 16:25:40Z: the
    # commentator patch of 16:25Z blanked the flat field on 10 rows that had carried a name, all of them
    # `announced`. Where every named entry agrees on the name there is no choice to make, so the flat field takes
    # it and says where it came from. Where two entries name different people it stays null: picking one is a
    # decision about what the card shows, and the row is not the place to make it silently.
    # 2026-12-12 (parent): the flat field named one of two commentators when the list named two, because the fill
    # only ever ran on an empty field. Measured on the 16:31:45Z centre: 11 rows with two distinct names in
    # `commentators[]` carried one of them. Where the field names one of the listed people, the field becomes the
    # join in the list's order; where it names somebody the list does not, the row is left alone and counted,
    # because overwriting a name with two different names is not a repair this build can justify on its own.
    _c_joined, _c_third = 0, []
    for rec in out:
        _names = []
        for c in (rec.get('commentators') or []):
            if isinstance(c, dict):
                n = (c.get('commentator_ar') or '').strip()
                if n and n not in _names:
                    _names.append(n)
        if len(_names) < 2:
            continue
        _cur = (rec.get('commentator_ar') or '').strip()
        if _cur == ' · '.join(_names):
            continue
        if _cur and _cur not in _names:
            _c_third.append(rec.get('match_key'))
            continue
        rec['commentator_ar'] = ' · '.join(_names)
        rec['commentator_ar_joined'] = 'commentators[] names %d people for this fixture' % len(_names)
        _c_joined += 1
    print('commentator_ar joined from commentators[]: %d row(s) of %d walked, %d row(s) name somebody the list '
          'does not%s' % (_c_joined, len(out), len(_c_third),
                          (' (' + ', '.join(_c_third[:5]) + ')') if _c_third else ''))
    _c_restored = 0
    for rec in out:
        if (rec.get('commentator_ar') or '').strip():
            continue
        _names = []
        for c in (rec.get('commentators') or []):
            if isinstance(c, dict):
                n = (c.get('commentator_ar') or '').strip()
                if n and n not in _names:
                    _names.append(n)
        if not _names:
            continue
        # 2026-12-12 (parent): null means "no commentator", not "two of them and I could not pick". Two people
        # calling one match are both shown, in the order commentators[] names them, separated by a middle dot.
        # Measured on the centre at 16:25:40Z: 10 rows had a name in the list and null in the flat field, 8 of them
        # naming one person twice and 2 naming two different people.
        rec['commentator_ar'] = ' · '.join(_names)
        rec['commentator_ar_derived_from'] = ('commentators[] agree on one name' if len(_names) == 1
                                              else 'commentators[] name %d, in their order' % len(_names))
        _c_restored += 1
    print('commentator_ar filled from commentators[]: %d row(s) of %d walked' % (_c_restored, len(out)))

    # 2026-12-12 (parent): the same platform was printed four ways, so two users reading two fixtures of the same
    # app saw two different names for it. The card is Arabic and right-to-left, and a Latin spelling beside an
    # Arabic one is not a source difference - it is one thing written four times. This runs on `channel_ar`, the
    # field the card prints, after every path that can set a channel: the source spellings stay in `channels[]`,
    # so nothing a later lookup reads is rewritten.
    _renamed = {}
    for rec in out:
        _was = (rec.get('channel_ar') or '').strip()
        if not _was:
            continue
        _to = PLATFORM_AR.get(platform_key(_was))
        if _to and _to != _was:
            rec['channel_ar'] = _to
            rec['channel_ar_as_listed'] = _was
            _renamed[_was] = _renamed.get(_was, 0) + 1
    print('platform names unified on channel_ar: %d row(s) of %d walked%s'
          % (sum(_renamed.values()), len(out),
             (' (%s)' % ', '.join('%s->%s' % (k, PLATFORM_AR[platform_key(k)])
                                  for k in sorted(_renamed))) if _renamed else ''))

    # the postponed condition is checked on every row at the end of the build, after every path
    # that can set a status, so a tick word or a channel match_state cannot publish a postponement with no source.
    _unsup = enforce_postponed_support(out)
    if _unsup:
        print('postponed status refused: no reason and source behind the row (%d)' % _unsup)

    # the agreement word is checked on every row at the end of the build, after every
    # path that can set it, for the same reason the postponed check lives here - a label set on one path is not a
    # property of the file. This is where `corroborated` either names its two sources or stops claiming them.
    _downgraded = 0
    for rec in out:
        _was = rec.get('kickoff_source_agreement')
        _now = agreement_from_label(_was, rec)
        if _now != _was:
            rec['kickoff_source_agreement'] = _now
            _downgraded += 1
    if _downgraded:
        print('corroborated refused: no two named agreeing sources behind the row (%d)' % _downgraded)
    if carry_counts:
        print('kickoff source record carried onto rows: %s'
              % ' '.join('%s=%d' % kv for kv in sorted(carry_counts.items())))

    # a carried row can still hold a word for having nothing from a build that accepted it: the served centre has
    # nine `commentator_ar` rows saying «غير مدرج» today, and a writer that refuses the word only stops new ones.
    # Every text field a source fills is scrubbed here, on the row that is about to be published.
    _scrubbed = 0
    for _rec in out:
        for _f in TEXT_FIELDS:
            if isinstance(_rec.get(_f), str):
                _v = not_a_placeholder(_rec[_f])
                if _v is None:
                    _rec.pop(_f, None)
                    _scrubbed += 1
                elif _v != _rec[_f]:
                    _rec[_f] = _v
    if _scrubbed:
        print('placeholder values refused: %d field(s) on the served centre' % _scrubbed)
    doc = dict(prev_doc)
    doc['matches'] = out
    # a drop the file made is stated in the file, with the keys, so the gate can report it and a reader can find it
    doc['stale_unknown_dropped'] = {'at': now_utc(), 'count': STALE_UNKNOWN_DROPPED['count'],
                                    'rows': STALE_UNKNOWN_DROPPED['rows']}
    # 2026-12-13 (parent 22:37): the rows this build did not publish, named on the document, so the count and the
    # keys are readable from the file the app already fetches instead of only from the run's log.
    doc['not_published'] = {
        'no_kickoff_utc': {'count': len(_no_kickoff), 'rows': _no_kickoff},
        'score_unproven_by_events': {'count': _events_disagree},
    }
    # Owner 2026-12-12 (parent 18:06): the conflict list stays in the build log, not in the served file. Nothing
    # reads it - not the app, not a lane - and a field nobody reads that looks reassuring is worse than no field. The
    # file the app downloads carries what the screen draws; a diagnosis belongs in the run that made it.
    for _c in _bc_conflicts[:20]:
        print('broadcaster conflict: %s %s published=%s read=%s at=%s'
              % (_c.get('match_key'), _c.get('kind'), _c.get('published'), _c.get('read_this_cycle'),
                 _c.get('read_at_utc')))
    if len(_bc_conflicts) > 20:
        print('broadcaster conflicts: %d more not printed' % (len(_bc_conflicts) - 20))
    # the coach line is printed here, on the rows that are about to be published: the loop above settles every
    # candidate the lanes offered, and the rows that lose their place before the file is written would otherwise
    # be counted in a line a reader takes for the served centre.
    _cpub, _cfill = {}, 0
    for _rec in out:
        for _side, _st in settle_coach_line(_rec, _dc_by_key.get(_rec.get('match_key'))).items():
            _cpub[_st] = _cpub.get(_st, 0) + 1
        _cfill += sum(1 for _s, _f in COACH_FIELDS
                      if ((_rec.get(_f + '_provenance') or {}).get('source') == 'match_details'))
    print('coach on the published rows: named %d (from the details lane %d) | removed_unwitnessed %d | '
          'not_published %d | missing %d | not_read %d'
          % (_cpub.get('named', 0), _cfill, _cpub.get(REFEREE_ABSENT_REMOVED, 0),
             _cpub.get('not_published', 0), _cpub.get('missing', 0), _cpub.get('not_read', 0)))
    # the round line a reader compares to the file: the rounds drawn, and why the rest have none. The counters above
    # run over every candidate the lanes offered; a row that loses its place before the file is written would
    # otherwise be counted in a figure taken for the served centre.
    _rp = {}
    for _rec in out:
        _st = ROUND_NAMED if (_rec.get('round_ar') or '').strip() else (_rec.get('round_ar_absent') or ROUND_NOT_READ)
        _rp[_st] = _rp.get(_st, 0) + 1
    _rsrc, _sp, _cprov = {}, {}, {}
    for _rec in out:
        if (_rec.get('round_ar') or '').strip():
            _k = (_rec.get('round_ar_provenance') or {}).get('source') or 'unrecorded'
            _rsrc[_k] = _rsrc.get(_k, 0) + 1
        _drawn = (_rec.get('stadium_ar') or '').strip()
        _k = 'named' if _drawn else (_rec.get('stadium_ar_absent') or STADIUM_NOT_READ)
        _sp[_k] = _sp.get(_k, 0) + 1
        if _drawn and ((_rec.get('stadium_ar_provenance') or {}).get('source') == 'match_details'):
            _sp['from_match_details'] = _sp.get('from_match_details', 0) + 1
        _k = (_rec.get('competition_ar_provenance') or {}).get('source') or 'none'
        _cprov[_k] = _cprov.get(_k, 0) + 1
    print('round on the published rows: drawn %d (filgoal page %d, ysscores page %d, other %d) | '
          'removed_unwitnessed %d | not_read %d | page_has_no_round %d | two sources named it differently %d'
          % (_rp.get(ROUND_NAMED, 0), _rsrc.get('filgoal_match_page', 0), _rsrc.get('ys_match_page', 0),
             sum(v for k, v in _rsrc.items() if k not in ('filgoal_match_page', 'ys_match_page')),
             _rp.get(ROUND_ABSENT_REMOVED, 0), _rp.get(ROUND_NOT_READ, 0), _rp.get(ROUND_PAGE_HAS_NONE, 0),
             sum(1 for _rec in out if _rec.get('round_alt'))))
    print('stadium on the published rows: named %d (from the details lane %d) | not_published %d | not_read %d | '
          'page_has_no_stadium %d | named_in_latin_only %d'
          % (_sp.get('named', 0), _sp.get('from_match_details', 0), _sp.get(STADIUM_NOT_PUBLISHED, 0),
             _sp.get(STADIUM_NOT_READ, 0), _sp.get(STADIUM_PAGE_HAS_NONE, 0), _sp.get(LATIN_ONLY, 0)))
    print('stadium name_source on the published rows: %d generated (removed), %d unrecorded (kept, question open) | '
          'generated kept for want of a Latin alternative %d'
          % (sum(1 for _rec in out if (_rec.get('stadium_dropped') or {}).get('name_source') == 'generated'),
             sum(1 for _rec in out if (_rec.get('stadium_ar_provenance') or {}).get('name_source') == 'unrecorded'),
             sum(1 for _rec in out if _rec.get('stadium_generated_kept'))))
    print('competition provenance on the published rows: %s'
          % ', '.join('%s %d' % kv for kv in sorted(_cprov.items())))
    _carried = carry_published_read(out, prev_rows)
    doc['carried_no_read'] = carry_mark.no_read_block(out)
    doc['carried_stale'] = carry_mark.stale_block(out)
    if _carried:
        print('reads carried from the published file: %d row(s)' % len(_carried))
        for _key, _new, _old in _carried:
            print('  carried %s: this build had %s, the published file had %s' % (_key, _new, _old))
    if held:
        doc['held'] = held
    else:
        doc.pop('held', None)
    no_ids = no_team_id_rows(out)
    if no_ids:
        doc['no_team_id'] = no_ids
    else:
        doc.pop('no_team_id', None)
    # Owner 2026-12-13: every absent field carries a reason, written last so it covers every path that set a
    # state - the referee line, the stadium line, and the rows carried from the published file.
    if (fill_the_goal_list_from_the_other_sources(out) or {}).get('added'):
        # The fill runs after annotate_goals_state (line ~10239), so the state and the count it computed describe the
        # list before the pages named their goals. Recomputed here by the pass that owns them, so goals_state,
        # goals_missing and the published list are always written from the same list.
        annotate_goals_state(out)
    mark_the_goal_lists_that_do_not_add_up(out)
    settle_absent_reasons(out)
    doc['schema'] = prev_doc.get('schema') or 4
    doc['block'] = prev_doc.get('block') or 'match_center'
    # Owner 2026-12-13 (parent): the published file has to say how much it withheld, in the file, not only in the
    # run's log. Measured that night: 430 rows were deleted for being outside his 34 and the published centre
    # carried no number for them at all, so a reader asking "is my competition here?" had to open a side file or a
    # log line. `follow_filter.counts.not_followed` reads 0 for a reason that is true and unhelpful: it counts the
    # rows that survived the drop, and every row that did not is already gone by the time it runs. This block is the
    # other half, and it carries the denominator so "38 fixtures missing on 17-18 December" is a number on the file
    # instead of a discovery.
    _drop_by_comp = {}
    for _d in (merged_dropped or []):
        _c = str(_d.get('competition_ar') or _d.get('competition') or '(unnamed)')
        _drop_by_comp[_c] = _drop_by_comp.get(_c, 0) + 1
    doc['counts'] = {
        'rows': len(out),
        # 2026-12-13 (parent): `contradicted` was written on the rows and counted nowhere, so a score two sources
        # disagree about was invisible to anyone reading the counts - and zero in a counter is a measurement only
        # when the counter exists. The four words here are the whole field's vocabulary, so a reader can see that
        # nothing was checked instead of reading a missing key as a clean run.
        'score_source_state': dict(score_source_counts or {}),
        'score_contradicted': (score_source_counts or {}).get('contradicted', 0),
        'scope_dropped_rows': len(merged_dropped or []),
        'scope_dropped_competitions': len(_drop_by_comp),
        'scope_dropped_by_competition': dict(sorted(_drop_by_comp.items(), key=lambda kv: (-kv[1], kv[0]))),
        'scope_unresolved_strings_this_run': sorted(scope_unknown or ()),
        # Owner 2026-12-17 (parent 17:07 Cairo): the gap split by what it means. `in_scope_gap` is the only one that
        # is a defect; `out_of_scope` is his own fence; `channels_no_kickoff` is a state of the channels file.
        'in_scope_gap': len(_in_scope_gap),
        'in_scope_gap_past_kickoff': len(_in_scope_gap_past),
        'out_of_scope': len(_out_of_scope),
        'channels_no_kickoff': len(_no_kickoff),
        'in_channels_not_in_centre_total': len(_gap),
        'in_channels_not_in_centre_by_why': dict(sorted(_gap_by_why.items())),
        'in_scope_gap_rule': ('a fixture match_channels.json carries with no row here. in_scope_gap = one of his 34 '
                              '(or a string the alias table has never classified, which the rule keeps and flags) '
                              'and no row: a defect in this builder, and it must be 0. out_of_scope = hidden in '
                              'data/competition_alias_table.json and not one of his three clubs: deleted on purpose, '
                              'not a shortfall. channels_no_kickoff = the channels row is a matchday with no time '
                              'announced yet: a state of that file. The rows are listed by name in '
                              'data/centre_gap.json.'),
        'scope_rule': ('a row is deleted only when its competition is hidden in data/competition_alias_table.json '
                       'and the fixture is not one of his three clubs (matched by team id, never by name). A string '
                       'the table has never classified is kept and flagged, never deleted. The record of every '
                       'dropped row is data/scope_dropped.json; follow_filter.counts counts the rows that survived '
                       'this drop, not the ones it removed.'),
    }
    print('counts: rows %d · scope_dropped_rows %d across %d competition(s) · unclassified strings this run %d'
          % (len(out), len(merged_dropped or []), len(_drop_by_comp), len(scope_unknown or ())))
    print('in_scope_gap: %d fixture(s) in his 34 with no centre row (%d past kickoff) · out_of_scope %d · '
          'channels_no_kickoff %d · total %d'
          % (len(_in_scope_gap), len(_in_scope_gap_past), len(_out_of_scope), len(_no_kickoff), len(_gap)))
    if _in_scope_gap:
        print('::error:: %d fixture(s) in his 34 have no centre row: %s'
              % (len(_in_scope_gap), ', '.join('%s %s vs %s' % (g.get('match_key'), g.get('home_ar'),
                                                               g.get('away_ar'))
                                               for g in _in_scope_gap[:5])))
    for _g in _in_scope_gap_past[:10]:
        print('  in scope, not in the centre: %s · %s vs %s · %s'
              % (_g.get('match_key'), _g.get('home_ar'), _g.get('away_ar'), _g.get('competition_ar')))
    # 2026-12-13 (parent): the file is written from source reads and carried only `updated_at`, which is derived
    # from the content and can stand still for hours while nothing new is read. `last_read_at` is the newest read a
    # row in this file stands on, written by the one function that owns the read clock.
    _age = stamp_status_age(out)
    print('status_as_of: stamped %d row(s), %d with a written reason' % (_age['stamped'], _age['absent']))
    feed_stamp.stamp_read_clock(doc, newest_read(out))
    # the marker is derived from the content, not from the clock. It used to be the build
    # second, so two different files written in the same second carried the same stamp - which is how a served
    # centre with nine filled team ids and a repo centre without them both read 10:00:00Z.
    _body = {k: v for k, v in doc.items() if k not in ('updated_at', 'updated')}
    _prev = {k: v for k, v in prev_doc.items() if k not in ('updated_at', 'updated')}
    if _body == _prev:
        doc['updated_at'] = prev_doc.get('updated_at')
    elif prev_doc.get('updated_at') == stamp:
        # two different bodies inside the same second: the clock alone cannot tell them apart, so the marker
        # carries a digest of the body it describes. Only in this collision case, so ordinary markers stay plain.
        doc['updated_at'] = '%s#%s' % (stamp, hashlib.sha256(
            json.dumps(_body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8])
    else:
        doc['updated_at'] = stamp
    summary = dict(rows=len(out), previous_rows=len(prev_rows), added=len(added_from_channels),
                   live_matched=len(live_for), scorers_matched=len(sc_for),
                   ticks=len(ticks), venue_filled=venue_filled[0], venue_layer=len(vr_rows),
                   referee_from_ys=ys_ref_filled[0], ys_layer=len(ys_rows),
                   score_backfilled=score_filled[0], score_backfill_rows=len(sb_rows),
                   corrections=corrections_applied, merged=len(merged_keys), held=len(held_keys),
                   ids_refused=refused_ids, kickoff_labels_moved=statuses['labels_moved'],
                   status_unresolved=len(statuses['unresolved']),
                   legacy_keys_kept=legacy_kept, legacy_keys_rejected=legacy_rejected,
                   legacy_keys_own_key_dropped=legacy_own_dropped,
                   rekeyed_to_ids=rekeyed_to_ids,
                   in_channels_not_in_centre=_gap)
    return doc, summary


def _as_of(rec):
    """The newest read a row stands on: its score's as_of, or its own read_at_utc when the score is silent."""
    s = rec.get('score')
    if isinstance(s, dict) and s.get('as_of'):
        return str(s['as_of'])
    return str(rec.get('read_at_utc') or '') or None


def _ts(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


# 2026-12-14 (parent 14:12 Cairo): the published status had no age. `score.as_of` says when the score was read and
# `status_as_of` was not written at all - the served centre carried the key on 0 of 859 rows, so a screen could not
# tell a status read a minute ago from one read five days ago, and «طازة» and «قديم» looked the same. The stamp is the
# read that produced the status, in the same ISO shape as `score.as_of`; a row with no read behind it publishes
# `null` AND a written reason, never a guess and never the build clock.
STATUS_AGE_FIELDS = ('channel_state_read_at', 'read_at_utc', 'score_read_at_utc')


# 2026-12-15 (parent 17:17 Cairo): a row that says `live` was being stamped from the FIRST field that carried any
# time, so an old `channel_state_read_at` won over a fresh `read_at_utc` and the served centre carried a live row with
# `status_as_of` 38 hours old and `updated_at` null while the tick had read it seconds earlier (measured on
# 2026-12-15|14:50|ys:101911|ys:101919 and 2026-12-15|15:00|ys:178268|ys:316504: centre minute 16 and 5 against tick
# minute 24 and 13, both stamped 2026-12-14T00:52:43Z). A live row is stamped by the read that produced it, on every
# read - not by whichever field happened to be first in a tuple.
LIVE_STATUSES = ('live', 'in_play', 'ht', '1h', '2h', 'et', 'p')


def stamp_status_age(rows):
    """`status_as_of` on every row, from the NEWEST read that stated the status, plus the reason when there is none.

    A row whose status is live also takes `updated_at` from that same read, so the pair that a reader uses to judge
    freshness cannot disagree with each other or with the minute the row carries.
    """
    stamped = absent = 0
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        best = None
        for field in STATUS_AGE_FIELDS:
            value = rec.get(field)
            if isinstance(value, str) and value.strip():
                got = _ts(value)
                if best is None or (got is not None and (best[0] is None or got > best[0])):
                    best = (got, value, field)
        if best is not None:
            rec['status_as_of'] = best[1]
            rec['status_as_of_source'] = best[2]
            rec.pop('status_as_of_absent', None)
            if str(rec.get('status') or '').strip().lower() in LIVE_STATUSES:
                prev = _ts(rec.get('updated_at') or '')
                if prev is None or best[0] is None or best[0] > prev:
                    rec['updated_at'] = best[1]
            stamped += 1
        else:
            rec['status_as_of'] = None
            rec['status_as_of_absent'] = (
                'no_read_stamped_this_row: none of %s carries a time on this row, so the status it publishes has '
                'no «since when»; the build clock is not used for it' % ', '.join(STATUS_AGE_FIELDS))
            absent += 1
    return {'stamped': stamped, 'absent': absent}


def newest_read(rows):
    """The newest as_of in a file, compared as a time when it parses and as a string when it does not."""
    best = None
    for rec in rows or []:
        raw = _as_of(rec)
        if not raw:
            continue
        got = _ts(raw)
        if best is None:
            best = (got, raw)
        elif got is not None and best[0] is not None and got > best[0]:
            best = (got, raw)
        elif got is None and best[0] is None and raw > best[1]:
            best = (got, raw)
    return best[1] if best else None


READ_CARRY_FIELDS = ('score', 'score_home', 'score_away', 'score_as_of_utc', 'read_at_utc',
                     'score_is_current', 'score_source_state')


def carry_published_read(rows, prev_rows):
    """Keep a read the published file already carries when this build has nothing newer for that row.

    2026-12-09: the live lane published a 2026-12-09T02:52:26.271Z read for one row
    (2026-12-08|20:00|ys:10260|ys:178475) and a later rebuild of match_live.json from a frozen input dropped it, so
    the centre's own input could no longer reach that read. refuses_older_read then compared the whole rebuild
    against that one row and refused 1064 rows for thirty minutes, eleven runs in a row.

    A read that happened and was published is a fact, and a build that has nothing newer keeps it rather than
    losing it. The guard is not weakened: it still refuses a build that would publish an older read, and after this
    carry the build no longer would. Returns the rows it carried, so the run says how many depend on it.
    """
    was = {}
    for rec in prev_rows or []:
        key = rec.get('match_key')
        if key:
            was[key] = rec
    carried = []
    for rec in rows or []:
        old = was.get(rec.get('match_key'))
        if old is None:
            continue
        new_read, old_read = _as_of(rec), _as_of(old)
        if not new_read or not old_read:
            continue
        new_ts, old_ts = _ts(new_read), _ts(old_read)
        if new_ts is None or old_ts is None or new_ts >= old_ts:
            continue
        for field in READ_CARRY_FIELDS:
            if field in old:
                rec[field] = old[field]
        rec['read_carried_from_published'] = old_read
        # the values copied beside that read say which file they came from and which
        # read they rest on, so a stale row is one number instead of a flag.
        carry_mark.mark(rec, 'match_center.json', old_read)
        carried.append((rec.get('match_key'), new_read, old_read))
    return carried


def rows_older_than_published(new_rows, published_rows):
    """Rows whose read went backwards against the file this build would replace, by match_key."""
    old = {}
    for rec in published_rows or []:
        key = rec.get('match_key')
        if key:
            old[key] = _ts(_as_of(rec))
    older = []
    for rec in new_rows or []:
        key = rec.get('match_key')
        was = old.get(key)
        now = _ts(_as_of(rec))
        if was is not None and now is not None and now < was:
            older.append((key, _as_of(rec), was.isoformat().replace('+00:00', 'Z')))
    return older


def refuses_older_read(new_rows, published_rows):
    """2026-12-09: a rebuild may not publish reads older than the file it replaces.

    updated_at moves on every build even when the data went backwards, which is how the centre lost twelve
    finished rows at 22:22Z on 2026-12-08 - a lane rebuilt from a read it had taken minutes earlier and wrote it
    over a newer published file. The marker is not the comparison; the newest read is.
    """
    new_max = newest_read(new_rows)
    old_max = newest_read(published_rows)
    if new_max and old_max and _ts(new_max) is not None and _ts(old_max) is not None and _ts(new_max) < _ts(old_max):
        return True, 'REFUSED: the newest read in this build is %s and the published file carries %s; nothing ' \
                     'written, the published file stays' % (new_max, old_max)
    return False, 'reads: newest as_of %s, the file it replaces %s | rows whose read went backwards: %d' % (
        new_max or '-', old_max or '-', len(rows_older_than_published(new_rows, published_rows)))


# a build that finds nothing newer than the published file is not a
# failure when nothing is on the pitch. The live lane reads hourly, so an older read with no live row in
# the published file is the correct state of the world, not a regression - twelve red runs on 09 December
# were exactly that, and a red light that means "nothing happened" is how a real outage gets missed.
# The same comparison with a live row in the published file, a file this build would thin, or a read more
# than LIVE_READ_MAX_LAG_HOURS behind stays red. Six hours: the live lane fires hourly, so six runs in a
# row producing no read at all is a feed that is down, and the longest benign overnight gap in the served
# file is under four hours.
LIVE_READ_MAX_LAG_HOURS = 6


def classify_older_read(new_rows, published_rows):
    """'ok' | 'no_new_live_read' | 'refused', with the line to print."""
    refused, line = refuses_older_read(new_rows, published_rows)
    if not refused:
        return 'ok', line
    new_max, old_max = newest_read(new_rows), newest_read(published_rows)
    if _ts(new_max) is None or _ts(old_max) is None:
        return 'refused', line + ' | one of the two reads has no timestamp to compare'
    lag = (_ts(old_max) - _ts(new_max)).total_seconds() / 3600.0
    live = [r for r in (published_rows or []) if str(r.get('status') or '').strip().lower() in ('live', 'ht')]
    thinner = len(new_rows or []) < len(published_rows or [])
    if not live and not thinner and lag <= LIVE_READ_MAX_LAG_HOURS:
        return 'no_new_live_read', (
            'no_new_live_read: nothing is on the pitch - the published file carries no live row and this build '
            'read nothing newer (%s against %s, %.1fh behind); the published file stays, nothing is written'
            % (new_max, old_max, lag))
    why = []
    if live:
        why.append('%d live row(s) in the published file' % len(live))
    if thinner:
        why.append('this build would thin %d rows to %d' % (len(published_rows or []), len(new_rows or [])))
    if lag > LIVE_READ_MAX_LAG_HOURS:
        why.append('the read is %.1fh behind, over the %dh limit' % (lag, LIVE_READ_MAX_LAG_HOURS))
    return 'refused', line + ' | ' + '; '.join(why)


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


# The instant this build last read a source over HTTP. Parent 2026-12-14: match_center.json shipped with no read
# stamp, so scripts/guard_read_at.py failed on it and the file could not say whether a cycle had looked at all. The
# stamp is taken here, where the read happens, and never from the build clock at write time.
LAST_READ_AT = None


def fetch(url):
    global LAST_READ_AT
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        LAST_READ_AT = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
        return json.loads(r.read().decode('utf-8'))


def apply_one_competition_name(rows, one_name=None):
    """One competition, one name: the pipe rule first, then the name his own list publishes for it.

    . Both steps are the same rule applied to every row however the value arrived, and a
    row inherited from the previous file carries its name just as a fresh channel record does. The second step is
    the one that closes two names for one competition on one screen: the label the row already carried is the
    spelling his list does not use. The name it replaced stays on the row, so nothing is lost.

    Returns (rows whose label was joined by the feed, rows moved to the name his list publishes).
    """
    one_name = one_name or {}
    named = 0
    to_his_list = 0
    for rec in rows:
        was = rec.get('competition_ar')
        now = competition_display.display_ar(was)
        if now != was:
            rec['competition_ar'] = now
            if not rec.get('competition_note'):
                rec['competition_note'] = 'was "%s" in the feed' % was
            named += 1
        one = one_name.get(now)
        if one and one != now:
            rec['competition_ar'] = one
            rec['competition_ar_renamed_from'] = now
            # the row says the label it prints is his own list's name for the competition, not the feed's spelling
            prov = rec.get('competition_ar_provenance')
            if not isinstance(prov, dict):
                prov = rec['competition_ar_provenance'] = {'source': 'carried_forward',
                                                           'source_label': 'match_center.json'}
            prov['display_name_from'] = 'competition_standings.json#his_list_name'
            prov['renamed_from'] = now
            if not rec.get('competition_note'):
                rec['competition_note'] = 'was "%s" in the feed' % now
            to_his_list += 1
    return named, to_his_list


REF_READ_AGE_ABSENT = 'the reading behind this name carries no time, so its age is not stated'


def _hours_between(stamp, read):
    """Hours from `read` to `stamp`, both written as 'YYYY-mm-ddTHH:MM:SSZ'. None when either will not parse."""
    try:
        a = dt.datetime.strptime(str(read)[:19], '%Y-%m-%dT%H:%M:%S')
        b = dt.datetime.strptime(str(stamp)[:19], '%Y-%m-%dT%H:%M:%S')
    except (ValueError, TypeError):
        return None
    return (b - a).total_seconds() / 3600.0


def referee_has_page_source(prov):
    """A label or a review date is not a timestamped source-page read."""
    if not isinstance(prov, dict) or not str(prov.get('source') or '').strip():
        return False
    url = str(prov.get('source_url') or '')
    if prov.get('name_source') == 'generated' or prov.get('name_ar_source') in (
            'generated', 'reviewed_transliteration') or prov.get('value_source_banned_host'):
        return False
    if not re.match(r'^https?://[^/\s]+(?:/|$)', url) or publish_guard.is_banned_source(url):
        return False
    try:
        return dt.datetime.fromisoformat(str(prov.get('read_at_utc') or '').replace('Z', '+00:00')).tzinfo is not None
    except ValueError:
        return False


def settle_referee_source_contract(doc, previous_rows):
    """Keep unverifiable legacy names labelled unknown; never introduce a new one."""
    prior = {r['match_key']: r for r in previous_rows or [] if r.get('match_key')}
    sourced = total = 0
    for r in doc.get('matches') or []:
        old = prior.get(r.get('match_key')) or {}
        legacy = str(old.get('referee_ar') or '').strip()
        name = str(r.get('referee_ar') or '').strip()
        prov = r.get('referee_ar_provenance') or {}
        if name and referee_has_page_source(prov):
            sourced += 1
            total += 1
            continue
        dropped = r.get('referee_dropped') or {}
        old_prov = old.get('referee_ar_provenance') or {}
        if (legacy and not referee_has_page_source(old_prov)
                and old_prov.get('name_source') != 'generated'
                and old_prov.get('name_ar_source') != 'generated'
                and not old.get('referee_generated_kept')
                and (name == legacy or (not name and dropped.get('value') == legacy
                                        and dropped.get('reason') == REFEREE_ABSENT_REMOVED))):
            # Retain the audit record, not an unsupported claim about a read.
            old_claim = dict(old_prov.get('previous_claim') or old_prov)
            if old_claim == {'source': None}:
                old_claim = {}
            r['referee_ar'] = legacy
            r['referee_ar_provenance'] = {'source': None}
            if old_claim:
                r['referee_ar_provenance']['previous_claim'] = old_claim
            r['referee_ar_witness'] = 'unknown'
            r.pop('referee_ar_absent', None)
            r.pop('referee_ar_absent_reason', None)
            _clear_absent(r, 'referee_ar')
            total += 1
        elif name:
            r['referee_dropped'] = {'value': name, 'reason': REFEREE_ABSENT_REMOVED,
                                    'provenance': dict(prov)}
            r['referee_ar'] = None
            r['referee_ar_provenance'] = {'source': None}
            r.pop('referee_ar_witness', None)
            r['referee_ar_absent'] = REFEREE_LATIN_ONLY if r.get('referee_latin') else REFEREE_ABSENT_REMOVED
            r['referee_ar_absent_reason'] = 'name_not_witnessed'
    # Owner 2026-12-13 (parent): `referee_with_source` counted a row that carries a provenance *object*, and a
    # `live_lane` provenance is not a source, so 312 was never the number of names with a source. `referee_total`
    # counted names while the side file counted all 806 rows under the same word. Two names for two numbers is a
    # wrong number reaching the card, so both are gone. The four counters below replace them and say what they
    # measure in the name itself.
    return sourced, total


REFEREE_SOURCE_LABEL = 'data/referee_source.json'


def _lane_of(label):
    """The lane a provenance label names, short enough to read as a counter key.

    `data/referee_names_ar.json` and `match_details/2026_12_01_10_00_ys_1_ys_2.json` are both a lane, and the
    second one is one lane with 60 different file names. Counting the file name would print 60 counters of 1 and
    hide the answer, which is which lane supplied the name.
    """
    text = str(label or '').strip()
    if not text:
        return ''
    if text.startswith('match_details/'):
        return 'match_details'
    if text.endswith('.json'):
        text = text[:-5]
    if text.startswith('data/'):
        text = text[5:]
    return text


def referee_counters(doc):
    """How many fixtures name a referee, and who supplied each name.

    Owner 2026-12-13 (parent 03:37): the first pair of counters said `without_source` for a name that has a
    source, just not this file - 319 read as "319 names with nothing behind them" when 108 of them came from
    `match_live.json`. The names now say which lane supplied the name, and `referee_name_no_provenance` is the
    only counter that claims a name has nothing behind it.

      centre_rows                       every row in the file, so the rest can be read over a denominator
      fixtures_with_referee             rows whose referee_ar holds a name, after every fill has run
      referee_name_from_source_file     names data/referee_source.json supplied
      referee_name_from_other_lane      names another lane supplied, with the lane breakdown beside it
      referee_name_no_provenance        names with no source named at all - the only "no source" number
    """
    rows = doc.get('matches') or []
    named = 0
    from_file = 0
    lanes = {}
    no_provenance = 0
    for r in rows:
        if not isinstance(r, dict) or not str(r.get('referee_ar') or '').strip():
            continue
        named += 1
        prov = r.get('referee_ar_provenance') or {}
        label = str(prov.get('source_label') or '').strip()
        if label == REFEREE_SOURCE_LABEL:
            from_file += 1
            continue
        lane = _lane_of(label)
        if not lane:
            no_provenance += 1
            continue
        lanes[lane] = lanes.get(lane, 0) + 1
    return {'centre_rows': len(rows),
            'fixtures_with_referee': named,
            'referee_name_from_source_file': from_file,
            'referee_name_from_other_lane': sum(lanes.values()),
            'referee_name_from_other_lane_by_source': dict(sorted(lanes.items(), key=lambda kv: (-kv[1], kv[0]))),
            'referee_name_no_provenance': no_provenance}


# ---- what the screen may show as the referee, by where the match is --------------------------------------
# Owner 2026-12-13 (parent): "stale" is not a defect in itself, it is a defect in its timing against the match.
# A referee is announced 24-48 hours before kickoff, so a match five days out has no name because none was
# announced yet, not because this lane failed to read one; and for a match that has finished, a read taken after
# it is a witness to who actually took charge, not a guess. Two rules, then, and the row says which one dropped
# the name so nobody has to guess that either:
#   * a match that has not started: the name is shown only when it is witnessed and was read inside the 48 hours
#     before kickoff. Otherwise it is withheld with `sources_not_announced`, `not_reread`, `unwitnessed` or
#     `no_read_time`;
#   * a match that has finished: a read after kickoff is fine. Only an unwitnessed name, or one with no read time
#     at all, is withheld.
# The value is not deleted: it moves to `referee_ar_withheld`, so the name we read is still on the row for the next
# build and for anyone checking why the screen shows nothing.
REFEREE_ANNOUNCE_WINDOW_HOURS = 48
REFEREE_GATE_REASONS = ('sources_not_announced', 'not_reread', 'unwitnessed', 'no_read_time', 'read_after_kickoff')


def gate_referee_and_venue_by_state(doc):
    """Withhold a referee the match state does not support, and a stadium with no read behind it.

    Owner 2026-12-13 (parent): measured on the served centre that day - 806 rows, 346 carrying `referee_ar`, of
    which 225 were stale and 44 unwitnessed. Reported as one number that is 42.9% "has a referee"; under the two
    rules above it is 274 of 379 finished matches and 8 of 31 matches starting in the next 48 hours. The venue
    rule is the one the owner set separately: a stadium is announced a week ahead and stays true, so the 24-hour
    reading rule does not apply to it - only a carried value or one with no read time is withheld.

    Returns (referees kept, referees withheld, venues kept, venues withheld).
    """
    kept_ref = withheld_ref = kept_venue = withheld_venue = 0
    for rec in doc.get('matches') or []:
        name = (rec.get('referee_ar') or '').strip()
        if name:
            prov = rec.get('referee_ar_provenance')
            prov = prov if isinstance(prov, dict) else {}
            read = prov.get('read_at_utc')
            kick = rec.get('kickoff_utc')
            reason = None
            if rec.get('referee_ar_unwitnessed'):
                reason = 'unwitnessed'
            elif not read:
                reason = 'no_read_time'
            elif str(rec.get('status') or '') != 'finished':
                hours = _hours_between(kick, read) if kick else None
                if hours is None:
                    reason = 'no_read_time'
                elif hours < 0:
                    reason = 'read_after_kickoff'
                elif hours > REFEREE_ANNOUNCE_WINDOW_HOURS:
                    reason = 'sources_not_announced'
            if reason:
                rec['referee_ar_withheld'] = name
                rec['referee_ar'] = None
                rec['referee_state'] = reason
                withheld_ref += 1
            else:
                if rec.get('referee_state') in REFEREE_GATE_REASONS:
                    rec.pop('referee_state', None)
                kept_ref += 1
        venue = (rec.get('stadium_ar') or '').strip()
        if venue:
            prov = rec.get('stadium_ar_provenance')
            prov = prov if isinstance(prov, dict) else {}
            reason = None
            if prov.get('carried') or str(prov.get('state') or '') == 'carried':
                reason = 'carried'
            elif not prov.get('read_at_utc'):
                reason = 'no_read_time'
            if reason:
                rec['stadium_ar_withheld'] = venue
                rec['stadium_ar'] = None
                rec['stadium_state'] = reason
                withheld_venue += 1
            else:
                rec.pop('stadium_state', None)
                kept_venue += 1
    return kept_ref, withheld_ref, kept_venue, withheld_venue


def settle_referee_reading(doc, stamp=None):
    """The Arabic referee stays on the row and says how old its reading is (parent 2026-12-10, third patch).

    The field was never wrong; publishing it with no age was. The app reads `referee_ar` from this file and no reader
    reads the referee out of the details document yet, so the age travels to the place the reader is:
    `referee_ar_stale_reading` is true when the read behind the name is older than this build,
    `referee_ar_read_age_hours` says by how much, and a name whose provenance carries no time gets neither - it says
    why in `referee_ar_read_age_absent`, because an invented age beside a real name is the defect this is closing.

    The fields carry the referee prefix because a row holds several dated values (venue, round, channels); a bare
    `read_age_hours` would not say which reading it describes.

    Returns (rows read for this build, rows whose reading is older, rows with no read time).
    """
    fresh = stale = no_read = 0
    for rec in doc.get('matches') or []:
        if not (rec.get('referee_ar') or '').strip():
            continue
        prov = rec.get('referee_ar_provenance')
        read = prov.get('read_at_utc') if isinstance(prov, dict) else None
        if not read:
            rec.pop('referee_ar_stale_reading', None)
            rec.pop('referee_ar_read_age_hours', None)
            rec['referee_ar_read_age_absent'] = REF_READ_AGE_ABSENT
            no_read += 1
            continue
        rec.pop('referee_ar_read_age_absent', None)
        age = _hours_between(stamp, read) if stamp else None
        if age is None:
            rec['referee_ar_stale_reading'] = True
            rec.pop('referee_ar_read_age_hours', None)
            stale += 1
            continue
        if age < 0:
            age = 0.0
        # One threshold for one meaning. This said `age > 0`, so a name read five hours ago was "stale" while the
        # same file calls a commentator, a referee and a stadium value fresh for `VALUE_FRESH_HOURS` (24). Measured
        # 2026-12-12: 241 rows carried the flag, and 81 of them had a read under 24 hours old - a third of the flag
        # was the flag disagreeing with the file's own definition of fresh, not a stale reading.
        rec['referee_ar_stale_reading'] = age > VALUE_FRESH_HOURS
        rec['referee_ar_read_age_hours'] = round(age, 1)
        if age > VALUE_FRESH_HOURS:
            stale += 1
        else:
            fresh += 1
    return fresh, stale, no_read
# ---------------------------------------------------------------- how old each served value is
# Owner 2026-12-10 (parent 15:00): 166 of the 275 served commentator values carried no read date at all, and 49
# of the 50 referee values on an upcoming match carried none either - so a value read four days ago and one read
# four minutes ago looked identical on the row. The four fields below say, for each value the card prints, when
# it was read, how old that is, and whether it is live or stored. A row never loses a value because its source
# went quiet: the stored value stays with its age, and a value nobody ever read says `missing` instead of the
# empty field that reads as "this match has no commentator".
# One Arabic name per platform. Measured on the centre at 16:25:40Z: ستارزبلاي 26 / StarzPlay 9 /
# stc tv / StarzPlay 6 / Starz Play Sports 1 1 are one app; إم بي سي شاهد رياضة 40 / MBC شاهد | رياضة 29 /
# MBC شاهد 4 are one app; إس تي سي تي في 8 / STC TV 4 are one app. A platform whose Arabic name is not known here
# keeps the spelling the source gave it: guessing an Arabic name is worse than a Latin one, because a wrong Arabic
# name reads as a fact.
PLATFORM_VARIANTS = (
    ('ستارزبلاي', ('ستارزبلاي', 'StarzPlay', 'stc tv / StarzPlay', 'Starz Play Sports 1')),
    ('شاهد', ('إم بي سي شاهد رياضة', 'MBC شاهد | رياضة', 'MBC شاهد')),
    ('STC TV', ('إس تي سي تي في', 'STC TV')),
    ('شاشا', ('منصة شاشا',)),
    ('تود', ('تود',)),
    ('ثمانية', ('تطبيق ثمانية',)),
)


def platform_key(name):
    """The spelling-insensitive key a platform name is matched on: no spaces, no punctuation, Arabic letters folded.

    Folding is the set the page matcher uses for club names (ا/أ/إ/آ, ي/ى, ه/ة, غ/ج), because a platform is written
    by the same sources that write club names and the same letters move.
    """
    s = str(name or '').strip().lower()
    s = re.sub(r'[\s|/\\\-_.()\[\]]+', '', s)
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ى', 'ي'), ('ة', 'ه'), ('غ', 'ج')):
        s = s.replace(a, b)
    return s


PLATFORM_AR = {platform_key(v): name for name, variants in PLATFORM_VARIANTS for v in variants}


VALUE_FIELDS = (('commentator', 'commentator_ar', ('commentator_provenance',)),
                ('referee', 'referee_ar', ('referee_ar_provenance', 'referee_latin_provenance')),
                ('stadium', 'stadium_ar', ('stadium_ar_provenance',)))
VALUE_FRESH_HOURS = 24
# 2026-12-12 (parent): a fixed 24-hour window is the wrong clock for a value that is announced on the source's own
# schedule. Measured on the served centre: the shortest gap between a name appearing and kickoff was 1.9 hours and
# the median 46.4, so no single window can say whether a read is old. A value is `stale` when a read point has
# passed since it was read - the points being the moment the fixture enters the lane's 7-day horizon and then
# T-48h, T-6h and T-1h. Before any point has passed nothing is late, and a value read inside the horizon stays
# fresh until the next point, however many hours that is.
READ_POINTS_BEFORE_KICKOFF_H = (168, 48, 6, 1)


def latest_read_point(kickoff, now):
    """The most recent read point that has already passed for this fixture, as an ISO stamp, or None.

    None means the fixture has no kickoff or has not reached its first point, and in both cases no read can be
    late yet: the caller falls back to the plain age rule, which is all a row without a clock can support.

    The stamps compared here are the times THIS repo read a value (`read_at_utc` in the row's provenance), not the
    time the source announced it. The source does not publish an announcement time, so a lead measured from these
    stamps is "when we read the name", and a report that prints it as "when the source announced it" is wrong by
    however long the name sat on the page before a lane visited it. Measured 2026-12-12: referee reads on future
    fixtures sit at a median 83.8 hours before kickoff and on finished ones a median 80 hours after it.
    """
    k = str(kickoff or '').strip()
    if len(k) < 19:
        return None
    try:
        kd = dt.datetime.strptime(k[:19], '%Y-%m-%dT%H:%M:%S')
        nd = dt.datetime.strptime(str(now)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return None
    passed = [kd - dt.timedelta(hours=h) for h in READ_POINTS_BEFORE_KICKOFF_H]
    passed = [p for p in passed if p <= nd]
    if not passed:
        return None
    return max(passed).strftime('%Y-%m-%dT%H:%M:%SZ')


def _value_prov(rec, keys):
    for k in keys:
        p = rec.get(k)
        if isinstance(p, dict) and (p.get('read_at_utc') or p.get('source') or p.get('source_label')):
            return p
    return {}


def _hours_since(now, stamp):
    try:
        d = dt.datetime.strptime(str(stamp)[:19], '%Y-%m-%dT%H:%M:%S')
        n = dt.datetime.strptime(str(now)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return None
    return (n - d).total_seconds() / 3600.0


def comparable_rows(rs):
    """The rows as the content-change guard sees them: the fields that move on every build are left out.

    `kickoff_passed_s` moves with the clock, and so does `values{}.value_age_hours` - the read date it is
    measured from does not, and that date stays in the file. A guard compared on either would see a change on
    every run and the file would rewrite itself every half hour for nothing.
    """
    def _strip(r):
        r = {k: v for k, v in (r or {}).items() if k != 'kickoff_passed_s'}
        vals = r.get('values')
        if isinstance(vals, dict):
            r['values'] = {f: {k2: v2 for k2, v2 in (b or {}).items() if k2 != 'value_age_hours'}
                           for f, b in vals.items()}
        return r
    return json.dumps([_strip(r) for r in (rs or [])], ensure_ascii=False, sort_keys=True)


def settle_score_verified(rows):
    """One rule for score_verified, applied to every row on every build.

    The contract (owner 2026-12-14 16:37 Cairo):
      * a row with no score at all -> None. No number, no verdict.
      * a row with a score that is not proven -> False.
      * a proven score -> True.
    null means "this row has no score", never "not sure".

    What was actually broken on the 2026-12-14T14:34Z centre, measured with jq over the key and not by reading the file:
    469 rows carried the key (378 true, 24 false, 67 null) and 390 rows carried no key at all. All 67 nulls had no score
    (`score` absent or both sides null), so their value already matched the rule - the defect was that the other 390
    no-score rows omitted the key instead of writing null, which made the three states read as four. Every one of the
    24 rows carrying score_unproven and score_note_ar was already False; none of them was hiding inside the nulls.
    """
    fixed = 0
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        sc = rec.get('score') or {}
        has = isinstance(sc, dict) and sc.get('home') is not None and sc.get('away') is not None
        want = None if not has else (True if rec.get('score_verified') is True else False)
        if rec.get('score_verified') != want:
            fixed += 1
        rec['score_verified'] = want
    return fixed


def clear_a_score_that_did_not_change(rows):
    """`score_was` says the score moved. When it did not move, it is a lie on the row.

    Owner 2026-12-15 01:31 Cairo: a `score_was` that equals the published `score` reads to the app as "the score
    changed", so the row shakes and looks updated when nothing happened. Measured on the 2026-12-14T23:22:21Z
    centre with jq over the key: 61 rows carried `score_was` and 59 of them held the same numbers as `score`
    (only 2 rows, `2026-12-13|16:15|ys:9851|ys:9829` and `2026-12-13|16:00|ys:6585|ys:5936`, record a real move).

    The rule: `score_was` is null unless it differs from `score`. Nothing here writes `score`, and nothing here
    touches `score_note_ar` - that is a different mark with its own meaning.
    """
    cleared = 0
    kept = 0
    for rec in rows or []:
        if not isinstance(rec, dict) or rec.get('score_was') is None:
            continue
        was = rec.get('score_was')
        sc = rec.get('score') or {}
        if not isinstance(was, dict) or not isinstance(sc, dict):
            continue
        if was.get('home') is None or was.get('away') is None:
            continue
        if sc.get('home') is None or sc.get('away') is None:
            # No published score to compare against: leave the record alone rather than call it a non-move.
            kept += 1
            continue
        if was.get('home') == sc.get('home') and was.get('away') == sc.get('away'):
            rec['score_was'] = None
            cleared += 1
        else:
            kept += 1
    return cleared, kept


def sync_kickoff_gmt(rows):
    """Make kickoff_gmt a copy of kickoff_utc instead of a second claim that can drift.

    kickoff_gmt is the same fact in another field. Every path that corrected a kickoff updated kickoff_utc and
    left kickoff_gmt on the old value, so 16 rows on the 2026-12-14T12:18:50Z build carried two different times
    eleven hours apart on the same row. Deriving it here, on every build, is the only way the two stay equal.
    """
    fixed = 0
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        ku = rec.get('kickoff_utc')
        if not isinstance(ku, str) or len(ku) < 16:
            continue
        want = ku[11:16]
        if rec.get('kickoff_gmt') != want:
            if rec.get('kickoff_gmt') is not None:
                rec['kickoff_gmt_was'] = rec.get('kickoff_gmt')
            rec['kickoff_gmt'] = want
            fixed += 1
    return fixed


def fill_channel_ar_from_a_named_tv_channel(rows):
    """`channel_ar` gets the TV channel the row already knows, when the slot is empty.

    Owner 2026-12-16 19:49 Cairo (parent): seven of the twelve announced rows that carried no `channel_ar` name a
    TV channel in `channels[]` - with a confirmed satellite line on three of them - and the slot stayed empty. On
    three of those seven the app had taken `channel_primary`, so the real channel was never written anywhere a
    reader looks. That is the derived-value defect this file keeps meeting: a fact is held on the row and never
    reaches the field that shows it.

    Filled only from a `kind: tv` entry with a name, and only when `channel_ar` is empty - never over a value a
    source put there. The name is the channel's own, so nothing is invented.
    """
    n = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        if str(rec.get('channel_ar') or '').strip():
            continue
        for c in (rec.get('channels') or []):
            if not isinstance(c, dict):
                continue
            name = str(c.get('name') or '').strip()
            if str(c.get('kind') or '') == 'tv' and name:
                rec['channel_ar'] = name
                rec.setdefault('channel_ar_from', 'channels[] kind=tv')
                n += 1
                break
    return n


def registry_platform_names():
    """Every name the registry calls an application, folded both ways the name index folds it.

    Measured 2026-12-17 (parent 20:32 Cairo): 60 rows in the served centre carried a platform name in `channel_ar`
    - 56 «شاهد» and 4 «تود» - while the registry's own entry for «شاهد» is `kind: app` with `app_only`. A name is a
    platform when the registry says so, never because it looks like one.
    """
    out = set()
    try:
        rows = json.load(open(REGISTRY, encoding='utf-8')).get('channels') or []
    except (OSError, ValueError):
        return out
    for c in rows:
        if not isinstance(c, dict):
            continue
        if str(c.get('kind') or '').strip() != 'app' and not c.get('app_only'):
            continue
        for s in [c.get('channel_ar'), c.get('channel_id'), c.get('ledger_name')] + list(c.get('aliases_ar') or []):
            if s:
                out.add(norm_channel(s))
                k = _name_key.key(s)
                if k:
                    out.add(k)
    return out


APP_SUFFIX = ' · تطبيق'


def app_display(name):
    """What the channel line prints when the only way to watch is an application.

    Parent 2026-12-17 23:02 Cairo: «شلنا الاسم من المكان اللي بيتعرض» - emptying `channel_ar` to keep the slot clean
    left 15 rows (2 of them live) with a blank channel line on the card, because the card reads `channel_ar` and
    nothing else. So the app's name goes into `channel_ar` WITH a word that says it is an app: «شاهد · تطبيق».
    `channel_app` keeps the bare name for anything that wants to match on it.
    """
    n = str(name or '').strip()
    if not n:
        return ''
    return n if n.endswith(APP_SUFFIX) else n + APP_SUFFIX


def channel_display_for(rec):
    """What the channel line prints for a row whose carrier is an application: (value, is_app).

    The row's own television channel wins; the app is printed only when the row carries no television channel at
    all. Parent 2026-12-17 23:33 Cairo: on the 21:27:50Z centre all 12 rows with an empty slot carried a tv entry,
    so printing the app on them would have named a platform where a real channel was known.
    """
    tv = next((c for c in (rec.get('channels') or []) if isinstance(c, dict)
               and str(c.get('kind') or '') == 'tv' and str(c.get('name') or '').strip()), None)
    if tv:
        return (registry_channel_name(tv['name']) or str(tv['name']).strip()), False
    # Parent 2026-12-18 00:07 Cairo: a carrier that is not an app is a channel the card can print. A row whose
    # list carries a discovered channel (M+ LaLiga 4) and the app that also shows it was printing the app, and
    # `channel_primary` - the same question asked by the other field - printed the channel: the two fields have to
    # answer the same way, so a non-app carrier comes before the app here too.
    other = next((c for c in (rec.get('channels') or []) if isinstance(c, dict)
                  and str(c.get('kind') or '') not in ('', 'app')
                  and str(c.get('name') or '').strip()), None)
    if other:
        return (registry_channel_name(other['name']) or str(other['name']).strip()), False
    nm = str(rec.get('channel_app') or rec.get('channel_ar_platform_removed') or '').strip()
    return ((app_display(nm) if nm else ''), True)


def choose_channel_primary_from_the_row_channels(rows, platforms=None):
    """`channel_primary` names a television channel before a platform, and never contradicts `channel_ar`.

    Parent 2026-12-18 00:07 Cairo: the slot was the source's first broadcast, and the source lists the app first,
    so both live rows carried «MBC شاهد» in `channel_primary` while `channels[]` carried Eleven Sports 1 /
    Eleven Sports 2. The rule is the row's own `kind: tv` entry first, then any other carrier, and the app last.
    A row whose list holds no television channel at all carries the app's name with the same « · تطبيق» suffix
    `channel_ar` uses, so the two fields never say different things.

    Returns (rows_whose_primary_changed, rows_left_on_an_app_only).
    """
    changed, app_only = 0, 0
    plats = platforms if platforms is not None else registry_platform_names()
    for rec in rows:
        chans = [c for c in (rec.get('channels') or [])
                 if isinstance(c, dict) and str(c.get('name') or '').strip()]
        ar = str(rec.get('channel_ar') or '').strip()
        if not chans:
            # a row with no `channels[]` array still prints a carrier, and the other field said nothing: it says the
            # same thing now (9 rows on the 21:48:38Z centre had a name and an empty `channel_primary`).
            if ar and str(rec.get('channel_primary') or '').strip() != ar:
                rec['channel_primary'] = ar
                changed += 1
            continue
        tv = [c for c in chans if str(c.get('kind') or '').strip() == 'tv']
        app = [c for c in chans if str(c.get('kind') or '').strip() == 'app']
        other = [c for c in chans if c not in tv and c not in app]
        cur = str(rec.get('channel_primary') or '').strip()
        if ar:
            # the row already prints a carrier in the field the card reads: the other field says the same thing.
            # A television channel wins there already, and a row with no television channel prints the app with
            # its « · تطبيق» suffix, so mirroring `channel_ar` is the priority order applied once, not twice.
            want = ar
        elif tv:
            want = str(tv[0]['name']).strip()
        elif other:
            want = str(other[0]['name']).strip()
        elif app:
            want = app_display(str(app[0]['name']).strip())
        else:
            continue
        if want.endswith(APP_SUFFIX):
            app_only += 1
        if cur != want:
            rec['channel_primary'] = want
            changed += 1
            if cur:
                rec['channel_primary_was'] = cur
                _cur_base = cur[:-len(APP_SUFFIX)].strip() if cur.endswith(APP_SUFFIX) else cur
                if platform_key(_cur_base) in PLATFORM_AR or _cur_base in plats:
                    rec['channel_primary_was_platform'] = True
    return changed, app_only


def clear_a_platform_name_from_the_channel_slot(rows, platforms=None):
    """A platform is not a channel: `channel_ar` never holds one.

    Parent 2026-12-17 20:32 Cairo: «المنصة مش قناة، وحط اسمها في خانة القناة بيخلّي الكارت يقول شاهد على ماتش ممكن
    يكون على قناة تلفزيون تانية أو ميكونش على حاجة», with the rule: `kind: app` leaves `channel_ar` empty, writes
    `channel_is_platform`, and puts the app's name in `channel_app`; `kind: tv` puts the channel's name in
    `channel_ar`. The same name in both fields shows a reader a channel that does not exist, so a name that goes to
    `channel_app` is removed from the slot, not copied into it.

    The value is not lost: it moves to `channel_app` and the value it replaced stays in
    `channel_ar_platform_removed`. A row that ends up with a TV channel in the slot in this same build (the fill pass
    runs after this one) does not keep the marker.
    """
    if platforms is None:
        platforms = registry_platform_names()
    removed = []
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        cur = str(rec.get('channel_ar') or '').strip()
        if not cur:
            continue
        if norm_channel(cur) not in platforms and _name_key.key(cur) not in platforms:
            continue
        rec['channel_ar_platform_removed'] = cur
        # the card reads `channel_ar`. If the row's own list carries a television channel, that channel is the
        # answer and the app is not printed at all; only a row with no television channel anywhere prints the app
        # with the word that says it is an app (parent 2026-12-17 23:02: «متسيبش الحقل اللي التطبيق بيقراه فاضي»).
        if not str(rec.get('channel_app') or '').strip():
            rec['channel_app'] = cur
        _val, _is_app = channel_display_for(rec)
        rec['channel_ar'] = _val
        if _is_app:
            rec['channel_is_platform'] = True
        else:
            rec.pop('channel_is_platform', None)
        removed.append({'match_key': rec.get('match_key'), 'home': rec.get('home_ar'), 'away': rec.get('away_ar'),
                        'was': cur})
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        cur = str(rec.get('channel_ar') or '').strip()
        if not cur:
            # a marker with no display string: the row's own television channel, else the app with its word
            if rec.get('channel_is_platform'):
                _val, _is_app = channel_display_for(rec)
                if _val:
                    rec['channel_ar'] = _val
                    if not _is_app:
                        rec.pop('channel_is_platform', None)
                else:
                    rec.pop('channel_is_platform', None)
            continue
        if rec.get('channel_is_platform'):
            if cur.endswith(APP_SUFFIX):
                continue
            if norm_channel(cur) in platforms or _name_key.key(cur) in platforms:
                # a bare platform name that an earlier pass wrote back: keep the name, add the marker word
                rec['channel_ar'] = app_display(cur)
                if not str(rec.get('channel_app') or '').strip():
                    rec['channel_app'] = cur
                continue
            rec.pop('channel_is_platform', None)  # a real channel reached the slot: the row is not app-only
    return removed


def derive_channel_app(rows):
    """`channel_app`: the app a reader has to open when the row names no TV channel at all.

    Owner 2026-12-16 19:49 Cairo (parent): «ثمانية» stood in the channel slot on seven rows and the owner
    complained about a platform name in a channel field. A platform is not a channel, so it stops being written
    into `channel_ar` - and a row whose only way to watch is an app needs somewhere to say so, or the card goes
    back to telling a reader nothing.

    Written only when the row carries NO TV channel and no `channel_ar`. The name comes off `channels[].kind`,
    which is the only place this file records what a channel is.
    """
    n = 0
    for rec in rows or ():
        if not isinstance(rec, dict):
            continue
        chans = [c for c in (rec.get('channels') or []) if isinstance(c, dict)]
        apps = [str(c.get('name')).strip() for c in chans
                if str(c.get('kind') or '') == 'app' and str(c.get('name') or '').strip()]
        tv = [c for c in chans if str(c.get('kind') or '') == 'tv' and str(c.get('name') or '').strip()]
        want = apps[0] if apps and not tv and not str(rec.get('channel_ar') or '').strip() else None
        if want:
            if rec.get('channel_app') != want:
                rec['channel_app'] = want
                n += 1
        elif 'channel_app' in rec:
            rec.pop('channel_app', None)
    return n


def attach_value_ages(rows, now=None):
    """`values{}` on every row: the read date, its age, the state and the source, for each value the card prints.

    `fresh` is a value read inside the last 24 hours, `stale` one read before that, `stored` a value that exists
    with no read date on it (we cannot say it is live, so it is not presented as live), and `missing` a value
    nobody ever read - the one case where the card says «مش متاح» instead of printing an empty line.
    """
    now = now or now_utc()
    counts = {}
    for rec in rows:
        block = {}
        for field, key, prov_keys in VALUE_FIELDS:
            value = (rec.get(key) or '').strip()
            prov = _value_prov(rec, prov_keys)
            read = (prov.get('read_at_utc') or '').strip() or None
            age = _hours_since(now, read) if read else None
            source = (prov.get('source_label') or prov.get('source') or '').strip() or None
            if not value:
                state = 'missing'
            elif age is None:
                state = 'stored'
            else:
                # a fixture that has not reached its first read point cannot have a late read: the plain age rule
                # is for a row with no kickoff at all, which has no points to miss. Measured at 16:25:40Z: 6 rows
                # were called stale by the age rule while their fixture was still outside the horizon.
                _kick = str(rec.get('kickoff_utc') or rec.get('kickoff_gmt') or '').strip()
                point = latest_read_point(_kick, now) if _kick else None
                if _kick:
                    state = 'stale' if (point and str(read)[:19] < point[:19]) else 'fresh'
                else:
                    state = 'fresh' if age <= VALUE_FRESH_HOURS else 'stale'
            block[field] = {'value_read_at_utc': read,
                            'value_age_hours': (round(age, 1) if age is not None else None),
                            'value_state': state, 'value_source': source,
                            'value_note_ar': 'مش متاح' if state == 'missing' else None}
            counts[(field, state)] = counts.get((field, state), 0) + 1
        rec['values'] = block
    print('value ages: %d row(s) walked, %d field(s) judged' % (len(rows), len(rows) * len(VALUE_FIELDS)))
    return counts


CHANNEL_STATE_NOT_CHECKED = 'not_checked'
CHANNEL_STATE_NONE_AVAILABLE = 'none_available'
CHANNEL_NOTHING_READ = 'no_channel_read_recorded'


def carry_forward_regressions(prev_rows, rows):
    """Keep a value the previous published row carried, when this build has none. Keys, not just counts.

    Measured on the 16:31:45Z build: 7 rows that had published `شاهد` / `ثمانية` came back with an empty
    `channel_ar`, and 26 fixtures 8 to 12 days out came back `not_announced_yet` after saying
    `beyond_source_horizon`. Both are losses the screen shows, and the parent's rule is that a value the screen
    carried does not come off without a reason: if the build cannot show the value was wrong, it keeps it.

    So this does not count and pass. It puts the previous value back, says on the row that it did, and names the
    keys in the log. A build that halts would leave yesterday's file up and nobody notices; a build that only
    counts leaves the loss in the file. Keeping the value and logging the keys does neither.
    """
    prev = {}
    for r in prev_rows or []:
        if isinstance(r, dict) and r.get('match_key'):
            prev[r['match_key']] = r
    held_channel, held_state = [], []
    for rec in rows or []:
        before = prev.get(rec.get('match_key'))
        if not before:
            continue
        old_channel = str(before.get('channel_ar') or '').strip()
        if old_channel and not str(rec.get('channel_ar') or '').strip():
            rec['channel_ar'] = old_channel
            rec['channel_ar_held'] = ('the previous published row carried this channel and this build had none: '
                                      'kept, because a value the screen showed does not come off without a reason')
            held_channel.append(rec.get('match_key'))
        # 2026-12-15 06:57 Cairo (parent): the hold is for a fixture that is STILL outside the horizon, which is
        # what its own sentence says and what it never checked. Six fixtures 5.4 to 6.5 days out carried
        # `beyond_source_horizon` from a build before the read window opened, and this line put the word back on
        # every build after the source had answered `not_listed` - a word that says "nobody has read this yet"
        # sitting on a row read twice that day, and nothing could ever take it off again.
        if (str(before.get('commentator_state') or '') == 'beyond_source_horizon'
                and str(rec.get('commentator_state') or '') in ('not_announced_yet', 'not_listed')
                and _outside_commentator_horizon(rec)):
            rec['commentator_state'] = 'beyond_source_horizon'
            rec['commentator_state_held'] = ('the previous published row said this fixture is outside the read '
                                             'horizon and this build said the source answered: the horizon word is '
                                             'kept until the fixture is inside it')
            held_state.append(rec.get('match_key'))
        elif rec.get('commentator_state_held'):
            # 2026-12-15 07:20 Cairo (parent): a row that says `not_listed` and carries a note saying the word is
            # being held is worse than either state alone, because a reader has to decide which one is true. This
            # field is only ever written by the branch above, so a note on a row that branch did not take is a note
            # carried over from the previous published row, about a hold this build did not make.
            rec.pop('commentator_state_held', None)
    return held_channel, held_state


def settle_channel_provenance(doc):
    """Every row with no channel says why it has none, and says it plainly (parent 2026-12-10).

    A null `channel_ar` used to sit beside a state word and nothing else, so a row nobody had read and a row whose
    source named no broadcaster both arrived as "no channel" and a screen could not tell them apart.
    `channel_provenance` now carries `{state, reason, checked_at}`:

      - `not_checked`: nothing read this row, so the row claims nothing about what exists. It is published as it is.
        Its `reason` is the row's own state token, never the Arabic note beside it: that note says the broadcaster has
        not been announced, which is a claim about the world and cannot stand on a row that was not read. The note
        stays where it is; it is not borrowed as this field's reason.
      - `none_available`: a read happened and the row still holds no channel. Here the note is the finding of that
        read, so it is the reason.

    The read decides, not the state word: on the served file 70 rows carry a read time and 370 do not, and the words
    are split differently - 21 rows read and still say `not_published_yet`, while all 15 rows saying
    `no_broadcaster_named` carry no read at all and land here as `not_checked` with that word kept as their reason.

    `checked_at` is the time of the read behind the state, and null exactly when there was no read.

    A row that already carried a `channel_provenance` dict keeps every key it had; the state is added beside them.
    Returns (rows marked not_checked, rows marked none_available).
    """
    not_checked = none_available = 0
    cleaned = 0
    for rec in doc.get('matches') or []:
        if (rec.get('channel_ar') or '').strip():
            # 2026-12-13 (parent): this used to `continue`, so a verdict written when the row had no channel was
            # never revisited - `none_available` ("the competition has not announced a carrier yet"), dated
            # 2026-12-09T22:14:55Z, still sat on 5 rows whose channel had arrived, and 2 more said `not_checked`.
            # No build could move it: the branch that would have was the one being skipped. A row that carries a
            # channel gets a state that says so, and the verdict it displaced is kept whole in
            # `channel_provenance_was`.
            old = rec.get('channel_provenance')
            if isinstance(old, dict) and str(old.get('state') or '') in (CHANNEL_STATE_NONE_AVAILABLE,
                                                                        CHANNEL_STATE_NOT_CHECKED):
                rec['channel_provenance_was'] = dict(old)
                rec['channel_provenance'] = {
                    'state': 'announced',
                    'reason': 'the row carries a channel: %s' % rec.get('channel_ar'),
                    'checked_at': (rec.get('channel_state_read_at') or rec.get('channel_read_at_utc')
                                   or rec.get('read_at_utc')),
                    'source': 'match_channels',
                    'source_label': 'match_channels.json',
                }
                cleaned += 1
            continue
        state = str(rec.get('channel_state') or '').strip()
        note = (rec.get('channel_state_note_ar') or '').strip()
        # `none_available` is a finding, so it needs a read behind it: the state word alone is not evidence. On the
        # served file all 15 rows saying `no_broadcaster_named` carry no read time and no source url at all, so the
        # word is a claim nothing paid for - they are published as `not_checked` with that word kept as the reason.
        read = rec.get('channel_read_at_utc') or rec.get('read_at_utc')
        if read:
            prov = {'state': CHANNEL_STATE_NONE_AVAILABLE,
                    'reason': note or state,
                    'checked_at': read}
            none_available += 1
        else:
            prov = {'state': CHANNEL_STATE_NOT_CHECKED,
                    'reason': state or CHANNEL_NOTHING_READ,
                    'checked_at': rec.get('channel_read_at_utc')}
            not_checked += 1
        old = rec.get('channel_provenance')
        if isinstance(old, dict):
            merged = dict(old)
            merged.update(prov)
            prov = merged
        rec['channel_provenance'] = prov
    if cleaned:
        print('channel_provenance: %d row(s) carried a "no channel" verdict beside a channel and were rewritten '
              'to `announced`, the old verdict kept in channel_provenance_was' % cleaned)
    return not_checked, none_available


def broadcast_scope_gap_counts(rows):
    """Rows that name a channel and do not say which audience it is for - and rows that say nothing about that.

    2026-12-11 (parent): 40 rows carry a channel and a null `broadcast_scope`, and the channel record itself carries
    no scope either (their match_channels.json row has no channels at all, so the centre kept a channel nothing
    states the audience of). Two numbers, because they are two facts: a row with a channel and no scope is a gap,
    and a row with a channel, no scope and no reason is a silent gap. Merging them is how the bigger number stops
    being read.
    """
    looked = named = without = silent = 0
    silent_keys = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        looked += 1
        if not (row.get('channel_ar') or row.get('channels')):
            continue
        named += 1
        if row.get('broadcast_scope'):
            continue
        without += 1
        if not (row.get('broadcast_scope_absent') or row.get('broadcast_scope_reason')):
            silent += 1
            silent_keys.append(row.get('match_key') or row.get('canon'))
    return {'rows_looked_at': looked, 'rows_with_a_channel': named, 'rows_without_scope': without,
            'rows_without_scope_or_reason': silent, 'silent_keys': silent_keys,
            'counts': 'a row with a channel and no scope is a gap; a row with a channel, no scope and no reason is a '
                      'silent gap, and only the second is a defect in the row itself'}


def matches_without_kickoff_counts(rows):
    """Every row whose start time no source has published, and every such row that also says nothing about it.

    2026-12-11 (parent 18:05): a match with no kickoff is not a match with a missing field - it is a match nobody
    knows when it starts, and the ordering, the alerts and the live board all wait on it. The two numbers travel
    together because they are different facts: a row with no time that writes why is answering the question, and a
    row with no time that writes nothing is the silent row the rule forbids. Merging them hides the second inside
    the first, which is how a number stops being read.
    """
    missing = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get('kickoff_utc'):
            continue
        missing.append(row)
    by_state = {}
    for row in missing:
        key = row.get('kickoff_state') or 'unrecorded'
        by_state[key] = by_state.get(key, 0) + 1
    silent = [(row.get('match_key') or row.get('canon')) for row in missing
              if not (row.get('kickoff_reason_ar') or '').strip()]
    return {
        'count': len(missing),
        'by_state': dict(sorted(by_state.items())),
        'rows_without_reason': silent,
        'keys': [(row.get('match_key') or row.get('canon')) for row in missing],
        'counts': 'rows whose start time no source has published, read next to rows_without_reason: a row with '
                  'no time and no reason is a row that is silent about not knowing when it starts',
    }


def kickoff_conflict_counts(rows, rule_breaks):
    """The kickoff_source block's numbers, each named for the question it answers.

    Owner 2026-12-11 (parent): the block published one number called `count`, and a reader took it for "rows that
    conflict". It counted the rows that break the source-versus-kind rule, and a row whose kind is `conflicted`
    passes that rule by definition, so a row reading 1 beside a counter reading 0 was two different questions being
    read as one lie. Both are published here, each with what it counts, and nothing is called `count` on its own.
    """
    kind_conflicted = [r for r in rows or [] if r.get('kickoff_source_kind') == kickoff_policy.KIND_CONFLICTED]
    breaks = rule_breaks or []
    return {
        'rule_breaks': {
            'count': len(breaks),
            'first': breaks[:5],
            'counts': 'rows whose kickoff_source does not match its kickoff_source_kind',
        },
        'kind_conflicted': {
            'count': len(kind_conflicted),
            'first': [{'match_key': r.get('match_key'), 'kickoff_source_kind': r.get('kickoff_source_kind')}
                      for r in kind_conflicted[:5]],
            'counts': 'rows whose kickoff_source_kind is conflicted: the sources disagreed, which is a recorded '
                      'answer and not a rule break',
        },
    }


# 2026-12-11 (parent): three states that must not render the same. A field that does not apply yet, a field that does
# not apply at all, and a field nobody knows are three different facts about a row, and one blank covering all three
# is the defect the THIN table had been printing for weeks without a verdict.
NOT_STARTED = 'does not apply yet: the match has not started'
NOT_ENDED = 'does not apply: the match has not ended'
NOBODY_KNOWS = 'nobody knows: this row carries no status, so whether the match has ended is not known'
NO_CHANNEL = 'nobody knows: no channel is known for this fixture'
CHANNEL_NO_SCOPE = 'the channel is known and no source states a scope'

# Measured on the served centre at 2026-12-11T13:30Z, 806 rows: these are populated on exactly the finished rows and
# on nothing else, so their absence is the match state and not a gap.
END_GATED = ('score_home', 'score_away', 'score_read_before_end', 'score_read_minutes', 'score_source_state')
# Populated once the whistle has gone: 338 rows, 2 of them not finished.
START_GATED = ('kickoff_passed_s',)
# The reasons this function owns, so a value that arrives later clears its own reason and nothing else's.
STATE_REASONS = (NOT_STARTED, NOT_ENDED, NOBODY_KNOWS, NO_CHANNEL, CHANNEL_NO_SCOPE)


def _empty(v):
    return v is None or v == '' or v == [] or v == {}


# 2026-12-11 (parent): a field nobody writes is not data this repo chose not to publish, it is a field that does not
# exist. `minute_stale` is empty on all 806 served rows, and no script, test or workflow in this repo names it at all -
# measured 2026-12-11, grep over scripts/, tests/ and .github/: zero mentions. It was carried from row to row because
# rows are carried, so leaving it in place would have sat there for a year looking like a decision.
LIVE_MINUTE_GONE = ('a finished match has no live minute: the number it carried was read while it was being '
                     'played, and the source\'s own display text for it stays in status_note')


def complete_legacy_keys(doc):
    """A row that records it moved also records where from.

    Measured on the served centre at 13:30Z: 83 rows carried `match_key_previous` (38) or `rekeyed_from` (48, with an
    overlap) and no `legacy_keys`, so the row said it had moved and not where it came from - the log claiming half a
    fact. 261 rows carry `legacy_keys`, so the field works and these missed the path that writes it. Nothing is
    invented here: both keys are already on the row, written by the paths that moved it, and this copies them into the
    one field a reader follows.
    """
    filled = 0
    for rec in (doc.get('matches') or []):
        if not isinstance(rec, dict):
            continue
        legacy = list(rec.get('legacy_keys') or [])
        before = len(legacy)
        for candidate in (rec.get('match_key_previous'), rec.get('rekeyed_from')):
            for key in (candidate if isinstance(candidate, (list, tuple)) else [candidate]):
                if isinstance(key, str) and key.strip() and key != rec.get('match_key') and key not in legacy:
                    legacy.append(key)
        if len(legacy) > before:
            rec['legacy_keys'] = legacy
            filled += 1
    return filled


def clear_the_live_minute(doc):
    """A finished row carries no live minute, and says why the one it had is gone.

    Measured on the served centre at 13:30Z: 111 finished rows carried one - 86, 92, 3, 93, 94 - and their
    `status_note` held the same claim as text ("90+4'", "90+7'", "3"). The number was set by the live tick while the
    match was being played and survived the transition to finished, which is a value on the card that describes a
    moment that has passed. The note stays: it is the source's word, not this build's.
    """
    cleared = 0
    for rec in (doc.get('matches') or []):
        if not isinstance(rec, dict) or str(rec.get('status') or '') != 'finished':
            continue
        if rec.get('minute') in (None, ''):
            continue
        rec.pop('minute', None)
        _set_absent(rec, 'minute', LIVE_MINUTE_GONE)
        cleared += 1
    return cleared


def mark_state_gated_absence(doc):
    """Say why a state-gated field is empty, in the row's own `absent` map, and clear the reason when a value arrives.

    `read_at_utc` is deliberately not here. It is a read clock, and a read clock that is missing is a statement about
    the source rather than about the match: "does not apply yet" would be a claim this build cannot support.
    """
    changed = 0
    for rec in (doc.get('matches') or []):
        if not isinstance(rec, dict):
            continue
        status = rec.get('status')
        stated = rec.get('absent') if isinstance(rec.get('absent'), dict) else {}
        if status not in ('finished', 'not_started'):
            # a row whose status was never established: two such rows were on the served file at 13:30Z, both
            # `appended_by_mirror` with kickoff hours in the past and no score. "The match has not ended" is a claim
            # this build cannot support about them - nobody knows whether it ended - and a live match with a blank
            # score is the failure the owner would notice first, so the state gets its own word.
            for field in END_GATED + START_GATED:
                if not _empty(rec.get(field)):
                    if stated.get(field) in STATE_REASONS:
                        _clear_absent(rec, field)
                        changed += 1
                    continue
                if field in stated and stated[field] not in STATE_REASONS:
                    continue
                if stated.get(field) != NOBODY_KNOWS:
                    _set_absent(rec, field, NOBODY_KNOWS)
                    changed += 1
            if _empty(rec.get('broadcast_scope')):
                has_channel = bool(rec.get('channel_ar') or rec.get('channel_primary') or rec.get('channel')
                                   or rec.get('channel_alt'))
                want = CHANNEL_NO_SCOPE if has_channel else NO_CHANNEL
                if ('broadcast_scope' not in stated or stated['broadcast_scope'] in STATE_REASONS) \
                        and stated.get('broadcast_scope') != want:
                    _set_absent(rec, 'broadcast_scope', want)
                    changed += 1
            continue
        for field in END_GATED:
            if _empty(rec.get(field)) and status != 'finished':
                # a reason this function does not own is a fact about the field that came from somewhere that knows
                # more than the match state does, and overwriting it would replace evidence with a guess
                if field in stated and stated[field] not in STATE_REASONS:
                    continue
                if stated.get(field) != NOT_ENDED:
                    _set_absent(rec, field, NOT_ENDED); changed += 1
            elif not _empty(rec.get(field)) and (rec.get('absent') or {}).get(field) in STATE_REASONS:
                _clear_absent(rec, field); changed += 1
        for field in START_GATED:
            if _empty(rec.get(field)) and status == 'not_started':
                if field in stated and stated[field] not in STATE_REASONS:
                    continue
                if stated.get(field) != NOT_STARTED:
                    _set_absent(rec, field, NOT_STARTED); changed += 1
            elif not _empty(rec.get(field)) and (rec.get('absent') or {}).get(field) in STATE_REASONS:
                _clear_absent(rec, field); changed += 1
        if _empty(rec.get('broadcast_scope')):
            has_channel = bool(rec.get('channel_ar') or rec.get('channel_primary') or rec.get('channel')
                               or rec.get('channel_alt'))
            want = CHANNEL_NO_SCOPE if has_channel else NO_CHANNEL
            if 'broadcast_scope' in stated and stated['broadcast_scope'] not in STATE_REASONS:
                pass
            elif stated.get('broadcast_scope') != want:
                _set_absent(rec, 'broadcast_scope', want); changed += 1
        elif (rec.get('absent') or {}).get('broadcast_scope') in STATE_REASONS:
            _clear_absent(rec, 'broadcast_scope'); changed += 1
    return changed


def settle_a_projected_date_against_its_channel_evidence(doc, channels_rows):
    """A row seeded from a channels row onto a date nothing read is moved to the date that row's evidence names.

    Owner 2026-12-15 02:00 Cairo: the centre published `2026-12-20|16:00|ys:102049|ys:101745` (Raja x Al Ahly)
    beside `2026-12-20|16:00|ys:101745|ys:102049` (Al Ahly x Raja). The second row is the second leg: its channels
    row carries `kickoff_evidence` naming round 4 on 8 January (`kickoff_source_time 2027-01-08T17:00:00Z`, maspero),
    and its own ysscores page 63334573 reads `Fri, 08 Jan 2027 17:00:00 GMT`. It had been re-keyed onto the first
    leg's date by an alignment, and the seed copied that date, so the fixture its evidence names was published
    nowhere and the pair appeared twice on 20 December.

    The rule, and it invents nothing: a row seeded from a channels row, whose own `kickoff_evidence` says
    `unrecorded` (nothing was read for the date it carries), takes the date its channels row's `kickoff_source_time`
    names. A settled match is never moved - its date is proven by its result, and the 2026-11-29 row carries a
    2027-01-15 evidence field left over from another leg. The old values stay on the row as `date_was` and
    `kickoff_was`, and both keys go to `legacy_keys` so a stored key still resolves.
    """
    if not channels_rows:
        return 0
    by_pair = {}
    for ch in channels_rows:
        if not isinstance(ch, dict):
            continue
        parts = str(ch.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        t = str(ch.get('kickoff_source_time') or '').strip()
        if len(t) < 16 or 'T' not in t:
            continue
        if str(ch.get('status') or '').strip().lower() in ('finished', 'ft', 'aet', 'played', 'postponed',
                                                          'cancelled', 'canceled'):
            continue
        by_pair.setdefault((parts[2], parts[3]), []).append((ch, t))
    if not by_pair:
        return 0
    moved = 0
    for rec in doc.get('matches') or []:
        if not isinstance(rec, dict) or rec.get('source') != 'match_channels_projection':
            continue
        sc = rec.get('score') or {}
        if isinstance(sc, dict) and sc.get('home') is not None:
            continue
        if str(rec.get('status') or rec.get('match_status') or '').strip().lower() in (
                'finished', 'ft', 'aet', 'played', 'postponed', 'cancelled', 'canceled'):
            continue
        if (rec.get('kickoff_evidence') or {}).get('state') != 'unrecorded':
            continue
        parts = str(rec.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        cands = by_pair.get((parts[2], parts[3])) or []
        if not cands:
            continue
        ch, t = next((c for c in cands if c[0].get('match_key') == rec.get('match_key')), cands[0])
        if str(rec.get('date') or '')[:10] == t[:10] and str(rec.get('kickoff_utc') or '')[11:16] == t[11:16]:
            continue
        old_key, old_date, old_kick = rec.get('match_key'), rec.get('date'), rec.get('kickoff_utc')
        rec['date'] = t[:10]
        rec['kickoff_utc'] = t
        rec['match_key'] = '%s|%s|%s|%s' % (t[:10], t[11:16], parts[2], parts[3])
        rec['date_was'] = old_date
        rec['kickoff_was'] = old_kick
        rec['kickoff_source'] = ((ch.get('kickoff_evidence') or {}).get('source_url')
                                 or "the channels row's own kickoff evidence")
        rec['date_moved_by'] = ('the date this row carried had no read behind it; its channels row names this one')
        legacy = rec.setdefault('legacy_keys', [])
        for k in (old_key, ch.get('match_key')):
            if k and k not in legacy:
                legacy.append(k)
        moved += 1
    return moved


def shape_the_rows(doc):
    """Add the state contract's fields to every row, and move nothing the launcher reads.

    docs/state-contract.md Annex B: `provenance_state`, `match_status`, `reads{}` and `fields{}` are added beside the
    row's own fields. `state` keeps its old value on purpose - Real-TV build-240 `LiveMatch.kt:232` compares
    `state == "appended_by_mirror"` to decide whether the score is confirmed, so renaming it here would change a
    screen without changing a field. It leaves in the release whose app reads `provenance_state`.
    """
    try:
        import published_state as P
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import published_state as P
    added = ('provenance_state', 'match_status', 'carried_from', 'reads', 'fields')
    count = 0
    for row in doc.get('matches') or []:
        shaped = P.shape_row(row)
        for key in added:
            if key in shaped:
                row[key] = shaped[key]
        count += 1
    return count


KICKOFF_MOVE_RECORD = os.path.join(ROOT, 'data', 'kickoff_reread_worker.json')


def apply_the_kickoff_moves_the_reread_lane_recorded(doc):
    """Apply the kickoff corrections `refresh-kickoff-reread` recorded, because it no longer publishes this file.

    Owner 2026-12-18 (parent 08:39 EET). That lane moved a corrected kickoff's key on `match_center.json` and
    `match_stats.json` and committed them, which made three writers of one whole-file rebuild and a rebase conflict
    on every cycle that met it (`CONFLICT (content): Merge conflict in match_center.json`, run 50236145431). The
    correction is not lost by taking it out: the worker now records every move it applies in
    `data/kickoff_reread_worker.json` under `centre_moves`, and this build replays them with the same
    `apply_centre` the worker used - same fields copied, same retired key kept on `rejected_legacy_keys`.

    A record for a move this centre already carries answers `absent` and changes nothing, so replaying the whole
    list every cycle is a no-op rather than a repeated move.
    """
    try:
        with open(KICKOFF_MOVE_RECORD, encoding='utf-8') as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return 0
    moves = record.get('centre_moves') if isinstance(record, dict) else None
    if not moves:
        return 0
    try:
        from apply_match_channels_patch import apply_centre
    except ImportError:
        return 0
    out = apply_centre(doc, {'corrections': moves})
    return int(out.get('moved') or 0)


def _score_of(row):
    return '%s-%s' % ((row or {}).get('score_home'), (row or {}).get('score_away'))


def note_the_goals_that_left_the_list(doc, prev_doc):
    """A goal that was published last cycle and is not in this one leaves a written record of leaving.

    Owner 2026-12-18 (parent 17:26 Cairo): «`ys:10200|ys:10204`: 14:05Z فيه هدفين (62' و32')، ودلوقتي واحد (62')،
    و`not_goals_removed` 1→2 من غير سطر يقول مين شال إيه. صف بيفقد هدف في صمت — ده أسوأ من صف بيقول مش متأكد.»
    Measured on the served centre: that row carried two goals at 2026-12-18T14:05:45Z and one at 15:20:06Z, and the
    only trace was `goals_not_goals_removed` going 1 -> 2. Nothing said which goal left, when, or on what score.

    The record is per row, because a goal is a thing on a row: the side, the minute, the player, the type it carried,
    the stamp of the file it was published in, and the score before and after. Nothing here decides whether the goal
    was wrong to leave - it says that it left, which is what a reader (and the next cycle) needs to know.
    """
    prev_rows = {}
    for row in ((prev_doc or {}).get('matches') or []):
        if isinstance(row, dict) and row.get('match_key'):
            prev_rows[str(row['match_key'])] = row
    if not prev_rows:
        return {'rows': 0, 'goals': 0}
    stamp = (prev_doc or {}).get('generated_utc')
    at = now_utc()
    rows = goals = 0
    for rec in (doc.get('matches') or []):
        old = prev_rows.get(str(rec.get('match_key')))
        if not old:
            continue
        gone = []
        for side in ('home', 'away'):
            before = ((old.get('scorers') or {}).get(side) or []) if isinstance(old.get('scorers'), dict) else []
            after = ((rec.get('scorers') or {}).get(side) or []) if isinstance(rec.get('scorers'), dict) else []
            have = {(g.get('minute'), str(g.get('player') or '')) for g in after if isinstance(g, dict)}
            for g in before:
                if not isinstance(g, dict) or (g.get('minute'), str(g.get('player') or '')) in have:
                    continue
                gone.append({'side': side, 'minute': g.get('minute'), 'player': g.get('player'),
                             'was_type': g.get('type'), 'was_state': g.get('state'),
                             'seen_in': stamp, 'removed_at': at,
                             'score_before': _score_of(old), 'score_now': _score_of(rec)})
        if not gone:
            continue
        rec.setdefault('goals_removed_since_previous', []).extend(gone)
        rows += 1
        goals += len(gone)
    return {'rows': rows, 'goals': goals}


def main(argv=None):
    # The attempt record lives in one module because sixteen guards write it now. This builder called it without
    # importing it, so the call at the end of main raised NameError and the file was never written: at 237c11d33 a
    # plain `python3 scripts/build_match_center.py` exits 1 on an undefined name, after the whole build has run.
    # 2026-12-11 (parent): the same break came back the other way round - the refusal near the top of this function
    # calls record_refusal and nonnull, and this import sat below it, so the refusal path raised NameError while the
    # success path worked. It is imported at the top of the function now, before the first call.
    try:
        from write_attempt import nonnull, record_refusal, write_attempt
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from write_attempt import nonnull, record_refusal, write_attempt
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-network', action='store_true', help='use the repo copies only (tests, offline runs)')
    ap.add_argument('--print-summary', action='store_true')
    ap.add_argument('--channels-array', action='store_true',
                    help='draft: attach the per-match channels[] array (also via MATCH_CENTER_CHANNELS_ARRAY=1)')
    args = ap.parse_args(argv)

    sources = {}
    prev_doc = load(CENTER)
    channels = load(CHANNELS)
    channels_rows = channels.get('matches') or []

    try:
        scorers_rows = load(SCORERS).get('rows') or []
        sources['match_scorers.json'] = 'ok %d rows' % len(scorers_rows)
    except Exception as e:  # a scorer lane that is behind must not stop the fixture list
        scorers_rows = []
        sources['match_scorers.json'] = 'FAILED %r' % (e,)

    vf_by_key = load_venue_fill()
    sources['pipeline/venue_fill.json'] = (('ok %d rows' % len(vf_by_key)) if vf_by_key
                                           else 'absent (stadium/referee not filled from the lane read)')
    rf_by_key = load_referee_fill()
    sources['pipeline/referee_fill.json'] = (('ok %d rows' % len(rf_by_key)) if rf_by_key
                                             else 'absent (no referee fill lane)')
    ca_by_key = load_commentator_absent()
    sources['pipeline/commentator_absent.json'] = (('ok %d rows' % len(ca_by_key)) if ca_by_key
                                                   else 'absent (no absent-reason lane)')
    _rv_by_key, _ = load_commentator_review()
    sources['pipeline/commentator_review.json'] = (('ok %d rows' % len(_rv_by_key)) if _rv_by_key
                                                   else 'absent (no reviewed commentator decisions)')
    vr_n = len(load_venue_ref())
    sources['data/match_venue_ref.json'] = ('ok %d rows' % vr_n) if vr_n else 'absent (stadium/referee Arabic not filled)'

    live_rows, ticks = [], {}
    if args.no_network:
        sources['live route'] = 'skipped (--no-network)'
        sources['live ticks'] = 'skipped (--no-network)'
    else:
        try:
            live_rows = fetch(LIVE_URL).get('rows') or []
            sources['live route'] = 'ok %d rows' % len(live_rows)
        except Exception as e:
            try:
                live_rows = fetch(RAW_LIVE_URL).get('rows') or []
                sources['live route'] = 'worker FAILED %r, raw on main: %d rows' % (e, len(live_rows))
            except Exception as e2:
                try:  # the committed mirror is a poorer source, but better than no state at all
                    live_rows = load(os.path.join(ROOT, 'match_live.json')).get('rows') or []
                    sources['live route'] = ('worker FAILED %r / raw %r, fell back to the committed mirror, %d rows'
                                             % (e, e2, len(live_rows)))
                except Exception as e3:
                    sources['live route'] = 'FAILED %r / raw %r / mirror %r' % (e, e2, e3)
        try:
            ticks = fetch(TICKS_URL).get('matches') or {}
            sources['live ticks'] = 'ok %d matches' % len(ticks)
        except Exception as e:
            try:
                ticks = fetch(RAW_TICKS_URL).get('matches') or {}
                sources['live ticks'] = 'worker FAILED %r, raw on main: %d matches' % (e, len(ticks))
            except Exception as e2:
                try:
                    ticks = load(os.path.join(ROOT, 'live_ticks.json')).get('matches') or {}
                    sources['live ticks'] = ('worker FAILED %r / raw %r, fell back to the committed file, %d matches'
                                             % (e, e2, len(ticks)))
                except Exception as e3:
                    sources['live ticks'] = 'FAILED %r / raw %r / committed %r' % (e, e2, e3)

    want_array = bool(args.channels_array or CHANNELS_ARRAY)
    try:
        events_rows = load(EVENTS).get('matches') or []
        sources['match events'] = 'ok %d fixtures' % len(events_rows)
    except Exception as e:
        events_rows = []
        sources['match events'] = 'FAILED %r' % (e,)
    doc, summary = build(prev_doc, channels_rows, live_rows, scorers_rows, ticks, now_utc(),
                         channels_array=want_array, events_rows=events_rows)
    # Owner 2026-12-17 (parent 16:56 Cairo): the gap by name lives beside the file, not inside it - the served
    # document carries the two counts, and data/centre_gap.json carries the fixtures, their names, their competition
    # and the reason each one is not here. Written only when it changes, so a cycle that finds nothing new does not
    # rewrite it.
    _gap_rows = summary.get('in_channels_not_in_centre') or []
    try:
        with open(CENTRE_GAP_FILE, encoding='utf-8') as f:
            _gap_prev = (json.load(f) or {}).get('rows') or []
    except (OSError, ValueError):
        _gap_prev = []
    if _gap_rows != _gap_prev:
        try:
            with open(CENTRE_GAP_FILE, 'w', encoding='utf-8') as f:
                json.dump({'schema': 1, 'generated_at': now_utc(),
                           'note': ('fixtures match_channels.json carries with no row in match_center.json, and why. '
                                    'in_scope_gap (not_built / not_in_the_table) = a fixture in his 34 with no row: '
                                    'a defect in this builder, must be 0. out_of_scope_34 = hidden in '
                                    'data/competition_alias_table.json and not one of his three clubs: deleted on '
                                    'purpose, not a shortfall. no_kickoff = a matchday in the channels file with no '
                                    'time announced yet: a state of that file, not a missing row here.'),
                           'count': len(_gap_rows),
                           'rows': _gap_rows}, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print('centre gap: could not record the rows (%s)' % e)
    # the barrier refuses a word for absence on its way to a field. It keeps no record any more: the row's own
    # state is the record, and it is the one a reader opens.
    _named = 0
    for rec in doc['matches']:
        strip_channel_descriptors(rec)
        _named += name_the_channels_from_the_registry(rec)
    if _named:
        print('channel names written from the registry: %d entr(ies)' % _named)
    _renamed = apply_name_corrections(doc['matches'])
    if _renamed:
        print('names corrected from data/name_corrections.json: %d' % _renamed)
    # one name per team id. The table is decided once in data/team_names.json and never
    # recomputed from the counts here, so a name cannot flip because two fixtures were added.
    _missing_names = []
    _one_name = team_names.apply(doc['matches'], centre=True, missing=_missing_names)
    if _one_name:
        print('team names unified from data/team_names.json: %d' % _one_name)
    # a team id the table has no decided name for is published as a gap, not filled in
    # here, and publish_integrity fails the gate on it by name.
    doc['team_names_missing'] = _missing_names
    if _missing_names:
        print('team ids with no decided name in data/team_names.json: %d - %s'
              % (len(_missing_names), ', '.join(sorted({m['team_id'] for m in _missing_names})[:8])))

    # ten names on the served centre were each printed by more than one team id, so a
    # card could not say which club it meant. The qualified name was already in team_country.json for 15 of those
    # 23 ids and no builder read it; a bare page gets its qualifier from the country the same page states. This
    # runs last: it reads the name name_corrections and team_names just decided.


    _qualified = team_display_names.apply(doc['matches'])
    _unnamed_names = []
    _name_prov = mark_team_name_provenance(doc['matches'], channels=channels_rows, unnamed=_unnamed_names)
    doc['team_names_unnamed'] = _unnamed_names
    print('team_name_provenance: %d from data/team_names.json | %d from match_channels.json | %d mixed | '
          '%d qualified | %d from the same id on another row | %d unrecorded | %d name(s) dropped with no source'
          % (_name_prov['team_names'], _name_prov['match_channels'], _name_prov['mixed'],
             _name_prov['qualified'], _name_prov['from_another_row'], _name_prov['unrecorded'],
             _name_prov['unnamed']))
    if _unnamed_names:
        print('team names with no source, dropped and counted in team_names_unnamed: %d - %s'
              % (len(_unnamed_names), ', '.join(sorted({u['match_key'] for u in _unnamed_names})[:8])))
    if _qualified['changed'] or _qualified['conflicts']:
        print('team names qualified where two ids share a name: %d written (%d ids, %d unresolved, %d still shared)'
              % (_qualified['changed'], _qualified['qualified'], len(_qualified['unresolved']),
                 len(_qualified['conflicts'])))
    if _qualified.get('age_marked'):
        # the marker is derived from the fixture's competition, so the count is printed next to the competition it
        # came from: a build where this reads 0 on a youth competition is a build that lost the reader again.
        print('age marker on youth fixtures: %d names written on %d rows (derived from competition_ar)'
              % (_qualified['age_marked'], _qualified['age_marked_rows']))
    doc['team_names_qualified'] = _qualified

    # a source that fills an unannounced time with a slot the competition never
    # plays must not reach the file. This runs after every lane has had its say, so it is the last word on a
    # kickoff: the pinned corrections, then the pinned not-announced rows, then the competition's slot table.
    # the record a lane wrote as prose, transcribed once into a page and a read
    # time, before the policy names every row's kind. Three rows, so the path is proved end to end on a real
    # record; the other 68 unrecorded rows have no page to name and stay unrecorded.
    _repairs = load_kickoff_record_repairs()
    doc['kickoff_record_repairs'] = apply_kickoff_record_repairs(doc['matches'], _repairs)
    print('kickoff record repairs: %d applied of %d entries (%d carried from an earlier build, %d already '
          'recorded by a lane, %d value differs, %d no row, %d time restored)'
          % (doc['kickoff_record_repairs']['applied'], doc['kickoff_record_repairs']['entries'],
             doc['kickoff_record_repairs']['carried_repaired'],
             doc['kickoff_record_repairs']['skipped_already_recorded'],
             doc['kickoff_record_repairs']['skipped_value_differs'],
             doc['kickoff_record_repairs']['skipped_no_row'],
             doc['kickoff_record_repairs'].get('restored', 0)))
    _kp = kickoff_policy.apply(
        doc['matches'],
        kickoff_policy.load_slots(os.path.join(ROOT, 'data', 'kickoff_slots.json')),
        kickoff_policy.load_pins(os.path.join(ROOT, 'data', 'kickoff_pins.json')),
        # `now_utc()` is the formatter every writer prints; the policy needs the moment itself.
        dt.datetime.now(dt.timezone.utc))
    # 2026-12-13 (parent): the evidence order, after the policy and before the block is finalised - a time two
    # independent sources state outranks a time one listing read printed, and a row where nothing agrees publishes
    # no time instead of the one a single read printed.
    kickoff_policy.prefer_two_sources_over_one_listing(doc['matches'])
    # 2026-12-13 (parent): the fixtures review's three corrections, applied here on every build. The pipeline does
    # not hold the two pages that outvote our listing read, so the review is the evidence and this is where it lands.
    settle_kickoff_against_the_review(doc['matches'], *load_kickoff_review())
    # 2026-12-10: every row leaves this build with the whole kickoff block, whether or not a branch of apply()
    # touched it and whether or not it was carried in from the published file. The defaulted ones are counted, so
    # a row that no path claimed is a number in the log instead of a key that is simply not there.
    for _rec in doc['matches']:
        kickoff_policy.finalise_row(_rec)
    # a row that publishes no time cannot be keyed with one: the key names a time, and this row just said it does
    # not know it. Measured on the nine rows the file already publishes as `not_announced`: every one of them is
    # keyed `date|NA|home|away` and carries canon = match_key. This is the same shape, written by the build that
    # took the time off the row, so the key and the field cannot disagree.
    _rekeyed_unknown = 0
    for _rec in doc['matches']:
        if (_rec.get('kickoff_time_unknown') and not _rec.get('kickoff_utc')
                and key_has_time(_rec.get('match_key'))):
            rekey_unknown(_rec)
            _rekeyed_unknown += 1
    print('kickoff unknown: %d row(s) carried a key naming a time they no longer publish - re-keyed to |NA|'
          % _rekeyed_unknown)
    _finalised_defaulted = sum(1 for _rec in doc['matches']
                               if _rec.get('kickoff_policy') == kickoff_policy.POLICY_UNRECORDED)
    print('kickoff block: %d of %d row(s) carry no policy branch and publish as %s'
          % (_finalised_defaulted, len(doc['matches']), kickoff_policy.POLICY_UNRECORDED))
    print('kickoff policy: corrected %d, not announced %d (impossible slot %d), slot-checked %d, '
          'unusual slot %d, '
          'unchecked %d (no table %d), pins that matched no row %d, source unrecorded %d'
          % (_kp['corrected'], _kp['pinned_not_announced'], _kp['impossible_slot'], _kp['kept'],
             _kp.get('unusual_slot', 0),
             _kp['unchecked'], _kp.get('no_table', 0), _kp['unmatched_pins'], _kp.get('unrecorded', 0)))

    # 2026-12-08 (parent 10:45): the source field and the kind that describes it are checked together on every row,
    # and the count goes into the file. Two rows were served with a sentence where a page belongs; a rule that only
    # prints a warning is a rule nobody reads.
    _src_conflicts = kickoff_policy.source_kind_conflicts(doc['matches'])
    doc['kickoff_source_conflicts'] = kickoff_conflict_counts(doc['matches'], _src_conflicts)
    print('kickoff_source vs kickoff_source_kind: %d row(s) break the rule, %d row(s) are kind=conflicted%s'
          % (doc['kickoff_source_conflicts']['rule_breaks']['count'],
             doc['kickoff_source_conflicts']['kind_conflicted']['count'],
             (' - ' + '; '.join('%s %s' % (c['match_key'], c['why']) for c in _src_conflicts[:5]))
             if _src_conflicts else ''))

    # every kickoff says where its time came from, and the tally travels with the
    # file. A count that lives in a build log is a count no reader of the feed can check, and the four answers
    # (a page this row names / a record it already carried / the competition's schedule / unknown) are the reason
    # the field exists at all.
    _origins = kickoff_policy.origin_counts(doc['matches'])
    doc['kickoff_origins'] = _origins

    # 2026-12-11 (parent 18:05): the number of matches nobody knows the start time of, and of those, the ones that
    # also say nothing about it. Both travel in the file, because a count that lives only in a build log is a count
    # no reader of the feed can check, and the second number is the defect the first one hides.
    # 2026-12-11 (parent): the channel is named and the audience is not. The row says which of the two it is, so a
    # gap with a written reason is never counted as a silent one.
    for _row in doc['matches']:
        if (_row.get('channel_ar') or _row.get('channels')) and not _row.get('broadcast_scope') \
                and not (_row.get('broadcast_scope_absent') or _row.get('broadcast_scope_reason')):
            _row['broadcast_scope_absent'] = 'no_scope_recorded'
            # 2026-12-13 (parent): a reason a screen branches on is one token; the sentence goes beside it.
            _row['broadcast_scope_reason'] = 'channel_record_carries_no_scope'
            _row['broadcast_scope_note'] = ('this row names a channel and no record states which audience it is '
                                            'for; the channel record itself carries no scope')
    doc['broadcast_scope_gap'] = broadcast_scope_gap_counts(doc['matches'])
    print('broadcast_scope_gap: %d of %d row(s) name a channel, %d have no scope, %d of those say nothing about it'
          % (doc['broadcast_scope_gap']['rows_with_a_channel'], doc['broadcast_scope_gap']['rows_looked_at'],
             doc['broadcast_scope_gap']['rows_without_scope'],
             doc['broadcast_scope_gap']['rows_without_scope_or_reason']))
    doc['matches_without_kickoff'] = matches_without_kickoff_counts(doc['matches'])
    _mwk = doc['matches_without_kickoff']
    print('matches_without_kickoff: %d row(s) (%s); rows with no written reason: %d%s'
          % (_mwk['count'],
             ', '.join('%s %d' % (k, v) for k, v in _mwk['by_state'].items()) or 'none',
             len(_mwk['rows_without_reason']),
             (' - ' + ', '.join(str(x) for x in _mwk['rows_without_reason'][:5]))
             if _mwk['rows_without_reason'] else ''))
    print('kickoff origins: read %d, from a previous record %d, from the schedule %d, unknown %d, no time %d '
          '(key names an hour: %d)'
          % (_origins['read'], _origins['from_previous_record'], _origins['from_competition_schedule'],
             _origins['unknown'], _origins['no_time'], _origins['key_time_no_row_time']))

    # Every row carries `followed` and the reason, and the centre stamps the two inputs that decided it. A build
    # that cannot decide them fails here rather than publishing unflagged rows: the flag is part of the contract
    # the app reads, and a row without it would quietly put every competition back on his screen.
    # the early channel read is its own lane - each fixture's own page, read days
    # before kickoff, writing the channel and the read time and nothing else. It fills a row that has no channel and
    # is silent on a row that has one: a read taken inside the fixture's own window is the verdict and this is a head
    # start. It runs before the gap label, which must not call a row empty that this lane just filled.
    _early = channel_early_reads.apply(doc['matches'], channel_early_reads.load(), resolve=registry_channel_name)
    doc['channel_early_reads'] = _early
    print(channel_early_reads.summary_line(_early))

    # the weekly table is a single aggregator, so it may fill a pre-match channel
    # or a pre-match commentator only where the row has none, with its own name on the row, and a read taken inside
    # the fixture's own window still confirms or replaces it. Applied after the early read, which reads the
    # fixture's own page and is the stronger of the two.
    _weekly = elgoal_weekly.apply(doc['matches'], elgoal_weekly.load(), resolve=registry_channel_name)
    doc['elgoal_weekly'] = _weekly
    print(elgoal_weekly.summary_line(_weekly))

    # The four states a name can be in are counted here so the number is read
    # off the log instead of being reconstructed with jq hours later. A field nobody counts is a field nobody checks.
    print(commentator_provenance_line(doc['matches']))

    _lane_failed = any('FAILED' in str(v) for k, v in sources.items() if 'channel' in k.lower())
    _gaps = label_channel_gaps(doc['matches'], _lane_failed, now_utc())
    print('rows with no channel labelled: %d (%s) %s'
          % (_gaps, 'lookup_failed' if _lane_failed else 'not_announced',
             ' '.join('%s=%d' % kv for kv in sorted(label_channel_gaps.counts.items()))))

    _ff = apply_follow_flags.apply(doc)
    # The numbers below are counted from the rows this build is about to write, not echoed from the stamp: a log
    # line that repeats the stamp can only ever agree with itself, which is how this one kept printing numbers
    # nobody had checked. The stamp's own counts must equal them, and a key the stamp no longer carries raises
    # with its name instead of being read under an older spelling.
    _counted = {True: 0, False: 0, None: 0}
    _reasons = {}
    for _row in doc['matches']:
        _counted[_row.get('followed')] += 1
        _reason = _row.get('follow_reason')
        _reasons[_reason] = _reasons.get(_reason, 0) + 1
    _stamp_counts = _ff['counts']
    if (_counted[True], _counted[False], _counted[None]) != (
            _stamp_counts['followed'], _stamp_counts['not_followed'], _stamp_counts['unclassified']):
        raise ValueError('follow flags disagree with the stamp: rows say shown %d hidden %d unclassified %d, '
                         'stamp says %d/%d/%d'
                         % (_counted[True], _counted[False], _counted[None], _stamp_counts['followed'],
                            _stamp_counts['not_followed'], _stamp_counts['unclassified']))
    print('follow flags: shown %d, hidden %d, unclassified %d (%s) alias %s, clubs %s, schema %s'
          % (_counted[True], _counted[False], _counted[None],
             ' '.join('%s=%d' % kv for kv in sorted(_reasons.items(), key=lambda kv: str(kv[0]))),
             _ff['alias_table_sha256'][:12], _ff['clubs_sha256'][:12], _ff['schema']))

    # the row says whether it has a page nobody has read yet. A followed row keeps its
    # candidate even when the build changes nothing else, so the change below is part of what decides a write.
    _cand = attach_candidate_urls(doc['matches'])
    print('candidate urls: %d followed row(s) hold a page nobody has read yet%s'
          % (_cand['attached'], ' (%s)' % _cand['reason'] if _cand['reason'] else ''))

    if want_array:
        with_array = sum(1 for r in doc['matches'] if r.get('channels'))
        entries = sum(len(r.get('channels') or []) for r in doc['matches'])
        sats = sum(len(e.get('satellites') or []) for r in doc['matches'] for e in (r.get('channels') or []))
        print('channels[] rows %d, entries %d, transponders %d' % (with_array, entries, sats))

    for k in sorted(sources):
        print('%-20s %s' % (k, sources[k]))
    print('centre rows %(rows)d (was %(previous_rows)d), added %(added)d, live matched %(live_matched)d, '
          'scorers matched %(scorers_matched)d, ticks %(ticks)d' % summary)

    # one display rule for the competition label, applied to every row however the value arrived: a row
    # inherited from the previous file carries it just as a fresh channel record does. The pipe the feed
    # glued on is not a separator the app splits on, it is two names joined, so it never reaches the screen.
    named, to_his_list = apply_one_competition_name(doc['matches'], one_name_for_the_screen())
    if named:
        print('competition name: %d row(s) published under one readable name instead of a joined label' % named)
    if to_his_list:
        print('competition name: %d row(s) moved to the name his own list publishes for that competition'
              % to_his_list)

    # how long ago each fixture's own time was: a fact, so a surface can tell a row whose time passed with no result
    # from one that is still ahead. Null while the time is ahead. It is not a status and adds no status value.
    _stamp_now = now_utc()
    _passed = 0
    for rec in doc['matches']:
        rec['kickoff_passed_s'] = _kickoff_passed_s(rec.get('kickoff_utc'), _stamp_now)
        if rec['kickoff_passed_s']:
            _passed += 1
    print('kickoff passed: %d row(s) carry kickoff_passed_s' % _passed)
    _ref_src, _ref_total = settle_referee_source_contract(doc, prev_doc.get('matches'))
    # the two words that measured the wrong thing are removed, not left behind for the next reader to trust
    doc.pop('referee_with_source', None)
    doc.pop('referee_total', None)
    _rc = referee_counters(doc)
    doc.update(_rc)
    print('referee counters: centre_rows %d | fixtures_with_referee %d | from_source_file %d | '
          'from_other_lane %d | no_provenance %d'
          % (_rc['centre_rows'], _rc['fixtures_with_referee'], _rc['referee_name_from_source_file'],
             _rc['referee_name_from_other_lane'], _rc['referee_name_no_provenance']))
    print('referee names by lane: %s' % ', '.join('%s %d' % kv for kv in
                                                  _rc['referee_name_from_other_lane_by_source'].items()))
    # 2026-12-14 (parent 14:33 Cairo): kickoff_gmt is the same claim as kickoff_utc in a second field, and it
    # drifted on its own every time the kickoff was corrected - 16 of 859 rows on the 12:18:50Z build said a
    # different hour from the row's own kickoff_utc. It is generated from kickoff_utc on every build here, so
    # the two cannot disagree again, and the old value is kept as kickoff_gmt_was where it differed.
    _gmt_fixed = sync_kickoff_gmt(doc['matches'])
    _sv_fixed = settle_score_verified(doc['matches'])
    print('score_verified settled: %d row(s) corrected' % _sv_fixed)
    print('kickoff_gmt from kickoff_utc: %d row(s) corrected' % _gmt_fixed)
    # 2026-12-16 19:49 Cairo (parent), both halves of the channel slot. A TV channel the row already names goes
    # into the slot; an app-only row says which app, and never enters the slot. Then the regression check: a row
    # that carried a channel in the centre we just read and carries none now stops the build, so push.sh is never
    # reached. Refusing here is the only place that runs before the publish without touching the publish step.
    # 2026-12-17 20:32 Cairo (parent): a platform is not a channel. The slot is emptied of a platform name BEFORE
    # the TV fill, so a row that has a television channel on it takes the channel in this same build, and a row that
    # only has an app says so in `channel_app` + `channel_is_platform` instead of printing «شاهد» as a channel.
    _plat = clear_a_platform_name_from_the_channel_slot(doc['matches'])
    print('channel_ar: %d row(s) had a platform name removed from the channel slot (moved to channel_app)%s'
          % (len(_plat), '' if not _plat else ' | ' + ', '.join('%s: %s' % (x['match_key'], x['was'])
                                                               for x in _plat[:5])))
    _car = fill_channel_ar_from_a_named_tv_channel(doc['matches'])
    _app = derive_channel_app(doc['matches'])
    print('channel_ar filled from a named TV channel on the row: %d row(s) | channel_app set: %d row(s)'
          % (_car, _app))
    _lost = channel_slot_guard.lost_channels(doc['matches'], prev_doc.get('matches'))
    if _lost:
        for _e in _lost[:20]:
            print('::error::CHANNEL SLOT LOST: %s (%s x %s) carried %r and carries none now'
                  % (_e['match_key'], _e['home'], _e['away'], _e['was']))
        raise SystemExit('refusing to publish: %d row(s) lost the channel they had' % len(_lost))
    _vc = attach_value_ages(doc['matches'], _stamp_now)
    for _f in ('commentator', 'referee', 'stadium'):
        print('value age %-11s fresh %-3d stale %-3d stored %-3d missing %d'
              % (_f, _vc.get((_f, 'fresh'), 0), _vc.get((_f, 'stale'), 0),
                 _vc.get((_f, 'stored'), 0), _vc.get((_f, 'missing'), 0)))

    def _comparable(rs):
        return comparable_rows(rs)

    before = _comparable(prev_doc.get('matches'))
    after = _comparable(doc.get('matches'))
    # held[] is rebuilt by every build, so the file has to be written when the record
    # changes even if no match row did - otherwise a stale record survives every run that has no other news.
    if before == after and json.dumps(prev_doc.get('held') or [], ensure_ascii=False, sort_keys=True) == \
            json.dumps(doc.get('held') or [], ensure_ascii=False, sort_keys=True) and \
            all(prev_doc.get(k) == doc.get(k) for k in ('fixtures_with_referee', 'referee_name_from_source_file',
                                                        'referee_name_from_other_lane',
                                                        'referee_name_from_other_lane_by_source',
                                                        'referee_name_no_provenance', 'centre_rows')):
        record_build_outcome('no_content_change', rows=len(doc.get('matches') or []),
                             note='no row, held record or referee count moved against the published file')
        print('no content change: file left alone')
        return 0

    # a rebuild may not publish reads older than the file it replaces, and every build
    # says how many rows went backwards against it. updated_at is not the comparison: it moves on every build,
    # including the builds that wrote an older read over a newer one (22:22Z and 23:26Z on 2026-12-08).
    _verdict, _line = classify_older_read(doc.get('matches'), prev_doc.get('matches'))
    print(_line)
    if _verdict == 'refused':
        # 2026-12-11 (parent): the refusal goes on match_center.json. The line this guard prints has never reached
        # the file, so a centre held back by an older read and a centre nobody rebuilt published the same bytes.
        record_refusal(CENTER, doc, nonnull(prev_doc), nonnull(doc), why=_line)
        record_build_outcome('refused_older_read', rows=len(doc.get('matches') or []), note=_line)
        return 1
    if _verdict == 'no_new_live_read':
        # nothing to publish and nothing wrong: the run is green and writes no commit
        record_build_outcome('no_new_live_read', rows=len(doc.get('matches') or []), note=_line)
        return 0

    try:
        from feed_stamp import save_feed
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from feed_stamp import save_feed
    # 2026-12-12: the derivation near the channel array ran before every guard, and the 16:31:45Z build published
    # 7 app-only rows with an empty `channel_ar` and a channel named in `channels[]` - something after that point
    # cleared the field. This pass runs last, so it is the state that ships, and it prints the rows that still
    # contradict their own list: a row whose `channels[]` names a channel and whose `channel_ar` is empty is the
    # defect, whichever line produced it, and the count is how the next build says whether it came back.
    _late_filled, _late_silent = 0, []
    _platform_names = registry_platform_names()
    for _rec in doc.get('matches') or []:
        if (_rec.get('channel_ar') or '').strip():
            continue
        # 2026-12-17 23:33 Cairo (parent): a row that carries a television channel in `channels[]` prints THAT
        # channel, not the app. Measured on the 21:27:50Z centre: all 12 rows with an empty slot carried a tv entry
        # (both live ones: Eleven Sports 1 / Eleven Sports 2), so the app is only the answer when the list has no
        # television channel at all.
        _chans = [c for c in (_rec.get('channels') or [])
                  if isinstance(c, dict) and (c.get('name') or '').strip()]
        _first = (next((c for c in _chans if str(c.get('kind') or '') == 'tv'), None)
                  or next((c for c in _chans if str(c.get('kind') or '') not in ('', 'app')), None)
                  or next(iter(_chans), None))
        if not _first:
            continue
        _name = registry_channel_name(_first['name']) or _first['name'].strip()
        # 2026-12-17 22:00 Cairo (parent): a platform is not a channel. This pass runs last, so it is the state that
        # ships - and until now it put the app straight back into the slot that clear_a_platform_name_from_the_
        # channel_slot had just emptied: measured on the 19:54:54Z centre, 93 rows were cleared and 53 came back
        # carrying «شاهد» / «إم بي سي شاهد رياضة» / «MBC شاهد» / «تود». The app's name goes to `channel_app`, the
        # slot stays empty, and the row says so in `channel_is_platform`.
        if platform_key(_name) in PLATFORM_AR or _name in _platform_names:
            _app_name = PLATFORM_AR.get(platform_key(_name), _name)
            if not str(_rec.get('channel_app') or '').strip():
                _rec['channel_app'] = _app_name
            # the card reads `channel_ar`: it prints the app's name with the word that says it is an app
            _rec['channel_ar'] = app_display(_app_name)
            _rec['channel_ar_derived_from'] = 'channels[0], last pass (app)'
            _rec['channel_is_platform'] = True
            continue
        _rec['channel_ar'] = PLATFORM_AR.get(platform_key(_name), _name)
        _rec['channel_ar_derived_from'] = 'channels[0], last pass'
        _late_filled += 1
    for _rec in doc.get('matches') or []:
        if (_rec.get('channel_ar') or '').strip():
            continue
        if any(isinstance(c, dict) and (c.get('name') or '').strip() for c in (_rec.get('channels') or [])):
            _late_silent.append(_rec.get('match_key'))
    print('channel_ar last pass: %d row(s) filled from channels[] of %d walked, %d still empty with a channel '
          'named in channels[]%s'
          % (_late_filled, len(doc.get('matches') or []), len(_late_silent),
             (' (' + ', '.join(_late_silent[:5]) + ')') if _late_silent else ''))
    # 2026-12-18 00:07 Cairo (parent): `channel_primary` is the same question as `channel_ar` and was answered by
    # the source's own order, which puts the app first - the two live rows shipped «MBC شاهد» there beside
    # Eleven Sports 1 / 2 in `channels[]`. This pass runs after the slot is settled, so the two fields agree.
    _prim_changed, _prim_app = choose_channel_primary_from_the_row_channels(doc.get('matches') or [])
    print('channel_primary: %d row(s) rewritten from the row\'s own channels[] (%d of them had a platform name), '
          '%d row(s) left on an app with the « · تطبيق» suffix'
          % (_prim_changed,
             sum(1 for _r in (doc.get('matches') or []) if _r.get('channel_primary_was_platform')),
             _prim_app))
    # 2026-12-12 (parent): a build that takes a value away every cycle is worse than a build that never had it,
    # because somebody may already have seen it. Two regressions, counted on every build against the previous
    # published rows, each printed with its keys:
    #   channel_lost   the row published a channel and this build publishes none
    #   state_backwards  a fixture outside the read horizon was relabelled as one the source answered about
    _cs_counts, _cs_missing = apply_channel_state_export(doc.get('matches') or [])
    # the /debug counter the owner asked for, written where the reader already looks
    doc['channel_state_counts'] = _cs_counts.get('distribution') or {}
    doc['channel_state_doc_late'] = _cs_counts.get('doc_late')
    doc['channel_state_row_stale_hours'] = CHANNEL_ROW_STALE_HOURS
    doc['channel_not_listed_but_known_elsewhere'] = _cs_counts.get('channel_not_listed_but_known_elsewhere', 0)
    _lang = sum(a_language_is_not_a_name(r) for r in (doc.get('matches') or []))
    print('commentator name field: %d row(s) held a language instead of a name of %d walked, moved to '
          'commentator_language_note' % (_lang, len(doc.get('matches') or [])))
    _held_ch, _held_state = carry_forward_regressions(prev_doc.get('matches'), doc.get('matches') or [])
    print('carried forward from the previous published rows: channel_ar kept on %d row(s), state kept on %d row(s)%s%s'
          % (len(_held_ch), len(_held_state),
             (' | channel kept: ' + ', '.join(_held_ch[:5])) if _held_ch else '',
             (' | state kept: ' + ', '.join(_held_state[:5])) if _held_state else ''))

    nc, na = settle_channel_provenance(doc)
    print('channel_ar: %d rows say not_checked | %d say none_available' % (nc, na))
    fresh, stale, no_read = settle_referee_reading(doc, now_utc())
    print('referee_ar: %d read for this build | %d older | %d with no read time' % (fresh, stale, no_read))
    _kr, _wr, _kv, _wv = gate_referee_and_venue_by_state(doc)
    print('referee_ar by match state: %d shown | %d withheld (see referee_state) | '
          'stadium_ar: %d shown | %d withheld' % (_kr, _wr, _kv, _wv))
    _legacy = complete_legacy_keys(doc)
    if _legacy:
        print('legacy_keys: %d row(s) that recorded a move now record where from' % _legacy)
    _late = clear_the_live_minute(doc)
    if _late:
        print('minute: %d finished row(s) no longer carry the live minute they were read at' % _late)
    _stated = mark_state_gated_absence(doc)
    if _stated:
        print('absence: %d row field(s) now say whether they do not apply yet, do not apply, or are not known'
              % _stated)
    # Last, after every pass that can empty the stadium or the referee cell and the state beside it
    # (`settle_referee_source_contract`, `gate_referee_and_venue_by_state`, `mark_state_gated_absence`). Written
    # inside build() this pass was overwritten three times over, which is why 39 stadium rows and 58 referee rows
    # reached the served file with no state at all.
    every_empty_venue_or_referee_says_whether_a_read_was_attempted(doc.get('matches') or [])
    pass_order.ran('every_empty_venue_or_referee_says_whether_a_read_was_attempted',
                   reads_computed=('stadium_ar', 'referee_ar'),
                   writes=('stadium_ar_absent', 'referee_ar_absent', 'stadium_ar_read_attempt',
                           'referee_ar_read_attempt'))
    _absence_conflicts = refuse_an_absence_that_contradicts_the_attempt_record(doc.get('matches') or [])
    doc.setdefault('counts', {})['absence_conflicts'] = _absence_conflicts
    pass_order.refuse_a_read_before_the_write()
    # القيم بعد البنية: الحارس بيقيس الوثيقة اللي كل الـpasses خلصت تعدّلها، مش وثيقة هتتغيّر بعده.
    # 2026-12-14 (parent): الاسم بيوصل في مسار متأخر والقائمة اللي الشاشة بتقراها بتتبنى قبله، فالحارس
    # شاف «اسم ظهر وقائمة فاضية» ووقف البناء. الترتيت هو العيب، فالإصلاح هنا: القائمة تتكمل من الاسم بعد
    # كل المسارات وقبل الحارس، والسجل ما اتلمسش.
    summary['commentators_filled_from_the_name'] = settle_commentators_from_the_name(doc.get('matches') or [])
    summary['derived_settled'] = settle_derived_fields_from_their_stamps(doc.get('matches') or [], channels_rows)
    _stuck = derived_fields.check(prev_doc, doc, horizon_days=COMMENTATOR_HORIZON_DAYS, channels=channels_rows,
                                  kind_of=commentator_source_kind)
    summary['derived_stuck'] = len(_stuck)
    # Owner 2026-12-13 (parent 21:37 Cairo): the 40 stale values stopped the whole centre for 63 minutes and held
    # back 766 sound rows. A known value now publishes with its mark; only a value the record does not already know
    # stops the build. Order matters and is the guard: mark -> stop on new -> record -> write. Recording before the
    # check would teach the guard the value it just refused.
    summary['derived_stale_marked'] = derived_fields.mark(doc, _stuck)
    _recorded = derived_fields.read_record()
    # Owner 2026-12-15 (parent 18:19 Cairo): the record is written BEFORE the stop, so a build that refuses a new
    # field still leaves the record that makes the next build publish. The comment this replaces said the opposite
    # ("recording before the check would teach the guard the value it just refused") - and a stopped build commits
    # nothing, so the guard never learned and the same rows stopped every run for forty minutes.
    _recorded_after = derived_fields.record(doc, _stuck, recorded=_recorded) or {}
    summary['derived_stale_recorded'] = _recorded_after.get('count')
    summary['rows_on_a_known_defect'] = _recorded_after.get('rows_on_a_known_defect', len(_stuck))
    # The DECISION reads the record as it was before this build (`_recorded`), so the first sighting of a field still
    # stops the run; the WRITE above already taught the disk, so the next build publishes instead of stopping again.
    # Owner 2026-12-17 (parent 21:49 Cairo): one refused row must not kill the run. Nine consecutive refresh-centre
    # runs (#3696-#3704) stopped before writing this file because one row carried a credit the record had never seen.
    # The guard is unchanged and the value is still refused - it is taken off the row instead of taking the file with
    # it, and data/derived_fields_dropped.json names what was refused, with what value, on which stamp. The record
    # written above already knows the field, so the next build publishes it normally.
    summary['derived_refused_fields'] = derived_fields.new_fields(_stuck, _recorded)
    summary['derived_dropped'] = derived_fields.drop_refused(doc, _stuck, recorded=_recorded)
    _dropped_doc = derived_fields.read_dropped()
    DERIVED_REFUSED.update({'this_run': summary['derived_dropped'],
                            # no file at all is a running total of zero, not an unknown: the file is written the first
                            # time a value is dropped, so its absence is the count this project has never needed.
                            'total': (_dropped_doc.get('total') if _dropped_doc else 0),
                            'fields': sorted(set(summary['derived_refused_fields']))})
    if summary['derived_dropped']:
        print('::error:: derived_fields: %d value(s) refused on a field the record had never carried (%s) - the value '
              'is removed from its row and the row is published; see data/derived_fields_dropped.json'
              % (summary['derived_dropped'], ', '.join(summary['derived_refused_fields'])))
    # Owner 2026-12-15 (parent 00:18 Cairo): a known field no longer stops the build, so a row stuck past three builds
    # is named as an error instead of sitting there quietly. It names, it does not stop: one row may not hold 850.
    summary['derived_stuck_too_long'] = len(derived_fields.report_long_stuck(_recorded, _stuck) or [])
    write_attempt(doc, nonnull(doc), False, path=CENTER)
    # 2026-12-11 (owner): a claim's reference on a forbidden host is replaced at the write, and the row says what it
    # held. Measured before this: 535 provenance references in this file cited a FotMob page. Scrubbing at the write
    # is what clears that debt without a row being edited by hand, and it is the same predicate the gate asks with.
    # 2026-12-13 (parent): the ban is gone, so what the old policy removed goes back - rebuilt from the row's own
    # `value_source_banned_host` + `value_source_banned_was`, never guessed - and the fields that recorded the
    # removal are deleted.
    _restored = publish_guard.restore_banned_source_urls(doc)
    print('source urls restored: %d row field(s) rebuilt from the recorded host and path, %d left as they were, '
          '%d could not be rebuilt' % (_restored['restored'], _restored['kept'], _restored['unrestorable']))
    # 2026-12-13 (owner): a row that reads the placeholder and still names the host it was removed from says
    # "this field is banned", and nothing is banned. The URL was lost at the source - the shards carry the host and
    # no page - so the host name comes off and the placeholder stays: missing, not forbidden.
    _residue = strip_banned_residue.strip(doc)
    print('banned residue: %d row(s) reading %s had %d field(s) removed, %d row(s) naming a page left alone, '
          '%d left' % (_residue['rows'], publish_guard.NOT_PERMITTED_SOURCE, _residue['fields'],
                       _residue['untouched'], _residue['left']))
    # 2026-12-13 (parent): a count that only walks through the log is a count nobody sees. The rows the old policy
    # removed and this build cannot put back are published beside the other counters, so "these rows still say
    # not_permitted_source, and here is why" is a fact on the file rather than a line in a run.
    doc.setdefault('counts', {})['source_url_restore'] = {
        'restored': _restored['restored'],
        'already_named_a_page': _restored['kept'],
        'could_not_be_rebuilt': _restored['unrestorable'],
        'note': ('restored means the row recorded the URL it was scrubbed from and carries it again; '
                 'could_not_be_rebuilt means the row recorded the placeholder itself as the removed value, so it '
                 'keeps its placeholder and the record of why rather than a URL assembled out of a placeholder'),
    }
    _banned = publish_guard.scrub_provenance_banned_sources(doc)
    if _banned:
        print('provenance: %d reference(s) were on a host the owner forbids and now say so on the row'
              % len(_banned))
    _shaped = shape_the_rows(doc)
    print('state contract: %d row(s) carry provenance_state, match_status and fields{} beside what the app reads'
          % _shaped)
    # owner rule 2026-12-11: no field named `_ar` carries a Latin spelling. The commentator rows carry a channel
    # name in `channel_ar` and 24 of them are Latin brand names; the rule moves them to `channel_latin` and says the
    # Arabic is missing. The count is printed: a sweep that reaches no row is a sweep that proves nothing.
    _af = arabic_fields.report('match_center', arabic_fields.scrub(doc))
    # 2026-12-12 (parent): the counter at the point of failure. A build that clears a state has to say how many rows
    # it cleared and how many of them could prove their state, because the 23:50Z run cleared 414 rows and printed
    # nothing about it - the only trace was `commentator_state_absent` on the rows afterwards, and by then the
    # served file was wrong. A row with its own read behind its state is never cleared by this build now; if one
    # ever is, this line goes red instead of the row going quiet.
    _cs = COMMENTATOR_STATE_CLEARED
    print('commentator_state: %d row(s) kept their state on their own read | %d cleared (of which %d had evidence)'
          % (_cs['kept_by_own_evidence'], _cs['rows'], _cs['with_evidence']))
    # 2026-12-12 (parent): a row that carries a name and says it has none is the contradiction the reader sees first.
    # `disputed` is not one of these: it records that two sources disagree, and a name beside it is the evidence of
    # the disagreement, not a contradiction.
    # 2026-12-13 (parent): the review's three decisions, applied here so every build carries them and no rebuild
    # can put back a name a read took off. The order is the review's: a name that leaves the card does not need its
    # spelling fixed, and the split only ever looks at a field that is still two names. These run before the two
    # settles below, so the state and the source field are read off the name this build finally decided.
    _review, _reviewed_at = load_commentator_review()
    _blanked = settle_commentator_against_its_own_page(doc.get('matches') or [], _review,
                                                 load_commentator_fill_reads())
    _split = settle_commentator_joined_by_middle_dot(doc.get('matches') or [], _reviewed_at)
    _renamed = settle_commentator_spelling(doc.get('matches') or [], _reviewed_at)
    print('commentator_review: %d blanked, %d split, %d renamed' % (_blanked, _split, _renamed))
    settle_commentator_source(doc.get('matches') or [])
    # the state is read off the name, so a row cannot hold a name and say there is none
    settle_commentator_state_from_the_name(doc.get('matches') or [])
    settle_commentator_read_state(doc.get('matches') or [])
    # and the name goes in the list the detail screen reads, so the two fields cannot name different men
    settle_commentators_from_the_name(doc.get('matches') or [])
    _conf = [m for m in (doc.get('matches') or [])
             if (not_a_placeholder(m.get('commentator_ar'))
                 or any(not_a_placeholder((c or {}).get('commentator_ar'))
                        for c in (m.get('commentators') or []) if isinstance(c, dict)))
             and str(m.get('commentator_state') or '').strip().lower() not in ('announced', 'disputed')]
    _cstate = settle_channel_state_from_the_primary(doc.get('matches') or [])
    print('channel_state: %d row(s) took their state from channel_primary' % _cstate)
    # Owner 2026-12-17 (parent 11:23 Cairo): nine rows on the published centre named their channel in
    # `channel_primary` (تطبيق ثمانية x6, ثمانية 1 x2, ثمانية 2 x1) and carried an empty `channel_ar`, which is the
    # field the card draws. A name the row already holds is never published as null: it is copied into `channel_ar`
    # and marked, so the screen shows the channel a person can watch instead of nothing. The mark is the whole point -
    # `primary_fallback` says this is the nearest name the row holds, not a name a registry confirmed, and the next
    # build replaces it the moment a real Arabic name arrives.
    _fill_stats = {}
    _filled = fill_the_display_name_from_the_primary(doc.get('matches') or [], _fill_stats)
    _named = _fill_stats.get('named', 0)
    print('channel_ar: %d row(s) took the name channel_primary already carried | %d row(s) left the slot empty '
          'because the name it holds has no Arabic spelling (channel_name_unresolved)' % (_filled, _named))

    # Parent 2026-12-16 16:02 (Cairo): this correction and its refusal used to sit at 11348, three hundred lines
    # before the last three passes that write channel_ar - carry_forward_regressions at 11520,
    # settle_derived_fields_from_their_stamps at 11560, and settle_channel_state_from_the_primary just above. A
    # guard that runs before the writers measures the previous cycle. It runs here now, on the rows this build is
    # about to write.
    _refused = refuse_an_announced_channel_with_no_name(doc['matches'], now_utc())
    _left = announced_with_no_channel(doc['matches'])
    print('announced with no channel: %d row(s) corrected, %d left' % (_refused, len(_left)))
    if _left:
        raise ValueError('rows say channel_state=announced and carry no channel_ar: %s'
                         % ', '.join(str(k) for k in _left[:10]))
    _cstate_conf = [m for m in (doc.get('matches') or [])
                    if str(m.get('channel_state') or '').strip() == 'announced'
                    and not str(m.get('channel_primary') or '').strip()]
    # the mirror image, and the one nobody measured until 2026-12-16: the row announces a channel and names it in
    # channel_primary, while channel_ar - the field the card actually reads - is empty. That is a row that knows the
    # channel telling the screen there is none. It is red, not a warning: the fill above is what keeps it at zero, so
    # a non-zero here means the fill stopped working.
    _cname_conf = [m for m in (doc.get('matches') or [])
                   if str(m.get('channel_state') or '').strip() == 'announced'
                   and str(m.get('channel_primary') or '').strip()
                   and not str(m.get('channel_ar') or '').strip()]
    print('channel_ar_missing: %d row(s) announce a channel and carry no name for the card' % len(_cname_conf))
    if _cname_conf:
        print('::error:: %d row(s) announce a channel and carry no channel_ar: %s'
              % (len(_cname_conf), ', '.join(str(m.get('match_key')) for m in _cname_conf[:5])))
        print('refusing to write match_center.json: %d row(s) know the channel and tell the card there is none'
              % len(_cname_conf))
        record_build_outcome('refused_channel_ar', rows=len(doc.get('matches') or []),
                             note='%d row(s) announce a channel and carry no channel_ar' % len(_cname_conf))
        return 2
    # Parent 2026-12-16 16:02 (Cairo): the same defect one state over. A row the screen draws as `not_started`
    # that carries a real channel_primary and no channel_ar is a row that knows the channel and tells the card
    # there is none - the card prints «غير معروف» over a channel the build had in its hand. Red, with the count,
    # not a warning: the fill above keeps it at zero, so a non-zero here means the fill stopped working.
    _notstarted_conf = [m for m in (doc.get('matches') or [])
                        if str(m.get('channel_state') or '').strip() == 'not_started'
                        and str(m.get('channel_primary') or '').strip()
                        and not str(m.get('channel_ar') or '').strip()]
    print('channel_ar_missing_not_started: %d row(s) not started, named in channel_primary, nameless for the card'
          % len(_notstarted_conf))
    if _notstarted_conf:
        print('::error:: %d row(s) are not_started and carry no channel_ar: %s'
              % (len(_notstarted_conf), ', '.join(str(m.get('match_key')) for m in _notstarted_conf[:5])))
        record_build_outcome('refused_channel_ar_not_started', rows=len(doc.get('matches') or []),
                             note='%d row(s) not_started carry a channel_primary and no channel_ar'
                                  % len(_notstarted_conf))
        return 2
    print('channel_ar_promotions: %d row(s) took announced from channel_ar' % len(CHANNEL_AR_PROMOTIONS))
    print('channel_state_conflicts: %d row(s) say announced and carry no channel' % len(_cstate_conf))
    if _cstate_conf:
        print('::error:: %d row(s) say a channel was announced and name none: %s'
              % (len(_cstate_conf), ', '.join(str(m.get('match_key')) for m in _cstate_conf[:5])))
        print('refusing to write match_center.json: %d row(s) say announced and carry no channel'
              % len(_cstate_conf))
        record_build_outcome('refused_channel_state', rows=len(doc.get('matches') or []),
                             note='%d row(s) say announced and carry no channel' % len(_cstate_conf))
        return 2
    print('commentator_state_conflicts: %d row(s) carry a name and a state that is not announced' % len(_conf))
    if _conf:
        print('::error:: %d row(s) carry a commentator name and a state that says there is none: %s'
              % (len(_conf), ', '.join('%s x %s' % (m.get('home_ar'), m.get('away_ar')) for m in _conf[:5])))
        # Owner 2026-12-13 (parent): a check that refuses after the file is written and pushed protects nothing.
        # This is before save_feed, so a cycle that still finds a contradiction publishes nothing and keeps the
        # previous file. Losing a cycle is the price, and it is cheaper than a card that says two things at once.
        print('refusing to write match_center.json: %d row(s) carry a name and a state that says there is none'
              % len(_conf))
        record_build_outcome('refused_commentator_state', rows=len(doc.get('matches') or []),
                             note='%d row(s) carry a name and a state that says there is none' % len(_conf))
        return 2
    if _cs['with_evidence']:
        print('::error:: %d row(s) carried a commentator_state with its own read and lost it - a state with evidence '
              'is not a default' % _cs['with_evidence'])
    # 2026-12-12: the Latin referee name is written by several passes (the venue reference at 4309, the details feed
    # at 5181), and a lookup placed beside one of them runs before the others have spoken. Measured on Lazio x Roma:
    # referee_latin F. Maresca was on the row and referee_ar stayed null. So the map is applied last, over every row,
    # where the Latin name is whatever the build finally decided.
    # the curated-table fill used to run here, after the referee cell had already settled. That is what published a
    # row carrying `referee_ar` and `referee_ar_absent` at once: the fill wrote the name back over a state the settle
    # had just set. It now runs before the cell settle (see `_ref_curated` above), so the settle is the last writer.
    if LAST_READ_AT:
        doc['last_read_at'] = LAST_READ_AT
    else:
        print('::warning:: match_center.json is being written with no read stamp: this build read no source over HTTP')
    # The lock at the end of the path, immediately before the write: a `score_was` that equals `score` is not a move,
    # and the app reads it as one. Owner 2026-12-15 01:31 Cairo. Placed here, after every pass that can write
    # `score`, so no earlier pass can put the stale mark back.
    _sw_cleared, _sw_kept = clear_a_score_that_did_not_change(doc.get('matches') or [])
    pass_order.ran('clear_a_score_that_did_not_change', reads_computed=('score',), writes=('score_was',))
    print('score_was: %d row(s) cleared because the score did not move | %d kept with a real move'
          % (_sw_cleared, _sw_kept))
    # Owner 2026-12-15 02:00 Cairo: a row seeded onto a date nothing read is moved to the date its channels row's
    # evidence names. Runs late so it sees the row the build finally shaped, and before the write so the key it
    # moves to is the key that is published.
    _date_moved = settle_a_projected_date_against_its_channel_evidence(doc, channels_rows)
    pass_order.ran('settle_a_projected_date_against_its_channel_evidence',
                   reads_previous=('kickoff_evidence', 'source'),
                   writes=('date', 'kickoff_utc', 'match_key'))
    print('projected date: %d row(s) moved onto the date their channels row names | the rest kept their date'
          % _date_moved)
    # Owner 2026-12-18 (parent 02:11 Cairo): last, so it covers every pass that filled a field or wrote a reason -
    # including the refusals above, which can take a name off a row.
    state_every_row(doc.get('matches') or [])
    clear_the_reason_the_value_answered(doc.get('matches') or [])
    # 2026-12-18 (parent 08:39 EET): `refresh-kickoff-reread` was the third writer of this file - it moved a
    # corrected kickoff's key on the row the app clicks through - and a second writer of a whole-file rebuild is a
    # rebase conflict on every cycle that meets it. The centre is the only writer now, so the corrections it applied
    # are read from the record that lane publishes instead: `data/kickoff_reread_worker.json` `centre_moves`.
    # Applied last, before the write, because the move changes the row's own key. Idempotent: once the row carries
    # the new key the same record answers `absent` and changes nothing.
    _moved = apply_the_kickoff_moves_the_reread_lane_recorded(doc)
    if _moved:
        print('kickoff moves from the reread lane: %d row(s) re-keyed from its record' % _moved)
    # Owner 2026-12-18 (parent 17:26 Cairo): the goals a row lost since the last published cycle, and the count of
    # cancellations this build typed against a goal row. Both are written here, after every pass has shaped the rows
    # and before the write, so the numbers describe the file that is about to be published.
    _left = note_the_goals_that_left_the_list(doc, prev_doc)
    _counts = doc.setdefault('counts', {})
    _gc = dict(GOALS_CANCELLED)
    _gc['entries'] = 0
    _gc['rows_with_the_field'] = 0
    _gc['shrunk_this_build'] = dict(SHRUNK_CANCELLED)
    _seen_cancelled = set()
    for _r in (doc.get('matches') or []):
        # Belt and braces: a row that reached the file without passing the typer this build still gets shrunk,
        # so the published file never carries copies of one event because of which path the row took.
        shrink_the_cancelled_events(_r)
        _lst = _r.get('goals_cancelled_without_a_goal')
        if not isinstance(_lst, list) or not _lst:
            continue
        _gc['rows_with_the_field'] += 1
        _gc['entries'] += len(_lst)
        for _e in _lst:
            if isinstance(_e, dict):
                _seen_cancelled.add((str(_e.get('team')), _e.get('minute'), str(_e.get('seen_at'))))
    _gc['distinct_events'] = len(_seen_cancelled)
    _counts['goals_cancelled'] = _gc
    _counts['goals_removed_since_previous'] = _left['goals']
    if _left['goals']:
        print('goals that left a row since the previous cycle: %d on %d row(s) - each one recorded with its side, '
              'minute, player and the stamp it was published in' % (_left['goals'], _left['rows']))
    changed, marker = save_feed(CENTER, doc)
    record_build_outcome('wrote', rows=len(doc.get('matches') or []), marker=marker, changed=bool(changed))
    _glyph = arabic_fields.normalise_arabic_letters(doc)
    print('arabic_chars_without_glyph: before %s -> after %s (%d string(s) rewritten over %d row(s))'
          % (json.dumps(_glyph['before'], ensure_ascii=False), json.dumps(_glyph['after'], ensure_ascii=False),
             _glyph['changed_strings'], len(doc.get('matches') or [])))
    print('wrote match_center.json at %s (changed: %s)' % (marker, changed))
    return 0


def _team_ids_of(rec):
    """{side: team id} from the row's own fields, falling back to the two ids in its match_key."""
    out = {}
    parts = str(rec.get('match_key') or '').split('|')
    for side in ('home', 'away'):
        tid = str(rec.get(side + '_team_id') or '')
        if not tid and len(parts) == 4:
            tid = parts[2] if side == 'home' else parts[3]
        tid = tid[3:] if tid.startswith('ys:') else tid
        out[side] = tid
    return out


def _name_from_files(name, tid, decided, listed):
    """The source record for a name that one of this build's own files states, or None.

    The order is the order the build writes them: the decided table, then the channels row the fixture arrived
    on. A name the file states with a qualifier team_display_names appended is that file's name plus the
    qualifier, and the record says which.
    """
    if decided and name == decided:
        return {'source': 'team_names', 'source_label': 'data/team_names.json',
                'team_id': tid, 'as_decided': decided}
    if listed and name == listed:
        return {'source': 'match_channels', 'source_label': 'match_channels.json', 'as_listed': listed}
    if listed and name.startswith(listed + ' '):
        return {'source': 'match_channels', 'source_label': 'match_channels.json',
                'as_listed': listed, 'qualified_by': 'team_display_names'}
    if decided and name.startswith(decided + ' '):
        return {'source': 'team_names', 'source_label': 'data/team_names.json',
                'team_id': tid, 'as_decided': decided, 'qualified_by': 'team_display_names'}
    return None


def mark_team_name_provenance(rows, table=None, channels=None, unnamed=None):
    """Say, on every row, where each team name it publishes came from.

    Owner 2026-12-15 (parent 19:56 Cairo): `competition_ar_provenance` answers "which page said this" on every row
    and the team name answered it on none, so a club that appears under two spellings could not be explained. Same
    shape as the competition field, not a new vocabulary.

    Rewritten 2026-12-16 (parent 09:52 Cairo) after measuring the first version: it asked a `from_channels` flag no
    row carries, so 471 of 872 rows fell through to `carried` - "the previous build" is not a source, it is the
    absence of one. The channels row that seeded the fixture is a source: it states the name in its own
    `home_name_ar`/`away_name_ar`, and 470 of those 471 print exactly its two names. So each side is decided from
    the file that states the name the row prints:

      * `data/team_names.json` - the decided table, one name per team id;
      * `match_channels.json`  - the name the channels row arrived with, recorded as it listed it;
      * `team_display_names`   - the qualifier added where two ids share a name, recorded beside the name it qualified;
      * the same team id on another row of this build - a projected fixture no channels row covers yet still prints
        the name the id is published under elsewhere, and that row cites the file.

    A side whose name none of those state is not published: an Arabic name on the wrong club is worse than no name,
    and a name nobody decided is the same defect one step earlier. The value is dropped and written into `unnamed`
    (the caller puts it on the document as `team_names_unnamed`), so the count says what left instead of the row
    carrying it quietly.
    """
    table = team_names.load() if table is None else table
    chan = {}
    for ch in channels or []:
        if not isinstance(ch, dict):
            continue
        for key in [ch.get('match_key')] + list(ch.get('legacy_keys') or []):
            if key:
                chan.setdefault(key, ch)
    out = {'team_names': 0, 'match_channels': 0, 'mixed': 0, 'qualified': 0, 'from_another_row': 0,
           'unrecorded': 0, 'unnamed': 0}
    rows = [r for r in (rows or []) if isinstance(r, dict)]

    # Pass 1: what the files state, side by side.
    decided_sides = {}
    for rec in rows:
        ids = _team_ids_of(rec)
        ch = chan.get(rec.get('match_key')) or {}
        sides = {}
        for side in ('home', 'away'):
            name = (rec.get(side + '_ar') or '').strip()
            if not name:
                continue
            tid = ids.get(side) or ''
            decided = ((table or {}).get(tid) or {}).get('name') or ''
            listed = (ch.get(side + '_name_ar') or '').strip()
            rec_prov = _name_from_files(name, tid, decided, listed)
            if rec_prov:
                sides[side] = rec_prov
                if tid and rec_prov['source'] == 'match_channels':
                    decided_sides.setdefault(tid, (name, rec_prov))
                elif tid:
                    decided_sides.setdefault(tid, (name, rec_prov))
        rec['_name_sides'] = sides

    # Pass 2: a side no file states takes the name its own team id is published under on another row of this build.
    for rec in rows:
        sides = rec.pop('_name_sides', {}) or {}
        ids = _team_ids_of(rec)
        for side in ('home', 'away'):
            name = (rec.get(side + '_ar') or '').strip()
            if not name or side in sides:
                continue
            tid = ids.get(side) or ''
            known = decided_sides.get(tid) if tid else None
            if known and known[0] == name:
                src = dict(known[1])
                src['via'] = 'the same team id on another row of this build'
                sides[side] = src
                out['from_another_row'] += 1
            else:
                rec[side + '_ar'] = None
                out['unnamed'] += 1
                if unnamed is not None:
                    unnamed.append({'match_key': rec.get('match_key'), 'side': side, 'field': side + '_ar',
                                    'name': name,
                                    'reason': ('no file states this name: data/team_names.json has no decided row '
                                               'for the id and match_channels.json does not print it')
                                              if not known else
                                              ('the id is published as %r on another row of this build, and this '
                                               'row prints a different name' % (known[0],))})
        if not sides:
            if rec.get('home_ar') or rec.get('away_ar'):
                rec['team_name_provenance'] = {
                    'source': 'unrecorded',
                    'reason': 'the row publishes a name with no id and no channels row to cite'}
                out['unrecorded'] += 1
            continue
        srcs = sorted({s['source'] for s in sides.values()})
        prov = {'source': srcs[0] if len(srcs) == 1 else 'mixed'}
        prov['source_label'] = ('data/team_names.json' if srcs == ['team_names']
                                else 'match_channels.json' if srcs == ['match_channels']
                                else 'data/team_names.json + match_channels.json')
        prov['sides'] = sides
        if any(s.get('qualified_by') for s in sides.values()):
            prov['qualified_by'] = 'team_display_names'
            out['qualified'] += 1
        rec['team_name_provenance'] = prov
        if len(srcs) == 1:
            out[srcs[0]] += 1
        else:
            out['mixed'] += 1
    return out

if __name__ == '__main__':
    sys.exit(main())
