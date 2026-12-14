# A counter counts what its name says

Owner rule, stated 2026-12-14 (parent), after five counters in one day were each counting something other than what
their name claimed:

> قبل ما تبعت رقم، اسأل: العدّاد ده بيعدّ نفس الحاجة اللي اسمه بيقولها؟

The five, and what each one actually counted:

| name it carried | what it counted | the number that was right |
| --- | --- | --- |
| `not_appointed_yet` | "this page carried no referee" | `source_carried_nothing` |
| `named_in_latin_only` → `no_source` | "we read the source and it named the man, in Latin" | `arabic_name_not_published` |
| `team_names.json` read as a name registry | a ledger of ids that appeared with two spellings (100 ids) | 438 ids have one name; 0 conflicts inside the centre |
| `detections_this_hour` | detail reads, not detections | - |
| a goals list summed against the score | own goals credited to the side that conceded them | 369 of 369 match |

The rule for this repo:

1. **Name the counter after the thing it walks.** If it walks rows, say rows. If it walks reads, say reads. A count
   of "matches without a goals list" is not a count of `goals_state = not_recorded`; on 2026-12-14 the second was
   170 and the first was 51, because 119 rows carry `not_recorded` beside a populated goals list.
2. **Print the definition beside the number.** One line: what was walked, what was required, what was excluded.
   A number without its definition is a number somebody will build a decision on.
3. **One number, one name.** Two counters under one name is how a wrong figure reaches a person.
4. **A counter that says something about the world needs a second source.** A counter that says something about a
   read needs only the read.
