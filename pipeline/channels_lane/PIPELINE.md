# لينة القنوات والترددات — ترتيب اللفة

هذا الملف هو مصدر ترتيب اللفة. الـwake schedule بينادي على الخطوات دي بالترتيب، لكن الترتيب نفسه معرّف هنا
مش في الـschedule. لو الـschedule اتمسح، اللفة تتعاد من الملف ده.

## المسارات

- الكود: `/downloads/pipeline/`
- الحالة: `/downloads/pipeline/feed/`
- المخرج: `/downloads/channels_freq_feed.json`، ونسخة التسليم `/downloads/pipeline_channels_freq_feed.json`
- المصدر المدفوع: `https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/`

## الخطوة 0 — مزامنة الكود والحالة من الريبو

```
python3 /downloads/pipeline/sync_from_repo.py
```

بينزّل `MANIFEST.json` من `pipeline/channels_lane/` في الريبو، ويتحقق من sha256 كل ملف، ويكتبه في مكانه.
لو الحاجة مش في الريبو بعد: بيطبع `not in the repo yet` وبيكمّل على النسخ المحلية، وبيقول لكل ملف جه من فين.
الخطوة دي هي اللي بتمنع إن اللفة تقرا من صندوق واحد بس.

## الخطوة 1 — تحديث ملفات المركز

```
for f in match_center.json match_channels.json channels_frequencies.json; do
  curl -s -o /tmp/feed/$f "https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/$f?cb=$(date +%s%N)"
done
```

## الخطوة 2 — قراية live-feed و liveonsat (cloud browser، config-h)

1. `cloud_browser_scheduler acquire --config config-h --url https://live-feed.net/tv-guide`
2. `cloud_browser execute-js --script-stdin` ومحتوى `/downloads/pipeline/lf_js_logo.txt` هو الـscript → `/tmp/lf_raw.json` (الأداة مفيهاش `--script-file`؛ المحتوى بيتقرا من الملف ويتمرر كـ`--script-stdin`. نفس الحكاية مع `btolat_js.txt` في الخطوة ٣)
3. `cloud_browser navigate https://liveonsat.com/2day.php` ثم `execute-js 'return document.body.innerText;'` → `/tmp/los_raw.json`
4. `tools workspace put` للملفين
5. `{"structured": ...}` → `/tmp/feed/livefeed.json`، و`los_parse.py /tmp/los_text.txt` → `/tmp/feed/liveonsat_segments.json`
6. `cloud_browser report --outcome success --did found` لكل موقع، ثم `release`

لو `acquire` رجع `browser_start_unavailable`: استنى ٦٠ ثانية وجرب مرة واحدة بس.

## الخطوة 3 — قرايات القنوات والترانسبوندرات

```
python3 read_channels.py 20        # كررها لحد ما الـdue يخلص أو الوقت يخلص
python3 transponder_read.py --check # لو due بيرجع due=true وبيقرا في نفس النداء: بيكتب /tmp/feed/kof_transponders.json + feed/transponder_reads.json، وread_at اللي بيرجعه هو KOF_READ_AT في الخطوة ٤. الحالة دي كاش الترانسبوندرات، وعمرها ٤ ساعات
python3 btolat_read.py --check      # لو due: قراية btolat عبر المتصفح ثم btolat_layer.py ثم btolat_read.py --done
```

## الخطوة 4 — البناء

```
FEED_OUT=/downloads/channels_freq_feed.json KOF_READ_AT="<read_at من transponder_read>" python3 build_upcoming.py
python3 export_channel_state.py
cp /downloads/channels_freq_feed.json /downloads/pipeline_channels_freq_feed.json
```

## الخطوة 5 — التقرير

متبعتش تقرير للفة من غير تغيير. ابعت بس لو:

- `channel_of_next_48h` نزل والصف لسه جوه النافذة
- `rows_with_two_sources_disagreeing` > 0
- `egyptian_in_scope.read_no_carrier` نزل
- فيه `read_failed` أو مصدر فشل
- صف جديد دخل النافذة من غير قناة (المقام كبر والبسط ما كبرش)

خروج صف من النافذة لأنه انطلق مش حدث — يتسجل في الملف ومتبعتش.

## الخطوة 6 — فهرس اللوجو وعمود اللوجو

```
python3 logo_column.py
```

بيقرا `tvg_logo_index.tsv` (اسم القناة ⇥ رابط الشعار) ويكتب:

- `logo_column.tsv` — اسم واحد في السطر ورابطه بعد الفلاتر (فاضي لو الرابط مرفوض)
- `logo_column.json` — `generated_at_utc` · `index_sha256` · `kept_rows` · `last_refresh_ok_utc`

الفلاتر: رابط فاضي أو من غير دومين · `tvlogos.sytes.net` و`adtechtodayme.com` · أي `.svg` · أي رابط في `logo_exclusions.txt` · أي رابط على ٤٠ اسم قناة أو أكتر (صورة واحدة لعشرات القنوات). نفس القاعدة في `scripts/build_logo_column.py` في Real-TV، والاتنين لازم يطلعوا نفس العمود.

**الفهرس نفسه بيتجدد من `refresh-logo-column`** بـ`workflow_dispatch`، والوركر هو اللي بينده عليه من `DSP_PLAN` (الفترة المقصودة ٦ ساعات). الـcron مش بيتشغّل على الريبو ده: ٤٤ workflow عندهم cron، وآخر ٥٠٠ رن فيهم صفر حدث `schedule`. الـworkflow بينزّل الـM3U بتاع المالك، بيحدّث روابط الأسماء الموجودة، وبيضيف القنوات الجديدة اللي مجموعتها معروفة، ومش بيقص صف. الـM3U مش بيتحفظ ومش بيتطبع.

**مش بننادي عليه من اللفة عن قصد**: العمود بيتحسب في الرنر وبيتكومِت، واللفة بتقرا الفهرس المتكومِت.

**الحارس**: الفهرس اللي مالوش `last_refresh_ok_utc` في `logo_column.json`، أو اللي عمره أكبر من **٤٨ ساعة**، بيفشّل الرن (٣ أو ٤) والرسالة بتسمّي الملف والعمر. ٤٨ ساعة = دورتين ضايعين من الجدول.

## الحقول اللي لازم تفضل معروفة

- `generated_at_utc` = ختم المحتوى (match_center.json) · `content_generated_utc` نفس القيمة · `feed_built_utc` = وقت اللفة
- `last_read_at` = أحدث قراية شاهد ورا الملف
- `channel_of_next_48h` = الرقم الأساسي، وهو **الصارم**: مباريات الـ48 ساعة اللي عليها **قناة عربية على قمر بشاهدين**
- `next_48h_any_channel` = الرقم الأوسع: مباريات الـ48 ساعة اللي عليها **أي قناة** — والرقمين مش نفس الحقيقة (18 ديسمبر: كان الوصف بيقول «أي قناة» والقيمة صارمة)
- `next_48h_buckets` = تفكيك الرقم: عربية على قمر بشاهدين · أجنبية بس · شاهد واحد · تطبيق بس · مستنية إعلان · ولا حاجة
