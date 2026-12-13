"""One record, on the file itself, of the last time a guard tried to write it.

2026-12-11 (parent): sixteen guards in this repo can refuse a write, and only the competition-tables guard left a
record of the refusal on the file it protects. Every other one printed a line into a run log and left the published
file untouched, so a file frozen for hours looked exactly like a file nobody had tried to write: the served bytes
carry no date for an attempt that never landed, and the one reader who could tell was the person reading the logs.

So every guard writes the same block, refused or not:

    write_attempt: {at, non_null, refused, before, refusals}

    at         when the attempt ran
    non_null   the leaves this build would have written
    refused    true when the build was held back and the file on disk is not this cycle's build
    before     the leaves the file on disk carried (written only on a refusal, where the drop is the news)
    refusals   attempts refused since the last write that landed (written only on a refusal, so a guard that keeps
               stopping says so instead of looking like one bad cycle)
    since      when that run of refusals started (written only on a refusal). A count with no window is not a number
               anyone can act on: 18 refusals over eighteen hours and 18 over three weeks are different incidents
               (2026-12-11, parent)
    declared   the leaves this build removes that a manifest in data/declared_drops/ named, and the rule id it cited
               (written only where the caller passed the declared_drops verdict, which today is the competition
               tables)
    undeclared how many leaves this build would remove that nothing named

`declared` and `undeclared` are deliberately two keys and never one number: a build that removed twelve leaves with
a manifest behind each of them and a build that removed twelve leaves with nothing naming any of them are different
facts, and merging them is what made the second one invisible (2026-12-11, parent).
    why        optional, one line, for the refusals that are not about a leaf count at all

The block has the same keys whether the write was refused or made, and `non_null` leaves it out of its own count on
both sides. Without that, the first refusal would add leaves to the file on disk, and the next build - identical
but without the block - would look thinner than the file it was replacing and be refused forever. A file locked by
the record of its own refusal is worse than a silent one (found 2026-12-08 on competition_standings.json).

The block is a service field, not content: `stamp_fields.ATTEMPT_FIELDS` strips it from every body comparison, so
recording an attempt never moves a feed's marker and never makes a no-op build look like a change.
"""
import io
import json
import os
import time

# 2026-12-13 (parent): `record_refusal` has written the refused document to `health/refused/` since this morning and
# named the repository root as `ROOT`, which this module never defined. Every refusal therefore raised
# `NameError: name 'ROOT' is not defined` instead of recording itself - and because the first step of the competition
# lane is its guard tests, that one name stopped the whole lane before the build: `competition_standings.json` sat
# seven hours old on the app's standings screen while every run after it was skipped. A refusal recorder that cannot
# record is worse than no recorder: it freezes the file and the log blames a test.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 2026-12-13 (parent): `record_refusal` has written the refused document to `health/refused/` since this morning and
# named the repository root as `ROOT`, which this module never defined. Every refusal therefore raised
# `NameError: name 'ROOT' is not defined` instead of recording itself - and because the first step of the competition
# lane is its guard tests, that one name stopped the whole lane before the build: `competition_standings.json` sat
# seven hours old on the app's standings screen while every run after it was skipped. A refusal recorder that cannot
# record is worse than no recorder: it freezes the file and the log blames a test.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KEY = 'write_attempt'
# The keys a reader may rely on being present, in the order they read them. `before` and `refusals` are written only
# on a refusal; `why` only where a guard refuses for a reason that is not a leaf count.
SHAPE = ('at', 'non_null', 'refused', 'before', 'refusals', 'since', 'declared', 'undeclared')


def stamp():
    """The one clock this module reads: UTC, seconds, Z."""
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def nonnull(o, top=True):
    """The leaves in a document, with the attempt record itself left out at the top level.

    It is left out on both sides of every comparison, so a refusal can never make the next build look thinner than
    the file it is replacing.
    """
    if isinstance(o, dict):
        return sum(nonnull(v, False) for k, v in o.items() if not (top and k == KEY))
    if isinstance(o, list):
        return sum(nonnull(v, False) for v in o)
    return 0 if o is None else 1


def write_attempt(doc, non_null, refused, before=None, refusals=None, why=None, since=None, drops=None):
    """Put the record on the document that is about to be written, or on the one that was kept instead."""
    block = {'at': stamp(), 'non_null': non_null, 'refused': bool(refused)}
    if before is not None:
        block['before'] = before
    if refusals is not None:
        block['refusals'] = refusals
    if since is not None:
        block['since'] = since
    if drops is not None:
        # two keys, never one number: what the manifest declared, and what disappeared with nothing naming it
        block['declared'] = drops.get('declared')
        block['undeclared'] = len(drops.get('undeclared') or [])
    if why:
        block['why'] = str(why)[:400]
    doc[KEY] = block
    return doc


def _dump(path, doc):
    tmp = path + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    os.replace(tmp, path)


def record_refusal(path, doc, before, after, why=None, keep_refused=False, drops=None):
    """Record the refusal on the file it protects, leaving every published value exactly as it was.

    The published values are not touched: nothing is thinned. The block says the build that ran would have thinned
    them, with both counts and the time it happened, and `refusals` counts the attempts refused since the last write
    that landed.

    `keep_refused` writes the document that was refused beside the file (`<name>.refused.json`), so the rows this
    build would have dropped can be named afterwards instead of recomputed from the two sizes. Only the competition
    tables keep that copy: they are the files whose refusals have needed it.
    """
    try:
        with io.open(path, encoding='utf-8') as f:
            on_disk = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(on_disk, dict):
        return None
    previous = on_disk.get(KEY) or {}
    try:
        refusals = int(previous.get('refusals') or 0) + 1
    except (TypeError, ValueError):
        refusals = 1
    # the window starts at the first refusal of this run of them and stands still while it continues, so the pair
    # (since, refusals) says "18 attempts refused in this long" instead of a bare count. A landed write clears it,
    # because the block it leaves behind carries no `since`.
    since = previous.get('since') if refusals > 1 and previous.get('since') else stamp()
    write_attempt(on_disk, after, True, before=before, refusals=refusals, why=why, since=since, drops=drops)
    _dump(path, on_disk)
    if keep_refused:
        try:
            # 2026-12-13 (parent): a refused document is evidence, not a feed - nothing reads it, and a file in the
            # served root says "I am data" to every reader who finds it. It lives under health/refused/ now, which no
            # reader scans, and the guard that counts published files without a reader stops counting it.
            kept_dir = os.path.join(ROOT, 'health', 'refused')
            os.makedirs(kept_dir, exist_ok=True)
            kept = os.path.join(kept_dir, os.path.basename(path))
            _dump(kept, doc)
            print('  the refused document is kept at %s' % kept)
        except OSError as e:                                     # noqa: BLE001 - a kept copy is not the guard
            print('  could not keep the refused document: %s' % e)
    print('  refusal recorded on %s: %s -> %s, attempt %d since %s'
          % (os.path.basename(path), before, after, refusals, since))
    return on_disk
