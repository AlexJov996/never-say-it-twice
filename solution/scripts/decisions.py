"""Find decision-shaped statements in what the person wrote, without a model call.

find_decisions(text) returns one dict per statement: kind, what, why, said (the exact words, as written) and
until (a condition conditions.py can check, lifted out of what, or "never").
It is deliberately cautious: questions, "I don't know"-style sentences and short fragments are not decisions.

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

# Sentences that look like rules but are not ("I don't know", "don't worry").
_NOT_A_DECISION = re.compile(
    r"\b(?:i|you|we) (?:don'?t|do not) (?:know|think|understand|see|get|remember|care|mind)\b"
    r"|\bdon'?t (?:worry|bother|know)\b|\bnever ?mind\b|\bwhy (?:do|does|did|don'?t)\b", _I)

# A clause that gives a reason, after a comma, semicolon or dash.
_CAUSAL = re.compile(
    r"\b(?:break|breaks|broke|broken|fail|fails|failed|failing|crash|crashes|crashed|is|are|was|were|cause|causes|"
    r"caused|won'?t|can'?t|doesn'?t|isn'?t|aren'?t|makes?|made|needs?|requires?|slows?|keeps?|leaks?|"
    r"conflicts?|corrupts?|times? out|(?:re|over)writes?|(?:re|over)written|deletes?|deleted|loses?|lost|wipes?|resets?)\b", _I)
_REASON_WORD = re.compile(r"\s*(?:,\s*|;\s*|\s+-+\s+|\s+)(?:because|since|so that|due to|otherwise)\b\s*", _I)
_REASON_SENTENCE = re.compile(r"^(?:because|that'?s because|since|the reason is|otherwise|it'?s because)\b", _I)
_EXPLAINING_SENTENCE = re.compile(r"^(?:it|they|that|this|those|these)\b", _I)


def _is_reason_sentence(sentence):
    """"Because ...", or a short "It breaks ..." / "They are overwritten ..." right after the statement."""
    if _REASON_SENTENCE.match(sentence):
        return True
    return (bool(_EXPLAINING_SENTENCE.match(sentence)) and not sentence.rstrip().endswith("?")
            and len(sentence.split()) <= 25 and bool(_CAUSAL.search(sentence)))

_LEAD_INS = (
    re.compile(r"^(?:(?:ok(?:ay)?|so|and|also|please|remember|note|btw|fyi),?\s+)+", _I),
    re.compile(r"^we(?:'ve| have)? (?:just )?(?:decided|agreed|chose|settled)(?: on| to| that)?\s+", _I),
    re.compile(r"^let'?s\s+", _I),
    re.compile(r"^(?:from now on|going forward|from here on),?\s+", _I),
    re.compile(r",?\s+(?:from now on|going forward|from here on)$", _I),
)


def sentences(text):
    """Split text into sentences, keeping each one exactly as written."""
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*[-*•]\s)|\n", text):
        block = block.strip().lstrip("-*• ").strip()
        out.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", block) if s.strip())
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
    """("Use pnpm", "npm's lockfile breaks CI") from "we decided to use pnpm, npm's lockfile breaks CI"."""
    s = sentence.strip().rstrip(".!")
    m = _REASON_WORD.search(s)
    if m and m.start() > 0:
        return s[: m.start()].strip(" ,;-"), s[m.end():].strip()
    for m in reversed(list(re.finditer(r"\s*(?:[,;:]|\s-+|\s—)\s+", s))):
        head, tail = s[: m.start()].strip(), s[m.end():].strip()
        if head and tail and _CAUSAL.search(tail) and kind_of(head + " x"):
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
            why = re.sub(r"^(?:that'?s because|it'?s because|because|since|the reason is)\s*", "", parts[i + 1],
                         flags=_I).rstrip(".!")
            said = sentence + " " + parts[i + 1]
            i += 1
        head, until = split_until(head)
        what = clean_what(head) or clean_what(sentence)
        found.append({"kind": kind, "what": what, "why": why, "said": said, "until": until})
        i += 1
    return found
