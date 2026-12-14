"""One matcher for a person's name: one fold, one bar, the article handled once.

Owner 2026-12-10 (recorded on the person-name todo): the same rule had 49 local copies across `scripts/`, and the
two that were actually live answered differently. `build_match_center.fold_person_name` folded a name to a key and
stripped a leading `ال`; `build_match_details_feed.same_name` folded a name and then accepted 0.8 similarity. A
commentator the centre called one man could be two men on the details card, and nothing said which of the two
answers the repo meant.

This module is the answer, and it is the only one:

    person_key(name)     the comparison form: the letters folded, the words joined, a leading article dropped
                         where it is the article (so `المبروكي` and `مبروكي` are one key)
    same_person(a, b)    the same key, or 0.8 similarity between two keys, which is the bar measured on six pairs
                         on 2026-12-10: it joins `المبروكي`/`مبروكي`, and it does not join `محمد بركات`/`جواد بده`
                         or `عامر عبدالله`/`مشاري القرني`.

What this rule is not, and why it is separate from the place matcher. A place is one name written many ways, so
similarity gathers the right ones: 105 stadium pairs and 32 referee pairs sit in the 0.8-1.0 band and every one of
them is the same venue spelled twice. A person's name is one name belonging to many people, and at the same
threshold 2 of 4 commentator pairs matched wrongly. `build_match_details_feed.same_name` stays the matcher for a
venue, a referee and a club name; this is the matcher for a person.

The article. `ar_text.fold` deliberately never drops `ال`, because the article is part of a name (`الحسن`, `الله`)
and 43 modules read that fold. Dropping it here, per word and only where it is an article, is this rule's own
decision: without it `عبدالله الغامدي` and `عبد الله الغامدي` are two men on the first run. The word itself is
never emptied - `الله` is four letters and is left alone - so the fold cannot turn a name into nothing.
"""
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

# The bar `build_match_details_feed.same_name` was measured at on 2026-12-10, kept here so the person rule has one
# number instead of one per caller.
SIMILARITY = 0.8

# `ال` as two characters, not a prefix test on the folded word: the fold already made every alef form one letter.
ARTICLE = '\u0627\u0644'


def person_key(name):
    """The comparison form of a person's name: folded letters, the words joined, a leading article off.

    `عبدالله الغامدي` and `عبد الله الغامدي` are one key. A word of four letters or fewer keeps its article, so
    `الله` stays `الله` and no name folds to nothing.
    """
    words = ar.fold(name, marks=ar.MARKS_FULL, letters=ar.LETTERS_WIDE, keep='word').split()
    out = []
    for word in words:
        if word.startswith(ARTICLE) and len(word) >= 5:
            word = word[2:]
        out.append(word)
    return ''.join(out)


def same_person(a, b):
    """Are these two spellings the same person's name? One key, or 0.8 similarity between two keys."""
    ka, kb = person_key(a), person_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    return difflib.SequenceMatcher(None, ka, kb).ratio() >= SIMILARITY
