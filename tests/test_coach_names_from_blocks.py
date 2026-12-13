"""A coach's Arabic comes from the block only when it is the same man, and says where it came from."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))
import coach_names_from_blocks as C  # noqa: E402
import player_names_rule as G  # noqa: E402
import unittest


def doc(coach_latin, club='Swansea City', name_ar=None):
    c = {'name_latin': coach_latin}
    if name_ar:
        c['name_ar'] = name_ar
    return {'coaches': {'home': c}, 'teams': {'home': {'name_latin': club}},
            'absent': {'coaches.home.name_ar': 'the match page names the coach in Latin script only'}}


def blocks(coach_latin='Alex Neil', ar='اليكس نيل', src='curated'):
    return {'Swansea City': {'coach': {'name_latin': coach_latin, 'name_ar': ar, 'name_ar_source': src,
                                       'source_url': 'https://example/team'},
                             'team_id': 10003, 'read_at_utc': 'R', 'source_url': 'https://example/team'}}


class TestCoachNamesFromBlocks(unittest.TestCase):
    def test_same_coach_takes_the_block_name_and_its_source(self):
        d = doc('Alex Neil')
        filled, refused = C.fill(d, blocks(), G.fold_latin)
        assert (filled, refused) == (1, 0)
        assert d['coaches']['home']['name_ar'] == 'اليكس نيل'
        assert d['coaches']['home']['name_ar_source'] == 'team_block_curated'
        assert 'coaches.home.name_ar' not in d['absent']

    def test_a_generated_block_spelling_is_marked_as_generated(self):
        d = doc('Alex Neil')
        C.fill(d, blocks(src='generated'), G.fold_latin)
        assert d['coaches']['home']['name_ar_source'] == 'team_block_generated'

    def test_a_different_coach_is_refused(self):
        d = doc('Someone Else')
        filled, refused = C.fill(d, blocks(), G.fold_latin)
        assert (filled, refused) == (0, 1)
        assert 'name_ar' not in d['coaches']['home']

    def test_an_existing_name_is_left_alone(self):
        d = doc('Alex Neil', name_ar='اسم من مصدر')
        filled, _ = C.fill(d, blocks(), G.fold_latin)
        assert filled == 0
        assert d['coaches']['home']['name_ar'] == 'اسم من مصدر'

    def test_a_club_two_blocks_claim_is_not_used(self, tmp_path=None):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, 'team_blocks'))
            for tid in ('1', '2'):
                with open(os.path.join(root, 'team_blocks', tid + '.json'), 'w', encoding='utf-8') as fh:
                    json.dump({'team_id': int(tid), 'name_latin': 'Swansea City',
                               'coach': {'name_latin': 'Alex Neil', 'name_ar': 'اليكس نيل'}}, fh)
            assert C.blocks_by_club(root) == {}

    def test_the_photo_takes_the_same_guard_as_the_name(self):
        d = doc('Alex Neil')
        blocks_map = blocks()
        blocks_map['Swansea City']['coach']['photo'] = 'https://images.example/9.png'
        assert C.fill_photos(d, blocks_map, G.fold_latin) == 1
        assert d['coaches']['home']['photo'] == 'https://images.example/9.png'

        other = doc('Someone Else')
        assert C.fill_photos(other, blocks_map, G.fold_latin) == 0
        assert 'photo' not in other['coaches']['home']

    def test_a_photo_is_not_written_twice(self):
        d = doc('Alex Neil')
        d['coaches']['home']['photo'] = 'https://images.example/mine.png'
        blocks_map = blocks()
        blocks_map['Swansea City']['coach']['photo'] = 'https://images.example/9.png'
        assert C.fill_photos(d, blocks_map, G.fold_latin) == 0
        assert d['coaches']['home']['photo'] == 'https://images.example/mine.png'
