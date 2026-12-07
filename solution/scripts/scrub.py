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

# --password hunter2, --api-key=xxx
_CLI_FLAG = re.compile(
    r"""(?i)(?<![A-Za-z0-9_-])(--?[a-z0-9-]*(?:password|passwd|token|secret|api-?key)[a-z0-9-]*(?:=|\s+))"""
    + _VALUE)

# NAME=value or NAME: value, where the name says it holds a secret: API_KEY=, TOKEN=, SECRET=, PASSWORD=,
# "client_secret": "...", password: ... Any name with KEY in capitals counts too (STRIPE_KEY=).
_SECRET_NAME = (r"(?:(?i:[a-z0-9_.-]*(?:api[_-]?key|access[_-]?key|private[_-]?key|secret|token|passw(?:or)?d"
                r"|pwd|credentials?)[a-z0-9_]*)|[A-Z0-9_]*KEY[A-Z0-9_]*)")
_KEY_VALUE = re.compile(r"""(?<![A-Za-z0-9_])(""" + _SECRET_NAME + r"""["']?\s*[=:]\s*)""" + _VALUE)

# A line that looks like it came from a .env file: NAME=value, maybe after "export".
_ENV_LINE = re.compile(r"^([ \t]*(?:export[ \t]+)?[A-Z_][A-Z0-9_]*[ \t]*=[ \t]*)(?=\S)(.+)$", re.M)

# export NAME=value anywhere in a line (a shell line quoted in a sentence).
_EXPORT = re.compile(r"(?<![A-Za-z0-9_])(export[ \t]+[A-Za-z_][A-Za-z0-9_]*=)" + _VALUE)


def scrub(text):
    """Return text with every secret replaced by [removed]. Anything that is not a string comes back unchanged."""
    if not isinstance(text, str) or not text:
        return text
    text = _PRIVATE_KEY.sub(REMOVED, text)
    text = _URL_CREDENTIALS.sub(lambda m: m.group(1) + REMOVED + "@", text)
    text = _TOKENS.sub(REMOVED, text)
    text = _BEARER.sub(lambda m: m.group(1) + REMOVED, text)
    text = _AUTHORIZATION.sub(lambda m: m.group(1) + REMOVED, text)
    text = _CLI_FLAG.sub(lambda m: m.group(1) + REMOVED, text)
    text = _KEY_VALUE.sub(lambda m: m.group(1) + REMOVED, text)
    text = _ENV_LINE.sub(lambda m: m.group(1) + REMOVED, text)
    text = _EXPORT.sub(lambda m: m.group(1) + REMOVED, text)
    return text
