"""The read-stamp guard measures what a reader gets, and says "not measured" instead of "clean".

Three failures on 2026-12-13 are the reason for each case below: a count taken from the repo copy
while the route served a different response; a zero that meant "nothing was read"; and a `grep`
that found a key in a 7 MB file that the parsed object did not have.
"""
import importlib.util
import pathlib

import pytest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "guard_read_at.py"


def _guard():
    spec = importlib.util.spec_from_file_location("guard_read_at", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def loader_from(mapping):
    def load(name):
        if name not in mapping:
            raise LookupError("missing")
        return mapping[name]

    return load


def test_every_accepted_spelling_counts_as_a_stamp():
    g = _guard()
    for key in g.READ_KEYS:
        result = g.check(loader_from({"match_live.json": {key: "2026-12-13T00:00:00Z"}}), names=("match_live.json",))
        assert result["count"] == 0, key
        assert result["checked"] == 1


def test_a_file_with_no_stamp_is_named_not_just_counted():
    g = _guard()
    result = g.check(
        loader_from({"match_live.json": {"rows": []}, "match_center.json": {"read_at_utc": "x"}}),
        names=("match_live.json", "match_center.json"),
    )
    assert result["count"] == 1
    assert result["missing_read_at"] == ["match_live.json"]


def test_a_missing_file_is_not_an_unstamped_file():
    g = _guard()
    result = g.check(loader_from({}), names=("team_crests.json",))
    assert result["missing_read_at"] == []
    assert result["absent"] == ["team_crests.json"]
    assert result["checked"] == 0


def test_nothing_measured_is_none_not_zero():
    # the one answer that must never be wrong: zero problems out of zero files reads as clean
    g = _guard()
    result = g.check(loader_from({}), names=("team_crests.json", "match_live.json"))
    assert result["checked"] == 0
    assert result["count"] is None


def test_a_null_stamp_does_not_count_as_a_stamp():
    g = _guard()
    result = g.check(loader_from({"match_live.json": {"read_at_utc": None}}), names=("match_live.json",))
    assert result["count"] == 1


def test_derived_and_generated_files_are_left_out_with_a_reason():
    g = _guard()
    result = g.check(
        loader_from({"match_live.json": {"read_at_utc": "x"}}),
        names=("match_live.json", "match_satellite_verified.json", "live_ticks.json"),
    )
    assert result["derived_from_files"] == ["match_satellite_verified.json"]
    assert result["generated_per_request"] == ["live_ticks.json"]
    assert result["checked"] == 1


def test_a_substring_in_the_text_is_not_a_key():
    # the grep that lied: the key was inside a row's text, not in the object
    g = _guard()
    payload = {"note": "rows carry read_at_utc after the overlay", "matches": [{"read_at_utc": "x"}]}
    result = g.check(loader_from({"match_center.json": payload}), names=("match_center.json",))
    assert result["count"] == 1, "a mention of the key is not the key"


def test_the_ratchet_passes_on_the_accepted_set(tmp_path):
    g = _guard()
    baseline = tmp_path / "b.json"
    baseline.write_text('{"accepted": {"team_crests.json": {"decided_by": "x", "decided_at": "y"}}}')
    (tmp_path / "team_crests.json").write_text('{"rows": []}')
    rc = g.main(["--dir", str(tmp_path), "--ratchet", "--baseline", str(baseline)])
    assert rc == 0, "an accepted file without a stamp is not a failure"


def test_a_baseline_entry_with_no_signature_is_refused(tmp_path):
    g = _guard()
    baseline = tmp_path / "b.json"
    baseline.write_text('{"accepted": {"team_crests.json": {"why": "no one signed this"}}}')
    (tmp_path / "team_crests.json").write_text('{"rows": []}')
    rc = g.main(["--dir", str(tmp_path), "--ratchet", "--baseline", str(baseline)])
    assert rc == 2, "an entry nobody signed is not an acceptance"


def test_a_ratchet_with_no_baseline_cannot_judge(tmp_path):
    g = _guard()
    (tmp_path / "match_live.json").write_text('{"read_at_utc": "x"}')
    rc = g.main(["--dir", str(tmp_path), "--ratchet", "--baseline", str(tmp_path / "missing.json")])
    assert rc == 2


def test_a_declared_row_rule_is_read_from_the_rows():
    # 2026-12-17 (parent 10:25 Cairo): match_channels.json writes state_as_of on every row and nothing at the root.
    # Its rule says so, and the guard reads that path.
    g = _guard()
    payload = {"matches": [{"match_key": "a", "state_as_of": "2026-12-17T04:41:38Z"},
                           {"match_key": "b", "state_as_of": "2026-12-17T04:42:14Z"}]}
    result = g.check(loader_from({"match_channels.json": payload}), names=("match_channels.json",))
    assert result["count"] == 0
    assert result["row_stamped"] == [{"file": "match_channels.json", "rule": "rows[].state_as_of",
                                      "key": "state_as_of", "newest": "2026-12-17T04:42:14Z"}]


def test_a_root_rule_does_not_look_into_the_rows():
    # the same shape under a file whose rule is the root: the row stamp is not the file's read, and nothing searches
    g = _guard()
    payload = {"matches": [{"match_key": "a", "state_as_of": "2026-12-17T04:41:38Z"}]}
    result = g.check(loader_from({"match_center.json": payload}), names=("match_center.json",))
    assert result["count"] == 1
    assert result["missing_read_at"] == ["match_center.json"]


def test_a_published_file_with_no_declared_rule_is_red():
    # an undeclared file is not "unread": the guard says it has no rule to read it by
    g = _guard()
    result = g.check(loader_from({"nobody_declared_this.json": {"generated_utc": "x"}}),
                     names=("nobody_declared_this.json",))
    assert result["undeclared"] == ["nobody_declared_this.json"]
    assert result["count"] == 1, "an undeclared file is a failure, not an absence"
