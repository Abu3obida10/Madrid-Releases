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
STAMP_FIELDS = ("updated", "updated_at", "generated_at", "generated", "generated_utc", "refreshed_at", "cycle_at")

# The pair this repo's writers move by default, and the second name a file may carry for the same instant.
WRITE_STAMPS = ("updated", "updated_at")
MIRROR_FIELDS = ("generated_at",)

# Service fields: written by the writer, describing the write rather than the rows. Each group keeps its own name
# because a reader auditing a file needs to see it by name, and all of them are stripped from a body before it is
# compared:
#   served_at_utc   the instant the live lane's served header was stamped
#   age_s           the age that header measured, in seconds
#   stale_ms        staleness of the row the header describes, in milliseconds
#   lane_state      the lane's own state word at write time
#   last_read_utc   when the source was last read for this write
SERVE_FIELDS = ("served_at_utc", "age_s", "stale_ms", "lane_state", "last_read_utc")
#   built_from_sha  the revision whose code produced these bytes
WRITER_FIELDS = ("built_from_sha",)
#   guard           the document-level list of rows a guard held this cycle
GUARD_FIELDS = ("guard",)
#   heartbeat_at    the writer's own pulse, not a read of the source
HEARTBEAT_FIELDS = ("heartbeat_at",)
SERVICE_FIELDS = SERVE_FIELDS + WRITER_FIELDS + GUARD_FIELDS + HEARTBEAT_FIELDS

# Source facts, not write stamps, and the opposite of one: they move because the source said something new, so
# stripping them from a body would hide a real change. Kept in their own definition so the two can never be merged
# by accident.
#   read_at_utc      when the source was read and answered
#   changed_at_utc   when the source says its own value changed
#   score_as_of_utc  the instant the score it reports was true
SOURCE_READ_FIELDS = ("read_at_utc", "changed_at_utc", "score_as_of_utc")

# Everything a body comparison ignores: the write stamps plus the fields that describe the write.
BODY_IGNORED_FIELDS = STAMP_FIELDS + SERVICE_FIELDS

# Every field a file may carry that names an instant. A reader asking "what time does this file report for itself"
# takes the first one present from here; a reader asking "did the body change" strips BODY_IGNORED_FIELDS.
REPORTED_TIME_FIELDS = STAMP_FIELDS + SERVICE_FIELDS + SOURCE_READ_FIELDS
