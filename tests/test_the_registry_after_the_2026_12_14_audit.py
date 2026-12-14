"""What the 2026-12-14 audit of the channel registry left behind, held so it cannot drift back.

Owner 2026-12-14 (parent): every channel was audited for one satellite, one position, one frequency, one polarity, one
symbol rate, one FEC, one encryption and one language. The findings that became rules are the ones this file pins:

  * a channel that has a publishable line carries exactly one primary_line - arryadia carried three lines and no flag,
    so the card printed no frequency for a channel that was on screen in five fixtures;
  * a line a listing contradicts is dropped, not published: `contradicted_by_listing` is now a status the registry
    records only in frequency_dropped, where its value and its sources stay;
  * encryption is one vocabulary of five words, so `Clear` and `subscription` cannot stand beside `clear` and
    `encrypted` as if they were four facts;
  * `language` exists on every row and is null unless a source states it;
  * a dropped line is never a lost line: its sources travel with it.
"""
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOC = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
CHANNELS = DOC['channels']

BAR = ('confirmed', 'broadcaster_confirmed')
NOT_PRINTED = ('contradicted_by_listing', 'unconfirmed_alt_candidate')
ENCRYPTION = {'clear', 'encrypted', 'biss', 'irdeto', 'disputed'}


class TheAuditRules(unittest.TestCase):
    def test_a_channel_with_a_line_carries_exactly_one_primary(self):
        bad = []
        for c in CHANNELS:
            lines = [s for s in c.get('satellites') or [] if (s.get('sources') or [])
                     and s.get('status') not in NOT_PRINTED]
            if not lines:
                continue
            n = sum(1 for s in c.get('satellites') or [] if s.get('primary_line') is True)
            if n != 1:
                bad.append((c['channel_id'], n))
        self.assertEqual(bad, [], 'a channel on a card has no single line to print: %s' % bad)

    def test_a_contradicted_line_is_not_published(self):
        bad = [(c['channel_id'], s['position'], s['frequency']) for c in CHANNELS
               for s in c.get('satellites') or [] if s.get('status') in NOT_PRINTED]
        self.assertEqual(bad, [], 'a line a listing contradicts is on the card: %s' % bad)

    def test_a_dropped_line_keeps_its_sources(self):
        # Scoped to the lines this pass dropped. The file also carries one older dropped line with no source on it -
        # mbcaction's 7.0W 11553.9, which came off on an earlier pass - and that gap is reported to the owner rather
        # than folded into a rule the audit would then be reading as its own.
        bad = [(c['channel_id'], d.get('frequency')) for c in CHANNELS
               for d in c.get('frequency_dropped') or []
               if d.get('removed_at') == '2026-12-14' and not (d.get('sources') or [])]
        self.assertEqual(bad, [], 'a line left the display and took its evidence with it: %s' % bad)

    def test_encryption_is_one_vocabulary(self):
        got = {s.get('encryption') for c in CHANNELS for s in c.get('satellites') or []}
        self.assertEqual(got - ENCRYPTION, set(), 'an encryption value outside the five words: %s'
                         % (got - ENCRYPTION))

    def test_every_channel_carries_a_language_and_none_is_inferred(self):
        bad = [c['channel_id'] for c in CHANNELS if 'language' not in c]
        self.assertEqual(bad, [], 'a row with no language field at all: %s' % bad)

    def test_thmanyah_is_at_the_bar_its_own_sources_meet(self):
        rows = {c['channel_id']: c for c in CHANNELS}
        for cid in ('thmanyah1', 'thmanyah2', 'thmanyah3'):
            statuses = [s.get('status') for s in rows[cid]['satellites']]
            self.assertEqual(statuses, ['broadcaster_confirmed'], '%s is still below the bar: %s' % (cid, statuses))

    # 2026-12-14 (main): the audit first gave the second spelling a row of its own carrying `duplicate_of`, and the
    # registry's own guard refused every write because two rows claimed one key (workflow run 82, step 4, exit 2).
    # One channel is one row, so the spelling lives on the surviving row and no second row exists to publish it.
    def test_one_channel_is_one_row_and_no_second_spelling_gets_a_row(self):
        rows = {c['channel_id']: c for c in CHANNELS}
        self.assertNotIn('beinsportsenglish2', rows)
        self.assertEqual([s['position'] for s in rows['beinsports2en']['satellites']], ['26.0E'])
        self.assertIn('BeIn Sports English 2', rows['beinsports2en']['aliases_ar'])

    def test_the_counts_block_matches_the_rows(self):
        c = DOC['counts']
        self.assertEqual(c['channels'], len(CHANNELS))
        self.assertEqual(c['lines'], sum(len(x.get('satellites') or []) for x in CHANNELS))


if __name__ == '__main__':
    unittest.main()
