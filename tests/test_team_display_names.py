"""Two clubs, one name: the card has to say which one it means."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import team_display_names as td  # noqa: E402

COUNTRY = {
    '156000': {'country': 'سلطنة عمان', 'club': 'الشباب العُماني'},
    '101916': {'country': 'السعودية', 'club': 'الشباب'},
    '2529': {'country': 'السعودية', 'club': 'الهلال'},
    '102769': {'country': 'السودان', 'club': 'الهلال'},
}


def row(hid, hn, aid, an):
    return {'home_team_id': 'ys:' + hid, 'home_ar': hn, 'away_team_id': 'ys:' + aid, 'away_ar': an}


class TwoClubsOneName(unittest.TestCase):
    def test_the_recorded_club_name_is_used_where_the_page_has_one(self):
        rows = [row('156000', 'الشباب', '101916', 'الشباب')]
        report = td.apply(rows, COUNTRY)
        assert rows[0]['home_ar'] == 'الشباب العُماني'
        assert rows[0]['home_ar_qualified_from'] == 'الشباب'
        assert rows[0]['away_ar'] == 'الشباب السعودي'
        assert report['changed'] == 2
        assert not report['conflicts']

    def test_a_bare_page_gets_its_qualifier_from_the_country(self):
        rows = [row('2529', 'الهلال', '102769', 'الهلال')]
        td.apply(rows, COUNTRY)
        assert {rows[0]['home_ar'], rows[0]['away_ar']} == {'الهلال السعودي', 'الهلال السوداني'}

    def test_a_country_with_no_adjective_is_reported_and_left_alone(self):
        rows = [row('1', 'النصر', '2', 'النصر')]
        report = td.apply(rows, {'1': {'country': 'مصر', 'club': 'النصر'},
                                 '2': {'country': 'البرتغال', 'club': 'النصر'}})
        assert rows[0]['home_ar'] == 'النصر المصري'
        assert rows[0]['away_ar'] == 'النصر'
        assert [u['team_id'] for u in report['unresolved']] == ['2']

    def test_a_name_only_one_id_prints_is_untouched(self):
        rows = [row('1', 'الزمالك', '2', 'الأهلي')]
        report = td.apply(rows, COUNTRY)
        assert report['changed'] == 0
        assert rows[0]['home_ar'] == 'الزمالك'
        assert rows[0]['away_ar'] == 'الأهلي'
        assert 'home_ar_qualified_from' not in rows[0]

    def test_a_qualifier_that_leaves_the_name_shared_is_a_conflict(self):
        rows = [row('1', 'النصر', '2', 'النصر')]
        report = td.apply(rows, {'1': {'country': 'مصر', 'club': 'النصر'},
                                 '2': {'country': 'مصر', 'club': 'النصر'}})
        assert report['conflicts'] and report['conflicts'][0]['ids'] == ['1', '2']

    def test_the_real_table_is_read_by_team_id(self):
        table = td.load()
        assert isinstance(table.get('101745'), dict)
        assert table['101745'].get('country') == 'مصر'
        assert 'generated_at' not in table
