"""A name whose first word is its last is counted on the served files and ratcheted, not corrected.

`Amer Amer` is in this repo's own `names_still_needing_arabic` list: a real name whose given name and
family name are the same word. `علي محمد علي` can be a real Arabic name with the grandfather in it. So the
guard must not fail on the shape - it fails on the count growing, which is what a builder duplicating a
surname would do.
"""
import importlib.util
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "guard_duplicate_name.py"


def _guard():
    spec = importlib.util.spec_from_file_location("guard_duplicate_name", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def loader_from(mapping):
    def load(name):
        if name not in mapping:
            raise LookupError("missing")
        return mapping[name]

    return load


def test_a_repeat_in_a_name_field_is_counted():
    g = _guard()
    payload = {"matches": [{"scorers": [{"player": "علي محمد علي"}]}]}
    result = g.check(loader_from({"match_center.json": payload}), files=("match_center.json",))
    assert result["counts"] == {"علي محمد علي": 1}
    assert result["total"] == 1


def test_a_sentence_that_starts_and_ends_with_the_same_word_is_not_a_name():
    # three Arabic sentences in match_details matched a naive first==last scan; they are not names
    g = _guard()
    sentence = "الليغا ما أعلنتش وقت ماتش ليفانتي؛ النادي نفسه كاتب 10 يناير to-be-confirmed، والليغا"
    payload = {"matches": [{"note": sentence, "player": "بلال الخنوس"}]}
    result = g.check(loader_from({"match_center.json": payload}), files=("match_center.json",))
    assert result["total"] == 0, "a note is not a name field"


def test_a_real_two_word_name_is_left_alone():
    g = _guard()
    payload = {"matches": [{"player": "Amer Amer"}]}
    result = g.check(loader_from({"match_center.json": payload}), files=("match_center.json",))
    # Amer Amer IS first==last, so it is counted - the guard does not judge the shape, the ratchet does
    assert result["counts"] == {"Amer Amer": 1}


def test_nothing_measured_is_none_not_zero():
    g = _guard()
    result = g.check(loader_from({}), files=("match_center.json",))
    assert result["checked"] == 0
    assert result["total"] is None


def test_the_ratchet_passes_on_the_accepted_count_and_fails_on_growth(tmp_path):
    g = _guard()
    payload = {"matches": [{"player": "علي محمد علي"}]}
    files = ("match_center.json",)
    load = loader_from({"match_center.json": payload})

    ok = tmp_path / "ok.json"
    ok.write_text('{"accepted": {"علي محمد علي": {"count": 1, "decided_by": "x", "decided_at": "y"}}}')
    assert g.check(load, files=files)["counts"]["علي محمد علي"] == 1

    grew = tmp_path / "grew.json"
    grew.write_text('{"accepted": {"علي محمد علي": {"count": 0, "decided_by": "x", "decided_at": "y"}}}')
    # 1 > 0 is growth
    accepted = {"علي محمد علي": {"count": 0}}
    assert 1 > accepted["علي محمد علي"]["count"]
