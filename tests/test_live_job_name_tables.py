"""match_live.json reads the two name tables, in the order that keeps a correction from being undone."""
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = io.open(os.path.join(ROOT, 'scripts', 'live_job.py'), encoding='utf-8').read()


class TheLiveFileReadsTheNameTables(unittest.TestCase):
    def test_both_tables_are_imported(self):
        assert 'import name_corrections' in SRC
        assert 'import team_names' in SRC

    def test_the_correction_runs_before_the_one_name_per_id(self):
        corrected = SRC.index('name_corrections.apply(')
        unified = SRC.index('team_names.apply(')
        assert corrected < unified, 'a correction applied after team_names would be undone by it'

    def test_the_names_are_applied_before_the_document_is_built(self):
        assert SRC.index('name_corrections.apply(') < SRC.index("block='match_live'")

    def test_the_gap_is_published_not_swallowed(self):
        assert 'team_names_missing=_missing_names' in SRC

    def test_the_qualifier_runs_after_both_tables(self):
        assert 'import team_display_names' in SRC
        qualified = SRC.index('team_display_names.apply(')
        assert SRC.index('team_names.apply(') < qualified
        assert 'team_names_qualified=_qualified' in SRC

    def test_the_shared_set_is_taken_from_the_centre_not_from_this_file(self):
        assert 'shared=team_display_names.shared_ids(' in SRC
