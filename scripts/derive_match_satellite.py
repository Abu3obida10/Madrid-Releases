#!/usr/bin/env python3
"""Derive match_satellite_verified.json from channels_frequencies.json.

Every tuning number in the output comes from channels_frequencies.json at build
time. Nothing is copied from an earlier build of this file, so the satellite
layer cannot drift from the frequency file: if a transponder moves, the next
build shows the new one, and if the frequency file has no line for a channel the
channel publishes no tuning numbers at all.

Usage:
  python3 derive_match_satellite.py \
      --matches   <previous match_satellite_verified.json or match source> \
      --frequencies <channels_frequencies.json> \
      --out       <match_satellite_verified.json> \
      [--stamp 2026-12-07T03:10:00+02:00]

Taken from the matches file: which channels carry each match, and each
channel's commentator. Taken from the frequency file: satellite, position,
frequency, polarity, symbol rate, FEC and system, one row per satellite line the
frequency file lists for that channel.

Every broadcast row carries one access field, "access", with exactly three
possible values, decided from the frequency file and never from the channel name:

  access: "satellite"  the channel has at least one publishable satellite line;
                       every tuning field on the row was read from
                       channels_frequencies.json in this build
  access: "app"        the channel is marked app-only in the frequency file:
                       a real channel with no transponder, so the row carries
                       the channel name and no satellite, position or frequency
  access: "unknown"    the channel appears in the match but the frequency file
                       proves nothing about how it is delivered (absent from the
                       file, or no publishable satellite line and not marked
                       app-only). Not the same as app: nothing is claimed.

Every row also carries "access_evidence", a short string naming what decided the
value, so the screen is never built on a guess.

A satellite row is never published from a line with no recorded source.
"""
import argparse

import team_name_unify
import hashlib
import json
import re
import os
import sys

# the tree this script reads and writes, the same convention the other builders use (make_state.py:16)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timezone

# The statuses the registry records but declares unfit to print are defined in the module that owns the primary
# flag, not restated here: two copies of one rule drift, and the copy nothing exercises is the one that breaks.
# tests/test_satellite_provenance.py runs this script end to end, so the import cannot go missing unnoticed.
from set_primary_lines import NOT_PRINTED
from write_attempt import nonnull, record_refusal, write_attempt  # the one attempt record every guard writes
from freq_sources import measured_sources, source_names
import published_state as P  # §2.4/§5.2: the access record and the absence dictionary live in one place
import live_window  # the one number that says a started fixture is over; the filter below reads it

# How many matches this layer may lose between two builds before the build refuses to publish. The incident the guard
# below exists for was a second builder writing a different schema to this path, which looked like 73 deleted matches;
# five leaves room for a genuine fixture to leave the window while still catching a layer that came back empty or
# half-built. A drop larger than this writes nothing and exits 3 with the counts on stderr.
GUARD_SLACK = 5

# The count this layer is expected to carry, recorded in a file beside this script so that a fall the inputs explain
# is a commit someone reads rather than a flag someone passes. A build at or above the recorded count publishes; a
# build below it refuses with both numbers. Without a recorded count the guard measures the published file it
# replaces, as it always has. The file is never written by this script: the number moves only when a person commits
# a new one with the reason beside it, so a legitimate shrink is stated once, in public, instead of being waived.
BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "match_satellite_baseline.json")


def split_by_the_followed_list(out_matches, centre_keys, now_iso, window_min):
    """(kept, dropped, kept_inside_the_window) for the centre's followed list.

    Owner 2026-12-17 (parent 23:00 Cairo): the details lane was refused by the content guard on
    `match_satellite_verified.json` - `base_rows 819, local_rows 817`, missing `2026-12-17|20:00|ys:10202|ys:1693`
    and `2026-12-17|20:00|ys:7758|ys:480291`. Both fixtures kicked off at 20:00Z and were still being played when
    the commit was made, so the guard refused them and it was right. The cause was this filter: a row is dropped
    when the centre's followed list does not name it, and the centre in that checkout did not name two matches that
    were on a screen at the time. A list that has not caught up is not proof that the match is not real.

    So the row leaves only when the guard's own rule says it may: its fixture is past the window. A row inside the
    window - started or not yet started - stays in `matches` and is named in the block, so the filter is still
    visible and the served file does not lose a live match.
    """
    kept, dropped, inside = [], [], []
    for om in out_matches:
        if om.get("match_key") in centre_keys:
            kept.append(om)
            continue
        if window_min is None:
            # no window read: nothing is filtered, and nothing is listed as an exception either
            kept.append(om)
            continue
        age = live_window.kickoff_age_min(om, now_iso)
        if age is None or age < window_min:
            kept.append(om)
            inside.append({"match_key": om.get("match_key"), "date": om.get("date"),
                           "competition_ar": om.get("competition_ar"), "home": om.get("home"),
                           "away": om.get("away"), "kickoff_age_min": None if age is None else int(age),
                           "reason": ("not in the centre's followed list, but its fixture is inside the %s min "
                                      "window" % window_min)})
            continue
        dropped.append({"match_key": om.get("match_key"), "date": om.get("date"),
                        "competition_ar": om.get("competition_ar"), "home": om.get("home"),
                        "away": om.get("away"), "broadcast_rows": len(om.get("broadcasts") or [])})
    return kept, dropped, inside


def guard_refusals(new_count, prev_count, floor, floor_reason, prev_path, out, slack,
                   baseline_before=None, baseline_after=None, baseline_lane=None,
                   out_of_scope_count=0):
    """Every reason this rebuild must not be published, one line each, in the order they are checked.

    Empty list means it publishes. Both checks are independent: a count can be under the repo's floor, or a fall
    against the file being replaced, or both, and each says so with its own numbers so a reader can tell which
    rule refused and against what.
    """
    lines = []
    if floor is not None and new_count < floor:
        lines.append("refusing to write %s: %d matches, below the recorded baseline of %d in %s%s. The baseline "
                     "moves only by committing a new count to that file with the reason beside it, so a fall it "
                     "does not explain is not published.\n"
                     % (out, new_count, floor, BASELINE, (" (%s)" % floor_reason) if floor_reason else ""))
    # A match this build keeps out of the file on purpose - the out_of_scope block names every one by key in
    # the same file - is not a match the rebuild lost. The guard measures the fall it cannot account for.
    scope = int(out_of_scope_count or 0)
    if prev_count is not None and new_count + scope < prev_count - slack:
        # A shrink the baseline already wrote down, with the reason beside it, is not a silent one: the file records
        # the transition it explains (before -> after), and a build that lands exactly on that transition is the one
        # the person who committed the baseline was describing. The exception is spent by the publish itself: once
        # the layer is at `after`, prev_count no longer equals `before`, so nothing is excused any more.
        # A recorded transition is a level, not a floor: 329 -> 295, and up to `lane_measured` (296), which is the
        # same commit's own reading of the layer in the lane. Anything above that ceiling is a fall nobody wrote
        # down and is refused like any other, which is the point of recording a number instead of lowering the guard.
        # The ceiling is a NUMBER from the file. The `reason` is prose for a person and is never read here: the first
        # person to reword it must not change what the guard does.
        ceiling = baseline_after
        if baseline_after is not None and isinstance(baseline_lane, int) and baseline_lane >= baseline_after:
            ceiling = baseline_lane
        elif baseline_after is not None:
            lines.append("note: %s records no lane_measured, so %d is the only explained count (tolerance 0)\n"
                         % (BASELINE, baseline_after))
        explained = (baseline_before is not None and ceiling is not None
                     and prev_count == baseline_before and baseline_after <= new_count <= ceiling)
        if explained:
            lines.append("note: %d matches against the %d in %s is a fall of %d, and it is the one recorded in %s "
                         "(before %d, after %d). Publishing it is allowed this once: update or remove that baseline "
                         "in the same commit, because it describes a transition that will have happened.\n"
                         % (new_count, prev_count, prev_path, prev_count - new_count, BASELINE,
                            baseline_before, baseline_after))
        else:
            # The number in the sentence is the one the guard compares: the fall the out_of_scope block does not
            # account for. The raw fall and the explained count are both on the line beside it, so nothing is lost
            # and the sentence says the same thing as the branch it is printed from.
            lines.append("refusing to write %s: %d matches against the %d in %s, a fall of %d (the guard allows "
                         "%d, and the out_of_scope block explains %d of it). A rebuild that loses this many "
                         "matches is a bug in the inputs or a second writer on this path, not a result to "
                         "publish.\n"
                         % (out, new_count, prev_count, prev_path, prev_count - new_count - scope, slack, scope))
    elif prev_count is not None and scope and new_count < prev_count - slack:
        lines.append("note: %d matches against the %d in %s is a fall of %d, and the out_of_scope block "
                     "names the %d match(es) this build keeps out on purpose, so the unexplained fall is "
                     "%d, inside the guard's slack of %d.\n"
                     % (new_count, prev_count, prev_path, prev_count - new_count, scope,
                        max(0, prev_count - new_count - scope), slack))
    return lines


def baseline_floor():
    """(count, reason, before, after, lane_measured) recorded beside this script, or five Nones if nobody has.

    A recorded count that cannot be read is not a pass and not a refusal: it is named on stderr and the guard falls
    back to the published file, because a baseline nobody can parse must not silently become either.
    """
    try:
        with open(BASELINE, encoding="utf-8") as f:
            doc = json.load(f) or {}
    except FileNotFoundError:
        # five values, like every other return here: the caller unpacks five, and a missing baseline used to take the
        # whole build down with a ValueError instead of falling back to the published file.
        return None, None, None, None, None
    except (OSError, ValueError) as e:
        sys.stderr.write("note: %s could not be read (%s), so the guard measures the published file instead\n"
                         % (BASELINE, e))
        return None, None, None, None, None
    count = doc.get("matches")
    if not isinstance(count, int) or count <= 0:
        sys.stderr.write("note: %s carries no usable 'matches' count, so the guard measures the published file "
                         "instead\n" % BASELINE)
        return None, None, None, None, None
    before = doc.get("before") if isinstance(doc.get("before"), int) else None
    after = doc.get("after") if isinstance(doc.get("after"), int) else None
    lane = doc.get("lane_measured") if isinstance(doc.get("lane_measured"), int) else None
    return count, (doc.get("reason") or "").strip(), before, after, lane


def content_stamp(cf):
    """The registry's content, not its bytes. Same definition as check_match_satellite.content_stamp.

    Recorded in the layer as frequencies_sha256 so the guard can ask "was this built from the file in front of me"
    instead of "was this written after it". A clock comparison called two files written seconds apart in the wrong order
    stale for ever; a content comparison is true by construction.
    """
    raw = json.dumps(cf.get("channels") or [], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


DEFAULT_RULE = ("only a channel that appears in channels_frequencies.json or is named by the match "
                "appears; a channel with a satellite line carries that line's tuning numbers, an "
                "app-only channel carries none, and a match left with no channel at all is absent "
                "rather than shown empty")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Arabic names for the spacecraft the frequency file names in Latin. The card is Arabic-first, so it never has to
# translate a satellite name itself, and it cannot invent one: a spacecraft missing here publishes its Latin name.
SAT_AR = {
    "Nilesat 201": "نايل سات ٢٠١", "Nilesat 102": "نايل سات ١٠٢", "Nilesat 103": "نايل سات ١٠٣",
    "Eutelsat 7 West A": "يوتلسات ٧ غرب أ", "Eutelsat 8 West A": "يوتلسات ٨ غرب أ",
    "Eutelsat 8 West B": "يوتلسات ٨ غرب ب",
    "Arabsat Badr 4": "عربسات بدر ٤", "Arabsat Badr 6": "عربسات بدر ٦", "Arabsat Badr 7": "عربسات بدر ٧",
    "Arabsat Badr 8": "عربسات بدر ٨",
    "Es'hail-1": "سهيل ١", "Es'hail-2": "سهيل ٢",
    "Turksat 4A": "تركسات ٤أ", "Turksat 5B": "تركسات ٥ب",
    "Hot Bird 13F": "هوت بيرد ١٣ف", "Hot Bird 13G": "هوت بيرد ١٣ج",
}
POL_AR = {"H": "أفقي", "V": "رأسي", "L": "يساري", "R": "يميني"}


def fmt_num(v):
    """10810, not 10810.0: a card must not print a decimal point the receiver does not show."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f == int(f) else ("%.1f" % f)


def position_norm(p):
    return str(p or "").replace(" ", "").replace("\u00b0", "").upper()


def _row_label(cid, name, row):
    """The label this row is counted under, always a name.

    An unresolved row is counted by its channel name. That name can be missing, and a set that mixes None with
    names cannot be sorted at all - one row with no name used to take the whole build down instead of being
    published as one unknown row. The row's own name, then its Arabic name, then its id, then the internal key:
    the first one that exists is the label.
    """
    for candidate in ((cid if not str(cid).startswith("unresolved:") else None),
                      name, row.get("channel"), row.get("channel_ar"), row.get("channel_id")):
        if candidate:
            return candidate
    return str(cid)


FEED_SCOPE_ORDER = {"arabic": 0, "local": 1, "world": 2}

# §2.4 / §5.2: `access_evidence` is a record, never a sentence. Measured 2026-12-11: 805 of them were prose in 14
# distinct sentences, and none could be recounted by a guard. This counter is per run: what was built, and what could
# not be built and why - a conversion that silently degrades to "805 became records" is the same lie as a green guard.
EVIDENCE = {"records": 0, "unconverted": 0, "unmapped": 0, "why": []}


def evidence(reader, read_name, read_at, key, matched_by, state, reason=None, detail=None, witnesses=None):
    """One access record, or a record that says why it could not be built.

    A record that cannot be built is still a record: `not_read` with the reason beside it, and counted. The
    alternative - falling back to the sentence this replaces - is the defect, so the fallback is a record too.
    """
    try:
        rec = P.access_evidence(reader, read_name, read_at, key, matched_by, state, reason=reason,
                                detail=detail, witnesses=witnesses)
        EVIDENCE["records"] += 1
        return rec
    except P.ContractError as exc:
        EVIDENCE["unconverted"] += 1
        if len(EVIDENCE["why"]) < 20:
            EVIDENCE["why"].append({"key": key, "reader": reader, "why": str(exc)})
        # 2026-12-12 (parent): this fell back to `reason: read_failed`, which says the read failed. It did not: the
        # read happened and the record could not be built, which is a different fact and a worse one to get wrong -
        # `read_failed` sends a reader to re-run a read that already worked. `read_failed` is kept for the case it
        # names (an exception, a timeout, a 404); a record that cannot be built says `unclassified`, and the state it
        # was asked for is kept in the detail so the next reader sees what was lost.
        return {"reader": reader, "read": read_name, "read_at_utc": str(read_at or ""),
                "looked_up": {"key": "" if key is None else str(key), "matched_by": matched_by},
                "state": "not_read", "reason": "unclassified",
                "detail": "the record could not be built: %s (asked for state %r)" % (exc, state)}


def feed_evidence(c, name, state, feed_read_at):
    """The access record for a feed channel that carries no satellite line."""
    key = c.get("channel_id") or name
    matched_by = "channel_id" if c.get("channel_id") else "name"
    common = dict(key=key, matched_by=matched_by)
    if "app_only" in state or str(c.get("access")) == "app":
        return evidence("channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                        state="absent", reason="app_only_channel", detail=(c.get("platform") or None), **common)
    if "terrestrial" in state:
        return evidence("channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                        state="absent", reason="terrestrial_channel", **common)
    if state == "no_tuning_line":
        return evidence("channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                        state="absent", reason="no_satellite_line", **common)
    if not state:
        return evidence("channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                        state="not_read", reason="unparseable",
                        detail="the feed gave no state for this channel", **common)
    EVIDENCE["unmapped"] += 1
    return evidence("channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                    state="not_read", reason="unparseable",
                    detail="the feed's own word was %r, which this lane has no mapping for" % (state,), **common)


# Tuning fields a registry line carries and a feed line claims.
TUNING_FIELDS = ("satellite", "position", "frequency_mhz", "polarity", "symbol_rate", "fec", "system")
# Two readings of one carrier sit a few tenths of a megahertz apart; two carriers do not.
FREQUENCY_TOLERANCE_MHZ = 0.5


def correct_feed_line_from_registry(row, lines):
    """Take the satellite and its numbers from the registry when it carries the same transponder.

    The channels feed names a satellite the way the page it was read from does, and those names arrive
    truncated ("Badrsat", "Eutelsat", "Thor") or attached to a position the satellite is not at. When
    channels_frequencies.json carries the same transponder - same position, same polarity, same frequency
    within half a megahertz - the registry's line replaces the feed's, and the row records which registry
    corrected it, so a later reader can see the correction was made and where it came from.

    A feed line the registry does not carry keeps the feed's own numbers and is marked
    `satellite_unverified`: the card can then say it was not confirmed instead of printing a name that
    points at no dish. Owner 2026-12-12 (parent): a line assembled from two sources without saying so is
    worse than a line that admits it is unconfirmed.
    """
    if not lines:
        # nothing in the registry for this channel at all: the feed is the only source, so the row says so.
        row["satellite_unverified"] = True
        return row
    try:
        feed_freq = float(row.get("frequency_mhz"))
    except (TypeError, ValueError):
        return row
    feed_pos = str(row.get("position") or "").strip().upper()
    feed_pol = str(row.get("polarity") or "").strip().upper()
    for line in lines:
        try:
            line_freq = float(line.get("frequency_mhz"))
        except (TypeError, ValueError):
            continue
        if str(line.get("position") or "").strip().upper() != feed_pos:
            continue
        if str(line.get("polarity") or "").strip().upper() != feed_pol:
            continue
        if abs(line_freq - feed_freq) > FREQUENCY_TOLERANCE_MHZ:
            continue
        for field in TUNING_FIELDS:
            if line.get(field) is not None:
                row[field] = line.get(field)
        row["frequency_centre"] = line.get("frequency_centre")
        row["frequency_tune_source"] = line.get("frequency_tune_source")
        row["frequency_source"] = "channels_frequencies.json"
        row["satellite_corrected_from"] = "channels_freq_feed.json"
        return row
    row["satellite_unverified"] = True
    return row


# A satellite name the feed carries truncated to the operator or to a family without its number. These are the
# words that reached the published file as if they named a satellite (measured 2026-12-13: 102 broadcast rows).
TRUNCATED_SATELLITE_NAMES = {
    "Eutelsat", "Thor", "Astra", "Hotbird", "Hot Bird", "Al Yah", "Amos", "Turksat", "T\u00fcrksat",
    "Thaicom", "SES", "Badrsat", "Hellas Sat", "Azerspace", "Intelsat", "Nilesat", "Badr", "Express",
}

LISTING = os.path.join(ROOT, "data", "satellite_names_from_listing.json")
# One frequency written two ways is one carrier when the two readings sit inside this window: 1 MHz is the tolerance
# build_kingofsat_channels.py already uses for the same comparison (owner 2026-12-07), and it is deliberately wider
# than the 0.5 MHz the registry correction uses, because a listing prints a two-decimal centre and the feed prints
# the integer a viewer types.
LISTING_TOLERANCE_MHZ = 1.0
_LISTING = None


def listing_rows():
    """The transponder names a listing read, or nothing when the table is absent.

    A missing file means no listing source, never a crash: the row keeps `satellite_unverified` and the card says so.
    """
    global _LISTING
    if _LISTING is None:
        try:
            _LISTING = load("data/satellite_names_from_listing.json").get("rows") or []
        except Exception:  # noqa: BLE001 - a missing or unreadable table is a state, not a build failure
            _LISTING = []
    return _LISTING


def correct_feed_line_from_listing(row):
    """Replace a truncated satellite name with the satellite the transponder listing names.

    The registry correction above can only fix a line the frequency registry also carries. The channels feed covers
    far more carriers than the registry does - European and Turkish feeds for the same fixtures - so those lines kept
    the feed's own truncated name ("Eutelsat", "Thor", "Astra") and published `satellite_unverified: true` beside a
    name that points at no dish. This is the second source they were missing: same position, same polarity, frequency
    within LISTING_TOLERANCE_MHZ, and the name the listing gives that transponder.

    A row this table does not cover keeps the feed's numbers and its `satellite_unverified` flag. Nothing is guessed
    from a frequency alone, and a name that is already a full satellite name is never touched.
    """
    name = str(row.get("satellite") or "").strip()
    if name not in TRUNCATED_SATELLITE_NAMES:
        return row
    try:
        feed_freq = float(row.get("frequency_mhz"))
    except (TypeError, ValueError):
        return row
    feed_pos = position_norm(row.get("position"))
    feed_pol = str(row.get("polarity") or "").strip().upper()
    for line in listing_rows():
        if position_norm(line.get("position")) != feed_pos:
            continue
        if str(line.get("polarity") or "").strip().upper() != feed_pol:
            continue
        try:
            if abs(float(line.get("frequency_mhz")) - feed_freq) > LISTING_TOLERANCE_MHZ:
                continue
        except (TypeError, ValueError):
            continue
        row["satellite"] = line.get("satellite")
        row["satellite_name_seen_in_feed"] = name
        row["satellite_corrected_from"] = "transponder listing"
        row["satellite_listing_source"] = line.get("listing")
        row["satellite_unverified"] = False
        return row
    return row


def _same_transponder(row, line):
    """True when a feed row and a registry line name the same carrier: position, polarity, frequency within tolerance."""
    try:
        row_freq = float(row.get("frequency_centre") if row.get("frequency_centre") is not None
                         else row.get("frequency_mhz"))
        line_freq = float(line.get("frequency_centre") if line.get("frequency_centre") is not None
                          else line.get("frequency_mhz"))
    except (TypeError, ValueError):
        return False
    return (position_norm(row.get("position")) == position_norm(line.get("position"))
            and str(row.get("polarity") or "").strip().upper() == str(line.get("polarity") or "").strip().upper()
            and abs(row_freq - line_freq) <= FREQUENCY_TOLERANCE_MHZ)


def _registry_primary_row(channel, line, state, registry_read_at):
    """The card line the registry states, as a row of this file's shape, for a channel the feed did not read there.

    2026-12-14 (parent): the feed path marked the first line it happened to read as the card line, so beIN 1 and 2
    reached the card on 26.0E 10810 H while the registry states 8.0W 11013 H - beIN's own frequencies page names
    both of them in the 8.0W block. The registry's stated primary is a decision and the card must print it; when the
    feed read a different transponder for the same channel, the stated line is added here with the registry as its
    witness instead of being dropped, and the feed's own line stays on the row set for the details screen.
    """
    sources = [s for s in (line.get("sources") or []) if isinstance(s, str)]
    freq = line.get("frequency_mhz")
    centre = line.get("frequency_centre") if line.get("frequency_centre") is not None else freq
    return {
        "channel": channel.get("channel_ar") or channel.get("channel"),
        "channel_source_name": channel.get("channel"),
        "channel_id": channel.get("channel_id"),
        "access": "satellite",
        "access_evidence": evidence("channels_frequencies", "channels_frequencies.json", registry_read_at,
                                    key=channel.get("channel_id"), matched_by="channel_id", state="tuned",
                                    witnesses=len(measured_sources(line)) or None),
        "channel_id_source": "channels_freq_feed.json",
        "channel_kind_conflict": None, "channel_id_conflict": None,
        "satellite": line.get("satellite"), "position": line.get("position"),
        "frequency_mhz": freq, "polarity": line.get("polarity"),
        "symbol_rate": line.get("symbol_rate"), "fec": line.get("fec"), "system": line.get("system"),
        "encryption": None, "commentator_ar": channel.get("commentator"),
        "frequency_source": "channels_frequencies.json",
        "frequency_centre_mhz": centre,
        "frequency_tune_mhz": freq,
        "scope": channel.get("scope"), "channel_state": state or None,
        "line_state": line.get("status"),
        "witnesses": [],
        "satellite_sources": sources,
        "satellite_source_count": len(measured_sources(line)),
        "primary_line": True,
        "card_line_ar": None,
        "line_from_registry": True,
    }


def feed_broadcasts(fm, feed_read_at=None, registry_lines=None, registry_read_at=None):
    """The channels pass's channels for one match, in this file's broadcast shape, or (None, why not).

    Owner 2026-12-11 (parent): for the fixtures that pass covers, its answer replaces what this build derived -
    `channels[]` is the match's channel list, one row per satellite line, each carrying the pages it was read from.
    The order is arabic, then local, then world. A line only one reader saw keeps `single_witness` and is never
    presented as confirmed; an app-only channel carries no tuning numbers because the platform has none.

    Owner 2026-12-14 (parent): two things this path did not do that every other row in the file does.
    It never wrote `frequency_centre_mhz`/`frequency_tune_mhz` - the two names the app and the card read - so a feed
    row carried a satellite and a frequency the reader could not reach, and it marked the first line it read as the
    card line even when the registry states another one. The card line is now the registry's stated primary, and the
    numbers are written under the same names the registry path writes them.
    """
    chans = [c for c in (fm.get("channels") or []) if isinstance(c, dict) and (c.get("channel_ar") or c.get("channel"))]
    if not chans:
        return None, "not_found"
    chans.sort(key=lambda c: FEED_SCOPE_ORDER.get(str(c.get("scope") or "").lower(), 9))
    rows = []
    for ci, c in enumerate(chans):
        name = c.get("channel_ar") or c.get("channel")
        state = str(c.get("state") or "").lower()
        channel_rows = []
        registry = [l for l in (registry_lines or {}).get(c.get("channel_id")) or [] if isinstance(l, dict)]
        stated = next((l for l in registry if l.get("primary_line") is True), None)
        for li, line in enumerate(c.get("satellites") or []):
            if not isinstance(line, dict):
                continue
            wits = [w for w in (line.get("witnesses") or []) if isinstance(w, dict)]
            row = {
                "channel": name, "channel_source_name": c.get("channel"), "channel_id": c.get("channel_id"),
                "access": "satellite",
                "access_evidence": evidence(
                    "channels_freq_feed", "channels_freq_feed.json", feed_read_at,
                    key=(c.get("channel_id") or name),
                    matched_by=("channel_id" if c.get("channel_id") else "name"),
                    state="tuned", witnesses=len(wits),
                    detail=(None if state == "confirmed"
                            else "the feed's own word for this line: %s" % (state or "unstated"))),
                "channel_id_source": "channels_freq_feed.json",
                "channel_kind_conflict": None, "channel_id_conflict": None,
                "satellite": line.get("satellite"), "position": line.get("position"),
                "frequency_mhz": line.get("frequency_mhz"), "polarity": line.get("polarity"),
                "symbol_rate": line.get("symbol_rate"), "fec": line.get("fec"), "system": line.get("system"),
                "encryption": None, "commentator_ar": c.get("commentator"),
                "frequency_source": "channels_freq_feed.json",
                "scope": c.get("scope"), "channel_state": state or None,
                "line_state": line.get("state") or None,
                "witnesses": wits,
                "satellite_sources": [w.get("source") for w in wits if w.get("source")],
                "satellite_source_count": len(wits),
                "primary_line": False,
                "card_line_ar": None,
            }
            row = correct_feed_line_from_listing(correct_feed_line_from_registry(row, registry))
            # the two names the app and the card read. A feed line carries one integer - the number a viewer types -
            # so the tune is that number and the centre is whatever the registry correction recorded, or the same.
            row["frequency_tune_mhz"] = row.get("frequency_mhz")
            row["frequency_centre_mhz"] = (row.get("frequency_centre") if row.get("frequency_centre") is not None
                                           else row.get("frequency_mhz"))
            channel_rows.append(row)
        if channel_rows:
            # The card line is the registry's stated primary when the registry carries one for this channel;
            # otherwise it stays the first line this pass read, which is what it has always been.
            primary = 0
            if stated is not None:
                for i, row in enumerate(channel_rows):
                    if _same_transponder(row, stated):
                        primary = i
                        break
                else:
                    primary = None
            for i, row in enumerate(channel_rows):
                row["primary_line"] = (i == primary)
            if primary is None and registry_read_at is not None:
                # the feed read a different transponder than the one the registry states: the stated line is the
                # card line and is added with the registry as its witness, so the card prints the right number.
                rows.extend(channel_rows)
                rows.append(_registry_primary_row(c, stated, state, registry_read_at))
                channel_rows = []
            rows.extend(channel_rows)
        if not c.get("satellites"):
            wits = []
            rows.append({
                "channel": name, "channel_source_name": c.get("channel"), "channel_id": c.get("channel_id"),
                "access": "app" if state == "app_only" or str(c.get("access")) == "app" else "unknown",
                "access_evidence": feed_evidence(c, name, state, feed_read_at),
                # The feed path published its unknown rows with no note at all, so seven rows (DAZN 1/2 POR, Sport TV
                # 1/2/5) reached the card saying nothing while the registry path said the one wording. Same wording,
                # same rule: a channel that is known and simply not on a satellite keeps no note.
                "note_ar": (None if ("app_only" in state or str(c.get("access")) == "app"
                                     or "terrestrial" in state)
                            else "مش معروف البث على أي قناة"),
                "channel_id_source": "channels_freq_feed.json",
                "channel_kind_conflict": None, "channel_id_conflict": None,
                "satellite": None, "position": None, "frequency_mhz": None, "polarity": None,
                "symbol_rate": None, "fec": None, "system": None, "encryption": None,
                "commentator_ar": c.get("commentator"), "frequency_source": None,
                "scope": c.get("scope"), "channel_state": state or None, "witnesses": wits,
                "satellite_sources": [], "satellite_source_count": 0,
                "primary_line": False, "card_line_ar": None,
            })
    if rows and not any(r.get("primary_line") for r in rows):
        rows[0]["primary_line"] = True
    return (rows or None), None


CARRY_MAX_MIN = 150


def refuse_a_carried_row_that_claims_now(carried, build_stamp):
    """Owner's rule (parent, 2026-12-19 16:35 EET): a carried row is not a verified row.

    `last_verified_utc` exists to show how old the verification is. A value equal to the build stamp shows zero age
    for something nobody looked at in this build, so the whole file is refused rather than published with a field
    that hides what it exists to show. Raises SystemExit; returns None when every carried row is honestly older.
    """
    not_older = [r for r in carried or [] if str(r.get("last_verified_utc") or "") >= str(build_stamp)]
    if not_older:
        raise SystemExit(
            "refused: %d carried row(s) carry last_verified_utc >= the build stamp %s (first: %s); a carried row is "
            "not a verified row and the field must not say it was read at build time"
            % (len(not_older), build_stamp, not_older[0].get("match_key")))


def carry_in_play_rows(keys, published_doc, now_utc, max_min=None, published_stamp=None):
    """(rows_to_carry, keys_that_stay_empty) for fixtures that started and are still inside the carry window.

    Owner 2026-12-19 (parent 16:07 EET): a row whose fixture has kicked off and is still being played keeps its
    place, carried from the published file with the stamp that says when it was last verified. Measured on run
    50492877255: four rows for fixtures that kicked off at 12:30Z left this layer because their channel is still
    pending, and the content guard refused the publish with «nothing on the row proves it is over» - the guard was
    right. The ceiling is max_min (default CARRY_MAX_MIN = 150, the owner's kickoff + 2.5 h): past it the row leaves.
    """
    max_min = CARRY_MAX_MIN if max_min is None else max_min
    published_doc = published_doc or {}
    published = {m.get("match_key"): m for m in (published_doc.get("matches") or []) if isinstance(m, dict)}
    published_at = published_stamp or published_doc.get("generated_at") or published_doc.get("generated_utc") \
        or published_doc.get("last_read_at")
    verified = None
    if published_at:
        try:
            verified = datetime.strptime(str(published_at)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            verified = None
    carried, left = [], []
    for key in sorted(keys or ()):
        kickoff = live_window.kickoff_from_key(key)
        if kickoff is None or kickoff > now_utc:
            left.append(key)
            continue
        age = (now_utc - kickoff).total_seconds() / 60.0
        previous = published.get(key)
        if age > max_min or not previous:
            left.append(key)
            continue
        row = dict(previous)
        row["carried_while_in_play"] = True
        row["last_verified_utc"] = published_at
        row["last_verified_age_minutes"] = (None if verified is None
                                            else int((now_utc - verified).total_seconds() / 60.0))
        row["carried_because"] = ("fixture kicked off %d min ago and is inside the %d min carry window, but this "
                                  "build found no broadcast for it" % (int(age), max_min))
        carried.append(row)
    return carried, left


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", required=True)
    ap.add_argument("--frequencies", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--previous", default=None,
                    help="the published file this run replaces, and the one the delete guard measures. Without it "
                         "the guard measures --out, which is not the published file whenever --out is a temporary "
                         "path: on 2026-12-10 the lane wrote /tmp/msv.json, so prev_count was None and the guard "
                         "never ran once in refresh-stats while a 33-match fall would have been mv'd into place")
    ap.add_argument("--stamp", default=None)
    ap.add_argument("--channel-map", default=None,
                    help="JSON file mapping a match channel name to a channel_id, used only when the "
                         "match row carries no channel_id; unresolved names stay access:unknown")
    ap.add_argument("--drop-empty-matches", action="store_true", default=True,
                    help="leave out matches that end up with no broadcast row (default)")
    ap.add_argument("--keep-empty-matches", dest="drop_empty_matches", action="store_false",
                    help="keep matches with an empty broadcasts list")
    ap.add_argument("--feed", default=None,
                    help="pipeline/channels_freq_feed.json: the channels pass's own per-match answer, with the pages "
                         "each line was read from. For a match it carries it replaces what this build derived; a "
                         "match it does not carry is untouched, and a match it says it could not find keeps a "
                         "not_found block with the sources that were read instead of disappearing")
    args = ap.parse_args()

    matches_in = load(args.matches)
    # Owner 2026-12-19 (parent 16:35 EET): the stamp of the file this build REPLACES, taken the moment it is
    # loaded. A carried row's `last_verified_utc` is this number: the last time anyone verified that row, not the
    # moment this build ran. Read later it can be the build's own stamp, and a carried row then says «verified
    # now» about something nobody looked at - the same shape as a counter that measures itself.
    published_stamp_before_this_build = (matches_in.get("generated_at") or matches_in.get("generated_utc")
                                        or matches_in.get("last_read_at"))
    freq = load(args.frequencies)
    name_map = {}
    map_unresolved = {}
    if args.channel_map:
        cm = load(args.channel_map)
        name_map = {k.strip(): v.get("channel_id") for k, v in (cm.get("map") or {}).items()}
        map_unresolved = {k.strip(): (v.get("reason") if isinstance(v, dict) else str(v))
                          for k, v in (cm.get("unresolved") or {}).items()}
    stamp = args.stamp or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    # the read stamp of each registry this build reads, so every access record can name the read that produced it.
    # 2026-12-12 (parent): feed_stamp.py publishes every stamp as `<instant>#<sha>`, so this field carried two facts in
    # one string - a time and a fingerprint - and the access record needs only the time. Passed raw, all 624 records
    # built from this file failed the contract with "read time not a valid instant". The split is the one
    # build_match_details_feed._epoch already uses on the same kind of stamp; the fingerprint keeps its own field,
    # `frequencies_sha256`, which this document already writes.
    freq_read_at = str(freq.get("updated_at") or freq.get("generated_at") or "").split("#")[0].strip()

    sat_lines = {}
    channel_meta = {}
    unsourced = []
    not_printed = []
    for ch in freq.get("channels", []):
        cid = ch.get("channel_id")
        channel_meta[cid] = ch
        lines = []
        for s in ch.get("satellites") or []:
            if s.get("frequency") in (None, "", 0):
                continue
            if s.get("status") in NOT_PRINTED:
                # the registry recorded this carrier and named why it cannot be
                # printed - two candidate carriers, or one listing alone. The card shows the channel with no
                # tuning numbers rather than a number that may point at a dead transponder. Recorded, not lost:
                # the line stays in the registry and is listed under not_printed_lines.
                not_printed.append({"channel_id": cid, "satellite": s.get("satellite"),
                                    "position": s.get("position"), "frequency": s.get("frequency"),
                                    "status": s.get("status")})
                continue
            if not (s.get("sources") or []):
                unsourced.append({"channel_id": cid, "satellite": s.get("satellite"),
                                  "position": s.get("position"), "frequency": s.get("frequency"),
                                  "status": s.get("status")})
                continue
            lines.append({
                "satellite": s.get("satellite"),
                "position": s.get("position"),
                # the number a viewer types is the integer the second source publishes, recorded per line as
                # frequency_tune; the two-decimal centre the transponder listing prints is kept beside it, because the
                # two are not related by a constant offset and rounding picks the neighbouring integer on 7 of 21 lines
                "frequency_mhz": s.get("frequency_tune") or s.get("frequency"),
                "frequency_centre": s.get("frequency"),
                "frequency_tune_source": s.get("frequency_tune_source"),
                # the registry's stated primary travels with the line: the card pick below reads it
                "primary_line": s.get("primary_line"),
                "polarity": s.get("polarity"),
                "symbol_rate": s.get("symbol_rate"),
                "fec": s.get("fec"),
                "system": s.get("system"),
                "status": s.get("status", "recorded"),
                "sources": s.get("sources", []),
            })
        sat_lines[cid] = lines

    # names the frequency file itself carries, used when a match row has no usable channel_id.
    # Order matches the feed gate: channel_ar, then aliases_ar, then ledger_name.
    #
    # DO NOT "simplify" this back to channel_id_map.json alone. The registry fallback is the
    # primary resolution and the map is only an override, because the map is hand-fed and always
    # behind the file. The case that proves it: the match rows carry the channel name
    # "قنوات ثمانية" with no channel_id, and no map entry ever existed for it. The frequency file
    # resolves it by itself, because "قنوات ثمانية" is listed in thmanyah1.aliases_ar. With the
    # fallback those broadcasts serve Arabsat Badr 8 11919 H and 12016 V; without it they serve
    # nothing and the name looks unknown. The same fallback carries ثمانية 1, On Sport Max and
    # On Sport Plus when their channel_id is missing from the match row.
    #
    # A name listed in the map's "unresolved" block is skipped by every fallback on purpose, so a
    # family name (MBC) can never silently borrow one member channel's transponder.    #
    # NAMING TRAP, do not "fix" the ids: "thmanyah-app" is NOT an app channel. It is ثمانية 2
    # (channel_ar "ثمانية 2", ledger_name Thmanyah.2) with a real Arabsat Badr 8 11919 H
    # transponder, and "ثمانية" is its alias. The actual app channel is "thmanyahapp", which is
    # app_only with no satellite lines. The two ids differ by one character, and confusing them
    # puts a satellite frequency on an app channel without moving any row count, which is the
    # exact defect class this lane exists to prevent.
    def nkey(v):
        # punctuation is not meaning: "Thmanyah.1" in the frequency file and "Thmanyah 1" from the source are
        # the same name. Every non-alphanumeric character becomes a space, so dots, pipes, slashes and the
        # Arabic tatweel-ish separators collapse instead of splitting one channel into two.
        out = []
        for ch in str(v or ""):
            out.append(ch if ch.isalnum() else " ")
        return " ".join("".join(out).split()).casefold()

    name_index = {}
    contain_list = []
    for field in ("channel_ar", "aliases_ar", "ledger_name"):
        for cid, ch in channel_meta.items():
            vals = ch.get(field)
            if field == "aliases_ar":
                vals = vals or []
            elif vals:
                vals = [vals]
            else:
                vals = []
            for v in vals:
                k = nkey(v)
                if k and k not in name_index:
                    name_index[k] = (cid, field)
                if k and len(k) >= 4:
                    contain_list.append((k, cid, field))

    # Names that belong to an app: an entry's platform label ("ثمانية" on thmanyahapp) and its own names. Used
    # only for rows the channel layer marks channel_kind "app", so an app row can never be resolved onto a
    # television channel's transponder by a name that names no channel.
    app_index = {}
    for cid, ch in channel_meta.items():
        if not (ch.get("app_only") or ch.get("kind") == "app"):
            continue
        for v in [ch.get("platform"), ch.get("channel_ar")] + list(ch.get("aliases_ar") or []):
            kk = nkey(v)
            if kk and kk not in app_index:
                app_index[kk] = cid

    def app_for_name(nm):
        """The app entry a name belongs to, when the channel layer says the row is an app."""
        return app_index.get(nkey(nm))

    out_matches = []
    # 2026-12-16 (parent 11:21 Cairo): a match this build leaves out for having no broadcast row was dropped with no
    # record of it anywhere, while the scope filter below names every row it keeps out. Same rule for both: a match
    # this file does not carry is named with its key and the reason it is not here. Behaviour is unchanged - these
    # rows still do not publish - only the silence is fixed.
    dropped_empty = []
    # A match this build derived no row for is not dropped yet: the feed pass runs first and may fill it. Only a match
    # the feed does not fill is left out, and `_empty_keys` is how the two are told apart.
    _empty_keys = set()
    satellite_rows = 0
    app_rows = 0
    unknown_rows = 0
    matches_with_satellite = 0
    matches_with_app_only = 0
    published_channels = set()
    app_only_published = set()
    unknown_published = set()
    dropped = {}
    stale_compared = []

    def _resolve_by_name(nm):
        """Return (channel_id, source_string) for a channel name, or (None, None).

        Exact match first on channel_ar, then aliases_ar, then ledger_name, all after punctuation-insensitive
        normalisation. If no exact match, a unique containment match is accepted: a frequency-file name that
        appears as whole words inside the source name, when exactly one channel claims it. Two candidates is a
        guess, so it stays unresolved.
        """
        k = nkey(nm)
        if not k:
            return None, None
        if k in name_index:
            cid, field = name_index[k]
            return cid, "channels_frequencies.json:" + field
        hits = {}
        padded = " " + k + " "
        for cn, cid, field in contain_list:
            if cn != k and (" " + cn + " ") in padded:
                hits.setdefault(cid, field)
        if len(hits) == 1:
            cid, field = next(iter(hits.items()))
            return cid, "channels_frequencies.json:" + field + " (contained)"
        return None, None

    def resolve_name(nm, row_kind=None):
        """Resolve a name, then let the row's own channel_kind settle what the name left open.

        ONE RULE: the name decides the identity when the name names a channel; the kind decides only when the
        name names no channel. A row the channel layer marks "app" resolves to an app entry - the network's app
        when the name is a network name - and never to a television channel.
        """
        cid, how = _resolve_by_name(nm)
        if str(row_kind or "").strip().lower() != "app":
            return cid, how, None
        entry = channel_meta.get(cid) or {}
        if cid and (entry.get("app_only") or entry.get("kind") == "app"):
            return cid, how, None
        app_cid = app_for_name(nm)
        if app_cid:
            return app_cid, "channels_frequencies.json: app platform match (row channel_kind app)", None
        if cid and entry.get("kind") != "network":
            return cid, how, ("the row is channel_kind app but its name %s names the television channel %s; "
                              "the name decides, so the row keeps its transponder" % (nm, cid))
        return None, None, None

    def has_arabic(v):
        return any("\u0600" <= ch <= "\u06ff" for ch in str(v or ""))

    for m in matches_in.get("matches", []):
        order, seen, meta = [], set(), {}
        for b in m.get("broadcasts", []):
            cid = b.get("channel_id")
            nm = str(b.get("channel") or "").strip()
            # every name this row offers, primary first. A source that writes a Latin name beside an Arabic
            # one must not lose the Arabic name that already matches the frequency file.
            candidates = []
            for f in ("channel", "channel_ar", "channel_name_ar", "name_ar"):
                v = str(b.get(f) or "").strip()
                if v and v not in candidates:
                    candidates.append(v)
            resolved_by = "match row" if cid and cid in channel_meta else None
            shown = nm
            kind_conflict = None
            id_conflict = None
            # The name decides when the row carries an id that belongs to a different channel than the name it
            # published. The card shows the name, so the name is what the row must resolve to; the id stays in
            # the evidence so the channel layer can fix its assignment instead of the layer hiding it.
            if resolved_by:
                ncid, nhow = _resolve_by_name(nm)
                if ncid and ncid != cid:
                    id_conflict = ("the row carries channel_id %s (%s) but its name is %s (%s); the name decides"
                                   % (cid, (channel_meta.get(cid) or {}).get("channel_ar"), ncid,
                                      (channel_meta.get(ncid) or {}).get("channel_ar")))
                    cid, resolved_by, shown = ncid, nhow, nm
            # A row can carry a ready id and a channel_kind that contradicts that id's kind in the registry.
            # Taking the id silently is how an app listing ends up wearing a television channel's transponder.
            # The kind decides what the row IS, so it is resolved to the app entry the name belongs to, and the
            # contradiction is written on the row for the channel layer to fix.
            if resolved_by and str(b.get("channel_kind") or "").strip().lower() == "app":
                carried = channel_meta.get(cid) or {}
                if not (carried.get("app_only") or carried.get("kind") == "app"):
                    app_cid = app_for_name(nm) or app_for_name(str(b.get("channel_ar") or ""))
                    if app_cid:
                        kind_conflict = ("the row carries channel_id %s (%s, kind %s) together with channel_kind app; "
                                         "an app row never takes a television channel's transponder, so it resolves to %s"
                                         % (cid, carried.get("channel_ar"), carried.get("kind") or "tv", app_cid))
                        cid, resolved_by, shown = app_cid, "channels_frequencies.json: app platform match (row channel_kind app)", nm
                    else:
                        kind_conflict = ("the row carries channel_id %s (%s, kind %s) but is marked channel_kind app and "
                                         "no app entry claims the name %s; the id is kept and the contradiction is recorded"
                                         % (cid, carried.get("channel_ar"), carried.get("kind") or "tv", nm))
            if not resolved_by:
                if nm in map_unresolved:
                    # a name the map deliberately refuses to resolve wins over every fallback. The key is
                    # internal only: it keeps two unresolved names apart inside this loop and is never
                    # published as a channel_id ("no-id:MBC" was a fabricated id in an id
                    # field, which any consumer keying on channel_id reads as a real channel that it cannot
                    # find). An unresolved row publishes channel_id null and keeps its name in channel.
                    cid = "unresolved:" + nm
                elif nm in name_map and name_map[nm]:
                    cid, resolved_by = name_map[nm], "channel_id_map"
                elif str(cid) in name_map and name_map[str(cid)]:
                    cid, resolved_by = name_map[str(cid)], "channel_id_map"
                else:
                    for cand in candidates:
                        got, how, kconf = resolve_name(cand, b.get("channel_kind"))
                        if kconf:
                            kind_conflict = kconf
                        if got:
                            cid, resolved_by, shown = got, how, cand
                            break
                    if not resolved_by:
                        if not cid:
                            cid = "unresolved:" + nm
                        elif str(cid) not in channel_meta:
                            # a carried id the registry does not know: try its name, else keep the id for the
                            # evidence string so the row says which id failed
                            got, how, kconf = resolve_name(nm, b.get("channel_kind"))
                            if kconf:
                                kind_conflict = kconf
                            if got:
                                cid, resolved_by = got, how
            # Arabic or nothing. eighteen channels reached the card with the Latin
            # name the source wrote (BEIN SPORTS 7, On Sport Plus, STC TV) although the registry holds their
            # Arabic name, because the substitution below only ran for a row that had just been resolved by
            # name - a row carrying a channel_id the registry already knew kept the source spelling. The id
            # is the stronger fact, so the Arabic name is taken whenever the row resolves to a registry
            # channel, whatever resolved it. A Latin name that resolves to nothing is dropped instead of
            # printed: on an Arabic card it names a different channel to the reader, and an absent channel
            # is a stated absence while a wrong one is a lie.
            ar_name = (channel_meta.get(cid) or {}).get("channel_ar") if cid in channel_meta else None
            if has_arabic(ar_name):
                shown = ar_name
            elif not has_arabic(shown):
                shown = None
            if cid in seen:
                continue
            seen.add(cid)
            order.append(cid)
            meta[cid] = {
                "channel": shown,
                "channel_source_name": nm,
                "channel_id": cid,
                "resolved_by": resolved_by,
                "kind_conflict": kind_conflict,
                "id_conflict": id_conflict,
                "encryption": b.get("encryption"),
                "commentator_ar": b.get("commentator_ar"),
            }

        rows = []
        sat_here = 0
        for cid in order:
            lines = sat_lines.get(cid) or []
            ch = channel_meta.get(cid) or {}
            if not lines:
                # a channel that exists but has no transponder is still a channel
                platform = ch.get("platform") or ""
                is_app = bool(ch.get("app_only")) or (ch.get("kind") == "app")
                if is_app:
                    access = "app"
                    access_ev = evidence("channels_frequencies", "channels_frequencies.json", freq_read_at,
                                         key=cid, matched_by="channel_id", state="absent",
                                         reason="app_only_channel", detail=(platform or None))
                    note = f"شاهد على {platform}" if platform else "شاهد على التطبيق"
                else:
                    access = "unknown"
                    if not ch:
                        nm = str(meta[cid]["channel"] or "").strip()
                        # No id in the match row and no name in the registry: no key addresses the source, which is
                        # `no_source_id`, not `absent` - the registry never said there is no line, we had nothing to
                        # ask with. The name itself goes in `detail`, so a reader knows which name found no entry.
                        access_ev = evidence(
                            "channels_frequencies", "channels_frequencies.json", freq_read_at,
                            key=nm, matched_by="unresolved", state="no_source_id", reason="no_registry_id",
                            detail=(map_unresolved[nm] if nm in map_unresolved else
                                    "the name matched no channel_ar, alias_ar or ledger_name in "
                                    "channels_frequencies.json"))
                    elif ch.get("kind") == "terrestrial":
                        access_ev = evidence("channels_frequencies", "channels_frequencies.json", freq_read_at,
                                             key=cid, matched_by="channel_id", state="absent",
                                             reason="terrestrial_channel")
                    else:
                        access_ev = evidence("channels_frequencies", "channels_frequencies.json", freq_read_at,
                                             key=cid, matched_by="channel_id", state="absent",
                                             reason="no_publishable_line")
                    # one wording for a row whose channel is not known, the same line everywhere,
                    # naming what is unknown rather than calling the channel a fault. A terrestrial channel is a
                    # different fact - the channel is known and simply not on a satellite - so it keeps no note
                    # here rather than borrowing this line and saying something untrue.
                    note = None if ch.get("kind") == "terrestrial" else "مش معروف البث على أي قناة"
                rows.append({
                    "channel": meta[cid]["channel"],
                    "channel_source_name": meta[cid].get("channel_source_name"),
                    "channel_id": None if str(cid).startswith("unresolved:") else cid,
                    "access": access,
                    "access_evidence": access_ev,
                    "satellite": None,
                    "position": None,
                    "frequency_mhz": None,
                    "polarity": None,
                    "symbol_rate": None,
                    "fec": None,
                    "system": None,
                    "encryption": meta[cid]["encryption"],
                    "commentator_ar": meta[cid]["commentator_ar"],
                    "note_ar": note,
                    "channel_id_source": meta[cid].get("resolved_by") or "unresolved",
                    "channel_kind_conflict": meta[cid].get("kind_conflict"),
                    "channel_id_conflict": meta[cid].get("id_conflict"),
                    "frequency_source": None,
                })
                if access == "app":
                    app_rows += 1
                    app_only_published.add(cid)
                else:
                    unknown_rows += 1
                    unknown_published.add(_row_label(cid, meta[cid]["channel"], b))
                if cid not in dropped:
                    # the published summary names the channel the way the row does: by its name when it has no id
                    dropped_name = _row_label(cid, meta[cid]["channel"], b)
                    dropped[dropped_name] = (f"no publishable satellite line; published as access:{access} "
                                             "with no tuning numbers")
                continue
            published_channels.add(cid)
            # When a channel sits on more than one transponder the card shows one line, and the registry's
            # primary_line flag decides which: that flag is a stated fact (beIN's own
            # frequencies page names beIN 5 on 26.0E 10810 H even though its 7.3W line carries one more recorded
            # source). A stated primary outranks a count, so the flag is read first and the source-count rule
            # below is the fallback for a channel that carries no flag. The other lines stay on the row set with
            # primary_line false for the details screen.
            def line_rank(pair):
                idx, ln = pair
                return (-len(measured_sources(ln)), ln.get("frequency_mhz") or 0, idx)

            flagged = [i for i, ln in enumerate(lines) if ln.get("primary_line") is True]
            if len(flagged) == 1:
                primary_idx = flagged[0]
            else:
                primary_idx = min(enumerate(lines), key=line_rank)[0]
            for idx, ln in enumerate(lines):
                sat_ar = SAT_AR.get(ln["satellite"], ln["satellite"])
                pol_ar = POL_AR.get(str(ln["polarity"] or "").upper(), ln["polarity"])
                rows.append({
                    "channel": meta[cid]["channel"],
                    "channel_source_name": meta[cid].get("channel_source_name"),
                    "channel_id": cid,
                    "access": "satellite",
                    "access_evidence": evidence("channels_frequencies", "channels_frequencies.json",
                                                freq_read_at, key=cid, matched_by="channel_id", state="tuned",
                                                # 2026-12-12 (parent): a line with no recorded source got
                                                # witnesses=0, and 0 claims there are none - a different fact from
                                                # "not stated". The contract refuses the claim, correctly. None
                                                # says it is not stated; the gap itself is counted below so the two
                                                # channels it happens to stay visible rather than folded into a
                                                # clean record.
                                                witnesses=(len(measured_sources(ln)) or None)),
                    "channel_id_source": meta[cid].get("resolved_by") or "match row",
                    "channel_kind_conflict": meta[cid].get("kind_conflict"),
                    "channel_id_conflict": meta[cid].get("id_conflict"),
                    "satellite": ln["satellite"],
                    "position": ln["position"],
                    "frequency_mhz": ln["frequency_mhz"],
                    "polarity": ln["polarity"],
                    "symbol_rate": ln["symbol_rate"],
                    "fec": ln["fec"],
                    "system": ln["system"],
                    "encryption": meta[cid]["encryption"],
                    "commentator_ar": meta[cid]["commentator_ar"],
                    "frequency_source": "channels_frequencies.json",
                    # frequency_mhz is the number a viewer types (the recorded frequency_tune where the registry
                    # has one); frequency_centre_mhz keeps the two-decimal value the listing prints.
                    "frequency_centre_mhz": ln.get("frequency_centre"),
                    "frequency_tune_mhz": ln["frequency_mhz"],
                    "satellite_ar": sat_ar,
                    "polarity_ar": pol_ar,
                    "satellite_sources": source_names(ln),
                    "satellite_source_count": len(measured_sources(ln)),
                    "primary_line": idx == primary_idx,
                    "card_line_ar": (f"{sat_ar} · {fmt_num(ln['frequency_mhz'])} {pol_ar}" if idx == primary_idx else None),
                })
                satellite_rows += 1
                sat_here += 1
        if not rows and args.drop_empty_matches:
            dropped_empty.append({
                "match_key": m.get("match_key"),
                "date": m.get("date"),
                "competition_ar": m.get("competition"),
                "home": m.get("home"),
                "away": m.get("away"),
                "reason": ("no broadcasts" if not (m.get("broadcasts") or [])
                           else "unresolved channels"),
                "broadcast_rows_in": len(m.get("broadcasts") or []),
                "in_feed": None,
            })
            _empty_keys.add(m.get("match_key"))
        if sat_here:
            matches_with_satellite += 1
        elif rows:
            matches_with_app_only += 1
        out_matches.append({
            "match_key": m.get("match_key"),
            "date": m.get("date"),
            "competition": m.get("competition"), "competition_ar": m.get("competition"),
            "home": m.get("home"),
            "away": m.get("away"),
            "has_satellite_row": bool(sat_here),
            "broadcasts": rows,
        })

    # the channels pass, for the fixtures it covers
    feed_applied = {"matches": 0, "broadcasts": 0, "not_found": 0}
    feed_keys = set()
    if args.feed:
        try:
            feed = load(args.feed)
        except (OSError, ValueError) as e:
            print("channels feed not read (%s); every match keeps what this build derived" % e)
            feed = {}
        by_key = {m.get("match_key"): m for m in feed.get("matches") or [] if m.get("match_key")}
        feed_keys = set(by_key)
        if by_key:
            keep = []
            seen = set()
            for om in out_matches:
                fm = by_key.get(om.get("match_key"))
                if fm is None:
                    keep.append(om)
                    continue
                seen.add(om["match_key"])
                # last_read_at is the newest witness read behind the feed; generated_at_utc is the content's stamp now, so the evidence takes the read
                rows, _why = feed_broadcasts(fm, feed.get("last_read_at") or feed.get("content_generated_utc")
                                             or feed.get("generated_at_utc") or feed.get("generated_at"), sat_lines,
                                             registry_read_at=freq_read_at)
                if rows:
                    om["broadcasts"] = rows
                    om["has_satellite_row"] = any(r.get("access") == "satellite" for r in rows)
                    om["channels_source"] = "channels_freq_feed.json"
                    feed_applied["matches"] += 1
                    feed_applied["broadcasts"] += len(rows)
                elif str(fm.get("channels_state")) == "not_found":
                    # the pass read the sources and found nothing: the row stays and says so, with what was read
                    om["broadcasts"] = []
                    om["has_satellite_row"] = False
                    om["channels_state"] = "not_found"
                    om["channels_source"] = "channels_freq_feed.json"
                    om["sources_read"] = fm.get("sources_read") or feed.get("sources_read") or []
                    feed_applied["not_found"] += 1
                keep.append(om)
            out_matches = keep
            # a fixture the feed says it could not find, and this build had no row for at all, is still a row:
            # a missing row cannot say why it is empty, and that is the whole rule
            have = {om.get("match_key") for om in out_matches}
            for key, fm in by_key.items():
                if key in have or str(fm.get("channels_state")) != "not_found":
                    continue
                out_matches.append({"match_key": key, "date": (fm.get("kickoff_utc") or "")[:10],
                                    "competition": fm.get("competition"), "competition_ar": fm.get("competition"),
                                    "home": fm.get("home"), "away": fm.get("away"), "has_satellite_row": False,
                                    "broadcasts": [], "channels_state": "not_found",
                                    "channels_source": "channels_freq_feed.json",
                                    "sources_read": fm.get("sources_read") or feed.get("sources_read") or []})
                feed_applied["not_found"] += 1
        print("channels feed: %d match(es) took the pass's channels (%d rows), %d recorded not_found"
              % (feed_applied["matches"], feed_applied["broadcasts"], feed_applied["not_found"]))

    # 2026-12-16 (parent 11:23 Cairo): the feed pass runs before the drop, not after it. A match the channels pass has
    # channels for is not an empty match - the file that publishes it did not know about it, which is not the same
    # thing. Measured on origin/main before the move: 405 of the 816 dropped matches are named by the feed and 3 of
    # them carry a `channels` list this build never read. A row the pass fills stays; a row still empty after the pass
    # is left out; a row the pass says it looked at and found nothing for publishes with an empty list and says why.
    _still_empty = {om.get("match_key") for om in out_matches
                    if om.get("match_key") in _empty_keys
                    and not (om.get("broadcasts") or [])
                    and str(om.get("channels_state") or "") != "not_found"}

    # 2026-12-17 19:24 Cairo (parent, decision 1): a fixture that has not kicked off keeps its row, even when this
    # build found no broadcast for it. Measured on match-channels-file runs 50097657505 and 50110055856: the same
    # three future fixtures - 2026-12-20|14:00|ys:8472|ys:9826, 2026-12-31|15:10|ys:1523706|ys:101911 and
    # 2027-01-07|20:00|ys:10260|ys:10261 - left this file on every cycle because their channel is empty, and
    # guard_content_not_lost.py then refused the publish for ever: a fixture that has not started can never prove it
    # is over, so no run of this lane could ever satisfy the window rule. match_channels.json sat at 04:48:39Z for
    # twelve hours behind it. An empty channel is not a reason to delete a row that says what will be verified when
    # the fixture does start: the row stays, keeps whatever it carries, and the reason it has no broadcast this
    # cycle is already reported in dropped_empty and in the counts above.
    #
    # The rule reads the kickoff from the key, which is where this file keeps it: measured 0 of 414 rows carry
    # kickoff_utc, and every key starts with `<date>|<HH:MM>|`. A key with no readable time is not kept by this
    # branch - a row that cannot say when it is cannot claim to be ahead.
    def _kickoff_from_key(key):
        m = re.match(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|', str(key or ""))
        if not m:
            return None
        try:
            return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    _now_utc = datetime.now(timezone.utc)
    _ahead = {k for k in _still_empty
              if (_kickoff_from_key(k) is not None and _kickoff_from_key(k) > _now_utc)}
    if _ahead:
        print("kept %d row(s) whose fixture has not kicked off, though this build found no broadcast for them: %s"
              % (len(_ahead), ", ".join(sorted(_ahead)[:6])))
        _still_empty = _still_empty - _ahead
    if _still_empty:
        out_matches = [om for om in out_matches if om.get("match_key") not in _still_empty]
    # Owner 2026-12-19 (parent 16:07 EET): the other half of the rule above. A row whose fixture HAS kicked off and
    # is still inside the live window keeps its place too, carried from the published file with the stamp that says
    # when it was last verified. Run 50492877255 refused four rows whose fixtures kicked off at 12:30Z and were still
    # being played - سوانزي×بريستون، ميلوال×تشارلتون، بريستول×كارديف، واتفورد×بولتون - with «nothing on the row proves
    # it is over»: the guard was right, and this build had nothing to say about them because their channel is still
    # pending. A carried row leaves at kickoff + CARRY_MAX_MIN, the ceiling the owner set; a row still carried six
    # hours in would be a dead row pretending to be live.
    _carried, _left_empty = carry_in_play_rows(_still_empty, matches_in, _now_utc,
                                              published_stamp=published_stamp_before_this_build)
    # Owner's rule (parent, 2026-12-19 16:35 EET): `last_verified_utc` must be <= the build stamp, and equal means the
    # field is hiding the age it exists to show. A carried row is not a verified row, so a stamp that is not strictly
    # older than this build refuses the whole file rather than publishing «verified now» about something nobody read.
    refuse_a_carried_row_that_claims_now(_carried, stamp)
    if _carried:
        print("carried %d row(s) whose fixture is inside the live window though this build found no broadcast: %s"
              % (len(_carried), ", ".join(sorted(r["match_key"] for r in _carried)[:6])))
        out_matches.extend(_carried)
        _still_empty = set(_left_empty)
    # Every row says how it stands: carried, or verified in this build. A row with no stamp would be a row nobody
    # can date, which is the thing this block exists to stop.
    _stamp_now = _now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    for _om in out_matches:
        if _om.get("carried_while_in_play"):
            continue
        _om["carried_while_in_play"] = False
        _om["last_verified_utc"] = _stamp_now
        _om["last_verified_age_minutes"] = 0

    # A match left out above may still be one the feed names. `in_feed` says whether the feed this build was given
    # named that match at all, so the reason a row is missing can be read instead of guessed.
    for _d in dropped_empty:
        _d["in_feed"] = (str(_d.get("match_key")) in feed_keys) if feed_keys else None
    # The feed pass can put a match back as an explicit not_found row: it publishes with an empty broadcast list and
    # says why it is empty. A match that ends up in `matches` is not dropped, so it is not named here either - one
    # match, one place in the file.
    _published_keys = {om.get("match_key") for om in out_matches}
    dropped_empty = [d for d in dropped_empty if d.get("match_key") not in _published_keys]
    dropped_empty_block = {
        "count": len(dropped_empty),
        "rule": ("a match that produces no broadcast row is left out of `matches` and named here with the reason, "
                 "never dropped in silence; it is not a refusal, and it is not the same as a match outside the "
                 "followed list, which the out_of_scope block names"),
        "reason_values": ["no broadcasts", "unresolved channels"],
        "reason_note": ("measured 2026-12-16: every dropped row carried broadcast_rows_in 0, so `no broadcasts` is "
                        "the only reason this build has produced; `unresolved channels` is the fallback for a "
                        "broadcast list that resolves to no row, which is not reachable today because an "
                        "unresolved name still publishes an access:unknown row"),
        "in_feed_rule": ("true when the channels feed this build was given names the match; a match the feed fills "
                         "publishes, and a match it only names is listed here with in_feed true"),
        "matches": dropped_empty,
    }

    # One club, one name. The centre is the only source of a club name, so a row that spells it another way takes the
    # centre's spelling - but only when the two are the same words written twice: a name that adds or drops a word is
    # a different team (الأهلي / الأهلي المصري, مالي / مالي تحت 17) and is left alone and reported.
    try:
        _centre = {m.get("match_key"): m for m in (load(os.path.join(ROOT, "match_center.json")).get("matches") or [])
                   if m.get("match_key")}
    except (OSError, ValueError):
        _centre = {}
    if _centre:
        _n, _moved, _left = team_name_unify.unify_rows(out_matches, _centre,
                                                      (("home", "home_ar"), ("away", "away_ar")))
        print("names: %d match row(s) took the centre's spelling | %d name(s) left because they differ by a word"
              % (_n, len(_left)))

    # The centre is the list of matches this layer is for: the 34 competitions plus the followed clubs and the
    # favourites (follow_filter in match_center.json, 806 rows on 2026-12-13). A match outside it was published
    # anyway - ten of them on 2026-12-13 - so the file claimed 806 while carrying rows that are not in it. They are
    # filtered out of `matches` and kept in an `out_of_scope` block with their keys and a count, never deleted: if
    # the 806 itself is wrong, the block is how anyone finds out. Without a centre to read, nothing is filtered and
    # the block says so rather than pretending the filter ran.
    out_of_scope = {"source": "match_center.json", "count": 0, "state": "not_applied",
                    "reason": "match_center.json was not read, so no followed list was available to filter against",
                    "matches": []}
    # The filter belongs to a build that publishes the layer. A probe - a test, a dry run, a three-fixture
    # sample written to a scratch path - carries fixtures that are not in the centre by construction, and
    # filtering them would turn every probe into an empty file. Same rule the count guard already uses.
    _layer = os.path.join(ROOT, "match_satellite_verified.json")
    _publishing = (os.path.abspath(args.previous or "") == _layer
                   or os.path.abspath(args.out) == _layer
                   or os.path.abspath(args.out).startswith(ROOT + os.sep))
    if _centre and not _publishing:
        out_of_scope = {"source": "match_center.json", "count": 0, "state": "not_applied",
                        "reason": "this build writes outside the served layer (a probe), so the followed list "
                                  "is not applied to its rows", "matches": []}
    elif _centre:
        _window_min, _window_source = live_window.read_max_kick_min()
        _now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        kept, dropped, kept_inside = split_by_the_followed_list(out_matches, _centre, _now_iso, _window_min)
        _scope_dropped = {m.get("match_key") for m in dropped if isinstance(m, dict)}
        out_of_scope = {"source": "match_center.json", "count": len(dropped), "state": "applied",
                        "followed_total": len(_centre), "rule": "a match not in the centre's followed list is "
                        "kept out of `matches` and listed here, never deleted - unless its fixture is inside the "
                        "live window, where it stays and is named in kept_inside_the_window",
                        "window_min": _window_min, "window_source": _window_source,
                        "kept_inside_the_window": kept_inside, "matches": dropped}
        if dropped:
            print("out of scope: %d match row(s) not in the centre's %d followed matches, kept in the out_of_scope "
                  "block" % (len(dropped), len(_centre)))
        if kept_inside:
            print("out of scope: %d row(s) not in the followed list stayed because their fixture is inside the "
                  "%d min window (window from %s)" % (len(kept_inside), _window_min, _window_source))
        out_matches = kept

    prev = {}
    for m in matches_in.get("matches", []):
        for b in m.get("broadcasts", []):
            if b.get("frequency_mhz") in (None, "", 0):
                continue
            prev.setdefault(b.get("channel_id"), set()).add(
                (b.get("satellite"), position_norm(b.get("position")), b.get("frequency_mhz")))

    # 2026-12-12: a broadcast with no channel_id keys this map under None, and sorted() compares the keys - so
    # `TypeError: '<' not supported between instances of 'NoneType' and 'str'` stopped every run that reached it
    # (refresh-stats 23:14Z, after the served-file guard had already passed). None sorts first and the comparison
    # stays total; the row itself is unchanged and still reported under channel_id None.
    for cid, old_set in sorted(prev.items(), key=lambda kv: (kv[0] is None, kv[0] or '')):
        new_set = {(l["satellite"], position_norm(l["position"]), l["frequency_mhz"])
                   for l in sat_lines.get(cid, [])}
        gone = old_set - new_set
        came = new_set - old_set
        if gone or came:
            stale_compared.append({
                "channel_id": cid,
                "removed": sorted([list(x) for x in gone]),
                "added": sorted([list(x) for x in came]),
            })

    # counted from the rows that ship, and recomputable from this document by `published_state` (§7.1)
    _ev = [b.get("access_evidence") for m in out_matches for b in (m.get("broadcasts") or []) if isinstance(b, dict)]
    # 2026-12-12: a tuned line whose own row names no source. It is not a broken record - the record says the
    # witnesses are not stated - but it is a gap in the input, and a number here keeps it from disappearing.
    _nosrc = sum(1 for m in out_matches for b in (m.get("broadcasts") or [])
                 if isinstance(b, dict) and b.get("access") == "satellite"
                 and isinstance(b.get("access_evidence"), dict)
                 and b["access_evidence"].get("state") == "tuned"
                 and b["access_evidence"].get("witnesses") is None)
    access_counts = {
        "access_evidence_records": sum(1 for e in _ev if isinstance(e, dict)),
        "access_evidence_prose": sum(1 for e in _ev if isinstance(e, str)),
        "access_evidence_unconverted": sum(1 for e in _ev if isinstance(e, dict) and e.get("state") == "not_read"
                                           and e.get("reason") == "read_failed"),
        "access_evidence_unmapped": sum(1 for e in _ev if isinstance(e, dict) and e.get("state") == "not_read"
                                        and e.get("reason") == "unparseable"),
        "access_evidence_tuned": sum(1 for e in _ev if isinstance(e, dict) and e.get("state") == "tuned"),
        "access_evidence_tuned_without_a_source": _nosrc,
    }
    unconverted_why = [{"match_key": m.get("match_key"), "channel": b.get("channel"),
                        "record": b.get("access_evidence")}
                       for m in out_matches for b in (m.get("broadcasts") or [])
                       if isinstance(b.get("access_evidence"), dict)
                       and b["access_evidence"].get("state") == "not_read"]

    # Counted from the rows this build is about to write, never from a counter incremented along the way. The
    # published file carried `broadcast_rows: 1124` and `unknown_rows: 445` beside a body of 830 rows with 44
    # unknown (measured 2026-12-13), so every number read from that block was wrong - including a reader's count of
    # the gaps. A counter can drift; the body cannot, because it is the thing being published.
    written = [b for m in out_matches for b in (m.get("broadcasts") or [])]
    by_access = {"satellite": 0, "app": 0, "unknown": 0}
    for b in written:
        key = b.get("access") if b.get("access") in by_access else "unknown"
        by_access[key] += 1
    matches_with_satellite = sum(1 for m in out_matches
                                 if any(b.get("access") == "satellite" for b in (m.get("broadcasts") or [])))
    matches_with_app_only = sum(1 for m in out_matches
                                if any(b.get("access") == "app" for b in (m.get("broadcasts") or []))
                                and not any(b.get("access") == "satellite" for b in (m.get("broadcasts") or [])))

    src_cov = (matches_in.get("coverage") or {})
    # `matches_in_source_total` is the number of matches in the layer the channel rows were derived from, which is
    # not this file's own row count: the lane feeds this build the previous published file, so reading its
    # `matches_total` made "matches with no channel at all" collapse to zero on every rebuild. The recorded source
    # total is carried forward when the input has one.
    src_total = (src_cov.get("matches_in_source_total") or len(matches_in.get("matches") or [])
                 or len(out_matches))
    coverage = {
        "matches_in_source_total": src_total,
        "matches_total": len(out_matches),
        # a match kept out of `matches` is not a match with no channel: it is not this file's subject at all, so it is
        # subtracted here instead of inflating the gap
        "matches_with_no_channel_at_all": max(0, int(src_total) - len(out_matches)
                                              - int(out_of_scope.get("count") or 0)),
        "matches_with_satellite_row": matches_with_satellite,
        "matches_with_app_row_only": matches_with_app_only,
        "broadcast_rows": len(written),
        "satellite_rows": by_access["satellite"],
        "app_rows": by_access["app"],
        "unknown_rows": by_access["unknown"],
        "counted_from": "the broadcast rows in this file, counted at write time",
    }
    doc_out_of_scope = out_of_scope
    # The block is published beside the body it describes, so it is checked against that body before it is written.
    assert coverage["broadcast_rows"] == sum(len(m.get("broadcasts") or []) for m in out_matches), coverage
    assert coverage["satellite_rows"] + coverage["app_rows"] + coverage["unknown_rows"] == coverage["broadcast_rows"]

    doc = {
        "schema": "match-satellite-verified/2",
        "generated_at": stamp,
        "rule": matches_in.get("rule") or DEFAULT_RULE,
        "frequencies_derived_from": "channels_frequencies.json",
        "frequencies_updated_at": freq.get("updated_at") or freq.get("generated_at"),
        "frequencies_sha256": content_stamp(freq),
        "build_rule": ("every satellite, position, frequency, polarity, symbol rate, FEC and system in this "
                       "file is read from channels_frequencies.json during this build; no tuning value is "
                       "carried over from an earlier build of this file; a channel with no satellite line "
                       "publishes a delivery:app row with the channel name and no tuning numbers"),
        "access_field": {
            "name": "access",
            "values": ["satellite", "app", "unknown"],
            "satellite": "the channel has at least one publishable satellite line; satellite, position, frequency, polarity, symbol_rate, fec and system all came from channels_frequencies.json in this build",
            "app": "the channel is marked app-only in channels_frequencies.json; satellite/position/frequency are null and note_ar says where to watch",
            "unknown": "the match names the channel but the frequency file proves nothing about delivery; no tuning numbers and no claim is made, and this is not the same as app",
            "decided_by": "channels_frequencies.json only, never by the channel name",
            "evidence_field": ("access_evidence is a record (reader, read, read_at_utc, looked_up, state, reason, "
                               "detail), never a sentence: state is `tuned` when the row carries tuning numbers, and "
                               "otherwise one of the six absence words with a reason code"),
        },
        # The counters describe the file, not the run (§7.1): the channels feed pass replaces the rows this build
        # derived for the fixtures it covers, so a running tally counts attempts that never ship. 117 of them on
        # 2026-12-11, every one of them replaced a moment later - a number that would have read as 117 failures.
        "counts": access_counts,
        "counts_scope": {
            "access_evidence_records": {"rows_seen": sum(len(m.get("broadcasts") or []) for m in out_matches),
                                        "looked_at": "every broadcast row of every match in this file"},
            "access_evidence_prose": {"rows_seen": sum(len(m.get("broadcasts") or []) for m in out_matches),
                                      "looked_at": "every broadcast row of every match in this file"},
            "access_evidence_unconverted": {"rows_seen": sum(len(m.get("broadcasts") or []) for m in out_matches),
                                            "looked_at": "every access record this run tried to build"},
            "access_evidence_unmapped": {"rows_seen": sum(len(m.get("broadcasts") or []) for m in out_matches),
                                         "looked_at": "every feed channel state this run had to map"},
            "access_evidence_tuned": {"rows_seen": sum(len(m.get("broadcasts") or []) for m in out_matches),
                                      "looked_at": "every broadcast row of every match in this file"},
        },
        "access_evidence_unconverted_why": unconverted_why,
        "coverage": coverage,
        "out_of_scope": out_of_scope,
        "dropped_empty": dropped_empty_block,
        "channels_published": len(published_channels),
        "channels_published_as_app": sorted(app_only_published),
        "channels_published_as_unknown": sorted(x for x in unknown_published if x),
        "channels_without_satellite_line": dropped,
        "unsourced_lines_not_published": unsourced,
        "not_printed_lines": not_printed,
        "change_against_previous_build": stale_compared,
        "matches": out_matches,
    }

    # Owner 2026-12-18 (parent 12:50 EET): a row the previous file carries, which is in the followed list, and for
    # which this build derived nothing, is CARRIED and marked - never deleted silently. Measured on
    # match-channels-file run 50275544914: 1035 rows written and match_key=2026-12-18|17:30|ys:205686|ys:205687, a
    # Saudi-league fixture five hours away and inside the 34 followed competitions, was in neither `matches` nor
    # `out_of_scope`; nothing in the log said why it left, and the content guard refused the push. A row the filter
    # keeps out on purpose is still kept out: it has a stated reason in `out_of_scope`.
    _scope_dropped = locals().get("_scope_dropped", set())
    if args.out and os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as f:
                _previous_matches = json.load(f).get("matches") or []
        except (OSError, ValueError):
            _previous_matches = []
        _have = {m.get("match_key") for m in out_matches}
        _scoped = {m.get("match_key") for m in (out_of_scope.get("matches") or []) if isinstance(m, dict)}
        _scoped = _scoped | _scope_dropped
        _followed = set(_centre) if _centre else None
        _carried_rows = []
        for _row in _previous_matches:
            _key = _row.get("match_key") if isinstance(_row, dict) else None
            if not _key or _key in _have or _key in _scoped:
                continue
            if _followed is not None and _key not in _followed:
                continue
            _copy = dict(_row)
            _copy["carried_not_derived"] = True
            _copy["carried_reason"] = ("this build derived nothing for this row, it is not in the out_of_scope block, "
                                       "and it is in the followed list, so the row the previous file carries is kept")
            _carried_rows.append(_copy)
        if _carried_rows:
            print("carried %d row(s) this build derived nothing for: %s"
                  % (len(_carried_rows), ", ".join(sorted(str(r["match_key"]) for r in _carried_rows)[:6])))
            out_matches = out_matches + _carried_rows

    # Idempotent: a build that changes nothing but its own timestamp must leave the file
    # alone. Rewriting it every cycle turns every state check red without any fact having
    # changed, and a reader cannot tell that from a real edit.
    unchanged = False
    try:
        with open(args.out, encoding="utf-8") as f:
            previous = json.load(f)
        prev_cmp = dict(previous)
        new_cmp = dict(doc)
        # Two fields describe this build rather than the world, and both must be excluded from
        # the comparison: the timestamp, and change_against_previous_build, which is a diff
        # against whatever file was on disk a moment ago. Including either one makes every
        # run look different from the last, which is how the file churned every cycle.
        # 2026-12-11 (parent): `write_attempt` is the third field that describes the build rather than the world.
        # It was left out of this list, so the rebuild put a fresh attempt clock on the document after the
        # comparison, the next run compared a document without it against a file with it, and every derivation
        # looked like a change - measured as a dirty tree on every fire and a push.sh refusal in twelve lanes.
        carried = {}
        for volatile in ("generated_at", "change_against_previous_build", "write_attempt"):
            carried[volatile] = prev_cmp.pop(volatile, None)
            new_cmp.pop(volatile, None)
        if carried["generated_at"] and prev_cmp == new_cmp:
            for volatile, value in carried.items():
                if value is not None:
                    doc[volatile] = value
            unchanged = True
    except (OSError, ValueError):
        unchanged = False

    # a rebuild may not quietly delete the layer. A drop of more than GUARD_SLACK matches
    # against the file already on disk fails the build instead of publishing it - a second builder writing a different
    # schema to this same path once looked exactly like 73 deleted matches, and nobody reading the file could tell.
    # this guard shipped once as a NameError, because the constant it needs was added in a
    # commit the running checkout did not have - and a NameError names neither the constant nor the file, so the step
    # just died. The guard now fails closed with its own message: a missing constant refuses the write and says which
    # constant, in which file, instead of crashing the workflow with a traceback nobody can act on.
    # The record a refusal leaves goes on the served layer, and only when this run is publishing it. A probe is a
    # build held against a file to see what it would do; writing its refusal into the repo's own layer would put a
    # test's verdict on a published file (2026-12-11: a test run of this guard wrote its refusal onto
    # match_satellite_verified.json, which is exactly the kind of write a probe must never make).
    _published_layer = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    'match_satellite_verified.json')
    _repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep
    _publishing_now = (os.path.abspath(args.previous or args.out) == _published_layer
                       or os.path.abspath(args.out) == _published_layer
                       or os.path.abspath(args.out).startswith(_repo))
    refusal_target = _published_layer if _publishing_now else None
    prev_doc_for_guard = {}
    if refusal_target:
        try:
            with open(refusal_target, encoding="utf-8") as _f:
                prev_doc_for_guard = json.load(_f)
        except (OSError, ValueError):
            prev_doc_for_guard = {}
    guard_slack = globals().get("GUARD_SLACK")
    if not isinstance(guard_slack, int):
        sys.stderr.write("refusing to write %s: the delete guard cannot run because GUARD_SLACK is not defined in this "
                         "checkout (it belongs at module level in scripts/derive_match_satellite.py). A rebuild that "
                         "cannot be checked is not a rebuild to publish.\n" % args.out)
        if refusal_target:
            record_refusal(refusal_target, doc, nonnull(prev_doc_for_guard), nonnull(doc),
                           why='the delete guard cannot run: GUARD_SLACK is not defined in this checkout')
        return 3

    # the guard measures the file this run REPLACES, never the path it happens to write to. The lane writes a
    # temporary path and moves it over the published file afterwards, so measuring --out there measured a file that
    # did not exist: prev_count was None and the guard could not refuse anything.
    prev_path = args.previous or args.out
    prev_count = None
    try:
        with open(prev_path, encoding="utf-8") as f:
            prev_count = len((json.load(f) or {}).get("matches") or [])
    except (OSError, ValueError):
        prev_count = None
    if prev_count is None:
        # nothing to measure is not a pass: it is said out loud, with the path, so a guard measuring the wrong file
        # shows up in the log instead of reading as a clean rebuild
        sys.stderr.write("note: the delete guard measured nothing - %s could not be read, so this rebuild was not "
                         "checked against a published file (pass --previous <published file> to measure one)\n"
                         % prev_path)
    new_count = len(doc.get("matches") or [])
    # Two different statements, and neither may swallow the other:
    #   --previous  "compare me with the file I replace"          - true of any run that names one
    #   the baseline "do not go below the layer this repo serves" - true only of a run that publishes that layer
    # A run writing a scratch path with --previous is a probe against a file, so it is held to the file and not to
    # the repo's floor. A run writing the published file in place is publishing, so it is held to both.
    #
    # 2026-12-10: the floor used to REPLACE the published-file comparison - `if floor is None and prev_count ...` -
    # so once the baseline existed, a build of 300 could be moved over a published 329 and 29 matches would vanish
    # with nothing said. The guard that protected a shrink became the reason the other protection stopped running.
    # The lane writes /tmp/msv.json and `mv`s it over the published file, so "is --out inside the repo" is not the
    # question: the question is whether the file this run measures or replaces IS the layer the repo serves. A
    # --previous naming any other path (a test's published.json in a temp directory) is a probe against that file.
    published_layer = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   'match_satellite_verified.json')
    publishing = (os.path.abspath(prev_path) == published_layer
                  or os.path.abspath(args.out) == published_layer
                  or os.path.abspath(args.out).startswith(
                      os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep))
    floor, floor_reason, floor_before, floor_after, floor_lane = baseline_floor()
    if not publishing:
        floor = None
    # both are evaluated, and every refusal is printed by name: a guard that returns at the first failing check
    # hides the rest, which is how two failing tests came to look like tests that disagreed with the guard.
    lines = guard_refusals(new_count, prev_count, floor, floor_reason, prev_path, args.out, guard_slack,
                           floor_before if publishing else None, floor_after if publishing else None,
                           floor_lane if publishing else None,
                           out_of_scope_count=out_of_scope.get("count") or 0)
    for line in lines:
        sys.stderr.write(line)
    if any(line.startswith("refusing") for line in lines):
        if refusal_target:
            record_refusal(refusal_target, doc, nonnull(prev_doc_for_guard), nonnull(doc),
                           why=' '.join(line.strip() for line in lines if line.startswith("refusing"))[:400])
        return 3

    if not unchanged:
        write_attempt(doc, nonnull(doc), False, path=args.out)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)

    print(json.dumps({
        "out": args.out,
        "unchanged": unchanged,
        "coverage": coverage,
        "out_of_scope": {"count": out_of_scope["count"], "state": out_of_scope["state"]},
        "channels_published": len(published_channels),
        "channels_published_as_app": sorted(app_only_published),
        "channels_published_as_unknown": sorted(x for x in unknown_published if x),
        "unsourced_lines_not_published": unsourced,
        "not_printed_lines": not_printed,
        "channels_whose_lines_changed": len(stale_compared),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
