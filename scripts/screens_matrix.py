#!/usr/bin/env python3
"""Photograph every screen of the launcher on the emulator, one run.

A screen is opened the way a person opens it: the drawer button in the top bar,
a tile on the home row, a match card. Each screen gets time to stop changing
before the shutter, and the logcat written between the tap and the shot is kept
per screen, so a crash belongs to the screen that caused it instead of being
buried in one long log.

These are pictures of the app on an emulator. They are not pictures of the
owner's television, and every row of the report says so.
"""

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

OUT = os.environ.get("SCREENS_OUT") or os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "out")
PACKAGE = os.environ.get("PACKAGE", "com.uobidah.madridlauncher")
ACTIVITY = os.environ.get("MAIN_ACTIVITY", PACKAGE + ".MainActivity")
MENU_XY = (1788, 52)          # the drawer button in the top bar
CARD_XY = (500, 340)          # the first match card, when no label can be found
SETTLE_MIN_S = 7.0            # never shoot a screen younger than this
SETTLE_MAX_S = 15.0

HOME_MARKERS = ("عاجل", "كل التطبيقات")
# The match detail screen carries the team names too, so a team name cannot mean
# home: the first version of this sat on the detail screen for every later shot.
NOT_HOME = ("رجوع", "تفاصيل المباراة")
DRAWER_LABELS = {"المفضلة", "IPTV", "المصحف", "حصن المسلم", "كل المباريات",
                 "الابتهالات", "تلاوات المشايخ", "إذاعة القرآن", "تحديث البرنامج"}

# Labels that are part of the chrome, never a row worth tapping.
SKIP = {
    "عاجل", "بحث", "إعدادات", "الإعدادات", "المفضلة", "IPTV", "كل المباريات",
    "تحديث البرنامج", "رجوع", "التالي", "السابق", "إغلاق", "حصن المسلم",
    "المصحف", "الابتهالات", "تلاوات المشايخ", "إذاعة القرآن",
}


def adb(*args, binary=False, timeout=120):
    r = subprocess.run(["adb"] + list(args), capture_output=True, timeout=timeout)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def shell(cmd, timeout=120):
    r = subprocess.run(cmd, shell=True, capture_output=True, timeout=timeout)
    return (r.stdout + r.stderr).decode("utf-8", "replace")


def shot(path):
    data = adb("exec-out", "screencap", "-p", binary=True)
    if not data.startswith(b"\x89PNG"):
        return None
    with open(path, "wb") as f:
        f.write(data)
    return data


def png_size(data):
    return struct.unpack(">II", data[16:24])

GRID_W, GRID_H = 32, 18
# A screen that came up is a screen that changed. Anything under this much of the
# frame means the tap landed on nothing and the previous screen was photographed.
MIN_DISTINCT_HOME = 3.0
HOME_SIG = [None]
TAKEN = []


def raw_sig():
    """A coarse luminance grid of the current frame, from a raw screencap.

    Comparing two of these answers the only question the report needs: did the
    glass actually change? A tap that lands on nothing leaves the previous
    screen in place, and a PNG of it is a perfectly good-looking screenshot of
    the wrong screen. That is exactly what the first full run shipped.
    """
    data = adb("exec-out", "screencap", binary=True)
    if len(data) < 16:
        return None
    w, h = struct.unpack("<II", data[0:8])
    if w <= 0 or h <= 0:
        return None
    head = len(data) - w * h * 4
    if head < 12 or head > 32:
        return None
    grid = []
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            x = min(w - 1, int((gx + 0.5) * w / GRID_W))
            y = min(h - 1, int((gy + 0.5) * h / GRID_H))
            o = head + (y * w + x) * 4
            grid.append((data[o] + 2 * data[o + 1] + data[o + 2]) // 4)
    return grid


def sig_diff(a, b):
    if not a or not b or len(a) != len(b):
        return 100.0
    bad = sum(1 for x, y in zip(a, b) if abs(x - y) > 8)
    return 100.0 * bad / len(a)


def distinct(sig):
    """How far this frame is from home, and from the closest screen already shot."""
    d_home = sig_diff(sig, HOME_SIG[0]) if HOME_SIG[0] else 100.0
    d_prev = min([sig_diff(sig, t) for t in TAKEN] or [100.0])
    return d_home, d_prev


def focused_label(nodes):
    for n in nodes:
        if n.get("focused"):
            return n["text"] or n["desc"]
    return ""


def dpad_walk(label, plan=(("20", 10), ("19", 6), ("22", 6))):
    """Walk the remote's arrows until the wanted row holds focus, then press OK."""
    for key, presses in plan:
        for _ in range(presses):
            adb("shell", "input", "keyevent", key)
            time.sleep(0.4)
            if focused_label(ui_nodes()) == label:
                adb("shell", "input", "keyevent", "23")
                return True
    return False


def tap(x, y):
    adb("shell", "input", "tap", str(int(x)), str(int(y)))


def back():
    adb("shell", "input", "keyevent", "4")


def swipe_up():
    adb("shell", "input", "swipe", "960", "900", "960", "280", "320")


def ui_nodes(tag=None, tries=3):
    """Read the view hierarchy.

    uiautomator refuses to dump while a window is animating and hands back an
    empty tree, which is how the first version of this lost the drawer. Retry
    until there is something to read.
    """
    nodes = []
    for attempt in range(tries):
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        xml = adb("shell", "cat", "/sdcard/ui.xml")
        if tag:
            with open(os.path.join(OUT, tag + ".ui.xml"), "w") as f:
                f.write(xml)
        nodes = []
        try:
            root = ET.fromstring(xml)
        except Exception:
            nodes = []
        else:
            for n in root.iter("node"):
                text = (n.get("text") or "").strip()
                desc = (n.get("content-desc") or "").strip()
                nums = [int(v) for v in re.findall(r"-?\d+", n.get("bounds") or "")]
                if (text or desc) and len(nums) == 4:
                    nodes.append({"text": text, "desc": desc, "bounds": tuple(nums),
                                  "focused": n.get("focused") == "true"})
        if nodes:
            return nodes
        time.sleep(1.5 + attempt)
    return nodes


def center(b):
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


def find(nodes, label):
    for n in nodes:
        if n["text"] == label or n["desc"] == label:
            return n
    for n in nodes:
        if label in n["text"] or label in n["desc"]:
            return n
    return None


def texts(nodes, limit=40):
    return [n["text"] or n["desc"] for n in nodes][:limit]


def at_home(nodes):
    seen = [n["text"] for n in nodes]
    joined = " ".join(seen)
    if any(m in joined for m in NOT_HOME):
        return False
    return any(m in joined for m in HOME_MARKERS)


def go_home():
    for _ in range(3):
        if at_home(ui_nodes()):
            return True
        back()
        time.sleep(1.5)
    shell("adb shell am force-stop " + PACKAGE)
    shell("adb shell am start -n %s/%s" % (PACKAGE, ACTIVITY))
    time.sleep(18)
    return at_home(ui_nodes())


def settled_shot(path):
    """Wait until the screen stops changing, then keep that frame.

    Animated chrome (the ticker marquee) never settles, so the wait is capped
    and the last frame is kept; the report says which screens never settled.
    """
    started = time.time()
    prev = None
    data = None
    while time.time() - started < SETTLE_MAX_S:
        data = shot(path)
        time.sleep(1.2)
        if data is None:
            continue
        digest = hashlib.sha256(data).hexdigest()
        if prev == digest and time.time() - started >= SETTLE_MIN_S:
            return data, True, time.time() - started
        prev = digest
    data = shot(path) or data
    return data, False, time.time() - started


def resumed():
    out = shell("adb shell dumpsys activity activities | grep -m1 -E 'mResumedActivity|ResumedActivity'")
    m = re.search(r"([\w.]+)/([\w.$]+)", out)
    return "%s/%s" % (m.group(1), m.group(2)) if m else out.strip()[:120]


def fatal_lines(log):
    lines = [l for l in log.splitlines() if "FATAL EXCEPTION" in l]
    detail = []
    if lines:
        keep = False
        for line in log.splitlines():
            if "FATAL EXCEPTION" in line:
                keep = True
            if keep:
                detail.append(line)
            if len(detail) >= 14:
                break
    return lines, detail


# The lines that decide whether a screen is healthy. A full logcat is 700 KB and
# nobody reads it; these twenty lines are the ones that can be checked.
SIGNAL_RE = re.compile(r"ArdaDesign|FATAL|AndroidRuntime|E/")
SIGNALS = {}


def keep_signals(slug, log):
    lines = [l for l in log.splitlines() if SIGNAL_RE.search(l)]
    SIGNALS[slug] = lines
    with open(os.path.join(OUT, slug + ".signals.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return lines


def drawer_open():
    nodes = ui_nodes()
    return any(n["text"] in DRAWER_LABELS or n["desc"] in DRAWER_LABELS for n in nodes), nodes


def open_drawer():
    """Open the drawer and read it.

    Tapping the menu button when the panel is already open closes it, so the
    state is read first instead of assumed.
    """
    for attempt in range(3):
        opened, nodes = drawer_open()
        if opened:
            return nodes, True
        tap(*MENU_XY)
        time.sleep(2.0 + attempt * 1.5)
    opened, nodes = drawer_open()
    return nodes, opened


def first_channel(nodes):
    for n in nodes:
        text = n["text"] or n["desc"]
        if not text or text in SKIP or len(text) < 2:
            continue
        if n["bounds"][1] < 180:
            continue
        return n
    return None


def run_screen(screen):
    slug = screen["slug"]
    title = screen["title"]
    record = {"slug": slug, "title": title, "how": describe(screen), "ok": False,
              "found": False, "verified": False, "via_used": "", "dims": None,
              "settled": None, "seconds": None, "fatal": 0, "detail": [],
              "resumed": "", "note": "", "distinct_home": None, "distinct_prev": None}
    if not go_home():
        record["note"] = "home screen was not reachable before this screen"
        return record
    adb("logcat", "-c")
    time.sleep(0.5)

    label = screen.get("label", "")
    tried = []

    def landed(method):
        time.sleep(6)
        sig = raw_sig()
        d_home, d_prev = distinct(sig)
        if d_home >= MIN_DISTINCT_HOME:
            record["verified"] = True
            record["via_used"] = method
            record["distinct_home"] = round(d_home, 1)
            record["distinct_prev"] = round(d_prev, 1)
            return True
        tried.append("%s left the frame %.1f%% different from home (needs %.0f%%)"
                     % (method, d_home, MIN_DISTINCT_HOME))
        return False

    def by_tap():
        if screen["via"] == "card":
            nodes = ui_nodes()
            node = find(nodes, "ريال مدريد") or find(nodes, "أرسنال")
            if node is None:
                tap(*CARD_XY)
                tried.append("no team label on the card; tapped the card area")
            else:
                tap(*center(node["bounds"]))
            return landed("a tap on the match card")
        nodes = ui_nodes()
        node = find(nodes, label)
        if node is None:
            tried.append("no node labelled %s on this screen: %s" % (label, texts(nodes, 10)))
            return False
        tap(*center(node["bounds"]))
        return landed("a tap on %s" % label)

    def by_drawer():
        nodes, opened = open_drawer()
        if not opened:
            tried.append("the drawer did not open (tapped %s): %s" % (MENU_XY, texts(nodes, 8)))
            return False
        node = find(nodes, label)
        if node is None:
            tried.append("drawer row missing: %s; drawer showed %s" % (label, texts(nodes, 12)))
            return False
        tap(*center(node["bounds"]))
        return landed("a tap on the drawer row %s" % label)

    def by_keys():
        if screen["via"] == "drawer":
            opened = open_drawer()[1]
            if not opened:
                tried.append("the drawer would not open for the key walk")
                return False
        if not dpad_walk(label):
            tried.append("arrow keys never put focus on %s (focus sat on %r)"
                         % (label, focused_label(ui_nodes())))
            return False
        return landed("arrow keys to %s then OK" % label)

    if screen["via"] == "drawer":
        plan = [by_drawer, by_keys]
    else:
        plan = [by_tap, by_keys]
    for step in plan:
        if step():
            break

    if not record["verified"]:
        # Keep the picture, but never file it under a screen it does not show.
        data, settled, seconds = settled_shot(os.path.join(OUT, slug + "-NOT-THIS-SCREEN.png"))
        record["note"] = "did not reach %s: %s" % (title, " | ".join(tried))
        record["settled"] = settled
        record["seconds"] = round(seconds, 1)
        if data is not None:
            w, h = png_size(data)
            record["dims"] = "%dx%d" % (w, h)
        log = adb("logcat", "-d")
        keep_signals(slug, log)
        record["fatal"] = len(fatal_lines(log)[0])
        record["resumed"] = resumed()
        back()
        time.sleep(1.5)
        return record

    for _ in range(screen.get("scroll", 0)):
        swipe_up()
        time.sleep(2.5)
    if screen.get("channel"):
        chan = first_channel(ui_nodes("iptv-before-player"))
        if chan is None:
            record["note"] = "reached the IPTV screen but found no channel row"
            record["ok"] = False
            record["found"] = True
            return record
        record["note"] = "tapped channel: " + (chan["text"] or chan["desc"])
        tap(*center(chan["bounds"]))
        time.sleep(5)

    data, settled, seconds = settled_shot(os.path.join(OUT, slug + ".png"))
    record["settled"] = settled
    record["seconds"] = round(seconds, 1)
    if data is None:
        record["note"] = (record["note"] + "; no screenshot").strip("; ")
    else:
        w, h = png_size(data)
        record["dims"] = "%dx%d" % (w, h)
        TAKEN.append(raw_sig())
    log = adb("logcat", "-d")
    with open(os.path.join(OUT, slug + ".logcat.txt"), "w") as f:
        f.write(log)
    keep_signals(slug, log)
    lines, detail = fatal_lines(log)
    record["fatal"] = len(lines)
    record["detail"] = detail
    record["resumed"] = resumed()
    record["found"] = True
    record["ok"] = data is not None and record["fatal"] == 0
    back()
    time.sleep(1.5)
    return record


def describe(screen):
    if screen["via"] == "card":
        return "a tap on the first match card"
    if screen["via"] == "text":
        return "the home tile " + screen["label"]
    how = "the drawer row " + screen["label"]
    if screen.get("scroll"):
        how += ", then %d scroll(s) down" % screen["scroll"]
    if screen.get("channel"):
        how += ", then the first channel in the list"
    return how


SCREENS = [
    {"slug": "02-match-detail", "title": "تفاصيل الماتش", "via": "card"},
    {"slug": "03-all-matches", "title": "كل المباريات", "via": "drawer", "label": "كل المباريات"},
    {"slug": "04-standings", "title": "ترتيب البطولات (تحت الماتشات)", "via": "drawer", "label": "كل المباريات", "scroll": 1},
    {"slug": "05-scorers", "title": "الهدافون والأسيستات", "via": "drawer", "label": "كل المباريات", "scroll": 2},
    {"slug": "06-favourites", "title": "المفضلة", "via": "drawer", "label": "المفضلة"},
    {"slug": "07-iptv", "title": "القنوات / IPTV", "via": "drawer", "label": "IPTV"},
    {"slug": "08-player", "title": "المشغّل", "via": "drawer", "label": "IPTV", "channel": True},
    {"slug": "09-mushaf", "title": "المصحف", "via": "drawer", "label": "المصحف"},
    {"slug": "10-hisn", "title": "حصن المسلم", "via": "drawer", "label": "حصن المسلم"},
    {"slug": "11-settings", "title": "الإعدادات", "via": "text", "label": "الإعدادات"},
]


def home_shot():
    """The home screen is already open at the start; shoot it without tapping."""
    adb("logcat", "-c")
    data, settled, seconds = settled_shot(os.path.join(OUT, "01-home.png"))
    log = adb("logcat", "-d")
    with open(os.path.join(OUT, "01-home.logcat.txt"), "w") as f:
        f.write(log)
    keep_signals("01-home", log)
    lines, detail = fatal_lines(log)
    HOME_SIG[0] = raw_sig()
    w, h = png_size(data) if data else (0, 0)
    return {"slug": "01-home", "title": "الهوم", "how": "opened by the launcher itself",
            "ok": data is not None and not lines, "found": True,
            "dims": "%dx%d" % (w, h) if data else None, "settled": settled,
            "seconds": round(seconds, 1), "fatal": len(lines), "detail": detail,
            "resumed": resumed(), "note": ""}


def apk_provenance_lines(prov):
    """What the report says about the APK's provenance. Three states, not two.

    `unchecked-tip` means the record was verified and the tip comparison did not
    run. Calling that "not on record" would be a false alarm on every run, and an
    alarm that is always on is the noise that hides the real one. It is still not
    silence: the line says which comparison was skipped and why.
    """
    if prov.get("provenance") == "unchecked-tip":
        return ["**This APK's record is verified; the tip comparison did not run (%s).**"
                % (prov.get("note") or "no reason recorded"), ""]
    if prov.get("provenance") != "ok":
        return ["**WARNING: this APK's source commit is not on record in the repository"
                " (%s). Treat the pictures as a look at this binary, not as proof of any commit.**"
                % (prov.get("note") or "no provenance"), ""]
    return []


def main():
    os.makedirs(OUT, exist_ok=True)
    print("package: %s  activity: %s" % (PACKAGE, ACTIVITY))
    print("apk: %s" % os.environ.get("SHOT_APK", "unknown"))
    time.sleep(2)
    records = [home_shot()]
    for screen in SCREENS:
        print("=== %s (%s)" % (screen["slug"], describe(screen)))
        try:
            records.append(run_screen(screen))
        except Exception as exc:  # a broken step must not lose the screens already taken
            records.append({"slug": screen["slug"], "title": screen["title"],
                            "how": describe(screen), "ok": False, "found": False,
                            "dims": None, "settled": None, "seconds": None,
                            "fatal": 0, "detail": [], "resumed": "",
                            "note": "step raised: %r" % (exc,)})
        last = records[-1]
        print("    ok=%s dims=%s fatal=%s note=%s" % (last["ok"], last["dims"], last["fatal"], last["note"]))

    # Two cases the report has to show with the screen rather than describe:
    # a crest that fails to load, and a goal the feed carries with no minute.
    # They run last because cutting the crest hosts and restarting the app ends
    # the run's ability to open screens the normal way.
    extra_lines = []
    if os.environ.get("EXTRA_CHECKS", "1") == "1":
        try:
            import extra_checks
            extra_lines = extra_checks.run(sys.modules[__name__])
        except Exception as exc:  # a broken extra check must not lose the matrix
            extra_lines = ["", "## extra checks", "", "the extra checks raised: `%r`" % (exc,), ""]

    crashed = [r for r in records if r["fatal"]]
    missing = [r for r in records if not r["ok"] and not r["fatal"]]
    with open(os.path.join(OUT, "matrix.json"), "w") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    lines = []
    lines.append("# screens")
    lines.append("")
    lines.append("Every picture here comes from a 1920x1080 x86_64 emulator.")
    lines.append("**Not the owner's television.** Same design canvas (1 design unit = 1 px), different device.")
    lines.append("")
    # What was photographed, and whether its source commit is on record. A
    # picture of a binary nobody can trace to a commit is not evidence of the
    # code that is supposed to be running.
    apk = os.environ.get("source_apk", "unknown")
    prov = {}
    apk_txt = os.path.join(OUT, "APK.txt")
    if os.path.exists(apk_txt):
        for line in open(apk_txt):
            if ":" in line:
                k, v = line.split(":", 1)
                prov[k.strip()] = v.strip()
    lines.extend(apk_provenance_lines(prov))
    lines.append("APK: `%s`" % apk)
    lines.append("versionCode: %s  sha256: `%s`  source commit: %s" % (
        prov.get("versionCode", "?"), prov.get("sha256", os.environ.get("source_sha256", "?")),
        prov.get("sourceCommit", "not recorded")))
    lines.append("")
    lines.append("(lib/ dropped, re-signed with a throwaway key: same dex, resources and assets).")
    lines.append("")
    lines.append("The lines that decide whether a screen is healthy are in `signals.txt`"
                 " (`ArdaDesign`, `FATAL`, `AndroidRuntime`, `E/`), one block per screen."
                 " The full logcat of each screen sits next to its picture.")
    lines.append("Package: `%s`  activity: `%s`" % (PACKAGE, ACTIVITY))
    lines.append("Run: %s" % os.environ.get("GITHUB_RUN_ID", "local"))
    lines.append("")
    # How a screen opened is a finding, not a detail. A screen that only opens
    # from the remote is a screen with no touch handler, and the report has to
    # say so instead of filing it as a success.
    def opened_by(r):
        via = r.get("via_used") or ""
        if "arrow keys" in via:
            return "remote"
        if "tap" in via:
            return "touch"
        if r["slug"] == "01-home":
            return "itself"
        return "-"

    by_touch = [r for r in records if opened_by(r) == "touch"]
    by_remote = [r for r in records if opened_by(r) == "remote"]
    lines.append("| # | screen | how it was opened | opened by | away from home | canvas | fatal | settled | waited | file |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in records:
        dist = r.get("distinct_home")
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %ss | %s |" % (
            r["slug"].split("-")[0], r["title"], r["how"], opened_by(r),
            ("%.1f%%" % dist) if dist is not None else "-",
            r["dims"] or "-",
            r["fatal"], "yes" if r["settled"] else "no (still moving)",
            r["seconds"] if r["seconds"] is not None else "-",
            (r["slug"] + ".png") if r.get("verified")
            else ((r["slug"] + "-NOT-THIS-SCREEN.png") if r["dims"] else "-")))
    lines.append("")
    lines.append("Opened by touch: %d. Needed the remote: %d%s."
                 % (len(by_touch), len(by_remote),
                    (": " + ", ".join(r["title"] for r in by_remote)) if by_remote else ""))
    lines.append("A screen that only opens from the remote has no touch handler;"
                 " on a touch screen that is a defect of its own, not a success.")
    lines.append("")
    if crashed:
        lines.append("## Crashes")
        lines.append("")
        for r in crashed:
            lines.append("### %s - %s" % (r["title"], r["slug"]))
            lines.append("")
            lines.append("Foreground activity when it died: `%s`" % r["resumed"])
            lines.append("")
            lines.append("```")
            lines.extend(r["detail"])
            lines.append("```")
            lines.append("")
    if missing:
        lines.append("## Screens that were not captured")
        lines.append("")
        for r in missing:
            lines.append("- **%s** (%s): %s" % (r["title"], r["slug"], r["note"] or "no screenshot"))
        lines.append("")
    lines.extend(extra_lines)
    with open(os.path.join(OUT, "MATRIX.md"), "w") as f:
        f.write("\n".join(lines) + "\n")

    with open(os.path.join(OUT, "signals.txt"), "w") as f:
        f.write("# the lines that decide whether a screen is healthy, per screen\n")
        f.write("# emulator 1920x1080, not the owner's television\n\n")
        for r in records:
            f.write("=== %s (%s) fatal=%s dims=%s\n" % (r["slug"], r["title"], r["fatal"], r["dims"]))
            kept = SIGNALS.get(r["slug"]) or ["(no ArdaDesign / FATAL / AndroidRuntime / E/ line on this screen)"]
            for line in kept[:200]:
                f.write(line + "\n")
            if len(kept) > 200:
                f.write("... %d more lines in %s.signals.txt\n" % (len(kept) - 200, r["slug"]))
            f.write("\n")

    print("\n".join(lines))
    return 1 if crashed else 0


if __name__ == "__main__":
    sys.exit(main())
