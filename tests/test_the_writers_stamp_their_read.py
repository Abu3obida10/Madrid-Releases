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


def test_the_guard_accepts_the_field_the_stamp_function_writes():
    spec = importlib.util.spec_from_file_location("guard_read_at", SCRIPTS / "guard_read_at.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "generated_utc" in mod.READ_KEYS, "the guard would not count the field the writers actually set"
    assert "read_at_utc" in mod.READ_KEYS
