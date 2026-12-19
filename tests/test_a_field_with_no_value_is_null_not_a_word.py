"""2026-12-19 (parent 13:28 EET): a field whose value is «غير معروف» must not reach the screen, and a field that
carries a fact must not be printed as unknown.

Measured that day on channels_freq_feed.json: 363 satellite lines carried an encryption label - 236 «مشفرة»,
109 «غير معروف», 18 «مفتوحة». The 109 were not one thing: 33 had `encryption: null` (nobody knew) and 76 carried a
cipher name (`Nagravision 3` 22, `Irdeto 2` 28, `Conax` 14, `VideoGuard` 5, combinations 6, `irdeto` 1). The old rule
only recognised the literal 'encrypted', so 76 lines that knew their cipher printed «غير معروف» and the viewer lost
the one fact the line had.

The rule now: clear -> «مفتوحة» · a cipher name or 'encrypted' -> «مشفرة» · 'disputed' -> null (a dispute is not a
claim) · nothing -> null. After the change: «غير معروف» 109 -> 0, `unverified` 33 -> 33, «مشفرة» 236 -> 312.

Same family as the builder writing to a published path by default: a default that says something it does not know.
"""
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')


def _load():
    spec = importlib.util.spec_from_file_location('build_upcoming_label', MOD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_clear_line_is_open():
    m = _load()
    assert m.encryption_label_ar('clear', True) == 'مفتوحة'

def test_a_named_cipher_is_encrypted_not_unknown():
    m = _load()
    for enc in ('Nagravision 3', 'Irdeto 2', 'Conax', 'VideoGuard', 'irdeto',
                    'ConaxNagravision 3VideoGuard', 'encrypted', 'encrypted_unknown'):
        assert m.encryption_label_ar(enc, None) == 'مشفرة', enc

def test_a_dispute_is_not_a_claim():
    m = _load()
    assert m.encryption_label_ar('disputed', None) is None

def test_nothing_known_is_null_not_a_word():
    m = _load()
    assert m.encryption_label_ar(None, None) is None
    assert m.encryption_label_ar('', None) is None

def test_the_source_carries_no_unknown_word():
    src = open(MOD, encoding='utf-8').read()
    assert "'غير معروف'" not in src, 'the builder still mints «غير معروف» as a label'

def test_a_run_without_feed_out_refuses_and_writes_nothing():
    env = {k: v for k, v in os.environ.items() if k != 'FEED_OUT'}
    r = subprocess.run([sys.executable, MOD], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode != 0, 'a run without FEED_OUT must refuse'
    assert 'FEED_OUT' in (r.stdout + r.stderr)
