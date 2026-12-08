# Changelog

## 1.6.0

Thirteen more findings from the lab project (F23 … F35), each with an end-to-end test in
`solution/tests/test_hooks.py` (`test_f23` … `test_f35`); eleven are fixed and two are known limits. A never-line
deleted from CLAUDE.md and later put back is enforced again (F23). After `git mv` the stale line names the file git
renamed it to, not a look-alike (F24). On a turn that saves memory, `cat .env.dev`, `head`, `grep` and
`source .env.dev` are refused like a Read of it (F26), and the line `remember.py` prints after a save is scrubbed
like the record (F27). A tools pattern such as `Bash:pnpm db:push*` is shown for `pnpm run db:push` and
`pnpm exec prisma db push` too (F28). A stray store with only `records/` is moved instead of "stray store check
skipped" (F29). A CLAUDE.md line that contradicts what the project memory says ("Install with pnpm, not bun" against
"We use bun to install, not pnpm") is refused with the record quoted (F30). A rule about a folder that does not
exist yet says "enforced once public/photos/admin exists" instead of "names no command or path" (F32). Two records
that differ only in how "č" was typed are one record (F33). "Never edit folder-1 by hand" no longer replaces
"Never edit folder-2 by hand", nor "the home page" "the about page"; a swap of values (2 / 4 spaces, tabs / spaces,
npm / pnpm, always / never) still does (F34). A blocking rule is no longer lifted by `remember.py --supersedes`: the
new record waits beside it until the person runs unblock (F35). Still limits, with their tests marked as expected
failures: a path-scoped record is not shown for `cat` through Bash (F25), and `git push --mirror` under a
force-push block gets the rule as context, not a deny (F31).

## 1.5.0

Twenty-two findings from trying the plugin on a real project, each fixed and each with an end-to-end test in
`solution/tests/test_hooks.py` (`test_f01` … `test_f22`).

- **F1** A never-rule about a package script counts every way to run it: `pnpm run`, `npm run`, `yarn`, `bun run`,
  the command the script runs, and a script that calls it.
- **F2** A place word at the end of a rule ("lokalno", "овде", "lokal", "localmente", "ici", "in this repo") is no
  longer part of the command it forbids, in Serbian, German, Spanish and French as in English.
- **F3** "Не дирај wiki/families/" and other imperatives after "не" / "ne" are never-rules, and so are the German,
  Spanish and French edit verbs, both when remembered and when written in CLAUDE.md. "Не знам" is not a rule.
- **F4** A CLAUDE.md line about code ("Never read `wiki/` with `fs` in a loader") is a reminder: Claude's own reads
  of that folder are never counted or blocked.
- **F5** Words after a backticked command belong to the rule: "Never run `git push` to main" forbids pushing to
  main, not every push.
- **F6** A rule with a condition ("without asking me", "unless …") is reminded, never counted or blocked.
- **F7** A rule about a branch catches every way of pushing to it: `HEAD:main`, `+main`, `refs/heads/main`,
  `--force-with-lease`.
- **F8** The forbidden command is caught inside `eval`, backticks, `$( )`, after a backslash-newline and through a
  variable set on the same line.
- **F9** Writing into a protected folder is caught from `git checkout --`, `git restore`, formatters with `--write`,
  `find -delete`, `xargs rm` and `cd … &&`.
- **F10** The secret scrubber removes only the value that looks like a key, never the whole record.
- **F11** A table row is no longer reported as repeating a longer line about the same code.
- **F12** Session start lists at most three CLAUDE.md findings (duplicates, contradictions, dead pointers), one short
  line each, and long lines as one line. Claude mentions them only when the prompt is about CLAUDE.md or the memory.
- **F13** A failed `pnpm run check-links` followed by a working `pnpm check:links` is learned: script names match
  whatever the separator (`-`, `:`, `_`, case).
- **F14** `.env.example` and other templates can be read on a turn that saves memory; real `.env` files still cannot.
- **F15** The Stop hook reads five more decision shapes: "we use X", "keep X until …", "I'd rather you never …", a
  reason after a comma or in the next sentence, and two decisions by two people in one sentence.
- **F16** Every never-rule is shown at session start whatever its scope, with what it is enforced on. Patterns
  broader than the sentence are narrowed to the branch it names ("to main").
- **F17** Every `.env.*` file (`.env.dev`, `.env.preview`, …) is scanned for secrets; templates are not.
- **F18** `until` reads `31.12.2026`, `31/12/26`, "do / до / bis / hasta / jusqu'au <date>" and "end of <month>". Free
  text is kept as written, listed at session start, and never retires the record by itself.
- **F19** An exit code printed under another language's label (`код: 1`, `Exit-Code: 2`, `rc=3`) counts as a failure.
- **F20** A never-rule about one pnpm command no longer contradicts CLAUDE.md lines that only mention pnpm.
- **F21** Two rules about two pnpm commands are both kept; neither replaces the other.
- **F22** A short rule is no longer hidden as "already in CLAUDE.md" because a long paragraph mentions its command.

Also in 1.5.0, from measuring it:

- At session start a contradiction ends with the one line it would become (`→ "- Use pnpm to install packages."`), so
  Claude proposes the record's words, not its own.
- A failure that says something is missing (a branch, a file, a package script, a command, a make target, a Python
  module) says so in the record, and is kept even when nothing worked after it, with what does exist ("branches:
  trunk"). A working form found later replaces it.
- A command that repeats a known failure is denied while what it needs is checked to be still missing, with what
  exists in the reason. A command that was not found is only reminded.
- A failing command's pattern skips options: `git log -3 --format=%h main` is `git log main`, never `git log -3`.
- A not-found error printed by one part of a chain that went on (`git log main 2>&1; git branch -a`) is kept as a
  failure, when the part names the missing thing and it is checked to be missing.
- A failure record that rewords an older one keeps the older one's command patterns, and a `*` between two words
  of a Bash pattern is the gap between them (`git log*main*` is `git log main*`), so a reworded record still comes
  back before the same command.
- `evals/compare/run.sh --models opus,sonnet,haiku,fable` runs the models at the same time.
