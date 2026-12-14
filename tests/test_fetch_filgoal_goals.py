"""The fetch half of the reverse check: which fixtures it reads, and what it does with a page it cannot trust.

Owner 2026-12-08 (parent): the fetch is a separate step that writes data/filgoal_goals.json, and the merge reads it
offline. These tests never touch the network - the fetch is injected.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import fetch_filgoal_goals as F  # noqa: E402


def page(fid, goals=1, extra=''):
    body = ['<html><body><ul class="match-events-container" data-match-id="%s">' % fid,
            '<li><h3>انتهت</h3></li>']
    for i in range(goals):
        body.append('<li><span class=""> %d </span><p class="r"><img alt="هدف">'
                    '<a href="/players/%d/p">لاعب%d</a></p></li>' % (20 + i, i + 1, i + 1))
    body.append(extra)
    body.append('</ul></body></html>')
    return ''.join(body)


def scorers(rows):
    return {'rows': rows}


def row(key, states, legacy=None):
    return {'match_key': key,
            'scorers': [{'player_name_ar': 'لاعب', 'side': 'home', 'minute': 20, 'state': s} for s in states],
            'legacy_keys': legacy or []}


PAGES = {'matches': {
    '2026-12-06|19:45|ys:1|ys:2': {'filgoal_match_id': '111', 'source_url': 'u'},
    '2026-12-07|18:00|ys:3|ys:4': {'filgoal_match_id': '222', 'source_url': 'u'},
}}


class WhichFixtures(unittest.TestCase):
    def test_only_a_fixture_with_an_ys_only_goal_and_a_page_is_fetched(self):
        need = F.fids_needed(scorers([row('2026-12-06|19:45|ys:1|ys:2', ['single_source_ysscores'])]), PAGES)
        self.assertEqual(need, {'2026-12-06|19:45|ys:1|ys:2': ('111', 1)})

    def test_a_fixture_named_only_by_filgoal_is_not_fetched_for_this(self):
        need = F.fids_needed(scorers([row('2026-12-06|19:45|ys:1|ys:2', ['single_source_filgoal_only'])]), PAGES)
        self.assertEqual(need, {})

    def test_a_fixture_with_no_page_is_absence_not_a_failure(self):
        need = F.fids_needed(scorers([row('2026-12-09|20:00|ys:9|ys:8', ['single_source_ysscores'])]), PAGES)
        self.assertEqual(need, {})

    def test_a_legacy_key_still_finds_the_page(self):
        need = F.fids_needed(scorers([row('2026-12-06|19:45|ys:1|ys:2', ['single_source_ysscores'],
                                          legacy=['2026-12-06|19:45|ac-milan|parma-calcio-1913'])]), PAGES)
        self.assertEqual(need, {'2026-12-06|19:45|ys:1|ys:2': ('111', 1)})


class UntrustedPages(unittest.TestCase):
    def test_a_page_for_another_match_is_refused(self):
        parsed, reason, _raw = F.goals_for('111', fetch=lambda u, k: page('999'))
        self.assertIsNone(parsed)
        self.assertEqual(reason, 'match_id_mismatch:999')

    def test_a_page_with_no_events_block_is_a_named_failure(self):
        parsed, reason, _raw = F.goals_for('111', fetch=lambda u, k: '<html><body>nothing</body></html>')
        self.assertIsNone(parsed)
        self.assertEqual(reason, 'no_events_block')

    def test_a_good_page_gives_its_goals(self):
        parsed, reason, _raw = F.goals_for('111', fetch=lambda u, k: page('111', goals=2))
        self.assertIsNone(reason)
        self.assertEqual(len(parsed['goals']), 2)
        self.assertEqual(parsed['goals'][0]['side'], 'home')


class WrittenOutput(unittest.TestCase):
    def test_a_failed_fid_is_written_down_and_never_dropped_silently(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        sc = os.path.join(tmp, 'sc.json')
        pg = os.path.join(tmp, 'pg.json')
        out = os.path.join(tmp, 'goals.json')
        failed = os.path.join(tmp, 'failed.json')
        json.dump(scorers([row('2026-12-06|19:45|ys:1|ys:2', ['single_source_ysscores']),
                           row('2026-12-07|18:00|ys:3|ys:4', ['single_source_ysscores'])]),
                  open(sc, 'w', encoding='utf-8'))
        json.dump(PAGES, open(pg, 'w', encoding='utf-8'))
        real = F.goals_for

        def fake(fid, fetch=None):
            if str(fid) == '222':
                return None, 'fetch_error:HTTP Error 429', None
            return real(fid, fetch=lambda u, k: page('111'))

        F.goals_for = fake
        try:
            F.main(['--scorers', sc, '--pages', pg, '--out', out, '--failed', failed])
        finally:
            F.goals_for = real
        doc = json.load(open(out, encoding='utf-8'))
        fail = json.load(open(failed, encoding='utf-8'))
        self.assertIn('2026-12-06|19:45|ys:1|ys:2', doc['matches'])
        self.assertNotIn('2026-12-07|18:00|ys:3|ys:4', doc['matches'])
        self.assertEqual(fail['failed']['222']['reason'], 'fetch_error:HTTP Error 429')
        self.assertEqual(doc['counts']['ok'], 1)
        self.assertEqual(doc['counts']['failed'], 1)
        self.assertEqual(doc['counts']['goals'], 1)


if __name__ == '__main__':
    unittest.main()
