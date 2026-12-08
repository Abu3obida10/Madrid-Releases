"""The logo directory and the file the app reads have to agree: a missing file is a missing row, never a broken image."""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGOS = os.path.join(ROOT, 'logos')
PROV = os.path.join(LOGOS, 'provenance.json')

VERIFIED = {'verified_official', 'verified_licensed_distributor'}
ALLOWED = VERIFIED | {'unverified', 'verified_company_wordmark'}


def load():
    with open(PROV, encoding='utf-8') as fh:
        return json.load(fh)




class TheLogoDirectoryAgreesWithTheFileTheAppReads(unittest.TestCase):
    def test_base_url_is_a_raw_github_directory_url(self):
        d = load()
        base = d['base_url']
        assert base.startswith('https://raw.githubusercontent.com/')
        assert base.endswith('/')
        assert re.search(r'/Madrid-Releases/[^/]+/logos/$', base), base


    def test_every_channel_with_a_file_has_that_file_on_disk(self):
        d = load()
        missing = [c['channel_id'] for c in d['channels']
                   if c.get('logo_file') and not os.path.isfile(os.path.join(LOGOS, c['logo_file']))]
        assert missing == [], missing


    def test_a_channel_with_no_file_does_not_point_at_one(self):
        d = load()
        for c in d['channels']:
            if c['status'] == 'unverified':
                assert not c.get('logo_file'), c['channel_id']
            if c.get('logo_file'):
                assert os.path.basename(c['logo_file']) == c['logo_file'], 'logo_file must be relative to base_url'


    def test_every_file_on_disk_is_described(self):
        d = load()
        described = {c['logo_file'] for c in d['channels'] if c.get('logo_file')}
        described |= {a['file'] for a in (d.get('extra_assets') or []) if a.get('file')}
        for c in d['channels']:
            described |= {a['file'] for a in (c.get('alt_formats') or []) if a.get('file')}
        described |= {'provenance.json', 'provenance.md', 'README.md'}
        on_disk = {f for f in os.listdir(LOGOS) if os.path.isfile(os.path.join(LOGOS, f))}
        assert sorted(on_disk - described) == []


    def test_verified_entries_carry_their_evidence(self):
        d = load()
        for c in d['channels']:
            assert c['status'] in ALLOWED, (c['channel_id'], c['status'])
            if c['status'] in VERIFIED:
                assert c.get('source_url') and c.get('image_url'), c['channel_id']
                assert (c.get('evidence') or '').strip(), c['channel_id']
                assert c.get('source_surface'), c['channel_id']


    def test_the_counts_are_recomputed_from_the_entries(self):
        d = load()
        c = d['counts']
        got = {s: sum(1 for x in d['channels'] if x['status'] == s) for s in ALLOWED if s != 'verified_company_wordmark'}
        assert c['verified_official'] == got['verified_official']
        assert c['verified_licensed_distributor'] == got['verified_licensed_distributor']
        assert c['unverified'] == got['unverified']
        assert c['in_scope'] == len(d['channels'])


    def test_renders_on_only_names_a_surface_we_checked(self):
        d = load()
        for c in d['channels']:
            if c.get('renders_on'):
                assert c['renders_on'] == 'dark', c['channel_id']
                assert c.get('renders_on_note'), c['channel_id']


if __name__ == '__main__':
    unittest.main()
