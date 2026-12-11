"""Which script a published name is written in.

A field called player_ar that holds "Jean Claude Girumugisha" makes every reader that filters on Arabic treat a Latin
name as an Arabic one, and puts Latin on a card that is otherwise Arabic. The name stays - a real Latin name is better
than no name - and the field says what it is, so the reader decides instead of guessing from the field's name.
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
