"""A terrestrial channel has no satellite frequency because it is not on a satellite.

Owner 2026-12-19 (parent 09:42 EET). The seven registry-less names on today's four in-window fixtures were read as
«a channel with no frequency», which is a gap. Four of them say in their own name that they broadcast on the ground
(«بث أرضي» · «TNT» · «الارضية»), so the missing satellite line is the expected answer, not a defect. The two boxes
are counted apart and never added together: `named_terrestrial_no_sat_freq` is information, `named_no_freq` is a gap.

The classification is by NAME only when the registry has no row for the channel; a registry row still decides for
itself, so a terrestrial row that later gets a satellite line is not forced back to terrestrial by its name.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'pipeline', 'channels_lane', 'code'))
import build_upcoming as B  # noqa: E402


class ATerrestrialNameIsNotAMissingFrequency(unittest.TestCase):
    def test_the_four_names_from_the_191220_fixtures_are_terrestrial(self):
        for name in ('المغربية (بث أرضي)', 'Arryadia TNT الارضية المغربية', 'المغربية {5} بث أرضي',
                     'تمازيغت (بث أرضي)'):
            self.assertTrue(B.is_terrestrial_name(name), name)

    def test_a_satellite_channel_name_is_not_terrestrial(self):
        for name in ('بي إن سبورت 1', 'SPOTV', 'DAZN 5 POR', 'Kuwait 51 منصة', 'قناة النيل الرياضية'):
            self.assertFalse(B.is_terrestrial_name(name), name)

    def test_the_markers_are_the_three_the_owner_named(self):
        self.assertTrue(B.is_terrestrial_name('X TNT'))
        self.assertTrue(B.is_terrestrial_name('X الأرضية'))
        self.assertTrue(B.is_terrestrial_name('X بث أرضي'))
        self.assertFalse(B.is_terrestrial_name('X HD'))


if __name__ == '__main__':
    unittest.main()
