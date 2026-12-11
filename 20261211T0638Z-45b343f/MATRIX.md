# screens

Every picture here comes from a 1920x1080 x86_64 emulator.
**Not the owner's television.** Same design canvas (1 design unit = 1 px), different device.

**WARNING: this APK's source commit is not on record in the repository (the tip was not compared: could not read https://github.com/Abu3obida10/Real-TV.git: remote: Repository not found.). Treat the pictures as a look at this binary, not as proof of any commit.**

APK: `arda-v0.1.140-240-45d3854.apk`
versionCode: 240  sha256: `45d385489bf73d7009da35676cd2d4820bfc109eb2bca97c7be9b597aaf84b99`  source commit: bb1e69b

(lib/ dropped, re-signed with a throwaway key: same dex, resources and assets).

The lines that decide whether a screen is healthy are in `signals.txt` (`ArdaDesign`, `FATAL`, `AndroidRuntime`, `E/`), one block per screen. The full logcat of each screen sits next to its picture.
Package: `com.uobidah.madridlauncher`  activity: `com.uobidah.madridlauncher.MainActivity`
Run: 48726099857

| # | screen | how it was opened | opened by | away from home | canvas | fatal | settled | waited | file |
|---|---|---|---|---|---|---|---|---|---|
| 01 | الهوم | opened by the launcher itself | itself | - | 1920x1080 | 0 | no (still moving) | 18.6s | 01-home-NOT-THIS-SCREEN.png |
| 02 | تفاصيل الماتش | a tap on the first match card | touch | 61.3% | 1920x1080 | 0 | yes | 7.7s | 02-match-detail.png |
| 03 | كل المباريات | the drawer row كل المباريات | - | - | 1920x1080 | 0 | no (still moving) | 16.5s | 03-all-matches-NOT-THIS-SCREEN.png |
| 04 | ترتيب البطولات (تحت الماتشات) | the drawer row كل المباريات, then 1 scroll(s) down | - | - | 1920x1080 | 0 | no (still moving) | 17.4s | 04-standings-NOT-THIS-SCREEN.png |
| 05 | الهدافون والأسيستات | the drawer row كل المباريات, then 2 scroll(s) down | - | - | 1920x1080 | 0 | no (still moving) | 17.3s | 05-scorers-NOT-THIS-SCREEN.png |
| 06 | المفضلة | the drawer row المفضلة | - | - | 1920x1080 | 0 | no (still moving) | 17.1s | 06-favourites-NOT-THIS-SCREEN.png |
| 07 | القنوات / IPTV | the drawer row IPTV | - | - | 1920x1080 | 0 | no (still moving) | 16.5s | 07-iptv-NOT-THIS-SCREEN.png |
| 08 | المشغّل | the drawer row IPTV, then the first channel in the list | - | - | 1920x1080 | 0 | no (still moving) | 16.6s | 08-player-NOT-THIS-SCREEN.png |
| 09 | المصحف | the drawer row المصحف | touch | 93.6% | 1920x1080 | 0 | yes | 8.4s | 09-mushaf.png |
| 10 | حصن المسلم | the drawer row حصن المسلم | touch | 93.6% | 1920x1080 | 0 | yes | 8.3s | 10-hisn.png |
| 11 | الإعدادات | the home tile الإعدادات | - | - | 1920x1080 | 0 | no (still moving) | 16.4s | 11-settings-NOT-THIS-SCREEN.png |

Opened by touch: 3. Needed the remote: 0.
A screen that only opens from the remote has no touch handler; on a touch screen that is a defect of its own, not a success.

## Screens that were not captured

- **كل المباريات** (03-all-matches): did not reach كل المباريات: drawer row missing: كل المباريات; drawer showed ['\uf174', '\ue5d2', '08:13:01', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:36', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on كل المباريات (focus sat on '')
- **ترتيب البطولات (تحت الماتشات)** (04-standings): did not reach ترتيب البطولات (تحت الماتشات): drawer row missing: كل المباريات; drawer showed ['\uf174', '\ue5d2', '08:16:32', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:33', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on كل المباريات (focus sat on '')
- **الهدافون والأسيستات** (05-scorers): did not reach الهدافون والأسيستات: drawer row missing: كل المباريات; drawer showed ['\uf174', '\ue5d2', '08:20:01', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:29', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on كل المباريات (focus sat on '')
- **المفضلة** (06-favourites): did not reach المفضلة: drawer row missing: المفضلة; drawer showed ['\uf174', '\ue5d2', '08:23:18', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:26', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on المفضلة (focus sat on '')
- **القنوات / IPTV** (07-iptv): did not reach القنوات / IPTV: drawer row missing: IPTV; drawer showed ['\uf174', '\ue5d2', '08:26:32', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:23', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on IPTV (focus sat on '')
- **المشغّل** (08-player): did not reach المشغّل: drawer row missing: IPTV; drawer showed ['\uf174', '\ue5d2', '08:29:52', 'الجمعة 11 ديسمبر · 2 رجب 1448 هـ', 'الظهر', '11:50', 'متبقي 03:20', '\ue8c2', 'HDMI1', '\ue8c2', 'HDMI2', '\ue80b'] | arrow keys never put focus on IPTV (focus sat on '')
- **الإعدادات** (11-settings): did not reach الإعدادات: a tap on الإعدادات left the frame 2.4% different from home (needs 3%) | arrow keys never put focus on الإعدادات (focus sat on '')


## the two cases the run was asked to produce

## الكريست اللي فشل تحميله

Home photographed twice in the same run: `12-crest-loaded.png` with the crests the app had already fetched, `13-crest-fallback.png` after the crest hosts were refused and the app was restarted with its image cache removed. Both are the 1920x1080 emulator, not the owner's television.

| what | value |
|---|---|
| crests visible before the cut | 24 placeholder letters, 24 single-char nodes |
| placeholder letters after the cut | 24 |
| of those, on a row that carries a team name | 6 |
| club names found in both frames | 63 |
| names whose bounds changed | 3 |
| both frames captured | yes / yes |

**The row moved when the crest failed.** Names whose bounds differ:

- `الظهر`: (694, 42, 736, 63) -> (693, 42, 735, 63)
- `11:50`: (641, 38, 686, 66) -> (640, 38, 685, 66)
- `1 - 0`: (1322, 1032, 1371, 1063) -> (1595, 1032, 1644, 1063)

Blocking log:

```
imgs.ysscores.com -> 104.20.22.215 172.66.168.145 
football-logos.cc -> 104.21.77.169 172.67.210.129 
www.football-logos.cc -> 104.21.77.169 172.67.210.129 
--- device rules ---
-P OUTPUT ACCEPT
-A OUTPUT -j oem_out
-A OUTPUT -j fw_OUTPUT
-A OUTPUT -j st_OUTPUT
-A OUTPUT -j bw_OUTPUT
-A OUTPUT -d 104.21.80.203/32 -j REJECT --reject-with icmp-port-unreachable
-A OUTPUT -d 172.67.153.200/32 -j REJECT --reject-with icmp-port-unreachable
-A OUTPUT -d 104.20.22.215/32 -j REJECT --reject-with icmp-port-unreachable
```

## هدف من غير دقيقة

Measured in the published data this run checked out, not in the picture:

| what | value |
|---|---|
| files scanned | 603 |
| goals found | 6732 |
| goals with no minute | 0 |

**The data carries no goal without a minute today**, so no render can show that case. Saying the screen is fine would be a claim about a state nothing in this run produced; the ordering is a question for the comparator in the code, and a render only answers it on a day the feed drops a minute.

Crest phase verdict: NOT answered - read the numbers above


## Every published APK, and whether its source is in the repository

# Published APKs and where their source lives

Each row is a file on the `apk` branch, measured from the bytes themselves
(`stat`, `sha256sum`), next to the commit its file name claims. The right-hand
column is the answer from
`GET /repos/Abu3obida10/Real-TV/commits/<sha>`: `422` means that commit does not
exist in the repository, so the binary cannot be rebuilt from anything anyone
can see. A rebase rewrites hashes, so a build made on a box before it pushed
lands here as a commit nobody can check out.

| APK | bytes | sha256 | versionCode | commit in the name | that commit in the repo |
|---|---|---|---|---|---|
| arda-v0.1.72-172-cab92c5.apk | 3,298,604 | `956f1d95770c9db7db646abdc15eb6909c212016b3a0e31c47c2aa15abbc7681` | 172 | `cab92c5` | no (422) |
| arda-v0.1.73-173-5f410d85.apk | 3,376,476 | `5f410d856157fbd7c774df0b15757cfec9ed3778ccd4bfbb3dfb00e8bc41e2e7` | 173 | `5f410d85` | no (422) |
| arda-v0.1.75-175-fe7ecc98.apk | 3,376,476 | `fe7ecc98787303e6343f15255ee9771591064ec930e94962216133f6303fae5f` | 175 | `fe7ecc98` | no (422) - pre-rebase commit |

**175: source not provable.** Its commit `fe7ecc98` was rewritten by the rebase
that produced `0be619a` on `build-tree`, so no render of 175 can be attributed
to a commit. It stays in this ledger for the record and carries no report.

A build is only worth photographing when the `apk` branch also carries
`provenance.json` for it:

```json
{"versionCode": 176, "sha256": "<64 hex of the published bytes>",
 "sourceCommit": "<full sha of a commit in this repository>",
 "sourceRef": "build-tree", "builtAt": "2026-12-09T07:20:00Z"}
```

`scripts/check_provenance.py` stops the run before the emulator boots when that
file is missing, when the hash does not match the published bytes, or when the
commit in the name and the commit in the record disagree.
