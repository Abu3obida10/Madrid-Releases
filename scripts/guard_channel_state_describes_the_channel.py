#!/usr/bin/env python3
"""A row that names a channel may not say, anywhere, that there is no channel.

Why
---
2026-12-13 (parent): the Ahly x Petrojet card read «مفيش ناقل» in the app while `match_center.json` held the
channel. Two fields on the row said otherwise, and both were ours:

  * `channel_provenance.state = none_available`, reason «لم يُعلن ناقل هذه المباراة بعد», dated
    2026-12-09T22:14:55Z - a verdict written when the row had no channel, never revisited, because the branch
    that would have revisited it skipped every row that had one. 7 rows.
  * `channel_state = source_stale`, because the lane's stamp was older than six hours. That word describes the
    age of a read, not a channel, and a reader treats it as silence. 358 of the 360 rows with a channel.

The words that say "we do not know"
------------------------------------
`none_available`, `not_checked`, `not_read`, `outside_window`, `source_stale`, `not_announced_yet` and
`source_has_no_broadcaster`. The last two are legitimate beside a channel when the row also carries
`channel_state_known_elsewhere`: the lane's own page has no broadcaster, another source names one, and the row
says where it came from. That exemption is the difference between a contradiction and a documented case - six
rows are the documented case and one was the contradiction.

A ratchet, not a rule
---------------------
The accepted count is signed in scripts/channel_state_baseline.json. The target is zero for both checks.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

FILE = "match_center.json"

# words that say the row does not know a channel
UNKNOWN_WORDS = ("none_available", "not_checked", "not_read", "outside_window", "source_stale",
                 "not_announced_yet", "source_has_no_broadcaster")


def http_loader(base_url, timeout=60):
    def load(name):
        req = urllib.request.Request(base_url.rstrip("/") + "/" + name,
                                     headers={"user-agent": "madrid-channel-state-guard"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise LookupError("http %d" % e.code)
        except urllib.error.URLError as e:
            raise LookupError(str(e.reason))

    return load


def check(payload):
    rows = (payload or {}).get("matches") or []
    with_channel = [r for r in rows if isinstance(r, dict) and str(r.get("channel_ar") or "").strip()]
    verdict, state = [], []
    for r in with_channel:
        prov = r.get("channel_provenance")
        prov_state = str((prov or {}).get("state") or "").strip() if isinstance(prov, dict) else ""
        if prov_state in ("none_available", "not_checked"):
            verdict.append(r.get("match_key"))
        word = str(r.get("channel_state") or "").strip()
        if word in UNKNOWN_WORDS and not str(r.get("channel_state_known_elsewhere") or "").strip():
            state.append("%s (%s)" % (r.get("match_key"), word))
    return {"rows": len(rows), "with_channel": len(with_channel),
            "verdict_without_a_channel": len(verdict), "verdict_keys": verdict,
            "state_says_unknown": len(state), "state_keys": state}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url")
    ap.add_argument("--dir")
    ap.add_argument("--ratchet", action="store_true")
    ap.add_argument("--baseline", default="scripts/channel_state_baseline.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.base_url:
        load = http_loader(args.base_url)
    elif args.dir:
        def load(name):
            path = os.path.join(args.dir, name)
            if not os.path.exists(path):
                raise LookupError("missing")
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
    else:
        ap.error("one of --base-url or --dir is required")

    try:
        payload = load(FILE)
    except LookupError as e:
        # parent instructed, 2026-12-17: a guard that cannot read its input warns and continues. Measured with the
        # file absent: this returned 2 and the run stopped for a file the guard needed, which is the shape of the
        # three incidents the rule came from.
        print("WARN: channel-state guard: %s could not be read (%s) - nothing measured this run, and the run "
              "continues" % (FILE, e))
        return 0

    r = check(payload)
    print("channel-state guard: %d row(s) walked, %d name a channel; %d carry a \"no channel\" verdict, "
          "%d carry a state that says we do not know" % (r["rows"], r["with_channel"],
                                                         r["verdict_without_a_channel"],
                                                         r["state_says_unknown"]))
    for k in r["verdict_keys"][:20]:
        print("  verdict beside a channel: %s" % k)
    for k in r["state_keys"][:20]:
        print("  state beside a channel: %s" % k)

    if not args.ratchet:
        return 1 if (r["verdict_without_a_channel"] or r["state_says_unknown"]) else 0

    if not os.path.exists(args.baseline):
        # parent instructed, 2026-12-17: a guard that cannot read its own input warns and continues. The baseline
        # is what this guard measures against, not what it measures - a missing baseline means it judges nothing,
        # not that the run must stop. Exit 2 here held the lane for a file the guard needed, which is the shape of
        # the three incidents this rule came from.
        print("WARN: channel-state guard: no baseline at %s - a ratchet with no baseline cannot judge, so it "
              "judges nothing this run and the run continues" % args.baseline)
        return 0
    with open(args.baseline, encoding="utf-8") as fh:
        baseline = json.load(fh)
    if not (baseline.get("decided_by") and baseline.get("decided_at")):
        print("channel-state guard: the baseline carries no signature - an accepted count nobody signed is not a "
              "decision")
        return 2

    failed = False
    for name, measured, keys in (("verdict_without_a_channel", r["verdict_without_a_channel"], r["verdict_keys"]),
                                 ("state_says_unknown", r["state_says_unknown"], r["state_keys"])):
        entry = baseline.get(name) or {}
        accepted = int(entry.get("total") or 0)
        signed = entry.get("keys") or []
        unknown = [k for k in keys if k not in signed]
        if unknown:
            print("channel-state guard: %s - %d row(s) not in the baseline: %s"
                  % (name, len(unknown), ", ".join(unknown[:10])))
            failed = True
        elif measured > accepted:
            print("channel-state guard: %s - %d measured, baseline accepts %d" % (name, measured, accepted))
            failed = True
        elif measured < accepted:
            print("channel-state guard: %s - %d left, the baseline accepts %d - lower it"
                  % (name, measured, accepted))
    if failed:
        return 1
    print("channel-state guard: ratchet holds - %d verdict(s), %d state(s)"
          % (r["verdict_without_a_channel"], r["state_says_unknown"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
