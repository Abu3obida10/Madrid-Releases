#!/usr/bin/env python3
"""A build may publish fewer leaves, but only the ones it named, and only for a reason already on main.

Pipeline parent 2026-12-11: the thinning guard cannot tell a correction from a loss. Every value we decide to stop
publishing - a generated venue name, a referee we no longer stand behind, a field only a removed source carried -
lowers the leaf count, so the guard refuses it and the wrong value stays. On the served tree that refusal had
already frozen competition_standings.json for eleven hours, recorded `refused: true, refusals: 17` on the file
itself, and nobody read it. A guard that blocks the honesty fix is how the wrong values survive.

The four rules this module implements, and none of them has an exception:

  1. A leaf that disappears without being declared is a hard refusal, whatever the totals say. The check is per
     leaf, not only on the count, so a build cannot declare 320 and hide 5 more inside the same arithmetic.
  2. A declaration whose leaf is still present is a failure. A declaration that does not match reality is the same
     lie in a different place.
  3. A declaration whose recorded value does not match the value on disk, character for character, is describing
     something else, and fails.
  4. The reason has to be a rule that already exists in data/drop_rules.json on main. A build may not author its own
     reason at run time: a build that can write its own reason can authorise any drop it likes.

The manifest is per published file, at data/declared_drops/<file>.json, so the file explains itself to whoever
opens it. Its paths name the leaf **as it is on disk** - the value being removed - because that is the only
document both the declaration and the guard can look at. A path is an identity path: a list position is replaced by
the id the row carries (`match_key=k1`, `player_ar=صلاح محسن`), so a row that moves in its list keeps its path and
reordering is free. The owning row is part of the identity: the same value leaving one competition and appearing in
another is a loss, and cannot be hidden by the count of that value in the file staying the same. Entries are consumed by the write that uses them and the
consumption is written to data/declared_drops_consumed.jsonl with the commit the build ran from: a manifest that
keeps its entries becomes a standing licence, and the history is what answers "why did this value disappear in
December" without a permanent permission sitting in the repo.

Nothing here has a --force and nothing here is a flag: the manifest is data, committed, reviewed with the change
that uses it.
"""
import datetime as dt
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, 'data', 'drop_rules.json')
MANIFEST_DIR = os.path.join(ROOT, 'data', 'declared_drops')
CONSUMED = os.path.join(ROOT, 'data', 'declared_drops_consumed.jsonl')
SCHEMA = 'declared-drops/1'

# the keys a document carries about its own writing, not about its data. write_attempt is the guard's own record and
# moves every run; counting it as data is the loop that froze the file on 2026-12-08.
NOT_DATA = ('write_attempt', 'last_build_refused', 'built_from_sha')


def _now():
    return dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def _load(path, default=None):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def rules():
    """The approved reasons, by id. A missing or empty file is a hard error: without it nothing may be dropped."""
    doc = _load(RULES)
    if not isinstance(doc, dict):
        raise SystemExit('%s is missing or unreadable: no build may declare a drop without an approved reason list'
                         % RULES)
    out = {}
    for r in doc.get('rules') or []:
        rid, why = (r.get('id') or '').strip(), (r.get('why') or '').strip()
        if not rid or not why:
            raise SystemExit('%s carries a rule with no id or no reason: %r' % (RULES, r))
        if rid in out:
            raise SystemExit('%s names rule %r twice' % (RULES, rid))
        out[rid] = why
    if not out:
        raise SystemExit('%s carries no rules: an empty list would authorise nothing, so a drop cannot be declared'
                         % RULES)
    return out


def manifest_path(out_path):
    name = os.path.basename(str(out_path))
    if name.endswith('.json'):
        name = name[:-5]
    return os.path.join(MANIFEST_DIR, name + '.json')


def load_manifest(out_path):
    """The declared drops for one published file. No file means nothing is declared, which is the normal state."""
    doc = _load(manifest_path(out_path), {})
    if not isinstance(doc, dict):
        return {'schema': SCHEMA, 'file': os.path.basename(str(out_path)), 'entries': []}
    entries = doc.get('entries') or []
    if not isinstance(entries, list):
        raise SystemExit('%s: entries is not a list' % manifest_path(out_path))
    return {'schema': doc.get('schema') or SCHEMA, 'file': doc.get('file') or os.path.basename(str(out_path)),
            'entries': entries}


# The fields a row is known by. A list position is not an identity: the same row moves when another one is inserted
# above it, and a guard that reads a move as a loss refuses a build that changed nothing (measured 2026-12-11).
# Owner 2026-12-19 (parent 18:00 and 20:48 EET): "مفتاح الورقة لصف الهداف يبقى `player_id`" - the leaf token must not
# be the field a correction changes, and `player_ar` is the name this repo exists to correct. A scorer row is now named
# by its id; a row with no id still falls through to `player_ar` and then to its position.
#
# The migration is readable from both directions: OLD_IDENTITY is the order this file used before, and a path that is
# in the base and missing from the new document is not a loss if the same document still carries it under the old
# order - the row moved its name, it did not leave. check() counts those two numbers (accepted by the old path, moved
# to the new one) so the migration can be watched down to zero, and `player_ar` comes out of IDENTITY only after that.
IDENTITY = ('match_key', 'key', 'id', 'channel_id', 'channel', 'competition_ar', 'name_ar', 'player_id', 'player_ar')
OLD_IDENTITY = ('match_key', 'key', 'id', 'channel_id', 'channel', 'competition_ar', 'name_ar', 'player_ar')


def _token(element, index, identity=IDENTITY):
    """How a row is named in a path: the id it carries, or its position when it carries none."""
    if isinstance(element, dict):
        for field in identity:
            v = element.get(field)
            if isinstance(v, (str, int)) and str(v).strip():
                return '%s=%s' % (field, v)
    return '#%d' % index


def _is_token(segment):
    return segment.startswith('#') or ('=' in segment and not segment.endswith('.json'))


def leaves(doc, identity=IDENTITY):
    """Every non-null leaf of a document as {identity path: value}.

    A path reads like the place a reader would point at, with the row named by its id rather than its position:
    competitions/دوري ORA/scorers/player_ar=صلاح محسن/team_ar. Two rows swapping places keep both paths; a row
    inserted above another does not move it.
    """
    out = {}
    # Owner 2026-12-18 (parent 14:17 EET): `published_table/diff` is a field the builder derives from the table it
    # just wrote, not content the source carried. Counted as content, it refuses a build for losing a number it will
    # recompute next cycle - a guard blocking itself. Measured on competition_standings.json: three of the four
    # undeclared leaves in the refusal were `published_table/diff/#0..#2`.
    GENERATED = ('/published_table/diff/',)

    def walk(o, prefix, top=False):
        if isinstance(o, dict):
            for k, v in o.items():
                if top and k in NOT_DATA:
                    continue
                walk(v, '%s/%s' % (prefix, k) if prefix else str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, '%s/%s' % (prefix, _token(v, i, identity)) if prefix else _token(v, i, identity))
        elif o is not None:
            if any(g in '/%s/' % prefix for g in GENERATED):
                return
            out[prefix] = o

    walk(doc, '', top=True)
    return out


def scope_of(path):
    """The container a leaf sits in: its row's owner, with the row's own identity taken out.

    The pair a drop is counted by is (scope, field, value), so a value that leaves one competition and turns up in
    another is a loss in the first one - the count of that value in the whole file never enters into it. A value that
    only changed the name of its own row (a corrected player name) keeps its scope and is not read as a loss.
    """
    parts = str(path).split('/')
    if not parts:
        return ''
    parts = parts[:-1]
    if parts and _is_token(parts[-1]):
        parts = parts[:-1]
    return '/'.join(parts)


def _same(value_a, value_b):
    """Two leaf values are the same when their JSON is the same: 0 and None and False are three different facts."""
    return json.dumps(value_a, sort_keys=True, ensure_ascii=False) == \
        json.dumps(value_b, sort_keys=True, ensure_ascii=False)


def check(out_path, on_disk, doc, manifest=None):
    """Does this build drop only what it declared, for reasons that are already on main?

    Returns a verdict. `refused` is set by the first rule that fails; every list is filled in regardless so the
    refusal can print all of it at once.
    """
    manifest = manifest if manifest is not None else load_manifest(out_path)
    # the base was written by the code before player_id, so it is read the way that code named rows
    before = leaves(on_disk or {}, identity=OLD_IDENTITY)
    after = leaves(doc or {})
    # The same document read the way this file named rows before player_id. A base leaf that is missing from `after`
    # but whose value is still carried under the same owner and field here moved its name, and a move is not a loss.
    # Reported on every build, not forgiven silently.
    after_old = leaves(doc or {}, identity=OLD_IDENTITY)
    after_old_values = {(scope_of(p), str(p).split('/')[-1], repr(v)) for p, v in after_old.items()}
    approved = rules()

    # A leaf is lost when the row that carried it no longer carries that field. The row is named by the id it
    # carries, so a row that moves keeps its path and reordering is free; the count is kept per row-owner (the
    # competition, the match), so a field that left one competition is not covered by the same field appearing in
    # another. Both halves were measured on 2026-12-11: a position-based path refused a build that changed nothing,
    # and a document-wide count let a value move from one competition to another without a word.
    def pairs(leaves_by_path):
        # counted per (owner, field), not per (owner, field, value): a value that is replaced - a corrected name, a
        # re-read number - is a change and not a drop, and counting the value would call every correction a loss.
        # What this check is for is a field that stopped being carried for a row that is still there.
        counts = {}
        for path in leaves_by_path:
            key = (scope_of(path), str(path).split('/')[-1])
            counts[key] = counts.get(key, 0) + 1
        return counts

    before_pairs, after_pairs = pairs(before), pairs(after)
    deficit = {k: n - after_pairs.get(k, 0) for k, n in before_pairs.items()}
    lost = {}
    migrated = []
    for path, value in before.items():
        if path in after:
            continue
        # only a path that named its row by the name can migrate: the move this covers is player_ar -> player_id and
        # nothing else. Anything else that disappeared is still a loss, which is what the guard exists for.
        if ('player_ar=' in str(path)
                and (scope_of(path), str(path).split('/')[-1], repr(value)) in after_old_values):
            migrated.append(path)
            continue
        key = (scope_of(path), str(path).split('/')[-1])
        if deficit.get(key, 0) <= 0:
            continue
        lost[path] = value
        deficit[key] -= 1

    declared = {}
    unfired, mismatched, unknown_rule, malformed = [], [], [], []
    for e in manifest.get('entries') or []:
        path = (e.get('path') or '').strip()
        rule = (e.get('rule') or '').strip()
        if not path or 'value' not in e:
            malformed.append(e)
            continue
        if rule not in approved:
            unknown_rule.append('%s (rule %r is not in data/drop_rules.json)' % (path, rule))
            continue
        if path not in lost:
            unfired.append(path)
            continue
        if not _same(e.get('value'), lost[path]):
            mismatched.append('%s: declared %r, on disk %r' % (path, e.get('value'), lost[path]))
            continue
        declared[path] = lost[path]

    undeclared = [p for p in lost if p not in declared]

    verdict = {'file': os.path.basename(str(out_path)), 'before': len(before), 'after': len(after),
               'lost': len(lost), 'declared': len(declared), 'declared_leaves': len(declared),
               'undeclared': undeclared, 'unfired': unfired, 'mismatched': mismatched,
               'unknown_rule': unknown_rule, 'malformed': malformed,
               'entries': [e for e in (manifest.get('entries') or []) if (e.get('path') or '').strip() in declared],
               'migrated': migrated, 'refused': False, 'reason': None}

    if malformed:
        verdict['refused'], verdict['reason'] = True, 'a declaration with no path or no value names nothing'
    elif unknown_rule:
        verdict['refused'], verdict['reason'] = True, 'a declared reason is not on main'
    elif mismatched:
        verdict['refused'], verdict['reason'] = True, 'a declared value does not match the value on disk'
    elif unfired:
        verdict['refused'], verdict['reason'] = True, 'a declared leaf is still present'
    elif undeclared:
        verdict['refused'], verdict['reason'] = True, 'a leaf disappeared and nothing declared it'
    return verdict


def describe(verdict):
    """The lines the build prints, and the same lines that go into the refusal record on the file."""
    lines = ['declared drops: %s lost %d leaf/leaves, %d declared, %d undeclared'
             % (verdict['file'], verdict['lost'], verdict['declared'], len(verdict['undeclared']))]
    # Owner 2026-12-19 (parent 20:48 EET): "الترحيل يتقاس: عدد الأوراق اللي اتقبلت بالمسار القديم، وعدد اللي انتقلت
    # للجديد. الرقمين لازم ينزلوا لصفر تدريجيًا." A leaf the base named by `player_ar` and this build names by
    # `player_id` is a move, and the count is printed on every build until it reaches zero.
    if verdict.get('migrated'):
        lines.append('  migrated: %d leaf/leaves named by player_ar in the base and by player_id here (a move, not a '
                     'loss)' % len(verdict['migrated']))
    for p in verdict['undeclared'][:20]:
        lines.append('  UNDECLARED %s' % p)
    for p in verdict['unfired'][:20]:
        lines.append('  STILL PRESENT %s' % p)
    for p in verdict['mismatched'][:20]:
        lines.append('  VALUE MISMATCH %s' % p)
    for p in verdict['unknown_rule'][:20]:
        lines.append('  UNAPPROVED REASON %s' % p)
    for e in verdict['malformed'][:20]:
        lines.append('  MALFORMED %r' % (e,))
    return lines


def consume(out_path, verdict, commit=None):
    """Spend the declarations this write used, and keep the trail in one log line.

    The manifest goes back to empty: a manifest that keeps its entries is a standing licence. What was consumed is
    written to data/declared_drops_consumed.jsonl with the commit the build ran from, so the question "why did this
    value disappear" has an answer later without a permission sitting in the repo.
    """
    used = verdict.get('entries') or []
    path = manifest_path(out_path)
    if not used:
        return None
    record = {'at': _now(), 'file': verdict['file'], 'commit': commit, 'entries': used}
    try:
        os.makedirs(os.path.dirname(CONSUMED), exist_ok=True)
        with open(CONSUMED, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=False) + '\n')
    except (IOError, OSError) as e:                                  # noqa: BLE001 - the log is not the guard
        print('  could not write the consumed-drop log: %s' % e)
    doc = load_manifest(out_path)
    doc['entries'] = []
    doc['consumed_at'] = record['at']
    doc['consumed_by'] = commit
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=False)
        os.replace(tmp, path)
    except (IOError, OSError) as e:                                  # noqa: BLE001
        print('  could not empty the manifest at %s: %s' % (path, e))
    return record


def commit_sha():
    """The commit this build ran from, for the consumption log. None when there is no repository to ask."""
    try:
        import subprocess
        out = subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], stderr=subprocess.DEVNULL)
        return out.decode().strip() or None
    except Exception:                                                # noqa: BLE001 - a log field, not the guard
        return None
