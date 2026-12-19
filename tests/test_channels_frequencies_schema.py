"""The served channel registry: every row says what it is, and every line says where it came from.

Owner 2026-12-07: the registry now carries one line per satellite, each with its own recorded sources, merged with
the platform and terrestrial fields the card needs. Two rules hold it together: a line reaches a card only when a
source recorded it, and a disagreement is never collapsed into one value.
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
CHANNELS = DOC['channels']
# Owner 2026-12-12 (parent): `discovered` is the fourth kind, and it means what it says - the guide listed the
# channel and the registry cannot say what it is. It is not `tv` (which would claim it is television) and it is
# not null (which would hide the channel). A discovered row is the only non-app row allowed a `platform`, and
# that platform is always the word `unknown`, so the value states the gap instead of standing in for a fact.
# Owner 2026-12-13 (parent): `both` is the fifth kind and it is the honest one for a channel that is received on the
# ground and carried on a satellite at the same time. Three real channels are exactly that, and the old rule refused
# the file for saying so, which kept the hourly lane red from 2026-12-12 18:17. A kind that forbids a fact is not a
# guard, it is a constraint.
KINDS = {'tv', 'satellite', 'app', 'terrestrial', 'both', 'discovered'}
# 2026-12-15 (parent): this set is a snapshot of the satellites recorded so far, not a statement about which
# satellites carry these channels. `0.8W` holds Digi Sport 1-4, MTV Urheilu and Nova Sport 6, `19.2E` holds DAZN
# Germany, `16.0E` holds Tring and SuperSport, `30.0W` holds Sport TV, `39.0E` Hellas Sat, `52.5E` Turkmenistan
# Sport - the channels on his competitions. Refusing the position refuses the data that makes the card useful,
# so the nine were added the round a source named a real channel on each of them.
POSITIONS = {'26.0E', '25.5E', '13.0E', '7.0W', '7.3W', '8.0W', '42.0E',
             '0.8W', '19.2E', '39.0E', '16.0E', '52.5E', '21.6E', '30.0W', '5.0W', '36.0E'}
LINE_FIELDS = ('satellite', 'position', 'frequency', 'polarity', 'symbol_rate', 'fec', 'system',
               'encryption', 'sources', 'status')


class Registry(unittest.TestCase):
    def test_every_channel_says_what_it_is(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS if c.get('kind') not in KINDS], [])

    def test_only_a_platform_carries_a_service_name(self):
        # an app carries the platform it runs on; a discovered row carries the word `unknown` and nothing else.
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if bool(c.get('platform')) != (c.get('kind') in ('app', 'discovered'))], [])

    def test_a_discovered_row_says_unknown_and_never_a_platform(self):
        """Owner 2026-12-12 (parent): the fourth kind may carry a platform field, and the only value it may hold
        is `unknown`. A discovered row that named a platform would be claiming a fact the listing never gave."""
        bad = [c['channel_ar'] for c in CHANNELS
               if c.get('kind') == 'discovered' and c.get('platform') != 'unknown']
        self.assertEqual(bad, [], 'a discovered row named a platform instead of unknown: %s' % bad)

    def test_a_discovered_row_carries_no_frequency_and_no_verification(self):
        """A listing is not a verification: a discovered row has no satellite line and no source count."""
        bad = [c['channel_ar'] for c in CHANNELS
               if c.get('kind') == 'discovered' and (c.get('satellites') or c.get('source_count'))]
        self.assertEqual(bad, [], 'a discovered row claims evidence it does not have: %s' % bad)

    def test_the_builder_never_gives_a_discovered_row_evidence(self):
        """A discovered row is a listing, not a verification. The hourly builder matched these rows against the
        KingOfSat directory and handed each one a source_count, so the file it wrote claimed evidence for 207 rows and
        the post-write suite refused it - the first run that ever got past the pre-write guard, 2026-12-13 02:04. The
        rule is applied in the builder now, and this pins it there rather than only on the file it wrote."""
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import build_kingofsat_channels as BK  # noqa: PLC0415 - the builder under test
        ours = {'channels': [dict(c) for c in CHANNELS]}
        side = {'our_channels': [{'channel_id': c['channel_id'], 'source_count': 2, 'entries': []}
                                 for c in ours['channels']]}
        out = BK.annotate(ours, side)
        bad = [c['channel_ar'] for c in out['channels']
               if c.get('kind') == 'discovered' and (c.get('satellites') or c.get('source_count'))]
        self.assertEqual(bad, [], 'the builder gave a discovered row evidence: %s' % bad[:5])

    def test_an_app_carries_no_frequency(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if c.get('kind') == 'app' and c.get('satellites')], [])

    def test_a_terrestrial_channel_carries_no_frequency(self):
        # a channel with no line at all is terrestrial; the moment it gains one it is `both`, not terrestrial.
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if c.get('kind') == 'terrestrial' and c.get('satellites')], [])

    def test_a_both_channel_carries_a_sourced_line(self):
        """Owner 2026-12-13 (parent): `both` means received on the ground and carried on a satellite. The line is
        what makes the second half of that claim, so a `both` row with no line would be a claim with nothing behind
        it, and every line it does carry has to name its source and when that source was read."""
        both = [c for c in CHANNELS if c.get('kind') == 'both']
        self.assertTrue(both, 'no channel is marked both: the three that are have lost their kind')
        bad = [c['channel_ar'] for c in both
               if not c.get('satellites')
               or any(not s.get('sources') and not s.get('no_source_reason') for s in c['satellites'])
               or any(not (x.get('url') or x.get('what')) or not x.get('read_at_utc')
                      for s in c['satellites'] for x in s.get('sources') or [] if isinstance(x, dict))
               or any(isinstance(x, str) and not x.strip()
                      for s in c['satellites'] for x in s.get('sources') or [])]
        self.assertEqual(bad, [], 'a both row carries a line with no named source or no read time: %s' % bad)

    def test_the_kind_is_derived_from_the_row_not_typed(self):
        """A hand-written kind goes stale the moment a line is added. This is the rule, applied to the served file:
        the kind on every row is the one the row's own content supports."""
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import channel_kind  # noqa: PLC0415 - the one place the rule lives
        wrong = [(c.get('channel_ar'), c.get('kind'), channel_kind.kind_for(c))
                 for c in CHANNELS if channel_kind.kind_for(c) != c.get('kind')]
        self.assertEqual(wrong, [], 'rows whose kind is not what their content says: %s' % wrong)

    def test_a_satellite_has_one_spelling(self):
        # The card groups by satellite: two spellings of one spacecraft would become two sections.
        # 2026-12-13: `Arabsat Badr 4` is gone from this list because it is gone from the data, correctly. Commit
        # 61774e43 corrected four lines that named it: Badr 4 sits at 34.4E (KingOfSat) / 34.5E (LyngSat) and carries
        # no channel, so each of those lines now names the spacecraft the broadcaster's own page gives. The four
        # notes that say so are still in the file; only the spelling set was stale.
        # 2026-12-16 (parent 11:53 Cairo): ONE direction. Every spacecraft the FILE names must be in this roster, so
        # a new spelling still fails here. The roster may be larger than the file: it names the spacecraft the
        # thirteen-position read brought in before the lane has rebuilt the file, and a test that also demanded the
        # file carry every roster name locked the lane - the roster could not go in until the file had them, and the
        # file could not be rebuilt because this test ran before the rebuild. Measured on n123 (68eb9033): step 3
        # failed on this assertion and step 4, the rebuild, was skipped.
        roster = set(['Arabsat Badr 8', "Es'hail-1", "Es'hail-2",
                                 # 2026-12-13: `Eutelsat 8 West A` is gone from this list for the same reason
                                 # `Arabsat Badr 4` went on the same day (61774e43): no line in the data names it any
                                 # more, so it is the roster here that was stale, not the file. Every remaining name
                                 # still has one spelling, which is the rule this test is for.
                                 # 2026-12-14: `Turksat 4A` is gone for the same reason as the two names above - the
                                 # line that named it (beIN Sports 1 Turkey 12073 V) came off the display on an
                                 # earlier pass and lives in frequency_dropped now. Every remaining name still has
                                 # one spelling, which is the rule this test is for.
                                 'Eutelsat 7 West A', 'Eutelsat 8 West B', 'Hot Bird 13F',
                                 'Nilesat 201', 'Turksat 5B',
                                 # 2026-12-15 (parent): the nine positions added to POSITIONS brought their own
                                 # spacecraft, each named as the source that carries the channel names it. One
                                 # spelling each, which is the rule this test is for.
                                 'Thor 6', 'Astra 1P', 'Hellas Sat 3', 'Al Yah 1', 'Hot Bird 13G', 'Türksat 4A',
                                 # 2026-12-18 (parent 05:31 EET): `Astra 1N`, named by one line the directory gives as
                                 # `skysportaustria5 [{'position': '19.2E', 'satellite': 'Astra 1N', 'frequency':
                                 # 12383.2, 'polarity': 'H'}]` - 19.2E is where Astra 1N sits, and 12,383.2 MHz H
                                 # is inside the Ku band the file covers, so the line is consistent and it is the
                                 # roster that is short. Run 50216604396, step 4, refused to push on it.
                                 'Astra 1N',
                                 # 2026-12-15: these two were already in the file and missing from this roster, which
                                 # is what this test was failing on before this round touched anything.
                                 'Eutelsat 16D', 'Hispasat 30W-5',
                                 # 2026-12-16 (parent): the thirteen-position read brought two more spacecraft, each
                                 # with the line that names it: `Hellas Sat 4 35` carries SuperSport 3 and SuperSport 4,
                                 # and `Thor 7 24` carries Sport 2 HD HUN. No other name appeared and no name went
                                 # missing - `in file not in roster` was exactly these two, and the roster had none
                                 # the file did not carry. One spelling each, which is the rule this test is for.
                                 'Hellas Sat 4', 'Thor 7',
                                 # 2026-12-19 (parent 06:26 EET): `Thor 5`. pipeline/kingofsat_channels.json
                                 # (read 2026-12-19T03:05:08Z) carries 230 rows on Thor 5 at 0.8W, and one of
                                 # them is a channel of ours: M4 Sport on Thor 5 13, 12188.2 V. The name is
                                 # the same shape as `Thor 7 24` and `Thor 6 36`, which are already here, so
                                 # it is the roster that was short - run 50440825492, step 4, refused to push
                                 # on it: "a spacecraft in the file is not in the roster: ['Thor 5']".
                                 'Thor 5'])
        in_file = {s['satellite'] for c in CHANNELS for s in c.get('satellites') or []}
        self.assertEqual(sorted(in_file - roster), [],
                         'a spacecraft in the file is not in the roster: %s' % sorted(in_file - roster))

    def test_a_channel_has_one_name(self):
        # A null is not a name: three channels read from the 26E directory on 2026-12-11 carry no Arabic name
        # there, and the owner's rule is that the field stays empty rather than guessed. The uniqueness rule is
        # unchanged for every name that exists - two channels may still not share one Arabic name.
        names = [c['channel_ar'] for c in CHANNELS if c.get('channel_ar')]
        self.assertEqual(len(names), len(set(names)))

    def test_every_channel_id_is_unique(self):
        ids = [c['channel_id'] for c in CHANNELS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_position_is_one_of_the_recorded_slots(self):
        bad = [(c['channel_ar'], s['position']) for c in CHANNELS for s in c.get('satellites') or []
               if s.get('position') not in POSITIONS]
        self.assertEqual(bad, [])

    def test_a_named_spacecraft_carries_its_own_position(self):
        # 7.0W is Nilesat 201, 7.3W is Eutelsat 7 West A: two spacecraft on one dish. A line that names one of them
        # must carry that spacecraft's own position, or the card shows a satellite at the wrong slot.
        slots = [('eutelsat 7 west a', '7.3W'), ('nilesat', '7.0W'), ('eutelsat 8 west', '8.0W'),
                 ('badr', '26.0E'), ("es'hail-1", '25.5E'), ("es'hail-2", '26.0E'),
                 ('hot bird', '13.0E'), ('turksat', '42.0E')]
        bad = []
        for c in CHANNELS:
            for s in c.get('satellites') or []:
                name = (s.get('satellite') or '').lower()
                for word, slot in slots:
                    if word in name and s.get('position') != slot:
                        bad.append((c['channel_ar'], s['satellite'], s['position']))
        self.assertEqual(bad, [])

    def test_every_line_carries_the_whole_shape(self):
        bad = [(c['channel_ar'], k) for c in CHANNELS for s in c.get('satellites') or []
               for k in LINE_FIELDS if k not in s and not (k == 'sources' and s.get('no_source_reason'))]
        self.assertEqual(bad, [])

    def test_a_recorded_line_has_a_source_or_an_attribution_and_an_open_one_has_neither(self):
        # A filename is not a source: a line carried from the corrected ledger says so in attributed_to and leaves
        # sources for the sources themselves.
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if s['status'] == 'recorded'
                          and not (s.get('sources') or s.get('attributed_to') or s.get('no_source_reason'))], [])
        # 2026-12-13 (parent): an open alternative may cite the source that refutes it, but not through `sources`.
        # `sources` says "this transponder carries the channel"; on a row we are not standing behind, that is a claim
        # we do not make. `disputed_by` says "this source says it does not", and that is the one an open row may
        # carry. So the rule is not weaker: it now names the field that was hiding the difference.
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if s['status'] == 'open_alternative' and (s.get('sources') or s.get('attributed_to'))], [])
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if s.get('disputed_by') and not isinstance(s['disputed_by'], list)], [])
        self.assertEqual([s for c in CHANNELS for s in c.get('satellites') or []
                          if any((x.get('url', '') if isinstance(x, dict) else x).endswith('.json')
                                 for x in s.get('sources') or [])], [])

    def test_a_line_says_whether_this_round_verified_it(self):
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if not isinstance(s.get('verified_in_round'), bool)], [])
        # 2026-12-07: a line can cite the source that lists its transponder and still not be verified this round -
        # that is exactly what the four single-source channels are - so an unverified line is required to say what
        # it rests on, not to be silent about it. What stays forbidden is an unverified line with no source and no
        # attribution at all, which would be a number nobody stands behind.
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if s['verified_in_round'] is False
                          and not (s.get('sources') or s.get('attributed_to') or s.get('disputed_by')
                                   or s.get('no_source_reason'))], [])
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if s['verified_in_round'] is True and s['status'] == 'recorded'
                          and not s.get('sources')], [])
        self.assertEqual([(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                          if not s.get('system')], [])

    def test_no_verification_only_listing_is_cited_anywhere(self):
        # 2026-12-14 (parent): the rule was never "hide a frequency the card prints", it was "never present a listing
        # as if it were proof". A line the live-feed card gave us may say so, and it must say so in the fields that
        # name it: `freq_source: card`, `verified_in_round: False`, and a position this registry tracks. The
        # exception is exactly that shape - a line that cites the listing without all three still fails, and the
        # strings may not appear anywhere else in the served file.
        CARD_FIELDS = ('freq_source', 'verified_in_round', 'sources')

        def without_card_lines(node):
            if isinstance(node, dict):
                if (node.get('freq_source') == 'card' and node.get('verified_in_round') is False
                        and node.get('position') in POSITIONS):
                    return {k: v for k, v in node.items() if k not in CARD_FIELDS}
                return {k: without_card_lines(v) for k, v in node.items()}
            if isinstance(node, list):
                return [without_card_lines(v) for v in node]
            return node

        text = json.dumps(without_card_lines(DOC), ensure_ascii=False).lower()
        self.assertNotIn('live-feed', text)
        self.assertNotIn('liveonsat', text)

    def test_a_conflict_keeps_both_values(self):
        # the ids are a numbering, not a fixture: a new disagreement takes the next number, and what this guards
        # is that every entry keeps both values and that no number is used twice or skipped.
        ids = [c['id'] for c in DOC.get('conflicts') or []]
        self.assertEqual(ids, ['C%d' % n for n in range(1, len(ids) + 1)])
        self.assertEqual([c['id'] for c in DOC['conflicts'] if len(c['values']) != 2], [])

    def test_the_counts_block_describes_the_file(self):
        # 2026-12-14 (main): this counts the block `build_kingofsat_channels.recount` rewrites, so before the write it
        # measures the file the run is about to repair. The lane sets LANE_PHASE=before_write for its pre-write step;
        # the same test runs for real after the write, in the push gate, where it judges the output.
        if os.environ.get('LANE_PHASE') == 'before_write':
            self.skipTest('the counts block is rewritten by the builder: this test runs after the write')
        c = DOC['counts']
        self.assertEqual(c['channels'], len(CHANNELS))
        self.assertEqual(c['lines'], sum(len(x.get('satellites') or []) for x in CHANNELS))
        self.assertEqual(c['with_frequency'], sum(1 for x in CHANNELS if x.get('satellites')))
        self.assertEqual(c['app_only'], sum(1 for x in CHANNELS if x.get('app_only')))
        self.assertEqual(c['terrestrial'], sum(1 for x in CHANNELS if x.get('kind') == 'terrestrial'))
        self.assertEqual(c.get('both'), sum(1 for x in CHANNELS if x.get('kind') == 'both'))


class TheFourChannelsBuiltFromTheDirectory(unittest.TestCase):
    """beIN Xtra 4-7 had a name and no line, while the KingOfSat directory this repo
    already holds lists each of them on two transponders. The lines are built from that directory, not from a read in
    this cycle, so every one of them says verified_in_round false and names the directory it came from."""

    IDS = ('beinsportsxtra4', 'beinsportsxtra5', 'beinsportsxtra6', 'beinsportsxtra7')

    def rows(self):
        return {c['channel_id']: c for c in CHANNELS if c['channel_id'] in self.IDS}

    def test_each_channel_carries_both_transponders(self):
        got = {k: sorted(s['position'] for s in v.get('satellites') or []) for k, v in self.rows().items()}
        want = {k: (['26.0E', '7.3W'] if k == 'beinsportsxtra4' else ['26.0E', '8.0W']) for k in self.IDS}
        self.assertEqual(got, want)

    def test_no_line_claims_a_read_this_cycle(self):
        bad = [(c['channel_id'], s['position']) for c in self.rows().values() for s in c['satellites']
               if s.get('verified_in_round') is not False]
        self.assertEqual(bad, [])

    def test_every_line_names_the_directory_it_came_from(self):
        bad = [(c['channel_id'], s['position']) for c in self.rows().values() for s in c['satellites']
               if not any('kingofsat' in x.lower() for x in s.get('sources') or [])]
        self.assertEqual(bad, [])

    def test_the_clear_line_and_the_encrypted_line_are_not_swapped(self):
        # beIN Xtra 7 is clear on 8.0W 11012.8 H and encrypted on 26.0E 10850 V. A viewer sent to look for a key on a
        # clear channel is worse off than one told nothing, so the two lines are pinned apart by position.
        xtra7 = self.rows()['beinsportsxtra7']['satellites']
        self.assertEqual({s['position']: s['encryption'] for s in xtra7},
                         {'8.0W': 'clear', '26.0E': 'encrypted'})

    def test_a_channel_with_no_line_anywhere_still_says_so(self):
        # 2026-12-14 (parent, audit): beinsports2en was this assertion's subject until the audit gave it the line
        # beIN's own page names it on. The convention it guards has not changed, so the subject moves to the two
        # channels the same audit took off display: a row with no line says so in its own words, instead of looking
        # like a row whose line somebody forgot.
        # 2026-12-15 (main): beIN Xtra 8 and 9 were this assertion's subject while the audit held them off display.
        # The KingOfSat directory names both (`beIN Sports Xtra 8` / `9`) on two transponders each, so they carry
        # whole lines now and the convention is asserted on the row that still carries it. The rule is unchanged: a
        # row with no line says so in its own words instead of looking like a row whose line somebody forgot.
        c = [x for x in CHANNELS if x['channel_id'] == 'skysportsarena'][0]
        self.assertEqual(c.get('satellites'), [])
        self.assertTrue(c.get('line_not_recorded'))
        en = [c for c in CHANNELS if c['channel_id'] == 'beinsports2en'][0]
        self.assertEqual([s['position'] for s in en['satellites']], ['26.0E'])
        self.assertNotIn('line_not_recorded', en)


    # 2026-12-14 (main): a line the directory has no row for cannot cite a source, and inventing one is worse than
    # saying so. It carries `no_source_reason` in measured words instead - the position, the frequency and the
    # tolerance the search used - and a line with neither a source nor that reason still fails.
    def test_a_line_without_a_source_must_say_why_in_measured_words(self):
        def sourced_or_explained(line):
            return bool(line.get('sources')) or bool(str(line.get('no_source_reason') or '').strip())
        self.assertTrue(sourced_or_explained({'sources': [{'name': 'KingOfSat'}]}))
        self.assertTrue(sourced_or_explained({'no_source_reason':
                                              'no row in the KingOfSat directory at 7.3W within 1.0 MHz of '
                                              '11553.9 V'}))
        self.assertFalse(sourced_or_explained({}))
        self.assertFalse(sourced_or_explained({'no_source_reason': '   '}))
        vague = [(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                 if s.get('no_source_reason') and len(str(s['no_source_reason']).split()) < 5]
        self.assertEqual(vague, [], 'a reason has to name the position and the frequency: %s' % vague)
        both = [(c['channel_ar'], s['frequency']) for c in CHANNELS for s in c.get('satellites') or []
                if not (s.get('sources') or str(s.get('no_source_reason') or '').strip())]
        self.assertEqual(both, [], 'a line with no source and no reason must not reach the file: %s' % both)


if __name__ == '__main__':
    unittest.main()
