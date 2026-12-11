"""Which script a published name is written in.

A field called player_ar that holds "Jean Claude Girumugisha" makes every reader that filters on Arabic treat a Latin
name as an Arabic one, and puts Latin on a card that is otherwise Arabic.

Owner rule 2026-12-11 (parent): a field named `_ar` never carries a Latin spelling at all. The Latin name goes in the
Latin field, the `_ar` field is null, and the row says what is missing (`name_needs_arabic`). This module answers
*which script a value is in* - the question a writer asks before it decides where the value belongs - and it is not a
licence to publish Latin under an Arabic field name, which is what the earlier policy here read as.
"""
import re

_ARABIC = re.compile(r"[\u0600-\u06FF]")


def script_of(name):
    """'ar', 'latin', or None when there is no name at all."""
    if not isinstance(name, str):
        return None
    text = name.strip()
    if not text:
        return None
    if _ARABIC.search(text):
        return "ar"
    if re.search(r"[A-Za-z]", text):
        return "latin"
    return None
