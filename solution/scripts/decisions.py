"""Find decision-shaped statements in what the person wrote, without a model call.

find_decisions(text) returns one dict per statement: kind, what, why, said (the exact words, as written),
until (a condition conditions.py can check, lifted out of what, or "never") and by (the names it is attributed to:
"Priya decided", "per Mira"; [] when the text names nobody).
It is deliberately cautious: questions, "I don't know"-style sentences and short fragments are not decisions.
Besides English it knows the common shapes in Serbian (Latin and Cyrillic, with or without diacritics), German,
Spanish and French: "od sada", "ab sofort", "a partir de ahora", "désormais"; always / never; "we decided"; the
reason words (jer, weil, porque, parce que). what and why stay in the language they were written in.

Besides "we decided" and "always / never", it reads plain statements of what the team uses ("We use pnpm here",
"Koristimo pnpm za sve"), "keep / leave / stay on / stick with X until <condition>", "I'd rather you never X" (the
lead dropped: "Never X", a rule), a clause after a choice that speaks against the alternative ("Let's go with Lenis,
GSAP alone janks on Safari": the why), and two decisions in one sentence each with its own name ("Milan decided ...;
Petar and I agreed ..." is two records).

Python 3.9+, standard library only.
"""
import re

import conditions

_I = re.IGNORECASE

# (pattern, kind). The first that matches a sentence decides its kind.
_SHAPES = (
    (re.compile(r"\bwe(?:'ve| have)? (?:just )?(?:decided|agreed|chose|settled on)\b", _I), "decision"),
    (re.compile(r"\blet'?s (?:use|go with|stick with|keep|switch to|move to)\b", _I), "decision"),
    (re.compile(r"\buse [\w./@-]+(?: [\w./@-]+)?,? (?:not|instead of|rather than|over) [\w./@-]+", _I), "decision"),
    (re.compile(r"\b(?:from now on|going forward|from here on)\b", _I), "rule"),
    (re.compile(r"^(?:(?:ok(?:ay)?|so|and|also|please|remember|note),?\s+)*"
                r"(?:always|never|don'?t|do not|stop|avoid|make sure)\b", _I), "rule"),
    (re.compile(r"\b(?:we|you) (?:always|never|don'?t|do not|must|must not|should never|should always)\b", _I), "rule"),
    (re.compile(r"\b(?:must|should) (?:always|never)\b", _I), "rule"),
    (re.compile(r"\bi(?:'d| would)? (?:prefer|rather)\b", _I), "preference"),
    (re.compile(r"^(?:we|our team|the team) [a-z]+ .*\bbecause\b", _I), "decision"),
)

# The same shapes in Serbian (Latin, Cyrillic), German, Spanish and French. Words that are also English words
# ("car", "da", "hay") are only taken where English can't put them.
_FROM_NOW_ON = (r"od sada?|ubudu[ćc]e|od danas|од сада?|убудуће|од данас|ab sofort|ab jetzt|ab heute|von nun an|"
                r"k(?:ü|ue)nftig|zuk(?:ü|ue)nftig|a partir de ahora|de ahora en adelante|desde ahora|d[ée]sormais|"
                r"dor[ée]navant|[àa] partir de maintenant|[àa] partir d'aujourd'hui|[àa] l'avenir")
_POLITE = (r"molim te|molim vas|zapamti|молим те|молим вас|запамти|bitte|merk dir|merke dir|por favor|recuerda|"
           r"s'il te pla[îi]t|s'il vous pla[îi]t|stp|svp|rappelle-toi|retiens")
_SHAPES += (
    (re.compile(r"(?:^|\s)(?:odlu[čc]ili smo|dogovorili smo|одлучили смо|договорили смо|wir haben (?:uns )?"
                r"(?:\S+ ){0,4}?(?:entschieden|beschlossen|geeinigt)|hemos (?:decidido|acordado)|decidimos|acordamos|"
                r"(?:nous avons|on a) (?:d[ée]cid[ée]|convenu)|on s'est mis d'accord)(?=\W|$)", _I), "decision"),
    (re.compile(r"(?:^|\s)(?:hajde da (?:koristimo|uzmemo|ostanemo)|lass(?:t)? uns|usemos|vamos a usar|"
                r"utilisons)(?=\W|$)", _I), "decision"),
    (re.compile(r"\b(?:koristi(?:mo|te)?|користи(?:мо|те)?|verwende(?:n)?|nutze(?:n)?|benutze(?:n)?|"
                r"usa(?:mos|d)?|utilise(?:z|ons)?|on utilise)\s+[\w./@-]+(?: [\w./@-]+)?,?\s+(?:ne|umesto|не|уместо|"
                r"nicht|statt|anstatt|no|en lugar de|en vez de|pas|au lieu de|plut[ôo]t que)\s+[\w./@-]+", _I), "decision"),
    (re.compile(r"(?:^|\s)(?:%s)(?=\W|$)" % _FROM_NOW_ON, _I), "rule"),
    (re.compile(r"^(?:(?:%s|mi|vi|ti|мi|ми|ви|ти|wir|ihr|du|nosotros|on|nous|vous),?\s+)*"
                r"(?:uvek|uvijek|увек|увијек|immer|niemals|nie|siempre|nunca|jam[áa]s|toujours|jamais|"
                r"n(?:e |')\S+ (?:jamais|pas|plus))(?=\W|$)" % _POLITE, _I), "rule"),
    (re.compile(r"(?:^|\s)(?:nikad[a]?|nikako|никад[а]?|никако|nemoj(?:te)?|немој(?:те)?|ne sme(?:mo|š|s|te)?|"
                r"не сме(?:мо|ш|те)?|mora(?:mo|te|š|s)|мора(?:мо|те|ш)|obavezno|обавезно|zabranjeno|забрањено|"
                r"(?:wir|du|ihr|man) (?:m(?:ü|ue)ss(?:en|t)|muss|d(?:ü|ue)rf(?:en|t)|darf(?:st)?|soll(?:en|st|te|ten)?) "
                r"(?:immer|nie|niemals|nicht|kein\w*)|(?:ist|sind) verboten|niemals|nunca|jam[áa]s|no (?:hay que|debemos|se debe)|"
                r"(?:tenemos|tienes|ten[ée]is) que|est[áa] prohibido|prohibido|debemos|(?:^|, )hay que|il (?:ne )?faut|"
                r"on (?:ne )?doit|nous devons|(?:est|sont) interdite?s?|jamais)(?=\W|$)", _I), "rule"),
    (re.compile(r"(?:^|\s)(?:radije bih|više volim|vise volim|радије бих|више волим|ich (?:w(?:ü|ue)rde lieber|"
                r"bevorzuge|h(?:ä|ae)tte lieber)|prefiero|preferir[íi]a|je pr[ée]f[èée]re(?:rais)?|j'aimerais mieux)"
                r"(?=\W|$)", _I), "preference"),
)

# What the team uses, said plainly: "We use pnpm here", "We're on Node 20", "Vitest is what we use", "The team uses
# Tailwind", and "Koristimo pnpm", "Wir verwenden pnpm", "Usamos pnpm", "On utilise pnpm". "We're on it" is no choice.
_WE_USE = re.compile(
    r"^(?:(?:ok(?:ay)?|so|and|also|note|btw|fyi|here|in this (?:repo|project)),?\s+)*"
    r"(?:we(?:'re|\s+are)\s+on\s+(?!(?:it|that|this|track|board|the\s+way|our\s+way|a\s+call|holiday|vacation|"
    r"leave|break|lunch|top\s+of\s+it)(?!\w))|we\s+use\s+|(?:the|our)\s+team\s+uses\s+|koristimo\s+|користимо\s+|"
    r"wir\s+(?:nutzen|verwenden|benutzen)\s+|usamos\s+|on\s+utilise\s+|nous\s+utilisons\s+)[^\s?]"
    r"|^\S+(?:\s+\S+){0,3}\s+is\s+what\s+we\s+use\b", _I)
# Keep something until a condition: a decision with an end.
_KEEP = r"keep|leave|stay\s+on|stick\s+with|hold\s+on\s+to|zadr[žz]i|задржи|ostavi|остави|behalte|mant[ée]n|deja|garde|laisse"
_KEEP_UNTIL = re.compile(r"^(?:let'?s\s+|we\s+)?(?:%s)\s+\S+\s+\S.*\s(?:until|till)\s" % _KEEP, _I)
_SHAPES += ((_WE_USE, "decision"), (_KEEP_UNTIL, "decision"))

# "I'd rather you never X", "I'd prefer you X", "I want you to never X": the lead is dropped (_you_form).
_YOU_LEAD = re.compile(r"^(?:(?:ok(?:ay)?|so|and|also|please),?\s+)*(?:i(?:'d|\s+would)\s+(?:rather|prefer)"
                       r"(?:\s+(?:that|if))?\s+you|i\s+(?:want|need)\s+you\s+to|i(?:'d|\s+would)\s+like\s+you\s+to)"
                       r"\s+(?P<rest>\S.*)$", _I)
# A choice: what a reason after it ("..., GSAP alone janks on Safari") explains.
_CHOICE = re.compile(r"^(?:let'?s\s+(?:use|go\s+with|stick\s+with|keep|switch\s+to|move\s+to|pick|choose)|"
                     r"we(?:'ve|\s+have)?\s+(?:just\s+)?(?:decided|agreed|chose|settled\s+on|picked|went\s+with)|"
                     r"go\s+with|we(?:'re|\s+are)\s+going\s+with|we\s+use)\b", _I)
# Words that speak against something: a sentence after a choice with one of them is why the choice was made.
_AGAINST = re.compile(r"\b(?:jank\w*|lag\w*|stutter\w*|flicker\w*|glitch\w*|buggy|slow(?:er)?|broken|worse|"
                      r"heavier|bloated|unmaintained|deprecated|abandoned|alone|doesn'?t|don'?t|can'?t|won'?t|"
                      r"isn'?t|aren'?t|not|never|too)\b", _I)
# Words that continue the choice after a comma, not a reason: "Use pnpm, not npm", "..., then push".
_CONTINUING = frozenset("not instead rather or and nor then but so plus over with without for in on as unless until "
                        "which who where when while if except only also".split())
_LIST = re.compile(r"^[\w./@-]+(?:(?:,\s*|\s+)(?:and|or|&)\s+[\w./@-]+|,\s*[\w./@-]+)+$", _I)

# Who a decision is attributed to, by name: "Priya decided", "Sara and I agreed", "per Mira", "according to the
# build lead Mira", and the same in Serbian, German, Spanish and French. A name is a capitalised word with a lower-case
# letter after its first (so "CI" and "I" are none), and not one of _NOT_NAMES. Only names the text itself gives.
_NOT_NAMES = frozenset("""
    We You They He She It The This That These Those Our Everyone Everybody Nobody Somebody Someone Team Management
    Never Always Use Don't Do Please Remember Note From Going Let's Also And But So Ok Okay Yes No Per According
    Mi Vi Oni Ja Ti On Ona Ono Wir Ich Du Er Sie Es Ihr Man Das Der Die Plan Projekt Kunde
    Nosotros Yo Ellos Ellas Usted Nous Je Il Elle Ils Elles Vous Tu
    Ми Ви Они Ја Ти Он Она
""".split())
_UPPER = "A-ZÀ-ÖØ-ÞĀĂĄĆČĎĐĒĘĚĞĪĮİŁŃŇŌŐŒŘŚŞŠŢŤŪŮŰŲŹŻŽА-ЯЂЈЉЊЋЏ"
_N = r"(?!(?:%s)(?![\w'-]))[%s][^\W\d_]+(?:[-'][%s][^\W\d_]+)?" % (
    "|".join(sorted(map(re.escape, _NOT_NAMES), key=len, reverse=True)), _UPPER, _UPPER)
_NAMES = r"(?P<names>%s(?:(?:,\s*|\s+(?:and|i|и|und|y|et)\s+)%s)*)" % (_N, _N)
_SELF = r"(?:\s+(?:and\s+I|i\s+ja|и\s+ја|und\s+ich|y\s+yo|et\s+moi))?"
_ATTRIBUTIONS = tuple(re.compile(p) for p in (
    # Name(s) [and I] decided ...
    r"(?:^|(?<=\s))%s%s\s+(?:have\s+|has\s+|had\s+)?(?:decided|agreed|chose|settled\s+on|wants?|said|says|"
    r"prefers?|insists?|asked)\b" % (_NAMES, _SELF),
    r"(?:^|(?<=\s))%s%s\s+(?:je|su|smo|је|су|смо)\s+(?:se\s+|се\s+)?(?:odlu[čc]\w+|dogovori\w+|rek(?:ao|la|li)|"
    r"re[šs]i\w+|izabra\w+|одлучи\w+|договори\w+|рек(?:ао|ла|ли)|реши\w+)" % (_NAMES, _SELF),
    r"(?:^|(?<=\s))%s%s\s+(?:hat|haben|hatte|hatten)\s+(?:uns\s+)?(?:\S+\s+){0,4}?(?:entschieden|beschlossen|gesagt|"
    r"festgelegt|geeinigt)" % (_NAMES, _SELF),
    r"(?:^|(?<=\s))%s%s\s+(?:decidi[óo]|decidimos|dijo|acord[óo]|acordamos|eligi[óo]|quiere|prefiere)" % (_NAMES, _SELF),
    r"(?:^|(?<=\s))%s%s\s+(?:a|avons|ont)\s+(?:d[ée]cid[ée]|dit|convenu|choisi|tranch[ée])" % (_NAMES, _SELF),
    # per Name, according to [the build lead] Name, as Name said, Name's call
    r"(?:^|(?<=\W))(?:[Pp]er|[Aa]ccording\s+to|[Pp]rema|[Пп]рема|[Ll]aut|[Ss]eg[úu]n|[Ss]elon|[Dd]'apr[èe]s)\s+"
    r"(?:(?:the|our|my|dem|der|unserem|unserer|el|la|nuestro|nuestra|le|notre)\s+(?:[^\W\d_A-Z][\w-]*\s+){0,3})?"
    + _NAMES,
    r"(?:^|(?<=\W))(?:[Aa]s|[Kk]ako\s+(?:je\s+)?(?:rekao|rekla|kaže|kaze)|[Ww]ie|[Cc]omo\s+dijo|[Cc]omme\s+l'a\s+dit)"
    r"\s+%s(?:\s+(?:said|says|suggested|wanted|sagt|gesagt))?" % _NAMES,
    r"(?:^|(?<=\s))%s's\s+(?:call|decision|rule)\b" % _NAMES,
))


def attributed_names(text):
    """The names text attributes a decision to, in the order given, each once: ["Sara", "Mira"]."""
    found = []
    for pattern in _ATTRIBUTIONS:
        for m in pattern.finditer(text or ""):
            for name in re.split(r",\s*|\s+(?:and|i|и|und|y|et)\s+", m.group("names")):
                if name in _NOT_NAMES or not any(c.islower() for c in name[1:]) or name in found:
                    continue
                found.append(name)
    return found


# "Priya decided ...", "Sara and I agreed ...": a decision, as "we decided" is.
_SHAPES += tuple((pattern, "decision") for pattern in _ATTRIBUTIONS[:5])

# Sentences that look like rules but are not ("I don't know", "don't worry").
_NOT_A_DECISION = re.compile(
    r"\b(?:i|you|we) (?:don'?t|do not) (?:know|think|understand|see|get|remember|care|mind)\b"
    r"|\bdon'?t (?:worry|bother|know)\b|\bnever ?mind\b|\bwhy (?:do|does|did|don'?t)\b"
    r"|(?:^|\s)(?:ne znam|nisam siguran|nisam sigurna|nema veze|ne brini|za[šs]to|не знам|нисам сигуран|нема везе|"
    r"не брини|зашто|wei(?:ß|ss) nicht|keine ahnung|egal|warum|keine sorge|mach dir keine sorgen|no s[ée]|"
    r"no entiendo|no te preocupes|da igual|no importa|por qu[ée]|ne sai[st] pas|ne comprends pas|ne t'inqui[èe]te|"
    r"ne vous inqui[ée]tez|pourquoi|peu importe|laisse tomber|[çc]a ne marche pas|[çc]a ne fonctionne pas)(?=\W|$)",
    _I)

# A clause that gives a reason, after a comma, semicolon or dash.
_CAUSAL = re.compile(
    r"\b(?:break|breaks|broke|broken|fail|fails|failed|failing|crash|crashes|crashed|is|are|was|were|cause|causes|"
    r"caused|won'?t|can'?t|doesn'?t|isn'?t|aren'?t|makes?|made|needs?|requires?|slows?|keeps?|leaks?|"
    r"conflicts?|corrupts?|times? out|(?:re|over)writes?|(?:re|over)written|deletes?|deleted|loses?|lost|wipes?|resets?|"
    r"takes?|took|costs?|wastes?|wasted|hangs?|hung|duplicates?)\b", _I)
# A clause after a comma that points back at what was just said ("..., it takes 10 minutes", "..., they're
# generated", "..., which the build overwrites") explains it: it is the reason, whatever its verb.
_EXPLAINING_CLAUSE = re.compile(
    r"^(?:it|it'?s|they|they'?re|that'?s|that is|this is|which|"  # English
    r"to|ono|to je|"  # Serbian
    r"es|das|das ist|"  # German
    r"eso|esto|"  # Spanish
    r"[çc]a|cela|c'est|il|ils|elle|elles)(?=\s)", _I)  # French
_REASON_WORDS = (r"because|since|so that|due to|otherwise|jer|zato (?:što|sto)|po[šs]to|budu[ćc]i da|јер|зато што|"
                 r"пошто|будући да|weil|denn|porque|ya que|puesto que|dado que|parce qu(?:e|')|puisque|"
                 r"[ée]tant donn[ée] que")
# "car" (French), "da" (German) and "pues" (Spanish) are reason words only after a comma.
_REASON_WORD = re.compile(r"\s*(?:(?:,\s*|;\s*|\s+-+\s+|\s+)(?:%s)|,\s*(?:car|da|pues))(?=\W|$)'?\s*"
                          % _REASON_WORDS, _I)
_REASON_LEAD = (r"that'?s because|it'?s because|because|since|the reason is|zato (?:što|sto)|jer|razlog je|"
                r"зато што|јер|разлог је|der grund ist|weil|denn|es porque|la raz[óo]n es|porque|c'est parce qu(?:e|')|"
                r"parce qu(?:e|')|la raison est")
_REASON_SENTENCE = re.compile(r"^(?:%s|otherwise)(?=\W|$)" % _REASON_LEAD, _I)
_EXPLAINING_SENTENCE = re.compile(r"^(?:it|they|that|this|those|these)\b", _I)


_REQUEST_START = re.compile(r"^(?:please|pls|can|could|would|will|now|then|next|also|and|ok(?:ay)?|so|let'?s)\b", _I)


def _against(sentence):
    """A short statement, not a question or a request, that speaks against something ("GSAP alone janks on
    Safari"): the reason for the choice before it."""
    s = sentence.strip()
    return (not s.endswith("?") and len(s.split()) <= 25 and not _REQUEST_START.match(s)
            and bool(_AGAINST.search(s)))


def _is_reason_sentence(sentence):
    """"Because ...", or a short "It breaks ..." / "They are overwritten ..." right after the statement."""
    if _REASON_SENTENCE.match(sentence):
        return True
    return (bool(_EXPLAINING_SENTENCE.match(sentence)) and not sentence.rstrip().endswith("?")
            and len(sentence.split()) <= 25 and bool(_CAUSAL.search(sentence)))

_LEAD_INS = (
    re.compile(r"^(?:(?:ok(?:ay)?|so|and|also|please|remember|note|btw|fyi|%s)(?=\W),?:?\s+)+" % _POLITE, _I),
    re.compile(r"^(?:que\s+|qu'|dass\s+|da\s+|да\s+)(?=\w)", _I),  # what is left of "retiens que", "zapamti da"
    re.compile(r"^(?:%s),?\s+" % _FROM_NOW_ON, _I),
    re.compile(r",?\s+(?:%s)$" % _FROM_NOW_ON, _I),
    re.compile(r"^(?:odlu[čc]ili smo|dogovorili smo(?: se)?|одлучили смо|договорили смо(?: се)?)(?: da| да)?\s+", _I),
    re.compile(r"^(?:hemos decidido|decidimos|hemos acordado|acordamos)(?: que)?\s+", _I),
    re.compile(r"^(?:nous avons|on a) (?:d[ée]cid[ée]|convenu)(?:\s+(?:de|que)\s+|\s+d'|\s+qu'|\s+)", _I),
    re.compile(r"^we(?:'ve| have)? (?:just )?(?:decided|agreed|chose|settled)(?: on| to| that)?\s+", _I),
    re.compile(r"^let'?s\s+", _I),
    # "Priya decided we ...", "Sara and I agreed to ...": the name leads in like "we decided"
    re.compile(r"^%s%s\s+(?:have\s+|has\s+)?(?:decided|agreed|chose|settled)(?: on| to| that)?\s+" % (_NAMES, _SELF)),
    re.compile(r"^(?:[Pp]er|[Aa]ccording\s+to|[Pp]rema|[Ll]aut|[Ss]eg[úu]n|[Ss]elon|[Dd]'apr[èe]s)\s+(?:(?:the|our|my|dem|"
               r"der|unserem|unserer|el|la|nuestro|nuestra|le|notre)\s+(?:[^\W\d_A-Z][\w-]*\s+){0,3})?%s,?\s+" % _NAMES),
    re.compile(r",?\s+(?:per|according\s+to)\s+(?:(?:the|our|my)\s+(?:[^\W\d_A-Z][\w-]*\s+){0,3})?%s$" % _NAMES),
    re.compile(r"^(?:from now on|going forward|from here on),?\s+", _I),
    re.compile(r",?\s+(?:from now on|going forward|from here on)$", _I),
)


# "Marko je odlučio da ...", "Jana hat entschieden, dass ...", "Lucía decidió que ...", "Camille a décidé de ...".
_LEAD_INS += tuple(re.compile("^" + p.pattern[len(r"(?:^|(?<=\s))"):] + r",?\s*(?:(?:da|да|dass|que|de)\s+|qu'|d')?")
                   for p in _ATTRIBUTIONS[1:5])


def _split_sentences(block):
    """Split after . ! ? where the next sentence starts with a capital in any script (A, Č, Ш) or an opening
    quote, bracket or ¿ ¡ «; the text in between is kept exactly as written."""
    pieces = re.split(r"(?<=[.!?])(\s+)", block)
    out = [pieces[0]]
    for gap, piece in zip(pieces[1::2], pieces[2::2]):
        if piece[:1].isupper() or piece[:1] in "\"'(¿¡«":
            out.append(piece)
        else:
            out[-1] += gap + piece
    return out


def sentences(text):
    """Split text into sentences, keeping each one exactly as written."""
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*[-*•]\s)|\n", text):
        block = block.strip().lstrip("-*• ").strip()
        out.extend(s.strip() for s in _split_sentences(block) if s.strip())
    return out


def kind_of(sentence):
    s = sentence.strip()
    if s.endswith("?") or len(s.split()) < 3 or len(s) > 400:
        return None
    if _NOT_A_DECISION.search(s):
        return None
    for pattern, kind in _SHAPES:
        if pattern.search(s):
            return kind
    return None


def split_reason(sentence):
    """("Use pnpm", "npm's lockfile breaks CI") from "we decided to use pnpm, npm's lockfile breaks CI", and
    ("Stop running pnpm build locally", "it takes 10 minutes...") from "stop running pnpm build locally, it takes
    10 minutes...": a reason word, else a clause after a comma that says what goes wrong or points back at the rule."""
    s = sentence.strip().rstrip(".!")
    m = _REASON_WORD.search(s)
    if m and m.start() > 0:
        return s[: m.start()].strip(" ,;-"), s[m.end():].strip()
    for m in reversed(list(re.finditer(r"\s*(?:[,;:]|\s-+|\s—)\s+", s))):
        head, tail = s[: m.start()].strip(), s[m.end():].strip()
        if head and tail and (_CAUSAL.search(tail) or _EXPLAINING_CLAUSE.match(tail)) and kind_of(head + " x"):
            return head, tail
    return s, ""


# "until further notice" and the like end nothing: they stay in what.
_NO_END = re.compile(r"^(?:further notice|(?:i|we|you) (?:say|tell you) otherwise|told otherwise|forever|"
                     r"the end of time)$", _I)
_KEEPING = re.compile(r"(?:^|\s)(?:%s)(?=\s)" % _KEEP, _I)
# A date after a word that means "until" in Serbian, German, Spanish or French: "do 31.12.2026", "bis 31.12.2026".
_UNTIL_DATE = re.compile(r"[\s,]+((?:do|до|bis(?:\s+zum)?|hasta(?:\s+el)?|jusqu'(?:au|à))\s+%s)$" % conditions._DMY, _I)


def split_until(text, now=None):
    """(what, until) from a sentence with an end: ("Keep the v1 client", "branch redesign is merged") from "keep the
    v1 client until branch redesign is merged". The until is a condition conditions.py can check (a date in any form
    as "after YYYY-MM-DD": "until 31.12.2026", "do 31.12.2026", "until end of January"; "while file x exists" as
    "file x gone"); or, after keep / leave / stay on / stick with, any text, kept as written ("until the migration
    lands": never checked, listed until retired). Else (text, "never"): "Don't merge until CI is green" is a rule
    that holds every time, and its until is part of it."""
    m = re.search(r"[\s,]+(?:until|till|unless and until)\s+(.+)$", text, _I)
    if m:
        head, condition = text[: m.start()].strip(), m.group(1).strip()
        normal = conditions.normalize(condition, now)
        form, _ = conditions.parse(normal)
        if form not in (None, "never"):
            return head, normal if form == "after" else conditions.clean(condition)
        if _KEEPING.search(" " + head) and not _NO_END.match(conditions.clean(condition)):
            return head, conditions.clean(condition)
    m = _UNTIL_DATE.search(text)
    if m:
        normal = conditions.normalize(m.group(1), now)
        if normal.startswith("after "):
            return text[: m.start()].strip(), normal
    m = re.search(r"[\s,]+(?:while|as long as)\s+(.+)$", text, _I)
    if m:
        turned = conditions.opposite(m.group(1).strip())
        if turned:
            return text[: m.start()].strip(), turned
    return text, "never"


def clean_what(text):
    for pattern in _LEAD_INS:
        text = pattern.sub("", text).strip()
    text = text.strip(" ,;:-").rstrip(".!")
    return text[:1].upper() + text[1:] if text else text


def _you_form(sentence):
    """(kind, the sentence without its lead) for "I'd rather you never X" ("never X": a rule), "I'd rather you not X"
    ("don't X": a rule), "I'd rather you always X" (a rule), "I'd prefer you X" ("X": a preference); else None."""
    s = sentence.strip()
    m = _YOU_LEAD.match(s)
    if not m or s.endswith("?") or _NOT_A_DECISION.search(s):
        return None
    rest = m.group("rest")
    negated = re.match(r"(?:not|didn'?t|did\s+not|don'?t|do\s+not|wouldn'?t)\s+", rest, _I)
    if negated:
        return "rule", "Don't " + rest[negated.end():]
    if re.match(r"(?:never|always)\s", rest, _I):
        return "rule", rest
    return "preference", rest


def _attributed_parts(sentence):
    """Two or more decisions in one sentence, each with its own name ("Milan decided X; Petar and I agreed Y",
    "Milan decided X and Petar agreed Y"), as their parts; else [sentence]."""
    parts, last = [], 0
    for m in re.finditer(r"\s*;\s*|,?\s+and\s+", sentence):
        if (any(p.match(sentence[m.end():]) for p in _ATTRIBUTIONS[:5])
                and attributed_names(sentence[last:m.start()])):
            parts.append(sentence[last:m.start()])
            last = m.end()
    parts.append(sentence[last:])
    return parts if len(parts) > 1 and all(attributed_names(p) for p in parts) else [sentence]


def _is_choice(head):
    return bool(_CHOICE.match(_LEAD_INS[0].sub("", head.strip())))


def _reason_after_choice(head):
    """(choice, reason) for "Let's go with Lenis for smooth scroll, GSAP alone janks on Safari": a clause after a
    comma that is no list and doesn't carry on the choice ("not npm", "then push"); else None."""
    if not _is_choice(head):
        return None
    commas = list(re.finditer(r",\s+", head))
    if not commas:
        return None
    m = commas[-1]
    choice, tail = head[: m.start()].strip(), head[m.end():].strip()
    words = tail.split()
    if len(words) < 3 or words[0].lower().strip("'") in _CONTINUING or _LIST.match(tail):
        return None
    return choice, tail


def find_decisions(text):
    """Decision-shaped statements in text: [{kind, what, why, said, until, by}]. A following sentence that gives the
    reason ("Because ...", or after a choice a short sentence against the alternative: "GSAP alone janks on
    Safari") becomes the why, and is part of said. by is the names said attributes it to (attributed_names), []
    when it gives none. Two decisions in one sentence, each with its own name, are two."""
    found = []
    parts = [part for sentence in sentences(text or "") for part in _attributed_parts(sentence)]
    i = 0
    while i < len(parts):
        sentence = parts[i]
        you = _you_form(sentence)
        kind, body = you if you else (kind_of(sentence), sentence)
        if kind is None:
            i += 1
            continue
        head, why = split_reason(body)
        if not why and kind == "decision":
            after_choice = _reason_after_choice(head)
            if after_choice:
                head, why = after_choice
        said = sentence
        if not why and i + 1 < len(parts) and kind_of(parts[i + 1]) is None and _is_reason_sentence(parts[i + 1]):
            why = re.sub(r"^(?:%s)(?=\W|$)'?\s*" % _REASON_LEAD, "", parts[i + 1], flags=_I).rstrip(".!")
            said = sentence + " " + parts[i + 1]
            i += 1
        elif (not why and kind == "decision" and _is_choice(head) and i + 1 < len(parts)
              and kind_of(parts[i + 1]) is None and _against(parts[i + 1])):
            why = parts[i + 1].strip().rstrip(".!")
            said = sentence + " " + parts[i + 1]
            i += 1
        head, until = split_until(head)
        what = clean_what(head) or clean_what(body)
        found.append({"kind": kind, "what": what, "why": why, "said": said, "until": until,
                      "by": attributed_names(said)})
        i += 1
    return found
