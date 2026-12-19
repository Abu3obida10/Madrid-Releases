#!/usr/bin/env python3
"""The publish-state dictionary: the one place the six absence words live.

Contract: docs/state-contract.md (v1). Nothing in this module reads or writes a file, imports a repo module, or
touches the network: it is a vocabulary and the validators that hold a published file to it. Every published file
that carries a state imports from here, so one meaning has one name in every file and a seventh word cannot be
invented in one lane.

Why it exists, measured 2026-12-11 on 5f5737c: 80 published files carried 97 state-bearing field names and 735
distinct (field, value) pairs. One field carried a lifecycle, a provenance and a source name in the same row
(`match_center.json` `state`: `not_started` on 424 rows, `single_source_ys` on 47, `preseeded_from_channels` on
30). Twenty-two files carried 2,199 `*_reason` fields, most of them sentences. None of that could be counted,
compared between cycles, or asserted by a guard.

The three axes this module keeps apart (§2 of the contract):

    value       what it is                     `finished`, `2-1`, `beIN 1`
    absence     why there is no value          one of ABSENCE, six words, one meaning each
    provenance  which read produced it         `source()`, a record, never a sentence
"""

STATE_CONTRACT_VERSION = "1"

# §3.1. Six words. Each entry is (what it means, the test that decides it). A reader who cannot answer the test
# with a yes or a no has not classified the row yet.
ABSENCE = {
    "absent": (
        "The source was read and states there is nothing. A stated negative, or an item the source does not cover.",
        "Does the source carry a block, a field or a scope that states the absence?",
    ),
    "not_read": (
        "A read was due for this item and did not happen, or it happened and failed.",
        "Was a request issued, and did it return an error, a block or an unparseable body?",
    ),
    "not_probed": (
        "No read was ever issued for this item. Nobody tried.",
        "Does no request exist for this item in any cycle we can see?",
    ),
    "no_source_id": (
        "We hold no id that addresses the source for this item, so no read can be issued.",
        "Could the reader not build a URL because the id is missing?",
    ),
    "outside_window": (
        "The item is addressable and readable, and sits outside the window this lane reads.",
        "Does a declared window put this item's time outside it?",
    ),
    "no_data_at_source": (
        "The read succeeded and the source returned an empty payload where data was expected.",
        "Did the tab or array exist and come back empty?",
    ),
}

# §3.2. Structural first: the reasons a read cannot exist outrank the reasons it failed, which outrank what the
# source answered. First that holds wins, so two readers classify one row the same way.
ABSENCE_PRECEDENCE = (
    "no_source_id",
    "outside_window",
    "not_probed",
    "not_read",
    "no_data_at_source",
    "absent",
)

# §3.3. Level two. The six words say why there is no value; they are too coarse to act on, so every absence also
# carries one of these, and each maps to exactly one word. A code that needs a second meaning gets a second code,
# never a second word.
REASONS = {
    # absent: the source answered, and the answer was "none"
    "source_states_none": "absent",
    "page_has_no_block": "absent",
    "out_of_scope": "absent",
    "not_published_yet": "absent",
    "no_arabic_form": "absent",  # the source names it, but only in Latin
    "unwitnessed": "not_read",  # a value was removed because the read behind it was never witnessed
    # absent, in the satellite lane: the registry answered, and its answer was "no line", each for a different
    # reason a viewer would act on differently (2026-12-11, S5a).
    "app_only_channel": "absent",       # the channel is a platform, not a transponder
    "terrestrial_channel": "absent",    # a known channel that is not on a satellite at all
    "no_publishable_line": "absent",    # lines exist and none carries a recorded source
    "no_satellite_line": "absent",      # the feed looked and found no tuning line
    # not_read: a request was issued and did not produce a readable answer
    "http_403": "not_read",
    "http_404": "not_read",
    "http_5xx": "not_read",
    "timeout": "not_read",
    "unparseable": "not_read",
    "reader_crashed": "not_read",
    "blocked": "not_read",
    "read_failed": "not_read",  # a read was due and failed, and the lane recorded no finer cause
    # not_probed: nobody issued a request
    "no_probe_issued": "not_probed",
    "lane_does_not_probe": "not_probed",
    "retired_lane": "not_probed",
    # no_source_id: there is no address to request
    "no_fotmob_id": "no_source_id",
    "no_ys_id": "no_source_id",
    "no_registry_id": "no_source_id",
    "no_page_link": "no_source_id",
    # outside_window: a window names the item and excludes it
    "before_read_window": "outside_window",
    "after_read_window": "outside_window",
    "beyond_backlog": "outside_window",
    # no_data_at_source: the read worked and the payload was empty
    "empty_payload": "no_data_at_source",
    "zero_rows": "no_data_at_source",
    "tab_missing": "no_data_at_source",
}

# §3.4. What a reader should do next, beside the reason. It is not a seventh word: the absence is still `absent`
# when the source has not published yet, and `after_kickoff` says when to look again.
RETRY_HINTS = (
    "after_kickoff",
    "next_cycle",
    "after_publish",
    "after_window_opens",
    "never",
)

# §4.4. What the thing is. Never why a field is empty, and never which read produced it.
LIFECYCLE = (
    "scheduled",
    "live",
    "finished",
    "postponed",
    "cancelled",
    "abandoned",
    "unknown",
)

# §4.5. How the row came by its values. `carried` is the one word for "not from a full read"; which read carried it
# is in the source record, never in the state.
PROVENANCE = (
    "two_source",
    "single_source",
    "carried",
    "stub",
    "none",
    # Owner 2026-12-19 (parent 17:25 Cairo): «`none` معناها «محدش شهد» ودي حقيقة؛ الغياب مش حقيقة». A row whose
    # legacy `state` this dictionary cannot classify used to be written as `none` by the `.get(..., 'none')` default -
    # absence dressed as a witness fact. Measured on the served centre at 15:23Z: 46 of the 440 `none` rows had no
    # `state` at all (24), or one nobody registered (`feed_only` 21, `unknown` 1), and 7 of the 478 on
    # match_stats.json did the same. Those are `unset`: the field was never recorded.
    "unset",
)

# §5.3. One name per reader, and what each reader can produce. A value's reader must be able to emit that kind of
# value: a live tick feed cannot be the source of a referee name, and a result page is not a live read (§5.5).
READERS = {
    "365scores": ("score", "events", "lineups", "stats", "table"),
    "ysscores": ("channel", "commentator", "score", "lineups"),
    "ys": ("channel", "commentator", "kickoff"),
    "filgoal": ("score", "events", "channel"),
    "cafonline": ("score", "events"),
    "kooora": ("events", "scorers"),
    "live-feed": ("channel", "frequency"),
    "lyngsat": ("frequency", "transponder"),
    "kingofsat": ("frequency", "transponder"),
    "fotmob": ("stats", "lineups", "h2h"),
    "sofascore": ("lineups",),
    "telegram": ("news", "channel"),
    "rss": ("news",),
    "365scores-result": ("score", "events"),
    "match_channels": ("channel", "commentator"),
    "channels_frequencies": ("channel", "frequency"),
    "channels_freq_feed": ("channel", "frequency"),
    "unknown": (),
}

# §4.6. Vocabularies that are not about absence, registered so that one field cannot mean two things in two files.
# A value in one of these may never be an absence word: that is the leak that turned `not_parsed` into a state.
FIELD_VOCAB = {
    # The app reads `status` and it is the lifecycle it draws (HomeScreen.kt maps live / finished / postponed, and
    # every other word renders as "not started"). A bare name is allowed when it is registered here: the rule is one
    # meaning per name, not one spelling.
    "status": LIFECYCLE,
    "match_status": LIFECYCLE,
    "provenance_state": PROVENANCE,
    "stats_state": ("present", "partial") + PROVENANCE,
    "scorers_state": ("parsed", "needs_review"),
    "value_freshness": ("fresh", "stale", "stored"),
}

# §4.6 / §2.4. A field whose allowed words ARE absence words belongs here, not in FIELD_VOCAB: the rule that a value
# vocabulary never carries an absence word is what keeps `not_parsed` from becoming a state, and an access record is
# the opposite case - `state` on it is the absence, and `tuned` is the value case where the row carries tuning numbers
# and the record says which read produced them. Registering it in FIELD_VOCAB made the two rules collide: measured
# 2026-12-12, test_no_absence_word_leaks_into_a_value_vocabulary failed on access_evidence alone.
STATE_VOCAB = {
    "access_evidence": ("tuned",) + tuple(ABSENCE),
}

# §7.1. Every counter registered here is recomputed from the document it sits in. The value is a function that
# takes the parsed document and returns an int; a counter with no entry cannot be checked and may not be published.
COUNTERS = {}

ABSENCE_KEYS = ("state", "reason", "detail", "retry_hint")


class ContractError(ValueError):
    """A published value that cannot be written under the contract."""


def register_counter(file_name, counter):
    """Register the derivation of one published counter: `file`, `counter`, `doc -> int`."""

    def keep(fn):
        COUNTERS.setdefault(file_name, {})[counter] = fn
        return fn

    return keep


def marker():
    """What a migrated file carries at the top level (§9.1)."""
    return {"state_contract": STATE_CONTRACT_VERSION}


def is_absence_word(word):
    return word in ABSENCE


def vocabulary(field):
    """The registered values for a non-absence field, or None when the field is not registered."""
    return FIELD_VOCAB.get(field) or STATE_VOCAB.get(field)


def parse_instant(value):
    """A stamp to an aware datetime, or None. 'Z' and a bare offset both parse; comparing the strings does not."""
    from datetime import datetime, timezone

    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def absence(state, reason, detail=None, retry_hint=None):
    """Build the record that sits beside an empty field (§6.1). Raises when the record would not survive §11.2."""
    if state not in ABSENCE:
        raise ContractError("%r is not one of the six absence words: %s"
                            % (state, ", ".join(sorted(ABSENCE))))
    if not reason:
        raise ContractError("an absence needs a reason code from the registry; %r carries none" % state)
    if reason not in REASONS:
        raise ContractError("%r is not a registered reason code" % (reason,))
    if REASONS[reason] != state:
        raise ContractError("reason %r belongs to %r, not to %r" % (reason, REASONS[reason], state))
    if retry_hint is not None and retry_hint not in RETRY_HINTS:
        raise ContractError("%r is not a retry hint: %s" % (retry_hint, ", ".join(RETRY_HINTS)))
    record = {"state": state, "reason": reason}
    if detail is not None:
        record["detail"] = str(detail)
    if retry_hint is not None:
        record["retry_hint"] = retry_hint
    return record


# §2.4 / §5.2. The record that says what decided a broadcast row's access, as an object and never a sentence.
# Measured 2026-12-11: `match_satellite_verified.json` carried 805 of these as prose in 14 distinct sentences, and no
# guard could recompute one of them. The sentence is not thrown away - it moves to `detail`, where §3.5 allows it.
ACCESS_EVIDENCE_KEYS = ("reader", "read", "read_at_utc", "looked_up", "state", "reason", "detail", "witnesses")
ACCESS_MATCHED_BY = ("channel_id", "name", "unresolved")


def access_evidence(reader, read, read_at_utc, key, matched_by, state, reason=None, detail=None, witnesses=None):
    """Build the access record for one broadcast row. Raises when the record would not survive its own checker."""
    if reader not in READERS:
        raise ContractError("%r is not a registered reader" % (reader,))
    if not str(read or "").strip():
        raise ContractError("an access record names the file it read, got %r" % (read,))
    if parse_instant(read_at_utc) is None:
        raise ContractError("an access record needs the read time of the file it read, got %r" % (read_at_utc,))
    record = {"reader": reader, "read": str(read), "read_at_utc": str(read_at_utc),
              "looked_up": {"key": key if key is not None else "", "matched_by": matched_by}, "state": state}
    if reason is not None:
        record["reason"] = reason
    if detail is not None and str(detail).strip():
        record["detail"] = str(detail)
    if witnesses is not None:
        record["witnesses"] = witnesses
    problems = check_access_evidence(record)
    if problems:
        raise ContractError("access evidence for %r: %s" % (key, "; ".join(problems)))
    return record


def check_access_evidence(record):
    """Every way an access record can fail §2.4/§5.2, as a list of sentences. Empty list = clean."""
    problems = []
    if not isinstance(record, dict):
        return ["access evidence must be an object, got %s (a sentence cannot be counted or asserted)"
                % type(record).__name__]
    extra = sorted(k for k in record if k not in ACCESS_EVIDENCE_KEYS)
    if extra:
        problems.append("unregistered keys on the access record: %s" % ", ".join(extra))
    if record.get("reader") not in READERS:
        problems.append("%r is not a registered reader" % (record.get("reader"),))
    if not str(record.get("read") or "").strip():
        problems.append("no file named in `read`")
    if parse_instant(record.get("read_at_utc")) is None:
        problems.append("read_at_utc is not an instant: %r" % (record.get("read_at_utc"),))
    looked = record.get("looked_up")
    if not isinstance(looked, dict):
        problems.append("looked_up must be an object with key and matched_by")
    else:
        if looked.get("matched_by") not in ACCESS_MATCHED_BY:
            problems.append("matched_by %r is not one of %s"
                            % (looked.get("matched_by"), ", ".join(ACCESS_MATCHED_BY)))
        if looked.get("key") in (None, ""):
            problems.append("looked_up.key is empty: the record does not say what was looked up")
    state = record.get("state")
    reason = record.get("reason")
    if state == "tuned":
        if reason:
            problems.append("a tuned row carries no absence reason, got %r" % (reason,))
    elif state not in ABSENCE:
        problems.append("%r is neither `tuned` nor one of the six absence words" % (state,))
    else:
        if not reason:
            problems.append("no reason code for the absence %r" % (state,))
        elif reason not in REASONS:
            problems.append("%r is not a registered reason code" % (reason,))
        elif REASONS[reason] != state:
            problems.append("reason %r belongs to %r, not to %r" % (reason, REASONS[reason], state))
    witnesses = record.get("witnesses")
    if witnesses is not None and (isinstance(witnesses, bool) or not isinstance(witnesses, int) or witnesses < 1):
        problems.append("witnesses must be a positive integer, got %r" % (witnesses,))
    return problems


def check_absence(record):
    """Every way an absence record can fail §11.2, as a list of sentences. Empty list = clean."""
    problems = []
    if not isinstance(record, dict):
        return ["an absence record must be an object, got %s" % type(record).__name__]
    extra = [k for k in record if k not in ABSENCE_KEYS]
    if extra:
        problems.append("unregistered keys on the absence record: %s (free text belongs in detail)" % ", ".join(sorted(extra)))
    state = record.get("state")
    if state not in ABSENCE:
        problems.append("%r is not one of the six absence words" % (state,))
    reason = record.get("reason")
    if not reason:
        problems.append("no reason code")
    elif reason not in REASONS:
        problems.append("%r is not a registered reason code" % (reason,))
    elif state in ABSENCE and REASONS[reason] != state:
        problems.append("reason %r belongs to %r, not to %r" % (reason, REASONS[reason], state))
    hint = record.get("retry_hint")
    if hint is not None and hint not in RETRY_HINTS:
        problems.append("%r is not a retry hint" % (hint,))
    detail = record.get("detail")
    if detail is not None and not isinstance(detail, str):
        problems.append("detail must be a string")
    return problems


def check_state_word(word, field=None):
    """A state word that names a source is not a state (§4.3)."""
    problems = []
    text = str(word or "")
    for reader in READERS:
        if reader != "unknown" and reader.lower() in text.lower():
            problems.append("%r names the reader %r; the reader is a field, not part of the state" % (text, reader))
            break
    if field:
        registered = FIELD_VOCAB.get(field) or STATE_VOCAB.get(field)
        if registered and text not in registered:
            problems.append("%r is not in the registered vocabulary for %s: %s"
                            % (text, field, ", ".join(registered)))
    return problems


def source(reader, url, read_at_utc, cycle=None, http=None, kind=None):
    """Build the read record that produced a value (§5.2). Raises when it cannot describe a real read."""
    if reader not in READERS:
        raise ContractError("%r is not a registered reader" % (reader,))
    if kind is not None and kind not in READERS[reader]:
        raise ContractError("reader %r does not emit %r; it emits %s"
                            % (reader, kind, ", ".join(READERS[reader]) or "nothing"))
    if not str(url or "").strip():
        raise ContractError("a read record needs the page it read")
    if parse_instant(read_at_utc) is None:
        raise ContractError("a read record needs a read time, got %r" % (read_at_utc,))
    if cycle is not None and parse_instant(cycle) is None:
        raise ContractError("a cycle stamp that is not an instant: %r" % (cycle,))
    record = {"reader": reader, "url": str(url), "read_at_utc": str(read_at_utc)}
    if cycle is not None:
        record["cycle"] = str(cycle)
    if http is not None:
        record["http"] = int(http)
    return record


def check_source(record, generated_at=None, window=None, kind=None):
    """Every way a read record can fail §11.1, as a list of sentences. Empty list = clean."""
    problems = []
    if isinstance(record, str):
        return ["the source is a string (%r); a source is the read that produced the value, as a record" % record[:60]]
    if not isinstance(record, dict):
        return ["the source must be an object, got %s" % type(record).__name__]
    reader = record.get("reader")
    if reader not in READERS:
        problems.append("%r is not a registered reader" % (reader,))
    elif kind is not None and kind not in READERS[reader]:
        problems.append("reader %r does not emit %r" % (reader, kind))
    if not str(record.get("url") or "").strip():
        problems.append("no page url")
    read_at = parse_instant(record.get("read_at_utc"))
    if read_at is None:
        problems.append("no read time")
    generated = parse_instant(generated_at)
    if read_at is not None and generated is not None and read_at > generated:
        problems.append("read at %s is after the file's own generated_at %s" % (record.get("read_at_utc"), generated_at))
    if read_at is not None and window:
        start = parse_instant(window.get("from"))
        end = parse_instant(window.get("to"))
        if start is not None and read_at < start:
            problems.append("read at %s is before the read window opens (%s)" % (record.get("read_at_utc"), window.get("from")))
        if end is not None and read_at > end:
            problems.append("read at %s is after the read window closes (%s)" % (record.get("read_at_utc"), window.get("to")))
    if record.get("cycle") is not None and parse_instant(record.get("cycle")) is None:
        problems.append("cycle is not an instant")
    return problems


def check_counters(doc, file_name):
    """Recompute every registered counter and compare (§7.1, §11.3). Empty list = the counters count what they say."""
    problems = []
    for counter, derive in sorted(COUNTERS.get(file_name, {}).items()):
        published = doc.get(counter)
        if published is None:
            published = (doc.get('counts') or {}).get(counter)
        if published is None:
            problems.append("%s is registered for %s and is not published" % (counter, file_name))
            continue
        computed = derive(doc)
        if computed != published:
            problems.append("%s publishes %r and the rows say %r" % (counter, published, computed))
    return problems


# --- The shape of a row (§Annex B) and the app's read contract (§B5) -------------------------------------------

# What the launcher reads off a match_center row, from Real-TV build-240 `LiveMatch.kt` `rowToInfo` and
# `parseBroadcasters`. Not from memory of the app: from the file, 2026-12-11. A shape that drops or renames one of
# these changes a screen, so `check_app_contract` holds a reshaped row to this list.
APP_READS = frozenset({
    'match_key', 'home_ar', 'home_team_id', 'home_fotmob_id', 'away_ar', 'away_team_id', 'away_fotmob_id',
    'competition_ar', 'channel_ar', 'channel_alt', 'channel_others', 'channel_state', 'channel_absent_kind',
    'commentator_ar', 'stadium_ar', 'referee_ar', 'round_ar', 'kickoff_utc', 'date', 'status', 'status_unresolved',
    'state', 'score_home', 'score_away', 'score_is_current', 'score_source_state', 'minute', 'note_ar', 'note',
    'followed', 'follow_reason', 'follow_evidence', 'scorers_state', 'goals_state', 'postponed_reason_ar',
    'postponed_source_label', 'postponed_source_url', 'shootout', 'scorers', 'channels',
})

# The keys the launcher reads inside `channels[]` and `satellites[]` (Real-TV build-240 `parseBroadcasters`). The
# array is preferred over the flat channel names, and it is the only path by which a frequency reaches a screen, so
# a row that loses it loses the tuning numbers.
APP_READS_IN_CHANNELS = frozenset({
    'channel_ar', 'name_ar', 'channel', 'name', 'satellites',
})
APP_READS_IN_SATELLITES = frozenset({
    'satellite', 'position', 'frequency_mhz', 'frequency', 'polarity', 'symbol_rate_ksps', 'symbol_rate', 'fec',
})

# The values the app branches on, not only the names it reads. `state == "appended_by_mirror"` decides whether the
# screen says the score is unconfirmed (LiveMatch.kt:232); a rename to `carried` would flip 73 rows to "confirmed"
# without a single field disappearing. So the contract is (field, value).
APP_VALUE_BRANCHES = {
    'state': ('appended_by_mirror',),
    'status': ('live', 'finished', 'postponed'),
    'scorers_state': ('parsed',),
    # 2026-12-15 (parent 16:44 Cairo): the build publishes two more values than this list accepted - `missing`
    # (a finished row whose list no source stated) and `incomplete` (a list that is there and short, published
    # with `goals_partial`). A contract that does not carry what the writer writes counts the writer's own values
    # as unknown, which is the same defect as a field nobody reads.
    'goals_state': ('recorded', 'not_recorded', 'zero_zero', 'missing', 'incomplete'),
    'coverage': ('full',),
}

LIFECYCLE_FROM = {
    'not_started': 'scheduled',
    'scheduled': 'scheduled',
    'live': 'live',
    'finished': 'finished',
    'postponed': 'postponed',
    'cancelled': 'cancelled',
    'abandoned': 'abandoned',
}

# §Annex A: the fifteen values of `match_center.state`, mapped. A state that names a reader loses the reader.
PROVENANCE_FROM = {
    'not_started': 'none',
    'two_source_agree': 'two_source',
    'single_source': 'single_source',
    'single_source_filgoal_only': 'single_source',
    'single_source_ys': 'single_source',
    'single_source_ysscores': 'single_source',
    'single_source_ysscores_no_filgoal_row': 'single_source',
    'single_source_365scores': 'single_source',
    'single_source_filgoal': 'single_source',
    'single_source_cafonline': 'single_source',
    'appended_by_mirror': 'carried',
    'preseeded_from_channels': 'carried',
    'seeded_from_channel': 'carried',
    'seeded_from_channel_scored': 'carried',
    'ticks_fill_only': 'carried',
    'stub_channel_only': 'stub',
    'stub_saudi_fd': 'stub',
}

# The absence words this repo used before the dictionary, each mapped to a word and a reason it can defend. A word
# that is not here cannot be migrated silently: it fails, and the lane that owns the file decides it.
ABSENCE_FROM_LEGACY = {
    'not_published': ('absent', 'source_states_none'),
    'not_published_yet': ('absent', 'not_published_yet'),
    'not_announced': ('absent', 'not_published_yet'),
    'not_announced_yet': ('absent', 'not_published_yet'),
    'page_has_no_referee': ('absent', 'page_has_no_block'),
    'sources_read_none_named_one': ('absent', 'source_states_none'),
    'page_has_no_stadium': ('absent', 'page_has_no_block'),
    'page_has_no_round': ('absent', 'page_has_no_block'),
    'source_publishes_no_commentator': ('absent', 'source_states_none'),
    'not_read': ('not_read', 'read_failed'),
    'not_checked': ('not_read', 'read_failed'),
    'not_attempted': ('not_probed', 'no_probe_issued'),
    # 2026-12-13 (parent): `not_attempted` said one thing about two situations. A row a page was opened for keeps
    # the word this file already has for it (`page_read_no_name`, absent / not_published_yet); only a row with no
    # read evidence at all is a gap of ours, and only that one may read as `not_probed`.
    'never_attempted': ('not_probed', 'no_probe_issued'),
    'unreadable': ('not_read', 'unparseable'),
    'could_not_read': ('not_read', 'read_failed'),
    'fotmob_unreadable': ('not_read', 'unparseable'),
    'no_fotmob_id': ('no_source_id', 'no_fotmob_id'),
    'no_link': ('no_source_id', 'no_page_link'),
    'outside_read_window': ('outside_window', 'before_read_window'),
    'no_rows': ('no_data_at_source', 'zero_rows'),
    'named_in_latin_only': ('absent', 'no_arabic_form'),
    'removed_unwitnessed': ('not_read', 'unwitnessed'),
}

# The fields a row reads together, so one absence record covers the group (§Annex B, B1). The second element is the
# legacy marker the old shape used for that group, when it had one.
GROUPS = {
    'referee': (('referee_ar', 'referee_latin'), 'referee_ar_absent'),
    'stadium': (('stadium_ar',), 'stadium_ar_absent'),
    'coach_home': (('coach_home_ar',), 'coach_home_ar_absent'),
    'coach_away': (('coach_away_ar',), 'coach_away_ar_absent'),
    'round': (('round_ar',), 'round_ar_absent'),
    'commentator': (('commentator_ar', 'commentators'), None),
    'channel': (('channel_ar', 'channel_alt', 'channel_others'), None),
    'scorers': (('scorers',), None),
    'score': (('score_home', 'score_away'), None),
    'kickoff': (('kickoff_utc',), None),
}


def _has_value(row, names):
    for name in names:
        value = row.get(name)
        if value not in (None, '', [], {}, 'null'):
            return True
    return False


# Groups whose "why it is missing" already has a field in the old shape. Measured 2026-12-11 on the served
# match_center.json: 446 empty channel groups carry `channel_state` (391 not_published_yet, 48 box_overdue, 6
# no_broadcaster_named, 1 family_only), 22 empty commentator groups carry `not_listed`, and 13 empty scorer lists
# carry `parsed`, which is a read that found no goals rather than a group nobody read. Reading those markers is the
# difference between a real number and a number inflated by a default.
GROUP_STATE_MARKERS = {
    'channel': ('channel_state', {
        'not_published_yet': ('absent', 'not_published_yet'),
        'box_overdue': ('absent', 'not_published_yet'),
        'no_broadcaster_named': ('absent', 'source_states_none'),
        'family_only': ('absent', 'out_of_scope'),
        'not_listed': ('absent', 'source_states_none'),
    }),
    'commentator': ('commentator_state', {
        'not_listed': ('absent', 'source_states_none'),
        'not_announced_yet': ('absent', 'not_published_yet'),
        # 2026-12-12 (parent): `beyond_source_horizon` is a state the centre already served on 298 of its 437
        # not_started rows, and this dictionary did not know the word. A word it cannot classify falls through to
        # `not_probed`, which says "nobody tried" - so 298 rows outside the 7-day read horizon read as a gap of
        # ours, and the coverage table said 312 unprobed rows where the true number of fixtures nobody had asked
        # about was 14. The lane reads a fixture when it comes inside 7 days; before that it is outside the window
        # this lane reads, which is a word the contract already has.
        'beyond_source_horizon': ('outside_window', 'before_read_window'),
    }),
    'scorers': ('scorers_state', {
        'parsed': ('no_data_at_source', 'zero_rows'),
        'needs_review': ('not_read', 'unwitnessed'),
        'not_parsed': ('not_read', 'read_failed'),
    }),
    'score': ('score_source_state', {
        'unverified': ('not_read', 'unwitnessed'),
    }),
}


def group_records(row):
    """One record per group: present, or one of the six absences with a reason. A group with nothing and no marker
    is `not_probed`, because nobody recorded a read and that is the true statement."""
    out = {}
    for group, (names, marker) in GROUPS.items():
        if _has_value(row, names):
            out[group] = {'state': 'present'}
            continue
        state_field, state_words = GROUP_STATE_MARKERS.get(group, (None, {}))
        stated = str(row.get(state_field) or '').strip() if state_field else ''
        if stated in state_words:
            word, reason = state_words[stated]
            out[group] = absence(word, reason)
            continue
        legacy = row.get(marker) if marker else None
        if legacy and str(legacy) in ABSENCE_FROM_LEGACY:
            word, reason = ABSENCE_FROM_LEGACY[str(legacy)]
            out[group] = absence(word, reason)
        elif legacy:
            # A marker this dictionary cannot classify is not a `not_probed`: guessing would turn a word nobody has
            # looked at into a word that says "nobody looked". It stays as written and fails the shape check.
            out[group] = {'state': str(legacy), 'reason': 'unregistered_legacy_word'}
        else:
            out[group] = absence('not_probed', 'no_probe_issued')
    return out


def shape_row(row):
    """Add the contract's fields to a row without moving anything the app reads.

    Additive on purpose. `state` stays with its old value because the app compares it (LiveMatch.kt:232); the new
    `provenance_state` carries the same fact in the contract's vocabulary beside it, and `state` goes only after a
    build of the app reads the new field. Nothing here removes a key.
    """
    new = dict(row)
    legacy_state = str(row.get('state') or '')
    # A word this dictionary cannot classify is `unset`, never `none`: `none` is a fact about a witness that
    # was never there, and an unregistered state word is a gap in the dictionary, not a fact about the row.
    new['provenance_state'] = PROVENANCE_FROM.get(legacy_state, 'unset')
    new['match_status'] = LIFECYCLE_FROM.get(str(row.get('status') or '').strip().lower(), 'unknown')
    if new['provenance_state'] == 'carried':
        carried = row.get('channel_provenance') if isinstance(row.get('channel_provenance'), dict) else {}
        new['carried_from'] = {'file': carried.get('source_label') or carried.get('source') or None,
                               'cycle': carried.get('checked_at') or None}
    # Owner 2026-12-15: `reads{}` is the record of a READ, and it was built out of `read_at_utc` - the row's own
    # build clock. Measured on the served centre at 12:52Z: 233 of 410 finished rows carried a
    # `reads.score.read_at_utc` equal to their `read_at_utc` to the second, reader "unknown", so a field named for a
    # read carried the moment the row was written. That is the same lie as a serve clock standing in for a read clock,
    # and it made 234 rows with no read of their own look read. Only a real read writes `score_read_at_utc`
    # (build_match_center's page path and the live lane), so only that stamp may fill this record; a row nothing read
    # carries no entry rather than a false one.
    reads = {}
    url = row.get('score_read_url') or row.get('source_url')
    read_at = row.get('score_read_at_utc')
    if url and parse_instant(read_at):
        reads['score'] = source('unknown', url, read_at)
    new['reads'] = reads
    new['fields'] = group_records(row)
    return new


def check_row_shape(row):
    """Every way a shaped row can fail §Annex B, as a list of sentences. Empty list = clean."""
    problems = []
    if row.get('match_status') not in LIFECYCLE:
        problems.append('match_status %r is not in the lifecycle' % (row.get('match_status'),))
    if row.get('provenance_state') not in PROVENANCE:
        problems.append('provenance_state %r is not in the provenance vocabulary' % (row.get('provenance_state'),))
    fields = row.get('fields')
    if not isinstance(fields, dict):
        problems.append('no fields{} block')
    else:
        for group in GROUPS:
            record = fields.get(group)
            if record is None:
                problems.append('group %r has no record: an empty field with no reason' % group)
                continue
            if record.get('state') == 'present':
                continue
            for problem in check_absence(record):
                problems.append('%s: %s' % (group, problem))
    for key, record in (row.get('reads') or {}).items():
        for problem in check_source(record):
            problems.append('read %s: %s' % (key, problem))
    return problems


def check_app_contract(before, after):
    """B5: everything the launcher reads survives the reshape, with the value it branches on unchanged."""
    problems = []
    for key in sorted(APP_READS):
        if key not in before:
            continue
        if key not in after:
            problems.append('the app reads %r and the reshaped row dropped it' % key)
        elif before[key] != after[key]:
            problems.append('the app reads %r: %r became %r' % (key, before[key], after[key]))
    for key, words in APP_VALUE_BRANCHES.items():
        was = str(before.get(key) or '').strip().lower()
        now = str(after.get(key) or '').strip().lower()
        if was in words and now != was:
            problems.append('the app branches on %s == %r and the reshaped row says %r' % (key, was, now))
    return problems


# --- match_stats.json (§S4) -------------------------------------------------------------------------------------

# The fourteen keys the launcher shows (Real-TV build-240 `Books.kt` `SHOW`). A key is a contract: renaming one
# takes a row off the screen without an error. The file publishes four more (`clearances`, `interceptions`,
# `tackles`, `xg`) that the app ignores; they stay, and they are counted so a reader asking "why is this not shown"
# gets a number instead of a shrug.
STATS_KEYS_SHOWN = (
    'possession', 'shots', 'shots_on_target', 'shots_off_target', 'blocked_shots', 'passes', 'accurate_passes',
    'fouls', 'keeper_saves', 'yellow_cards', 'red_cards', 'corners', 'offsides', 'pass_accuracy',
)


def _stat_rows(doc):
    for match in doc.get('matches') or []:
        for row in match.get('stats') or []:
            if isinstance(row, dict):
                yield row


def stats_key_ignored(doc):
    """Distinct stat keys the file publishes and the app has no slot for."""
    return len({str(r.get('key')) for r in _stat_rows(doc) if r.get('key')} - set(STATS_KEYS_SHOWN))


def _numeric(value):
    """What the app does: strip one trailing '%' and parse. Anything else is a row it silently drops."""
    if isinstance(value, (int, float)):
        return True
    text = str(value if value is not None else '').strip()
    if text.endswith('%'):
        text = text[:-1]
    try:
        float(text)
        return True
    except ValueError:
        return False


def stat_value_not_numeric(doc):
    """Stat rows the app would drop without a word, because home or away is not a number."""
    return sum(1 for r in _stat_rows(doc) if not (_numeric(r.get('home')) and _numeric(r.get('away'))))


def _access_rows(doc):
    """Every broadcast row of every match: the population the access-evidence counters describe."""
    for m in doc.get('matches') or []:
        for b in m.get('broadcasts') or []:
            if isinstance(b, dict):
                yield b


def access_evidence_records(doc):
    """Broadcast rows whose access evidence is a record (§2.4). Prose is the defect this counter exists for."""
    return sum(1 for b in _access_rows(doc) if isinstance(b.get('access_evidence'), dict))


def access_evidence_prose(doc):
    """Broadcast rows still carrying a sentence where a record belongs."""
    return sum(1 for b in _access_rows(doc) if isinstance(b.get('access_evidence'), str))


def access_evidence_tuned(doc):
    """Broadcast rows whose access record says a tuning line was read: the value case, beside the absences."""
    return sum(1 for b in _access_rows(doc)
               if isinstance(b.get('access_evidence'), dict)
               and b['access_evidence'].get('state') == 'tuned')


def access_evidence_unconverted(doc):
    """Records that say they could not be built (`not_read` / `read_failed`), with the reason in their detail."""
    return sum(1 for b in _access_rows(doc)
               if isinstance(b.get('access_evidence'), dict)
               and b['access_evidence'].get('state') == 'not_read'
               and b['access_evidence'].get('reason') == 'read_failed')


def access_evidence_unmapped(doc):
    """Records whose read happened and whose word this lane had no mapping for (`not_read` / `unparseable`)."""
    return sum(1 for b in _access_rows(doc)
               if isinstance(b.get('access_evidence'), dict)
               and b['access_evidence'].get('state') == 'not_read'
               and b['access_evidence'].get('reason') == 'unparseable')


register_counter('match_satellite_verified.json', 'access_evidence_records')(access_evidence_records)
register_counter('match_satellite_verified.json', 'access_evidence_prose')(access_evidence_prose)
register_counter('match_satellite_verified.json', 'access_evidence_unconverted')(access_evidence_unconverted)
register_counter('match_satellite_verified.json', 'access_evidence_unmapped')(access_evidence_unmapped)
register_counter('match_satellite_verified.json', 'access_evidence_tuned')(access_evidence_tuned)
register_counter('match_stats.json', 'stats_key_ignored')(stats_key_ignored)
register_counter('match_stats.json', 'stat_value_not_numeric')(stat_value_not_numeric)

# `match_stats.state` mixes the three axes in one word: `finished` and `not_started` are the lifecycle,
# `ys_only` is provenance, and `no_fotmob_id` / `outside_read_window` / `fotmob_unreadable` / `not_read` /
# `not_played` are the reason the stats are missing. The app reads none of it (Books.kt reads match_key, stats and
# h2h), so the split is additive here too: `state` keeps its word, and the three axes are written beside it.
STATS_STATE = {
    'finished': ('finished', 'none', None),
    'not_started': ('scheduled', 'none', ('absent', 'not_published_yet', 'after_kickoff')),
    'ys_only': ('unknown', 'single_source', None),
    'no_fotmob_id': ('unknown', 'none', ('no_source_id', 'no_fotmob_id', None)),
    # 2026-12-12 (parent): `no_fotmob_id` was doing two jobs. A fixture the resolver asked for and the source
    # answered "no id" is `no_source_id`; one nobody ever asked for is a gap of ours, and it reads as
    # `not_probed` / `no_probe_issued`. The row carries which one in `state`, from data/fotmob_id_fixes.json.
    'not_attempted': ('unknown', 'none', ('not_probed', 'no_probe_issued', None)),
    'outside_read_window': ('unknown', 'none', ('outside_window', 'before_read_window', None)),
    'fotmob_unreadable': ('unknown', 'none', ('not_read', 'unparseable', None)),
    'not_read': ('unknown', 'none', ('not_read', 'read_failed', None)),
    'not_played': ('unknown', 'none', ('absent', 'not_published_yet', 'after_kickoff')),
    'left_centre_coverage': ('unknown', 'none', ('absent', 'out_of_scope', None)),
}


def shape_stats_row(row):
    """Add the three axes to a match_stats row. Additive: `state` keeps its word, and the app reads none of this."""
    new = dict(row)
    legacy = str(row.get('state') or '')
    # Same rule as shape_row: an unclassified stats state is `unset`, not a witness that said nothing.
    lifecycle, provenance, absent = STATS_STATE.get(legacy, ('unknown', 'unset', None))
    new['match_status'] = lifecycle
    new['provenance_state'] = provenance
    if row.get('stats'):
        record = {'state': 'present'}
    elif absent:
        word, reason, hint = absent
        record = absence(word, reason, retry_hint=hint)
    else:
        record = absence('not_probed', 'no_probe_issued')
    fields = dict(row.get('fields') or {})
    fields['stats'] = record
    new['fields'] = fields
    return new


def shape_stats_rows(doc):
    """Shape every row in place and return how many were shaped."""
    count = 0
    for i, row in enumerate(doc.get('matches') or []):
        shaped = shape_stats_row(row)
        for key in ('match_status', 'provenance_state', 'fields'):
            row[key] = shaped[key]
        count += 1
    return count
