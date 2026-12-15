import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_scorers as M
from build_match_center import counts_as_a_goal  # the one definition of what counts as a goal

PAGE = '''
<div
class="match-event-item has_video  goal  for-team-a">
<object class="video-icon"><a href="https://x.com/beINSPORTS/status/1"><svg></svg></a></object>
<a role="button" tabindex="0" class="t-side team-a comm_pop"
event_name="هدف" event_id="1" status="1"
player_a="محمد أسامة" player_a_image="https://imgs.ysscores.com/player/48/11.png"
player_s="ديوغو دالوت" min="30">
</div>
<div
class="match-event-item    goal  for-team-b">
<a role="button" tabindex="0" class="t-side team-b comm_pop"
event_name="ضربة جزاء" event_id="2" status="1"
player_a="جاك رودوني" player_a_image="https://imgs.ysscores.com/player/48/default.png" min="53">
</div>
<div
class="match-event-item for-team-b">
<a role="button" tabindex="0" class="t-side team-b comm_pop"
event_name="هدف في مرماه" event_id="3" status="1" player_a="ريان أستلي" min="76">
</div>
<div
class="match-event-item    goal-x for-team-a">
<a role="button" tabindex="0" class="t-side team-a comm_pop"
event_name="هدف ملغي" event_id="4" status="7" player_a="بريان مبويمو" min="43">
</div>
<div
class="match-event-item    goal-x for-team-b">
<a role="button" tabindex="0" class="t-side team-b comm_pop"
event_name="ضربة جزاء ضائعة" event_id="5" status="7" player_a="فيدات موريكي" min="16">
</div>
<div
class="match-event-item    goal  for-team-a">
<a role="button" tabindex="0" class="t-side team-a comm_pop"
event_name="هدف" event_id="1" status="1" player_a="محمد أسامة" min="30">
</div>
<div
class="match-event-item for-team-a">
<a role="button" tabindex="0" class="t-side team-a comm_pop"
event_name="تبديل لاعب" event_id="6" status="1" player_a="لوك شاو" min="46">
</div>
'''


def row(scorers, final=(3, 1), ys='123'):
    return {'match_key': 'k', 'ys_match_id': ys, 'final_score': list(final), 'scorers': scorers}


def the_ratchet(measured, recorded):
    """The population may grow and may not shrink. A drop is a failure that names the difference.

    `recorded` is what the published file says it checked when it was built; `measured` is what the tree carries
    now. Growth is a fixture that finished after the build, and the builder writes the number it measured on its
    next run. A drop means rows left the file, and that is the thing this ratchet exists to stop.
    """
    if measured < recorded:
        raise AssertionError('the ratchet measured %d fixture(s) and the file says it checked %d: the population '
                             'went DOWN by %d, and a ratchet may not go down'
                             % (measured, recorded, recorded - measured))
    return measured


class Parser(unittest.TestCase):
    def test_goals_reads_side_minute_type_name_and_assist(self):
        # the disallowed entry is read too, but only when asked for: the default list is the goals that count
        gs = M.goals(PAGE, include_disallowed=True)
        self.assertEqual([(g['side'], g['minute'], g['type'], g['player']) for g in gs],
                         [('home', 30, 'normal', 'محمد أسامة'), ('home', 43, 'disallowed', 'بريان مبويمو'),
                          ('away', 53, 'penalty', 'جاك رودوني'), ('away', 76, 'own', 'ريان أستلي')])

    def test_a_video_link_before_the_event_does_not_hide_the_goal(self):
        gs = [g for g in M.goals(PAGE) if g['minute'] == 30]
        self.assertEqual(len(gs), 1)
        self.assertEqual(gs[0]['assist'], 'ديوغو دالوت')

    def test_the_default_photo_is_not_a_photo(self):
        pen = [g for g in M.goals(PAGE) if g['type'] == 'penalty'][0]
        self.assertIsNone(pen['photo'])

    def test_a_missed_penalty_and_a_substitution_are_not_goals(self):
        # neither the missed penalty nor the substitution is an entry; the disallowed goal is one, and it is only
        # in the list a caller asks for by name
        self.assertEqual(len(M.goals(PAGE)), 3)
        self.assertEqual(len(M.goals(PAGE, include_disallowed=True)), 4)

    def test_a_page_without_goals_returns_nothing(self):
        self.assertEqual(M.goals('<div class="match-event-item start-end-match"></div>'), [])


class Merge(unittest.TestCase):
    def test_a_goal_the_file_lacks_is_added(self):
        new, rep = M.merge_row(row([{'player_name_ar': 'محمد أسامة', 'side': 'home', 'minute': 30,
                                     'type': 'normal', 'state': 'single_source_ysscores'}]), M.goals(PAGE, include_disallowed=True))
        self.assertEqual(rep['added'], 3)          # penalty, own goal and disallowed goal are new
        self.assertEqual(rep['named'], 0)
        self.assertEqual(M.goal_count(new['scorers'], 'home'), 1)

    def test_a_goal_without_a_name_gets_the_page_name(self):
        new, rep = M.merge_row(row([{'player_name_ar': None, 'side': 'away', 'minute': 53, 'type': 'normal',
                                     'state': 'live_ticks_365'}]), M.goals(PAGE, include_disallowed=True))
        pen = [e for e in new['scorers'] if e['minute'] == 53][0]
        self.assertEqual(pen['player_name_ar'], 'جاك رودوني')
        self.assertEqual(pen['state'], 'two_source_agree')
        self.assertEqual(rep['named'], 1)

    def test_the_same_goal_in_another_script_is_not_added_twice(self):
        # the file has the player in Latin, the page in Arabic, at the same minute: one goal, not two
        new, rep = M.merge_row(row([{'player_name_ar': 'Matheus Cunha', 'side': 'home', 'minute': 30,
                                     'type': 'normal', 'state': 'live_ticks_365'}]), M.goals(PAGE, include_disallowed=True))
        self.assertEqual(len([e for e in new['scorers'] if e['side'] == 'home' and e['minute'] == 30]), 1)
        self.assertEqual(rep['added'], 3)

    def test_an_exact_duplicate_is_one_goal(self):
        dup = [{'player_name_ar': 'محمد أسامة', 'side': 'home', 'minute': 30, 'type': 'normal', 'state': 'a'},
               {'player_name_ar': 'محمد أسامة', 'side': 'home', 'minute': 30, 'type': 'normal', 'state': 'b'}]
        self.assertEqual(len(M.dedupe(dup)), 1)

    def test_a_row_that_would_lose_a_goal_is_reported(self):
        # the file has one home goal but the score proves two: a page that only knows one may not thin the row
        sc = [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'}]
        doc = {'rows': [row(sc, (1, 0))]}
        page = ('<div class="match-event-item goal for-team-a"><a event_name="هدف" event_id="9" '
                'player_a="أ" min="10"></div>')
        out, st = M.build(doc, fetch=lambda url: page)
        self.assertEqual(st['refused'], [])               # nothing was lost: one goal in, one goal out
        self.assertEqual([(e['player_name_ar'], e['side'], e['minute']) for e in out['rows'][0]['scorers']],
                         [('أ', 'home', 10)])
        # the page named the same goal the file named, so the row now says so. The old
        # assertion compared the whole dict and pinned a row that could never carry two_source_agree.
        self.assertEqual(out['rows'][0]['scorers'][0]['state'], 'two_source_agree')
        dup = [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
               {'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'}]
        out, st = M.build({'rows': [row(dup, (2, 0))]}, fetch=lambda url: page)
        self.assertEqual(len(st['refused']), 1)           # 2 -> 1 is below the score, so it is held
        # held means held. A list that does not add up to the score is not published at all - the
        # gate's own rule is that a wrong number on the card is worse than an empty row - and the note says why.
        self.assertEqual(out['rows'][0]['scorers'], [])
        self.assertEqual(out['rows'][0]['scorers_state'], 'needs_review')
        self.assertIn('fewer goals than the score', out['rows'][0]['note'])

    def test_a_page_that_lists_more_goals_than_the_score_is_held_too(self):
        # the hole on the other side: a surplus goal was published because the guard only read the lower bound. The
        # served file carried cleopatra-ghazl el mahalla with four home goals against a 3-0.
        sc = [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
              {'player_name_ar': 'ب', 'side': 'home', 'minute': 20, 'type': 'normal'}]
        page = ('<div class="match-event-item goal for-team-a"><a event_name="هدف" event_id="9" '
                'player_a="ج" min="30"></div>')
        out, st = M.build({'rows': [row(sc, (2, 0))]}, fetch=lambda url: page)
        self.assertEqual(len(st['refused']), 1)
        self.assertEqual(out['rows'][0]['scorers'], [])
        self.assertEqual(out['rows'][0]['scorers_state'], 'needs_review')
        self.assertIn('more goals than the score', out['rows'][0]['note'])



class PageAgreesUnderAnotherSpelling(unittest.TestCase):
    """The same goals under two spellings are one list, and a row that already adds up is not merged into a surplus.

    Owner 2026-12-09 02:57 Cairo (parent): ys:8696|ys:9783 carried the FilGoal spellings جياكومو / أوباميانج while
    the page names جاكومو / أوباميانغ. The name match failed, the page's two goals were appended to the two the row
    already had, the gate refused 1-4 against a 1-2, the refusal emptied the row, and the next build filled it from
    FilGoal again: 30 fixtures published and withdrew 95 goals every other build.
    """

    def test_a_page_that_adds_up_does_not_double_a_row_that_also_adds_up(self):
        sc = [{'player_name_ar': 'سيرخيو كاناليس', 'side': 'home', 'minute': 26, 'type': 'normal'},
              {'player_name_ar': 'جياكومو كوالياتا', 'side': 'away', 'minute': 38, 'type': 'normal'},
              {'player_name_ar': 'بيير إميريك أوباميانج', 'side': 'away', 'minute': 47, 'type': 'normal'}]
        page = ('<div class="match-event-item goal for-team-a"><a event_name="هدف" event_id="1" '
                'player_a="سيرخيو كاناليس" min="26"></div>'
                '<div class="match-event-item goal for-team-b"><a event_name="هدف" event_id="2" '
                'player_a="جاكومو كوالياتا" min="38"></div>'
                '<div class="match-event-item goal for-team-b"><a event_name="هدف" event_id="3" '
                'player_a="بيير إيميريك أوباميانغ" min="47"></div>')
        out, st = M.build({'rows': [row(sc, (1, 2))]}, fetch=lambda url: page)
        self.assertEqual(st['refused'], [])
        got = out['rows'][0]
        self.assertEqual(len(got['scorers']), 3)
        self.assertEqual(st['already_agreed'], 1)
        self.assertEqual([e.get('minute') for e in got['scorers']], [26, 38, 47])

    def test_the_gate_still_refuses_a_page_that_does_not_add_up(self):
        sc = [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
              {'player_name_ar': 'ب', 'side': 'home', 'minute': 20, 'type': 'normal'}]
        page = ('<div class="match-event-item goal for-team-a"><a event_name="هدف" event_id="9" '
                'player_a="ج" min="30"></div>')
        out, st = M.build({'rows': [row(sc, (2, 0))]}, fetch=lambda url: page)
        self.assertEqual(len(st['refused']), 1)
        self.assertEqual(out['rows'][0]['scorers'], [])

class CentreSeed(unittest.TestCase):
    """The goals the centre already carries, copied into this file's own flat shape."""

    def _row(self, home, away, score):
        return {'match_key': '2026-12-05|15:00|ys:1|ys:2', 'date': '2026-12-05',
                'competition_ar': 'كأس', 'home_ar': 'أ', 'away_ar': 'ب', 'status': 'finished',
                'score': {'home': score[0], 'away': score[1]}, 'scorers': {'home': home, 'away': away}}

    def test_a_goal_the_centre_prints_twice_is_not_published_twice(self):
        # 6-2 with two goals printed twice: eight entries, six goals. The length check ran on the raw lists, so it
        # passed and the duplicate went out with two real scorers missing. The list is deduped first now, it no
        # longer adds up to the score, and the row is held for a person instead of published.
        home = [{'player': 'Harry Boyes', 'minute': 17}, {'player': 'Harry Boyes', 'minute': 17},
                {'player': 'Joe Grey', 'minute': 49}, {'player': 'Jovan Malcolm', 'minute': 55},
                {'player': 'Jovan Malcolm', 'minute': 55}, {'player': 'Ollie Pearce', 'minute': 11}]
        away = [{'player': 'Josh Williams', 'minute': 65}, {'player': 'Elliot Embleton', 'minute': 90}]
        got = M.centre_scorer_rows(self._row(home, away, (6, 2)), 6, 2)
        self.assertEqual(got['state'], 'needs_review')
        self.assertEqual(got['rows'], [])
        self.assertIn('printed twice', got['note'])

    def test_a_clean_list_still_parses(self):
        got = M.centre_scorer_rows(
            self._row([{'player': 'A', 'minute': 11}, {'player': 'B', 'minute': 49}],
                      [{'player': 'C', 'minute': 65}], (2, 1)), 2, 1)
        self.assertEqual(got['state'], 'parsed')
        self.assertEqual(len(got['rows']), 3)

    def test_a_list_shorter_than_the_score_is_still_needs_review(self):
        got = M.centre_scorer_rows(self._row([{'player': 'A', 'minute': 11}], [], (2, 0)), 2, 0)
        self.assertEqual(got['state'], 'needs_review')


class PublishedDedupe(unittest.TestCase):
    """The pass that reaches a row the seed already published."""

    def test_a_row_that_prints_a_goal_twice_is_held_not_served(self):
        doc = {'rows': [{'match_key': 'k', 'scorers_state': 'parsed', 'final_score': [2, 0],
                         'scorers': [{'side': 'home', 'player_name_ar': 'أحمد', 'minute': 10, 'type': 'normal'},
                                     {'side': 'home', 'player_name_ar': 'أحمد', 'minute': 10, 'type': 'normal'}]}]}
        got, changed = M.dedupe_published_rows(doc)
        self.assertEqual(changed, 1)
        row = got['rows'][0]
        self.assertEqual(row['scorers'], [])
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertIn('twice', row['note'])

    def test_a_row_without_a_repeat_is_left_alone(self):
        doc = {'rows': [{'match_key': 'k', 'scorers_state': 'parsed', 'final_score': [2, 0],
                         'scorers': [{'side': 'home', 'player_name_ar': 'أحمد', 'minute': 10, 'type': 'normal'},
                                     {'side': 'home', 'player_name_ar': 'سامي', 'minute': 44, 'type': 'normal'}]}]}
        got, changed = M.dedupe_published_rows(doc)
        self.assertEqual(changed, 0)
        self.assertEqual(len(got['rows'][0]['scorers']), 2)
        self.assertEqual(got['rows'][0]['scorers_state'], 'parsed')


class PublishedFile(unittest.TestCase):
    """The file the worker serves."""

    def setUp(self):
        root = os.path.join(os.path.dirname(__file__), '..')
        self.doc = json.load(open(os.path.join(root, 'match_scorers.json'), encoding='utf-8'))
        self.rows = self.doc['rows']
        self.centre = json.load(open(os.path.join(root, 'match_center.json'), encoding='utf-8'))['matches']

    def test_the_published_contract_matches_the_code(self):
        """Owner 2026-12-07 (parent): the contract is checked against the file that is served, not against the function
        that builds it. needs_review reached the served file while the note named two states and the schema stayed 2,
        so a reader of the note had no way to know what the value meant."""
        root = os.path.join(os.path.dirname(__file__), '..')
        doc = json.load(open(os.path.join(root, 'match_scorers.json'), encoding='utf-8'))
        self.assertEqual(doc.get('schema'), M.SCHEMA)
        note = doc.get('note') or ''
        for state in M.SCORERS_STATES:
            self.assertIn(state, note, state)
        present = {r.get('scorers_state') for r in doc.get('rows') or [] if r.get('scorers_state')}
        self.assertEqual(sorted(present - set(M.SCORERS_STATES)), [],
                         'the served file carries a scorers_state the contract does not name')
        for state in present:
            self.assertIn(state, note, state)

    def test_every_row_carries_a_list_and_a_known_side(self):
        for r in self.rows:
            self.assertIsInstance(r.get('scorers'), list, r.get('match_key'))
            for e in r['scorers']:
                self.assertIn(e.get('side'), ('home', 'away'), r.get('match_key'))
                self.assertIn(e.get('type') or 'normal', ('normal', 'penalty', 'own', 'disallowed'),
                              r.get('match_key'))

    def test_one_goal_is_never_listed_twice(self):
        for r in self.rows:
            named = [(e.get('side'), M.norm(e.get('player_name_ar')), e.get('minute'), e.get('type') or 'normal')
                     for e in r['scorers'] if e.get('player_name_ar')]
            self.assertEqual(len(named), len(set(named)), r.get('match_key'))

    def test_the_file_does_not_shrink(self):
        self.assertGreaterEqual(len(self.rows), 255)

    def test_the_card_keeps_its_named_goals(self):
        """The share of finished matches whose count equals the score is a signal on the file, not a gate on it.

        Owner 2026-12-13 (parent), on run 49039953413: the floor was 0.84 and the file read 250 of 303 (0.825), so
        this assertion stopped `match_scorers.json` being written at all - three runs in a row, and the file stood
        still for 11 hours while the 344 rows that were right went unpublished with the 53 that were not. A wrong
        row that says so on itself is worth more than a whole file that says nothing, so:

          * a row whose goal events disagree with the centre score publishes with `goal_count_state` set to
            `count_mismatch` and carries `count_from_events` and `score_from_centre` on the row itself;
          * the file carries `counts.goal_count_*` and `counts.coverage_below_floor`, so a reader sees the ratio
            without opening a log;
          * the floor stays 0.84 and is never moved - it decides `coverage_below_floor`, and nothing else;
          * the one case that still refuses the write is a file with no rows at all.

        This test therefore checks the marking and the counting, not the ratio. A file that drops the mark, or a
        counter that does not add up, goes red here.
        """
        FLOOR = 0.84
        by_key = dict((r['match_key'], r) for r in self.rows)
        exact = total = 0
        for c in self.centre:
            if c.get('status') != 'finished':
                continue
            sc = c.get('score') or {}
            if sc.get('home') is None or sc.get('away') is None:
                continue
            if c.get('scorers') is None:
                # A score the backfill reader took off a page that does not print the goals says 'unknown', not
                # 'none' (scripts/backfill_scores.py; apply_score_backfill turns an empty object into null). An
                # unknown scorer list is not a lost goal, so it does not belong in this ratchet - which measures
                # the rows that do carry a scorer list.
                continue
            total += 1
            s = c.get('scorers') or {}
            # Owner 2026-12-13 (parent): this counted the raw list length, so an event the centre publishes with
            # `type: disallowed` (or a missed penalty) was measured as a goal. The centre's own `counts_as_a_goal`
            # says "a disallowed goal is an event, not a goal, so no count may include it", and the scorers builder's
            # GOAL_ENTRY_TYPES says the same - this was the one counter in the repo that disagreed with both. It now
            # counts goals, which is what its own name says it measures, and the builder counts the same rows.
            # 2026-12-13 (parent 05:09Z): this was a second copy of the same predicate - the centre's own
            # counts_as_a_goal says a disallowed goal and a missed penalty are events, not goals, and this counter
            # restated it by hand. Two definitions of "what is a goal" in one repo drift: one changes and the other
            # keeps measuring the old rule. The counter asks the centre now, so there is nothing to keep in step.
            def _goals(entries):
                return sum(1 for e in (entries or []) if counts_as_a_goal(e))
            if _goals(s.get('home')) == sc['home'] and _goals(s.get('away')) == sc['away']:
                exact += 1
        self.assertGreater(total, 0, 'no finished row carries a scorer list at all: that is the one case that '
                                     'still refuses the write, and this file was written anyway')
        counts = (self.doc or {}).get('counts') or {}
        for field in ('goal_count_rows_checked', 'goal_count_matched_rows', 'goal_count_mismatch_rows',
                      'goal_count_ratio', 'goal_count_floor', 'coverage_below_floor'):
            self.assertIn(field, counts, 'the published file does not say %s, so the ratio lives only in a log'
                          % field)
        self.assertEqual(counts['goal_count_floor'], FLOOR,
                         'the floor is a signal now and still may not move: the file says %r, this test says %r'
                         % (counts['goal_count_floor'], FLOOR))
        self.assertEqual(counts['goal_count_matched_rows'] + counts['goal_count_mismatch_rows'],
                         counts['goal_count_rows_checked'],
                         'matched + mismatch does not add up to the rows checked')
        marked = [r for r in self.rows if r.get('goal_count_state') == 'count_mismatch']
        self.assertEqual(len(marked), counts['goal_count_mismatch_rows'],
                         'the file counts %d mismatched row(s) and marks %d of them'
                         % (counts['goal_count_mismatch_rows'], len(marked)))
        for r in marked:
            self.assertEqual(len(r.get('count_from_events') or []), 2, r.get('match_key'))
            self.assertEqual(len(r.get('score_from_centre') or []), 2, r.get('match_key'))
            self.assertNotEqual(r['count_from_events'], r['score_from_centre'],
                                '%s is marked count_mismatch and its two lists are equal' % r.get('match_key'))
        for r in self.rows:
            if r.get('goal_count_state') is not None:
                self.assertIn(r['goal_count_state'], ('count_matches_score', 'count_mismatch'), r.get('match_key'))
        # 2026-12-14 (parent 09:34 Cairo): this compared the flag against a DIFFERENT question. The population is
        # the same on both sides - measured today: 376 rows checked and 376 centre fixtures finished with a scorer
        # list, with none in either direction - but the numerator is not. The file's counter asks "does the list
        # THIS FILE publishes add up to the centre's score" (348/376 = 0.926); the loop above asks "does the CENTRE's
        # own list add up to the centre's score" (298/376 = 0.793), and the gap is a vocabulary, not a defect: the
        # centre types its entries `goal`/`penalty_goal`/`own_goal` and this builder types the ones it publishes
        # `normal`/`penalty`/`own`, so `counts_as_a_goal` accepts the centre's and `goal_count` counts only the
        # builder's three. One flag, two questions, and the flag belongs to the file's own question - so that is the
        # one recomputed here. The centre-side number above stays as its own measurement, under its own name.
        # Owner 2026-12-16 (parent 01:17 Cairo): this compared the two with assertEqual, so a fixture that finished
        # after the file was built moved the population and the lane went red on its own growth - measured on clean
        # main at 23:14Z: 403 measured, 392 in the file, `the population moved`, and the scorers lane could not run
        # at all. The ratchet's job is to stop a DROP, not to stop a rise: a bigger population is coverage, and the
        # builder writes the number it measured, so the file catches up on its next run.
        the_ratchet(total, counts['goal_count_rows_checked'])
        from build_match_scorers import goal_count
        exact_rows = total_rows = 0
        for r in self.rows:
            if r.get('goal_count_state') is None:
                continue
            total_rows += 1
            sc = r.get('score_from_centre') or []
            lst = r.get('scorers') or []
            if len(sc) == 2 and [goal_count(lst, 'home'), goal_count(lst, 'away')] == sc:
                exact_rows += 1
        ratio = (exact_rows / total_rows) if total_rows else None
        self.assertEqual(counts['goal_count_matched_rows'], exact_rows,
                         'the file says %r rows match and its own rows count %r'
                         % (counts['goal_count_matched_rows'], exact_rows))
        self.assertEqual(counts['coverage_below_floor'], bool(ratio is not None and ratio < FLOOR),
                         'coverage_below_floor says %r while the published lists measure %r against %r'
                         % (counts['coverage_below_floor'], ratio, FLOOR))


class TwoGoalsInTheSamePrintedMinute(unittest.TestCase):
    """Stoppage time prints one minute twice, and both goals are goals.

    Owner 2026-12-08 (parent): Crystal Palace 2-3 Hull has both home goals printed at min="90", and merge_row's
    "same side, same minute" fallback merged the second into the first - the page read five goals, the row kept
    four, and the row was then refused because four does not add up to 2-3. The fallback is for an entry another
    source left unnamed, so it only answers when the entry has no name.
    """

    PAGE = ''.join([
        '<div class="match-event-item    goal  for-team-%s">'
        '<a role="button" class="t-side team-%s comm_pop" event_name="هدف" event_id="%d" status="1" '
        'player_a="%s" min="%s"></div>' % (side, side, i, n, m)
        for i, (side, n, m) in enumerate([('b', 'أوليفر مكبورني', 38), ('b', 'سوربا توماس', 48),
                                          ('b', 'ريغان سلاتر', 80), ('a', 'آدم وارتون', 90),
                                          ('a', 'يورغن ستراند لارسن', 90)], start=1)])

    def test_both_goals_at_90_reach_the_row(self):
        page_goals = M.goals(self.PAGE)
        self.assertEqual(len(page_goals), 5)
        self.assertEqual([g['player'] for g in page_goals if g['minute'] == 90], ['آدم وارتون', 'يورغن ستراند لارسن'])
        row, rep = M.merge_row({'match_key': 'x', 'scorers': [], 'final_score': {'home': 2, 'away': 3}}, page_goals)
        self.assertEqual(rep['after'], {'home': 2, 'away': 3})
        self.assertEqual(rep['added'], 5)
        self.assertEqual(sorted(e['minute'] for e in row['scorers'] if e['side'] == 'home'), [90, 90])

    def test_an_unnamed_entry_at_that_minute_is_still_the_same_goal(self):
        # the fallback still does its own job: a tick entry with no name at 90 is the goal the page names at 90
        page_goals = M.goals(self.PAGE)
        row = {'match_key': 'x', 'scorers': [{'player_name_ar': None, 'side': 'home', 'minute': 90,
                                              'type': 'normal', 'state': 'live_ticks_365'}],
               'final_score': {'home': 2, 'away': 3}}
        out, rep = M.merge_row(row, page_goals)
        home90 = [e for e in out['scorers'] if e['side'] == 'home' and e['minute'] == 90]
        self.assertEqual(len(home90), 2)
        self.assertTrue(any(e.get('player_name_ar') == 'آدم وارتون' for e in home90))


class TheRatchet(unittest.TestCase):
    """Growth passes, a drop fails and names the difference. Owner 2026-12-16 (parent 01:17 Cairo)."""

    def test_a_bigger_population_passes(self):
        self.assertEqual(the_ratchet(403, 392), 403,
                         'a fixture that finished after the build stopped the lane from running')

    def test_a_smaller_population_fails_and_names_the_difference(self):
        with self.assertRaises(AssertionError) as caught:
            the_ratchet(390, 403)
        self.assertIn('went DOWN by 13', str(caught.exception))
        self.assertIn('a ratchet may not go down', str(caught.exception))


if __name__ == '__main__':
    unittest.main()


class OnlyTheGoalsThatCount(unittest.TestCase):
    """`scorers` is the event log; `goals` is what the score is made of.

    Owner 2026-12-15 01:44 Cairo: on `2026-12-10|18:00|ys:101752|ys:101745` the list carried 5 entries for a 1-2,
    two of them `disallowed`, and a screen reading `scorers` without checking `type` drew 4 away goals on a 2. The
    screen reads `goals` now and needs to know nothing about types.
    """

    def test_a_disallowed_goal_is_an_event_and_not_a_goal(self):
        rows = [{'match_key': 'k', 'scorers': [
            {'side': 'home', 'minute': 11, 'type': 'normal', 'player_name_ar': 'أ'},
            {'side': 'away', 'minute': 15, 'type': 'normal', 'player_name_ar': 'ب'},
            {'side': 'away', 'minute': 33, 'type': 'disallowed', 'player_name_ar': 'ج'},
            {'side': 'away', 'minute': 69, 'type': 'normal', 'player_name_ar': 'د'},
            {'side': 'away', 'minute': 89, 'type': 'disallowed', 'player_name_ar': 'ه'},
        ]}]
        M.publish_only_the_goals_that_count(rows)
        self.assertEqual([g['player_name_ar'] for g in rows[0]['goals']], ['أ', 'ب', 'د'])
        self.assertEqual(len(rows[0]['scorers']), 5, 'the event log is not touched')
        self.assertEqual(M.goal_count(rows[0]['goals'], 'home'), 1)
        self.assertEqual(M.goal_count(rows[0]['goals'], 'away'), 2)

    def test_a_penalty_is_a_goal_and_an_own_goal_keeps_the_side_it_is_recorded_on(self):
        rows = [{'match_key': 'k', 'scorers': [
            {'side': 'home', 'minute': 10, 'type': 'penalty'},
            {'side': 'away', 'minute': 20, 'type': 'own'},
        ]}]
        M.publish_only_the_goals_that_count(rows)
        self.assertEqual([g['side'] for g in rows[0]['goals']], ['home', 'away'])

    def test_a_row_with_no_scorers_gets_an_empty_list_and_never_a_missing_field(self):
        rows = [{'match_key': 'k'}, {'match_key': 'k2', 'scorers': []}]
        self.assertEqual(M.publish_only_the_goals_that_count(rows), 0)
        self.assertEqual(rows[0]['goals'], [])
        self.assertEqual(rows[1]['goals'], [])

    def test_the_goals_list_is_the_event_log_without_its_non_goals(self):
        rows = [{'match_key': 'k', 'scorers': [
            {'side': 'home', 'minute': 10, 'type': 'normal'},
            {'side': 'home', 'minute': 55, 'type': 'disallowed'},
        ]}]
        M.publish_only_the_goals_that_count(rows)
        self.assertEqual(rows[0]['goals'], [rows[0]['scorers'][0]])
