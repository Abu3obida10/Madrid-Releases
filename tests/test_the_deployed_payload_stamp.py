"""The deploy stamp tells the truth about the payload it is attached to.

`BUILD_CODE` was a hand-kept constant: a rebuilt payload kept the old code while `BUILD` moved, so `/debug` named a
build that was not serving. These tests pin the rule that replaced it - the code is derived from the modules, and the
meta record says what the API took - and they run against the committed artifact too, not only a fixture.
"""

import hashlib
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_the_deployed_payload as S  # noqa: E402

BOUNDARY = b'--testboundary'


def body(worker_src: bytes, extra=b'// parse.js\nexport const a = 1;\n') -> bytes:
    meta = json.dumps({'main_module': 'worker.js'}).encode()
    out = bytearray()
    out += BOUNDARY + b'\nContent-Disposition: form-data; name="metadata"\nContent-Type: application/json\n\n' + meta + b'\n'
    out += BOUNDARY + b'\nContent-Disposition: form-data; name="parse.js"\n\n' + extra + b'\n'
    out += BOUNDARY + b'\nContent-Disposition: form-data; name="worker.js"\n\n' + worker_src + b'\n'
    out += BOUNDARY + b'--\n'
    return bytes(out)


WORKER = b"const BUILD='2026-12-01T00:00Z#deadbeef#old-slug';\nconst BUILD_CODE='deadbeef';\nexport default { fetch() {} };\n"


def test_the_stamp_sets_build_and_the_code_that_matches_it():
    stamped, build, code = S.stamp(body(WORKER), '2026-12-15T14:35Z', 'live-count-in-play-now')
    assert build == '2026-12-15T14:35Z#%s#live-count-in-play-now' % code
    assert len(code) == 8 and all(c in '0123456789abcdef' for c in code)
    worker = dict(S.split_parts(stamped)[1])['worker.js']
    assert ("const BUILD='%s';" % build).encode() in worker
    assert ("const BUILD_CODE='%s';" % code).encode() in worker
    assert b'deadbeef' not in worker


def test_the_code_is_the_payload_and_not_the_clock():
    one, _, c1 = S.stamp(body(WORKER), '2026-12-15T14:35Z', 'slug-a')
    two, _, c2 = S.stamp(body(WORKER), '2026-12-16T09:00Z', 'slug-b')
    assert c1 == c2, 'the same modules must fingerprint the same however they are named'
    three, _, c3 = S.stamp(body(WORKER + b'// one more line\n'), '2026-12-15T14:35Z', 'slug-a')
    assert c3 != c1, 'a changed module must fingerprint differently'


def test_a_payload_that_cannot_be_stamped_fails_instead_of_shipping():
    with pytest.raises(SystemExit):
        S.stamp(body(b"const BUILD='x';\nexport default {};\n"), '2026-12-15T14:35Z', 'slug')


def test_the_parts_survive_the_round_trip():
    raw = body(WORKER)
    boundary, parts = S.split_parts(raw)
    assert [n for n, _ in parts] == ['metadata', 'parse.js', 'worker.js']
    again = S.split_parts(S.join_parts(boundary, parts))[1]
    assert [(n, hashlib.sha256(b).hexdigest()) for n, b in parts] == [(n, hashlib.sha256(b).hexdigest()) for n, b in again]


def test_the_meta_record_names_the_bytes_and_keeps_what_it_replaced():
    stamped, build, _code = S.stamp(body(WORKER), '2026-12-15T14:35Z', 'slug')
    old = {'sha256': 'a' * 64, 'bytes': 1, 'build': 'old', 'taken_at_utc': '2026-12-14T00:17:44Z', 'superseded': []}
    new = S.record_meta(old, stamped, build, 'etag-123', '2026-12-15T14:36:00Z')
    assert new['sha256'] == hashlib.sha256(stamped).hexdigest()
    assert new['bytes'] == len(stamped)
    assert new['build'] == build and new['etag'] == 'etag-123'
    assert [m['name'] for m in new['modules']] == ['parse.js', 'worker.js']
    assert new['modules'][1]['sha256'] == hashlib.sha256(
        dict(S.split_parts(stamped)[1])['worker.js'].rstrip(b'\r\n')).hexdigest()
    assert new['superseded'][0] == {'sha256': 'a' * 64, 'bytes': 1, 'build': 'old', 'recorded_at_utc': '2026-12-14T00:17:44Z'}


def test_the_meta_record_states_the_rule_the_code_applies():
    """Owner 2026-12-16 18:21: the record described a worker-module-only sha while the code hashed the modules.

    The rule in the file is what a later reader trusts, so it is written from the same constant the stamping uses,
    and BUILD_CODE is checked against the one function both stampers call.
    """
    stamped, build, code = S.stamp(body(WORKER), '2026-12-15T14:35Z', 'slug')
    old = {'sha256': 'a' * 64, 'bytes': 1, 'build': 'old', 'superseded': []}
    new = S.record_meta(old, stamped, build, 'etag-123', '2026-12-15T14:36:00Z')
    assert new['build_tag_rule'] == S.BUILD_TAG_RULE
    assert 'every module body' in new['build_tag_rule'], 'the rule has to say what it hashes'
    assert 'metadata part are not in it' in new['build_tag_rule'], 'the rule has to say what it leaves out'
    assert new['code_sha_rule'] == 'modules only, see BUILD_TAG_RULE'
    assert code == S.build_code(stamped), 'BUILD_CODE %s is not the module fingerprint %s' % (code, S.build_code(stamped))


def test_the_committed_payload_carries_a_code_that_matches_its_build():
    """The artifact on disk, not a fixture: whatever is committed must not name a build it is not."""
    path = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
    if not os.path.exists(path):
        pytest.skip('no committed payload in this tree')
    raw = open(path, 'rb').read()
    worker = dict(S.split_parts(raw)[1])['worker.js']
    build = S.re.findall(rb"const BUILD='([^']*)';", worker)[0].decode()
    code = S.re.findall(rb"const BUILD_CODE='([^']*)';", worker)[0].decode()
    parts = build.split('#')
    assert code == parts[1], 'BUILD %s names code %s but BUILD_CODE is %s' % (build, parts[1], code)
    assert code == S.build_code(raw), 'BUILD_CODE %s is not the fingerprint of the modules it is stamped on' % code


def test_a_module_that_ends_with_a_blank_line_hashes_like_the_payload_test_hashes_it():
    """goals_merge.js came out 9305bcae in the meta while the payload held b85e9f30: one trailing blank line."""
    raw = body(WORKER, extra=b'// parse.js\nexport const a = 1;\n\n')
    parts = S.split_parts(raw)[1]
    got = {m['name']: m['sha256'] for m in S.module_hashes(parts)}
    parse = dict(parts)['parse.js']
    assert got['parse.js'] == hashlib.sha256(parse.rstrip(b'\r\n')).hexdigest()
    assert got['parse.js'] != hashlib.sha256(parse).hexdigest(), 'the trailing blank line must not reach the hash'
