# What the follow filter decides for every competition string in the centre

A snapshot, not a live contract. Owner 2026-12-08 (parent): the filter hides a competition he follows by
comparing the centre's string with his list, and a hidden competition is invisible on screen with nothing to
say why. This is the answer for every string the centre carried on 2026-12-08, one line each, so the next
reader reads a decision instead of re-deriving one.

Provenance: a `build_match_center.py --no-network` build of the tree at 993e18c4 with the day layer merged
(496 -> 827 rows in match_channels, 826 in the centre), 826 rows, 74 distinct competition strings.

Regenerate with `python3 scripts/resolve_competition_strings.py --centre match_center.json`, which prints the
same table and, with `--write`, records it in `data/competition_alias_table.json` under `fold_resolutions`.

`(hidden)` means the row is not on his screen: either his list does not carry the competition, or the table
hides it on purpose. `the table hides this string on purpose` is a decision, not a miss.

```
rows  competition string                           resolves to                how
42    الدوري الإنجليزي                             الدوري الإنجليزي           exact entry
38    الدوري المصري                                دوري ORA                   exact entry
36    دوري الدرجة الأولى الإنجليزي                 تشامبيون شيب               exact entry
34    كأس ملك إسبانيا                              كأس ملك إسبانيا            exact entry
33    الدوري الإسباني                              الدوري الإسباني            exact entry
29    كأس العالم تحت 17 سنة                        كأس العالم تحت 17 سنة      exact entry
26    الدوري الإيطالي                              الدوري الإيطالي            exact entry
22    الدوري الهولندي                              (hidden)                   the table hides this string on purpose
21    الدوري الألماني                              الدوري الألماني            exact entry
21    الدوري السعودي                               دوري روشن السعودي          exact entry
21    الدوري الفرنسي                               الدوري الفرنسي             exact entry
21    دوري أبطال أوروبا                            دوري أبطال أوروبا          exact entry
21    دوري الدرجة الأولى السعودي                   (hidden)                   the table hides this string on purpose
20    دوري الدرجة الثانية المصري                   (hidden)                   the table hides this string on purpose
20    كأس الاتحاد الإنجليزي                        كأس الاتحاد الإنجليزي      exact entry
18    الدوري الأوروبي                              الدوري الأوروبي            exact entry
18    الدوري العراقي                               (hidden)                   the table hides this string on purpose
18    دوري المؤتمر الأوروبي                        دوري المؤتمر الأوروبي      exact entry
16    دوري أبطال آسيا 2                            دوري أبطال آسيا 2          exact entry
16    دوري أبطال آسيا للنخبة                       دوري أبطال آسيا للنخبة     exact entry
15    الدوري الكويتي                               (hidden)                   the table hides this string on purpose
14    الدوري البرتغالي الممتاز                     (hidden)                   the table hides this string on purpose
14    الدوري السوري الممتاز                        (hidden)                   the table hides this string on purpose
14    كأس الكونفيدرالية                            كأس الكونفيدرالية          exact entry
13    الدوري الليبي                                (hidden)                   the table hides this string on purpose
12    الدوري المغربي                               (hidden)                   the table hides this string on purpose
12    الدوري النمساوي                              (hidden)                   the table hides this string on purpose
11    الدوري الإسكتلندي الممتاز                    (hidden)                   the table hides this string on purpose
11    دوري أبطال أفريقيا                           دوري أبطال أفريقيا         exact entry
10    الدوري البولندي الممتاز                      (hidden)                   the table hides this string on purpose
10    الدوري التركي الممتاز                        (hidden)                   the table hides this string on purpose
10    الدوري العراقي الدرجة الأولى                 (hidden)                   the table hides this string on purpose
10    الدوري النرويجي الممتاز                      (hidden)                   the table hides this string on purpose
10    الدوري الياباني الممتاز                      (hidden)                   the table hides this string on purpose
10    الدوري اليوناني                              (hidden)                   the table hides this string on purpose
9     الدوري الإماراتي                             (hidden)                   the table hides this string on purpose
9     الدوري البلجيكي                              (hidden)                   the table hides this string on purpose
9     الدوري التركي                                (hidden)                   the table hides this string on purpose
9     الدوري السويسري                              (hidden)                   the table hides this string on purpose
9     الرابطة التونسية المحترفة                    (hidden)                   the table hides this string on purpose
9     كأس الرابطة المصرية                          كأس الرابطة المصرية        exact entry
8     دوري الدرجة الأولى التشيكي                   (hidden)                   the table hides this string on purpose
8     كأس ألمانيا                                  كأس ألمانيا                exact entry
7     الرابطة المحترفة الجزائرية الأولى            (hidden)                   the table hides this string on purpose
6     الدوري البحريني الممتاز                      (hidden)                   the table hides this string on purpose
6     الدوري الكرواتي الممتاز                      (hidden)                   the table hides this string on purpose
6     دوري أبطال الخليج                            (hidden)                   the table hides this string on purpose
5     الدوري الأردني للمحترفين                     (hidden)                   the table hides this string on purpose
5     الدوري البرتغالي                             (hidden)                   the table hides this string on purpose
5     الدوري السوداني الممتاز                      (hidden)                   the table hides this string on purpose
5     الدوري القطري                                (hidden)                   the table hides this string on purpose
4     البطولة المغربية الاحترافية إنوي             (hidden)                   the table hides this string on purpose
4     الدوري الأمريكي لكرة القدم                   (hidden)                   the table hides this string on purpose
4     دوري المحترفين العماني                       (hidden)                   the table hides this string on purpose
4     كأس إيطاليا                                  كأس إيطاليا                exact entry
3     الدوري الإيراني                              (hidden)                   the table hides this string on purpose
3     دوري جنوب إفريقيا الممتاز                    (hidden)                   the table hides this string on purpose
3     كأس الكونفدرالية الإفريقية                   كأس الكونفيدرالية          exact entry
2     الدوري البحريني                              (hidden)                   the table hides this string on purpose
2     الدوري المكسيكي الممتاز                      (hidden)                   the table hides this string on purpose
2     كأس السوبر العراقي                           (hidden)                   the table hides this string on purpose
1     الدوري الأمريكي                              (hidden)                   the table hides this string on purpose
1     الدوري البرازيلي                             (hidden)                   the table hides this string on purpose
1     الرابطة الجزائرية المحترفة لكرة القدم        (hidden)                   the table hides this string on purpose
1     دوري الدرجة الأولى الأرجنتيني                (hidden)                   the table hides this string on purpose
1     دوري السوبر الدنماركي                        (hidden)                   the table hides this string on purpose
1     كأس الأرجنتين                                (hidden)                   the table hides this string on purpose
1     كأس الإنتركونتيننتال للأندية                 (hidden)                   the table hides this string on purpose
1     كأس البرازيل                                 (hidden)                   the table hides this string on purpose
1     كأس الرابطة الإنجليزية                       كأس الرابطة الإنجليزية     exact entry
1     كأس السوبر الإماراتي                         (hidden)                   the table hides this string on purpose
1     كأس العالم تحت 17                            كأس العالم تحت 17 سنة      exact entry
1     كأس قطر                                      (hidden)                   the table hides this string on purpose
1     مباراة ودية                                  مباراة ودية                exact on his list

462 rows followed, 364 hidden
```
