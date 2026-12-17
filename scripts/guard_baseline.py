#!/usr/bin/env python3
"""A guard's own number, written down next to it, and the guard fails when the number grows.

Owner 2026-12-09 (parent): "الـbaseline مش عفو. الـbaseline معناه: الرقم متسجل، ولو زاد الحارس يبقى أحمر تاني. فمش
«سيبها خضرا وخلاص» — كل حارس من الأربعة يتسجل فيه رقمه النهاردة، والحارس يقع لو الرقم كبر. والرقم المسجل لازم يكون
في الملف نفسه (زي ما served_refs_guard عامل بـ٤١٠)، مش في راسك، عشان يبان في اللوج."

Why this exists. Four guards are red on every run for standing reasons: centre_guard (one fixture the channels file
has and the centre does not, and thirteen matches the two files name differently), lineup_coords_guard (542 sides
whose coordinates the card cannot draw), stats_guard (one row with no centre row and one key_map target that points
at nothing), check_update_manifest (update.json promising 0.1.73 while the branch holds 0.1.71). Because they are
always red, the lane is always red, and 274 of 282 runs on 2026-12-09 failed - so a new failure cannot be told from
the standing ones. A recorded number is what makes the difference visible again: the standing defect is a fact with
a size, and a bigger size is news.

The file format is one `name number` per line, `#` starts a comment. The numbers are read from the file, never from
a default in this module: a baseline nobody can see is the thing this file exists to prevent.
"""
import os

DEFAULT_DIR = 'scripts'


def path_for(guard, directory=None):
    """<guard's own directory>/<guard>.baseline - the file the number lives in, next to the guard it judges."""
    base = os.path.basename(guard)
    if base.endswith('.py'):
        base = base[:-3]
    if directory is None:
        directory = os.path.dirname(os.path.abspath(guard)) if os.path.dirname(guard) else DEFAULT_DIR
    return os.path.join(directory, base + '.baseline')


def read(path):
    """{name: number} from a baseline file. {} when there is no file."""
    out = {}
    try:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                line = line.split('#', 1)[0].strip()
                if not line:
                    continue
                name, _, number = line.partition(' ')
                try:
                    out[name.strip()] = int(number.strip())
                except ValueError:
                    continue
    except OSError:
        print("WARN guard_baseline: an input could not be read; nothing measured here, and the run continues")
        return {}
    return out


def compare(guard, counts, path, moving=False, out=print):
    """Print each count against the recorded number. True when the guard may be green.

    `moving` is for a count that tracks the data rather than a defect: lineup_coords_guard counts the sides of every
    lineup document in the repo, so matches ageing out lower it without anything being fixed. A fall there is a
    number to bring down, not a failure. Everywhere else a fall is a failure too, because a recorded number that
    stops being the number lets the next regression pass underneath it.

    It is per count, not per guard (parent 2026-12-11 06:41: "moving per-count هو التصميم الصح"). True means every
    count here tracks the data; a collection of names means only those do. A guard that mixes the two - stats_guard
    reads `no_centre` off the data and `dangling_key` off a defect - must not make its defect movable to keep its
    data quiet. A defect that falls is still a defect, and a line that moves for both hides the next regression:
    a guard that fails when it is right teaches everyone to ignore it, and then it stops being a guard.
    """
    known = read(path)
    if not known:
        out('BASELINE %s: no numbers recorded in %s - add the measured ones, or the guard cannot say what is new'
            % (guard, path))
        return False
    bad = []
    for name in sorted(set(counts) | set(known)):
        now = counts.get(name)
        was = known.get(name)
        if now is None:
            out('GONE     %s: %s is recorded in %s but this run did not count it' % (guard, name, path))
            bad.append(name)
        elif was is None:
            out('NEW      %s: %s reads %d and has no recorded number in %s' % (guard, name, now, path))
            bad.append(name)
        elif now > was:
            out('GREW     %s: %s %d, recorded %d in %s' % (guard, name, now, was, path))
            bad.append(name)
        elif now < was:
            if moving is True or (moving and name in moving):
                out('LOWER    %s: %s %d, recorded %d - bring the line down to %d in %s'
                    % (guard, name, now, was, now, path))
            else:
                out('LOWER    %s: %s %d, recorded %d - the recorded number is no longer the number; bring the line '
                    'down to %d in %s' % (guard, name, now, was, now, path))
                bad.append(name)
        else:
            out('ok       %s: %s %d (recorded in %s)' % (guard, name, now, path))
    return not bad
