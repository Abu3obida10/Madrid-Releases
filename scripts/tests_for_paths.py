#!/usr/bin/env python3
"""Which test modules a change to these paths can break.

Parent 2026-12-12: `push.sh` ran the whole suite for any change to a shared module, and the whole suite runs
`build_match_center` 22 times - about two minutes on a push that touched `scripts/feed_stamp.py`. A gate that costs
two minutes on every push is a gate people route around, so a shared-module push now runs the tests that reach the
changed module instead of all 840.

The rule is reachability, not a guess: a test module is selected when it imports a changed module by name, and a
declared map covers the files that are not imported (data files and the worker payload, which tests open by path).
Nothing is shrunk in silence - the selection prints how many modules it took out of how many, and a selection that
comes out empty falls back to the whole suite with a line saying so.

    python3 scripts/tests_for_paths.py scripts/feed_stamp.py worker/madrid-live.deployed
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')

# Files nothing imports: tests open them by path, so the link has to be declared. A path that is not here and is not
# importable is not silently dropped - it widens the run to the whole suite, because a change nothing claims is a
# change nobody has said is safe.
DECLARED = {
    'worker/madrid-live.deployed': ['tests.test_live_worker_payload_is_the_live_one'],
    'worker/madrid-live.meta.json': ['tests.test_live_worker_payload_is_the_live_one'],
    'match_channels.json': ['tests.test_the_merge_log_describes_the_file_on_main',
                            'tests.test_one_lane_publishes_match_channels'],
    'channel_merge_log.json': ['tests.test_the_merge_log_describes_the_file_on_main',
                               'tests.test_the_merge_log_names_the_file_it_describes'],
    'scripts/push.sh': ['tests.test_every_run_block_is_valid_bash'],
    # The sweep and its coverage table are read by nobody: the rules they apply are exercised through
    # feed_stamp.save_feed, so the tests that import feed_stamp are the ones a change to them can break.
    'scripts/glyph_coverage.json': ['tests.test_feed_stamp'],
    'scripts/normalize_published_glyphs.py': ['tests.test_feed_stamp'],
}


def modules():
    """Every test module under tests/, by dotted name."""
    out = []
    for name in sorted(os.listdir(TESTS)):
        if name.startswith('test_') and name.endswith('.py'):
            out.append('tests.' + name[:-3])
    return out


def importers(module):
    """The test modules whose source names `module` in an import."""
    pattern = re.compile(r'^\s*(?:import\s+%s\b|from\s+%s\s+import\b)' % (re.escape(module), re.escape(module)),
                         re.MULTILINE)
    found = []
    for name in sorted(os.listdir(TESTS)):
        if not (name.startswith('test_') and name.endswith('.py')):
            continue
        with open(os.path.join(TESTS, name), encoding='utf-8') as fh:
            if pattern.search(fh.read()):
                found.append('tests.' + name[:-3])
    return found


def select(paths):
    """(modules to run, paths nothing could be said about).

    A path nothing claims returns every module: the caller cannot tell an unclaimed path from a safe one, and a
    gate that guesses is worse than a gate that is slow.
    """
    every = modules()
    chosen, unclaimed = set(), []
    for path in paths:
        path = path.strip()
        if not path:
            continue
        if path in DECLARED:
            chosen.update(DECLARED[path])
            continue
        if path.startswith('worker/attic/') or path.startswith('worker/pending/'):
            # a patch beside the payload is the record of a deploy; the test that applies the stack reads them all
            chosen.add('tests.test_live_worker_payload_is_the_live_one')
            continue
        if path.endswith('.py') and path.startswith('scripts/'):
            module = os.path.basename(path)[:-3]
            hit = importers(module)
            if hit:
                chosen.update(hit)
                continue
            # a script no test imports is run as a command by the lanes; its own tests name it in a string
            hit = [t for t in every if module in t]
            if hit:
                chosen.update(hit)
                continue
            # a module reached only through another one (glyph_text is imported by feed_stamp, and every test that
            # imports feed_stamp exercises it): claim the tests of the modules that import it, one step out
            carriers = []
            for script in sorted(os.listdir(os.path.join(ROOT, 'scripts'))):
                if not script.endswith('.py') or script == os.path.basename(path):
                    continue
                with open(os.path.join(ROOT, 'scripts', script), encoding='utf-8') as fh:
                    text = fh.read()
                if re.search(r'^\s*(?:import\s+%s\b|from\s+%s\s+import\b)'
                             % (re.escape(module), re.escape(module)), text, re.MULTILINE):
                    carriers.extend(importers(script[:-3]))
            if carriers:
                chosen.update(carriers)
                continue
        if path.startswith('.github/workflows/'):
            # A workflow is read as text by the tests that police the lanes; the ones that name the file are the
            # ones that can break. A workflow no test names is unclaimed, and unclaimed means the whole suite.
            base = os.path.basename(path)
            hit = [t for t in every
                   if base in open(os.path.join(TESTS, t.split('.', 1)[1] + '.py'), encoding='utf-8').read()]
            if hit:
                chosen.update(hit)
                continue
        if path.startswith('tests/') and path.endswith('.py'):
            chosen.add('tests.' + os.path.basename(path)[:-3])
            continue
        # A data file or a baseline is not imported; the tests that police it name it in their source. This is the
        # general case of the declared map and it keeps a new baseline from widening the run to all 839 by accident.
        base = os.path.basename(path)
        hit = [t for t in every
               if base in open(os.path.join(TESTS, t.split('.', 1)[1] + '.py'), encoding='utf-8').read()]
        if hit:
            chosen.update(hit)
            continue
        # A published file in a collection (lineups/, match_details/) is covered by the tests that name its
        # family, not by a test per file: 2498 of 2580 published files have no test that names them, and writing one
        # each is not coverage, it is a second copy of the data. The family is the directory the file sits in.
        family = os.path.basename(os.path.dirname(path))
        if family and family not in ('.', 'scripts', 'tests', 'data', 'worker', 'pipeline', 'health', 'out'):
            hit = [t for t in every
                   if family in open(os.path.join(TESTS, t.split('.', 1)[1] + '.py'), encoding='utf-8').read()]
            if hit:
                chosen.update(hit)
                continue
        unclaimed.append(path)
    if unclaimed or not chosen:
        return every, unclaimed
    return sorted(chosen), unclaimed


def main(argv):
    chosen, unclaimed = select(argv)
    every = modules()
    if unclaimed:
        print('tests_for_paths: %d path(s) nothing claims (%s): the whole suite runs rather than assume they are '
              'safe' % (len(unclaimed), ', '.join(unclaimed[:6])), file=sys.stderr)
        print(' '.join(chosen))
        return 0
    if len(chosen) == len(every):
        print('tests_for_paths: no test reaches these paths, so the whole suite runs', file=sys.stderr)
        print(' '.join(chosen))
        return 0
    print('tests_for_paths: %d of %d test module(s) reach the changed paths' % (len(chosen), len(every)),
          file=sys.stderr)
    print(' '.join(chosen))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
