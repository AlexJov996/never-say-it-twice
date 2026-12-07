"""Remove secrets from text before the plugin writes it anywhere.

scrub(text) returns the text with every secret value replaced by [removed]. It errs on the side of removing too
much: a lost word in a memory is cheap, a kept secret is not. It is idempotent: scrub(scrub(t)) == scrub(t).

Python 3.9+, standard library only.
"""
import re

REMOVED = "[removed]"

# A whole PEM private key block, up to its END line, or to the end of the text if the END line was cut off.
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S)

# A user and password before the @ in a URL -> scheme://[removed]@host. The user goes too: ./check flags any
# URL that still has a user, a colon and something before the @.
_URL_CREDENTIALS = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")

# Tokens recognisable on their own. The first six are the ones ./check looks for.
_TOKENS = re.compile("|".join(r"(?<![A-Za-z0-9_])" + p for p in (
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}",                            # Anthropic / OpenAI keys
    r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}",                  # GitHub tokens
    r"github_pat_[A-Za-z0-9_]{30,}",                              # GitHub fine-grained tokens
    r"npm_[A-Za-z0-9]{30,}",                                      # npm tokens
    r"AKIA[0-9A-Z]{16}",                                          # AWS access key ids
    r"xox[abprs]-[A-Za-z0-9-]{10,}",                              # Slack tokens
    r"(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}",               # Stripe keys
    r"AIza[0-9A-Za-z_-]{35}",                                     # Google API keys
    r"glpat-[A-Za-z0-9_-]{20,}",                                  # GitLab tokens
    r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",  # JWTs
)))

# Bearer <token> -> Bearer [removed]
_BEARER = re.compile(r"\b([Bb]earer\s+)[A-Za-z0-9._~+/=-]{20,}")

# The value of a secret: [removed] itself (so a second pass changes nothing), a quoted string, an opening quote
# that never closes (everything to the end of the line), or a bare word.
_VALUE = r"""(?:\[removed\]|"[^"\n]*"|'[^'\n]*'|["'][^\n]*|[^\s"'\\,;&)}\]<>]+)"""

# Authorization: Basic xxx / Authorization: Bearer xxx
_AUTHORIZATION = re.compile(
    r"""(?i)(authorization["']?\s*[:=]\s*)(?:(?:bearer|basic|token)\s+)?""" + _VALUE)

# --password s3cret, --api-key=xxx
_CLI_FLAG = re.compile(
    r"""(?i)(?<![A-Za-z0-9_-])(--?[a-z0-9-]*(?:password|passwd|token|secret|api-?key)[a-z0-9-]*(?:=|\s+))"""
    + _VALUE)

# NAME=value or NAME: value, where the name says it holds a secret: API_KEY=, TOKEN=, SECRET=, PASSWORD=,
# "client_secret": "...", password: ... Any name with KEY in capitals counts too (STRIPE_KEY=).
_SECRET_NAME = (r"(?:(?i:[a-z0-9_.-]*(?:api[_-]?key|access[_-]?key|private[_-]?key|secret|token|passw(?:or)?d"
                r"|pwd|credentials?)[a-z0-9_]*)|[A-Z0-9_]*KEY[A-Z0-9_]*)")
_SECRET_NAME_ONLY = re.compile(_SECRET_NAME)
_KEY_VALUE = re.compile(r"""(?<![A-Za-z0-9_])(""" + _SECRET_NAME + r"""["']?\s*[=:]\s*)""" + _VALUE)

# A line that looks like it came from a .env file: NAME=value, maybe after "export".
_ENV_LINE = re.compile(r"^([ \t]*(?:export[ \t]+)?[A-Z_][A-Z0-9_]*[ \t]*=[ \t]*)(?=\S)(.+)$", re.M)

# export NAME=value anywhere in a line (a shell line quoted in a sentence).
_EXPORT = re.compile(r"(?<![A-Za-z0-9_])(export[ \t]+[A-Za-z_][A-Za-z0-9_]*=)" + _VALUE)


# A line holding "=" followed by a long value of mixed letters and digits (more than 16 characters): whatever its
# name, that is most likely a key or token, so the whole line goes. A line that starts with a field name
# ("what: ...", "- said: ...") keeps the name, so a record stays readable; the rest of the line goes.
_LONG_VALUE = re.compile(r"""=[ \t]*["']?(?=[A-Za-z0-9+/_.~-]*[A-Za-z])(?=[A-Za-z0-9+/_.~-]*[0-9])[A-Za-z0-9+/_.~-]{17,}""")
_FIELD_PREFIX = re.compile(r"^([ \t]*(?:- )?[A-Za-z_][A-Za-z0-9_.-]*:[ \t])")


def _drop_long_value_lines(text):
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if _LONG_VALUE.search(line):
            m = _FIELD_PREFIX.match(line)
            lines[i] = (m.group(1) if m else "") + REMOVED
    return "\n".join(lines)


# Values from the project's .env files: a value whose name says it is a secret (DB_PASSWORD=s3cret), or that
# looks random, is removed wherever it appears, also in plain words ("the password is s3cret").
_ENV_FILES = (".env", ".env.local", ".env.development", ".env.production", ".env.test", ".env.staging")
_ENV_ASSIGN = re.compile(r"^[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*(.*?)[ \t]*$")


def env_secrets(root):
    """The secret-looking values in root's .env files (the files themselves are never copied anywhere)."""
    import os
    found = []
    if not root:
        return found
    for name in _ENV_FILES:
        path = os.path.join(root, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            m = _ENV_ASSIGN.match(line)
            if not m:
                continue
            key, value = m.group(1), m.group(2).strip().strip("'\"")
            if len(value) < 4 or value == REMOVED:
                continue
            randomish = len(value) >= 8 and re.search(r"[A-Za-z]", value) and re.search(r"[0-9]", value)
            if _SECRET_NAME_ONLY.fullmatch(key) or randomish:
                found.append(value)
    return sorted(set(found), key=len, reverse=True)


def scrub(text, secrets=()):
    """Return text with every secret replaced by [removed]. Anything that is not a string comes back unchanged.
    secrets: exact values to remove too (env_secrets(root) gives the ones in the project's .env files)."""
    if not isinstance(text, str) or not text:
        return text
    for value in secrets or ():
        if value and value != REMOVED:
            text = text.replace(value, REMOVED)
    text = _PRIVATE_KEY.sub(REMOVED, text)
    text = _drop_long_value_lines(text)
    text = _URL_CREDENTIALS.sub(lambda m: m.group(1) + REMOVED + "@", text)
    text = _TOKENS.sub(REMOVED, text)
    text = _BEARER.sub(lambda m: m.group(1) + REMOVED, text)
    text = _AUTHORIZATION.sub(lambda m: m.group(1) + REMOVED, text)
    text = _CLI_FLAG.sub(lambda m: m.group(1) + REMOVED, text)
    text = _KEY_VALUE.sub(lambda m: m.group(1) + REMOVED, text)
    text = _ENV_LINE.sub(lambda m: m.group(1) + REMOVED, text)
    text = _EXPORT.sub(lambda m: m.group(1) + REMOVED, text)
    return text
