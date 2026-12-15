#!/usr/bin/env python3
"""عمود اللوجو: من فهرس tvg-logo إلى ملف نظيف + سجل توليد.

بياخد `tvg_logo_index.tsv` (اسم القناة ⇥ رابط الصورة) ويطلّع:

    logo_column.tsv    نفس صفوف الفهرس بالترتيب، والرابط بيتفضّى لو ما عدّاش
                       الفلاتر. مش بينزلش الصف: التطبيق بياخد آخر صف للاسم،
                       فلو شلنا صف فاضي كان اسم هياخد رابط من صف تاني ويطلع
                       العمود مختلف عن اللي بيتبني النهاردة.
    logo_column.json   آخر توليد إمتى، وعلى أي فهرس، وكام صف عدّى

الفلاتر (نفس اللي في `scripts/build_logo_column.py` في Real-TV، والقاعدة
هي مصدر الحقيقة هناك كمان):

  - رابط فاضي أو من غير دومين
  - `tvlogos.sytes.net` و`adtechtodayme.com` (ميت / بوستر مش لوجو)
  - أي `.svg` (BitmapFactory مش بيفكها)
  - أي رابط في `logo_exclusions.txt`
  - أي رابط على ٤٠ اسم قناة مختلف أو أكتر بعد تطبيع الاسم (SHARED_NAME_LIMIT)

مع `--refresh-index` بينزّل الـM3U من `logo_source.json` ويبني الفهرس من جديد،
بنفس قاعدة المجموعات اللي في `logo_groups.txt`. لو التنزيل فشل بيكمّل على
الفهرس المتكومِت ويكتب الفشل في السجل، مش يوقف اللفة.

الاستخدام (من جوّه `/downloads/pipeline` بعد `sync_from_repo.py`):

    python3 logo_column.py
    python3 logo_column.py --refresh-index
    python3 logo_column.py --check
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

def _lane_dir() -> str:
    """المجلد اللي بيتكتب فيه: مجلد اللينّة، سواء السكربت جوّاه أو جوّه `code/`."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here) if os.path.basename(here) == "code" else here


INDEX = "tvg_logo_index.tsv"
COLUMN = "logo_column.tsv"
STATE = "logo_column.json"
GROUPS = "logo_groups.txt"
SOURCE = "logo_source.json"
EXCLUSIONS = "logo_exclusions.txt"

SHARED_NAME_LIMIT = 40
#: صفحة الـM3U اللي مصطفى بعتها (ملف عام على MediaFire). بتتقرا بس لما حد
#: يشغّل `--refresh-index` بإيده: الملف جواه مسار الاشتراك، فمش بيتنزّل في لفة
#: مجدولة ولا بيتحفظ. السكربت بيكتب الأسماء واللوجوهات بس.
M3U_PAGE = os.environ.get(
    "LOGO_M3U_URL",
    "https://www.mediafire.com/file/uoedc08mpunvg8u/tv_channels_icon4k_plus.m3u/file",
)
#: حارس: الفهرس اللي عمره أكبر من كده (أو اللي مالوش وقت توليد مسجّل) = فشل،
#: والرسالة بتسمّي الملف والعمر. ٤٨ ساعة = دورتين ضايعين من الجدول (كل ٦ ساعات).
STALE_AFTER_HOURS = 48
DROP_HOSTS = {"tvlogos.sytes.net", "adtechtodayme.com"}

_COUNTRY = re.compile(r"\|[a-z+]{2,4}\|")
_QUALITY = re.compile(
    r"\b(sd|hd|fhd|uhd|4k|8k|hevc|h265|h264|50fps|25fps|60fps|backup|low|raw"
    r"|hq|lq|multi|dupl|test|vip|audio|live|only|resolution|exclusive)\b",
    re.IGNORECASE,
)


def _parse_utc(stamp: str) -> float:
    try:
        return time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (TypeError, ValueError):
        return time.time()


def normalise_name(name: str) -> str:
    low = _COUNTRY.sub(" ", name.lower())
    low = re.sub(r"[()\[\]|+\-_:]", " ", low)
    low = _QUALITY.sub(" ", low)
    return re.sub(r"\s+", " ", low).strip()


def load_exclusions(path: str = EXCLUSIONS):
    hosts, paths = set(), set()
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return hosts, paths
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split("\t")
        host = parts[0].strip().lower()
        if len(parts) == 1 or not parts[1].strip():
            hosts.add(host)
        else:
            paths.add((host, parts[1].strip()))
    return hosts, paths


def keep(url: str, hosts, paths, shared) -> bool:
    url = url.strip()
    if not url:
        return False
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if not host or host in hosts or host in DROP_HOSTS:
        return False
    if parsed.path.lower().endswith(".svg"):
        return False
    if (host, parsed.path) in paths:
        return False
    if url in shared:
        return False
    return True


def read_index(path: str = INDEX):
    rows = []
    for line in open(path, encoding="utf-8", errors="replace"):
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 2:
            continue
        name, url = parts[0].strip(), parts[1].strip()
        if not name or name.lower() == "name":
            continue
        rows.append((name, url))
    return rows


def build(rows, hosts, paths):
    """اسم واحد في السطر: آخر رابط مش فاضي هو اللي بيحكم، زي `IptvBuiltin` بالظبط.

    الفهرس فيه الاسم أكتر من مرة (نسخ الجودة)، والتطبيق بياخد آخر رابط مش فاضي
    للاسم. الصفوف اللي بعد كده برابط مكسور (زي `HIDDENrakuten-…`) بتلغي الرابط
    الصح اللي قبلها، وده سلوك موجود النهاردة ومش بيتغيّر هنا: الغرض من الملف
    إنه يعطي نفس العمود اللي بيتبني دلوقتي بالحرف.
    """
    names_per_url = {}
    for name, url in rows:
        if url:
            names_per_url.setdefault(url, set()).add(normalise_name(name))
    shared = {u for u, names in names_per_url.items() if len(names) >= SHARED_NAME_LIMIT}
    candidates, order = {}, []
    for name, url in rows:
        if name not in candidates:
            candidates[name] = []
            order.append(name)
        if url:
            candidates[name].append(url)
    effective = {}
    for name, urls in candidates.items():
        chosen = urls[-1] if urls else ""
        # 2026-12-15 (parent): a later row with a BROKEN link used to cancel a good one before it - 5 names (10
        # rows) lost their logo to `HIDDENrakuten-...` sitting on the last row: |FR| FIFA+ FHD, ALERTE COBRA HD,
        # Z NATION HD, LES ROUTES DU PARADIS HD, UN SI GRAND SOLEIL HD. The last row still wins when it survives
        # the filters; when it does not, the nearest earlier row that does is the one the name keeps.
        if not keep(chosen, hosts, paths, shared):
            for earlier in reversed(urls[:-1]):
                if keep(earlier, hosts, paths, shared):
                    chosen = earlier
                    break
        effective[name] = chosen
    column = [(n, effective[n] if keep(effective[n], hosts, paths, shared) else "") for n in order]
    return column, shared


def fetch_m3u(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def mediafire_direct(page_url: str) -> str:
    req = urllib.request.Request(page_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    m = re.search(r'https://download[^"]+', html)
    if not m:
        raise RuntimeError("no direct link on the mediafire page")
    return m.group(0)


def index_from_m3u(body: bytes, groups, known=()) -> list:
    text = body.decode("utf-8", "replace")
    rx_group = re.compile(r'group-title="([^"]*)"')
    rx_logo = re.compile(r'tvg-logo="([^"]*)"')
    out, cur = [], None
    known = set(known)
    for line in text.splitlines():
        if line.startswith("#EXTINF"):
            g = rx_group.search(line)
            lg = rx_logo.search(line)
            name = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            cur = ((g.group(1) if g else ""), name, (lg.group(1) if lg else "").strip())
        elif line.startswith("http") and cur:
            group, name, logo = cur
            if name and (group in groups or name in known):
                out.append((name, logo))
            cur = None
    return out


def merge_index(current, fresh, usable=lambda url: True):
    """الفهرس الجديد: صفوف الفهرس الحالي بنفس الترتيب، والرابط بيتحدّث من الـM3U.

    `usable` بيمنع التنزيل من إنه يرجّع عيب اتصلّح: صف الاسم في الـM3U ممكن
    يكون رابط مكسور (`HIDDENrakuten-…`)، ولو أخدناه على إنه «آخر رابط» هنمسح
    الرابط الصح اللي في الفهرس. فلو الجاي مش صالح والموجود صالح، بيفضل الموجود.
    """
    last = {}
    for name, url in fresh:
        if url:
            last[name] = url
    out = []
    for name, url in current:
        candidate = last.get(name, url)
        if candidate and not usable(candidate) and url and usable(url):
            candidate = url
        out.append((name, candidate))
    known = {name for name, _ in current}
    for name, url in fresh:
        if name not in known:
            out.append((name, url))
            known.add(name)
    return out


def write_index(rows, path: str = INDEX) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("name\ttvg-logo\n")
        for name, url in rows:
            f.write("%s\t%s\n" % (name, url))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh-index", action="store_true", help="rebuild the index from the M3U in logo_source.json")
    ap.add_argument("--check", action="store_true", help="count only, write nothing")
    args = ap.parse_args(argv)
    os.chdir(_lane_dir())

    note = []
    if args.refresh_index:
        try:
            try:
                src = json.load(open(SOURCE, encoding="utf-8"))
            except (OSError, ValueError):
                src = {}
            groups = {l.strip() for l in open(GROUPS, encoding="utf-8") if l.strip()}
            page = src.get("m3u_url") or M3U_PAGE
            body = fetch_m3u(mediafire_direct(page)) if src.get("via_mediafire", True) else fetch_m3u(page)
            current = read_index() if os.path.exists(INDEX) else []
            fresh = index_from_m3u(body, groups, [n for n, _ in current])
            if not fresh:
                raise RuntimeError("the M3U produced 0 rows")
            hosts, paths = load_exclusions()
            merged = merge_index(current, fresh, lambda u: keep(u, hosts, paths, set()))
            if not args.check:
                write_index(merged)
            note.append(
                "index rebuilt from the M3U: %d rows read, %d in the index (%d before)"
                % (len(fresh), len(merged), len(current))
            )
        except Exception as exc:  # the lane keeps the committed index
            note.append("index refresh failed (%s) - using the committed index" % exc)

    if not os.path.exists(INDEX):
        print("no %s and no refresh: nothing to build" % INDEX)
        return 2

    raw = open(INDEX, "rb").read()
    hosts, paths = load_exclusions()
    rows = read_index()
    column, shared = build(rows, hosts, paths)
    kept = sum(1 for n, u in column if u)
    names = len({normalise_name(n) for n, u in rows if u})
    share = 100.0 * kept / len(rows) if rows else 0.0

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    state = {
        "generated_at_utc": now,
        "index": INDEX,
        "index_sha256": hashlib.sha256(raw).hexdigest(),
        "index_rows": len(rows),
        "index_names": names,
        "kept_rows": kept,
        "rows_written": len(column),
        "kept_share": round(share, 1),
        "dropped_shared_urls": len(shared),
        "shared_name_limit": SHARED_NAME_LIMIT,
        "notes": note,
    }
    previous = None
    try:
        previous = json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    same = bool(previous) and previous.get("index_sha256") == state["index_sha256"]
    state["index_first_seen_utc"] = (
        (previous.get("index_first_seen_utc") or previous.get("generated_at_utc")) if same else now
    )
    state["index_unchanged_since"] = previous.get("generated_at_utc") if same else None
    refreshed = any(n.startswith("index rebuilt") for n in note)
    state["last_refresh_ok_utc"] = now if refreshed else (previous or {}).get("last_refresh_ok_utc")
    age_days = (time.time() - _parse_utc(state["last_refresh_ok_utc"] or state["index_first_seen_utc"])) / 86400.0
    state["index_age_days"] = round(age_days, 1)
    age_hours = age_days * 24.0
    stale = age_hours > STALE_AFTER_HOURS
    no_stamp = not state["last_refresh_ok_utc"]

    print(
        "index %d rows (%d names) · kept %d (%.1f%%) · shared-rule dropped %d urls · gz %.1f KB"
        % (len(rows), names, kept, share, len(shared),
           len(gzip.compress(("\n".join("%s\t%s" % r for r in column) + "\n").encode(), 9)) / 1024.0)
    )
    for n in note:
        print("  " + n)
    if not args.check:
        with open(COLUMN, "w", encoding="utf-8") as f:
            for name, url in column:
                f.write("%s\t%s\n" % (name, url))
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print("wrote %s and %s at %s" % (COLUMN, STATE, state["generated_at_utc"]))
    # الحارس بيشتغل في --check كمان: الخطوة اللي بتقيس لازم تفشل زي اللي بتكتب.
    if no_stamp:
        print(
            "FAIL: %s has no recorded generation time (no last_refresh_ok_utc in %s) - "
            "run this once with --refresh-index" % (INDEX, STATE)
        )
        return 4
    if stale:
        print(
            "FAIL: %s is %.1f h old (limit %d h) - the M3U refresh has not succeeded; "
            "run it by hand with --refresh-index" % (INDEX, age_hours, STALE_AFTER_HOURS)
        )
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
