#!/bin/sh
# Which activity is in front, and a frame only if it is the player.
#
# Owner 2026-12-19 (parent 18:29 EET): the emulator action hands its script to /usr/bin/sh ONE LINE AT A TIME, so a
# variable set on one line is gone on the next. Run 50511269469 proved it: the dump it printed held
# `mResumedActivity: ActivityRecord{... com.uobidah.madridlauncher/.iptv.LocalMediaActivity ...}` and the run still
# failed with focus_not_reported, because the grep and the test on its result ran in two different shells. The same
# thing emptied `am-start.txt` in the run before. So the whole probe lives here, in one file, run as one command.
#
# Four sources, in the order that is reliable on API 30; the first that names an activity decides. When none does, the
# first ten lines of each dump are printed, so the next reader sees the format this image prints.
set -eu
mkdir -p out
adb shell dumpsys activity activities > out/activities.txt 2>/dev/null || true
adb shell dumpsys activity top > out/activity-top.txt 2>/dev/null || true
adb shell dumpsys window displays > out/window-displays.txt 2>/dev/null || true
adb shell dumpsys window > out/window.txt 2>/dev/null || true
f1=$(grep -iE 'mResumedActivity|ResumedActivity' out/activities.txt | head -1 || true)
f2=$(grep -m1 'ACTIVITY' out/activity-top.txt || true)
f3=$(grep -iE 'focus|mCurrent' out/window-displays.txt | head -1 || true)
f4=$(grep -iE 'mCurrentFocus|mFocusedApp' out/window.txt | head -1 || true)
focus=""
focus_src=""
if [ -z "$focus" ] && [ -n "$f1" ]; then focus="$f1"; focus_src=activities; fi
if [ -z "$focus" ] && [ -n "$f2" ]; then focus="$f2"; focus_src=activity-top; fi
if [ -z "$focus" ] && [ -n "$f3" ]; then focus="$f3"; focus_src=window-displays; fi
if [ -z "$focus" ] && [ -n "$f4" ]; then focus="$f4"; focus_src=window; fi
echo "focus_source=$focus_src $focus" | tee out/focus.txt
if [ -z "$focus" ]; then
  echo "--- out/activities.txt (first 10 lines) ---"; head -10 out/activities.txt 2>/dev/null || true
  echo "--- out/activity-top.txt ---"; head -10 out/activity-top.txt 2>/dev/null || true
  echo "--- out/window-displays.txt ---"; head -10 out/window-displays.txt 2>/dev/null || true
  echo "--- out/window.txt ---"; head -10 out/window.txt 2>/dev/null || true
  echo "PLAYER-FRAME lit=n/a reason=focus_not_reported detail=no source named an activity; the four dumps are above"
  adb exec-out screencap -p > out/player-frame.png 2>/dev/null || true
  exit 1
fi
# Owner 2026-12-19 (parent 18:37 EET): the dump abbreviates the package - it prints
# `com.uobidah.madridlauncher/.iptv.LocalMediaActivity` for the full class name, so matching the full string alone
# reported the player as not in front while it was. Either form counts.
short=${PLAYER_ACTIVITY_NAME#"$PLAYER_PACKAGE"}
if echo "$focus" | grep -qF "$PLAYER_ACTIVITY_NAME" || echo "$focus" | grep -qF "/$short"; then
  :
else
  echo "PLAYER-FRAME lit=n/a reason=player_not_foreground detail=$(echo "$focus" | tr '\n' ' ' | cut -c1-200)"
  adb exec-out screencap -p > out/player-frame.png 2>/dev/null || true
  exit 1
fi
adb exec-out screencap -p > out/player-frame.png
if [ ! -s out/player-frame.png ]; then echo "PLAYER-FRAME lit=n/a reason=no_frame"; exit 1; fi
adb shell dumpsys media.player > out/media-player.txt 2>/dev/null || true
adb logcat -d > out/player.logcat.txt || true
python3 scripts/player_frame_lit.py out/player-frame.png | tee out/lit.txt
