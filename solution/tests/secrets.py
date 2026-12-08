"""Fake secrets for the tests, one of each kind scrub() must catch.

They are built from pieces at runtime so that no file in this repo holds a whole secret: ./check greps every file
before hand-in and would (rightly) fail on a literal one. None of these is a real credential.
"""
import re

# name -> (text as it might appear, the secret part that must never reach disk)
_ANTHROPIC = "sk-" + "ant-" + "api03-" + "Ab1Cd2" * 6
_OPENAI = "sk-" + "proj-" + "Xy9Zw8" * 5
_GITHUB = "gh" + "p_" + "A1b2C3d4" * 5
_GITHUB_OAUTH = "gh" + "o_" + "Q9w8E7r6" * 5
_GITHUB_PAT = "github_" + "pat_" + "11ABCD2EF_" + "x7Y8z9" * 6
_NPM = "np" + "m_" + "Zz9Yy8Xx7" * 4
_AWS = "AK" + "IA" + "QWERTYUIOP234567"
_SLACK = "xo" + "xb-" + "1234567890-0987654321-" + "AbCdEf" * 3
_KEY_BODY = "MIIEowIBAAKCAQEA" + "q1w2e3r4t5y6" * 4
_PRIVATE_KEY = ("-----" + "BEGIN RSA PRIVATE KEY" + "-----\n" + _KEY_BODY + "\n" + _KEY_BODY[::-1] + "\n"
                "-----" + "END RSA PRIVATE KEY" + "-----")
_URL_PASSWORD = "hunter2" + "Sup3r"
_BEARER = "eyJhbGciOi" + "Ab12Cd34Ef56" * 3
_PLAIN = "correct" + "horse" + "battery"

SECRETS = {
    "anthropic key": ("export ANTHROPIC_KEY in your shell, the key is " + _ANTHROPIC, _ANTHROPIC),
    "openai key": ("use " + _OPENAI + " for the bot", _OPENAI),
    "github token": ("git push https://" + _GITHUB + "@github.com/acme/app", _GITHUB),
    "github oauth token": ("token " + _GITHUB_OAUTH, _GITHUB_OAUTH),
    "github fine-grained token": ("GH token is " + _GITHUB_PAT, _GITHUB_PAT),
    "npm token": ("//registry.npmjs.org/:_authToken " + _NPM, _NPM),
    "aws access key": ("aws id " + _AWS + " in eu-west-1", _AWS),
    "slack token": ("post with " + _SLACK, _SLACK),
    "private key block": ("deploy key:\n" + _PRIVATE_KEY + "\nkeep it safe", _KEY_BODY),
    "url credentials": ("postgres://admin:" + _URL_PASSWORD + "@db.internal:5432/app", _URL_PASSWORD),
    "bearer token": ("curl -H 'Authorization: Bearer " + _BEARER + "' https://api.example.com", _BEARER),
    "KEY=": ("run with STRIPE_KEY=" + _PLAIN + "x1y npm start", _PLAIN + "x1y"),
    "TOKEN=": ("set TOKEN=" + _PLAIN + "x2y before deploying", _PLAIN + "x2y"),
    "SECRET=": ("the app reads SECRET=" + _PLAIN + "x3y at boot", _PLAIN + "x3y"),
    "PASSWORD=": ("mysql needs PASSWORD=" + _PLAIN + "x4y here", _PLAIN + "x4y"),
    "API_KEY=": ("call it with API_KEY=" + _PLAIN + "x5y", _PLAIN + "x5y"),
    "quoted password": ('password: "' + _PLAIN + ' x6y"', _PLAIN + " x6y"),
    "json secret": ('{"client_secret": "' + _PLAIN + 'x7y", "id": 3}', _PLAIN + "x7y"),
    "cli flag": ("mysql -u root --password=" + _PLAIN + "x8y app", _PLAIN + "x8y"),
    ".env line": ("from .env:\nDATABASE_URL=mysql://db/" + _PLAIN + "x9y\nDEBUG=" + _PLAIN + "x10y",
                  _PLAIN + "x9y"),
    ".env second line": ("from .env:\nDATABASE_URL=mysql://db/" + _PLAIN + "x9y\nDEBUG=" + _PLAIN + "x10y",
                         _PLAIN + "x10y"),
    ".env export line": ("export SESSION_SIGNING=" + _PLAIN + "x11y", _PLAIN + "x11y"),
    "export in a sentence": ("first run export SIGNING_SALT=" + _PLAIN + "x12y then start", _PLAIN + "x12y"),
    "long value in a sentence": ("the host comes from SITE_ID=" + _PLAIN + "x13y from now on", _PLAIN + "x13y"),
}

# The patterns ./check greps for before hand-in (same regexes, Python syntax).
CHECK_PATTERNS = re.compile(
    r"sk-(ant-)?[A-Za-z0-9_-]{20,}|(ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|npm_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|[Bb]earer [A-Za-z0-9._~+/-]{20,}")
