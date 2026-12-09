# screens

Every picture here comes from a 1920x1080 x86_64 emulator.
**Not the owner's television.** Same design canvas (1 design unit = 1 px), different device.

APK: `arda-v0.1.73-173-5f410d85.apk` (lib/ dropped, re-signed with a throwaway key: same dex, resources and assets).

The lines that decide whether a screen is healthy are in `signals.txt` (`ArdaDesign`, `FATAL`, `AndroidRuntime`, `E/`), one block per screen. The full logcat of each screen sits next to its picture.
Package: `com.uobidah.madridlauncher`  activity: `com.uobidah.madridlauncher.MainActivity`
Run: 48239874514

| # | screen | how it was opened | canvas | fatal | settled | waited | file |
|---|---|---|---|---|---|---|---|
| 01 | الهوم | opened by the launcher itself | 1920x1080 | 0 | no (still moving) | 19.7s | 01-home.png |
| 02 | تفاصيل الماتش | a tap on the first match card | 1920x1080 | 0 | yes | 8.2s | 02-match-detail.png |
| 03 | كل المباريات | the drawer row كل المباريات | 1920x1080 | 0 | no (still moving) | 17.2s | 03-all-matches.png |
| 04 | ترتيب البطولات (تحت الماتشات) | the drawer row كل المباريات, then 1 scroll(s) down | 1920x1080 | 0 | no (still moving) | 17.3s | 04-standings.png |
| 05 | الهدافون والأسيستات | the drawer row كل المباريات, then 2 scroll(s) down | 1920x1080 | 0 | no (still moving) | 17.0s | 05-scorers.png |
| 06 | المفضلة | the drawer row المفضلة | 1920x1080 | 0 | no (still moving) | 16.5s | 06-favourites.png |
| 07 | القنوات / IPTV | the drawer row IPTV | 1920x1080 | 0 | no (still moving) | 17.3s | 07-iptv.png |
| 08 | المشغّل | the drawer row IPTV, then the first channel in the list | 1920x1080 | 0 | yes | 7.0s | 08-player.png |
| 09 | المصحف | the drawer row المصحف | 1920x1080 | 0 | no (still moving) | 17.6s | 09-mushaf.png |
| 10 | حصن المسلم | the drawer row حصن المسلم | 1920x1080 | 0 | no (still moving) | 18.0s | 10-hisn.png |
| 11 | الإعدادات | the home tile الإعدادات | 1920x1080 | 0 | no (still moving) | 16.5s | 11-settings.png |

