# An Arabic name is written only from an Arabic source that prints it

Owner rule, stated 2026-12-12 and restated 2026-12-14 (parent):

> الاسم العربي بيتكتب **بس** من مصدر عربي بيطبعه. مفيش نقل حروف، مفيش تخمين. والحقل الفاضي بيقول ليه فاضي.

Three things follow, and they are checked in code, not only here.

**1. No transliteration, ever.** A name built by rewriting Latin letters into Arabic is a guess wearing the
clothes of a source. «Matteo Marchetti» is a name; «ماتيو ماركيتي» is somebody's guess at how to spell it, and a
wrong guess in Arabic is worse than the correct Latin, because the Latin cannot be wrong and the Arabic looks
printed. `data/referee_names_ar.json` keeps the transliterated spellings it already had, marked
`name_ar_source: "transliteration"`, and nothing publishes them: `apply_curated_referee_ar` in
`scripts/build_match_center.py` writes only an entry whose `name_ar_source` is `source`.

**2. A Latin name stays Latin, and the row says why.** Where a source names the referee only in Latin, the Arabic
cell stays empty and `referee_ar_absent_reason` is `arabic_name_not_published` - never `no_source` (the source was
read and it named the man) and never `not_appointed_yet` (which claims a fact about the appointment that one
page's silence cannot support). Measured 2026-12-14: the 365scores Arabic game page prints Italian referees in
Latin (`Matteo Marchetti`, `L. Pairetto`) even with `langId=27`, so for those fixtures no Arabic source exists
yet and the honest cell is empty with a reason.

**3. Every published name carries the page and the read time behind it.** A name with no source URL and no read
time is not a name this repo publishes; `referee_witnessed` is the check. The two source-stated lanes are:

| lane | source | record | applied by |
| --- | --- | --- | --- |
| ysscores | `https://www.ysscores.com/ar/match/<id>/x` | `channel_ys_layer.json` | `apply_ys_page_referee` |
| youm7 | `https://www.youm7.com/Section/أخبار-الرياضة/298/<page>` | `data/youm7_referee_crews.json` | `scripts/read_youm7_referee_crews.py` writes it, `scripts/apply_efa_referee_crews.py` applies it |
| Egyptian FA (reference only) | `https://www.efa.eg/ar/الأخبار/` | `data/efa_referee_crews.json` | nothing fetches it |

The FA's page answers 403 to a script (Cloudflare, on the article, `/wp-json`, `/feed`, `/sitemap`, with a browser
user agent, and through a rendering proxy - measured 2026-12-14). Passing that check is not something this repo
does, so the FA's record is a one-off reference and the live lane reads youm7, which answers 200 to a plain client,
prints the appointment in Arabic, and names the fixture in the same sentence as the referee.
