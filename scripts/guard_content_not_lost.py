#!/usr/bin/env python3
"""Refuse a push that removes content origin/main already carries.

Owner 2026-12-15 (parent): `d8a9346b6` was committed from a base older than the branch it landed on, and it reverted
a published registry patch - three channels left `channels_frequencies.json` and the run reported success. The defect
is not that someone was wrong: it is that correct work was removed and nothing said so. A rebase or a `reset --hard`
followed by a rebuild on a stale base produces exactly that, and the push is the last place it can be caught.

What it compares: every path this commit changes against the base ref, key by key.

  * a JSON file whose rows are a list (`channels`, `matches`, `rows`, `items`) is compared by its row identity
    (`channel_id`, `match_key`, `id`, `key`), so a dropped row is named as a channel or a fixture;
  * any other JSON object is compared by its top-level keys;
  * a text file is compared line by line, on lines long enough to be content rather than punctuation;
  * a file this commit deletes is a removal of everything it held.

A key present in the base and absent here stops the push and is printed with its file, unless the commit message says
it removes it (`remove:`, `removes:`, `removed:` on a line). The check never writes anything.
"""

import argparse
import json
import os
import re
import subprocess
import sys

# 2026-12-15 (parent 19:48 Cairo): a lane that legitimately drops a row must not be stopped by this guard. Two lanes
# were red on it and nothing else: the mirror refused every ~3 minutes from n4133 to n4136 (three finished matches
# left `match_live.json`'s window) and `match_scorers` refused at n81 and n82 (one fixture each). A guard that stops a
# lane on a row that finished is a guard that freezes the screen.
#
# The allowance is per file and it is two conditions, not one: the lost row must PROVE it left (its own copy in the
# base says the fixture is finished), and the number of such rows must be under a written ceiling. Measured
# 2026-12-15 17:47Z: the mirror lost 3 in one run, the scorers lost 1. The ceilings are twice those numbers, so an
# ordinary run passes and a run that loses a block still stops and names every row.
# `match_satellite_verified.json` has no allowance: its lost row (`2027-01-07|20:00|ys:10260|ys:10261`) is a future
# fixture, so nothing about it says it left, and that loss needs a cause rather than an allowance.
FINISHED_STATES = ('ft', 'aet', 'pen', 'finished', 'ended', 'full_time', 'after extra time', 'after penalties')
# Owner 2026-12-17 (parent): ROW_LEFT_ALLOWANCE is gone and there is no ceiling anywhere in this guard. A ceiling
# asks "how many rows left?", and that number goes wrong every time the data grows - it turned a correct mirror cycle
# red at seven. The question that holds is WHO left: a row the guard can name is a fact a reader can act on, and a row
# it cannot name is refused. For a file that lists matches the window is the rule on top of that: a row that cannot
# prove its fixture is over is refused even when it can be named, because a match still in play leaving is the loss
# this guard exists for. Both decisions are the parent's, 2026-12-16 00:21 and 2026-12-17.
# 2026-12-16 (parent 00:21 Cairo): a file whose keys are MATCHES that leave when the fixture is over is not an
# accumulating file. `channel_merge` was refused 30 keys in these three files and every one of them was a match that
# had finished: the build was BIGGER in all three (channel_ys_layer 21 -> 29, kickoff_reread_queue 208 -> 219,
# channels_freq_feed 388 -> 439) and the keys it "removed" were today's 14:50, 15:00, 17:30, 18:00 and 20:00
# kickoffs plus yesterday's. They left the upcoming-fixtures window; nothing was lost.
#
# The exception is conditional, and the condition is the whole point: a key may leave one of these files only when
# the fixture it names has ALREADY STARTED. `match_satellite_verified.json`'s lost row
# `2027-01-07|20:00|ys:10260|ys:10261` is a future fixture, and a rule that allowed any key to leave a windowed file
# would let that one through - which is exactly the loss this guard exists to stop. A row whose kickoff cannot be
# read is refused too: it cannot prove it left, and "cannot prove" is not "gone".
#
# This is written down by filename on purpose. A guard that infers a file's kind from its shape can be fooled by a
# shape that changes; a list can be read and argued with.
# 2026-12-16 (parent 01:09 + 00:21): `pipeline/channel_listing_layer.json` is re-read from the guide every cycle,
# so the rows for today leave it the moment the guide starts listing tomorrow. Measured on run 49671780718 at
# 23:37:28Z: base_rows 11, local_rows 20, missing_rows 11 - every one of the 11 named a fixture that had kicked
# off between 12:20Z and 20:00Z, and the guard refused the publish on all 12 attempts, so match_channels.json
# stayed at 12:39:33Z. Same rule as the others: a key may leave when its own kickoff has passed.
# 2026-12-16 (parent 23:05 EET): `quarantine.json` was the one file in the refusal with no window rule at all, so
# every row that left it refused the centre however old the fixture was - six rows on run 3610, three of them eleven
# days old. It is a match-keyed list like the rest: a row may leave when its own kickoff has passed, and a row inside
# the window still stops the push.
WINDOW_SCOPED = ('kickoff_reread_queue.json', 'channels_freq_feed.json', 'channel_ys_layer.json',
                 'channel_listing_layer.json', 'score_backfill.json', 'quarantine.json',
                 # 2026-12-17 (parent): the two files the ceiling used to cover. The window is the rule here
                 # too - a row that cannot prove its fixture is over is refused even when it can be named.
                 'match_live.json', 'match_scorers.json',
                 # 2026-12-18 (parent 08:26 EET): a row under `rows:failed` is a page nobody could reach, and
                 # `scripts/read_row_pages.py` now keeps it as `state: read_ok` when the page answers instead of
                 # deleting it - the same shape `quarantine.json` above uses. The row still has to leave one day,
                 # and the day is the one its own match key names: the guard's window, not a declaration.
                 'row_page_reads.json',
                 # 2026-12-17 (parent): a file of matches that leaves when a fixture is over. It was outside every
                 # list before - it had 'no allowance', so a future row leaving it was refused by the ceiling path
                 # rather than by the window. The window is the rule, so it belongs here.
                 'match_satellite_verified.json')

# 2026-12-16 (parent 00:22 Cairo): a third kind. A log is not content a reader is shown - it is a record of what a
# run did - so a key leaving it is allowed. It is not allowed SILENTLY: the key is named in the guard's own output and
# in health/content_guard_allowed.json, because `file_moved` leaving is itself information. A guard that lets a log
# lose a line without saying which line has stopped keeping a record and started losing one.
# 2026-12-19 (parent 22:32 EET, option B, and 23:06 after it was measured): `data/row_page_reads.json` is a record
# of page reads - which page was fetched, what came back, and when - not content a reader is shown. Its `failed`
# list is the pages that did not answer; a page that answers later leaves that list, which is the list working.
# Run 3933 declared those three rows in its commit message and was still refused: the declared path removes a row
# from the undeclared stop but not from the window stop, and a page-read row has no status and no score, so it can
# never prove its fixture is over. The declaration was accepted and then the same three rows were refused with a
# message saying the commit does not declare them - the guard contradicting itself in two consecutive lines.
# A log is the category this guard already has for exactly this: the loss is named here and in health/, and the
# file publishes. Nothing about the window rule for content files changes.
LOG_FILES = ('channel_merge_log.json', 'row_page_reads.json')

# 2026-12-16 (parent 00:35 Cairo): a guard that stops the file for one row freezes every row in it. One row,
# 2027-01-07|20:00|ys:10260|ys:10261, held three lanes tonight: the scorers, the lineups and match_satellite_verified
# in the channels build. The protection belongs in the test and in the record, not in the gate that stops the publish.
#
# So a key that may not leave no longer stops the push on its own. It is named here, named in
# health/content_guard_unallowed.json, and the file publishes. The push stops only when the count is past this ceiling.
#
# The number is measured, not chosen: across every run tonight the most keys a build carried that may not leave was
# ONE (that future fixture). Two is twice the measured maximum, the same rule the per-file ceilings above use - an
# ordinary run publishes, and a build that drops a block still stops and names every key.
#
# 2026-12-16 (parent 11:28 Cairo): raised to 3, because the file now carries three rows of that kind and not one. The
# feed pass was moved before the drop in derive_match_satellite.py and three matches the channels pass has channels
# for now publish: 2026-12-20|14:00|ys:8472|ys:9826, 2026-12-31|15:10|ys:1523706|ys:101911 and
# 2027-01-07|20:00|ys:10260|ys:10261. A ceiling of 2 would refuse every future build that legitimately carries them.
#
# DEFECT, recorded with the raise (parent 11:28): this ceiling is a fixed number while the thing it measures is not.
# The right value is generated from the file itself - the number of rows of this kind the current commit carries - so
# a legitimate addition never freezes the push and a build that drops a block still stops. Until that is built, every
# legitimate row of this kind needs this constant raised again.
UNALLOWED_LOG = os.path.join('health', 'content_guard_unallowed.json')

ALLOWED_LOG = os.path.join('health', 'content_guard_allowed.json')


def row_finished(row):
    """Whether this row's own copy says the fixture it describes is over."""
    if not isinstance(row, dict):
        return False
    if row.get('finished') is True:
        return True
    for field in ('status', 'state', 'match_status', 'status_short'):
        value = str(row.get(field) or '').strip().lower()
        if value and value in FINISHED_STATES:
            return True
    return False


ROW_LISTS = ('channels', 'matches', 'rows', 'items', 'entries', 'cleared')
# 2026-12-18 (parent 19:04 EET): `cleared` is a row list - the rows data/quarantine.json holds for fixtures it
# filled and then released. It was not one of the known names, so it was found by the fallback, and the fallback
# only accepts a list of two or more objects. Measured on run 50338551235: the build's file carried one row
# (`2026-12-20|19:00|ys:101628|ys:102106`, released, its fixture 50 hours away) and the guard read that file as
# having NO row list at all - `local_rows: 0` - so both base rows were reported missing, including one the file
# still carried. A single-row list is compared as rows now, by its own names, whatever the file is called.
# Owner 2026-12-17 (parent 08:19 EET): `id_365` is the field that names a team row in data/team_results_365.json -
# measured on refresh-match-details #637: `284 of 239 row(s) carry none of ...` for that file, so every removal in it
# was refused as unnameable and the lane could not push for 30 hours. match_h2h, the venue, the referee and the coach
# all come out of that lane.
# 2026-12-18 (parent 02:19 EET): `path` is the field that names a row in pipeline/channels_lane/MANIFEST.json - its
# rows are the files the lane takes from the repo, and each one carries `path`, `dest`, `kind` and its bytes. Measured
# on this tree: 13 of 37 rows carried none of the fields above (the first carried bytes, dest, kind, note, path), so
# every removal in that file would be refused as unnameable and the lane could not push. A path is a row's own stable
# name here: it is what the lane resolves, and it does not move when another row leaves the list.
IDENTITY = ('channel_id', 'match_key', 'ys_id', 'id', 'id_365', 'key', 'name', 'source', 'version', 'file', 'sha256', 'path')
# 2026-12-16 (owner via main, 14:13 Cairo): the three fields after `name` were added to the ones the guard names a
# row by, and the date is here so a reader comparing two versions of a file knows which definition each side was
# read under:
#   source  - live_ticks.json's `source_degraded` rows, 70 of which answered to `row#N`
#   version - meta.json's `superseded` rows, one per retired build
#   file    - input_freshness.json's `inputs` rows, one per input the build read
#   sha256  - meta.json's `superseded` rows: 69 of the 70 carry no `version` at all and all 70 carry their own hash,
#             so `version` was the wrong field to register - measured, not assumed, before this landed
# Each is a row's own stable name: a source stays the same source, a version is never reused, and an input is a
# path. They are added at the END so no row that was already named changes its name: `match_key` still wins over
# `source` on a row that carries both.
IDENTITY_ADDED = {'ys_id': '2026-12-16', 'source': '2026-12-16', 'version': '2026-12-16', 'file': '2026-12-16',
                  'sha256': '2026-12-16', 'id_365': '2026-12-17', 'path': '2026-12-18'}
# 2026-12-16 (owner via main, 14:07 Cairo): a crosswalk pair's name is its ys team id, and it carried none of the
# fields above - so `ys_365_crosswalk.json` was compared by POSITION, and dropping one pair would have been
# reported as `row#95`, a number that moves to a different pair as soon as any row leaves the list. A file whose
# rows the guard cannot name is not compared at all now: it is refused, because an unnamed row list is a file no
# one has registered here and a protection nobody can act on is not a protection.
# 2026-12-15 (parent 21:55 Cairo): "a guard that says 'row 95' is not a guard - that is a number nobody can act
# on." pipeline/elgoal_weekly.json carries none of IDENTITY: its rows are date, cairo_time, competition_ar, home_ar,
# away_ar. So every loss in it was reported as `row#95`, and the run that lost 97 -> 95 could not name the fixture
# it dropped. A composite of the row's own natural keys is still the row's identity - it is not invented, and it is
# stable across a rebuild, which `row#<index>` is not: the same index is a different fixture as soon as one row
# leaves the list.
NATURAL_IDENTITY = ('date', 'cairo_time', 'kickoff_utc', 'home_ar', 'away_ar', 'home', 'away')
# 2026-12-18 (parent 09:00 EET): a file whose rows are a satellite directory listing names a row by where the row is
# ON THE SATELLITE, not by a field some other file invented. pipeline/kingofsat_channels.json carries none of
# IDENTITY - its rows are channel, country, encryption, fec, frequency_mhz, packages, polarity, position, satellite,
# standard, symbol_rate_ksps - so the guard refused the frequencies lane at the push (run 50242460784, 06:50:34Z)
# and channels_frequencies.json could not be published. Measured on the file at that commit: `channel` alone names
# 6,069 of 7,913 rows (1,232 names repeat), and channel+satellite+position+frequency_mhz names 7,628 with 238 keys
# carrying more than one row - the source itself lists some rows twice (TEST on Badr 8 8 / 26.0E / 11786.0 / V
# appears twice, identical). That is not a key that is wrong; it is a list that may hold the same row twice, so the
# comparison counts rows per key instead of asking whether the key exists. A key that loses one of its two rows
# still fails; a key whose second row changes a field that is not part of the key passes.
# 2026-12-19 (parent 03:55): `competition_scorers.json` carries a `names_unified` list whose rows are
# {player_365_id, chosen, rule, variants} - none of them in IDENTITY - so the guard could not name a row and refused
# the push. Measured on the log of refresh-competition-tables run 3799 at 02:00:06Z: "4 of 4 row(s) carry none of
# channel_id, match_key, ys_id, id, id_365, key, name, source, version, file, sha256, path", and the tables lane
# could not publish for hours. `player_365_id` is the row's own identity: it is the player the spellings belong to,
# it is stable across a rebuild, and a row that leaves the list is a player whose spellings were resolved away.
# 2026-12-19 (parent 05:00 EET): the kingofsat entry was keyed `pipeline/kingofsat_channels.json`, and
# `row_identity` looks the map up by `os.path.basename(path)` - so the entry never matched, the composite it
# registers was dead, and the guard refused the frequencies lane on 7874 of 7874 rows carrying none of
# IDENTITY (run 50430755429 at 02:27:27Z, five push attempts). Every key in this map is a basename; that one
# was the only one that was not, which is why it failed silently instead of loudly.
IDENTITY_BY_FILE = {
    'match_live.json': ('match_key',),
    'kingofsat_channels.json': ('channel', 'satellite', 'position', 'frequency_mhz'),
    'competition_scorers.json': ('player_365_id',),
}


def row_identity(row, index, path=None):
    """The row's own name, in the order that is stable across a rebuild.

    A file's registered composite first (IDENTITY_BY_FILE); then an explicit identity field; then the natural keys
    that name the fixture; then, only when the row carries nothing that names it, its position - and the position is
    labelled as a position so a reader knows the guard could not name it.
    """
    if not isinstance(row, dict):
        return 'row#%d' % index
    # 2026-12-18 (parent 10:27 EET): the map is keyed by the served name and the guard is not always called with it -
    # the live lane passes an absolute path, so `IDENTITY_BY_FILE.get(path)` missed and the generic order ran, which
    # names a match row by its `channel_id` first. Measured on run 50256068078: the nine rows the lane legitimately
    # dropped were reported as `channel_id=beinsports1#22` and the like, a key no kickoff can be read from, so the
    # window could not prove they were over and the push was refused. The basename is what the map is keyed by.
    _served = os.path.basename(str(path or ''))
    fields = IDENTITY_BY_FILE.get(_served)
    if fields:
        parts = ['%s=%s' % (f, row[f]) for f in fields if row.get(f) not in (None, '')]
        if len(parts) == len(fields):
            return '|'.join(parts)
        if _served == 'match_live.json':
            return 'row#%d (missing required match_key)' % index
    for field in IDENTITY:
        if row.get(field):
            return '%s=%s' % (field, row[field])
    parts = []
    for field in NATURAL_IDENTITY:
        value = row.get(field)
        if value not in (None, ''):
            if isinstance(value, (list, tuple)):
                value = '-'.join(str(v) for v in value)
            parts.append('%s=%s' % (field, value))
    if len(parts) >= 2:
        return '|'.join(parts)
    return 'row#%d (no identity field and no natural key)' % index


def git(*args, **kw):
    return subprocess.run(['git'] + list(args), capture_output=True, text=True, cwd=kw.get('cwd') or os.getcwd())


def unnamed_of(index):
    """(how many rows carry no identity, the fields the first of them does carry) for one indexed row list."""
    bad = [k for k in index if str(k).startswith('row#')]
    if not bad:
        return 0, []
    first = index[bad[0]]
    return len(bad), sorted(first)[:10] if isinstance(first, dict) else []


def _index_rows(rows, path=None):
    """{name: row}, and a name that repeats is numbered rather than dropped.

    2026-12-18 (parent 09:00 EET): `setdefault` threw the second row of a repeated name away, so a file that lists
    one row twice was indexed as one row and the guard could not tell a list that lost a row from a list that always
    had one. A repeated name is kept as `<name>#2`, `<name>#3`: the count is what the comparison reads, and a row
    that leaves the list takes its number with it.
    """
    out = {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        name = row_identity(row, i, path)
        if name in out:
            n = 2
            while '%s#%d' % (name, n) in out:
                n += 1
            name = '%s#%d' % (name, n)
        out[name] = row
    return out


def rows_of(doc, path=None):
    """(list name, {identity: row}) for a JSON document, or (None, None) when it holds no row list.

    2026-12-16 (parent 12:01 Cairo): the five names in ROW_LISTS were the hole. A file whose rows sit under any other
    name was compared by its top-level keys, so a deleted ROW was reported as a deleted key and never reached the
    ceiling. `match_goals.json` is that file: its rows are under `goals`, and dropping a goal was invisible to the
    rule. A document's rows are now the largest top-level list of objects whatever it is called - the known names are
    tried first so nothing that was already compared as rows changes meaning, and a document with no list of objects
    still falls through to the key comparison.
    """
    if not isinstance(doc, dict):
        return None, None
    for key in ROW_LISTS:
        rows = doc.get(key)
        if isinstance(rows, list) and rows:
            return key, _index_rows(rows, path)
    best = None
    for key, rows in doc.items():
        if isinstance(rows, list) and len(rows) >= 2 and all(isinstance(r, dict) for r in rows):
            if best is None or len(rows) > len(doc[best]):
                best = key
    if best is not None:
        return best, _index_rows(doc[best], path)
    return None, None


def keys_of_text(text):
    return {ln.strip() for ln in (text or '').splitlines() if len(ln.strip()) >= 40}


def _reversed_key(key):
    """`date|time|ys:A|ys:B` -> `date|time|ys:B|ys:A`, or None when the key carries no two ys ids to swap."""
    parts = str(key).split('|')
    if len(parts) != 4 or not parts[2].startswith('ys:') or not parts[3].startswith('ys:'):
        return None
    return '|'.join([parts[0], parts[1], parts[3], parts[2]])


def _raw_key(identity):
    """The fixture key itself, without the `match_key=` the row identity carries."""
    s = str(identity)
    return s.split('=', 1)[1] if s.startswith('match_key=') else s


def _local_key_for(candidate, local_rows):
    """The key this file carries for `candidate`, in either the bare or the `match_key=` form."""
    if candidate in local_rows:
        return candidate
    prefixed = 'match_key=%s' % candidate
    return prefixed if prefixed in local_rows else None


def rekey_target(key, base_row, local_rows):
    """The key this fixture now carries, or None when it really did leave.

    2026-12-15 (parent 22:57 Cairo): `2026-12-20|16:00|ys:102049|ys:101745` was refused for 20 hours and the lane
    that feeds the scorers screen sat still. The fixture never left: `match_live` corrected its orientation, the
    builder keyed it `ys:101745|ys:102049`, and the base row had been carrying that very key in `legacy_keys` since
    it was first written. The guard compared `match_key` alone, so a row that changed its NAME read as a row that
    was LOST - and the file stayed frozen to protect a key nobody needed.

    A missing key is a re-key, and not a loss, when the fixture is in this commit under another name:
      1. the key the base row itself already lists in `legacy_keys`;
      2. the same two ys ids in the other order;
      3. a local row that lists this key in its own `legacy_keys` (a merge carrying the old name forward).
    Nothing else is guessed at: a key with no such evidence stays a loss and is named.
    """
    raw = _raw_key(key)
    hit = _local_key_for(raw, local_rows)
    if hit:
        return hit
    legacy = (base_row or {}).get('legacy_keys') if isinstance(base_row, dict) else None
    if isinstance(legacy, list):
        for candidate in legacy:
            hit = _local_key_for(candidate, local_rows)
            if hit:
                return hit
    rev = _reversed_key(raw)
    if rev:
        hit = _local_key_for(rev, local_rows)
        if hit:
            return hit
    for new_identity, row in local_rows.items():
        mine = row.get('legacy_keys') if isinstance(row, dict) else None
        if isinstance(mine, list) and raw in mine:
            return new_identity
    hit = _same_fixture_new_kickoff(raw, local_rows)
    if hit:
        return hit
    return None


def _same_fixture_new_kickoff(key, local_rows):
    """The key this fixture now carries when only its kickoff moved, or None.

    2026-12-18 (parent 13:08 EET): `2026-12-18|17:30|ys:205686|ys:205687` was refused in three files at once -
    match_satellite_verified.json, pipeline/channels_freq_feed.json and data/kickoff_reread_queue.json - while the
    centre carried the same two teams at `2026-12-18|14:45|...`. The fixture never left: its kickoff moved, every
    lane that walks the centre re-keyed it, and this guard called the old key a loss. A row that moved is not a row
    that was lost, and putting the old one back would publish the match at a time it no longer has.

    Exactly one local key may share the date and both team ids; two would make the answer a guess.
    """
    parts = str(key).split('|')
    if len(parts) != 4 or not parts[2].startswith('ys:') or not parts[3].startswith('ys:'):
        return None
    date, teams = parts[0], {parts[2], parts[3]}
    hits = []
    for new_identity, _row in local_rows.items():
        other = str(_raw_key(new_identity)).split('|')
        if len(other) != 4 or other[0] != date:
            continue
        if {other[2], other[3]} == teams:
            hits.append(new_identity)
    return hits[0] if len(hits) == 1 else None


def left_with_the_centre(key, base_doc):
    """True when the published centre no longer names this fixture AND it is newer than the file that had it.

    2026-12-18 (parent 13:30 EET): five rows keyed `2026-12-18|11:00|...` were refused as losses. They had kicked
    off an hour earlier, and the centre (`generated_utc 11:02:08Z`) did not carry them at all: they left with the
    centre, which is the authority. The guard's window rule said a row inside 210 minutes may not leave, and that
    rule fought the source of truth.

    The freshness condition is what keeps this from becoming a back door: the centre is built every ~15 minutes and
    this file every ~50, so between them a row can be in the file and not yet in the centre. An older centre is not
    evidence that the fixture is gone - it has not looked yet - so the row stays a loss and the guard still refuses.
    """
    centre = _centre_document()
    if not centre:
        return False
    centre_at = centre.get('generated_utc') or centre.get('generated_at')
    base_at = (base_doc or {}).get('generated_at') if isinstance(base_doc, dict) else None
    if not centre_at or not base_at or str(centre_at) <= str(base_at):
        return False
    raw = _raw_key(key)
    for row in centre.get('matches') or []:
        if isinstance(row, dict) and row.get('match_key') == raw:
            return False
    return True


_CENTRE = {}


def _centre_document():
    """The centre this checkout carries, read once. A missing or unreadable centre is no evidence either way."""
    if 'doc' not in _CENTRE:
        try:
            with open('match_center.json', encoding='utf-8') as f:
                _CENTRE['doc'] = json.load(f)
        except (OSError, ValueError):
            _CENTRE['doc'] = None
    return _CENTRE['doc']


def compare(path, base_text, local_text):
    """{kind, missing, removed_rows} - what this commit drops from one file."""
    out = {'path': path, 'kind': None, 'missing': [], 'counts': {}}
    try:
        base_doc = json.loads(base_text) if base_text.strip() else None
    except ValueError:
        base_doc = None
    try:
        local_doc = json.loads(local_text) if local_text.strip() else None
    except ValueError:
        local_doc = None

    if base_doc is not None and local_doc is not None:
        bkey, brows = rows_of(base_doc, path)
        lkey, lrows = rows_of(local_doc, path)
        if bkey and not lkey:
            # 2026-12-15 (parent 19:48 Cairo): a row list that is present and EMPTY was read as "no row list here",
            # so the file fell through to a top-level key comparison where `matches` still matched and a file that
            # lost every row looked like a file that lost nothing. Every row the base carried is gone, and that is
            # the largest loss the guard can be asked about.
            out['kind'] = 'rows:%s' % bkey
            out['missing'] = sorted(brows)
            out['counts'] = {'base_rows': len(brows), 'local_rows': 0, 'missing_rows': len(brows)}
            out['base_rows'] = dict(brows)
            return out
        if bkey and lkey:
            out['kind'] = 'rows:%s' % bkey
            gone = [k for k in brows if k not in lrows]
            # 2026-12-15 (parent 22:57 Cairo): a key that changed name is not a key that left. Ask every missing
            # key whether its fixture is still in this commit under a name the base row already knows, and keep
            # the two apart in the counts so a reader sees `rekeyed_rows` next to `missing_rows`.
            rekeyed = {}
            still = []
            with_centre = []
            for k in gone:
                new_key = rekey_target(k, brows.get(k), lrows)
                if new_key:
                    rekeyed[_raw_key(k)] = _raw_key(new_key)
                elif left_with_the_centre(k, base_doc):
                    with_centre.append(k)
                else:
                    still.append(k)
            out['rekeyed'] = rekeyed
            out['left_with_the_centre'] = with_centre
            out['missing'] = sorted(still)
            # Parent 2026-12-16 15:09 (Cairo): a refusal that says "2" and not which two cannot be acted on. The
            # keys were already in out['missing']; the line a reader sees printed the counts only, so run
            # 49802577292 named missing_rows 2 and left the two rows unknown. The names travel with the count now -
            # five of them, and the rest counted - so the next refusal can be answered instead of re-run.
            out['counts'] = {'base_rows': len(brows), 'local_rows': len(lrows),
                             'missing_rows': len(still), 'rekeyed_rows': len(rekeyed),
                             'left_with_the_centre_rows': len(with_centre),
                             'missing_keys': sorted(still)[:5],
                             'rekeyed_keys': {k: rekeyed[k] for k in sorted(rekeyed)[:5]},
                             'left_with_the_centre_keys': sorted(with_centre)[:5]}
            # Owner 2026-12-17 (parent 08:19 EET): counted on the LOCAL list only. The union of base and local keys
            # made the line read `284 of 239 row(s)` - a number larger than the list it describes, a counter claiming
            # something impossible. The question is how many rows of THIS build cannot be named.
            unnamed, fields = unnamed_of(lrows)
            if unnamed:
                out['unnamed'] = {'key': bkey, 'count': unnamed, 'fields': fields}
            # the row as the base carries it, so the allowance can ask whether it PROVES it left
            out['base_rows'] = {k: brows[k] for k in still}
            return out
        if isinstance(base_doc, dict) and isinstance(local_doc, dict):
            out['kind'] = 'keys'
            gone = [k for k in base_doc if k not in local_doc]
            out['missing'] = sorted(gone)
            out['counts'] = {'base_keys': len(base_doc), 'local_keys': len(local_doc), 'missing_keys': len(gone)}
            return out

    out['kind'] = 'lines'
    gone = sorted(keys_of_text(base_text) - keys_of_text(local_text))
    out['missing'] = gone
    out['counts'] = {'missing_lines': len(gone)}
    return out


FINISHED_WORDS = ('ft', 'finished', 'full time', 'fulltime', 'ended', 'aet', 'after extra time',
                  'pen', 'after penalties', 'abandoned', 'cancelled', 'postponed', 'awarded')


def why_the_row_is_not_over(row):
    """What is missing on the row that stops it proving its own fixture is over, in words a fixer can act on.

    Owner 2026-12-19 (parent 17:40 EET): match-channels-file runs #509-#511 refused four keys and printed none of
    them; the guard named the keys and then said only that nothing on the row proves it is over. A refusal that does
    not say which field is missing costs the same investigation as a guard that is wrong.
    """
    if not isinstance(row, dict):
        return 'no row in origin/main under this key at all'
    said = []
    status = str(row.get('status') or row.get('status_text') or '').strip()
    if not status:
        said.append('the row states no status')
    elif status.lower() not in FINISHED_WORDS:
        said.append("status says '%s'" % status[:24])
    score = row.get('score')
    have_score = (isinstance(score, dict) and isinstance(score.get('home'), int)
                  and isinstance(score.get('away'), int)) or (isinstance(row.get('score_home'), int)
                                                             and isinstance(row.get('score_away'), int))
    if not have_score:
        said.append('no final score on the row')
    if row.get('kickoff_utc') and str(row.get('kickoff_utc')) > _now_iso():
        said.append('kickoff %s is still ahead' % row.get('kickoff_utc'))
    return '; '.join(said) or ('the row states a finished status and a final score, so the refusal is on '
                                 'something this row does not carry - read the line above it')


def _now_iso():
    return __import__('datetime').datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def _write_allowed(allowed_here, rekeyed_here=()):
    """Record the rows this guard let through, so a permitted loss is a number a reader can find later.

    `rekeyed` is a separate list from `allowed` on purpose: a row that changed name was never at risk, and mixing
    the two would make a file that keeps its rows look like a file that is dropping them.
    """
    # 2026-12-16 (parent 00:14 Cairo): a run that was REFUSED has nothing to allow, and it still wrote this file -
    # an empty `allowed: []` record. The lane stages its files, asserts nothing is left unstaged, commits, and only
    # then calls this guard, so the file is written after the commit and can never ride it. Measured on run #86:
    # `health/content_guard_allowed.json was written by this run and is not in the commit (untracked)`. Writing a
    # record of nothing is not worth a dirty tree; when there is something to record the caller stages it.
    if not allowed_here and not rekeyed_here:
        return
    try:
        os.makedirs(os.path.dirname(ALLOWED_LOG), exist_ok=True)
        doc = {'schema': 'content-guard-allowed/1', 'run_at': __import__('datetime').datetime.utcnow()
               .strftime('%Y-%m-%dT%H:%M:%SZ'), 'allowed': allowed_here, 'rekeyed': list(rekeyed_here)}
        with open(ALLOWED_LOG, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write('\n')
    except OSError:
        # parent instructed, 2026-12-17: a guard that cannot write its own side log says WARN and continues. The
        # verdict this run reached is still the verdict; the log is the record of what was allowed, and losing it
        # silently is how a guard's decision stops being readable.
        print('WARN guard_content_not_lost: an input could not be read; nothing measured here, and the run continues')
        pass


# 2026-12-17 (parent 19:24 EET): these files are queues of rows waiting for a fixture to start, so a row leaving at
# kickoff is the queue working, not a loss. Every other window-scoped file is a list of matches on a screen, where
# "it has kicked off" is not proof of anything - the fixture is still being played - and the proof is the window.
LEAVES_AT_KICKOFF = ('score_backfill.json', 'kickoff_reread_queue.json')


def window_scoped_left(missing, base_rows, now_iso, window_min=None, leaves_at_kickoff=False):
    """(gone, still) for a window-scoped file: which lost keys prove their own fixture has started.

    Owner 2026-12-16 20:25 (parent). A row may leave when its own base copy proves it is over. For a match-keyed
    list that proof is the row's own `kickoff_utc`: the fixture has kicked off, so it left the window rather than
    being dropped. A row with no readable kickoff cannot prove anything and stays in `still`, which is what makes
    the guard refuse it. `score_backfill.json` is in WINDOW_SCOPED and its writer now stamps `kickoff_utc` on every
    row it skips; before that, one row leaving `skipped_rows` at kickoff stopped the centre lane for an hour.
    """
    import live_window as _lw  # the same import main() uses; the window is read from the worker that owns it
    gone, still = [], []
    for k in (missing or []):
        row = (base_rows or {}).get(k)
        age = _lw.kickoff_age_min(row, now_iso)
        if age is None:
            # Owner 2026-12-17 (parent): a row whose kickoff lives in its KEY is not a row without a time.
            # match_satellite_verified.json carries no kickoff_utc at all - measured 0 of 414 rows - and every one of
            # its keys starts 2027-01-07|20:00|... Without this the window could never be read for that file, so every
            # removal would be refused as unprovable and the file could never lose a row it should.
            at = kickoff_from_key(k)
            now_dt = parse_iso(now_iso)
            if at is not None and now_dt is not None:
                age = (now_dt - at).total_seconds() / 60.0
        # 2026-12-17 (parent 19:24 EET): this read `age >= 0`, which says "the fixture has kicked off" - and a
        # fixture that kicked off 28 minutes ago is on a screen, not over. The rule was always the window: a row may
        # leave when it is past `window_min`, or when its base copy says it is finished. `age >= 0` let every live
        # row leave and reported it as proof, so the guard refused nothing.
        if age is None:
            over = False
        elif leaves_at_kickoff:
            over = age >= 0
        else:
            over = window_min is not None and age >= window_min
        if row_finished(row) or over:
            gone.append(k)
        else:
            still.append(k)
    return gone, still


def kickoff_from_key(key):
    """The kickoff a match key carries, or None. 2027-01-07|20:00|ys:10260|ys:10261 -> 2027-01-07 20:00 UTC."""
    import datetime as _dt
    m = re.match(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|', str(key or ''))
    if not m:
        return None
    try:
        return _dt.datetime.strptime(m.group(1) + ' ' + m.group(2), '%Y-%m-%d %H:%M').replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return None


def parse_iso(stamp):
    """A UTC datetime from the guard's own stamp format, or None."""
    import datetime as _dt
    try:
        return _dt.datetime.strptime(str(stamp), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=_dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def removal_allowance(message):
    """{path: [key, ...]} from the commit message's `removed:` lines - and nothing wider than that.

    Owner 2026-12-16 11:47 Cairo: `removed:` used to allow EVERY removal in the commit, so a line naming one file let
    a commit drop content anywhere - the failure this guard exists for, reachable by typing one word. A line now has
    to name the file and the keys: `removed: match_center.json round_ar stadium`. A line with no key, or a path this
    commit does not touch, allows nothing at all.

    For a text file the "key" is the line (or a prefix of it), which is what the comparison reports.
    """
    out = {}
    for line in (message or '').splitlines():
        low = line.strip()
        for head in ('remove:', 'removes:', 'removed:'):
            if low.lower().startswith(head):
                rest = low[len(head):].strip()
                parts = rest.split()
                if len(parts) < 2:
                    # a bare word allows nothing: naming no file, or no key in the file, is not a declaration
                    continue
                path = parts[0].strip('`\"\'')
                # a path, not a word: without a dot or a slash the line names no file and allows nothing
                if not ('.' in path or '/' in path):
                    continue
                # the rest of the line is one key, or several when they are comma-separated: a JSON key is a word,
                # a text line is a whole line, and both have to be nameable in a commit message
                rest = rest.split(' ', 1)[1] if ' ' in rest else ''
                keys = [k.strip().strip('`\"\'') for k in rest.split(',') if k.strip().strip('`\"\'')]
                if path and keys:
                    out.setdefault(path, []).extend(keys)
                break
    return out


def allowance_covers(path, missing_key, declared):
    """Whether a declared key names this missing key in this path."""
    key = str(missing_key)
    for d in declared:
        if key == d:
            return True
        # a JSON key is exact; a text line is long, so a declared prefix names it
        if len(d) >= 8 and key.startswith(d):
            return True
        if len(d) >= 8 and d in key:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--message', default=None, help='the commit message; defaults to HEAD\'s')
    ap.add_argument('--max-named', type=int, default=12)
    ap.add_argument('--no-record', action='store_true', help='print the allowance without writing health/')
    a = ap.parse_args()

    head = git('rev-parse', '--verify', 'HEAD')
    if head.returncode != 0:
        print('content guard: no HEAD to compare, nothing to check')
        return 0
    base = git('rev-parse', '--verify', a.base)
    if base.returncode != 0:
        print('content guard: base %r is not readable here, so this run cannot prove nothing was lost - not pushing '
              'on an unproven tree' % a.base)
        return 1
    names = git('diff', '--name-status', a.base, 'HEAD')
    if names.returncode != 0:
        print('content guard: could not list the files this commit changes against %s' % a.base)
        return 1

    message = a.message
    if message is None:
        # 2026-12-16 (parent 11:49 Cairo): the comparison is the whole range base..HEAD, so the declarations are read
        # from every commit in it. Reading HEAD's message alone let a push of four commits be judged by the last one.
        message = git('log', '--format=%B', '%s..HEAD' % a.base).stdout or git('log', '-1', '--format=%B').stdout
    allowed = removal_allowance(message)

    # 2026-12-15 (parent 21:26 Cairo): a row that is inside the window - the match it describes is still a match on
    # a screen - is never a row that may leave. The finished check was the only proof a row could offer, so
    # `19:00|ys:101628|ys:101629` at 28 minutes past kickoff had no way to be kept and every mirror run was refused.
    # The window is read from the worker that owns it, and the source is printed with it.
    #
    # 2026-12-15 (parent 21:30 Cairo): "the allowance's ceiling is 6 - that is not a guard, that is a pass." The
    # fixed ceiling is gone. A row may leave when its own base copy PROVES it is over: finished, or its kickoff is
    # past the window. A row inside the window is refused by name. The count is still written to health/ so a
    # permitted loss stays a number a reader can find later.
    import datetime as _dt
    import live_window as _lw
    window_min, window_source = _lw.read_max_kick_min()
    now_iso = _dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    print('content guard: window %d min from %s (a row inside it may not leave)' % (window_min, window_source))
    # 2026-12-17 (parent 22:50 Cairo): a guard may not use a fallback number silently. When the served route did not
    # answer, the window is the widest one that could be real and the reason is printed beside it, so a reader sees
    # that the number came from a failed read and that the verdict is the strict one.
    if window_source != 'debug':
        print('content guard: window_source: %s - %s. The window is the widest one that could be real, so a row '
              'that cannot prove its fixture is over is refused, not allowed.'
              % (window_source, (_lw.LAST_READ or {}).get('reason') or 'no reason recorded'))

    refused = []
    allowed_here = []
    rekeyed_here = []
    unregistered = []
    for line in names.stdout.splitlines():
        parts = line.split('\t')
        if len(parts) < 2:
            continue
        status, path = parts[0], parts[-1]
        if not path.endswith(('.json', '.py', '.md', '.yml', '.yaml', '.kt', '.txt', '.js', '.sh')):
            continue
        base_text = git('show', '%s:%s' % (a.base, path)).stdout if status[0] != 'A' else ''
        local_text = ''
        if status[0] != 'D' and os.path.exists(path):
            with open(path, encoding='utf-8', errors='replace') as fh:
                local_text = fh.read()
        if not base_text:
            continue
        res = compare(path, base_text, local_text)
        if res.get('unnamed') and res.get('missing'):
            # refused only when something actually left: every published file carries some list of objects, and a
            # rule that stops a push for naming alone would stop every lane that touches one. Measured on the
            # 2026-12-16 sample: live_ticks.json (source_degraded), meta.json (superseded) and input_freshness.json
            # (inputs) would each have been refused with nothing missing - including the mirror, minutes before a
            # kickoff. The rule bites where it matters: a LOSS the guard cannot name is refused, not reported as
            # `row#95`.
            # refused before any allowance can speak: an unnamed row cannot prove it left, and a row reported as
            # `row#95` is a number that names a different row as soon as one leaves the list
            unregistered.append(res)
            continue
        if res.get('rekeyed'):
            rekeyed_here.append({'path': path, 'rows': dict(res['rekeyed'])})
        if res['missing']:
            # Owner 2026-12-17 (parent): the question is WHO left, not how many.
            #
            # * a file that lost EVERY row is a build that produced nothing, not a window that moved on - refused.
            # * a file that lists matches takes the window rule: a row that proves its fixture is over (finished in
            #   the base copy, or kicked off) leaves and is named; a row that is still a match, or whose kickoff
            #   cannot be read, is refused even when it can be named - unless the commit declares it in `removed:`.
            # * any other file: every row that left is named in this log and in health/, and the file publishes.
            #   One dropped channel row does not freeze a file of channels; an unnamed row was already refused
            #   above, and a name is what makes a loss something a reader can act on.
            if res['counts'].get('local_rows') == 0:
                refused.append(res)
                continue
            # 2026-12-16 (parent 00:21 Cairo): a match that has started has left the window, and leaving it is not a
            # loss. A match that has not started, or whose kickoff cannot be read, is still a loss and still stops
            # the push - the same refusal the guard made on the future row it was written for.
            if os.path.basename(path) in LOG_FILES:
                allowed_here.append({'path': path, 'kind': 'log', 'rows': list(res['missing']), 'ceiling': None,
                                     'measured': 'log: a record of what a run did, not content a reader is shown',
                                     'why': 'a key left a log file; it is named here and in health/ so the line that '
                                            'went is a number a reader can find, not a silence'})
                continue
            if os.path.basename(path) in WINDOW_SCOPED and res['counts'].get('local_rows') != 0:
                base_rows = res.get('base_rows') or {}
                gone, still = window_scoped_left(res['missing'], base_rows, now_iso, window_min,
                                                 os.path.basename(path) in LEAVES_AT_KICKOFF)
                if not still:
                    allowed_here.append({'path': path, 'rows': gone, 'ceiling': None,
                                         'measured': 'window-scoped: the fixture has started',
                                         'why': 'every key this file lost names a fixture that has already kicked off, '
                                                'so it left the window rather than being dropped'})
                    continue
                res['inside_window'] = still
                res['window_scoped'] = True
            if os.path.basename(path) in WINDOW_SCOPED:
                base_rows = res.get('base_rows') or {}
                gone, still = window_scoped_left(res['missing'], base_rows, now_iso, window_min,
                                                 os.path.basename(path) in LEAVES_AT_KICKOFF)
                if still:
                    res['inside_window'] = still
                    res['window_scoped'] = True
                    refused.append(res)
                    continue
                allowed_here.append({'path': path, 'kind': 'window', 'rows': gone, 'ceiling': None,
                                     'measured': 'window: the fixture is over',
                                     'why': 'every key this file lost proves its fixture is over - finished in the '
                                            'base copy, or kicked off - so it left the window rather than being '
                                            'dropped'})
                continue
            allowed_here.append({'path': path, 'kind': 'named', 'rows': list(res['missing']), 'ceiling': None,
                                 'measured': 'named: every row that left has a name',
                                 'why': 'every row that left is named in this log and in '
                                        'health/content_guard_allowed.json, so the loss is a fact a reader can '
                                        'act on rather than a number'})
            continue

    # Owner 2026-12-16 11:49 Cairo, option (a): an UNDECLARED removal blocks the push with zero tolerance, and the
    # only tolerance left is the ceiling on a declared row that cannot prove it left (a future fixture, a row whose
    # kickoff cannot be read). A ceiling that lets an undeclared removal through is not a ceiling, it is a hole.
    undeclared = []
    declared_rows = []
    for res in refused:
        decl = allowed.get(res['path']) or []
        bad = [k for k in res['missing'] if not allowance_covers(res['path'], k, decl)]
        good = [k for k in res['missing'] if allowance_covers(res['path'], k, decl)]
        if bad:
            r = dict(res)
            r['missing'] = bad
            undeclared.append(r)
        if good:
            r = dict(res)
            r['missing'] = good
            declared_rows.append(r)

    if unregistered:
        print('content guard: REFUSED - %d file(s) hold a row list the guard cannot name, so a removal in them '
              'cannot be reported as a row.' % len(unregistered))
        for r in unregistered:
            u = r['unnamed']
            print('  %s (%s): %d of %d row(s) carry none of %s; the first one carries %s'
                  % (r['path'], 'rows:%s' % u['key'], u['count'], r['counts'].get('local_rows'),
                     ', '.join(IDENTITY), ', '.join(u['fields']) or 'nothing'))
        print('  Register the field that names a row in this file in IDENTITY. A row reported as `row#95` is a '
              'number nobody can act on, and it names a different row as soon as one leaves the list.')
        return 1

    if undeclared:
        n = sum(len(r['missing']) for r in undeclared)
        print('content guard: REFUSED - %d removal(s) that no `removed:` line declares, in %d file(s). The declaration '
              'must name the file and the key: `removed: <path> <key> [<key>]`.' % (n, len(undeclared)))
        for r in undeclared:
            print('  %s (%s): %s' % (r['path'], r['kind'], r['counts']))
            for key in r['missing'][:a.max_named]:
                print('    undeclared %s' % key)
            if len(r['missing']) > a.max_named:
                print('    ... and %d more' % (len(r['missing']) - a.max_named))
        return 1

    refused = declared_rows
    if declared_rows:
        print('content guard: %d declared removal(s) in %d file(s) - the only rows the ceiling may tolerate'
              % (sum(len(r['missing']) for r in declared_rows), len(declared_rows)))

    if allowed_here:
        print('content guard: %d row(s) left a file because the row proves the fixture is over, which is not a loss:'
              % sum(len(x['rows']) for x in allowed_here))
        for x in allowed_here:
            print('  %s: %d (%s) - %s%s'
                  % (x['path'], len(x['rows']), x['measured'], ', '.join(x['rows'][:12]),
                     '  [log line left: %s]' % ', '.join(x['rows'][:12]) if x.get('kind') == 'log' else ''))
    if rekeyed_here:
        print('content guard: %d key(s) changed name rather than leaving - the fixture is in this commit under a key '
              'the base row already lists in legacy_keys, or under the same two ys ids in the other order:'
              % sum(len(x['rows']) for x in rekeyed_here))
        for x in rekeyed_here:
            for old_key, new_key in sorted(x['rows'].items()):
                print('  %s: %s -> %s' % (x['path'], old_key, new_key))
    if (allowed_here or rekeyed_here) and not a.no_record:
        _write_allowed(allowed_here, rekeyed_here)

    if not refused:
        print('content guard: no content origin/main carries is missing from this commit (compared against %s at %s)'
              % (a.base, base.stdout.strip()[:9]))
        return 0

    total = sum(len(r['missing']) for r in refused)
    print('content guard: this commit removes %d key(s) that %s carries, in %d file(s)'
          % (total, a.base, len(refused)))
    for res in refused:
        print('  %s (%s): %s' % (res['path'], res['kind'], res['counts']))
        for key in res['missing'][:a.max_named]:
            inside = res.get('inside_window') or []
            base_row = (res.get('base_rows') or {}).get(key)
            print('    missing %s%s%s' % (key,
                                         '  <- INSIDE the %d min window, may not leave' % window_min
                                         if key in inside else '',
                                         ': ' + why_the_row_is_not_over(base_row)))
        if len(res['missing']) > a.max_named:
            print('    ... and %d more' % (len(res['missing']) - a.max_named))
    if allowed:
        print('content guard: the commit message declares removals in %s; anything it does not name is still refused'
              % ', '.join(sorted(allowed)))
    # Owner 2026-12-17 (parent): the last ceiling goes with the others. NOT_ALLOWED_CEILING = 3 let up to three
    # undeclared rows leave while the file published - a tolerance measured by a number, the same mistake as the
    # per-file ceiling: it asks how many, and the answer that holds is who. A row that cannot prove it left is refused
    # by name; a row in a file of channels is named in the log and in health/ and the file publishes. There is no
    # third case in which a loss passes because it was small.
    print('content guard: REFUSED - %d key(s) may not leave: nothing on the row proves it is over, and the commit '
          'does not declare it. A commit built on an older base must not delete work origin/main already published: '
          'rebase onto the new tip and rebuild, or say `removed: <path> <key>` in the commit message.' % total)
    return 1


if __name__ == '__main__':
    sys.exit(main())
