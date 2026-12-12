# Arabic name comparisons: what must stay literal

This is the audit of the nine reporting and validation sites in the original
14-site review. It is not a count of every Arabic comparison. File and expression
anchors refer to the snapshot at `5362b1fd`.

| Site | What the comparison protects | Change policy |
|---|---|---|
| `pipeline/kickmap.py`, `live_home_ar` / `live_away_ar` | A second source's spelling, after the fixture has already been reconciled. | Compare the recorded labels literally. A folded key is not a reason to discard the second spelling. |
| `scripts/build_match_center.py`, `listed != rec['channel_ar']` | The listing label beside the canonical display label (`channel_as_listed`). | Keep the raw label even if it folds to the canonical one. |
| `scripts/build_match_center.py`, `chans[0] != rec['channel_ar']` | The listing label in the channel-evidence path. | Same literal-label contract, including additional writer branches. |
| `scripts/build_league_scorers_ar.py`, `note_previous_club` | The previous-club notice should not report a transfer for spelling alone. | Already uses `spelling_only` after checking that the raw labels differ; keep both checks. |
| `scripts/build_competition_canonical.py`, `s != target['name_ar']` | An observed alias survives independently of the display label. | Keep distinct raw spellings. Resolve the competition separately before adding the alias. |
| `scripts/build_competition_canonical.py`, `k != target['name_ar']` | A declared alternate spelling stays searchable even when the current centre listing omits it. | Do not remove source or registry aliases by folded equality. |
| `scripts/commentator_job.py`, `r.get('channel_ar') != ch` | The audit records what the file and the page said, without rewriting the channel. | Keep the two raw values. If noise becomes measurable, classify spelling-only differences separately rather than suppressing them. |
| `scripts/centre_row_checks.py`, `== 'ثمانية'` | A platform-only label is disallowed in a channel slot. | Do not replace literal comparison with generic name folding. Use channel-registry rules if a real unrecognised platform label appears; test that numbered channels still pass. |
| `scripts/build_cup_panels.py`, `player_ar == player_en` | A count of rows that copied the Latin name into the Arabic field. | This is not a name join. If a real miscount is found, define a script/placeholder check and test it on the actual rows. |

Read-only checks on the same snapshot: 22 kickoff rows carry YS alternate labels;
none are spelling-only by `ar_text.name_key`. The centre carries 97
`channel_as_listed` labels; none fold to its canonical label. The competition
registry has 29 aliases across 71 records: one folded equality is still useful
as a raw alias (`c365:624`, `دوري أبطال إفريقيا` / `دوري أبطال أفريقيا`). Across
806 centre rows, both the exact `ثمانية` check and the folded probe found zero
rows. The current generated cup panel has no `names_latin_rows` counter; a missing
metric is not a zero. The commentator discrepancy log is local to its job, so
this audit makes no claim about its current count.

Keep three things separate: the source text, the chosen display text, and the
identity used to join rows. When one of these sites starts producing a visible
error, use a pinned replay to count what changes in each before editing the rule.
