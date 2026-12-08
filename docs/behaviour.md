# The full behaviour, case by case

The README gives each of the six jobs in a few lines. This is the whole of what each one does, under the job it
belongs to. Back to the [README](../README.md).

## Remember the why

**Remembers what was agreed, and why.** When you state a decision, rule or preference ("we use pnpm, not npm,
because CI uses pnpm"), Claude saves it as a record before answering: what was decided, why, your exact words, and
when. With no reason given, or one that only names a habit ("consistency"), says the rule again or says how it came
up ("the user asked"), Claude saves it and asks you what goes wrong without it. If Claude misses one, the end-of-turn hook finds it in
the transcript and saves it, with the reason when you gave one, also after a comma ("stop running pnpm build
locally, it takes 10 minutes"). The next session starts with every project-wide record in Claude's context.

You can say it in any language. Claude is told that a decision in another language is still a decision, and keeps
your exact words. The end-of-turn hook knows the shapes in English, Serbian (Latin and Cyrillic), German, Spanish
and French ("Od sada fajlove u wiki/families ne menjamo rukom, jer …"), with their reason words (jer, weil,
porque, parce que), and keeps the record in the words you used.

Besides "we decided", "always" and "never", the end-of-turn hook reads these shapes:

- What the team uses, said plainly: "We use pnpm here.", "We're on Node 20.", "Vitest is what we use.", "The team
  uses Tailwind.", and "Koristimo pnpm za sve.", "Користимо pnpm …", "Wir verwenden pnpm …", "Usamos pnpm …", "On
  utilise pnpm …". A decision, with the sentence as its what; "We always …" and "We never …" are rules. "We used to
  use yarn.", "Should we use pnpm?" and "We're on it." are none.
- Keep something until an end: "Keep the v1 adapter until branch feat/x is merged" is the decision "Keep the v1
  adapter" with until "branch feat/x is merged" (also leave, stay on, stick with).
- "I'd rather you never auto-romanize UI text" is the rule "Never auto-romanize UI text"; "I'd rather you not …" is
  "Don't …"; "I'd rather you always …" and "I want you to never …" are rules too; "I'd prefer you write the tests
  first" is the preference "Write the tests first".
- A reason after a choice: "Let's go with Lenis for smooth scroll, GSAP alone janks on Safari" has the why "GSAP
  alone janks on Safari", also as a second sentence. After a comma it is any clause that is no list and doesn't carry
  on the choice ("Use pnpm, not npm" stays whole; "Let's use Vite, React and Tailwind" has no why). As a second
  sentence it must speak against something (alone, too, slow, janks, doesn't, isn't …) and be no request ("Please
  fix the failing test" is none).
- Two decisions in one sentence, each with its own name, are two records, each by its own name: "Milan decided we
  keep the canvas engine; Petar and I agreed the thumbnails stay SVG" (also joined by "and"). "Petar wonders whether
  we keep the engine" is no decision.

## Know when it ends

**Knows when a rule stops applying.** A record can carry an end condition: a date, a branch merged, a tag, a file
that appears or disappears, text that a file contains or lacks. At each session start the plugin checks them,
retires the records whose condition is now true, and tells you: "Retired `<id>`: `<what>`, because `<condition>` is
now true." It also checks what records and `CLAUDE.md` lines point at (paths, make targets, package scripts). When
one of those is gone, you get "Possibly stale: …" with the way to confirm or retire it. A gone path that git shows
renamed, in the working tree or in the last commit (`git mv docs/a.md docs/brief.md`), is followed by its new name
("(maybe docs/brief.md?)"); only when git shows no rename is the closest file name offered as a guess.

The until forms it checks: `never`; `after 2027-01-31` (also `2027/01/31`, `31 January 2027`, `Jan 31 2027`); a
date as day.month.year or day/month/year with a two- or four-digit year (`31.01.2027`, `31/01/27`), alone or after
`do`, `до`, `posle`, `после`, `nakon`, `bis`, `nach`, `hasta`, `después de`, `jusqu'au` or `après le`, all saved as
`after 2027-01-31` (a rule "until" a date and a rule stale "after" it are the same condition); `end of January`,
saved as the last day of that month this year, or next year once it is past; `branch <name> merged`; `tag <name>
exists`; `file <path> exists` and `file <path> gone`; `<file> contains "<text>"` and `<file> lacks "<text>"`. Day
first; a date that can only be month first (`12/31/2026`) is read that way. In a decision sentence, "until <one of
these>" is lifted out of what, and so are "do / до / bis / hasta / jusqu'au <date>" and "while file x exists" (saved
as `file x gone`).

Anything else ("when the admin ships", "until the migration lands") is kept as written. `remember` says "until: when
the admin ships: not checkable; the record will be listed at session start with that condition until you retire
it". The session start lists the record with its `until:` line, and nothing retires it or marks it stale for that:
retire it with `/never-say-it-twice:retire` when the time comes. In a decision sentence, free text after "until" is
lifted out only after keep, leave, stay on or stick with: "Don't merge until CI is green" is a rule that holds every
time, and "Always use pnpm until further notice" never ends.

## Only where it belongs

**Applies a rule only where it belongs.** A record can be scoped to paths (`src/api/**`), commands
(`Bash:psql*`) or task words ("migration"). A scoped rule is not shown at session start, only counted ("3 more
records apply only to certain folders, tasks or commands"). It comes back as context right when Claude touches a
matching file, runs a matching command, or you mention the task. A never-rule is the exception: it is the one thing
Claude must know before it acts, so every active never-rule is printed at session start, first among the
project-wide records, whatever its scope, with one line on what a breach is counted on ("enforced on: Bash `git
push --force* main`", "enforced on: dist/**", or in a few words why nothing is), and it is left out of the count. Path-scoped records
are also written as native Claude Code rules (`.claude/rules/<id>.md`), which Claude Code loads on its own for
matching files.

## Learn from failures

**Learns from what went wrong.** When a command fails and a different form of it then works (`npm test` failed,
`pnpm test` passed; `git log main` failed, `git log trunk` worked), the plugin saves a failure record: "Use
`pnpm test`, not `npm test`", with the error as the reason. It comes back with a prompt that names the command's
words ("the last commits on main") and right before the failing command is tried again. The form that worked can be
one part of a chain (`git branch -a && git log trunk -3`): every part of an `&&` chain counts, after a `;` only the
last part (the chain's status is that part's), and nothing of a chain with `||`. A failure record Claude
saves itself, with only the command it is about, gets that command's words too. A command that ends by printing its
own non-zero exit code (`./build.sh; echo "EXIT: $?"`) counts as failed. The labels it reads are exit, exit code,
exit status, rc, return code, kod, izlazni kod, код, излазни код, Exit-Code, Rückgabewert, código, código de
salida, code de sortie, and `$?=` or `?=` alone; status and statut only when the command printed `$?` itself, since
"HTTP status 200" is no exit code. A script name is the same subject whatever its separators: `pnpm run
check-links` failing (no such script) and `pnpm check:links` working teach "Use `pnpm check:links`, not `pnpm run
check-links`" (check-links, check:links, check_links and checkLinks are one).

A failure that says something is missing is learned with what is missing, in plain words: a git branch or revision
("unknown revision", "bad revision", "invalid reference"), a branch or file git does not know ("pathspec … did not
match"), a package script ("Missing script", yarn's `Command "x" not found`), a command ("command not found"), a
make target ("No rule to make target") or a Python module ("No module named"). The record then reads "Use `git log
trunk -3`, not `git log main -3`: there is no branch or revision `main` here". When the turn ends and no working form
followed, such a failure is kept anyway while the thing is still missing, with what does exist: "`git log main` fails
here: there is no branch or revision `main` here (branches: trunk)", or "(scripts: check:links, test)". A working
form found later replaces that record. Any other failure (a failing test, a build error) waits for a working form
as before. A not-found error is seen inside a chain too, when the
chain went on after the part that printed it and Claude Code reported success (`git log main -3 2>&1; git branch
-a`): that part is kept as failed if it names the missing thing, its program is one that prints such errors (git,
a package manager, make, Python) and the thing is checked to be missing right then. A `cat`, `grep` or `echo` that
only shows such text counts for nothing. A working form later in the same chain (`git log main -3 2>&1; git log
trunk -3`) teaches the record at once. A pattern skips options and keeps what the command is about: `git log -3 --format=%h main --` is `git log
main`, so it covers the same mistake written with other options and never `git log -3 trunk`. When Claude or you
reword a failure record, the new one keeps the old one's command patterns as well, so it still comes back before
the same command; a rule that replaces a rule keeps only its own, since it may narrow what it forbids. In any Bash
pattern a `*` between two words is the gap between them, as in Claude Code's permission rules: `git log*main*` is
`git log main*` (a word with `.` or `/` stays a file glob).

A command that repeats a known failure is denied before it runs, but only when the plugin checks, right then, that
what it needs is still missing: the branch or revision (`git rev-parse`), the file, the package script
(`package.json`) or the make target (`Makefile`). The reason says what exists ("this would fail again, there is no
branch or revision `main` here (branches: trunk)") and is logged as "denied" in `log.md`. Once the thing exists, the
command runs. A command that was not found is only reminded, never denied: the hook's `PATH` can differ from the one
Claude's shell has, so it cannot be sure. A failure that names nothing missing never stops a command.

## Keep CLAUDE.md clean

**Keeps the instructions clean.** There is only ever one active record per subject: a new decision supersedes the old
one, also when it picks something different (yarn → pnpm, jest → vitest), and you are told in one line what replaced
what. A tool counts as picked only when the sentence is about choosing it: a choosing word up to three words before
it ("use pnpm", "prefer vitest over jest", "switch to drizzle", "we're on pnpm", and the same verbs in Serbian,
German, Spanish and French), a "not" ("not npm", "instead of jest"), two tools of one kind in the sentence ("Don't
use npm, we use pnpm"), the value of a table row or a "Test runner: vitest" line (a version after it is fine), or the
end of a sentence of at most five words ("pnpm only."). A tool that starts a command (`pnpm test`, "docker compose
up"), is part of a path or file name (`prisma/schema.prisma`, `vitest.config.ts`) or sits in backticks with other
words is no choice. A never-rule rejects the tools it forbids ("Never use npm or yarn in this repo", "Never install
packages with npm"), never the program of a command it forbids, so "Never run `pnpm db:push`" does not reject pnpm.
Two records about different commands of one program are different subjects, whatever words they share: "Never run
`pnpm db:push`" and "Always run `pnpm check:links` before pushing" both stay. A never-rule is about the command it
forbids, with the words after it (see Block repeat breaches): "Never run `git push` to main" (`git push main`) and
"Never force-push to main" (`git push --force main`) both stay, and a force-push to main breaks both; "Never git push
--force to main" says the second again and replaces it, and so does `-f` for `--force` (unless the rule it would
replace blocks or was broken: see Block repeat breaches). Number words ("two") say nothing about the subject, but a
word with a digit in it is a subject word of its own, whole: folder-1, v2, 3001, 2026-12-08. When two records differ
in one word only, they are the same subject only when that word is a value: two numbers ("Use 2 spaces" / "Use 4
spaces"), two tools of one kind (npm / pnpm), a yes-or-no pair (always / never, tabs / spaces, on / off, enable /
disable, allow / forbid), or a word a choosing verb picks ("use X" / "use Y"). Any other swapped word names another
thing, and both records stay: "Never edit migrations by hand" and "... vendor by hand", wiki/families and
wiki/letopis, folder-1 and folder-2, "the hero image on the home page" and "... on the about page", staging and
production, "Family pages" and "Concept pages". When the store or `CLAUDE.md` changes, a tidy pass runs at the next session
start and stays short: duplicates, contradictions and `CLAUDE.md` lines that point at something gone, one short line
each without the edit to propose ("Tidy: CLAUDE.md line 34 repeats line 3.", "Possibly stale: CLAUDE.md line 5 (…):
the make target "test" … is no longer there."), except that a contradiction ends with the one short line it would
become ("Tidy: CLAUDE.md line 3 contradicts record dec-… "Use pnpm, not yarn" (person, 2026-12-08) → "- Use pnpm to
install packages.""), so Claude proposes the record's words and not its own; three at most and then "Tidy: N more; run /never-say-it-twice:tidy
for all of them."; and the overlong lines and an overlong file in one line that only counts them ("Tidy: CLAUDE.md
has 28 lines over 200 characters; run /never-say-it-twice:tidy to see them."), never a list. Records marked possibly
stale and retired records keep their own lines. Claude is told to mention these, one short line each, only when your
prompt is about `CLAUDE.md` or the project memory; otherwise it does what you asked and says nothing about them, so
"remember this" gets a reply about what was remembered. With nothing to tidy there is no Tidy line at all.
`/never-say-it-twice:tidy` gives the full list, and for `CLAUDE.md` it proposes the exact old line and the exact new
line, so a rule is replaced, not appended next to the one it contradicts. A line repeats another only when the words they share are
most of the shorter line and a fair part of the longer one: a short table row does not repeat a long paragraph that
names the same things, and a record is not left out of the session start as "already in CLAUDE.md" because such a
paragraph shares a few of its words. A table row counts like a line: "| Package manager | pnpm |" contradicts "We use
bun", is proposed as "| Package manager | bun |" (a row is only ever replaced by a row), and an appended row that
contradicts it is refused. Rows of one table are compared only when their first cell is the same. An added line is
also checked against the memory: one that contradicts an active project-wide rule, decision or preference is refused
with the record quoted ('this adds "- Install with pnpm, not bun." to CLAUDE.md, but the project memory says
otherwise: dec-… "We use bun to install, not pnpm" (person, 2026-12-08). Change the record with
/never-say-it-twice:remember or leave the line out.'), also when no `CLAUDE.md` line says the opposite. A line that
says what a record says is fine, and failures and scoped records never refuse a line. Words are compared in one
Unicode form, so "č" typed as c and a combining caron is the same letter as the precomposed "č": two records that
differ only so are one subject, and the newer replaces the older; a record keeps its text as given. An overlong line is
split only at real sentence ends, never after initials or abbreviations ("Krsta G.", "e.g."), and every part keeps
the line's list marker and its **bold** and `code`. `CLAUDE.md` is never changed without you.

## Block repeat breaches

**Stops a rule being broken again.** When a call goes through that a "never" or "don't" rule forbids (matched by
code, never by judgment: a word-by-word pattern on the command, a glob on the path), it counts as a breach and is
logged with the session and what was run. After two breaches the rule blocks: the next such call is denied, with
the rule, its reason and your own words. `/never-say-it-twice:unblock <id>` turns it back into a reminder.
Only you end a block: a record saved to replace a rule that blocks, or a never-rule already broken, whether named
with `remember --supersedes` or found by its subject, is saved beside it, and the rule stays active and as it was.
The log says "kept rule-… blocking: a superseding record does not end a block", and `remember` says "rule-… blocks
and stays so until the person runs /never-say-it-twice:unblock rule-…; after that the new record replaces it". When
you unblock it, the newest such record replaces it then. `/never-say-it-twice:retire` ends it too.
A rule about files is broken by a shell command that changes them as much as by an edit: `sed -i`, `>` and `>>`,
`tee`, `cp`, `mv`, `rm` or `touch` there count, and so do `git checkout -- <file>`, `git restore <file>` (not
`--staged` alone), `git clean -f`, a formatter that writes (`prettier --write`, `eslint --fix`, `biome format
--write`, `black`, `ruff format`, `gofmt -w`, `rustfmt`), and `find <dir> -delete`, `find <dir> -exec rm` or
`find <dir> | xargs rm`, which empty the whole folder. A relative file is read from where `cd` left the shell on
that line: `cd wiki/families && sed -i '' s/a/b/ x.md` writes `wiki/families/x.md`. `cat`, `grep`, `git diff` and
`prettier --check` only read and count nothing.
Saying it was broken counts too: a prompt like "you used npm again, I told you we use pnpm" (or "opet", "schon
wieder", "otra vez", "encore") adds a breach, logged with your words, to the one never-rule it fits. "Again" counts
only with someone to blame: "install it with npm again, please" asks, it doesn't correct. Restating a decision
("We agreed today: prices are stored as integer cents, never as floats", "As I said, ...") is no correction unless
it blames ("... and you did it again"). A question is no correction either ("Did you store it as a float
again?"), unless it says "I told you" or "how many times". A correction counts toward no rule when it fits none or
two equally. Each act counts once: a correction adds nothing when that breach was already counted since your
previous prompt, by the call that broke the rule or by a correction you just made.

A rule saved without a pattern (by the end-of-turn hook, by `remember`, or by hand) gets one from the command it
names: "Never run git stash in this repo" counts `git stash`, `git stash pop` and the rest, and stays a
project-wide rule. Script names keep their colons ("Never run `pnpm db:export`"). A branch after "to", "on" or
"onto" is part of the pattern without the preposition: "Never force-push to main" counts
`git push --force origin main` and `git push origin main --force-with-lease`, not a force-push to another branch.
It counts -f too: `git push -f origin main` and `git push -fu origin main` are force-pushes.
A rule that names no command gets one from the path it names, when that path is in the project: "Don't touch
wiki/families" counts an edit or write under `wiki/families/` (a read only when the rule says read). The path is
read at each call: a rule about a folder that isn't there yet counts nothing until it is, and `remember` says
"enforced once public/photos/admin exists (nothing there now)" for a path with a slash, a file name, or a word after
under, in or into in a rule that says what is done to it. Rules in Serbian, German, Spanish and French are read the
same way ("Nikad ne pokreći git stash", "Nie git stash ausführen", "N'utilise jamais npm"). The pattern is never
broader than what was said, also when Claude gives the patterns itself: a never-rule saved with `applies.tools`
patterns that leave out the branch or target its sentence names (a word after to, on, onto, into or against in the
forbidden part, like "Never force-push to main" with `Bash:git push --force*` and `Bash:git push -f*`) is narrowed
to it (`Bash:git push --force* main`, `Bash:git push -f* main`), and `remember` prints "narrowed to what you said:
…". Its kind is kept as given. Nothing changes when a pattern already names the word or the sentence names none
("Never run `pnpm db:push`" with `Bash:pnpm db:push*`). Claude is told that a never-rule is kind rule, and to leave
applies empty when the sentence already names the command: the plugin reads it from what.
When a rule names no command or path the plugin can be sure of, `remember` says so;
when it does, `remember` says what breaches are counted on. Options are no way around a pattern:
`git -C . stash list`, `git --no-pager stash`, `git -c core.pager=cat stash` and `sudo -u root git stash` are all
`git stash`, while `git log stash` is not. Neither is the shell: `eval 'git stash'`, `` echo `git stash` ``,
`$(git stash)`, `sh -c "git stash"`, a command split over lines with `\`, and `g=git; $g stash` (a variable set
earlier on the same line) are all `git stash`.

Words after a command in backticks are part of it when they are shell words: "Never run `git push` to main" counts
`git push origin main`, not `git push origin redesign/v2`; "in this repo", "here" and "anything under public/" are
not. For `git push` a branch is matched by where the refspec writes: `HEAD:main`, `feature:main`, `+main` and
`refs/heads/main` are all main, while `main:backup` writes to backup. A leading `+` is a force on its own, so
"Never force-push to main" counts `git push origin +main`, and `--force-with-lease` and `--force-if-includes` too.

A package script is every way to run it. With `"db:push": "prisma db push"` in the project's package.json, a rule
about `pnpm db:push` counts `pnpm run db:push`, `npm run db:push`, `yarn db:push`, `bun run db:push`,
`pnpm --filter x db:push`, and what the script runs: `prisma db push`, `pnpm exec prisma db push`,
`npx prisma db push`, `bunx prisma db push`, `./node_modules/.bin/prisma db push`. A rule about `prisma db push`
counts `pnpm db:push` the other way round, and a script that calls a script (`"db:sync": "pnpm db:push"`) is
followed once. Only the script's first command is read, as written: nothing is guessed. Without a package.json,
`pnpm db:push` still counts `pnpm run db:push`. `remember` lists every spelling it will count. A Bash pattern in
`applies.tools` matches the same spellings: a record saved with `Bash:pnpm db:push*` comes back, and counts, for
`pnpm db:push`, `pnpm -C . db:push`, `pnpm run db:push` and `pnpm exec prisma db push` (a star at its end is kept
on each spelling, and a `--force` also takes `-f`), not for `pnpm test`.

A rule with a condition ("Never push to main without asking me", "Never run `git push` unless the tests pass") is
not enforced, with or without backticks: it holds only sometimes, and the plugin cannot tell when. It still comes
back on a prompt that names its command's words (push, main), and `remember` says so: "reminded on every prompt
about push and main; not enforced automatically, the rule has a condition ('without asking me')".

A "never" line you wrote yourself in CLAUDE.md, `.claude/CLAUDE.md` or a `.claude/rules/*.md` file is enforced
too. At session start each one that names a command ("Never run `npm install`") or a change to a path in the
project ("Don't edit anything in `src/generated/`") becomes a rule record with your line as written and the time
git blame gives it. The record's id is a hash of the line, so each line is imported once. Breaches are counted and
the second one blocks, as for any other rule. A blocked call quotes the line and its line number. When you change
or remove the line, its record is retired with that reason. Put the same line back and it is enforced again: when
every record of that line was retired because the line was changed or removed, the session start imports it as a
new record (`rule-md-<hash>-2`), logs "re-imported … (CLAUDE.md line N)" and says "Now enforced" as for a new line.
A line whose record is still active, was superseded, or was retired by you stays as it is. A line that a record already states is not imported,
and the session start doesn't print imported rules again, because CLAUDE.md already says them. Lines the plugin
can't match ("Never commit .env") are not imported. Neither are rules files scoped to `paths:`, since those hold
only there. A line with a qualifier after the command or path is not imported either: "Never run `git push` without
asking me", "Don't run `rm -rf` outside tmp/", "Never run `pnpm db:export` in CI", "Never edit `src/generated/`
unless the schema changed". Such a line holds only sometimes, and the plugin cannot tell when. The qualifiers it
knows are words like without, unless, until, outside, except, only, before, after, when, while, if, on prod, to
prod, in CI and on main, and "directly" for a path, plus the same words in Serbian, German, Spanish and French. "In this repo" or
"here" is no qualifier. The first session start that sees such a line says once that it is not enforced. A record
imported from that line by an earlier version is retired with that reason.

A rule about the project's code is not about Claude's own calls, so it never counts a breach and never blocks.
"Never read `wiki/` with `fs` in a loader." forbids the app's loader from reading wiki/ with `fs`; Claude reading a
wiki page to check that rule breaks nothing. A never-rule is a rule about code when its forbidden part, or the words
right after it up to the end of the sentence (a reason after "because" left out), hold a backticked word that is
neither a command nor a path in the project (`fs`, `require`, `import`, `console.log`, `any`), or one of the words
loader, component, hook, route, handler, middleware, server-side, client-side, at runtime, in code, from code, in the
app, in components, in a loop, with fs, via fs, with require, with import, synchronously. A rule that names a command
("Never run `npm install` in the app folder") stays a rule about that command. A rule about code keeps enforce
`remind`: it comes back on a prompt that names its folders or code words ("add a loader for the wiki" brings the
wiki rule back), and `remember` says it is one. A line like that in CLAUDE.md is imported as a reminder, and the
session start says so instead of "Now enforced". "Never delete anything under wiki/families" is still enforced
against `rm`, Edit and Write.

A Read is never denied by a line imported from CLAUDE.md. Reading is how Claude checks a rule, and blocking it would
hide the project. Such a line can still remind on a Read and count it, and its block still holds for edits, writes
and shell commands.

## In five languages

What the hooks read in each language besides English. The record keeps the words you used.

| | Serbian (Latin, Cyrillic) | German | Spanish | French |
|---|---|---|---|---|
| A never-rule | nikad, nikako, nemoj, ne sme, zabranjeno; "ne" / "не" before an imperative ("Не дирај wiki/", "Ne diraj …"), but not before a statement (znam, mogu, treba, želim, vidim, radi, postoji …) | nie, niemals, kein, du darfst nie, … ist verboten; the verb first: "Führe nie … aus", "Fass … nicht an", "Ändere … nicht" | nunca, jamás, no, prohibido | ne … jamais / pas / plus, n'… jamais, jamais, il ne faut jamais |
| Run and use verbs | pokreći, izvrši, pozovi, koristi, покрећи, изврши, користи … | ausführen, aufrufen, starten, führe, verwenden, benutzen, nutzen | ejecutes, corras, lances, uses, utilices … | lance, exécute, appelle, utilise, emploie … |
| Edit verbs (a word after one is a path) | diraj, menjaj, briši, piši, dodaj, komituj, дирај, мењај, бриши, пиши, додај, комитуј | anfassen, fass, ändere, lösche, bearbeite, berühre | toques, modifiques, borres, edites | touche, modifie, supprime, édite |
| Place words dropped from a command | lokalno, ovde, tu, ponovo, opet, više, ikad, ručno, sam, direktno, molim te, uopšte, u ovom repou / projektu / folderu, na ovoj mašini, на овом рачунару … | lokal, hier, wieder, nochmal, jemals, manuell, von Hand, selbst, direkt, bitte, überhaupt, in diesem Repo / Projekt / Ordner, auf dieser Maschine | localmente, aquí, de nuevo, otra vez, nunca más, manualmente, a mano, directamente, por favor, en este repo / proyecto, en esta carpeta / máquina | localement, ici, encore, à nouveau, de nouveau, manuellement, à la main, directement, s'il te plaît, dans ce repo / dépôt / projet / dossier, sur cette machine |
| A qualifier (the rule is only reminded) | bez, osim, samo, pre, posle, van, izvan | ohne, außer, nur, vor, nach, außerhalb | sin, salvo, excepto, sólo, antes, después, fuera | sans, sauf, seulement, avant, après, hors |
| A date in until | do / до / posle / после / nakon 31.12.2026 | bis / nach 31.12.2026 | hasta el / después de 31/12/2026 | jusqu'au / après le 31/12/2026 |
| A printed exit code | kod: 1, izlazni kod: 1, код: 1, излазни код: 1 | Exit-Code: 1, Rückgabewert: 1 | código: 1, código de salida: 1 | code de sortie: 1, statut: 1 (with `$?`) |
| Decision shapes | od sada, odlučili smo, koristimo X, radije bih, jer | ab sofort, wir haben entschieden, wir verwenden X, ich bevorzuge, weil | a partir de ahora, hemos decidido, usamos X, prefiero, porque | désormais, nous avons décidé, on utilise X, je préfère, parce que |

"Nikad ne pokreći pnpm db:push lokalno", "Никад не покрећи `pnpm db:push` овде", "Führe nie pnpm db:push lokal
aus", "Nunca ejecutes pnpm db:push localmente" and "N'exécute jamais pnpm db:push ici" are all enforced on
`pnpm db:push`. A place word is dropped only at the end and never as the program itself ("Never run sam" is about
sam); a word that is an argument stays ("Never run git push main" is `git push main`). "Не дирај wiki/families/",
"Fass wiki/families nicht an", "No toques wiki/families" and "Ne touche pas à wiki/families" all count an edit under
`wiki/families/`, whether it was remembered or written as a line in CLAUDE.md: session start imports such a line like
an English one.

## No secrets

Everything the plugin writes goes through `scrub()`. It replaces with `[removed]`:

- the tokens recognisable on their own: API keys, GitHub, npm, Slack, Stripe, Google and GitLab tokens, AWS key ids,
  JWTs, and `Bearer` tokens;
- private key blocks, whole;
- the user and password before the `@` in a URL (`postgres://[removed]@db.example.org:5432/app`);
- the value after a name that says it is secret (`TOKEN=`, `SECRET=`, `API_KEY=`, `PASSWORD=`, `PWD`,
  `credentials`, `"client_secret": ...`, `--password=`), and after `Authorization:`;
- the value of a `.env`-style line (`NAME=value` at the start of a line, or `export NAME=value` anywhere);
- a value after `=` of more than 16 letters and digits mixed (`NEXT_PUBLIC_SITE=villagesite2026production`), whatever
  its name;
- the secret values from the project's `.env` files wherever they appear, also in plain words.

Only the value goes: "From now on the host comes from NEXT_PUBLIC_SITE=villagesite2026production" is saved as "From
now on the host comes from NEXT_PUBLIC_SITE=[removed]", and the decision stays readable. A repository slug, a host
name, a path or a version is no secret by its shape: `GITHUB_REPO=example-org/village-site-2026`,
`API_HOST=api.example.org` and `VERSION=2.0.1-beta.3` are kept, because "/" and "." break a value into words. They
still go when the name says secret (`API_KEY=api.example.org`) or when the value has a ":" (a URL can hold a password).

The `.env` files read for values are every file in the project root named `.env` or `.env.<anything>` (`.env.dev`,
`.env.ci.local`, `.env.preview`), except templates that hold no real values: a name with `.example`, `.sample`,
`.template` or `.dist` in it. While a turn is saving memory, a Read of `.env`, `.env.*`, `.envrc`, `*.pem`,
`credentials*` or `.netrc` is refused, again except templates: `.env.example` and `credentials.example.json` can be
read. The same holds for a Bash command on such a turn: when a path it names, or what `source` or `.` loads, is such a
file (`cat .env.dev`, `head -3 .env.dev`, `grep KEY .env.dev`, `cat .env.dev | head`, `source .env.dev && echo
$LAB_API_KEY`), it is refused with the same reason, naming the file. On a turn that saves nothing these run as
usual. What `remember.py` prints (the saved line, the line saying what it replaced, its notes) is scrubbed the same
way as the record, `.env` values included, so the session never sees the value the record left out.
