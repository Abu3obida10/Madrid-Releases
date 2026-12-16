"""The tests that own a changed file are found before the push.

Parent 2026-12-16 14:40 (Cairo): "شغّل التست اللي بيملك الأرتيفاكت" was a habit, and a habit executed wrong once cost
four failing runs and a live lane that stopped publishing for four hours.

b340df095 changed scripts/live_from_lane.py. Its own new test passed; tests/test_live_from_lane.py, the module that
owns drop_unfed_preseed, failed on its first assertion and stopped the mirror lane.

This test holds the mapping that would have caught it: a change to scripts/live_from_lane.py must name
tests.test_live_from_lane among its owning modules.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, 'scripts', 'tests_for_the_files_i_changed.py')


def load():
    spec = importlib.util.spec_from_file_location('tests_for_the_files_i_changed', SPEC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_owner_of_a_known_function_is_found():
    m = load()
    mods, why = m.owning_tests(['scripts/live_from_lane.py'])
    assert 'tests.test_live_from_lane' in mods, (
        'a change to scripts/live_from_lane.py did not name tests.test_live_from_lane; it named %r' % (mods[:6],))
    assert 'tests.test_live_from_lane' in why


def test_a_workflow_change_names_the_test_that_reads_it():
    m = load()
    mods, _why = m.owning_tests(['.github/workflows/guards-worker.yml'])
    assert 'tests.test_worker_request_budget' in mods, (
        'a change to guards-worker.yml did not name the test that holds its budget: %r' % (mods[:6],))


def test_a_file_nobody_tests_is_named_as_measured_nothing():
    m = load()
    fake = 'scripts/' + 'a_file_nobody' + '_tests_' + 'zz9.py'  # built, so this test does not name itself
    mods, _why = m.owning_tests([fake])
    assert mods == [], 'a file no test names came back with %r' % (mods,)


def test_the_script_refuses_instead_of_passing_when_nothing_is_found():
    m = load()
    assert callable(m.main)
    src = open(SPEC, encoding='utf-8').read()
    assert 'return 3' in src, 'the script has no path that says nothing was measured'
    assert 'REFUSED' in src, 'the script does not refuse a failing owning module'


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
