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
                    nodes.append({"text": text, "desc": desc, "bounds": tuple(nums)})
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


def open_drawer():
    """Open the drawer and read it, retrying because the panel animates in."""
    nodes = []
    for attempt in range(3):
        tap(*MENU_XY)
        time.sleep(2.0 + attempt * 1.5)
        nodes = ui_nodes("drawer" if attempt == 0 else None)
        if any(n["text"] in DRAWER_LABELS or n["desc"] in DRAWER_LABELS for n in nodes):
            return nodes, True
    return nodes, False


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
              "found": False, "dims": None, "settled": None, "seconds": None,
              "fatal": 0, "detail": [], "resumed": "", "note": ""}
    if not go_home():
        record["note"] = "home screen was not reachable before this screen"
        return record
    adb("logcat", "-c")
    time.sleep(0.5)

    via = screen["via"]
    if via == "drawer":
        nodes, opened = open_drawer()
        if not opened:
            record["note"] = "the drawer did not open (tapped %s); the screen read: %s" % (
                MENU_XY, texts(nodes, 12))
            return record
        node = find(nodes, screen["label"])
        if node is None:
            record["note"] = "drawer row not found: %s; the drawer showed: %s" % (
                screen["label"], texts(nodes, 16))
            back()
            return record
        tap(*center(node["bounds"]))
        record["found"] = True
        time.sleep(9)
        for _ in range(screen.get("scroll", 0)):
            swipe_up()
            time.sleep(2.5)
        if screen.get("channel"):
            chan = first_channel(ui_nodes("iptv-before-player"))
            if chan is None:
                record["note"] = "no channel row found in the IPTV screen"
                return record
            record["note"] = "tapped channel: " + (chan["text"] or chan["desc"])
            tap(*center(chan["bounds"]))
    elif via == "text":
        nodes = ui_nodes()
        node = find(nodes, screen["label"])
        if node is None:
            record["note"] = "tile not found: %s; the home read: %s" % (screen["label"], texts(nodes, 20))
            return record
        tap(*center(node["bounds"]))
        record["found"] = True
    elif via == "card":
        nodes = ui_nodes()
        node = find(nodes, "ريال مدريد") or find(nodes, "أرسنال")
        if node is not None:
            tap(*center(node["bounds"]))
            record["found"] = True
        else:
            tap(*CARD_XY)
            record["note"] = "no team label in the card; tapped the card area"
    else:
        record["note"] = "unknown recipe"
        return record

    data, settled, seconds = settled_shot(os.path.join(OUT, slug + ".png"))
    record["settled"] = settled
    record["seconds"] = round(seconds, 1)
    if data is None:
        record["note"] = (record["note"] + "; no screenshot").strip("; ")
    else:
        w, h = png_size(data)
        record["dims"] = "%dx%d" % (w, h)
    log = adb("logcat", "-d")
    with open(os.path.join(OUT, slug + ".logcat.txt"), "w") as f:
        f.write(log)
    keep_signals(slug, log)
    lines, detail = fatal_lines(log)
    record["fatal"] = len(lines)
    record["detail"] = detail
    record["resumed"] = resumed()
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
    w, h = png_size(data) if data else (0, 0)
    return {"slug": "01-home", "title": "الهوم", "how": "opened by the launcher itself",
            "ok": data is not None and not lines, "found": True,
            "dims": "%dx%d" % (w, h) if data else None, "settled": settled,
            "seconds": round(seconds, 1), "fatal": len(lines), "detail": detail,
            "resumed": resumed(), "note": ""}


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
    lines.append("APK: `%s` (lib/ dropped, re-signed with a throwaway key: same dex, resources and assets)."
                 % os.environ.get("source_apk", "unknown"))
    lines.append("")
    lines.append("The lines that decide whether a screen is healthy are in `signals.txt`"
                 " (`ArdaDesign`, `FATAL`, `AndroidRuntime`, `E/`), one block per screen."
                 " The full logcat of each screen sits next to its picture.")
    lines.append("Package: `%s`  activity: `%s`" % (PACKAGE, ACTIVITY))
    lines.append("Run: %s" % os.environ.get("GITHUB_RUN_ID", "local"))
    lines.append("")
    lines.append("| # | screen | how it was opened | canvas | fatal | settled | waited | file |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in records:
        lines.append("| %s | %s | %s | %s | %s | %s | %ss | %s |" % (
            r["slug"].split("-")[0], r["title"], r["how"], r["dims"] or "-",
            r["fatal"], "yes" if r["settled"] else "no (still moving)",
            r["seconds"] if r["seconds"] is not None else "-",
            (r["slug"] + ".png") if r["dims"] else "-"))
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
