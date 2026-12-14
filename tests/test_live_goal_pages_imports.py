"""The live-goals lane died on its first run before it read a single page.

2026-12-14 19:41Z, run 49375607919: `ModuleNotFoundError: No module named 'scripts_ys_events'`, because
scripts/fetch_live_goal_pages.py imported a module name that does not exist in the tree (the reader is
scripts/ys_events.py). Nothing was published, so the worker kept merging on 365scores alone and every goal on
the Al Ahly match read single_source.

This test imports the lane's module the way the lane does - with scripts/ on the path - so a broken import name
fails here instead of in a scheduled run that commits nothing.
"""
import importlib
import os
import sys

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts')


def test_the_lane_module_imports_with_its_own_directory_on_the_path():
    sys.path.insert(0, SCRIPTS)
    try:
        mod = importlib.import_module('fetch_live_goal_pages')
        assert hasattr(mod, 'main') or callable(getattr(mod, '__doc__', None))
    finally:
        sys.path.remove(SCRIPTS)


def test_the_reader_module_the_lane_imports_exists():
    assert os.path.exists(os.path.join(SCRIPTS, 'ys_events.py'))
    assert not os.path.exists(os.path.join(SCRIPTS, 'scripts_ys_events.py')), \
        'a second copy under the old name would hide which file the lane reads'
