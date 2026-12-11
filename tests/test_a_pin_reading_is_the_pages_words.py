"""The value a pin carries is what its page said, never what we decided.

Measured 2026-12-11: 19 served rows published `unrecorded` while carrying a page and the time it was read on the row
itself, because `reading_states_the_time` only looked at `kickoff_sources` and a pin records its evidence in
`kickoff_evidence`. The fix is not "fill the value in": a `value_utc` copied from the kickoff we pinned would make the
row cite itself, and the state exists to say a page states the time this row publishes.

So the value is read off the page's own sentence (`says`/`quote`) - a clock, a zone and a date, or nothing - and the
row keeps `unrecorded` with the reason written when the sentence does not name one. A sentence that states the same
moment twice ("17:00 بتوقيت القاهرة (15:00 UTC)") is read by the pair the page wrote together, because taking the
first clock with the second clock's zone invents a third time.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import kickoff_policy as kp  # noqa: E402

NOW = dt.datetime(2026, 12, 11, 0, 0, 0, tzinfo=dt.timezone.utc)


def a_row(kickoff='2026-12-12T16:15:00Z', date='2026-12-12', home=9847, away=6379):
    return {'match_key': '%s|%s|ys:%d|ys:%d' % (date, kickoff[11:16], home, away), 'date': date,
            'kickoff_utc': kickoff, 'home_team_id': home, 'away_team_id': away}


def a_pin(says=None, quote=None, read_at='2026-12-10T16:41:59Z', kickoff='2026-12-12T16:15:00Z',
          date='2026-12-12', home=9847, away=6379, **extra):
    ev = {'source_url': 'https://www.ouest-france.fr/sport/football/ligue-1/calendrier-resultats/',
          'read_at_utc': read_at}
    if says:
        ev['says'] = says
    if quote:
        ev['quote'] = quote
    pin = {'home_team_id': home, 'away_team_id': away, 'date': date, 'kickoff_utc': kickoff,
           'note_ar': 'الموعد من صفحة النادي', 'evidence': ev}
    pin.update(extra)
    return pin


def settle(row, pin, pins=None):
    rows = [dict(row)]
    kp.apply(rows, slots={}, pins=pins or {'corrections': [pin]}, now=NOW)
    return kp.finalise_row(rows[0])


class ThePageSetsTheValue(unittest.TestCase):
    def test_a_sentence_that_states_the_published_time_makes_the_row_recorded(self):
        r = settle(a_row(), a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15 (Europe/Paris)'))
        self.assertEqual(r['kickoff_state'], 'recorded')
        self.assertEqual(r['kickoff_evidence']['value_utc'], '2026-12-12T16:15:00Z')

    def test_the_sentence_the_value_was_read_off_is_written_beside_it(self):
        r = settle(a_row(), a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15 (Europe/Paris)'))
        self.assertIn('17:15', r['kickoff_evidence']['value_from'])

    def test_a_utc_sentence_is_read_as_written(self):
        r = settle(a_row(kickoff='2026-12-14T15:00:00Z', date='2026-12-14', home=585662, away=103017),
                   a_pin(kickoff='2026-12-14T15:00:00Z', date='2026-12-14', home=585662, away=103017,
                         says='FotMob 5996784: 2026-12-14 15:00 UTC'))
        self.assertEqual(r['kickoff_state'], 'recorded')

    def test_a_sentence_that_states_the_moment_twice_is_paired_by_the_zone_beside_each_clock(self):
        """'17:00 بتوقيت القاهرة (15:00 UTC)' is one moment written twice. Reading 17:00 with the only zone token in
        the sentence gives 17:00Z - a third time nobody wrote - and the row would publish `unrecorded` over a page
        that states the time it publishes."""
        r = settle(a_row(kickoff='2026-12-14T15:00:00Z', date='2026-12-14', home=585662, away=103017),
                   a_pin(kickoff='2026-12-14T15:00:00Z', date='2026-12-14', home=585662, away=103017,
                         says='الصح 2026-12-14 17:00 بتوقيت القاهرة (15:00 UTC)'))
        self.assertEqual(r['kickoff_evidence']['value_utc'], '2026-12-14T15:00:00Z')
        self.assertEqual(r['kickoff_state'], 'recorded')


class NoSentenceNoValue(unittest.TestCase):
    def test_a_sentence_with_no_date_leaves_the_row_unrecorded_and_says_why(self):
        r = settle(a_row(), a_pin(quote='El Real Ávila CF recibirá al Real Madrid'))
        self.assertEqual(r['kickoff_state'], 'unrecorded')
        self.assertNotIn('value_utc', r['kickoff_evidence'])
        self.assertIn('no date', r['kickoff_evidence']['value_unread'])

    def test_a_sentence_with_no_zone_leaves_the_row_unrecorded(self):
        r = settle(a_row(), a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15'))
        self.assertEqual(r['kickoff_state'], 'unrecorded')
        self.assertIn('no zone', r['kickoff_evidence']['value_unread'])

    def test_a_page_that_states_another_time_does_not_make_the_row_recorded(self):
        r = settle(a_row(), a_pin(says='PSG / Paris FC, 2026-12-12 at 19:15 (Europe/Paris)'))
        self.assertEqual(r['kickoff_state'], 'unrecorded')
        self.assertNotEqual(r['kickoff_evidence']['value_utc'], r['kickoff_utc'])

    def test_a_pin_with_no_read_time_is_not_a_reading(self):
        r = settle(a_row(), a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15 (Europe/Paris)', read_at=None))
        self.assertEqual(r['kickoff_state'], 'unrecorded')


class ThePinIsNotRewritten(unittest.TestCase):
    def test_the_pin_file_object_does_not_gain_the_value(self):
        pin = a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15 (Europe/Paris)')
        settle(a_row(), pin)
        self.assertNotIn('value_utc', pin['evidence'])


class APinDateThatDisagreesIsWrittenNotSettled(unittest.TestCase):
    def test_the_row_names_the_disagreement_and_keeps_its_time(self):
        pin = a_pin(says='El Real Ávila CF, 2026-12-17 at 21:00 (Europe/Madrid)',
                    kickoff='2026-12-17T20:00:00Z', date='2026-12-15', home=189689, away=8633,
                    date_window=['2026-12-15', '2026-12-17'])
        row = a_row(kickoff='2026-12-17T20:00:00Z', date='2026-12-17', home=189689, away=8633)
        rows = [dict(row)]
        counts = kp.apply(rows, slots={}, pins={'corrections': [pin]}, now=NOW)
        kp.finalise_row(rows[0])
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-17T20:00:00Z')
        self.assertEqual(counts['pin_date_disagrees'], 1)
        self.assertEqual(rows[0]['pin_date_disagrees']['pin_date'], '2026-12-15')
        self.assertIn('needs a fresh read', rows[0]['pin_date_disagrees']['rule'])

    def test_a_pin_whose_date_agrees_records_nothing(self):
        pin = a_pin(says='PSG / Paris FC, 2026-12-12 at 17:15 (Europe/Paris)')
        rows = [dict(a_row())]
        counts = kp.apply(rows, slots={}, pins={'corrections': [pin]}, now=NOW)
        self.assertEqual(counts['pin_date_disagrees'], 0)
        self.assertNotIn('pin_date_disagrees', rows[0])


if __name__ == '__main__':
    unittest.main()
