"""Find decision-shaped statements in what the person wrote, without a model call.

find_decisions(text) returns one dict per statement: kind, what, why, said (the exact words, as written) and
until (a condition conditions.py can check, lifted out of what, or "never").
It is deliberately cautious: questions, "I don't know"-style sentences and short fragments are not decisions.
Besides English it knows the common shapes in Serbian (Latin and Cyrillic, with or without diacritics), German,
Spanish and French: "od sada", "ab sofort", "a partir de ahora", "désormais"; always / never; "we decided"; the
reason words (jer, weil, porque, parce que). what and why stay in the language they were written in.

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
    re.compile(r"^(?:from now on|going forward|from here on),?\s+", _I),
    re.compile(r",?\s+(?:from now on|going forward|from here on)$", _I),
)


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


def split_until(text):
    """("Keep the v1 client", "branch redesign merged") from "keep the v1 client until branch redesign is merged",
    when the condition is one conditions.py can check; else (text, "never")."""
    m = re.search(r"[\s,]+(?:until|till|unless and until)\s+(.+)$", text, _I)
    if m:
        form, _ = conditions.parse(m.group(1))
        if form not in (None, "never"):
            return text[: m.start()].strip(), conditions.clean(m.group(1))
    return text, "never"


def clean_what(text):
    for pattern in _LEAD_INS:
        text = pattern.sub("", text).strip()
    text = text.strip(" ,;:-").rstrip(".!")
    return text[:1].upper() + text[1:] if text else text


def find_decisions(text):
    """Decision-shaped statements in text: [{kind, what, why, said, until}]. A following sentence that gives the reason
    ("Because ...") becomes the why, and is part of said."""
    found = []
    parts = sentences(text or "")
    i = 0
    while i < len(parts):
        sentence = parts[i]
        kind = kind_of(sentence)
        if kind is None:
            i += 1
            continue
        head, why = split_reason(sentence)
        said = sentence
        if not why and i + 1 < len(parts) and kind_of(parts[i + 1]) is None and _is_reason_sentence(parts[i + 1]):
            why = re.sub(r"^(?:%s)(?=\W|$)'?\s*" % _REASON_LEAD, "", parts[i + 1], flags=_I).rstrip(".!")
            said = sentence + " " + parts[i + 1]
            i += 1
        head, until = split_until(head)
        what = clean_what(head) or clean_what(sentence)
        found.append({"kind": kind, "what": what, "why": why, "said": said, "until": until})
        i += 1
    return found
