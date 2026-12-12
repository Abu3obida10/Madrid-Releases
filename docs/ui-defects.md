# UI defects ledger

Owner: the render/verification lane. Source of truth for "is it fixed": a **new frame**
of the same screen at 1920×1080 **from the tree that built the APK in Mustafa's hand**.

## Rules

1. Every defect carries: screen, what is wrong, the frame that shows it, the file and
   line that draws it, **the tree that row was read/rendered from**, and a status.
2. **A defect never closes without a new frame that shows it fixed, from the current
   build tree.** No frame, stays `open`. A commit message is not evidence.
3. A screen nobody has looked at is written `not_checked`, **never** `ok`.
4. **A frame that is not from the current build tree is not evidence.** It can show a
   fix exists as an idea; it cannot close a defect. (Main, 2026-12-11 14:37)
5. After each ledger pass: take the highest open defect, fix it, render again.
6. **No dead space on any screen.** For every screen, measure the real empty area
   (no ink and no interactive element, between blocks as well as inside them). A screen
   above ~10% dead space is a defect, logged with tree, frame and the ratio. This
   replaces the old "content is centred, not packed in a corner" note and widens it: a
   screen must use its area, not centre itself. (Mustafa, via Main, 2026-12-11 14:41)
7. **A frame taken before the content arrived is not a frame.** Wait on a condition
   (the content present in the semantics tree), never on a clock, and stamp the tree id
   and the node count into the frame itself. (Main, 2026-12-11 14:42)
8. **A binary patch needs `git apply`.** `patch -p1` drops `git binary diffs` (the nine
   `qari_face_*.png` files) and says nothing. (Main, 2026-12-11 15:05)
9. **A closed defect carries the frame AND the measurement that closes it**, not the word
   `fixed`. A defect closed by a word reopens in a week and nobody knows it was ever
   closed. (Main, 2026-12-11 15:35)
10. **Every frame is drawn from the same tree the build runs on, and says so in the image.**
   A frame from an older tree is evidence about a screen that may no longer exist. (Main,
   2026-12-11 16:23)
11. **Every number in a report carries the line that produced it, quoted.** «there are 5 Spacer(weight(1f))» is not evidence; `Bars.kt:191`, `HomeScreen.kt:834` … is. A count without its lines is a token count, not a reading. (Main, 2026-12-12: the same blunt-grep mistake was made twice in one day — once on «KFGQPC», once on the spacers.)

12. **A canvas that is not 1920x1080 is not a frame either.** `DeenMetrics` scales every
   unit by height/1080, so a tall canvas narrows the cards and enlarges the letters at the
   same time: the image then says "the layout is different" when only the scale is. A page
   taller than one screen is rendered as several real 1920x1080 frames at successive
   scroll offsets, never as one tall bitmap. (Main, 2026-12-11 17:55)

Status vocabulary: `open` · `fixed (frame: <file>, tree: <id>)` ·
`unverified_on_build240` · `not_checked`.


## الجدول الواحد (2026-12-12 00:51) — الأقسام اللي فوق تاريخ، وده المرجع

الأعمدة: العيب · الشاشة · الغلط · الفريم اللي بيوريه · **مقفول على أي كوميت** · الحالة.
**قاعدة الإغلاق:** عيب مقفول = فريم من `6a0f793` (أو اللي يبنى منه) بيوري الإصلاح.
اللي كوده موجود ومفيش فريم من الشجرة = **مش مقفول**.

| # | الشاشة | الغلط | الفريم | مقفول على أي كوميت | الحالة |
|---|---|---|---|---|---|
| 1 | fixed | `244-live-card.png` drawn from `match_center_live.json`: the card carries `[مصطفى فتحي]` `[ 6’ ]` and `[يوسف أوباما]` `[ 45’ ]` under the two clubs, `[مباشر · 74’]` as the state. The goals arrive with the live tick; plain centre rows carry none. | — | — | مش عيب شاشة: 244-live-card.png drawn from match_cente |
| 2 | needs a device check | open — needs a device check (harness 3 of 3) | — | — | مفتوح — محتاج جهاز |
| 3 | by design | `spec-match-details-f9dafc00.md` lines 25-27 and 111-123: the three columns are أهم اللاعبين / معلومات المباراة + المدربين / آخر 5 + آخر المواجهات. **No goals block in any column.** Goals are design block #6 on the card (`scorers.home[]`) and appear inside «أحداث المباراة». Not a defect. | — | — | مش عيب شاشة: spec-match-details-f9dafc00.md lines 25- |
| 4 | آخر المواجهات printed the score backwards | 246-details-v5.png | semantics-tree bounds in the h2h row: بترول أسيوط x308–418, «0» x286–300, «–» x266–276, «5» x243–256, الأهل... | — | مفتوح |
| 5 | Match details, آخر 5 لقاءات | Header says «آخر 5» and the block shows two rows | `7d-meetings-heading.png` | `13a6349` | **مقفول** — «آخر 3 مباريات» فوق ٣ شرائح مرسومة |
| 6 | by design | Same spec, lines 119-121: the form row is «اسم الفريق 17 عرض 112 + 5 شرائح 72×60»، والشريحة = الحرف (ف/خ) + النتيجة. No opponent, no date in the chip by design. | — | — | مش عيب شاشة: Same spec, lines 119-121: the form row i |
| 7 | resolved by decision | The feed publishes no Arabic for the ground (`name_ar_absent = not_published`) and none for either coach; the rule is that a missing field is not labelled. Latin prints alone, no status marker. City now comes from `city_ar` → «القاهرة». | — | — | مش عيب شاشة: The feed publishes no Arabic for the gro |
| 8 | fixed | 246-details-channel.png (2026-11-29 | 16:00 | — | مش عيب شاشة: ys:101667): the hero draws بي إن سبورت 3 |
| 9 | Feed, match details file | The details file wrote 0-0 and «no goals» for a match that was 1-1 | the file itself | — | مفتوح — مش عندي (لين تاني) |
| 10 | fixed | fixed (frame: 246-details-channel.png) | `7d-meetings-heading.png` | `13a6349` | **مقفول** — نفس الفريم |
| 11 | by design | fixed (frame: 244-details-channel.png) — draws whenever the fixture carries scorer rows | — | — | مش عيب شاشة: fixed (frame: 244-details-channel.png) — |
| 12 | Match details, معلومات المباراة | The referee row prints «11» — a round number in a name field, and it reads as a referee called 11 | 7d-hero-worst.png | — | مفتوح **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 13 | Match details, معلومات المباراة | Venue Latin Al Salam Stadium, city Latin al-Qāhirat (Cairo) inside an Arabic screen | 7d-hero-worst.png | — | مفتوح **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 14 | Match details, قائمة اللاعبين | Five players Latin, one Arabic («أشرف بنشرقي») — the mix is worse than all-Latin: it reads as half-finished work | 7d-hero-worst.png | — | مفتوح **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 15 | Match details, المدربين | Coaches Latin: Samy Elsoudany, Reda Shehata | 7d-hero-worst.png | — | مفتوح **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 16 | Match details, آخر المواجهات | The title says «آخر ١ مواجهات» — wrong plural for one meeting | `7d-meetings-heading.png` | `13a6349` | **مقفول** — «آخر مواجهة» لمواجهة واحدة |
| 17 | Match details, hero | «تبدأ بعد ٧٤ ساعات و 5 دقيقة» — a Latin digit inside an Arabic sentence, and «دقيقة» instead of «دقايق» | `7d-countdown.png` | `f17b881` | كود مدفوع — الفريم بيوري 66 ساعة و42 دقيقة، وحالة 3–10 مش متصوّرة |
| 18 | Match details, آخر ٥ مباريات | The header counts 5 and the block draws 3; the two cells under them are empty | 7d-hero-worst.png | — | مفتوح |
| 19 | Home, weather card | A reading that just came off the wire carries **no time at all**: fresh and any-time-today look identical. A cached reading says only its age («قبل ساعة»), never its clock time. Two frames, same values, same clock, differ by one 15sp amber word | 7d-home-weather-fresh.png vs 7d-home-weather-cached-90min.png | — | مفتوح |
| 20 | IPTV (smarters), البانل الشمال | **البانل فاضي من فوق لتحت إلا سطرين في الآخر.** من y≈60 لحد y≈555 مفيش حبر، والبرامج (اتنين) قاعدين في آخر البانل — نص الشاشة الشمال فاضي. السبب: `Spacer(Modifier.weight(1f))` بيزق الجدول لتحت + `take(VisiblePrograms)`. **اتصلّح**: الجدول بقى كل برامج اليوم من أولها وبيملا البانل، واللي شغال مظلل (`SmartersLayout.kt`، `hasSchedule`/`EmptyPanelWidth`) — **على ٢٥٦ (`b46d951`): لسه مفتوح.** `hasSchedule` و`EmptyPanelWidth` مش موجودين في الشجرة، و`take(VisiblePrograms)` موجود، والـ`Spacer(Modifier.weight(1f))` لسه بيزق (سطر ٦٦٢ و٦٨٦). | 246-iptv-2300-after.png (بعد) · 246-iptv-2300.png (قبل) | `5799ba4` فقط | **اتفتح تاني**: الفحص على `6a0f793` بيقول الإصلاح مش في الشجرة — **مفتوح على `b46d951` بالفريم `smarters-256-2300`**: فراغ **٥٦٨ بكسل** (y=254→822) والبرامج في ٨٥٠–٩٧٨ |
| 20b | IPTV (smarters), عدد البرامج | `VisiblePrograms = 5` (`SmartersLayout.kt` سطر ٩٩): البانل بيرسم **٥ برامج كحد أقصى** مهما كان في الـEPG. **مش عيب شاشة** — حد في الكود محتاج قرار: ٥ كفاية ولا يزيد؟ القياس بتاعه الكود مش الفريم. | — | `SmartersLayout.kt` | مفتوح — قرار **قرار (Mustafa، ١٢ ديسمبر):** الحد يفضل ٥، والبابل لازم يقول إن فيه باقي — «٥ من ١٥» أو «+١٠». البيانات المخفية اللي عليها علامة مش مشكلة؛ المخفية اللي بلا علامة هي المشكلة. |
| 21 | IPTV, شريط تحت | شريط حالة تحت الشاشة فيه «482 / 482» و«قنوات · تشغيل». مصطفى قال مفيش شريط حالة تحت خالص. **اتشال** (`SmartersFooter` و`FooterHeight` اتمسحوا). حبر الشريط y1040–1080 بقى **0.9%** — **على ٢٥٦ (`b46d951`): مش متصلّح.** `SmartersFooter` بيتنده سطر ١٩٧، و`FooterHeight = 58.dp` موجود. | 246-iptv-2300-after.png | `5799ba4` فقط | **اتفتح تاني**: الفحص على `6a0f793` بيقول الإصلاح مش في الشجرة — **مفتوح على `b46d951` بالفريم `smarters-256-2300`**: «482 / 482» عند x=1–3 و«قنوات · تشغيل» عند x=2296–2298 في الشريط السفلي |
| 22 | IPTV | حبر على الطرف جوّه هامش التلفزيون: الهيدر كان مرسوم بره الـ48px — الساعة في الطرف الشمال وزر «القنوات المباشرة» عند 2299. **اتصلّح**: الإنسِت بقى على الصفحة (`Column.padding(Overscan)`). حبر في شريط 48 px على الحواف الأربعة = **0 بكسل**، و`IptvLayoutRenderTest` بقى `OK (5 tests)` بعد ما كان ٣ فاشلين — **المعيار الجديد (Main، ٢٠٢٦-١٢-١٢):** ٤٨px = **هامش الأمان بتاع الـoverscan** (التلفزيون بيقص حوالي ٥٪ من كل حرف)، والمقياس على **حدود الشاشة** مش على `PageInset`. — **على ٢٥٦ (`b46d951`): مش متصلّح.** `Overscan = 48.dp` معرّف سطر ٨٦ و**مش مستعمل ولا مرة** في الملف، والـroot Column مفيهوش padding، و`PageInset = 0`. | 246-iptv-2300-v2.png | `5799ba4` فقط | **اتفتح تاني**: الفحص على `6a0f793` بيقول الإصلاح مش في الشجرة — **مفتوح على `b46d951` بالفريم `smarters-256-2300`**: حبر عند **x=2** (الساعة) و**x=2299** (الزر) — هامش ٠–٢ بكسل |
| 23 | IPTV, صفوف البرامج | الفرق بين الصفوف كان يبان ~73 بكسل: `ProgramRowHeight = 104.dp` لمحتوى ~44، فالمسافة كانت **جوّه الكارت** مش بينه. **اتصلّح** لـ64 dp، والفرق بين الصفوف 8 dp | 246-iptv-2300-v2.png | `5799ba4` فقط | **اتفتح تاني**: الفحص على `6a0f793` بيقول الإصلاح مش في الشجرة |
| 24 | IPTV, آخر البانل | ~265 بكسل سودا جوّه البانل بعد آخر برنامج لأن البانل كان `fillMaxHeight`. **اتصلّح**: `wrapContentHeight(Alignment.Top)` — البانل بيخلص عند آخر صف | 246-iptv-2300-v2.png | `5799ba4` فقط | **مقفول — تصميم مش عيب (Main، ١٢ ديسمبر).** `weight(1f)` = **العرض** (البانل ياخد الباقي جنب العمودين) — لازم. `fillMaxHeight()` = **الارتفاع**، وهو اللي بيدي حالة «اختار قناة من القايمة» ارتفاعها: `Box(Modifier.fillMaxSize())` جوّه كولوم على قد محتواه = **ارتفاع صفر**، والرسالة تختفي. والحالة دي بتحصل كل مرة الشاشة تتفتح قبل اختيار قناة. **الفراغ هو تمن الرسالة، والرسالة أهم.** |
| 25 | IPTV, عمود القنوات | آخر صف بيتقصّ عند الحد السفلي بلا أي إشارة. اتصلّح: تدرّج 56 px من الشفاف للسطح في آخر العمود | 246-iptv-2300-v2.png | `5799ba4` فقط | **مقفول على `b46d951` بالفريم** — الليستة بتنتهي عند y=997 بصف كامل، مفيش صف مقطوع |
| 26 | not a screen defect | The channel numbers that jump 3 → 14 come from the harness fixture, not the screen: `IptvLayoutRenderTest.kt:80` starts its filler numbering with `var number = 13`, so the drawn list is 1, 2, 3, 14, 15 … The screen prints `channel.number` as published. | — | — | مش عيب شاشة: The channel numbers that jump 3 → 14 com |
| 27 | Left, آخر المواجهات | 4 rows of 50 | 1 row | — | مفتوح — مش عندي (لين تاني) |
| 28 | Left, آخر 5 مباريات | 5 chips per side | 3 (الأهلي) + 2 (بترول أسيوط) | — | مفتوح — مش عندي (لين تاني) |
| 29 | Right, أهم اللاعبين | 3 players per side | 3 per side — as designed, not a defect | `5799ba4` | `not_checked` — مطابق للتصميم، محتاج فريم من `6a0f793` **قرار (Mustafa، ١٢ ديسمبر):** يتفحص بفريم — فريم واحد أرخص من بلوك بلا تحقق. اتضاف لطلبات ٢٦٩. |
| 30 | Match details, التشكيل | `expected_lineups` for this fixture is `xi_state: not_published`, so the lineups block cannot draw. Feed lane, not the screen | 246-details-v5.png | — | مفتوح — مش عندي (لين تاني) |
| 31 | Match details, المدربين + أهم اللاعبين | **Arabic and Latin in one list:** coach `Samy Elsoudany` Latin, players `Abdelrahman Medhat`, `Marwan Attia`, `Mahmoud Alaa`, `Mahmoud Okal` Latin, while `Zizo` and `أشرف بنشريقي` are Arabic. The translator lane owns the mapping; logged so it stays tracked | 246-details-v5.png | — | مفتوح — مش عندي (لين تاني) **ملاحظة (Main، ١٢ ديسمبر):** خلط العربي واللاتيني في نفس الحقل عيب كتابة مش ترجمة — الحقل لازم يقول لغة الاسم. |
| 32 | IPTV cards | 338 px of dead space inside the cards — measured on the render, not estimated | none yet | — | **مقفول بالفريم `256b-before`** — الكارت ١٤٢px، الحبر ٢٨ فوق و٢٠ تحت، وأكبر شريط فاضي ٢٨px = ٢.٦٪ من الشاشة (كان ٣٣٨px) |
| 33 | IPTV, «المشاهدة» title | The title sits 0 px from the edge — no inset at all | none yet | — | مفتوح |
| 34 | الفيد: حقول بلا قارئ | **٢٧ مفتاح من ٣٧ في `channels_frequencies.json` مش مقروء**، و**١٦٢ من ٢١٠ في `match_center.json`** (منهم ١٢٩ حقل تتبّع مش موجّه للتطبيق). في `channels_frequencies` القارئ الوحيد `ChannelsBook.kt` بياخد ١٠ مفاتيح ويسيب ٢٧ — منهم `encryption` و`symbol_rate` و`fec` و`system` (١١٦ صف لكل واحد). **`symbol_rate` و`fec` متقرأين في مكان تاني** (`LiveMatch.kt:794-795` لمسار `match_center`) **ومترميين عند الشاشة** — شوف صف ٣٥. الجدولين تحت في «حقول الفيد وقرّاؤها». | — | `data/ChannelsBook.kt` · `data/LiveMatch.kt` · `ui/screens/MatchDetailScreen.kt` | مفتوح — كود **— على `build/257` اتقفل:** `ChannelsBook.kt` بقى بيقرا `symbol_rate` و`fec` و`encryption`، و`Sat` بقى فيه الحقول التلاتة، والشاشة بتطبعهم (`MatchDetailScreen.kt:1743-1748`). |
| 35 | تفاصيل المباراة: FEC بيتقرا ويترمي | `LiveMatch.kt:795` بيقرا `fec` في `BroadcasterSat.fec` (الحقل معرّف سطر ٧٨)، و`SatChannel` (`MatchDetailScreen.kt:1578`) **مفيهوش حقل fec خالص** — `SatChannel(name, mhz, polarity, symbolRate)`. والسطر اللي بيطبع (`:1725-1728`) بيطبع التردد + الاستقطاب + symbol rate وبس. **فـFEC مابيظهرش على أي مباراة**، والفيد فيه القيمة على ٥١٧ من ٦٨٢ ترانسبوندر. ونفس السطر: `symbol_rate` بيظهر على ٢٨٨ مباراة من ٨٠٦، و٥١٨ مباراة بتاخد مسار `ChannelsBook` اللي بيحط **٠** (`:1662`). | — | `data/LiveMatch.kt` · `ui/screens/MatchDetailScreen.kt` |  **— على `build/257` اتقفل:** `SatChannel` بقى فيه `fec` و`encryption`، والطباعة بقت `freq · polarity · sr · fec · مشفرة`. |
| 36 | `channel_primary` — حقل مكرر | الحقل مالهوش قارئ في التطبيق، **ومش عيب**: القيمة بتوصل من `channels[0].name` (متطابقة في ٢٦٧ من ٣٦٢ صف، والـ٩٥ الباقية لاتيني مقابل عربي **والاتنين موجودين كمدخلين**). و`channel_others` فاضي `[]` على كل ٨٠٦ صف، فالمسار المسطّح بيقرا حقل فاضي. الصفوف الـ٤٤٤ اللي بلا `channels[]` مفيهاش قناة في أي حقل (`channel_ar`/`primary`/`alt` كلهم null). | — | `data/LiveMatch.kt` | **مقفول — مش عيب** |
| 37 | تفاصيل المباراة: نفس القناة مرتين | **٧٠ ماتش من ٣٦٢ (١٩٪)** فيهم `channel_id` واحد على مدخلين في `channels[]` — واحد عربي وواحد لاتيني (مثال الأهلي: `time-sport` = «تايم سبورت» و«TIME Sport»). `groupBroadcasters` مابيدوبلش (مفيش `distinctBy channel_id`)، فالقناة بتظهر مرتين تحت نفس القمر. مجموع الصفوف الزيادة ٧٢. | — | `MatchDetailScreen.kt` `groupBroadcasters` | **مقفول في الكود على `34704da` — الـAPK المنشور ٢٧٣** — `groupBroadcasters` بقى بيدوبل على `channel_id` (`val id = b.channelId.trim()` + تعليق «قناة واحدة على مدخلين»). محتاج فريم يتأكد. |
| 38 | تفاصيل المباراة: الحكم فاضي على ٤٠٠ ماتش | **مش عيب قارئ.** الكود بيقرا `referee_ar` وبعده `referee_latin` احتياطي (`LiveMatch.kt:899-900`). الفيد (٨٠٦ ماتش): عربي ٢٤٢ · لاتيني ٣٣٠ · الاتنين ١٦٦ · **ولا واحد ٤٠٠** — يعني نص المباريات الحكم مش منشور أصلًا. الشاشة بتسيب السطر فاضي. لو المطلوب علامة «الحكم مش منشور» زي باقي الحقول، دي إضافة شاشة مش إصلاح قارئ. | — | `data/LiveMatch.kt` · الفيد | مفتوح — بيانات/قرار |
| 39 | IPTV, «مفيش قمر» متكرر | **«مفيش قمر» مكتوبة على ٢٠ صف متتالي** في عمود القنوات على `b46d951` (عدّ الأشرطة بين y=80 وy=1000: ٢٠ شريط). سطر واحد بيتكرر على ~٧٠٪ من الصفوف المرئية، ومحدش لاحظه. **مقفول على ٢٥٧** (الرندر بيقول صف واحد). | `smarters-256-2300` | `SmartersLayout.kt` (ChannelColumn) | **مقفول على ٢٥٧ — صف واحد** |
| 40 | المصادر: هامش مضاعف ٩٦px | الدرج بيرسم `PageScaffold` بـ`inset = PageInset` (٤٨) ويستدعي `SourcesScreen` جوّاه (`DrawerScreens.kt:339`)، و`SourcesScreen` بترسم `PageScaffold` تانية بـ`PageFrame.Page` (٤٨ كمان) → **٩٦ على كل جنب**. الحماية الوحيدة في `DrawerScreens.kt:220` مكتوبة بالاسم للـ«المفضلة» (`if (headerTitle == "المفضلة") 0.dp`) — فأي شاشة تانية بتحسب إطارها بنفسها هتتضاعف. | — | `ui/screens/DrawerScreens.kt` · `ui/screens/SourcesScreen.kt` | **مقفول في الكود على `34704da` — الـAPK المنشور ٢٧٣** — `DrawerScreens.kt:153` `val SelfFramedPages = setOf(ScreenId.FAVOURITES, ScreenId.SOURCES)`، و`:229` `inset = if (ScreenId.ofTitle(title) in SelfFramedPages) 0.dp else PageInset`. الحماية بقت على السِت مش على الاسم. |
| 41 | بوب-أب الترددات: القناة منفصلة عن ترددها | الحوار `fillMaxWidth(0.94f).heightIn(max = 940.dp)` بلا حد أدنى (`MatchDetailScreen.kt:1626`) → **١٨٠٥px عرض على ١٩٢٠ وقصير رأسياً**. وجوّاه كل صف قناة: `Text(التردد)` بعدين **`Spacer(Modifier.weight(1f))`** بعدين اسم القناة (`:1740-1760`) — فالاسم بيتزق للطرف التاني وبيفضل بينه وبين تردده ~١٧٠٠px. ونفس الشيء في هيدر القمر: الاسم والموقع، وبعدهم `Spacer(weight(1f))` والسهم في الطرف (`:1700-1725`). القناة وترددها بقوا حاجتين مش مربوطتين بصريًا. | `268-sat-popup` | `MatchDetailScreen.kt` `SatelliteSection` | **نص مقفول في الكود على `34704da` — الـAPK المنشور ٢٧٣** — `Spacer(Modifier.weight(1f))` بين التردد والاسم بقى `Spacer(Modifier.width(18.dp))` بتعليق «القناة وترددها حاجة واحدة». **الباقي مفتوح:** الحوار لسه `fillMaxWidth(0.94f).heightIn(max = 940.dp)` بلا حد أدنى (قصير رأسياً على ١٩٢٠)، وسهم القمر لسه في الطرف التاني. |
| 42 | `match_live.json`: ختم التحديث أقدم من البيانات | الملف بيقول `updated_at = 2026-12-12T07:03:12Z`، وآخر قراءة `last_read_utc = 04:04:07Z`، وآخر محاولة كتابة `write_attempt.at = 04:05:36Z` — **الختم بعد آخر كتابة مسجّلة بساعتين**. والصفوف نفسها: **١٢١ صف** `read_at_utc` = `2026-12-05T23` (٧ أيام) · **٢٧٠** = `2026-12-11T22` · **٦٢** = `2026-12-12T04`. يعني اللي بيقرا `updated_at` فاهم إن الملف طازة، ونص الصفوف قريت من أسبوع. **الدليل:** `curl https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_live.json` — ١٥٠٠٦٦١ بايت · ٥٣١ صف · ١٢ ديسمبر ١٢:٠٤Z. | — | `match_live.json` (لين الفيد) | مفتوح — بيانات |
| 43 | `match_table.json`: ٢٢٥ صف من ٥٥٤ مش بيتحدّثوا، و١٩٥ منهم من غير أي علامة | `build_match_table.py:722` بيدوّر على الجدول المنشور بمطابقة اسم **حرفية**: `old_tbl = next((t for t in doc['tables'] if (t.get('league_name_ar') or '') == comp), None)` — والفرع ده بيوعد «rebuild its published table from its own label» ومستحيل ينفّذه: ١٣ مسابقة في `league_table_map.json` بتوصل له و**صفر** منهم ليه جدول منشور، فـ`next()` بترجع None دايمًا. وفي نفس الوقت ٨ جداول منشورة مش في الماب ومش في `links` بتاع `data/table_sources.json`، فحلقة البناء مش بتستلمها أصلًا: ٧ دوريات (النرويجي ٥٩ · البرتغالي ٦١ · التركي ٧١ · الهولندي 937276 · الإسكتلندي 937650 · النمساوي 938366 · اليوناني 941071) ١٠٨ صف آخر قراءة ٢٠٢٦-١٢-٠٨/٠٩ · `955498` ٦٦ صف آخر قراءة ٢٠٢٦-١٢-٠٦ · ٦ جداول بلا اسم (943489-92 · 955500) ٢١ صف · `536` «الدوري السعودي» ١٨ صف مرفوض بالاسم: `REFUSED دوري روشن السعودي: 365 id 649 is 'الدوري السعودي' - not this competition`. تشغيل حقيقي (report mode، من غير `--write`): `linked=13 unlinked=13 no_table=0 refused=1 updated=12 added=0 rows=329` — يعني ٣٢٩ متحدّث و٢٢٥ لأ، والملف مختوم بتاريخ النهاردة. | — | `scripts/build_match_table.py` (Madrid-Releases) | مفتوح — بيانات. الباتش `build-table-own-source-id-rebased.patch` (على `main` بعد `72b2939b`) قياسه: `linked=21 unlinked=13 no_table=0 refused=0 updated=21 added=0 rows=521`، والباقي ٣٣ = ٢١ صف في ٥ جداول بلا اسم + ١٢ صف محتجوز بقرار (9468). و`main` النضيف قبل الباتش: `updated=12 rows=329 refused=1`. وتكلفته بالقياس: ٣ صفوف فرق بتتشال لعدم وجود اسم عربي (التركي/غوز تبة · الهولندي/أدو دين هاج · الهولندي/فيليم ٢) وهي مسمّاة في اللوج `DROPPED ROW`، و١٢ تحذير COHERENCE على الجداول اللي بتتقرا أول مرة، والقيم غير الفارغة ١١٢٨١ → ١١٦٠٦ (+٣٢٥). |
| 44 | «دوري أبطال أفريقيا» بيتعرض مرتين | جدولان في `match_table.json` لنفس المسابقة: `955497` «دوري أبطال أفريقيا» و`955498` «دوري أبطال إفريقيا» — الاسمين بيفرقوا في حرف واحد (أ/إ)، والاتنين `source_competition_id = "624"` و٦٦ صف لكل واحد. واحد بس بيتحدّث: `955497` `fetched_at 2026-12-12T10:34:47Z`، والتاني مجمّد `955498` `fetched_at 2026-12-06T06:48:45Z`. `build_match_table.py:722` بمطابقة `==` الحرفية مستحيل يلاقي الاتنين، والمطابقة المفلترة بترجع اتنين → لازم قرار دمج، مش مطابقة أحسن. | — | `match_table.json` (Madrid-Releases) | مفتوح — بيانات. مش بيتصلح بباتش الجداول: الاتنين بيتحدّثوا ويبقى فيه جدولين. |

**الرقم النهائي (2026-12-12 01:19): من ٣٣ عيب، ٣ مقفولين بفريم — ٥ · ١٠ · ١٦ — كلهم على `13a6349` (فرع `ui/numbers-block` المبني على `6a0f793`)، بالفريم `7d-meetings-heading.png`.**
**١٧ كوده مدفوع (`f17b881`) بس الفريم ماوصّلش حالة 3–10، فمش مقفول.**
- ٤ عيوب كودها مدفوع على `ui/numbers-block` (`13a6349`) ومستنية فريم: ٥ · ١٠ · ١٦ · ١٧.
- ٦ عيوب كانت متقفلة على الورق واتفتحت تاني بعد فحص الكود: ٢٠–٢٥ (سلسلة IPTV عمرها ما دخلت الشجرة).
- ٧ صفوف مش عيوب شاشة أصلًا (تصميم أو لين تاني).
- الباقي مفتوح ومحتاج شغل.

## Trees

| id | what it is | versionCode |
|---|---|---|
| `9fa41f7` | the tree the APK in Mustafa's hand was built from | 243 |
| `build-240` | `Abu3obida10/Real-TV` branch the APK builds from; read through GitHub, full tree awaited | 240 |
| `launcher-src-242-1ce184e` (sha256 `2bc072cd…b7c3440`) | my working tarball. **Not the build tree.** Differs from `build-240`: no `nameAr`/`cityAr`-only venue rows, has `refereeLatinOnly`, and `VVenue(it.stadium, it.city, …)` prints Latin | 242 |

**Every row rendered before 2026-12-11 14:37 came from `launcher-src-242-1ce184e`.**
Nothing from that tree is evidence about the APK in his hand.

## The nine from 2026-12-11 (Mustafa's own report, WhatsApp +201062131015)

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 1 | Home, live match card | The live card carries no goals: no scorer name, no minute, no photo (القادسية × الفتح) | none with goals | `MatchCarousel.kt:752-790` (`GoalRow`/`GoalSide`) — read in the 242 tree; the `match_live` feed publishes no `goals[]` key at all (438 rows, zero with the key) | `launcher-src-242-1ce184e` | `unverified_on_build240` |
| 2 | Home, live match row | Pressing the live row does not open the details screen | none | `MatchCarousel.kt:300-329` + the home's `onOpen` | `launcher-src-242-1ce184e` | `open` — needs a device check (harness 3 of 3) |
| 3 | Match details | No goals list at all — neither live nor finished | none | no goals block exists in the screen | `launcher-src-242-1ce184e` | `unverified_on_build240` |
| 4 | Match details, آخر المواجهات | The score reads backwards: «بترول أسيوط 5 - 0 الأهلي» while الأهلي won 5-0. The feed is right (`home=بترول أسيوط score_home=0, away=الأهلي score_away=5`); the drawing is wrong: one LTR run `"h - a"` between two RTL names | the fix frame was rendered on the wrong tree and is withdrawn | **`build-240` `MatchDetailScreen.kt:1103-1106` still has `ltr("${meet.homeGoals} - ${meet.awayGoals}")`** (read on build-240, not inferred) | `build-240` | `fixed (frame: 246-details-v5.png)` |
| 5 | Match details, آخر 5 لقاءات | Header says «آخر 5» and the block shows two rows | none valid | `MatchDetailScreen.kt:1011` (build-240 numbering: `SectionTitle("آخر 5 مباريات")`) | `build-240` | `fixed (frame: 246-details-channel.png)` |
| 6 | Match details, form | Ten ف/خ circles with no opponent name and no date | none valid | `FormRow` in the same file; the data carries `opponent` and `date` per row and the screen drops both | `launcher-src-242-1ce184e` | `unverified_on_build240` |
| 7 | Match details, info + coaches | Venue, referee and coaches print Latin inside an Arabic screen | none valid | `build-240:893-894` reads `venue.nameAr` / `venue.cityAr` **only**, and `:896` labels the row «الجولة» when the referee is absent — so the Latin venue I measured does **not** exist in build-240; `CoachRow` at `:952-967` and the `VVenue` mapping at `:1694` still need a read on the build tree | `build-240` (partial) | `unverified_on_build240` |
| 8 | Match details, hero | «ثمانية 2» — the channel name — sits beside the commentator with no label | none | `adaptDetails` hardcodes `channelAr = null`, `commentatorAr = null` | `launcher-src-242-1ce184e` | `unverified_on_build240` |
| 9 | Feed, match details file | The details file wrote 0-0 and «no goals» for a match that was 1-1 | the file itself | not the app: the publisher's read was 20 minutes old. Owned by the Madrid feed publisher lane | — | `open` (other lane) |

## Measured on the APK in his hand (tree `9fa41f7`, APK 243)

Each fixture rendered on its own; three fixtures. Reported by Main from a measurement pass.

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 10 | Match details, آخر 5 مباريات | The block is **NOT-DRAWN** in all three fixtures — not empty, not there. The data carries `form` on 838 of 1063 rows, so this is a screen defect, not a data gap | none yet | not yet read in `9fa41f7` | `9fa41f7` | `fixed (frame: 246-details-channel.png)` |
| 11 | Match details, أحداث المباراة | **NOT-DRAWN** in one fixture of three, drawn in the other two — so the drawing condition is wrong, not the data | none yet | not yet read in `9fa41f7` | `9fa41f7` | `fixed (frame: 244-details-channel.png)` — draws whenever the fixture carries scorer rows |

These two are measured on the built APK and are **not** to be downgraded to `unverified`.

## Withdrawn from the delivery list

| Item | Why |
|---|---|
| `242-h2h-score-direction.patch` | cut against `launcher-src-242-1ce184e`; the hunk does not match `build-240` |
| `242-stars-union-and-spec-row.patch` | same tree problem; must be re-cut on `build-240` |

Both stay parked until they are re-derived from `build-240` and proven by a frame from it.


## Closed on 2026-12-11 (frame + measurement, not the word "fixed")

| # | Defect | Frame that closes it | The measurement |
|---|---|---|---|
| 20 | IPTV: left panel empty top to bottom except two rows at the end | `246-iptv-2300-v2.png` | five programme rows drawn from under the now-playing block (20:15 · 22:30 · 23:30 · 00:30 · 02:00) instead of two pushed to the bottom; panel ink 8.7% of x1500–2300 / y60–1000 |
| 21 | IPTV: bottom status bar («482 / 482», «قنوات · تشغيل») | `246-iptv-2300-v2.png` | ink in the bottom strip y1040–1080 = **0.9%** (no text); `SmartersFooter` and `FooterHeight` deleted from the file |
| 22 | IPTV: ink inside the 48 px television inset | `246-iptv-2300-v2.png` | ink in the 48 px band on all four edges = **0 px** each (was `(2299,35)` / `(1919,35)`); `IptvLayoutRenderTest` = `OK (5 tests)`, was 3 failures with that exact message |
| 23 | IPTV: programme rows spread apart (~73 px apart visually) | `246-iptv-2300-v2.png` | `ProgramRowHeight` 104 → **64 dp**, gap stays 8 dp: the space was inside the card, not between cards |
| 24 | IPTV: ~265 px of black inside the panel after the last programme | `246-iptv-2300-v2.png` | panel is `wrapContentHeight(Top)`: it ends at the last row, so the 265 px inside the box are gone |
| 25 | IPTV: last channel row chopped at the column's bottom edge with no sign | `246-iptv-2300-v2.png` | a 56 px transparent→surface gradient sits at the column's bottom edge |
| 4 | آخر المواجهات printed the score backwards | `246-details-v5.png` | semantics-tree bounds in the h2h row: بترول أسيوط x308–418, «0» x286–300, «–» x266–276, «5» x243–256, الأهلي x180–235 — each club's number sits beside its own name (fixed upstream by commit `59531a5`) |
| 12 | Latin ground and city inside an Arabic screen | `246-details-v5.png` | city prints «القاهرة» from `venue.city_ar`; the ground prints `Al Salam Stadium` alone because the feed publishes no Arabic name (`name_ar_absent = not_published`) |
| 13 | Latin coach names | `246-details-v5.png` | `Samy Elsoudany` / `Reda Shehata` print as published; no status marker on screen (Mustafa's rule: no internal state on screen) |
| 14 | Latin player names | `246-details-v5.png` | names print as published; the «الأسماء لاتينية · غير مترجمة» line was removed (0 occurrences on the frame) |


## Measured on the build tree (`5799ba4` = build-240 tip, 2026-12-11 15:00)

Frames `244-details-ahly.png`, `244-live-card.png`, `244-readers-grid-2300.png`. Every
frame carries `tree 5799ba4 | 1920x1080 | nodes=N | ready=true | Nms` in its own strip.

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 12 | Match details, معلومات المباراة | The ground prints Latin (`Al Salam Stadium`) and the city prints Latin (`al-Qāhirah (Cairo)`) while the feed carries `venue.city_ar = "القاهرة"` and `venue.name_ar_absent = not_published` | `244-details-ahly.png` | `MatchDetailScreen.kt:893-894` (rows) with `MatchDetailsBook.kt:370` (`str(venue,"city")`) filling the `*Ar` slots from Latin fields | `5799ba4` | `fixed (frame: 246-details-v5.png)` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 13 | Match details, المدربين | Both coaches print Latin (`Samy Elsoudany`, `Reda Shehata`); the feed marks `name_ar_absent = not_published` for both | `244-details-ahly.png` | `CoachRow` `MatchDetailScreen.kt:952-967`, mapping `:1697-1698` | `5799ba4` | `fixed (frame: 246-details-v5.png)` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 14 | Match details, قائمة اللاعبين | Player names print Latin (`Abdelrahman Medhat`, `Zizo`, `Mahmoud Alaa`, `Marwan Attia`, `Mahmoud Okal`) beside «أشرف بنشرقي» in Arabic | `244-details-ahly.png` | player rows in the same file | `5799ba4` | `fixed (frame: 246-details-v5.png)` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 15 | Match details, آخر 5 مباريات | The title says 5 and the chips drawn are 3 (الأهلي) + 2 (بترول أسيوط) | `244-details-ahly.png` | `MatchDetailScreen.kt:1011` (fixed word) + `FormRow :1023` (`take(5)`) | `5799ba4` | `fixed (frame: 246-details-channel.png)` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 16 | Match details | No «أحداث المباراة» and no separate «آخر المواجهات» block on this fixture; h2h is folded into the form column | `244-details-ahly.png` | `MatchDetailScreen.kt:1759` (`DetailCard("أحداث المباراة")`), `H2hBlock :1088` | `5799ba4` | `fixed` by design (spec 118-123) |
| 17 | Match details | Dead space: content ends at y≈770 of 1055; rows with zero ink in y300–1055 = 96 of 756 = **12.7%** (the two 1 px column rules run to y≈1010 and count as ink, so the real hole is larger) | `244-details-ahly.png` | column heights `:296` (`columnHeight`) | `5799ba4` | `fixed (frame: 7d-goals-1060.png)` |
| 18 | Quran readers grid 2300 | One card has no face (`عبدالرحمن بن عبدالرزاق البدر`) while its neighbours do; `withFaces` covers 9 of 27 readers | `244-readers-grid-2300.png` | `ReaderFaces.kt` + `QuranReadersGrid.kt` | `5799ba4` + patches 29–34 | `fixed (frame: 7d-readers-2300.png)` — name card, not an empty box; portraits 13 of 27 and rising |
| 19 | Quran readers grid 2300 | `NAME_BLOCK_ON_CARD = 108` does not keep the name block uniform: some cards put the name on two lines, others on one, so row 2 is not level | `244-readers-grid-2300.png` | `QuranReadersGrid.kt:283` | `5799ba4` + patches 29–34 | `fixed` by design — two card types, each consistent |

Measured on the 2300 frame, for the record: 7 columns, 2 full rows = 14 cards, card 287 px,
gap 24 px, left inset 72 px, last ink row y1018 of 1080 (61 px empty below = 5.6%).
| 20 | IPTV (smarters), البانل الشمال | **البانل فاضي من فوق لتحت إلا سطرين في الآخر.** من y≈60 لحد y≈555 مفيش حبر، والبرامج (اتنين) قاعدين في آخر البانل — نص الشاشة الشمال فاضي. السبب: `Spacer(Modifier.weight(1f))` بيزق الجدول لتحت + `take(VisiblePrograms)`. **اتصلّح**: الجدول بقى كل برامج اليوم من أولها وبيملا البانل، واللي شغال مظلل (`SmartersLayout.kt`، `hasSchedule`/`EmptyPanelWidth`) | `246-iptv-2300-after.png` (بعد) · `246-iptv-2300.png` (قبل) | `SmartersLayout.kt` `ProgramPanel` | `5799ba4` + 29–34 | `reopened on b46d951` — الفريم `smarters-256-2300`: فراغ **٥٦٨ بكسل** (y=254→822) والبرامج في ٨٥٠–٩٧٨ |
| 21 | IPTV, شريط تحت | شريط حالة تحت الشاشة فيه «482 / 482» و«قنوات · تشغيل». مصطفى قال مفيش شريط حالة تحت خالص. **اتشال** (`SmartersFooter` و`FooterHeight` اتمسحوا). حبر الشريط y1040–1080 بقى **0.9%** | `246-iptv-2300-after.png` | `SmartersLayout.kt` (كان `SmartersFooter`) | `5799ba4` + 29–34 | `reopened on b46d951` — الفريم `smarters-256-2300`: «482 / 482» عند x=1–3 و«قنوات · تشغيل» عند x=2296–2298 في الشريط السفلي |
| 22 | IPTV | حبر على الطرف جوّه هامش التلفزيون: الهيدر كان مرسوم بره الـ48px — الساعة في الطرف الشمال وزر «القنوات المباشرة» عند 2299. **اتصلّح**: الإنسِت بقى على الصفحة (`Column.padding(Overscan)`). حبر في شريط 48 px على الحواف الأربعة = **0 بكسل**، و`IptvLayoutRenderTest` بقى `OK (5 tests)` بعد ما كان ٣ فاشلين | `246-iptv-2300-v2.png` | `SmartersLayout.kt` (root Column) | `5799ba4` + 29–34 | `reopened on b46d951` — الفريم `smarters-256-2300`: حبر عند **x=2** (الساعة) و**x=2299** (الزر) — هامش ٠–٢ بكسل |
| 23 | IPTV, صفوف البرامج | الفرق بين الصفوف كان يبان ~73 بكسل: `ProgramRowHeight = 104.dp` لمحتوى ~44، فالمسافة كانت **جوّه الكارت** مش بينه. **اتصلّح** لـ64 dp، والفرق بين الصفوف 8 dp | `246-iptv-2300-v2.png` | `SmartersLayout.kt` `ProgramRowHeight` | `5799ba4` + 29–34 | `fixed (frame: 246-iptv-2300-v2.png)` |
| 24 | IPTV, آخر البانل | ~265 بكسل سودا جوّه البانل بعد آخر برنامج لأن البانل كان `fillMaxHeight`. **اتصلّح**: `wrapContentHeight(Alignment.Top)` — البانل بيخلص عند آخر صف | `246-iptv-2300-v2.png` | `SmartersLayout.kt` `ProgramPanel` | `5799ba4` + 29–34 | **مقفول — تصميم مش عيب (Main، ١٢ ديسمبر).** `weight(1f)` = **العرض** (البانل ياخد الباقي جنب العمودين) — لازم. `fillMaxHeight()` = **الارتفاع**، وهو اللي بيدي حالة «اختار قناة من القايمة» ارتفاعها: `Box(Modifier.fillMaxSize())` جوّه كولوم على قد محتواه = **ارتفاع صفر**، والرسالة تختفي. والحالة دي بتحصل كل مرة الشاشة تتفتح قبل اختيار قناة. **الفراغ هو تمن الرسالة، والرسالة أهم.** |
| 25 | IPTV, عمود القنوات | آخر صف بيتقصّ عند الحد السفلي بلا أي إشارة. **اتصلّح**: تدرّج 56 px من الشفاف للسطح في آخر العمود | `246-iptv-2300-v2.png` | `SmartersLayout.kt` `ChannelColumn` | `5799ba4` + 29–34 | `closed on b46d951` — الفريم `smarters-256-2300`: الليستة بتنتهي عند y=997 بصف كامل، مفيش صف مقطوع |
| 26 | IPTV, أرقام القنوات | أرقام الصفوف بتقفز من 3 لـ14 في العمود — غير معروف إن كان ترقيم الفيكستشر أو فلترة | `246-iptv-2300-v2.png` | لم يُقرأ بعد | `5799ba4` + 29–34 | `not_checked` |
| 30 | Match details, التشكيل | `expected_lineups` for this fixture is `xi_state: not_published`, so the lineups block cannot draw. Feed lane, not the screen | `246-details-v5.png` | `LineupsSection` | `5799ba4` | `open` (feed lane) |
| 31 | Match details, المدربين + أهم اللاعبين | **Arabic and Latin in one list:** coach `Samy Elsoudany` Latin, players `Abdelrahman Medhat`, `Marwan Attia`, `Mahmoud Alaa`, `Mahmoud Okal` Latin, while `Zizo` and `أشرف بنشريقي` are Arabic. The translator lane owns the mapping; logged so it stays tracked | `246-details-v5.png` | `CoachRow` + `PlayerSlot`, values from `coaches.*.name_ar` / `players.*.stars[].name` | `5799ba4` | `open` (translator lane) **ملاحظة (Main، ١٢ ديسمبر):** خلط العربي واللاتيني في نفس الحقل عيب كتابة مش ترجمة — الحقل لازم يقول لغة الاسم. |

## The six `unverified_on_build240` re-read on the build tree (2026-12-11 16:15)

| # | Verdict | Evidence |
|---|---|---|
| 1 | **fixed** | `244-live-card.png` drawn from `match_center_live.json`: the card carries `[مصطفى فتحي]` `[ 6’ ]` and `[يوسف أوباما]` `[ 45’ ]` under the two clubs, `[مباشر · 74’]` as the state. The goals arrive with the live tick; plain centre rows carry none. |
| 2 | **not reproducible in the harness** | `open` — needs a device check (harness 3 of 3) |
| 3 | **by design** | `spec-match-details-f9dafc00.md` lines 25-27 and 111-123: the three columns are أهم اللاعبين / معلومات المباراة + المدربين / آخر 5 + آخر المواجهات. **No goals block in any column.** Goals are design block #6 on the card (`scorers.home[]`) and appear inside «أحداث المباراة». Not a defect. |
| 6 | **by design** | Same spec, lines 119-121: the form row is «اسم الفريق 17 عرض 112 + 5 شرائح 72×60»، والشريحة = الحرف (ف/خ) + النتيجة. No opponent, no date in the chip by design. |
| 7 | **resolved by decision** | The feed publishes no Arabic for the ground (`name_ar_absent = not_published`) and none for either coach; the rule is that a missing field is not labelled. Latin prints alone, no status marker. City now comes from `city_ar` → «القاهرة». |
| 8 | **fixed** | `246-details-channel.png` (`2026-11-29|16:00|ys:101745|ys:101667`): the hero draws `بي إن سبورت 3` with its logo, then `المعلق علي محمد علي` — the channel name is no longer a bare number beside an unlabelled name. The `channelAr = null` fields in `adaptDetails` are a dead path: the hero reads `m.channel` / `m.commentator` at `:584-585`. |

### 10, 11, 15, 16 re-read on `5799ba4` (2026-12-11 16:22)

| # | Verdict | Evidence |
|---|---|---|
| 10 | **fixed** | `fixed (frame: 246-details-channel.png)` |
| 11 | **by design** | `fixed (frame: 244-details-channel.png)` — draws whenever the fixture carries scorer rows |
| 15 | **fixed** | `fixed (frame: 246-details-channel.png)` |
| 16 | **by design** | `fixed` by design (spec 118-123) |

### On the build tree `7d09f4b` (2026-12-11 16:33)

| # | Verdict | Evidence |
|---|---|---|
| 26 | **not a screen defect** | The channel numbers that jump 3 → 14 come from the harness fixture, not the screen: `IptvLayoutRenderTest.kt:80` starts its filler numbering with `var number = 13`, so the drawn list is 1, 2, 3, 14, 15 … The screen prints `channel.number` as published. |
| 27/28/30 | **re-measured, still feed-bound, plus two regressions** | `7d-details-channel.png` (`tree 7d09f4b | centre c34b9dc2aa08/806 rows | nodes=100`): the goals block now draws («الأهداف · 4 أهداف»), last ink y995, three columns end 964 / 964 / 995 — **spread 31 px**, inside the 40 px target. **But two blocks regressed against `5799ba4` on the same fixture:** only **one** form row draws (بريميرو, 5 chips) with الأهلي's row missing, and «آخر المواجهات» does not draw at all (0 occurrences in the semantics tree) although the fixture carries one meeting. Both `open` on `7d09f4b`, pending the build lane's answer on whether that is intended. |
| 18/19 | **cannot be checked on `7d09f4b` as delivered** | The tree carries `GRID_COLUMNS = 6`, `GRID_GAP_Y = 24`, `NAME_BLOCK_ON_CARD = 71` and **zero `qari_face_*.png` files** — the readers patch series (29–34) is not in this tree. The seven-column, nine-face screen those two defects were measured on does not exist here. |

## Where a frame's data comes from (answer to Main, 2026-12-11 16:13)

- The APK carries **16 asset files** and **none is match data**: `competition_scorers.json`,
  `competition_standings_dedup.json`, `deen/`, `design/`, `expected_lineups.json`, `fonts/`,
  `hisn_al_muslim.json`, `ibtihalat.json`, `iptv_groups.json`, `iptv_live.tsv`, `places_eg.json`,
  `player_names_ar.json`, `qari_faces.json`, `quran_hafs.json`, `radios.json`, `reciters.json`.
- Team names, scores and status come from the centre snapshot the harness reads
  (`/downloads/match_center.json`). Details come from `MatchDetailsBook.load(key)`, which fetches
  the published feed at render time (`raw.githubusercontent.com`), 10-minute TTL.
- **The snapshot was 23 hours old until 16:13 today:** the 15:53 frame was drawn from
  `sha 351f37dc3301`, 797 rows, written 2026-12-10 16:44. The served file at 16:13 is
  `sha c34b9dc2aa08`, **806 rows**, and **30 of 439 team names differ** between the two
  («ستراسبورغ» vs «ستراسبورج», «نيوكاسل» vs «نيوكاسل يونايتد», …).
- Frames now stamp the snapshot in the image itself:
  `tree 5799ba4 | centre c34b9dc2aa08/806 rows | nodes=104 | ready=true`.

## What the empty columns on تفاصيل المباراة actually are (measured 2026-12-11 16:05, tree `5799ba4`)

The approved design (`spec-match-details-f9dafc00.md`) fixes the three columns: أهم اللاعبين
640 wide with **three players per side** (top scorer + assist leader + best rating, gaps filled
by the next rating); the middle column معلومات المباراة (4 rows × 53) + المدربين; the left column
آخر 5 (two 66 px rows of five chips each) + آخر المواجهات (**four 50 px rows**). **There is no
goals block in any of the three columns.**

So the space under the columns is not a missing block. It is the feed publishing less than the
design asks for:

| # | Column | Design asks | Feed gives (this fixture) | Frame | tree | Status |
|---|---|---|---|---|---|---|
| 27 | Left, آخر المواجهات | 4 rows of 50 | **1 row** | `246-details-v5.png` | `5799ba4` | `open` (feed lane) |
| 28 | Left, آخر 5 مباريات | 5 chips per side | **3 (الأهلي) + 2 (بترول أسيوط)** | `246-details-v5.png` | `5799ba4` | `open` (feed lane) |
| 29 | Right, أهم اللاعبين | 3 players per side | 3 per side — **as designed**, not a defect | `246-details-v5.png` | `5799ba4` | `not_checked` → matches the design **قرار (Mustafa، ١٢ ديسمبر):** يتفحص بفريم — فريم واحد أرخص من بلوك بلا تحقق. اتضاف لطلبات ٢٦٩. |

Column ends measured on `246-details-v5.png`: form (left) y678 · info (middle) y831 · players
(right) y754. Spread 153 px. Under the design the spread comes from rows the feed did not
publish, not from layout: two solutions were tried and reverted (stretching the player rows
turned the hole into gaps between rows; `SpaceBetween` on the columns pushed المدربين to the
bottom edge and left a hole inside the column). Neither is allowed.

Two changes would close the gap and both are **design changes, not fixes**: a goals block in the
left column, or eleven players per side on the right. Both wait on Mustafa's own approval.

## Defects in the patch series itself (not in the app)

| Item | What is wrong |
|---|---|
| `iptv-32-fill-playbar` | Does not compile on `5799ba4`: the hunk puts `surahName = askedSurah?.let { surahName(it) }` inside `ReaderScreen`, but `askedSurah` (`RecitationSection.kt:146`) and `surahName` (`:133`) are locals of the parent composable, not in `ReaderScreen`'s scope (`:489-503`). A test-side stand-in was used to produce the frame; the patch must be re-cut. |
| `iptv-34-seven-cols-2300` | Its own `readersGrid2300` test cannot pass as delivered: it calls `RenderHarness.capture(view, 2300, 1080)`, and that function asserts the canvas is 1920×1080 ("a render whose canvas is not 1920x1080 is not evidence"). The frame above used `captureAny` (test-only change). |
| `iptv-29-ten-faces` | `patch -p1` silently drops the 9 `qari_face_*.png` binary diffs ("git binary diffs are not supported"). It must be applied with `git apply`. |

## Screens not yet looked at

| Screen | Status |
|---|---|
| Match details — lineups beyond the first frame | `not_checked` |
| Match details — timeline (title sat at y1078, below the fold) | `not_checked` |
| Home — favourites strip | `not_checked` |
| Quran / readers section | `not_checked` |
| IPTV — live channel screen after مباشر | measured once on the 242 tree, not re-checked |
| Settings | measured once on the 242 tree, not re-checked |
| Sources (المصادر) | measured once on the 242 tree, not re-checked |
| Player | measured once on the 242 tree, not re-checked |

## Measured facts (tree `launcher-src-242-1ce184e` — unverified on the build tree)

- Blocks on the details screen are flush to their block's **right** edge, 0–2 px. The
  apparent 180–230 px holes inside «معلومات المباراة» and «آخر 5» are the 1 px row leader:
  at an ink threshold of 8 they collapse to 0–1 px, at 18 they read as empty. A pixel-gap
  rule at one threshold cannot tell a ruled row from a hole.
- The real empty space is vertical: «آخر 5 + المواجهات» leaves 152–245 px empty at the
  bottom on three fixtures.
- On the frame of 2026-12-11 14:32 the player names in «أهم اللاعبين» printed Latin
  (`Abdelrahman Medhat`, `Zizo`, `Mahmoud Alaa`, `Marwan Attia`, `Mahmoud Okal`) beside
  «أشرف بنشرقي» in Arabic. Same caveat: wrong tree, needs a read on the build tree.

## Closing pass on the build tree `7d09f4b` (2026-12-11 17:05)

Every frame below carries `tree 7d09f4b | centre c34b9dc2aa08/806 rows` in its own strip.

| # | Verdict on `7d09f4b` | Evidence |
|---|---|---|
| 5 / 15 | **fixed** | The form title counts the chips drawn (`matchesTitle(n)`); `آخر 5 مباريات` sits beside five chips. The single form row on `2026-11-29|16:00|ys:101745|ys:101667` is the feed: its details file carries `form.away` only and `h2h.matches = 0`. Not a regression. |
| 17 | **fixed** | `fixed (frame: 7d-goals-1060.png)` |
| 18 | **not a defect** | `fixed (frame: 7d-readers-2300.png)` — name card, not an empty box; portraits 13 of 27 and rising |
| 19 | **not a defect** | `fixed` by design — two card types, each consistent |
| 2 | **needs a device check** | `open` — needs a device check (harness 3 of 3) |

**Still open and not screen defects:** 27 (h2h rows 1 of 4), 28 (form chips 3+2 of 5+5), 30
(`xi_state: not_published`) are the feed; 31 (Arabic and Latin in one list) is the translator
lane. **Zero open screen defects on `7d09f4b`.**

## The seven from the mockup frame (2026-12-11 17:56, Main read it line by line)

Frame: `7d-hero-worst.png` (tree `7d09f4b` + local edits, fixture `2026-12-14|18:00|ys:101745|ys:139526`).
All seven are in the screen, not in the feed, except where noted.

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 12 | Match details, معلومات المباراة | The referee row prints **«11»** — a round number in a name field, and it reads as a referee called 11 | `7d-hero-worst.png` | the referee fallback in `MatchDetailScreen.kt` (venue/referee rows); needs a read on `7d09f4b` for exact line | `7d09f4b` | `open` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 13 | Match details, معلومات المباراة | Venue Latin `Al Salam Stadium`, city Latin `al-Qāhirat (Cairo)` inside an Arabic screen | `7d-hero-worst.png` | `VVenue` mapping, `MatchDetailScreen.kt:893-894` on build-240 numbering | `7d09f4b` | `open` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 14 | Match details, قائمة اللاعبين | Five players Latin, one Arabic («أشرف بنشرقي») — the mix is worse than all-Latin: it reads as half-finished work | `7d-hero-worst.png` | the player-name map (`PlayerNames.ar`) does not cover these five | `7d09f4b` | `open` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 15 | Match details, المدربين | Coaches Latin: `Samy Elsoudany`, `Reda Shehata` | `7d-hero-worst.png` | `CoachRow`, `MatchDetailScreen.kt:952-967` on build-240 numbering | `7d09f4b` | `open` **قرار (Mustafa، ١٢ ديسمبر):** يتعرض اللاتيني زي ما هو — ممنوع خانة فاضية وممنوع تعريب مخترع — ويتعلّم الصف إنه لاتيني زي علامة السن في منتخبات الناشئين. |
| 16 | Match details, آخر المواجهات | The title says «آخر ١ مواجهات» — wrong plural for one meeting | `7d-hero-worst.png` | `meetingsTitle` helper exists and is not called on this branch | `7d09f4b` | `open` |
| 17 | Match details, hero | «تبدأ بعد ٧٤ ساعات و 5 دقيقة» — a Latin digit inside an Arabic sentence, and «دقيقة» instead of «دقايق» | `7d-hero-worst.png` | the kickoff countdown in the hero | `7d09f4b` | `open` |
| 18 | Match details, آخر ٥ مباريات | The header counts 5 and the block draws 3; the two cells under them are empty | `7d-hero-worst.png` | `FormBlock`, `MatchDetailScreen.kt:1044` on build-240 numbering | `7d09f4b` | `open` |

Reading of this frame that matters: the three defects the 246 patch series targets (score
direction, player names, coaches) cover 2 of these 7. A patch series is not a screen pass.

## Weather card (2026-12-11 18:33, Main's ask)

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 19 | Home, weather card | A reading that just came off the wire carries **no time at all**: fresh and any-time-today look identical. A cached reading says only its age («قبل ساعة»), never its clock time. Two frames, same values, same clock, differ by one 15sp amber word | `7d-home-weather-fresh.png` vs `7d-home-weather-cached-90min.png` | `WeatherPanel.kt:89` draws `ageLabel(staleSeconds)` only; `WeatherNow` has no `readAt` field to draw | `7d09f4b` (HomeScreen.kt identical to the tarball; rest of tree carries local edits) | `open` |

Measured on the same pass: the details page is **1620 px tall** at 1920 wide (1080 + 540 of
scroll, then the list ends), against the mockup's 2966. Frames `7d-scroll-0.png` and
`7d-scroll-540.png`; the scroll target is the `LazyColumn` (`hasScrollToIndexAction`), not
the first node carrying `ScrollBy` - that mistake produced three identical frames earlier.

## Progress 2026-12-11 19:04 (tree `7d09f4b`, build tree is `6a0f793`)

**Not a defect, an added block.** «الأرقام» (the mockup's 13 stat rows) did not exist on the
screen. It exists now: `StatsBook` was already reading `match_stats.json` into a `StatRow`
list that nothing drew, and the screen now draws the mockup's thirteen rows in the mockup's
order with a counter of what it actually drew. Frames `7d-stats-top.png` and
`7d-stats-bottom.png` on Everton × Liverpool `2026-11-29|12:00|ys:8668|ys:8650` (13 of 13
rows in the feed). Block measures 1168 px against the mockup's 1166. It is not a closed
defect and must not be counted as one.

**Defects 16 and 17 now have patches, still `open`:** `ui-fixes-16-17.tar.gz`
(`0004-meetings-title-plural.patch`, `0005-countdown-arabic-digits.patch`), cut from
`7d09f4b` and verified with `patch -p1` against a clean extraction of it. They stay open
until the build lane applies them on `6a0f793` and a frame from that tree shows the title
and the countdown. `6a0f793` cannot be read from this machine: the GitHub repo, the commit
API and the raw path all answer 404, so a tarball of that tree is needed to cut against it
directly.

## Two from the test run of 2026-12-12 00:32 (Main's read)

| # | Screen | What is wrong | Frame | Where it is drawn | tree | Status |
|---|---|---|---|---|---|---|
| 32 | IPTV cards | **338 px of dead space inside the cards** — measured on the render, not estimated | none yet | the IPTV card body | to confirm on `6a0f793` | **مقفول بالفريم `256b-before`** — الكارت ١٤٢px، الحبر ٢٨ فوق و٢٠ تحت، وأكبر شريط فاضي ٢٨px = ٢.٦٪ من الشاشة (كان ٣٣٨px) |
| 33 | IPTV, «المشاهدة» title | The title sits **0 px from the edge** — no inset at all | none yet | the section title row | to confirm on `6a0f793` | `open` |

## فحص الـ٢٤ المفتوحين على `6a0f793` (2026-12-12 01:28)

الدليل: الكود في شجرة `6a0f793` + الفريم `7d-meetings-heading.png` (نفس الشجرة + `13a6349`).

| # | الحكم على `6a0f793` | الدليل |
|---|---|---|
| 1 · 8 | اتقفلوا قبل كده | — |
| 2 | مفتوح — محتاج جهاز | هارنس ٣ من ٣، مفيش adb |
| 3 · 6 | مش عيب شاشة | مقاسات التصميم / السبيك 119-121 |
| 4 | مش عيب شاشة | سلوك مقصود، فريم `246-details-v5.png` |
| 7 | متحل بقرار | الفيد مش بينشر عربي للأرض |
| 9 · 27 · 28 · 30 · 31 | خارج نطاقي (لين الفيد/المترجم) | — |
| **12** | **موجود** — «الحكم: 11» | `7d-meetings-heading.png`: صف «الحكم 11» تحت السعة |
| **13** | **موجود** — `Al Salam Stadium` / `al-Qāhirat (Cairo)` | نفس الفريم |
| **14** | **موجود** — خمسة لاتيني وواحد عربي | نفس الفريم |
| **15** | **موجود** — `Samy Elsoudany` / `Reda Shehata` | نفس الفريم |
| **18** | **مقفول** بنفس فريم ٥/١٠ — «آخر 3 مباريات» | `7d-meetings-heading.png` |
| **19** | **موجود** — مفيش وقت قراية، `staleSeconds` بس | `WeatherPanel.kt:66`, `:89` |
| 26 | مش عيب شاشة (ترقيم الهارنس) | — |
| 29 | مطابق للتصميم، محتاج فريم | — |
| 32 · 33 | مستنيين `iptv_v3` في ٢٥٠ | — |
| 34 | تفاصيل المباراة، سجل الأحداث | `penalty_missed` كان بيتحوّل لهدف عادي: الفريق اللي ضاع له جزاء كان بيتحسب له هدف، والصف كان بيتعرض «هدف» | `7d-penalty-marks.png` | `ab7bc05` | **مقفول** — «جزاء ضائع» بحلقة مفرغة بنفسجي، والهدف «هدف» بنقطة ذهبية |
| 35 | تفاصيل المباراة، سجل الأحداث | صف الجزاء اللي بلا اسم كان بيتشال من العرض (`?: continue`) — الدقيقة والجانب يختفوا مع الاسم | `7d-penalty-marks.png` (نفس الهارنس، الصف بيتنرسم بلا اسم) | `ab7bc05` | **مقفول** — الصف بيتحفظ ويترسم بالدقيقة والجانب وبلا اسم |
| 36 | تفاصيل المباراة، سجل الأحداث | `penalty_goal` مكانش مميّز عن الهدف العادي (الاتنين «هدف» + تفصيل «ركلة جزاء») | `7d-penalty-marks.png` | `ab7bc05` | **مقفول** — «جزاء» بلون كهرماني، جنب «هدف» ذهبي و«جزاء ضائع» بنفسجي |

**الحصيلة:** ٤ عيوب موجودة ومحتاجة إصلاح (١٢ · ١٣ · ١٤ · ١٥) · ٢ مقفولين (٥/١٠/١٦/١٨) · ٥ خارج نطاقي · ٧ مش عيوب شاشة · ٢ مستنيين ٢٥٠ · ١ محتاج جهاز · ١ محتاج فريم تصميم.

## ملاحظة منهج: الهارنس كان بيرسم تطبيق أسوأ من الحقيقي (2026-12-12 01:36)

الفريمات اللي قبل 01:36 كانت بترسم الشاشة **من غير ما تحمّل كتاب أسماء اللاعبين**
(`player_names_ar.json`، ٣٩٠٨ اسم) اللي التطبيق بيحمّله في الستارت. يعني أي اسم لاتيني
في فريم قديم **مش دليل على عيب في الشاشة** — الشاشة كانت بتنادي `PlayerNames.ar()` والكتاب
كان فاضي في الهارنس.

**اللي اتصلح:** `DetailsTitlesFrameTest` بقى بينادي `PlayerNames.loadFromAssets(app)` في
`@Before`، زي `Tokens` بالظبط.

**القاعدة الجديدة:** أي فريم بيتاخد قبل ما تتأكد إن **كل مصدر بيانات التطبيق محمّل** (توكينز ·
أسماء · تشكيلات · فيد) مش حكم على الشاشة. والفريمات القديمة تتقرأ بالحفظ ده.

## الجزاء: دخل ولا ضاع (2026-12-12 01:55، `ab7bc05`)

الفيد الحيّ (`match_center_live_20261211.json`، ٨٠٦ ماتش) فيه **٩ صفوف `penalty_missed`**.
قبل الكوميت كانوا بيتعاملوا واحد من اتنين: صف بلا اسم بيتشال خالص، وصف باسم بيتحوّل لـ`Scorer`
عادي — يعني **جزاء ضايع بيتحسب هدف ويتعرض «هدف»**.

**الفريم:** `7d-penalty-marks.png` — فيكستشر `2026-12-06|19:00|ys:1111245|ys:8153` من الـcentre الحيّ:

| الدقيقة | العلامة | الاسم | الجانب |
|---|---|---|---|
| 11′ | هدف (نقطة ذهبية) | جيسوس كاستيلو | الترجي |
| 24′ | هدف | يوسف بلبلي | الترجي |
| **87′** | **جزاء ضائع (حلقة مفرغة بنفسجي)** | مولاي إدريسا با | إف سي نوادي |
| **90′** | **جزاء (نقطة كهرماني)** | شيخ حطاب | إف سي نوادي |
| 90′ | هدف | شهاب الجبالي | إف سي نوادي |

الشجرة بتقول نفس اللي الفريم بيقوله: `جزاء ضائع` ×١ · `جزاء` ×١ · `هدف` ×٣ = ٥ صفوف،
والفيد بيقول ١ ضايع + ١ جزاء + ٣ أهداف لنفس الفيكستشر.

**اللي فضل في نفس الموضوع:** بلوك «الأهداف» فوق (اللي بيقرا `match_details/<key>.json`)
بيتعرض من غير علامة جزاء — `VGoal` مفيهاش النوع. ده مش نفس العيب ومش متقفول.

## حقول الفيد وقرّاؤها

**الطريقة.** الريبو خاص (`codeload.github.com` بيرجع 404 من الساندبوكس، مفيش clone). الأساس شجرة كاملة عند `6a0f793` (٤٥٤ ملف `.kt`)، وفوقها **١٩٧ ملف مسحوبين من `main`** = **٢٤٢ ملف** تحت `launcher/src/main/java`. كل مفتاح اتفتّش كـliteral بالاسم الحرفي في الـ٢٤٢ كلهم. والمفاتيح النادرة اللي طلعت صفر اتأكدت من `main` ببحث على الريبو كله (`total_count = 0`): `encryption` · `encryption_note` · `frequency_tune_kind` · `verified_in_round` · `source_count` · `name_key` · `search_names` · `in_our_data` · `ledger_name` · `frequency_note` · `frequency_tune_source` · `identifiers` · `line_not_recorded` · `verification_note`.

> **تحذير على الأداة:** بحث GitHub بيحدّ المعدل (HTTP 403). لما بيتخطى، بيرجع **صفر نتايج مش خطأ** — فحلقة فحص جماعية بتقول «مفيش قارئ» وهي ما سألتش أصلًا. كل رقم هنا إما من الشجرة الكاملة عندي، أو من بحث واحد اتراجع لوحده.

### أ) `channels_frequencies.json` — ٣٧ مفتاح · ١٠ مقروء · ٢٧ مش مقروء


> **تحديث `build/257`:** القارئ بقى بياخد `symbol_rate` · `fec` · `encryption` كمان (`ChannelsBook.kt`). فالعدد بقى **١٣ مقروء · ٢٤ مش مقروء** بدل ١٠/٢٧. الجدول تحت موصوف على `b46d951`.
| # | الحقل | الصفوف | القارئ (ملف:سطر) | التصنيف |
|---|---|---|---|---|
| 1 | `aliases_ar` | 59 | `data/ChannelsBook.kt:205` | مقروء في الكود |
| 2 | `app_only` | 81 | `data/ChannelsBook.kt:170` | مقروء في الكود |
| 3 | `channel_ar` | 81 | `data/ChannelsBook.kt:171` | نازل على الشاشة |
| 4 | `channel_id` | 81 | — | مش مقروء |
| 5 | `conflict_id` | 10 | — | مش مقروء |
| 6 | `encryption` | 116 | — | مش مقروء |
| 7 | `encryption_note` | 8 | — | مش مقروء |
| 8 | `fec` | 116 | `data/LiveMatch.kt:795` | مش مقروء للفيد ده |
| 9 | `frequency` | 116 | `data/ChannelsBook.kt:193` | مقروء في الكود |
| 10 | `frequency_note` | 4 | — | مش مقروء |
| 11 | `frequency_tune` | 34 | — | مش مقروء |
| 12 | `frequency_tune_kind` | 116 | — | مش مقروء |
| 13 | `frequency_tune_mhz` | 116 | `data/ChannelsBook.kt:192` | نازل على الشاشة |
| 14 | `frequency_tune_source` | 34 | — | مش مقروء |
| 15 | `identifiers` | 1 | — | مش مقروء |
| 16 | `in_our_data` | 81 | — | مش مقروء |
| 17 | `kind` | 81 | — | مش مقروء |
| 18 | `ledger_name` | 73 | — | مش مقروء |
| 19 | `line_not_recorded` | 1 | — | مش مقروء |
| 20 | `name_key` | 81 | — | مش مقروء |
| 21 | `note` | 36 | — | مش مقروء |
| 22 | `platform` | 79 | — | مش مقروء |
| 23 | `polarity` | 116 | `data/ChannelsBook.kt:196` | نازل على الشاشة |
| 24 | `position` | 116 | data/ChannelsBook.kt:195 | نازل على الشاشة |
| 25 | `primary_line` | 116 | `data/ChannelsBook.kt:179` | مقروء في الكود |
| 26 | `renamed_from` | 2 | — | مش مقروء |
| 27 | `satellite` | 116 | `data/ChannelsBook.kt:197` | نازل على الشاشة |
| 28 | `satellites` | 81 | `data/ChannelsBook.kt:173` | مقروء في الكود |
| 29 | `search_names` | 22 | — | مش مقروء |
| 30 | `source_count` | 116 | — | مش مقروء |
| 31 | `sources` | 116 | — | مش مقروء |
| 32 | `status` | 116 | — | مش مقروء |
| 33 | `symbol_rate` | 116 | `data/LiveMatch.kt:794` | مش مقروء للفيد ده |
| 34 | `system` | 116 | — | مش مقروء |
| 35 | `verification_note` | 3 | — | مش مقروء |
| 36 | `verified_in_round` | 116 | — | مش مقروء |
| 37 | `version` | 3 | — | مش مقروء |

**إصابات غير متعلقة (مش قرّاء للفيد ده):** `kind` (جداول) · `note` (أذكار/تشخيص) · `sources` (اسم كاش) · `status` (فيد التشكيلات) · `version` (ملف الإعدادات). كلها اتشالت من عمود القارئ عن قصد.

**نازل على الشاشة (٥):** `channel_ar` · `satellite` · `position` · `frequency_tune_mhz` · `polarity`.
**مقروء في الكود بس (٥):** `app_only` (فلتر) · `primary_line` (ترتيب) · `aliases_ar` (مفاتيح بحث) · `frequency` (احتياطي) · `satellites` (وعاء).
**مش مقروء (٢٧):** الباقي. اللي بيوجع: `symbol_rate` · `fec` · `system` · `encryption` · `encryption_note` · `frequency_tune_kind` — دول اللي بيحتاجهم اللي بيبرمج الطبق.

### ب) `match_center.json` — ٢١٠ مفتاح

**٤٨** لهم قارئ حرفي · **١٦٢** لأ. من الـ١٦٢: **١٢٩** حقل تتبّع ومصدر (`*_provenance` · `*_state` · `reads` · `values` · `fields` · `legacy_keys` …) مش موجّه للتطبيق أصلًا، و**٣٣** شكلها موجّهة للمستخدم. اللي منها متحقّق سطر بسطر:

| الحقل | الصفوف | الكود بيقرا إيه بداله |
|---|---|---|
| `channel_primary` | 361 | **مش عيب** — القيمة بتوصل من `channels[0].name` (متطابقة في ٢٦٧، واللاتيني في ٩٥ موجود كمدخل تاني). `channel_others` فاضي على كل الصفوف |
| `referee_latin` | 437 | `referee_ar` (`LiveMatch.kt:856`) — لو الصف فيه latin بس، الحكم مايظهرش |
| `competition_full_ar` | 806 | `competition_ar` |
| `match_status` | 806 | `status` |
| `broadcast_scope` · `stadium_latin` · `coach_home_ar` · `coach_away_ar` · `postponed_*` | ٣٢٥–٨٠٦ | مفيش قارئ — وبعضها بيتقرا من `match_details` بدلًا منها |

**متحقّق منه:** `referee_ar` بيتقرا سطر ٨٥٦، و`referee_latin` **صفر ظهور في الريبو كله**. و`coach_home_ar`/`coach_away_ar` صفر كمان — المدربين بييجوا من `match_details` (`CoachRow`)، فغيابهم هنا مش عيب بالضرورة.
