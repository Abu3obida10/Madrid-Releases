"""`stages_path` answers "is the served file staged?", not "does the line look like the old one".

Owner 2026-12-17 (parent 08:26 EET). The channels lane moved from `git add -A` to `git add -- match_channels.json`,
and the test that guards the publish went red - it was reading the shape of the command. A test that only passes on
one spelling cannot survive a change of spelling, and a test that passes on anything measures nothing.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_one_lane_publishes_match_channels import stages_path  # noqa: E402

SERVED = 'match_channels.json'


def test_an_explicit_add_of_the_served_file_stages_it():
    assert stages_path('git add -- match_channels.json', SERVED)


def test_a_whole_tree_add_stages_it():
    assert stages_path("git add -A -- . ':(exclude)state.json'", SERVED)


def test_an_explicit_add_of_something_else_does_not_stage_it():
    assert not stages_path('git add -- something_else.json', SERVED)


def test_a_whole_tree_add_that_excludes_it_does_not_stage_it():
    assert not stages_path("git add -A -- . ':(exclude)match_channels.json'", SERVED)
