"""One matcher for a person's name: the rule the details lane already measured, in one place.

Owner 2026-12-10 (recorded on the person-name todo): the same rule had 49 local copies across `scripts/`, and the
two that were live answered differently - `build_match_center.fold_person_name` folded a name to a key and stripped
a leading `ال`, `build_match_details_feed.same_name` folded a name and then accepted 0.8 similarity. A commentator
the centre called one man could be two men on the details card, and nothing said which answer the repo meant.

Owner 2026-12-15 (parent): `same_name` is the one matcher, `fold_person_name` goes, and its nine call sites in the
centre call `same_name`. So the rule below is `build_match_details_feed.same_name` moved here unchanged - not a new
rule written beside it:

    norm(name)          the comparison form: the letters folded, the harakat off, the words kept
    same_name(a, b)     the same form, or 0.8 similarity between two forms

The 0.8 bar is the measured one. On the six pairs the todo records, this rule joins `المبروكي`/`مبروكي`,
`عبدالله الغامدي`/`عبد الله الغامدي`, `جواد بدة`/`جواد بده` and `علي الحسن`/`علي حسن`, and it refuses
`محمد بركات`/`جواد بده` and `عامر عبدالله`/`مشاري القرني`.

`ar_text` is not touched and `ال` is not stripped here. The fold belongs to `ar_text`, which 43 modules read, and a
shared fold that ate the article would change 276 comparison sites at once for a rule nobody measured there. That is
why the article rule the centre used to carry is gone with `fold_person_name`: the similarity bar is what joins
`المبروكي` and `مبروكي` here, and it is measured.

A place is not a person, and the reason is measured: 105 stadium pairs and 32 referee pairs sit in the 0.8-1.0 band
and every one of them is the same venue spelled twice, while 2 of 4 commentator pairs matched wrongly at the same
bar. The place matcher is a separate question and stays deferred; it is not this file.
"""
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

# The bar `build_match_details_feed.same_name` was measured at on 2026-12-10, kept here so the rule has one number
# instead of one per caller.
SIMILARITY = 0.8


def norm(name):
    """The comparison form of a name: the letters folded, the harakat off, the words kept.

    The options are the ones the details lane compared names with: the wide mark range (a page can carry a Quranic
    annotation mark), and the `استاد` prefix dropped, because a stadium written with and without it is one stadium.
    """
    return ar.fold(name, form=None, marks=ar.MARKS_WIDE, keep='all', strip_after=r'^(ال)?استاد\s+')


def same_name(a, b):
    """Are these two spellings the same name? The same comparison form, or 0.8 similarity between two of them."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= SIMILARITY
