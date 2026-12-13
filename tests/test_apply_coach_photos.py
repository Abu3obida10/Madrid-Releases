"""A coach photo reaches a block only when the image answered and the name is the same man."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'apply_coach_photos.py')


def block(coach_name):
    return {'schema': 'team-block/1', 'team_id': 10003, 'name_latin': 'Swansea City', 'country': 'WAL',
            'coach': {'name_latin': coach_name, 'name_ar': 'مدرب', 'name_ar_source': 'generated'}}


def run(root):
    return subprocess.run([sys.executable, SCRIPT, '--root', root, '--write'],
                          capture_output=True, text=True, check=True).stdout


class TestApplyCoachPhotos(unittest.TestCase):
    def test_a_verified_photo_lands_on_the_block(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, 'team_blocks'))
            os.makedirs(os.path.join(root, 'data'))
            with open(os.path.join(root, 'team_blocks', '10003.json'), 'w', encoding='utf-8') as fh:
                json.dump(block('Alex Neil'), fh)
            with open(os.path.join(root, 'data', 'coach_photos.json'), 'w', encoding='utf-8') as fh:
                json.dump({'teams': {'10003': {'name_latin': 'Alex Neil', 'photo_ok': True,
                                               'photo': 'https://images.example/1.png',
                                               'source_url': 'https://example/team', 'read_at_utc': 'X'}}}, fh)
            run(root)
            coach = json.load(open(os.path.join(root, 'team_blocks', '10003.json')))['coach']
            assert coach['photo'] == 'https://images.example/1.png'
            assert coach['photo_source_url'] == 'https://example/team'

    def test_an_unverified_image_is_absent_not_written(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, 'team_blocks'))
            os.makedirs(os.path.join(root, 'data'))
            with open(os.path.join(root, 'team_blocks', '10003.json'), 'w', encoding='utf-8') as fh:
                json.dump(block('Alex Neil'), fh)
            with open(os.path.join(root, 'data', 'coach_photos.json'), 'w', encoding='utf-8') as fh:
                json.dump({'teams': {'10003': {'name_latin': 'Alex Neil', 'photo_ok': False,
                                               'photo': 'https://images.example/1.png'}}}, fh)
            run(root)
            coach = json.load(open(os.path.join(root, 'team_blocks', '10003.json')))['coach']
            assert 'photo' not in coach
            assert coach['coach_photo_absent']

    def test_a_different_coach_keeps_no_photo(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, 'team_blocks'))
            os.makedirs(os.path.join(root, 'data'))
            with open(os.path.join(root, 'team_blocks', '10003.json'), 'w', encoding='utf-8') as fh:
                json.dump(block('Someone Else'), fh)
            with open(os.path.join(root, 'data', 'coach_photos.json'), 'w', encoding='utf-8') as fh:
                json.dump({'teams': {'10003': {'name_latin': 'Alex Neil', 'photo_ok': True,
                                               'photo': 'https://images.example/1.png'}}}, fh)
            run(root)
            coach = json.load(open(os.path.join(root, 'team_blocks', '10003.json')))['coach']
            assert 'photo' not in coach
            assert 'different coach' in coach['coach_photo_absent']
