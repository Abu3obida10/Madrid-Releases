"""Owner 2026-12-08 (parent): the FilGoal events block is the only way to confirm the 355 goals ysscores names
alone, and the merge only reads the ys page. These tests pin the shape read off four live pages and, as important,
that anything unreadable is rejected with a reason instead of being guessed.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import filgoal_events as F

PAGE = '''
<div class="mc-block"><h6><span>أهم أحداث المباراة</span></h6>
<div id="mc-events"><div id="mc-e-body">
<ul class="match-events-container" data-match-id="374234">
  <li><h3>انتهت</h3></li>
  <li><span class="extra"> 90 <b>+5</b> </span>
      <p class="l"><img src="//x/4.png" alt="بطاقة حمراء" title="بطاقة حمراء">
      <a target="_blank" href="/players/237298/جيوفاني-فابيان">جيوفاني فابيان</a></p></li>
  <li><span class=""> 83 </span>
      <p class="r"><img src="//x/1.png" alt="هدف" title="هدف">
      <a target="_blank" href="/players/235294/اردون">أردون ياشاري</a></p></li>
  <li><span class=""> 44 </span>
      <p class="l"><img src="//x/1.png" alt="هدف عكسي" title="هدف عكسي">
      <a target="_blank" href="/players/1/x">لاعب</a></p></li>
</ul></div></div>
'''


class Shape(unittest.TestCase):
    def test_the_page_identifies_itself(self):
        self.assertEqual(F.parse_events(PAGE)['match_id'], '374234')

    def test_side_is_the_paragraph_class_and_r_is_home(self):
        r = F.parse_events(PAGE)
        sides = {g['player']: g['side'] for g in r['goals']}
        self.assertEqual(sides, {'أردون ياشاري': 'home', 'لاعب': 'away'})

    def test_added_time_reads_as_a_number_beside_its_minute(self):
        r = F.parse_events(PAGE)
        card = [e for e in r['events'] if e['type'] == 'red'][0]
        self.assertEqual((card['minute'], card['added']), (90, 5))

    def test_an_own_goal_is_its_own_type_not_a_goal(self):
        r = F.parse_events(PAGE)
        self.assertEqual(sorted(g['type'] for g in r['goals']), ['goal', 'own_goal'])

    def test_cards_are_not_goals(self):
        r = F.parse_events(PAGE)
        self.assertEqual(len(r['events']), 3)
        self.assertEqual(len(r['goals']), 2)

    def test_a_phase_marker_is_not_an_event(self):
        self.assertNotIn('انتهت', [e.get('player') for e in F.parse_events(PAGE)['events']])


class Refusals(unittest.TestCase):
    def _page(self, li):
        return ('<ul class="match-events-container" data-match-id="1">' + li + '</ul>')

    def test_an_unknown_alt_is_rejected_and_counted_never_guessed(self):
        r = F.parse_events(self._page(
            '<li><span class=""> 61 </span><p class="r"><img alt="هدف من ضربة جزاء">'
            '<a href="/players/9/x">لاعب</a></p></li>'))
        self.assertEqual(r['goals'], [])
        self.assertEqual(r['unknown_alts'], {'هدف من ضربة جزاء': 1})
        self.assertEqual(r['rejected'][0]['reason'], 'unknown_alt')

    def test_a_minute_that_is_not_a_number_is_rejected(self):
        r = F.parse_events(self._page(
            '<li><span class=""> د45 </span><p class="r"><img alt="هدف">'
            '<a href="/players/9/x">لاعب</a></p></li>'))
        self.assertEqual(r['goals'], [])
        self.assertEqual(r['rejected'][0]['reason'], 'minute_not_numeric')

    def test_an_event_with_no_side_is_rejected(self):
        r = F.parse_events(self._page(
            '<li><span class=""> 12 </span><p><img alt="هدف"><a href="/players/9/x">لاعب</a></p></li>'))
        self.assertEqual(r['goals'], [])
        self.assertEqual(r['rejected'][0]['reason'], 'no_side')

    def test_a_page_with_no_events_block_says_so(self):
        r = F.parse_events('<html><body>nothing</body></html>')
        self.assertEqual(r['goals'], [])
        self.assertEqual(r['rejected'][0]['reason'], 'no_events_block')


if __name__ == '__main__':
    unittest.main()
