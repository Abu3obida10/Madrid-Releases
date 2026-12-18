"""The one place that names the write stamp.

A stamp is a field that moves whenever the file is written, whatever its rows say. A comparison that asks "did the
body change" has to remove every one of them: a re-stamp is not a new body, and a body that changed under an
unmoved stamp is a change nobody sees.

2026-12-10: this list lived in seven modules and they disagreed. `generated_at` was a mirror in one and a stamp in
four, so "did this file change" depended on which reader asked: the audit asked the module that called it a mirror,
found the stamp standing still and passed a file whose body had moved. There is one list now, and a reader that
keeps its own copy of it is the defect this module exists to stop.
"""

# A write stamp: it moves on every write, so it says nothing about the body. A file that carries more than one of
# these names carries the same instant in each - one write, one clock read - so a reader that takes the first one
# present gets the same answer whichever name the file happens to use.
# 2026-12-18 (parent 09:10 Cairo): `generated_at_utc` was missing and a published file carries it - measured on
# the tree, 75 root JSON files: `match_satellite.json` carries `generated_at_utc` at its top level and nothing
# else does. A copy in `lane_failure_guard.py` had it; the definition did not, so the copy was right about this
# field and the definition was short.
#
# `last_read_at` was the other name that copy carried, and it does NOT belong here: it is the read clock, which
# this module already defines (READ_CLOCK_FIELDS below) and which is deliberately not a write stamp - a cycle
# that reads and finds nothing new moves it and nothing else. Adding it here would make "did the body change"
# strip the one field that says the file was read. The copy mixed two questions; the answer is two lists, not
# one longer one.
STAMP_FIELDS = ("updated", "updated_at", "generated_at", "generated", "generated_utc", "generated_at_utc",
                "refreshed_at", "cycle_at")

# The pair this repo's writers move by default, and the second name a file may carry for the same instant.
WRITE_STAMPS = ("updated", "updated_at")

# 2026-12-13 (owner): the name that says what it is. `updated` and `updated_at` are the two names the tree already
# carries for this instant; neither says whether it moved because the rows moved or because the writer re-stamped.
# `content_updated_at` is set by the same call to the same instant, and it is the name a gate compares.
CONTENT_STAMP_FIELD = "content_updated_at"
# 2026-12-13 (parent 03:51Z): the name the app measures a file's age by, in every file it reads. `match_center.json`
# carried `updated_at` alone while the files beside it carried `generated_utc`, so the app had no clock for the one
# file it draws first.
GENERATED_FIELD = "generated_utc"
WRITE_STAMPS = WRITE_STAMPS + (CONTENT_STAMP_FIELD,)
MIRROR_FIELDS = ("generated_at",)

# Service fields: written by the writer, describing the write rather than the rows. Each group keeps its own name
# because a reader auditing a file needs to see it by name, and all of them are stripped from a body before it is
# compared:
#   served_at_utc   the instant the live lane's served header was stamped
#   age_s           the age that header measured, in seconds
#   stale_ms        staleness of the row the header describes, in milliseconds
#   lane_state      the lane's own state word at write time
#   last_read_utc   the read clock, as the live lane's header carries it
SERVE_FIELDS = ("served_at_utc", "age_s", "stale_ms", "lane_state", "last_read_utc")
#   built_from_sha  the revision whose code produced these bytes
WRITER_FIELDS = ("built_from_sha", "built_from_sha_state")
#   guard           the document-level list of rows a guard held this cycle
GUARD_FIELDS = ("guard",)
#   heartbeat_at    the writer's own pulse, not a read of the source
HEARTBEAT_FIELDS = ("heartbeat_at",)
#   write_attempt   the guard's own record of the last attempt to write this file (scripts/write_attempt.py). It
#                   carries the instant of the attempt, so leaving it in a body comparison would move every feed's
#                   marker on every cycle and make a build that changed nothing look like a change. It describes the
#                   write, not the rows, which is what puts it here rather than in the content.
ATTEMPT_FIELDS = ("write_attempt",)
SERVICE_FIELDS = SERVE_FIELDS + WRITER_FIELDS + GUARD_FIELDS + HEARTBEAT_FIELDS + ATTEMPT_FIELDS

# The read clock: when this file's sources were last read, whether or not they said anything new. It is not a write
# stamp and it is not content - a cycle that reads and finds nothing new moves this and nothing else, which is how a
# stalled lane stops looking like an unchanged file.
#
# One name going forward. Four names carry this fact in the tree today (`last_read_at`, `last_read_utc`, `read_at`,
# `read_at_utc`), and a reader that knows only one of them reports a file as never read. `last_read_at` is the name
# every writer moves to; the older names stay readable until the files that carry them are migrated.
READ_CLOCK_FIELDS = ("last_read_at", "last_read_utc", "read_at", "read_at_utc")

# 2026-12-16 (parent): الختم اللي بيقول إن الصفحة اللي ورا الصف اتقريت — لكل صف على حدة. الملف بياخد
# `last_read_at` = أقصى واحد فيهم (feed_stamp.stamp_from_rows). الأسماء مرتّبة بالأولوية.
ROW_READ_FIELDS = ("fetched_at", "read_at_utc", "read_at")
READ_CLOCK_FIELD = READ_CLOCK_FIELDS[0]

NOT_MEASURED = "not_measured"


def stamp_state(doc):
    """("write_stamp" | "read_clock" | "not_measured", field, value) for a published document.

    Owner 2026-12-18 (parent 09:10 Cairo): «كل ملف منشور فيه حقل ختم لازم الحارس يلاقيه. لو ملف مالوش ختم خالص، ده مش
    «صفر»، ده not_measured.» A missing stamp is a fact to state, not a zero to compare against an age limit: a file
    nothing stamped would otherwise read as "stamped at the epoch" - infinitely old, or with a careless caller,
    infinitely fresh.

    The two questions stay two: a write stamp answers "when was this written", a read clock answers "when was this
    read", and the caller is told which one it got.
    """
    if not isinstance(doc, dict):
        return NOT_MEASURED, "not a document", None
    for field in STAMP_FIELDS:
        if doc.get(field):
            return "write_stamp", field, doc[field]
    for field in READ_CLOCK_FIELDS:
        if doc.get(field):
            return "read_clock", field, doc[field]
    return NOT_MEASURED, "carries none of %d write stamps and none of %d read clocks" % (
        len(STAMP_FIELDS), len(READ_CLOCK_FIELDS)), None

# Source facts, not write stamps, and the opposite of one: they move because the source said something new, so
# stripping them from a body would hide a real change. Kept in their own definition so the two can never be merged
# by accident.
#   the read clock    when the source was last read, whatever it answered
#   changed_at_utc    when the source says its own value changed
#   score_as_of_utc   the instant the score it reports was true
SOURCE_READ_FIELDS = READ_CLOCK_FIELDS + ("changed_at_utc", "score_as_of_utc")

# Everything a body comparison ignores: the write stamps and the fields that describe the write. The read clock is
# deliberately NOT here: a file whose only change is `last_read_at` is a file that must be committed, because that
# commit is the only way a reader learns the lane is alive. `save_feed` leaves it out of its own change test instead.
BODY_IGNORED_FIELDS = STAMP_FIELDS + SERVICE_FIELDS

# Every field a file may carry that names an instant. A reader asking "what time does this file report for itself"
# takes the first one present from here; a reader asking "did the body change" strips BODY_IGNORED_FIELDS.
REPORTED_TIME_FIELDS = STAMP_FIELDS + SERVICE_FIELDS + SOURCE_READ_FIELDS


def generated_now():
    """The instant `generated_utc` carries: a plain ISO second, never the `#hash` collision marker.

    A file written outside `feed_stamp.save_feed` still has to carry the clock the app measures its age by, and the
    format lives here so it is one string and not five.
    """
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
