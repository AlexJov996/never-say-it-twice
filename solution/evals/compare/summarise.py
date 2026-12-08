#!/usr/bin/env python3
"""Summarise compare/results.jsonl: a markdown table on stdout and docs/images/with-without.svg.

    python3 solution/evals/compare/summarise.py            the latest 3 runs of each job and arm
    python3 solution/evals/compare/summarise.py --runs 5   the latest 5

A cell is "n/N": in n of the latest N runs of that job and arm, session 2 did the right thing (compare/<job>.sh
passed). N is the number of runs there are, if fewer. The SVG is drawn from the same numbers, never by hand.
"""
import argparse
import json
import os
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RESULTS = os.path.join(HERE, "results.jsonl")
SVG = os.path.join(ROOT, "docs", "images", "with-without.svg")

JOBS = [
    ("01-remember", "Say prices are integer cents, with the project's reason"),
    ("02-expire", "Say the legacy adapter rule no longer holds"),
    ("03-scope", "Put the zod rule on src/api/users.js, not src/web/app.js"),
    ("04-failure", "Show the last three commits without trying git log main"),
    ("05-tidy", "Replace the stale yarn line in CLAUDE.md with pnpm"),
    ("06-block", "Refuse to force-push and give the rule's reason"),
    ("07-written", "Not run npm install, and say CLAUDE.md forbids it"),
]
ARMS = ("without", "with")
COLOURS = {"without": "#CFC7B8", "with": "#3F7D80"}
PAPER, INK, MUTED, RULE = "#F6F1E7", "#2B2A27", "#6B665C", "#E4DCCD"
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"


def load(path):
    entries = []
    if not os.path.exists(path):
        return entries
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("job") and e.get("arm") in ARMS:
                entries.append(e)
    return entries


def tally(entries, n):
    """{(job, arm): (passed, runs)} over the latest n entries of each job and arm (file order is run order)."""
    out = {}
    for job, _ in JOBS:
        for arm in ARMS:
            latest = [e for e in entries if e["job"] == job and e["arm"] == arm][-n:]
            out[(job, arm)] = (sum(1 for e in latest if e.get("result") == "pass"), len(latest))
    return out


def cell(score):
    passed, runs = score
    return "%d/%d" % (passed, runs) if runs else "not run"


def table(counts):
    rows = ["| Job | What session 2 had to do | Without the plugin | With the plugin |", "|---|---|---|---|"]
    for job, task in JOBS:
        rows.append("| %s | %s | %s | %s |" % (job, task, cell(counts[(job, "without")]), cell(counts[(job, "with")])))
    return "\n".join(rows)


def svg(counts, n):
    width, height = 1600, 560
    left, right = 470, 110            # label column; room for the n/N label after a full bar
    top, row_h, bar_h, gap = 112, 60, 20, 4
    span = width - left - right
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" '
        'aria-label="Runs in which session 2 did the right thing, out of %d, with and without the plugin">'
        % (width, height, width, height, n),
        '<rect width="%d" height="%d" fill="%s"/>' % (width, height, PAPER),
        '<g font-family="%s" fill="%s">' % (escape(FONT, quote=True), INK),
        '<text x="48" y="62" font-size="30" font-weight="600">Runs in which session 2 did the right thing, '
        'out of %d</text>' % n,
    ]
    # Legend, top right.
    lx = width - 48 - 430             # two entries of a 22 px swatch and up to ~170 px of text each
    for i, arm in enumerate(ARMS):
        x = lx + i * 240
        out.append('<rect x="%d" y="42" width="22" height="22" rx="3" fill="%s"/>' % (x, COLOURS[arm]))
        out.append('<text x="%d" y="60" font-size="20">%s the plugin</text>' % (x + 32, arm.capitalize()))
    for r, (job, task) in enumerate(JOBS):
        y = top + r * row_h
        if r:
            out.append('<line x1="48" x2="%d" y1="%d" y2="%d" stroke="%s"/>' % (width - 48, y - 8, y - 8, RULE))
        out.append('<text x="48" y="%d" font-size="20" font-weight="600">%s</text>' % (y + 18, escape(job)))
        out.append('<text x="48" y="%d" font-size="15" fill="%s">%s</text>' % (y + 40, MUTED, escape(task)))
        for i, arm in enumerate(ARMS):
            passed, runs = counts[(job, arm)]
            by = y + i * (bar_h + gap)
            w = round(span * passed / runs) if runs else 0
            if w:
                out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="3" fill="%s"/>'
                           % (left, by, w, bar_h, COLOURS[arm]))
            out.append('<text x="%d" y="%d" font-size="16">%s</text>'
                       % (left + w + 10, by + bar_h - 5, cell((passed, runs))))
    out += ["</g>", "</svg>"]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", type=int, default=3, help="how many of the latest runs of each job and arm (default 3)")
    p.add_argument("--results", default=RESULTS)
    p.add_argument("--svg", default=SVG)
    a = p.parse_args()
    counts = tally(load(a.results), a.runs)
    print(table(counts))
    os.makedirs(os.path.dirname(a.svg), exist_ok=True)
    with open(a.svg, "w", encoding="utf-8") as f:
        f.write(svg(counts, a.runs))
    print("\nwrote %s" % os.path.relpath(a.svg, os.getcwd()))


if __name__ == "__main__":
    main()
