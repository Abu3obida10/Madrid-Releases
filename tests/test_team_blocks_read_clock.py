"""The team blocks gate asks when the pages were last READ, and the write stamp keeps its own meaning.

Owner 2026-12-11 (parent): `team_blocks_index.json`'s `updated_at` was 2262 minutes old while refresh-lineups re-read
all 410 team pages on every run. The rebuild produces the same document, `write_if_changed` refuses to write it, and
the stamp therefore never moves - so `TEAMS_AGE` fired on every run instead of once a day, and 410 pages were read
each time to publish nothing.

The fix is not to move `updated_at` on a no-op write. That is `stamp_frozen` in the other direction, and
scripts/feed_stamp.py forbids it: "write was a no-op -> the marker the file already carries is kept". It is the field
this repo already has for the fact: `last_read_at`, from scripts/stamp_fields.py READ_CLOCK_FIELDS, written by the run
that read the pages and kept by the builder that follows.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details as B  # noqa: E402
import feed_stamp  # noqa: E402
import stamp_fields  # noqa: E402
import write_read_clock as W  # noqa: E402

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml')


def text_of(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


class TheWriteStampIsNotTheReadClock(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'team_blocks_index.json')

    def write(self, doc):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=1))

    def test_a_moved_read_clock_does_not_rewrite_the_document(self):
        doc = {'schema': 'team-blocks-index/1', 'updated_at': '2026-12-09T10:29:17Z',
               'last_read_at': '2026-12-09T10:29:17Z', 'teams': {'1': {'name': 'x'}}}
        self.write(doc)
        before = text_of(self.path)
        same = dict(doc, last_read_at='2026-12-11T00:40:00Z')
        self.assertFalse(B.write_if_changed(self.path, same),
                         'a run that read the same pages changed nothing, so the file must not be rewritten')
        self.assertEqual(text_of(self.path), before)

    def test_a_real_change_still_writes(self):
        doc = {'schema': 'team-blocks-index/1', 'updated_at': '2026-12-09T10:29:17Z',
               'last_read_at': '2026-12-09T10:29:17Z', 'teams': {'1': {'name': 'x'}}}
        self.write(doc)
        moved = dict(doc, last_read_at='2026-12-11T00:40:00Z', teams={'1': {'name': 'y'}})
        self.assertTrue(B.write_if_changed(self.path, moved), 'a page that said something new is a write')

    def test_the_builder_keeps_the_read_clock_it_found(self):
        tidx = {'schema': 'team-blocks-index/1', 'updated_at': '2026-12-11T00:40:00Z'}
        B.carry_read_clock(tidx, {'updated_at': '2026-12-09T10:29:17Z', 'last_read_at': '2026-12-10T22:00:00Z'})
        self.assertEqual(tidx['last_read_at'], '2026-12-10T22:00:00Z',
                         'a build that read nothing must not erase when the pages were last read')

    def test_the_builder_survives_a_previous_file_with_no_read_clock(self):
        tidx = {'schema': 'team-blocks-index/1'}
        B.carry_read_clock(tidx, {'updated_at': '2026-12-09T10:29:17Z'})
        self.assertNotIn('last_read_at', tidx)
        B.carry_read_clock(tidx, None)
        self.assertNotIn('last_read_at', tidx)

    def test_the_read_clock_is_not_a_stamp_so_the_commit_keeps_it(self):
        a = {'schema': 'x/1', 'updated_at': '2026-12-09T10:29:17Z', 'last_read_at': '2026-12-09T10:29:17Z'}
        b = dict(a, last_read_at='2026-12-11T00:40:00Z')
        self.assertNotEqual(feed_stamp.body(a), feed_stamp.body(b),
                            'stamp_only_files drops a file whose body did not move; the read clock is in the body, '
                            'so a run that only looked is still published')


class TheReadClockWriter(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'doc.json')

    def write(self, doc, indent=1):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=indent))

    def test_it_moves_the_read_clock_and_leaves_every_other_byte_alone(self):
        self.write({'schema': 'team-blocks-index/1', 'updated_at': '2026-12-09T10:29:17Z',
                    'last_read_at': '2026-12-09T10:29:17Z', 'teams': {'1': {'name': 'x'}}})
        before = text_of(self.path).split('\n')
        old, new = W.stamp(self.path, at='2026-12-11T00:40:00Z')
        after = text_of(self.path).split('\n')
        self.assertEqual((old, new), ('2026-12-09T10:29:17Z', '2026-12-11T00:40:00Z'))
        self.assertEqual(len(before), len(after), 'no line was added or removed')
        differing = [(x, y) for x, y in zip(before, after) if x != y]
        self.assertEqual(len(differing), 1, 'exactly one line moved: %r' % (differing,))
        self.assertIn('last_read_at', differing[0][1])
        doc = json.loads(text_of(self.path))
        self.assertEqual(doc['updated_at'], '2026-12-09T10:29:17Z', 'the write stamp must not move')

    def test_it_adds_the_clock_to_a_file_that_has_none(self):
        self.write({'schema': 'team-blocks-index/1', 'updated_at': '2026-12-09T10:29:17Z', 'teams': {}})
        W.stamp(self.path, at='2026-12-11T00:40:00Z')
        doc = json.loads(text_of(self.path))
        self.assertEqual(doc['last_read_at'], '2026-12-11T00:40:00Z')
        self.assertEqual(doc['updated_at'], '2026-12-09T10:29:17Z')

    def test_it_refuses_to_reformat_a_published_file(self):
        self.write({'schema': 'x/1', 'updated_at': '2026-12-09T10:29:17Z'}, indent=2)
        before = text_of(self.path)
        with self.assertRaises(SystemExit):
            W.stamp(self.path, at='2026-12-11T00:40:00Z')
        self.assertEqual(text_of(self.path), before, 'a refused write changes nothing')

    def test_it_refuses_a_name_that_is_not_a_read_clock(self):
        self.write({'schema': 'x/1', 'updated_at': '2026-12-09T10:29:17Z'})
        with self.assertRaises(SystemExit):
            W.stamp(self.path, field='updated_at', at='2026-12-11T00:40:00Z')


class TheLineupsGate(unittest.TestCase):
    """2026-12-18 (parent 05:14 EET): the gate lives in scripts/lanes/refresh_lineups_main.sh now.

    0d5f25b73 moved the lane's body out of the workflow because GitHub stops loading a step at 21,000 characters.
    The gate itself did not change - `TEAMS_AGE` still reads `last_read_at` before `updated_at`, the budget is still
    86400, and the read clock is still written inside the branch that rebuilt the pages. These tests follow the
    text to the file that carries it, and the first one holds the workflow to still running that file, so the gate
    cannot leave the lane without a red.
    """

    def setUp(self):
        self.workflow = text_of(WORKFLOW)
        self.text = text_of(os.path.join(ROOT, 'scripts', 'lanes', 'refresh_lineups_main.sh'))

    def line(self):
        for line in self.text.split('\n'):
            if line.strip().startswith('TEAMS_AGE='):
                return line
        self.fail('scripts/lanes/refresh_lineups_main.sh carries no TEAMS_AGE line')

    def test_the_lane_runs_the_script_that_carries_the_gate(self):
        self.assertIn('bash scripts/lanes/refresh_lineups_main.sh', self.workflow,
                      'the workflow stopped running the script that carries the teams age gate')

    def test_the_age_it_measures_is_the_last_read_not_the_last_change(self):
        line = self.line()
        self.assertIn("d.get('last_read_at')", line, 'the gate must ask the read clock first')
        self.assertLess(line.index('last_read_at'), line.index('updated_at'),
                        'the read clock is the answer and the write stamp only the fallback')
        self.assertIn('86400', self.text, 'once a day is the budget the gate was written for')

    def test_the_run_that_reads_the_pages_writes_the_clock(self):
        self.assertIn('python3 scripts/write_read_clock.py team_blocks_index.json', self.text)
        rebuild = self.text.index('--teams-only --write')
        write = self.text.index('scripts/write_read_clock.py team_blocks_index.json')
        closing = self.text.index('\nfi\n', write)
        self.assertTrue(rebuild < write < closing,
                        'the clock is written in the branch that rebuilt the pages, and nowhere else')

    def test_the_field_it_writes_is_one_the_repo_names(self):
        self.assertIn('last_read_at', stamp_fields.READ_CLOCK_FIELDS)
        self.assertNotIn('last_read_at', stamp_fields.STAMP_FIELDS,
                         'a read clock is not a write stamp; feed_stamp keeps it in the body on purpose')


if __name__ == '__main__':
    unittest.main()
