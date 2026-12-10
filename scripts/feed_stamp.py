"""The one place that decides a feed's version marker.

Owner 2026-12-07: a six-announcement change went out with match_channels.json's updated_at still ten minutes old,
because only refresh_channels.py stamped the marker and the apply scripts (merge_channel_fill.py, channel_merge.py,
fill_channels_from_centre.py) never touched it at all. A lane that caches that file then built on a cache it believed
was fresh. A stamp that can lie is worse than a missing id, so every writer goes through save_feed():

  * content changed  -> the marker moves to now
  * write was a no-op -> the marker the file already carries is kept

and the feed gate refuses a commit where the content moved and the marker did not.
"""
import datetime as dt
import hashlib
import io
import json
import os
import subprocess

STAMP_FIELDS = ("updated", "updated_at")
# a mirror of the marker in a file that carries a second name for the same fact (lineups carry both); it is not a
# marker of its own, so it is stripped from the body too and never audited as one
MIRROR_FIELDS = ("generated_at",)
# Owner 2026-12-08 (parent): the live lane's served header carries the instant the write happened and the age it
# measured (served_at_utc, age_s, stale_ms, lane_state). They describe the write, not the rows, so they are
# stripped from the body like a marker: a re-stamp is not a content change, and without this every mirror run
# would commit a file whose rows are identical.
SERVE_FIELDS = ("served_at_utc", "age_s", "stale_ms", "lane_state", "last_read_utc")
# Owner 2026-12-09 (parent): the commit whose code wrote the file. It describes the write, not the rows, so it is
# stripped from the body like a marker: a code-only change must not move updated_at, and a reader must be able to
# tell which revision produced the bytes in front of it.
WRITER_FIELDS = ("built_from_sha",)


def now_z():
    """The clock, in the one place a writer may read it. A caller that formats its own timestamp is a second rule."""
    return dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def body(doc):
    """The document without its version markers: what the marker is supposed to describe."""
    if not isinstance(doc, dict):
        return doc
    return {k: v for k, v in doc.items() if k not in STAMP_FIELDS + MIRROR_FIELDS + SERVE_FIELDS + WRITER_FIELDS}


def code_sha(directory=None):
    """The commit whose code is writing this file, or None when git cannot answer.

    Owner 2026-12-09 (parent): a lane builds on the tip it checked out and then pushes onto a newer one, so a served
    file could name a run whose head was not the code that wrote it - the news verdict changed on 2026-12-09 with no
    code change visible in the main it was read from. Read from the tree the writer is running in, never guessed.
    """
    try:
        raw = subprocess.check_output(["git", "-C", directory or os.path.dirname(os.path.abspath(__file__)),
                                       "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, timeout=10)
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired):
        return None
    sha = raw.decode("utf-8", "replace").strip()
    return sha if len(sha) == 40 else None


def _load(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return None


def save_feed(path, doc, now=None, content=None, fields=None):
    """Write doc to path, moving the version marker if and only if the content changed.

    `content` narrows what counts as content: a callable applied to the body of both documents before they are
    compared. Owner 2026-12-09 (parent 05:26Z): the mirror re-stamps a row's read_at_utc every cycle, so the rows
    it re-read carry a new read time without a new value - that is not the content changing, and the marker must
    not move for it.

    `fields` names the stamp fields this write moves; it defaults to STAMP_FIELDS. a
    file that carries a mirror of the marker (`generated_at`) used to be stamped in two calls, one for the marker
    and one for the mirror, so the file ended up naming two different instants for one write and a reader could
    not tell which one described the bytes. One call, one clock read, every name the file has for the instant.

    Returns (changed, stamp)."""
    now = now or dt.datetime.utcnow()
    stamp_fields = tuple(fields or STAMP_FIELDS)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    sha = code_sha(os.path.dirname(os.path.abspath(path)))
    if sha:
        doc["built_from_sha"] = sha
    else:
        doc.pop("built_from_sha", None)
    before = _load(path)
    narrow = content or (lambda d: d)
    changed = before is None or narrow(body(before)) != narrow(body(doc))
    if changed:
        # owner 2026-12-07: the marker is one-second resolution, so a body written twice inside the same second
        # would carry the same stamp as the body it replaced. In that collision only, the marker names the body
        # it describes. Ordinary markers stay plain ISO instants.
        if isinstance(before, dict) and any(before.get(f) == stamp for f in stamp_fields):
            stamp = '%s#%s' % (stamp, hashlib.sha256(
                json.dumps(body(doc), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8])
        for f in stamp_fields:
            doc[f] = stamp
    elif isinstance(before, dict):
        # nothing changed, so the marker stays exactly where the last real change put it (or stays absent),
        # and the caller is told the marker that is now in the file rather than the clock it asked for
        kept = None
        for f in stamp_fields:
            if f in before:
                doc[f] = before[f]
                kept = kept or before[f]
            else:
                doc.pop(f, None)
        if kept:
            stamp = kept
    else:
        for f in stamp_fields:
            doc.pop(f, None)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)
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
