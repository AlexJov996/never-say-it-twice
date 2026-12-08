"""Keep secret files out of what the plugin captures.

When a prompt holds something to remember, the plugin asks Claude to save it (UserPromptSubmit). From then until the
turn ends, Claude is on the plugin's capture path: a Read of a file that holds secrets (.env, .env.*, .envrc, *.pem,
credentials*, .netrc; not a template such as .env.example) is refused, so no secret can slip from that file into a
record. The mark is a file per session in .claude/memory/.capture/ (git-ignored); it is cleared when the turn ends
(Stop) or by a prompt with nothing to save.

Python 3.9+, standard library only.
"""
import fnmatch
import os
import re
import time

import decisions
import scrub
import store

# The templates that hold no real values (.env.example, credentials.example.json, .env.dist) are left out: see
# scrub.TEMPLATE_NAME.
SECRET_FILES = (".env", ".env.*", ".envrc", "*.pem", "credentials*", ".netrc")
MAX_AGE = 2 * 3600  # a mark left by a turn that never reached Stop stops counting after two hours
REMEMBER_WORDS = re.compile(r"(?:^|\W)(?:remember|memori[sz]e|note (?:that|this|down)|keep in mind|from now on|"
                            r"don'?t forget|write (?:that|this) down|save (?:that|this)|"
                            # Serbian (Latin, Cyrillic), German, Spanish, French
                            r"zapamti(?:te)?|запамти(?:те)?|ne zaboravi|не заборави|merk(?:e)? dir|vergiss nicht|"
                            r"denk daran|recuerda|no olvides|ten en cuenta|retiens|rappelle-toi|n'oublie pas|"
                            r"souviens-toi)(?=\W|$)", re.I)


def is_secret_file(path):
    name = os.path.basename(str(path or "").replace("\\", "/").rstrip("/"))
    return (bool(name) and any(fnmatch.fnmatchcase(name, p) for p in SECRET_FILES)
            and not scrub.TEMPLATE_NAME.search(name))


def wants_capture(prompt):
    prompt = prompt or ""
    return bool(REMEMBER_WORDS.search(prompt) or decisions.find_decisions(prompt))


def _path(root, session):
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(session or "")) or "unknown"
    return os.path.join(store.memory_dir(root), ".capture", safe)


def mark(root, session):
    store.ensure_store(root)
    store._write_text(_path(root, session), store.now_utc() + "\n")


def clear(root, session):
    try:
        os.unlink(_path(root, session))
    except OSError:
        pass


def active(root, session):
    try:
        return time.time() - os.path.getmtime(_path(root, session)) < MAX_AGE
    except OSError:
        return False
