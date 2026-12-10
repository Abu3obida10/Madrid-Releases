"""A canon's time is the kickoff the row publishes, spelled the one way every lane spells it.

Owner 2026-12-08 (parent): match_channels wrote `2026-11-29T16:35:00` and match_center wrote the same value with
a Z, so a canon comparison across the two files had to normalise first, and a comparison that forgot silently
missed. The form is settled where the canon is written, in scripts/match_identity.py, and every writer goes
through it: build_canon.py for match_channels, live_identity.row_canon for match_live, build_match_center for the
centre. This pins the form, the repo files, and the two writers a test can reach.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_identity  # noqa: E402
import match_identity as M  # noqa: E402

FILES = (('match_channels.json', 'matches'), ('match_center.json', 'matches'), ('match_live.json', 'rows'))


class TheForm(unittest.TestCase):
    def test_a_naive_time_is_utc_and_gets_its_z(self):
        self.assertEqual(M.canon_time('2026-11-29T16:35:00'), '2026-11-29T16:35:00Z')

    def test_a_z_time_is_already_the_form(self):
        self.assertEqual(M.canon_time('2026-11-29T16:35:00Z'), '2026-11-29T16:35:00Z')

    def test_seconds_that_were_dropped_come_back(self):
        self.assertEqual(M.canon_time('2026-12-05T16:00Z'), '2026-12-05T16:00:00Z')

    def test_an_offset_is_converted_and_keeps_the_instant(self):
        self.assertEqual(M.canon_time('2026-12-05T18:35:00+02:00'), '2026-12-05T16:35:00Z')

    def test_no_time_is_not_a_time(self):
        for value in ('', None, 'NA', 'postponed'):
            self.assertEqual(M.canon_time(value), '', value)

    def test_the_key_is_the_time_then_the_two_sides(self):
        self.assertEqual(M.canon_key('2026-12-07T18:15:00', 'ys:1', 'ys:2'),
                         '2026-12-07T18:15:00Z|ys:1|ys:2')


class TheFiles(unittest.TestCase):
    def test_every_canon_states_the_kickoff_its_own_row_publishes(self):
        checked = 0
        per_file = {}
        counts = {}
        for name, key in FILES:
            doc = json.load(open(os.path.join(ROOT, name), encoding='utf-8'))
            counts[name] = len(doc.get(key) or [])
            per_file[name] = 0
            for row in doc.get(key) or []:
                canon = row.get('canon')
                kickoff = row.get('kickoff_utc') or ''
                if not canon or not kickoff:
                    continue
                self.assertEqual(canon.split('|')[0], kickoff,
                                 '%s %s: canon says %r, kickoff_utc says %r'
                                 % (name, row.get('match_key'), canon.split('|')[0], kickoff))
                checked += 1
                per_file[name] += 1
        # Pipeline parent 2026-12-10: this was `checked > 1200`, a number written when the three files held 1064 +
        # 699 + 293 rows. The centre's scope filter then took the channels file to 699 in one build and the floor
        # became a statement about a past file size rather than about the walk. What the number was for is that the
        # walk read the files it names, so that is what is asserted: every file with rows contributed at least one
        # pair to compare, and the total is the sum of what each file gave.
        self.assertEqual(checked, sum(per_file.values()))
        for name in per_file:
            if counts[name]:
                self.assertGreater(per_file[name], 0,
                                   '%s has %d rows and the walk compared none of them' % (name, counts[name]))

    def test_every_row_that_states_a_time_with_no_kickoff_says_why(self):
        # A separate defect, pinned so it cannot grow unseen and not fixed by this rule: fourteen rows in each
        # file carry a canon (and a match_key) that name a time while kickoff_utc is empty, and the centre spells
        # the same hole `NA`. Whether the canon's time or the empty kickoff_utc is the wrong one needs the source,
        # so the count is stated here rather than the data being bent to satisfy a check.
        # Owner 2026-12-08 (parent): the walk used to take the canon's first field as a time on truthiness alone,
        # and the centre writes `NA` there for a fixture with no announced kickoff, so thirteen centre rows were
        # counted as if they stated a time and the centre read 22. `M.canon_time` already answers that `NA` is not
        # a time, so the walk asks it instead of guessing. The two files then part: the channels keep their
        # fourteen, and the centre states a time on nine of them - the same five fixtures (2027-01-08 .. 01-24,
        # whose own match_key says `NA`) carry a canon time in the channels and `NA` in the centre, which is the
        # disagreement this test pins and does not settle. Both numbers are stated, so neither file can grow
        # unseen and the five-row split stays visible instead of hiding inside a total.
        # Owner 2026-12-08 (parent): the channels file is rebuilt by its own lane, and the number it states moved
        # from 14 to 22 when that lane republished it - the pin follows the file rather than the file being bent to
        # the pin. The centre stays at 9: it is the same nine postponed fixtures, whose canon keeps the time they
        # were scheduled for while kickoff_utc is empty because they are not being played then.
        # Owner 2026-12-09 07:33 Cairo (parent): the number moved 22 -> 23 on one row, named: the channels file
        # now states `2026-12-10T18:00:00Z|ys:101752|ys:101745` (غزل المحلة x الأهلي المصري) with kickoff_utc
        # empty while the centre spells the same hole `NA`. That is the fixture whose kickoff moved 20:00 -> 18:00
        # on 2026-12-09, so this is the pin following the file again, not the rule changing.
        # Owner 2026-12-09 11:42 Cairo (parent): 23 -> 22 on one row, named by key: `2026-12-10|NA|ys:101752|ys:101745`
        # (غزل المحلة x الأهلي المصري) left the set when channels 7c3f5aeea published it as
        # `2026-12-10|18:00|...` with kickoff_utc 2026-12-10T18:00:00Z. Compared at 1a7304468, 3319b5e96^, 3319b5e96
        # (23 each) and 7c3f5aeea (22): that key is the only row that left and no row entered.
        # 22 -> 14 on eight rows, named: the 15:53:37Z rebuild (8e2f277c2) filled kickoff_utc on eight rows that
        # had stated their time in the canon only, so they left this set while staying in the file with the same
        # canon and channel_state not_yet. All eight are still rows of match_channels.json; the pin follows the
        # file again, and the eight that left are:
        #   2026-12-13T14:00:00Z|ys:8430|ys:9850  (لينكولن سيتي x نوريتش سيتي)
        #   2026-12-29T20:15:00Z|ys:8668|ys:8456  (إيفرتون x مانشستر سيتي)
        #   2026-12-29T18:00:00Z|ys:9841|ys:8655  (ريكسهام x بلاكبيرن روفرز)
        #   2026-12-29T20:15:00Z|ys:8466|ys:8654  (ساوثهامبتون x وست هام يونايتد)
        #   2026-12-30T20:15:00Z|ys:10252|ys:8650 (أستون فيلا x ليفربول)
        #   2026-12-30T20:15:00Z|ys:9902|ys:8455  (إيبسويتش x تشيلسي)
        #   2027-01-05T20:15:00Z|ys:8472|ys:8650 (سندرلاند x ليفربول)
        #   2027-01-06T20:15:00Z|ys:8463|ys:8456 (ليدز يونايتد x مانشستر سيتي)
        # the centre's 9 -> 0 on nine rows, all of them named here, and none of them is a
        # row that lost its canon: the 34-competition filter removed their fixtures from the centre, and their
        # competitions are not among the 34. The nine were 2026-12-06|15:45|ys:10217|ys:10218 and
        # 2026-12-23|18:00|ys:8638|ys:8563 (الدوري الهولندي, الدوري اليوناني), four at 2026-12-07 17:00 under
        # الدوري المغربي and three at 16:00 under الرابطة المحترفة الجزائرية الأولى. The channels file keeps its 14
        # because it is not filtered; the centre now states a time on none of the fixtures it carries, so the split
        # this test pins is 14 against 0 instead of 14 against 9. Measured at 658cac0 (1064 centre rows) and again
        # at the filtered centre (695 rows): the same 14 rows in the channels file, the same nine gone from the
        # centre, and every one of the nine in a competition outside the 34.
        # Pipeline parent 2026-12-10 (0233): this used to pin a count - 23, then 22, then 14, and now 5, because
        # the 11:07:42Z rebuild took the channels file from 1064 rows to the centre's 699 and nine of the fourteen
        # were on rows outside the centre's scope. A pinned count on a file whose scope is a decision measures the
        # last build, not the rule: the next narrowing picks a new number and someone writes it in. So the rule is
        # what is tested - a row that states a time in its canon and publishes no kickoff has to say why, on the
        # row, in words. Observed at fda12810: match_channels.json 5 rows (all `not_announced`, all with a written
        # reason), match_center.json 0, match_live.json 0.
        silent = []
        counts = {}
        for name, key in FILES:
            doc = json.load(open(os.path.join(ROOT, name), encoding='utf-8'))
            rows = doc.get(key) or []
            counts[name] = len(rows)
            for row in rows:
                if not row.get('canon') or row.get('kickoff_utc'):
                    continue
                if not M.canon_time((row.get('canon') or '').split('|')[0]):
                    continue
                why = str(row.get('kickoff_reason_ar') or '').strip()
                state = str(row.get('kickoff_state') or '').strip()
                if not why or state in ('', 'unrecorded') or row.get('kickoff_time_unknown') is not True:
                    silent.append((name, row.get('match_key'), state, bool(why),
                                   row.get('kickoff_time_unknown')))
        self.assertEqual([], silent,
                         '%d row(s) state a time in the canon, publish none, and do not say why: %s'
                         % (len(silent), silent[:5]))
        for name in counts:
            self.assertGreater(counts[name], 0, '%s is empty, so this test proved nothing about it' % name)


class RetimingKeepsTheIdentity(unittest.TestCase):
    """The rule the repair has to obey, tested on the repair itself rather than on the day it was applied.

    Owner 2026-12-08 (parent): the first repair of the three rows rebuilt the canon from the row's slugs, which
    would have renamed two fixtures while the canon test, comparing only the time, stayed green. The test compares
    the ids before and after, not the time.
    """

    def test_the_time_moves_and_the_ids_do_not(self):
        before = '2026-12-15T17:00:00Z|ys:189689|ys:8633'
        after = M.retime_canon(before, '2026-12-17T20:00:00Z')
        self.assertEqual(after, '2026-12-17T20:00:00Z|ys:189689|ys:8633')
        self.assertEqual(after.split('|')[1:], before.split('|')[1:])

    def test_the_ids_are_never_taken_from_the_row_slugs(self):
        # The two real rows: the canon carries ys ids, the row's slugs are club slugs. A rebuild renames them.
        for slugs, canon, kickoff, expected in (
                (('real-ávila-cf', 'real-madrid'), '2026-12-15T17:00:00Z|ys:189689|ys:8633',
                 '2026-12-17T20:00:00Z', '2026-12-17T20:00:00Z|ys:189689|ys:8633'),
                (('real-madrid', 'getafe-cf'), '2027-01-03T14:00:00Z|ys:8633|ys:8305',
                 '2027-01-03T15:15:00Z', '2027-01-03T15:15:00Z|ys:8633|ys:8305')):
            row = {'home_slug': slugs[0], 'away_slug': slugs[1], 'canon': canon, 'kickoff_utc': kickoff}
            self.assertEqual(M.retime_canon(row['canon'], row['kickoff_utc']), expected)
            self.assertNotIn(row['home_slug'], M.retime_canon(row['canon'], row['kickoff_utc']))

    def test_a_canon_it_cannot_read_is_left_for_a_human(self):
        for canon, kickoff in (('', '2026-12-17T20:00:00Z'), ('2026-12-15T17:00:00Z', ''),
                               ('2026-12-15T17:00:00Z|ys:1|ys:2', 'NA'), ('no-pipes', '2026-12-17T20:00:00Z'),
                               ('2026-12-15T17:00:00Z|ys:1|', '2026-12-17T20:00:00Z')):
            self.assertEqual(M.retime_canon(canon, kickoff), canon)


class TheRepairScript(unittest.TestCase):
    def _file(self, rows):
        import tempfile
        handle = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'schema': 2, 'updated_at': '2026-12-08T00:00:00Z', 'note': 'n', 'matches': rows},
                  handle, ensure_ascii=False)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_a_dry_run_reports_the_row_and_writes_nothing(self):
        import repair_canon_time as R
        path = self._file([{'match_key': 'k', 'canon': '2026-12-15T17:00:00Z|ys:189689|ys:8633',
                            'kickoff_utc': '2026-12-17T20:00:00Z'}])
        before = open(path, encoding='utf-8').read()
        self.assertEqual(R.main([path]), 0)
        self.assertEqual(open(path, encoding='utf-8').read(), before)

    def test_a_write_moves_the_time_keeps_the_ids_and_stamps_the_file(self):
        import repair_canon_time as R
        path = self._file([{'match_key': 'k', 'canon': '2026-12-15T17:00:00Z|ys:189689|ys:8633',
                            'kickoff_utc': '2026-12-17T20:00:00Z'}])
        self.assertEqual(R.main([path, '--write', '--now', '2026-12-08T11:30:00Z']), 0)
        doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(doc['matches'][0]['canon'], '2026-12-17T20:00:00Z|ys:189689|ys:8633')
        self.assertEqual(doc['updated_at'], '2026-12-08T11:30:00Z')
        self.assertIn('2026-12-08T11:30:00Z', doc['note'])

    def test_a_write_over_a_clean_file_stamps_nothing(self):
        import repair_canon_time as R
        path = self._file([{'match_key': 'k', 'canon': '2026-12-17T20:00:00Z|ys:189689|ys:8633',
                            'kickoff_utc': '2026-12-17T20:00:00Z'}])
        self.assertEqual(R.main([path, '--write', '--now', '2026-12-08T11:30:00Z']), 0)
        self.assertEqual(json.load(open(path, encoding='utf-8'))['updated_at'], '2026-12-08T00:00:00Z')


class TheLiveWriter(unittest.TestCase):
    def test_a_live_row_spells_the_kickoff_the_way_the_files_do(self):
        self.assertEqual(live_identity.row_canon({'kickoff_utc': '2026-12-05T16:00:00Z'}, 'ys:1', 'ys:2'),
                         '2026-12-05T16:00:00Z|ys:1|ys:2')

    def test_a_row_with_no_kickoff_gets_no_canon(self):
        self.assertIsNone(live_identity.row_canon({'kickoff_utc': ''}, 'ys:1', 'ys:2'))
        self.assertIsNone(live_identity.row_canon({'kickoff_utc': '2026-12-05T16:00:00Z'}, None, 'ys:2'))


if __name__ == '__main__':
    unittest.main()
