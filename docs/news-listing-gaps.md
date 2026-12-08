# The listing-family queue

Owner 2026-12-07 (parent): the TV-guide family keeps arriving in new costumes, one item a cycle. Shipping a
patch per costume costs a round trip per line, so they queue here instead:

- **A single item that pollutes the strip badly ships immediately.**
- **A single item a cycle joins this list** and ships as one patch when the list has three entries, or when a
  day has passed, whichever comes first.

Each entry carries its measured rate and its proposed guard, so the next person sees what is queued and why
each one waited. Add the entry before writing the rule; the number is the reason it waits.

## Shipped

| Date | Shape | Example | Measured rate | Guard | Shipped in |
|---|---|---|---|---|---|
| 2026-12-07 | next-match card | «المباراة القادمة: 𝐍𝐄𝐗𝐓 𝐌𝐀𝐓𝐂𝐇 أرسنال ريال مدريد» | 1 of 20 and 1 of 19 posts on two Real Madrid channels, 0 on Madrid50k and Ahly_News72 — 2 items a cycle | a title that *begins* with «المباراة القادمة» / «المباراه القادمه» is a listing | v7 |
| 2026-12-07 | broadcast schedule below the first line | «دوري أبطال أوروبا الجولة (6)» whose post says «جدول البث» on line 5 | 1 of 16 posts on OWSR_3 | raw-line markers: جدول البث، جدول بث، جدول القنوات، مواعيد البث، مواعيد بث، ترددات القنوات | v8 |
| 2026-12-08 | long quote lead | «عصام عبد الفتاح، رئيس لجنة الحكام: محاول إعداد محمود وفا نفسيًا» | 9 lines in one cycle; it held position 1 in three builds running | a lead of up to 60 characters counts as a quote when it names a role (مدرب، رئيس، لاعب، حكم...) and is not already two headlines («..» excludes it) | v15 |
| 2026-12-08 | fixture line with no round named | «اليوم يلعب برشلونة دوري أبطال أوروبا، مرحلة الدوري 6، مانشستر سيتي» | 1 item a cycle, 1 desk (magicoo3) | a title carrying «اليوم يلعب» is a listing | v15 |
| 2026-12-08 | a desk's own index of stories | «ملف يلا كورة.. أزمات الزمالك المالية.. تحركات الأهلي الشتوية.. وعرض المريخ» | 1 item a cycle, 1 desk (yallakora), and it took position 1 | a title that opens with «ملف» and carries two or more «..» is a listing | v15 |
| 2026-12-08 | fixture card carried by two desks | «مباراة فريقي سوانزي سيتي و بولتون واندررز في بطولة الدوري الإنجليزي، الدرجة الأولى، الأسبوع 20» | 1 item, and the corroboration bonus from the new ranking lifted it to position 1 | a title saying «مباراة فريقي» that also says «الأسبوع» or «الجولة» is a listing; plus the ranking refuses a head slot to any line that reads as a listing | v13 |
| 2026-12-08 | channel card boilerplate | «حساب النادي عبرَ: المباراة القادمة.» | 1 item a cycle, 1 desk (RealMadRIdArabic18) | «حساب النادي عبر» is boilerplate, the way «جدول البث» was - a title carrying it is a card | v13 |
| 2026-12-08 | standings card, five at once | «ترتيب الاسباني بعد الجولة: 15»، «جدول ترتيب الدوري الإسباني بعد نهاية الجولة الـ15» | 5 items across 4 desks in one cycle (d_s29 ×2، yallakora، sport_news_6، youm7_sport); 1 was on the served strip when the owner opened the app, the other 4 had aged past the 6-hour window | a title that begins with «ترتيب» / «جدول ترتيب» and carries «بعد الجولة» / «بعد نهاية» is a listing | v10 - shipped immediately: the owner saw it on his own screen, so it was polluting, not queuing |
| 2026-12-07 | round fixtures list | «إليكم مُباريات الجولة ال 10 من بطولة الدوري المصري.» | 1 item a cycle, 1 desk (Offsideahdaff); 1 of 16 on OWSR_3 already caught by `watch` | «مباريات الجولة / الدور / الأسبوع» is a listing **unless** the title carries a results word: نتائج، أهداف، اهداف، ملخص، ترتيب | v9 |

## Queued

| Date seen | Shape | Example | Measured rate | Proposed guard | Status |
|---|---|---|---|---|---|
| 2026-12-07 | bare competition line, no story, no broadcast word | «دوري أبطال أوروبا الجولة (6)» with nothing else | 1 item a cycle, 1 desk | rejected by the owner: a headline with no verb can still be a real round-up | not doing it |

## Not a listing rule: the length cap

The owner's "the ticker cuts off suddenly" is not a listing shape, but it belongs here because it is the other
thing the strip says about a post. The strip draws one line and does not ellipsize, so a 269-character channel
quote ended mid-word. `TITLE_MAX = 120` cuts at a word boundary and appends «…», so a cut line looks cut. It is
not a filter: nothing is dropped, and the full text stays in the post the item links to.

## Also not a listing rule: the empty bracket

Owner 2026-12-08 (parent): "after the Latin strip, remove an empty bracket pair together with the dangling word
before it. That's not a judgement call, it's a rendering bug." The Latin strip takes the English token out of
«عبرَ ال [X]» and leaves the bracket holding nothing, so the line reads as a hole on the strip. Measured on the
served file: 3 lines, from RealMadRIdArabic18 and mercato077 - «حساب النادي عبرَ ال [ ]: المباراة القادمة.»,
«رودري [ ]: لاعب الوسط المحوري...». `drop_empty_brackets` removes the pair and the «ال»/connector it hung on.

## The ranking (v13)

Owner 2026-12-08 (parent): "the strip takes whatever is in news.json in order. He wants it to choose." Three rules,
and only three - the owner's own numbers, not a taste model:

- **a.** at most 2 lines from any one desk in the first 12
- **b.** a story two or more desks carry outranks a single-desk item of the same hour
- **c.** a «Name:» line is never in the first 5, and no more than 15% of the file

Relevance weighting is deliberately absent: that is the owner's taste to set, not ours to guess.

## Why the guard words matter

Every rule above is a marker, not a shape guess. The two times a shape was proposed — "no verb" and "only a
competition and a round" — the owner refused it, because a real round-up can look like a card and the cost of
keeping one junk item is lower than the cost of dropping one real story. When a new costume appears, look for
the word the card says about itself: «جدول البث», «المباراة القادمة», «إليكم مباريات». That word is the rule.
