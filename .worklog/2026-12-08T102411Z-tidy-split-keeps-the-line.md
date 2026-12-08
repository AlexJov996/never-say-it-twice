**Their words:**

> /context
>
> Weak spot in Job 5. On a real CLAUDE.md, /never-say-it-twice:tidy proposed splitting a 460-character line and cut it after "Krsta G." and "Radovan S." (initials read as sentence ends). The proposed lines also lost the **bold** markers of the original, because tidy.body_of strips emphasis and the split works on body_of(line). Accepting such a proposal would damage the file.

**What I did:**

- `/context` was a built-in command that showed them context usage; I did nothing for it.
- I read the long-line code in `tidy.py`. The split worked on `body_of(line)`, which drops the list marker, every `**` and `__` (so `__init__.py` would have become `init.py`) and the final full stop. It then added a "." of its own and cut after any . ! ? that came before a capital.
- I wrote failing tests first:
  - a report test with a line like theirs (initials, bold, a code path), showing the exact proposed lines;
  - an invariant test that the proposed lines, joined back, equal the original text, for lines with `__init__.py`, Dr./Prof./etc., Serbian npr., dotted abbreviations, Cyrillic and ¿;
  - a table of where it cuts and where it must not: initials, e.g., inside `code`, inside open **bold**.
- The report test reproduced their bug exactly: cuts after "Krsta G." and "Radovan S.", lost bold, and a "." added at the end.
- I added `tidy.split_line`. It cuts the line as written, keeps the list marker on each part, and only cuts where a sentence surely ends: never after a single letter, dotted letters or a known abbreviation (English, Serbian, German, Spanish, French), and never inside a code span or open bold or underline. The long-line finding now uses it.
- One table example of mine was wrong ("Always do Y." ends in what looks like an initial), so I reworded the example. The code was right.
- I checked that the other proposals (`replacement`, dead-pointer fixes) work on the raw line, so they keep markup.
- All 197 tests pass on Python 3.14.3 and 3.9.6, and `./check` says "All good".

**Files changed:** solution/scripts/tidy.py, solution/tests/test_tidy.py

**Where it stands:** Done, committed on branch `worktree-weak-spots` and pushed. Not merged into main.
