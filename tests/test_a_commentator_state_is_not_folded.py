"""Three findings the commentators page can make are three states, and a name silences all of them.

On 2026-12-13 the lane wrote 437 rows with four values in `commentator_state`, while
`merge_commentator_fill_row` read only `state` and understood two. Merging the file as it was would have
written «لم يُعلن المعلق بعد» on 296 rows the page never reached and 26 rows whose page listed nobody -
a claim the source never made.

The other half is the screen: four centre rows carry a name from the weekly page while their own match
page printed "not listed". The card prints the name and the sentence under it, and the reader takes the
sentence. So a status sentence is forbidden on a row that carries a name - not outweighed by the name.
The finding is kept in `read_evidence` for whoever asks, and nothing is printed over the name.
"""
import importlib.util
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SCRIPT = SCRIPTS / "merge_channel_fill.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _merge():
    spec = importlib.util.spec_from_file_location("merge_channel_fill", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _row(**over):
    r = {"match_key": "2026-12-13|18:30|ys:1|ys:2", "read_at": "2026-12-13T15:00:00Z",
         "page_url": "https://example.test/page"}
    r.update(over)
    return r


def test_beyond_the_source_horizon_writes_nothing_at_all():
    m = _merge()
    centre = {}
    wrote = m.merge_commentator_fill_row(centre, _row(state="not_published_yet",
                                                     commentator_state="beyond_source_horizon"))
    assert wrote == []
    assert "commentator_state" not in centre, "a date the page never reached is not a finding about a commentator"
    assert "commentator_note_ar" not in centre


def test_not_listed_says_the_page_listed_nobody():
    m = _merge()
    centre = {}
    m.merge_commentator_fill_row(centre, _row(state="not_published_yet", commentator_state="not_listed",
                                              display="مفيش معلق مدرج على الصفحة"))
    assert centre["commentator_state"] == "not_listed"
    assert centre["commentator_note_ar"] == "مفيش معلق مدرج على الصفحة"
    assert centre["commentator_source_url"] == "https://example.test/page"
    assert centre["commentator_read_at_utc"] == "2026-12-13T15:00:00Z"


def test_not_announced_yet_keeps_the_pending_note():
    m = _merge()
    centre = {}
    m.merge_commentator_fill_row(centre, _row(state="not_published_yet", commentator_state="not_announced_yet",
                                              display="لم يُعلن المعلق بعد"))
    assert centre["commentator_state"] == "not_published_yet"
    assert centre["commentator_note_ar"] == "لم يُعلن المعلق بعد"


def test_display_is_what_reaches_the_card_and_is_preferred():
    m = _merge()
    centre = {}
    m.merge_commentator_fill_row(centre, _row(state="not_published_yet", commentator_state="not_listed",
                                              display="الجملة اللي بتوصل للكارت", note_ar="جملة تانية"))
    assert centre["commentator_note_ar"] == "الجملة اللي بتوصل للكارت"


def test_a_row_that_carries_a_name_gets_no_status_sentence():
    # the four rows: a name from the weekly page, and a match page that printed "not listed"
    m = _merge()
    centre = {"commentator_ar": "فهد عريشي"}
    wrote = m.merge_commentator_fill_row(centre, _row(state="not_published_yet", commentator_state="not_listed",
                                                      display="مفيش معلق مدرج على الصفحة"))
    assert "commentator_note_ar" not in centre, "a sentence under a name is what the reader takes"
    assert centre["commentator_ar"] == "فهد عريشي", "the name is untouched"
    assert "not_listed" not in wrote
    assert centre["read_evidence"]["lane_page_printed_no_name"] is True
    assert centre["read_evidence"]["lane_status_withheld"] == "not_listed"


def test_a_name_on_a_pair_also_silences_the_sentence():
    m = _merge()
    centre = {"pairs": [{"channel": "ON Sport", "commentator": "بلال علام"}]}
    m.merge_commentator_fill_row(centre, _row(state="not_published_yet", commentator_state="not_announced_yet",
                                              display="لم يُعلن المعلق بعد"))
    assert "commentator_note_ar" not in centre
    assert centre["read_evidence"]["lane_status_withheld"] == "not_announced_yet"


def test_an_unknown_state_fails_instead_of_being_folded_into_pending():
    m = _merge()
    with pytest.raises(ValueError):
        m.merge_commentator_fill_row({}, _row(state="not_published_yet", commentator_state="something_new"))


def test_announced_still_writes_the_name():
    m = _merge()
    centre = {}
    m.merge_commentator_fill_row(centre, _row(state="announced", commentator_state="announced",
                                              primary={"commentator_ar": "حفيظ دراجي"}))
    assert centre["commentator_ar"] == "حفيظ دراجي"
    assert centre["commentator_state"] == "announced"
