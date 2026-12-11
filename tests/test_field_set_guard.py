"""A field that stops being written is not a smaller number, and present is not non-null.

Parent 2026-12-11 07:00: "الحارس يقارن present و non-null كرقمين منفصلين، مش رقم واحد... ومفتاح اختفى يفشل دايماً."

The alarm this prevents: `state_origin` read as 460 rows before and 1 after, which looked like a rebuild dropping a
field from 459 rows. The key was on 460 of 799 rows before and 467 of 806 after; its value was null on 798 of them
both times. One number for two facts is what turned a correct file into an alarm.
"""
import io
import json
import os
import sys
import tempfile
import unittest
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import field_set_guard as G  # noqa: E402


def centre(rows):
    fd, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump({'matches': rows}, fh, ensure_ascii=False)
    return path


def run(prev_rows, now_rows, *flags):
    p, c = centre(prev_rows), centre(now_rows)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = G.main(['--previous', p, '--current', c] + list(flags))
    return rc, buf.getvalue()


class AKeyThatIsGoneAlwaysFails(unittest.TestCase):
    def test_a_key_the_new_file_never_writes_fails(self):
        rc, out = run([{'a': 1, 'b': 2}], [{'a': 1}])
        self.assertEqual(rc, 1)
        self.assertIn('GONE', out)
        self.assertIn('b', out)

    def test_a_key_written_on_every_row_again_passes(self):
        rc, out = run([{'a': 1, 'b': 2}], [{'a': 1, 'b': 3}])
        self.assertEqual(rc, 0)
        self.assertIn('OK no field was lost', out)

    def test_a_new_key_is_reported_and_does_not_fail(self):
        rc, out = run([{'a': 1}], [{'a': 1, 'b': 2}])
        self.assertEqual(rc, 0)
        self.assertIn('NEW', out)


class PresentAndNonNullAreTwoNumbers(unittest.TestCase):
    def test_a_key_present_with_a_null_value_is_not_a_lost_key(self):
        # this is the 2026-12-11 shape: the key is on the row, its value is None
        rc, out = run([{'state_origin': None, 'a': 1}], [{'state_origin': None, 'a': 1}])
        self.assertEqual(rc, 0)
        line = [l for l in out.splitlines() if 'state_origin' in l][0]
        self.assertEqual(line.split()[1:], ['state_origin', '1', '1', '0', '0'])

    def test_a_fall_in_present_is_shown_as_two_numbers(self):
        rc, out = run([{'m': 'x'}, {'m': 'y'}], [{'m': 'x'}, {}])
        line = [l for l in out.splitlines() if l.strip().startswith('FEWER') and ' m ' in l][0]
        self.assertEqual(line.split()[1:], ['m', '2', '1', '2', '1'])

    def test_a_fall_in_non_null_only_is_emptier_not_fewer(self):
        rc, out = run([{'m': 'x'}, {'m': 'y'}], [{'m': 'x'}, {'m': None}])
        self.assertIn('EMPTIER', out)
        self.assertNotIn('FEWER', out)

    def test_the_default_verdict_ignores_a_per_row_fall_but_strict_fails_on_it(self):
        rows_prev = [{'m': 'x'}, {'m': 'y'}]
        rows_now = [{'m': 'x'}, {}]
        self.assertEqual(run(rows_prev, rows_now)[0], 0)
        self.assertEqual(run(rows_prev, rows_now, '--strict')[0], 1)

    def test_an_unreadable_previous_file_is_not_a_pass(self):
        fd, path = tempfile.mkstemp(suffix='.json')
        os.close(fd)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = G.main(['--previous', '/nonexistent/x.json', '--current', path])
        self.assertEqual(rc, 2)


class AFallThatIsNotAFailureIsStillSaidOutLoud(unittest.TestCase):
    """Parent 2026-12-11 07:01: "مخرجاته تروح مع كل رفعة، ولو فيه سطر EMPTIER جديد ... تقولّه لى بالاسم"."""

    def test_the_report_carries_present_and_non_null_for_every_field(self):
        rc, _ = run([{'a': 1, 'b': None}], [{'a': 2, 'b': None}], '--report', '/tmp/_r1.json')
        d = json.load(open('/tmp/_r1.json', encoding='utf-8'))
        self.assertEqual(d['fields']['b']['present'], [1, 1])
        self.assertEqual(d['fields']['b']['non_null'], [0, 0])
        self.assertEqual(d['rows'], {'previous': 1, 'current': 1})

    def test_a_first_time_emptier_field_is_new_and_a_repeat_is_standing(self):
        prev_rows = [{'m': 'x'}, {'m': 'y'}]
        now_rows = [{'m': 'x'}, {'m': None}]
        run(prev_rows, now_rows, '--report', '/tmp/_r2.json')
        first = json.load(open('/tmp/_r2.json', encoding='utf-8'))
        self.assertEqual(first['emptier_new'], ['m'])
        self.assertEqual(first['emptier_standing'], [])
        run(prev_rows, now_rows, '--report', '/tmp/_r3.json', '--previous-report', '/tmp/_r2.json')
        second = json.load(open('/tmp/_r3.json', encoding='utf-8'))
        self.assertEqual(second['emptier_new'], [])
        self.assertEqual(second['emptier_standing'], ['m'])

    def test_a_shrinking_absence_that_is_not_gone_is_cured_not_fewer(self):
        # the 2026-12-11 shape: stadium_ar_absent 205 -> 125 while stadium_ar non-null rose
        prev_rows = [{'stadium_ar': None, 'stadium_ar_absent': True},
                     {'stadium_ar': None, 'stadium_ar_absent': True},
                     {'stadium_ar': 'X'}]
        now_rows = [{'stadium_ar': 'Y'}, {'stadium_ar': None, 'stadium_ar_absent': True}, {'stadium_ar': 'X'}]
        rc, out = run(prev_rows, now_rows, '--report', '/tmp/_r5.json')
        d = json.load(open('/tmp/_r5.json', encoding='utf-8'))
        self.assertEqual(rc, 0)
        self.assertIn('CURED', out)
        self.assertNotIn('FEWER', out)
        self.assertEqual(d['cured'], ['stadium_ar_absent'])
        self.assertEqual(d['fewer'], [])

    def test_a_cured_absence_is_reported_but_never_lost(self):
        # stadium_ar arrives, so its absence marker goes: the file working, not a field dying
        prev_rows = [{'stadium_ar': None, 'stadium_ar_absent': True}, {'stadium_ar': 'X'}]
        now_rows = [{'stadium_ar': 'Y'}, {'stadium_ar': 'X'}]
        rc, out = run(prev_rows, now_rows, '--report', '/tmp/_r4.json')
        d = json.load(open('/tmp/_r4.json', encoding='utf-8'))
        self.assertEqual(rc, 0)
        self.assertEqual(d['gone'], [])
        self.assertEqual(d['cured'], ['stadium_ar_absent'])
        # it is still literally emptier - the count is recorded - but it is named as cured, not as a new alarm
        self.assertEqual(d['emptier'], ['stadium_ar_absent'])
        self.assertEqual(d['emptier_new'], [])


class AFieldEmptyOnMostOfItsRowsIsSaidEveryTime(unittest.TestCase):
    """Parent 2026-12-11 07:02: "non-null أقل من نص present يبقى سطر THIN بيتطبع دايماً، مش محتاج مقارنة"."""

    def test_a_standing_gap_is_printed_even_when_nothing_changed(self):
        rows = [{'kickoff_source': 'u'}, {'kickoff_source': None}, {'kickoff_source': None}, {'kickoff_source': None}]
        rc, out = run(rows, rows, '--report', '/tmp/_r6.json')
        self.assertEqual(rc, 0)
        self.assertIn('THIN', out)
        self.assertIn('kickoff_source', out)
        self.assertIn('75% empty', out)
        self.assertEqual(json.load(open('/tmp/_r6.json', encoding='utf-8'))['thin'], ['kickoff_source'])

    def test_exactly_half_is_not_thin(self):
        rows = [{'m': 'u'}, {'m': 'u'}, {'m': None}, {'m': None}]
        rc, out = run(rows, rows)
        self.assertNotIn('THIN', out)

    def test_a_healthy_field_is_not_thin(self):
        rows = [{'m': 'u'}, {'m': 'u'}, {'m': 'u'}, {'m': None}]
        self.assertNotIn('THIN', run(rows, rows)[1])


class ThinIsForFieldsThatShouldBeFull(unittest.TestCase):
    """Parent 2026-12-11 07:03: "حقل بيتكتب على نوع واحد من الصفوف مش «ناقص»، هو حقل متخصص" - THIN at 80%+ of rows."""

    def test_a_specialised_field_is_not_thin(self):
        rows = [{'m': None} for _ in range(4)] + [{'other': 1} for _ in range(6)]
        rc, out = run(rows, rows)
        self.assertNotIn('THIN', out)

    def test_a_field_on_every_row_and_43_percent_full_is_thin(self):
        rows = [{'kickoff_source': 'u'} for _ in range(3)] + [{'kickoff_source': None} for _ in range(7)]
        rc, out = run(rows, rows)
        self.assertIn('THIN', out)
        self.assertIn('70% empty', out)
