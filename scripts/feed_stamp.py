"""The one place that decides a feed's version marker.

Owner 2026-12-07: a six-announcement change went out with match_channels.json's updated_at still ten minutes old,
because only refresh_channels.py stamped the marker and the apply scripts (merge_channel_fill.py, channel_merge.py,
fill_channels_from_centre.py) never touched it at all. A lane that caches that file then built on a cache it believed
was fresh. A stamp that can lie is worse than a missing id, so every writer goes through save_feed():

  * content changed  -> the marker moves to now
  * write was a no-op -> the marker the file already carries is kept

and the feed gate refuses a commit where the content moved and the marker did not.
"""
import arabic_digits
import datetime as dt
import hashlib
import io
import merge_log_identity
import json
import os
import re
import subprocess

# The marker pair this writer moves, and the groups a body comparison strips. All four come from the one
# definition of a write stamp: the served header and the writing revision describe the write, not the rows, so a
# re-stamp of them is not a content change and must not move updated_at.
from stamp_fields import (WRITE_STAMPS, MIRROR_FIELDS, SERVE_FIELDS, WRITER_FIELDS, ATTEMPT_FIELDS,
                          READ_CLOCK_FIELD, READ_CLOCK_FIELDS, CONTENT_STAMP_FIELD, GENERATED_FIELD,
                          ROW_READ_FIELDS)

# `generated_utc` is a stamp, not content: it must not count as a change, or every write would move the stamps and
# the file would never settle. It rides with the write stamps and is written on the same branch as them.
STAMP_FIELDS = WRITE_STAMPS + (GENERATED_FIELD,)


def now_z():
    """The clock, in the one place a writer may read it. A caller that formats its own timestamp is a second rule."""
    return dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp_generated(doc):
    """Write the age marker the app measures a feed by, from the one clock.

    Owner 2026-12-13 (parent): ten files the app reads carried no `generated_utc`, so the screen could not say how
    old they were - and `build_match_h2h.py` had already grown its own copy of this line, because its writer does not
    go through save_feed. A rule copied by hand is a rule that will be forgotten in the eleventh file, so the line
    lives here and every writer calls it instead of writing its own.
    """
    if isinstance(doc, dict):
        doc[GENERATED_FIELD] = now_z()
    return doc


def newest_read(rows, fields=None):
    """أحدث قراءة في صفوف الملف.

    Owner 2026-12-16 (parent): `channel_ys_layer.json` كان بيقول `updated 23:04:31` وأحدث قراية في صفوفه
    12:39:01 — ختم الكتابة واقف مكان ختم القراية. القاعدة: **`last_read_at` = أقصى ختم قراية في الصفوف**،
    و`updated` يفضل ختم كتابة زي ما `stamp_fields.py` معرّفه — اسم واحد لمعنى واحد.
    """
    names = fields or ROW_READ_FIELDS
    best = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        for name in names:
            value = row.get(name)
            if isinstance(value, str) and value:
                if best is None or value > best:
                    best = value
                break
    return best


def stamp_from_rows(doc, rows_key='matches', at=None, fallback=None):
    """`updated` = الساعة (ختم كتابة) · `last_read_at` = أقصى قراءة في الصفوف، أو [fallback].

    [fallback] هو ملف الإدخال لما الملف ده مش بيقرا صفحات بنفسه: ختمه هو ختم اللي بيقرا منه، مش ساعته.
    """
    if not isinstance(doc, dict):
        return doc
    doc[WRITE_STAMPS[0]] = at or now_z()
    doc[READ_CLOCK_FIELD] = newest_read(doc.get(rows_key)) or fallback
    # 2026-12-16 (parent): the two clocks move apart on purpose, and a reader who finds them apart must not read that
    # as a stalled file. The note travels with the file so the next reader does not have to find this module.
    doc['last_read_at_note'] = (
        'last_read_at is when the newest page behind these rows was READ; updated is when this file was WRITTEN. '
        'They move apart by design: a rewrite that read nothing new moves updated and leaves last_read_at where the '
        'last read left it. A file is stale when last_read_at is old, not when updated is new.')
    return doc


def stamp_read_clock(doc, read_at, reads=None, failures=None, previous=None):
    """Write when the source behind this file was last read, and what this run's reads returned.

    Owner 2026-12-13 (parent): `team_crests.json` fetches ysscores team pages over the network and published with
    only `generated_utc`, which is when the file was WRITTEN. The read-at guard accepts that spelling, so the file
    passed a check it should have failed: a build stamp standing in for a read stamp says the source was read when
    only the file was saved.

    `read_at` is the last successful source read in this run. A run that read nothing keeps the clock of the read
    that produced the data it still carries (`previous`) - never the build clock, because that would move the read
    stamp forward without a read. `failures` are the reads that were attempted and answered nothing, each with its
    reason, so a file that keeps an old value says which read failed instead of looking quiet.
    """
    if not isinstance(doc, dict):
        return doc
    doc[READ_CLOCK_FIELD] = read_at or previous or None
    if reads is not None:
        doc['reads_this_run'] = dict(reads)
    if failures is not None:
        doc['read_failures'] = list(failures)
    return doc


def _without_read_clock(doc):
    """The document without its read clock. `save_feed` compares this, so a read that found nothing new does not move
    the marker; `body()` keeps the clock, so a commit that moves only it is still a commit worth making."""
    if not isinstance(doc, dict):
        return doc
    return {k: v for k, v in doc.items() if k not in READ_CLOCK_FIELDS}


def body(doc):
    """The document without its version markers: what the marker is supposed to describe."""
    if not isinstance(doc, dict):
        return doc
    return {k: v for k, v in doc.items()
            if k not in STAMP_FIELDS + MIRROR_FIELDS + SERVE_FIELDS + WRITER_FIELDS + ATTEMPT_FIELDS}


def _git(directory, *args):
    try:
        raw = subprocess.check_output(["git", "-C", directory] + list(args),
                                      stderr=subprocess.DEVNULL, timeout=10)
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired):
        return None
    return raw.decode("utf-8", "replace").strip()


def code_sha_and_state(directory=None):
    """The commit whose code is writing this file, and what that commit is worth to a reader.

    Owner 2026-12-18 (parent 05:07 Cairo): four cases, and they are four different facts. The 04:07 change folded the
    first two together and named no commit in either, which turned every lane that writes into a temporary test
    repository red (6 failures in tests.test_feed_stamp, and every lane that runs Unit tests with it):
      - no git at all: there is no commit, so the field is absent. `(None, None)`.
      - a git repository with no remote: HEAD is the commit that wrote the file and it is real, it is just not
        published anywhere. `(HEAD, 'unpublished_local')`.
      - a git repository with a remote and HEAD on one of its branches: `(HEAD, 'on_a_remote_branch')`.
      - a git repository with a remote but HEAD on none of them: the lane commits on the runner to rebuild and that
        commit dies with the runner, so a reader could never look it up. `(None, 'unpublished_local')` - the case the
        04:07 change was written for, kept.
    """
    directory = directory or os.path.dirname(os.path.abspath(__file__))
    sha = _git(directory, "rev-parse", "HEAD")
    if not sha or len(sha) != 40:
        return None, None
    refs = (_git(directory, "for-each-ref", "--format=%(refname)", "refs/remotes") or "").split()
    if not refs:
        return sha, 'unpublished_local'
    for ref in refs:
        if _git(directory, "merge-base", "--is-ancestor", sha, ref) is not None or \
                _rev_ok(directory, sha, ref):
            return sha, 'on_a_remote_branch'
    # Owner 2026-12-18 (parent 12:14 Cairo): «built_from_sha = الـsha اللي اللينة بدأت منه ... ده التعريف الصح للحقل:
    # الملف ده اتبنى على الكود الفلاني.» A lane that resets to origin/main, builds, then commits on the runner leaves
    # HEAD on no remote - and it used to answer `(None, 'unpublished_local')` for every such file, which measured as
    # match_center.json being the one published file with no commit to its name. The commit the build started from is
    # the remote tip it reset to, and that one always exists for a reader. It is reported as the base, not as HEAD, so
    # nobody mistakes it for the runner's own commit.
    for ref in ('refs/remotes/origin/main', 'refs/remotes/origin/HEAD'):
        base = _git(directory, "rev-parse", ref)
        if base and len(base) == 40:
            return base, 'on_a_remote_branch'
    return None, 'unpublished_local'


def code_sha(directory=None):
    """The commit whose code is writing this file, or None when that commit is not in the repository.

    Owner 2026-12-09 (parent): a lane builds on the tip it checked out and then pushes onto a newer one, so a served
    file could name a run whose head was not the code that wrote it - the news verdict changed on 2026-12-09 with no
    code change visible in the main it was read from. Read from the tree the writer is running in, never guessed.

    Owner 2026-12-18 (parent 04:07 Cairo): and it has to be a commit that EXISTS. The published match_center.json at
    02:04Z named `4c6baf23c940799baa289f29aae63d987fde4851`, which is on no branch in origin - the lane commits on
    the runner to rebuild, and that commit dies with the runner. A sha nobody can resolve is worse than none: a reader
    that compares against it compares against nothing. HEAD is returned only when it is already in a remote branch,
    which is the only case where it names something a reader can look up.
    """
    directory = directory or os.path.dirname(os.path.abspath(__file__))
    sha = _git(directory, "rev-parse", "HEAD")
    if not sha or len(sha) != 40:
        return None
    # `merge-base --is-ancestor HEAD origin/main` answers 0 when HEAD is on main; any other remote ref will do too.
    refs = (_git(directory, "for-each-ref", "--format=%(refname)", "refs/remotes") or "").split()
    for ref in refs:
        if _git(directory, "merge-base", "--is-ancestor", sha, ref) is not None or \
                _rev_ok(directory, sha, ref):
            return sha
    return None


def _rev_ok(directory, sha, ref):
    """Whether `sha` is an ancestor of `ref`; `merge-base --is-ancestor` says so by exiting 0, not by printing."""
    try:
        done = subprocess.run(["git", "-C", directory, "merge-base", "--is-ancestor", sha, ref],
                              capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def stamp_gate(before, after, content=None):
    """Refuse a write whose body moved while its content stamp stood.

    Owner 2026-12-13: the served channels_frequencies.json carried `updated` at 21:42:08Z and `updated_at` at
    20:30:00Z in the same document, so a reader asking "is this file current" got a different answer depending on
    which name it happened to read. A writer that stamps by hand can produce that shape; this is the check that
    stops it. Returns True when the write is allowed, raises when the body moved and `content_updated_at` did not.
    """
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True
    # the read clock is not content: a cycle that read and found nothing new moves it and nothing else, and that
    # write must not look like a body change to this gate
    narrow = content or (lambda d: d)
    if narrow(_without_read_clock(body(before))) == narrow(_without_read_clock(body(after))):
        return True
    b, a = before.get(CONTENT_STAMP_FIELD), after.get(CONTENT_STAMP_FIELD)
    if a == b:
        raise AssertionError(
            'content changed but %s did not move (still %s): a stamp that stands still while the rows move is a '
            'stamp that lies' % (CONTENT_STAMP_FIELD, a))
    # 2026-12-13 (parent): the same rule for the mirror. A file that names this instant `generated_at` and leaves
    # that name behind while its rows move answers "is this old?" with a date days behind its own bytes - which is
    # exactly what channels_frequencies.json did (generated_at 2026-12-11 beside updated_at 2026-12-13). Only a
    # document that carries the name on both sides is checked: a file that never had it is not missing it.
    for mirror in MIRROR_FIELDS:
        if mirror in before and mirror in after and after.get(mirror) == before.get(mirror):
            raise AssertionError(
                'content changed but %s did not move (still %s): a mirror that stands still while the rows move '
                'reads as an old file' % (mirror, after.get(mirror)))
    return True


def _load(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return None


def reapply_team_names(doc):
    """Write the decided team names onto a channels document. Returns values changed, or None for any other file.

    2026-12-10: match_channels.json has nineteen writers, and the decided-name pass lived inside one of them
    (refresh_channels.reapply_names). Measured on the served file that day: nine values carried a spelling the table
    in data/team_names.json had already decided against, and running team_names.apply on those same served rows
    fixed all nine. The code was right; the writer was one of nineteen. The pass lives here so the names are written
    by whoever saves the file, and a lane added tomorrow inherits it without knowing this exists.

    Only a channels document is touched: `matches` rows that carry `home_name_ar` / `away_name_ar`. The centre's
    rows carry `home_ar` with a `home_team_id` field and are not this shape, and a document without `matches` is not
    this file at all.
    """
    if not isinstance(doc, dict):
        return None
    rows = doc.get('matches')
    if not isinstance(rows, list):
        return None
    if not any(isinstance(r, dict) and ('home_name_ar' in r or 'away_name_ar' in r) for r in rows):
        return None
    import team_names  # local: it reads data/team_names.json and this module is imported by everything
    return team_names.apply(rows, centre=False)


def reapply_team_names_on_tables(doc):
    """Write the decided team name onto every standings row, and stamp the row with the age of its table.

    Returns (names changed, rows stamped, rows touched), or None when this document is not the standings file.
    `touched` is what decides whether the caller writes: it counts the rows whose name or build time this pass
    actually changed, so a run that changes nothing writes nothing, and the run that first adds the stamp does.

    2026-12-10: match_table.json printed 19 rows with a name `data/team_names.json` had already decided against.
    The builder does apply the decision - its own inline copy of it, on the rows it rebuilds - so the rows that
    were wrong were the rows of tables it never rebuilds: nine of the twenty-eight tables carry no `fetched_at` at
    all and date from 2026-12-05, and three more were last built before the decision changed. Fixing only the name
    would have made a five-day-old row look current, so the row now carries `table_built_at` from its own table's
    `fetched_at`: a corrected name on a dead table still says the table is dead.

    Three more tables (61, 937276, 941071) were last built 2026-12-09T22:33, before the decision changed at
    2026-12-10T01:17. They are not a defect of their own: their rows settle on the first rebuild after that, and
    until then they carry the name they were built with, stamped with the time they were built.

    Only the standings document is touched: a `tables` list whose rows carry `ys_team_id`. Nothing else in the repo
    has that shape (checked across the repo root's JSON on 2026-12-10).
    """
    if not isinstance(doc, dict):
        return None
    tables = doc.get('tables')
    if not isinstance(tables, list):
        return None
    if not any(isinstance(t, dict) and any(isinstance(r, dict) and 'ys_team_id' in r for r in (t.get('rows') or []))
               for t in tables):
        return None
    import team_names  # local: it reads data/team_names.json and this module is imported by everything
    decided = team_names.load()
    # A row whose table was never joined to our id still names its club by the source's own competitor id, and the
    # crosswalk is the bridge the decision travels on. Without this fallback the row keeps whatever spelling the
    # table's page printed - measured 2026-12-11: `بودو جليمت` on two rows whose `ys_team_id` is null and whose
    # `source_competitor_id` is 1978, a competitor the crosswalk already maps to ys:8402, where the table says
    # `بودو/جليمت`.
    by_competitor = team_names.by_competitor()
    changed = stamped = 0
    touched = set()   # rows, not changes: one row that gets both a name and a stamp is one row touched
    for t in tables:
        if not isinstance(t, dict):
            continue
        built = t.get('fetched_at') or None
        for r in t.get('rows') or []:
            if not isinstance(r, dict):
                continue
            if 'table_built_at' not in r or r.get('table_built_at') != built:
                touched.add(id(r))
            r['table_built_at'] = built
            stamped += 1
            tid = str(r.get('ys_team_id') or '')
            row = decided.get(tid) if tid else None
            cur = r.get('name_ar')
            if not row:
                want = by_competitor.get(str(r.get('source_competitor_id') or ''))
                if want and cur and cur != want and team_names.ar.key(cur) == team_names.ar.key(want):
                    r['name_ar_from_source'] = cur
                    r['name_ar'] = want
                    changed += 1
                    touched.add(id(r))
                continue
            if not cur or cur == row.get('name'):
                continue
            r['name_ar_from_source'] = cur
            r['name_ar'] = row['name']
            changed += 1
            touched.add(id(r))
    return changed, stamped, len(touched)


# A generated file whose rows a scope rule can drop keeps a record of what the write dropped, beside it, in the
# same commit. Owner 2026-12-10 (parent): "one writer" was a comment in the code and the file had thirteen writers,
# because a rule that lives in a comment is not a rule. The declaration is required where the write happens: a call
# that writes one of these files says what it did to the scope, so no write is silent, and a lane that adds a
# fourteenth writer cannot skip it by not knowing about it.
SCOPE_PAIRS = {'match_channels.json': os.path.join('data', 'scope_dropped_channels.json')}


def scope_for(path, by, merged=False, dropped=None):
    """The declaration for a write to `path`: None when the file carries no scope record.

    A helper that writes several feeds says the right thing for each without a branch of its own - and the file that
    carries a record cannot be written through that helper without one.
    """
    if os.path.basename(str(path)) not in SCOPE_PAIRS:
        return None
    scope = {'merged': bool(merged), 'by': by}
    if dropped is not None:
        scope['dropped'] = list(dropped)
    return scope


def _declare_scope(root, rel, scope, stamp):
    """Record who wrote the paired file and what it said about the scope. The rows stay with the writer that owns them.

    `merged: True` means the caller ran the scope filter and wrote its own rows into the record; this only says who
    and when. `merged: False` means the caller did not touch the scope, and the record still moves - the commit that
    moves the file has to carry its record, or the guard cannot tell a quiet write from a silent one.
    """
    path = os.path.join(root, rel)
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    doc.setdefault('schema', 1)
    doc.setdefault('note', '')
    doc.setdefault('rows', [])
    dropped = list(scope.get('dropped') or [])
    if scope.get('merged') and dropped:
        # the caller ran the filter and these are the rows it removed; a cycle that removed nothing leaves the
        # record standing rather than writing an empty one over the last set of rows
        doc['rows'] = dropped
        doc['generated_at'] = stamp
    doc['last_write'] = {'at': stamp, 'by': str(scope.get('by') or 'unstated'),
                         'merged': bool(scope.get('merged')),
                         'dropped_by_this_write': len(dropped)}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')


# 2026-12-13 (parent 01:05): match_center.json is written with indent=1, and on the 8,204,434 byte file that indent
# is 1,428,000 bytes of whitespace - 1.36 MB that carries no information and that the worker pays for on every read.
# The centre is the one feed big enough for that to matter, so it is written compact; every other feed keeps the
# indent, because a human reads its diffs.
COMPACT_FEEDS = frozenset({'match_center.json'})


def save_feed(path, doc, now=None, content=None, fields=None, read_at=None, scope=None, note_move=None):
    """Write doc to path, moving the version marker if and only if the content changed.

    `content` narrows what counts as content: a callable applied to the body of both documents before they are
    compared. Owner 2026-12-09 (parent 05:26Z): the mirror re-stamps a row's read_at_utc every cycle, so the rows
    it re-read carry a new read time without a new value - that is not the content changing, and the marker must
    not move for it.

    `fields` names the stamp fields this write moves; it defaults to STAMP_FIELDS. a
    file that carries a mirror of the marker (`generated_at`) used to be stamped in two calls, one for the marker
    and one for the mirror, so the file ended up naming two different instants for one write and a reader could
    not tell which one described the bytes. One call, one clock read, every name the file has for the instant.

    `read_at` is the read clock: the instant this write read its sources, whether or not they said anything new. A
    lane that reads a source passes it and the file then carries both instants - `last_read_at` for "we looked" and
    the marker for "the rows moved". Without it a cycle that found nothing and a lane that died publish the same
    bytes, and a reader cannot tell them apart. It is written on every call and is not part of the body, so it
    never moves the marker.

    `scope` is required for a file listed in SCOPE_PAIRS and refused without it: `{"merged": True, "by": ...}` when
    the caller ran the scope filter, `{"merged": False, "by": ...}` when it did not touch it. Either way the record
    beside the file moves, so the commit that moves the file always carries its record.

    `note_move` is for a lane whose write to the served file is thrown away: it puts match_channels.json back, so an
    entry in the log beside it would describe a file that was never published. Parent 2026-12-12: the log records a
    write, not a read, so such a lane exports MADRID_SERVED_FILE_IS_DISCARDED=1 once and every writer inside it is
    covered - a per-call argument is a thing the seventh writer forgets. A caller that passes note_move explicitly
    still wins.

    Returns (changed, stamp)."""
    # Owner 2026-12-19 (parent 19:29 EET): "أرقام لاتينية في كل حاجة، والعربية-الهندية في محتوى القرآن بس." The
    # conversion happens here, at the one writer every builder goes through, so a builder that forgets costs nothing
    # and a file added tomorrow is covered the moment it is written. The Quran files are named in QURAN_FILES and are
    # never touched. Measured on the served set that day: 3448 Arabic-Indic digits in 7 files, 3435 of them inside
    # names the source prints ("يوتلسات ٨ غرب ب") - the source is not the one reading the screen.
    if not arabic_digits.is_quran_file(path):
        doc = arabic_digits.to_latin(doc)
    # Owner 2026-12-19 (parent 21:00 EET): "built_from_sha في كل ملف منشور ... الملف اللي مالوش كاتب مش منشور، ده
    # مجهول." Measured that evening: 7 of 54 served files said which commit built them and 47 said nothing, so the
    # only answer to "is the served file the new code?" was a guess. Written here, at the one writer, unless the
    # caller states it itself. It is safe for the hashed payload: generated_utc moves every build, this moves only
    # when the code does.
    if isinstance(doc, dict) and not doc.get('built_from_sha'):
        try:
            _sha, _state = code_sha_and_state(os.path.dirname(str(path)) or '.')
            if _sha:
                doc['built_from_sha'] = _sha
                doc['built_from_sha_state'] = _state
        except Exception:  # noqa: BLE001 - a tree without git says nothing rather than failing the write
            pass
    if note_move is None:
        note_move = not os.environ.get('MADRID_SERVED_FILE_IS_DISCARDED')
    pair = SCOPE_PAIRS.get(os.path.basename(str(path)))
    if pair and scope is None:
        raise ValueError(
            'save_feed(%s): this file carries a scope record (%s) and a write must declare its scope. Pass '
            'scope={"merged": True, "by": "<writer>"} when the caller ran the scope filter, or '
            'scope={"merged": False, "by": "<writer>"} when it did not touch it.'
            % (os.path.basename(str(path)), pair))
    now = now or dt.datetime.utcnow()
    if read_at is not None:
        doc[READ_CLOCK_FIELD] = (read_at if isinstance(read_at, str)
                                 else (read_at or now).strftime("%Y-%m-%dT%H:%M:%SZ"))
    # Owner 2026-12-17 (parent 06:43 EET): the stamp moves forward or the bytes do not change. Measured: a run I
    # killed at 112s wrote last_read_at 2026-12-16T05:41:57Z over the 2026-12-17T04:36:48Z a completed run had just
    # written - one cut run moved freshness BACKWARDS, and every reader after it (the guard included) then reports
    # "stale" and is right about the file it was handed. A refusal prints one line and raises, so the run is red and
    # the file keeps the newer stamp.
    _new_read = doc.get(READ_CLOCK_FIELD)
    try:
        with io.open(path, encoding='utf8') as _f:
            _disk_read = json.load(_f).get(READ_CLOCK_FIELD)
    except (OSError, ValueError):
        _disk_read = None
    # Owner 2026-12-17 (parent 06:52 EET, decision on record): refuse only when the new stamp is older than the
    # one on disk by TWO FULL SECONDS or more; anything less is the same read written at two moments and passes.
    # This guard exists for the measured defect - a run cut at 112s wrote last_read_at 2026-12-16T05:41:57Z over
    # the 2026-12-17T04:36:48Z a completed run had just written, hours backwards. A one- or two-second gap is not
    # that, and a lane that reads and writes inside the same moment has to be able to publish.
    def _to_the_second(value):
        text = str(value or '').strip().split('#', 1)[0]
        m = re.match(r'^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)', text)
        if not m:
            return None
        try:
            return dt.datetime.strptime(m.group(1), '%Y-%m-%dT%H:%M:%S')
        except ValueError:
            return None
    _new_t, _disk_t = _to_the_second(_new_read), _to_the_second(_disk_read)
    if (_new_t is not None and _disk_t is not None
            and (_disk_t - _new_t) >= dt.timedelta(seconds=2)):
        _refusal = ('refused: new last_read_at %s is older than on-disk %s'
                    % (_new_read, _disk_read))
        print(_refusal)
        raise ValueError(_refusal)
    stamp_fields = tuple(fields or STAMP_FIELDS)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    sha, sha_state = code_sha_and_state(os.path.dirname(os.path.abspath(path)))
    if sha_state is not None:
        # Owner 2026-12-18 (parent 05:07): the state and the sha are one fact, so they are written together - and
        # when there is no git at all there is no sha to describe, so the field is absent rather than null.
        doc["built_from_sha"] = sha
        doc["built_from_sha_state"] = sha_state
    named = reapply_team_names(doc)
    if named is not None:
        # printed on every channels write, zero included: the first time a lane writes over a decided name has to
        # show up as a line in that lane's log, not as a number found two days later by a measurement.
        print('  names from the table at save: %d value(s) changed' % named)
    before = _load(path)
    narrow = content or (lambda d: d)
    changed = before is None or (narrow(_without_read_clock(body(before)))
                                 != narrow(_without_read_clock(body(doc))))
    if changed:
        # owner 2026-12-07: the marker is one-second resolution, so a body written twice inside the same second
        # would carry the same stamp as the body it replaced. In that collision only, the marker names the body
        # it describes. Ordinary markers stay plain ISO instants.
        if isinstance(before, dict) and any(before.get(f) == stamp for f in stamp_fields):
            stamp = '%s#%s' % (stamp, hashlib.sha256(
                json.dumps(body(doc), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8])
        # the stamps go in last and in one order, whatever order the caller's document carried them in: a stamp that
        # lands wherever the input happened to put it makes two identical documents two different files.
        for f in tuple(stamp_fields) + (CONTENT_STAMP_FIELD, GENERATED_FIELD):
            doc.pop(f, None)
        for f in stamp_fields:
            doc[f] = stamp
        # 2026-12-13 (parent): a file that names this instant `generated_at` had that name frozen. save_feed's
        # default moves the marker and not the mirror, and 56 of the 57 call sites pass no `fields`, so
        # channels_frequencies.json carried generated_at 2026-12-11 beside updated_at today - every reader asking
        # "is this file old" got the wrong answer, and the freshness guard measured a stamp that could not move.
        # The mirror moves with the marker on the write that moved the body, and only on a file that already has the
        # name: adding a field to fifty-six writers' documents is a schema change, not this fix.
        if isinstance(before, dict) and MIRROR_FIELDS[0] in before:
            doc[MIRROR_FIELDS[0]] = stamp.split('#', 1)[0]
        # 2026-12-13 (owner 03:38): a body change moves `content_updated_at` with the other stamps, in the same
        # branch. It was only ever added by the no-op branch below, so a fresh file was written without it and the
        # next quiet run added it - the same body, two different files, and `test_a_second_run_changes_nothing`
        # caught it on match_channels.json. A name that says when the content last moved has to be on the write
        # that moved it.
        if CONTENT_STAMP_FIELD not in stamp_fields:
            doc[CONTENT_STAMP_FIELD] = stamp
        # the app measures a file's age by `generated_utc`, so it is written on the same write that moved the body -
        # and it is the plain instant, never the `#hash` collision marker, because the app parses it as a time.
        doc[GENERATED_FIELD] = stamp.split('#', 1)[0]
    elif isinstance(before, dict):
        # nothing changed, so the marker stays exactly where the last real change put it (or stays absent),
        # and the caller is told the marker that is now in the file rather than the clock it asked for
        kept = None
        vals = {}
        for f in stamp_fields:
            if f in before:
                vals[f] = before[f]
                kept = kept or before[f]
        if kept:
            stamp = kept
        # the stamps are written in one order here too, or a quiet run would emit the same fields in a different
        # order from the run that moved them and the file would differ from itself (2026-12-13, generated_utc)
        for f in tuple(stamp_fields) + (CONTENT_STAMP_FIELD, GENERATED_FIELD):
            doc.pop(f, None)
        for f in stamp_fields:
            if f in vals:
                doc[f] = vals[f]
        # 2026-12-13 (owner 03:00): `content_updated_at` names the instant of the last content change. A file written
        # before that name existed carries the same instant under `updated`/`updated_at`, so a no-op write can state
        # it without inventing a change: the field is filled from the stamp the file already holds, and the body is
        # untouched because a stamp field is stripped before the comparison.
        if kept and not doc.get(CONTENT_STAMP_FIELD):
            doc[CONTENT_STAMP_FIELD] = kept
        if not doc.get(GENERATED_FIELD) and isinstance(before.get(GENERATED_FIELD), str):
            doc[GENERATED_FIELD] = before[GENERATED_FIELD]
    else:
        for f in stamp_fields:
            doc.pop(f, None)
    # the gate runs on the document as it will be written, with the same narrowing the change test used: a caller
    # that declared which fields are content cannot be failed by a field it excluded on purpose
    stamp_gate(before, doc, content=content)
    # 2026-12-13: the stamps go last, in one order, whatever order the caller's document carried them in. Two runs
    # that produce the same document must produce the same bytes, and a stamp that lands wherever the input happened
    # to put it breaks that: `generated_utc` arrived in a different position from the run that moved it, and the
    # quiet-run test caught the file differing from itself.
    _stamp_set = set(tuple(stamp_fields) + (CONTENT_STAMP_FIELD, GENERATED_FIELD))
    _stamp_order = tuple(stamp_fields) + tuple(
        f for f in (CONTENT_STAMP_FIELD, GENERATED_FIELD) if f not in stamp_fields)
    _ordered = {k: v for k, v in doc.items() if k not in _stamp_set}
    for _f in _stamp_order:
        if _f in doc:
            _ordered[_f] = doc[_f]
    doc = _ordered
    tmp = path + ".tmp"
    _indent = None if os.path.basename(str(path)) in COMPACT_FEEDS else 1
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=_indent, separators=(',', ':') if _indent is None else None)
        f.write("\n")
    os.replace(tmp, path)
    if pair:
        _declare_scope(os.path.dirname(os.path.abspath(str(path))), pair, scope, stamp)
    if note_move and os.path.basename(str(path)) == 'match_channels.json':
        # Parent 2026-12-11: every writer of the served file comes through this function, and only one of them runs
        # the merge. A write here that is not the merge moves the file past the version channel_merge_log.json
        # measured, so the log records the move in the same step and stops reading as current beside a file it
        # never saw. A log that cannot be written does not undo the publish, so it prints and carries on.
        try:
            merge_log_identity.note_move(os.path.join(os.path.dirname(os.path.abspath(str(path))),
                                                      'channel_merge_log.json'),
                                         str(path), by=(scope or {}).get('by'), at=stamp)
        except Exception as e:  # noqa: BLE001
            print('  merge log: could not record that the served file moved (%s)' % e)
    return changed, stamp


def head_doc(directory, name, ref="HEAD"):
    """The committed copy of a feed at ref, or None when git cannot answer (never a reason to fail a publish)."""
    try:
        raw = subprocess.check_output(["git", "-C", directory, "show", "%s:%s" % (ref, name)],
                                      stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, OSError):
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return None


def marker(doc):
    if not isinstance(doc, dict):
        return None
    for f in STAMP_FIELDS:
        if doc.get(f):
            return str(doc[f])
    return None
