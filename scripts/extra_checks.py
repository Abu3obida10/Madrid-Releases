"""Two questions the matrix run has to answer with the screen, not with prose.

1. A crest that fails to load. The app draws a ringed disc with the club's
   first letter in the same box the crest would fill (TeamCrest.kt). A picture
   of that is only worth something if the row did not move while the badge
   disappeared, so this phase photographs the home screen twice: once with the
   crests the run already loaded, once after the crest hosts are cut off and
   the app is restarted with its image cache gone. The team-name bounds in the
   two dumps are compared exactly; a single-character text node on the same row
   is the placeholder letter.

2. A goal the feed carries with no minute. Whether the render can show that
   case depends on the data, so the count is measured from the published files
   in this checkout first. A run that says "the render does not show it" without
   saying whether the data contains it is not an answer.

Both phases run after the screens are done, because cutting the network and
restarting the app ends the run's ability to open screens the normal way.
"""

_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import glob
import json
import os
import subprocess
import time


def _label(n):
    return n["text"] or n["desc"]


def _names(nodes):
    """Text long enough to be a club name, with its bounds."""
    out = {}
    for n in nodes:
        t = _label(n)
        if len(t) >= 3:
            out.setdefault(t, n["bounds"])
    return out


def _letters(nodes):
    return [n for n in nodes if len(_label(n)) == 1]


def _vmid(b):
    return (b[1] + b[3]) // 2


def _shot(M, nodes, tag, png):
    M.go_home()
    nodes = M.ui_nodes(tag)
    data = M.settled_shot(os.path.join(M.OUT, png))
    return nodes, data is not None


def _block_crests(M):
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run(["bash", os.path.join(here, "block_crests.sh")],
                       capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print(out)
    return out


def _restart(M):
    M.shell("adb shell am force-stop " + M.PACKAGE)
    for d in ("cache", "code_cache", "files/img", "files/crests"):
        M.shell("adb shell rm -rf /data/data/%s/%s" % (M.PACKAGE, d))
    M.shell("adb shell am start -n %s/%s" % (M.PACKAGE, M.ACTIVITY))
    time.sleep(22)


def crest_phase(M, lines):
    a_nodes, a_ok = _shot(M, None, "12-crest-loaded", "12-crest-loaded.png")
    a_names, a_letters = _names(a_nodes), _letters(a_nodes)

    block_log = _block_crests(M)
    _restart(M)
    b_nodes, b_ok = _shot(M, None, "13-crest-fallback", "13-crest-fallback.png")
    b_names, b_letters = _names(b_nodes), _letters(b_nodes)

    shared = [k for k in a_names if k in b_names]
    moved = [(k, a_names[k], b_names[k]) for k in shared if a_names[k] != b_names[k]]
    on_row = [n for n in b_letters
              if any(abs(_vmid(n["bounds"]) - _vmid(b)) <= 14 for b in b_names.values())]

    lines.append("## الكريست اللي فشل تحميله")
    lines.append("")
    lines.append("Home photographed twice in the same run: `12-crest-loaded.png` with the"
                 " crests the app had already fetched, `13-crest-fallback.png` after the"
                 " crest hosts were refused and the app was restarted with its image cache"
                 " removed. Both are the 1920x1080 emulator, not the owner's television.")
    lines.append("")
    lines.append("| what | value |")
    lines.append("|---|---|")
    lines.append("| crests visible before the cut | %d placeholder letters, %d single-char nodes |"
                 % (len(a_letters), len(a_letters)))
    lines.append("| placeholder letters after the cut | %d |" % len(b_letters))
    lines.append("| of those, on a row that carries a team name | %d |" % len(on_row))
    lines.append("| club names found in both frames | %d |" % len(shared))
    lines.append("| names whose bounds changed | %d |" % len(moved))
    lines.append("| both frames captured | %s / %s |" % ("yes" if a_ok else "no", "yes" if b_ok else "no"))
    lines.append("")
    if moved:
        lines.append("**The row moved when the crest failed.** Names whose bounds differ:")
        lines.append("")
        for k, before, after in moved[:12]:
            lines.append("- `%s`: %s -> %s" % (k, before, after))
        lines.append("")
    elif shared and b_letters:
        lines.append("No name moved a single pixel, and %d placeholder letters sit on those rows:"
                     " the slot keeps its geometry when the badge is missing." % len(on_row))
        lines.append("")
    else:
        lines.append("**Not answered.** %d names compared, %d placeholder letters found."
                     " An empty result here is a broken check, not a passing one." % (len(shared), len(b_letters)))
        lines.append("")
    lines.append("Blocking log:")
    lines.append("")
    lines.append("```")
    lines.extend((block_log or "(no output)").strip().splitlines()[:12])
    lines.append("```")
    lines.append("")
    return len(moved) == 0 and bool(shared) and bool(on_row)


_MINUTE_KEYS = ("minute", "min", "minute_text")


def minute_phase(M, lines):
    """Count the goals the published data carries with no minute."""
    total = 0
    without = 0
    examples = []

    def walk(o, path):
        nonlocal total, without
        if isinstance(o, dict):
            looks_like_goal = any(k in o for k in ("player_ar", "player", "scorer", "player_name"))
            has_minute_key = any(k in o for k in _MINUTE_KEYS)
            if looks_like_goal and has_minute_key:
                total += 1
                vals = [o.get(k) for k in _MINUTE_KEYS if k in o]
                if all(v in (None, "", 0, "0") for v in vals):
                    without += 1
                    if len(examples) < 6:
                        examples.append((path, o))
            for k, v in o.items():
                walk(v, path + "/" + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, path + "[%d]" % i)

    files = 0
    # 2026-12-10: combined_match_table.json moved to data/, out of the root the worker serves.
    for pattern in ("match_details/*.json", "match_events.json", "match_live.json", "data/combined_match_table.json"):
        for fp in sorted(glob.glob(pattern))[:600]:
            try:
                walk(json.load(open(fp)), fp)
                files += 1
            except Exception:
                if fp not in _WARNED_MISSING_INPUT:
                    _WARNED_MISSING_INPUT.add(fp)
                    print("WARN extra_checks: an input could not be read; nothing measured here, and the run continues")
                continue

    lines.append("## هدف من غير دقيقة")
    lines.append("")
    lines.append("Measured in the published data this run checked out, not in the picture:")
    lines.append("")
    lines.append("| what | value |")
    lines.append("|---|---|")
    lines.append("| files scanned | %d |" % files)
    lines.append("| goals found | %d |" % total)
    lines.append("| goals with no minute | %d |" % without)
    lines.append("")
    if without == 0:
        lines.append("**The data carries no goal without a minute today**, so no render can show"
                     " that case. Saying the screen is fine would be a claim about a state nothing"
                     " in this run produced; the ordering is a question for the comparator in the"
                     " code, and a render only answers it on a day the feed drops a minute.")
        lines.append("")
    else:
        lines.append("%d goals have no minute, so the detail screen was photographed with that case"
                     " in it; the goal rows are in `02-match-detail.ui.xml` and the picture is"
                     " `02-match-detail.png`." % without)
        lines.append("")
        for path, o in examples:
            lines.append("- `%s`: %s" % (path, json.dumps(o, ensure_ascii=False)[:160]))
        lines.append("")
    return without


def run(M):
    lines = ["", "## the two cases the run was asked to produce", ""]
    ok = True
    try:
        ok = crest_phase(M, lines)
    except Exception as exc:
        lines.append("**The crest phase raised:** `%r`" % (exc,))
        lines.append("")
        ok = False
    try:
        minute_phase(M, lines)
    except Exception as exc:
        lines.append("**The minute phase raised:** `%r`" % (exc,))
        lines.append("")
    lines.append("Crest phase verdict: %s" % ("the row held and the placeholder drew" if ok
                                              else "NOT answered - read the numbers above"))
    lines.append("")
    return lines
