#!/usr/bin/env python3
"""One owner for a commentator, and a lane label so a wrong name can be corrected.

Owner 2026-12-07 (parent): a commentator is the one name on the card a viewer will call wrong out
loud, and on a pair it had the defect the club name had in the scorers lane - it was written only
into an empty field, so the first name a pair was given was the name it kept and a page that later
named somebody else could never reach it. Every pair now says which lane named its commentator, that
lane is asked again on every build and may replace its own older value, and a lower lane never
overwrites a higher one. The name a replacement displaced stays visible as `commentator_previous`.

Lanes, highest first. A page read outranks a value that arrived with no lane at all (`carried`),
which is what a pair or row built before this rule carries.
"""
import re

# 2026-12-18 (parent 15:16 Cairo): a name field carries a name and nothing else. `🎤 حفيظ دراجي` reached
# `commentator_ar` on the published centre and the card drew the microphone beside the slot; measured the same
# hour, one row in 880 carried a symbol in the name, none in match_channels.json, and the ysscores page for the
# same fixture prints it bare - so the symbol is decoration a source or a stored listing kept, not part of any
# name. It also broke matching: `🎤 حفيظ دراجي` != `حفيظ دراجي`, so the row counted as "not the same name" and
# fell back to the schedule's spelling. Letters and spaces, plus the three marks a name can need.
_NAME_KEEP = re.compile(r"[^\w\s.'\-]", re.UNICODE)


def clean_name(value):
    """The name in `value`, with everything that is not part of a name taken out.

    Emoji, symbols, brackets and the marks a site puts beside a name all go. Nothing is invented: a value that
    is only decoration comes back empty, and the caller then writes nothing rather than a made-up name.
    """
    s = _NAME_KEEP.sub('', value or '')
    return re.sub(r'\s+', ' ', s).strip()


PAIR_LANE_RANK = {
    'name_correction': 5,
    'tvguide': 3,
    'ysscores': 3,
    'carried': 1,
}
PAIR_LANE_UNKNOWN = 2


def _rank(obj, source_key):
    lane = obj.get(source_key)
    if not lane:
        return PAIR_LANE_RANK['carried']
    return PAIR_LANE_RANK.get(lane, PAIR_LANE_UNKNOWN)


def set_commentator(obj, value, lane, field='commentator', source_key='commentator_source',
                    previous_key='commentator_previous', force=False):
    """Write a commentator from the lane that read it. Returns True when the value moved.

    The lane that named the value is recorded on the object. The same lane may correct its own older
    value on a later build; another lane only reaches the field when it ranks higher.

    `force` is for the one case where the field the name describes has itself changed: when a row's
    channel moves to another pair, a name read for the old channel is not a name for the new one, so
    the row's commentator follows its channel. The displaced name is still kept as the previous one.
    """
    # 2026-12-18 (parent 15:16 Cairo): every lane writes through here, so the name is cleaned in one place
    # instead of in each parser - the strip at the parser only covered a fresh read and let the stored listing's
    # decorated value through. A value that is only symbols cleans to '' and writes nothing: the row keeps its
    # state and no name is invented.
    value = clean_name(value)
    if not value:
        return False
    cur = (obj.get(field) or '').strip()
    if cur == value:
        if not obj.get(source_key):
            obj[source_key] = lane
        return False
    same_lane = obj.get(source_key) == lane
    if cur and not same_lane and not force:
        if PAIR_LANE_RANK.get(lane, PAIR_LANE_UNKNOWN) <= _rank(obj, source_key):
            return False
    if cur:
        obj[previous_key] = cur
    obj[field] = value
    obj[source_key] = lane
    return True
