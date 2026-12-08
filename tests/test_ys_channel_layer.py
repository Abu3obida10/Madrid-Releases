"""Tests for the join between channel_ys_layer.json and the published match_channels.json.

The publisher rewrites match_channels.json keys every few minutes (the key follows whatever team
ids it resolved that cycle), so the layer can never depend on one key shape. These tests pin the
contract the parent set on 2026-12-06 01:49Z:

  * a row that joins by any fallback rewrites its stored key into the published form, so
    legacy_keys is a one-cycle bridge and not a permanent dependency;
  * the next cycle joins by key - a key count of zero is a failure, not a report;
  * the close-name rule needs the same kickoff, the same competition, ratio >= 0.80 and exactly
    one candidate; two candidates reject the row instead of guessing.

No network, no published files: every case builds a temp tree and points MR_ROOT at it.
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import ys_channel_layer as yl  # noqa: E402

# Owner 2026-12-08 (parent): these fixtures were pinned to 2026-12-06, and apply_layer drops every layer row whose
# kickoff is more than STALE_H (30) hours old before it writes the file. So the four tests that read the layer back
# went red on their own at 2026-12-07 21:30 Cairo with nobody touching the code - a test with an expiry date on it.
# The kickoffs are relative to now: what these tests are about is the join, and the date was never the subject.
BASE = dt.datetime.now(dt.timezone.utc).replace(minute=30, second=0, microsecond=0) + dt.timedelta(hours=3)
KICK = BASE.strftime('%Y-%m-%dT%H:%M:%SZ')
DAY, HM = BASE.strftime('%Y-%m-%d'), BASE.strftime('%H:%M')
LATER = BASE + dt.timedelta(hours=2, minutes=30)
KICK2 = LATER.strftime('%Y-%m-%dT%H:%M:%SZ')
DAY2, HM2 = LATER.strftime('%Y-%m-%d'), LATER.strftime('%H:%M')


def row(key, legacy, home, away, comp='الدوري الهولندي', kick=KICK, pairs=None):
    return {'match_key': key, 'legacy_keys': legacy, 'kickoff_utc': kick,
            'home_name_ar': home, 'away_name_ar': away, 'competition': comp,
            'pairs': pairs or []}


def rec(key, home, away, comp='الدوري الهولندي', kick=KICK, channel='دبي الرياضية 1'):
    return {'match_key': key, 'home': home, 'away': away, 'competition': comp,
            'kickoff_utc': kick, 'channel': channel, 'commentator': None,
            'channel_state': 'listed', 'ys_match_id': 'x1', 'fetched_at': '2026-12-06T01:00:00Z'}


class Join(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'pipeline'), exist_ok=True)
        # the module resolves its paths at import time, so point the globals at the temp tree
        self._paths = (yl.CHANNELS, yl.LAYER, yl.NAME_LOG, yl.FETCH_STATE, yl.FETCH_LOG)
        yl.CHANNELS = os.path.join(self.root, 'match_channels.json')
        yl.LAYER = os.path.join(self.root, 'channel_ys_layer.json')
        yl.NAME_LOG = os.path.join(self.root, 'pipeline', 'ys_name_match_log.json')
        yl.FETCH_STATE = os.path.join(self.root, 'pipeline', 'ys_fetch_state.json')
        yl.FETCH_LOG = os.path.join(self.root, 'pipeline', 'ys_fetch_log.json')

    def tearDown(self):
        yl.CHANNELS, yl.LAYER, yl.NAME_LOG, yl.FETCH_STATE, yl.FETCH_LOG = self._paths
        self.tmp.cleanup()

    def run_apply(self, pub, layer, dry=False):
        with open(os.path.join(self.root, 'match_channels.json'), 'w', encoding='utf8') as f:
            json.dump(pub, f, ensure_ascii=False)
        with open(os.path.join(self.root, 'channel_ys_layer.json'), 'w', encoding='utf8') as f:
            json.dump(layer, f, ensure_ascii=False)
        buf = io.StringIO()
        args = ['--apply'] + (['--dry-run'] if dry else [])
        with contextlib.redirect_stdout(buf):
            yl.apply_layer(args)
        out = buf.getvalue()
        with open(os.path.join(self.root, 'channel_ys_layer.json'), encoding='utf8') as f:
            saved = json.load(f)
        return out, saved

    def counts(self, out):
        line = [l for l in out.splitlines() if l.startswith('layer rows joined:')][0]
        nums = [int(x) for x in line.replace(',', ' ').split() if x.isdigit()]
        return dict(zip(['key', 'legacy', 'fixture', 'names', 'missed'], nums))

    def test_legacy_join_rewrites_the_key_and_the_next_cycle_joins_by_key(self):
        pub = {'matches': [row('%s|%s|n:اياكس|ys:9908' % (DAY, HM),
                               ['%s|%s|ajax|utrecht' % (DAY, HM)], 'اياكس', 'أوتريخت')]}
        layer = {'schema': 1, 'matches': [rec('%s|%s|ajax|utrecht' % (DAY, HM), 'اياكس', 'أوتريخت')]}
        out, saved = self.run_apply(pub, layer)
        self.assertEqual(self.counts(out)['legacy'], 1)
        self.assertEqual(saved['matches'][0]['match_key'], '%s|%s|n:اياكس|ys:9908' % (DAY, HM))
        self.assertIn('%s|%s|ajax|utrecht' % (DAY, HM), saved['matches'][0]['key_history'])
        # second cycle on the same tree: the migrated key is the primary path, legacy is not used
        out2, _ = self.run_apply(pub, saved)
        c = self.counts(out2)
        self.assertEqual((c['key'], c['legacy'], c['missed']), (1, 0, 0))

    def test_zero_key_joins_is_announced_as_a_failure(self):
        pub = {'matches': [row('new|key|n:اياكس|ys:9908', ['old-key'], 'اياكس', 'أوتريخت')]}
        layer = {'schema': 1, 'matches': [rec('old-key', 'اياكس', 'أوتريخت')]}
        out, _ = self.run_apply(pub, layer, dry=True)
        self.assertIn('KEY JOIN FAILED', out)

    def test_close_names_accepts_one_candidate_and_writes_it_down(self):
        pub = {'matches': [row('%s|%s|n:كولمبيسبورتيف|n:سيمبا' % (DAY2, HM2), [], 'كولمبي سبورتيف', 'سيمبا',
                               comp='دوري أبطال أفريقيا', kick=KICK2)]}
        layer = {'schema': 1, 'matches': [rec('%s|%s|colombe|simba' % (DAY2, HM2), 'كولومب سبورتيف', 'سيمبا',
                                              comp='دوري أبطال أفريقيا', kick=KICK2,
                                              channel='beIN Xtra 3')]}
        out, saved = self.run_apply(pub, layer)
        self.assertEqual(self.counts(out)['names'], 1)
        self.assertEqual(saved['matches'][0]['match_key'], '%s|%s|n:كولمبيسبورتيف|n:سيمبا' % (DAY2, HM2))
        with open(os.path.join(self.root, 'pipeline', 'ys_name_match_log.json'), encoding='utf8') as f:
            log = json.load(f)
        self.assertEqual(len(log['matches']), 1)
        self.assertIn('كولمبي', log['matches'][0]['candidate'])

    def test_two_close_candidates_reject_the_row(self):
        # nine fixtures share 16:00Z; when more than one is within the ratio the row stays unjoined
        pub = {'matches': [
            row('%s|%s|a' % (DAY2, HM2), [], 'كولمبي سبورتيف', 'سيمبا', comp='دوري أبطال أفريقيا', kick=KICK2),
            row('%s|%s|b' % (DAY2, HM2), [], 'كولومبيا سبورتيف', 'سيمبا', comp='دوري أبطال أفريقيا', kick=KICK2)]}
        layer = {'schema': 1, 'matches': [rec('%s|%s|colombe|simba' % (DAY2, HM2), 'كولومب سبورتيف', 'سيمبا',
                                              comp='دوري أبطال أفريقيا', kick=KICK2)]}
        out, saved = self.run_apply(pub, layer)
        c = self.counts(out)
        self.assertEqual((c['names'], c['missed']), (0, 1))
        self.assertEqual(saved['matches'][0]['match_key'], '%s|%s|colombe|simba' % (DAY2, HM2))

    def test_the_same_ysscores_page_twice_is_one_row(self):
        # the key moved between two fetches of the same page, so the layer holds the fixture twice with the
        # names spelled differently; after the collapse neither copy is left behind as an unmatched row
        pub = {'matches': [row('%s|%s|n:اياكس|ys:9908' % (DAY, HM), [], 'اياكس', 'أوتريخت')]}
        a = rec('%s|%s|n:اياكس|ys:9908' % (DAY, HM), 'اياكس', 'أوتريخت')
        b = rec('%s|%s|ajax-amsterdam|fc-utrecht' % (DAY, HM), 'أياكس أمستردام', 'أوترخت')
        a['ys_match_id'] = b['ys_match_id'] = 'x900'
        out, saved = self.run_apply(pub, {'schema': 1, 'matches': [a, b]})
        c = self.counts(out)
        self.assertEqual(len(saved['matches']), 1)
        self.assertEqual((c['key'], c['missed']), (1, 0))

    def test_a_different_competition_blocks_the_name_rule(self):
        pub = {'matches': [row('k1', [], 'كولمبي سبورتيف', 'سيمبا', comp='دوري آخر', kick=KICK2)]}
        layer = {'schema': 1, 'matches': [rec('old', 'كولومب سبورتيف', 'سيمبا',
                                              comp='دوري أبطال أفريقيا', kick=KICK2)]}
        out, _ = self.run_apply(pub, layer)
        self.assertEqual(self.counts(out)['missed'], 1)

    def test_a_published_page_heading_is_purged_and_replaced_by_the_layer_value(self):
        # 2026-12-06: two rows were published with channel "المعلق" and the broadcaster as their commentator.
        # The heading pair is a parse artefact, not a second source, so it is dropped rather than kept as a
        # conflicting pair, and the corrected layer value takes its place.
        pub = {'matches': [row('%s|%s|ys:9752|ys:357274' % (DAY2, HM2), [], 'طرابزون سبور', 'تشوروم',
                               comp='الدوري التركي', kick=KICK2,
                               pairs=[{'channel': 'المعلق', 'commentator': 'بي إن سبورت 6'}])]}
        pub['matches'][0]['channel'] = 'المعلق'
        pub['matches'][0]['commentator_ar'] = 'بي إن سبورت 6'
        rec_ = rec('%s|%s|ys:9752|ys:357274' % (DAY2, HM2), 'طرابزون سبور', 'تشوروم',
                   comp='الدوري التركي', kick=KICK2, channel='بي إن سبورت 6')
        rec_['commentator'] = 'عبدالله الغامدي'
        out, _saved = self.run_apply(pub, {'schema': 1, 'matches': [rec_]})
        self.assertIn('page headings purged', out)
        with open(os.path.join(self.root, 'match_channels.json'), encoding='utf8') as f:
            published = json.load(f)['matches'][0]
        self.assertEqual(published['channel'], 'بي إن سبورت 6')
        self.assertEqual(published['commentator_ar'], 'عبدالله الغامدي')
        self.assertEqual([p['channel'] for p in published['pairs']], ['بي إن سبورت 6'])
        self.assertNotIn('broadcast_conflict', published)


    def test_the_page_corrects_the_commentator_it_named_on_an_earlier_build(self):
        # Owner 2026-12-07 (parent): the pair took a commentator only into an empty field, so the first name the
        # page gave was the name it kept. The page is asked again every build, and the name it replaces stays
        # visible on the pair.
        key = '%s|%s|ys:9752|ys:357274' % (DAY2, HM2)
        pub = {'matches': [row(key, [], 'طرابزون سبور', 'تشوروم', comp='الدوري التركي',
                               kick=KICK2,
                               pairs=[{'channel': 'دبي الرياضية 1', 'commentator': 'اسم قديم',
                                       'commentator_source': 'ysscores'}])]}
        pub['matches'][0]['channel'] = 'دبي الرياضية 1'
        pub['matches'][0]['commentator_ar'] = 'اسم قديم'
        pub['matches'][0]['commentator_ar_source'] = 'ysscores'
        rec_ = rec(key, 'طرابزون سبور', 'تشوروم', comp='الدوري التركي',
                   kick=KICK2, channel='دبي الرياضية 1')
        rec_['commentator'] = 'اسم جديد'
        self.run_apply(pub, {'schema': 1, 'matches': [rec_]})
        with open(os.path.join(self.root, 'match_channels.json'), encoding='utf8') as f:
            published = json.load(f)['matches'][0]
        pair = published['pairs'][0]
        self.assertEqual(pair['commentator'], 'اسم جديد', 'the page could not correct its own earlier name')
        self.assertEqual(pair['commentator_previous'], 'اسم قديم')
        self.assertEqual(pair['commentator_source'], 'ysscores')
        self.assertEqual(published['commentator_ar'], 'اسم جديد')


class FetchRound(unittest.TestCase):
    """The fetch rides the publisher's cycle now, so the gate and the log are the only thing keeping it
    from hammering the source or from stopping silently."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'pipeline'), exist_ok=True)
        self._paths = (yl.FETCH_STATE, yl.FETCH_LOG)
        yl.FETCH_STATE = os.path.join(self.root, 'pipeline', 'ys_fetch_state.json')
        yl.FETCH_LOG = os.path.join(self.root, 'pipeline', 'ys_fetch_log.json')

    def tearDown(self):
        yl.FETCH_STATE, yl.FETCH_LOG = self._paths
        self.tmp.cleanup()

    def _stub(self, pages=2, added=1):
        called = []

        def fake(args):
            called.append(args)
            yl.LAST_FETCH = {'pages': pages, 'added': added, 'first_error': None}
        old = yl.fetch
        yl.fetch = fake
        self.addCleanup(setattr, yl, 'fetch', old)
        return called

    def test_a_round_inside_the_gap_does_not_touch_the_source(self):
        with open(yl.FETCH_STATE, 'w', encoding='utf8') as f:
            json.dump({'schema': 1, 'last_round_at': yl.stamp()}, f)
        called = self._stub()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            yl.maybe_fetch_in_cycle(6, 30)
        self.assertEqual(called, [])
        self.assertIn('skipped', buf.getvalue())
        self.assertFalse(os.path.exists(yl.FETCH_LOG))

    def test_a_due_round_fetches_six_pages_and_writes_the_log_line(self):
        called = self._stub(pages=2, added=1)
        with contextlib.redirect_stdout(io.StringIO()):
            yl.maybe_fetch_in_cycle(6, 30)
        self.assertEqual(called[0]['--max-pages'], '6')
        with open(yl.FETCH_LOG, encoding='utf8') as f:
            log = json.load(f)
        entry = log['rounds'][-1]
        self.assertEqual((entry['pages'], entry['rows_added'], entry['first_error']), (2, 1, None))
        with open(yl.FETCH_STATE, encoding='utf8') as f:
            self.assertEqual(json.load(f)['last_round_at'], entry['at'])

    def test_a_failed_round_still_writes_its_line(self):
        def boom(args):
            raise RuntimeError('403 from the source')
        old = yl.fetch
        yl.fetch = boom
        self.addCleanup(setattr, yl, 'fetch', old)
        with contextlib.redirect_stdout(io.StringIO()):
            yl.maybe_fetch_in_cycle(6, 30)
        with open(yl.FETCH_LOG, encoding='utf8') as f:
            entry = json.load(f)['rounds'][-1]
        self.assertIn('403', entry['first_error'])



class Extract(unittest.TestCase):
    """The channel block is a header row plus the rows under it.

    The ysscores match page renders "القنوات الناقلة والمعلقين" as a collapse whose header row carries the two
    column headings (القناة | المعلق) and whose content holds one sub item per channel: the title cell names the
    channel, the content cell names that channel's commentator. Parent 2026-12-06 19:09Z: the old read took the
    header's second cell as the channel and the first value cell as the commentator, so "المعلق" was published
    as a broadcaster on two rows and the broadcaster became its commentator.
    """

    BLOCK = (
        '<div class="match-block-item pt-2">'
        '<div class="section-title">القنوات الناقلة والمعلقين</div>'
        '<div class="collapse-item-wrap match-info-collapse">'
        '<div class="collapse-header">'
        '<div class="title">القناة</div>'
        '<div class="content">المعلق</div>'
        '</div>'
        '<div class="collapse-content">'
        '<div class="match-info-item sub">'
        '<div class="title"><a role="button" channel_id="6">بي إن سبورت 6</a></div>'
        '<div class="content"><a href="https://www.ysscores.com/ar/commentator/54/x">عبدالله الغامدي</a></div>'
        '</div>'
        '<div class="match-info-item sub">'
        '<div class="title"><a role="button" channel_id="136">beIN Sports HD 1 TR</a></div>'
        '<div class="content">غير مدرج</div>'
        '</div>'
        '</div></div></div>'
        '<div class="match-block-item pt-2"><div class="section-title">ترتيب</div></div>'
    )

    def test_the_header_heading_is_never_the_channel(self):
        got = yl.extract(self.BLOCK)
        self.assertEqual(got.get('channel'), 'بي إن سبورت 6')
        self.assertEqual(got.get('commentator'), 'عبدالله الغامدي')
        self.assertNotIn('المعلق', (got.get('channel'), got.get('commentator')))

    def test_a_heading_with_no_value_row_claims_nothing(self):
        page = ('<div class="section-title">القنوات الناقلة والمعلقين</div>'
                '<div class="collapse-header"><div class="title">القناة</div>'
                '<div class="content">المعلق</div></div>')
        got = yl.extract(page)
        self.assertNotIn('channel', got)
        self.assertNotIn('commentator', got)

    def test_the_label_value_label_value_shape_still_reads(self):
        page = '<div>القناة</div><div>دبي الرياضية 1</div><div>المعلق</div><div>أحمد العبيدلي</div>'
        got = yl.extract(page)
        self.assertEqual(got.get('channel'), 'دبي الرياضية 1')
        self.assertEqual(got.get('commentator'), 'أحمد العبيدلي')

    def test_a_label_is_refused_even_when_it_is_the_only_cell(self):
        page = '<div>القناة</div><div>المعلق</div>'
        got = yl.extract(page)
        self.assertNotIn('channel', got)
        self.assertNotIn('commentator', got)

    def test_the_block_keeps_each_channels_own_commentator(self):
        self.assertEqual(yl.channel_pairs(self.BLOCK),
                         [('بي إن سبورت 6', 'عبدالله الغامدي'), ('beIN Sports HD 1 TR', None)])

    def test_a_commentator_is_never_carried_to_another_channel(self):
        page = ('<div class="section-title">القنوات الناقلة والمعلقين</div>'
                '<div class="collapse-header"><div class="title">القناة</div>'
                '<div class="content">المعلق</div></div>'
                '<div class="match-info-item sub"><div class="title">بي إن سبورت 6</div>'
                '<div class="content">غير مدرج</div></div>'
                '<div class="match-info-item sub"><div class="title">StarzPlay</div>'
                '<div class="content">فارس عوض</div></div>')
        got = yl.extract(page)
        self.assertEqual(got.get('channel'), 'بي إن سبورت 6')
        self.assertNotIn('commentator', got)


if __name__ == '__main__':
    unittest.main()
