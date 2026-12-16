"""The live-feed card is read, and it is not published to this repository.

2026-12-16 (parent 22:02 Cairo): the page's robots.txt says `use=reference`, not publication, and the card carries the
transponder line of every channel it lists. The producer stays - it proves the page is still readable and prints the
numbers - and the commit/push step is gone, because a rule that lives only in a comment is a rule that gets re-added
by the next person who sees a stale card and a red guard.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARD = 'pipeline/channels_lane/state/livefeed.json'
PRODUCER = os.path.join('.github', 'workflows', 'refresh-livefeed-card.yml')


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
        return fh.read()


class TheCardStaysOutOfTheRepository(unittest.TestCase):

    def test_the_producer_does_not_commit_or_push_the_card(self):
        wf = read(PRODUCER)
        self.assertNotIn('git push', wf)
        self.assertNotIn('git commit', wf)
        self.assertNotIn('git add', wf)

    def test_the_producer_still_reads_the_card(self):
        wf = read(PRODUCER)
        self.assertIn('read_livefeed_card.py --write', wf)
        self.assertIn('published nothing', wf)

    def test_no_other_workflow_or_script_pushes_that_path(self):
        offenders = []
        for base in ('.github/workflows', 'scripts'):
            for name in sorted(os.listdir(os.path.join(ROOT, base))):
                path = os.path.join(base, name)
                if not os.path.isfile(os.path.join(ROOT, path)):
                    continue
                try:
                    body = read(path)
                except (UnicodeDecodeError, OSError):
                    continue
                if CARD in body and re.search(r'git\s+push|git\s+add\s', body):
                    offenders.append(path)
        self.assertEqual(offenders, [], 'these would publish the card: %s' % offenders)


if __name__ == '__main__':
    unittest.main()
