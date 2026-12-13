"""team_crests.json is written from source reads and now carries the age marker the app measures.

`scripts/build_crests.py` reads ys team pages (urllib, CRESTS_BUDGET seconds of network) and wrote its
JSON with no marker of when. The guard found it among four published files with no read stamp, and
nobody could say when its data was last read.

The marker goes through `feed_stamp.stamp_generated`, the one function that writes it. A second writer
with its own copy of the rule is how one definition becomes three that disagree - that is what happened
to `build_match_h2h.py` and `arabic_names_from_map.py` before commit 880467864.

`build_expected_lineups.py` is not checked here: the lane that owns it already stamps it through the same
function.
"""
import importlib.util
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"


def test_build_crests_stamps_through_the_one_function():
    text = (SCRIPTS / "build_crests.py").read_text(encoding="utf-8")
    assert "import feed_stamp" in text, "the writer does not import the one stamp function"
    assert "feed_stamp.stamp_generated(doc)" in text, "the writer does not call it"


def test_the_stamp_is_set_before_the_dump():
    lines = (SCRIPTS / "build_crests.py").read_text(encoding="utf-8").splitlines()
    stamp = [i for i, l in enumerate(lines) if "stamp_generated(doc)" in l]
    dump = [i for i, l in enumerate(lines) if "json.dump(doc" in l]
    assert stamp, "no stamp line"
    assert dump, "no dump line"
    assert min(stamp) < max(dump), "the stamp is set after the dump: the file would be written without it"


def test_the_guard_refuses_the_build_stamp_and_takes_the_read_ones():
    """`generated_utc` says when the file was built, not when anything was read.

    Owner 2026-12-13 (parent): this test used to ask that `generated_utc` be one of the guard's read keys, and the
    guard dropped it on purpose (70c88bf) because accepting it made the freshness gate measure the age of the build
    instead of the age of the read. The test was re-writing the defect it was written beside, and it never ran, so
    nobody saw it argue. What it asks now is the rule the guard keeps: a build stamp is not a read stamp, and the
    stamps a reader leaves are the ones counted.
    """
    spec = importlib.util.spec_from_file_location("guard_read_at", SCRIPTS / "guard_read_at.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "generated_utc" not in mod.READ_KEYS, \
        "a build stamp is not a read stamp: accepting it makes the freshness gate measure the build, not the read"
    for key in ("last_read_at", "source_read_utc", "read_at_utc"):
        assert key in mod.READ_KEYS, "the guard does not count the stamp a reader leaves: %s" % key
