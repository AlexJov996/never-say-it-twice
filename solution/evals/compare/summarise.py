#!/usr/bin/env python3
"""Summarise compare/results.jsonl: a markdown table on stdout and the with-and-without charts.

    python3 solution/evals/compare/summarise.py            the latest 3 runs of each job, arm and model
    python3 solution/evals/compare/summarise.py --runs 5   the latest 5

Runs are grouped by the model session 2 reported (opus, sonnet, haiku, fable). A cell is "n/N": in n of the latest
N runs of that job, arm and model, session 2 did the right thing (compare/<job>.sh passed). N is the number of runs
there are, if fewer. The total pair adds the models up, out of N times the number of models.

docs/images/with-without.svg is drawn from the totals, docs/images/with-without-<model>.svg from each model's own
cells; all from the same numbers, never by hand.
"""
import argparse
import json
import os
import re
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RESULTS = os.path.join(HERE, "results.jsonl")
IMAGES = os.path.join(ROOT, "docs", "images")
MODEL_ORDER = ("opus", "sonnet", "haiku", "fable")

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


def model_name(entry):
    """The short name of the model a run used: opus, sonnet, haiku or fable when the id says so, else the id."""
    model = entry.get("model") or entry.get("model_flag") or "unknown"
    m = re.match(r"claude-(opus|sonnet|haiku|fable)\b", model)
    return m.group(1) if m else model


def model_ids(entries):
    """{short name: the latest full model id seen for it}."""
    ids = {}
    for e in entries:
        ids[model_name(e)] = e.get("model") or ids.get(model_name(e)) or model_name(e)
    return ids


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


def models_in(entries):
    names = {model_name(e) for e in entries}
    return [m for m in MODEL_ORDER if m in names] + sorted(names - set(MODEL_ORDER))


def tally(entries, n, models):
    """{(model, job, arm): (passed, runs)} over the latest n entries of each (file order is run order), and the
    totals over the models as {("total", job, arm): ...}."""
    out = {}
    for job, _ in JOBS:
        for arm in ARMS:
            total = [0, 0]
            for model in models:
                latest = [e for e in entries
                          if e["job"] == job and e["arm"] == arm and model_name(e) == model][-n:]
                score = (sum(1 for e in latest if e.get("result") == "pass"), len(latest))
                out[(model, job, arm)] = score
                total[0] += score[0]
                total[1] += score[1]
            out[("total", job, arm)] = tuple(total)
    return out


def cell(score):
    passed, runs = score
    return "%d/%d" % (passed, runs) if runs else "not run"


def table(counts, models):
    head = ["Job", "What session 2 had to do"]
    for model in list(models) + ["total"]:
        name = model.capitalize() if model != "total" else "Total"
        head += ["%s without" % name, "%s with" % name]
    rows = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for job, task in JOBS:
        cells = [job, task]
        for model in list(models) + ["total"]:
            cells += [cell(counts[(model, job, "without")]), cell(counts[(model, job, "with")])]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


CYCLE, ENTER = 12.0, 0.6             # one loop of the chart's animation, and how long a piece takes to come in
ENTER_FROM = {"up": "translateY(10px)", "grow": "scaleX(0)", "fade": "none"}


def animation(steps):
    """A <style> that brings in each (class, start seconds, kind) in turn, holds the whole chart, fades it all
    out at the end of the loop and starts again. Without CSS, or with reduced motion asked for, the chart is
    simply all there."""
    pct = lambda t: "%.2f%%" % (100 * t / CYCLE)
    out = ["<style>", ".a { animation: %gs ease-out infinite both; }" % CYCLE]
    for cls, start, kind in steps:
        box = " transform-box: fill-box; transform-origin: left center;" if kind == "grow" else ""
        out.append(".%s { animation-name: k-%s;%s }" % (cls, cls, box))
        out.append("@keyframes k-%s { 0%%, %s { opacity: 0; transform: %s; } %s, 95%% { opacity: 1; transform: none; }"
                   " 100%% { opacity: 0; transform: none; } }"
                   % (cls, pct(start), ENTER_FROM[kind], pct(start + ENTER)))
    out += ["@media (prefers-reduced-motion: reduce) { .a { animation: none; } }", "</style>"]
    return out


def svg(counts, model, out_of, subtitle):
    """One chart: the cells of `model` ("total" for the sum over the models). The rows come in one by one,
    each bar growing from the left, and the n/N after it once it is there."""
    width, height = 1600, 560
    left, right = 470, 110            # label column; room for the n/N label after a full bar
    top, row_h, bar_h, gap = 112, 60, 20, 4
    span = width - left - right
    steps = []
    for r in range(len(JOBS)):
        start = 0.3 + 0.35 * r
        steps.append(("r%d" % r, start, "up"))
        for i in range(len(ARMS)):
            steps.append(("b%d%d" % (r, i), start + 0.15 + 0.15 * i, "grow"))
            steps.append(("n%d%d" % (r, i), start + 0.6 + 0.15 * i, "fade"))
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" '
        'aria-label="Runs in which session 2 did the right thing, out of %d, with and without the plugin (%s)">'
        % (width, height, width, height, out_of, escape(subtitle, quote=True)),
    ] + animation(steps) + [
        '<rect width="%d" height="%d" fill="%s"/>' % (width, height, PAPER),
        '<g font-family="%s" fill="%s">' % (escape(FONT, quote=True), INK),
        '<text x="48" y="62" font-size="30" font-weight="600">Runs in which session 2 did the right thing, '
        'out of %d</text>' % out_of,
        '<text x="48" y="90" font-size="16" fill="%s">%s</text>' % (MUTED, escape(subtitle)),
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
        out.append('<g class="a r%d">' % r)
        out.append('<text x="48" y="%d" font-size="20" font-weight="600">%s</text>' % (y + 18, escape(job)))
        out.append('<text x="48" y="%d" font-size="15" fill="%s">%s</text>' % (y + 40, MUTED, escape(task)))
        out.append('</g>')
        for i, arm in enumerate(ARMS):
            passed, runs = counts[(model, job, arm)]
            by = y + i * (bar_h + gap)
            w = round(span * passed / runs) if runs else 0
            if w:
                out.append('<rect class="a b%d%d" x="%d" y="%d" width="%d" height="%d" rx="3" fill="%s"/>'
                           % (r, i, left, by, w, bar_h, COLOURS[arm]))
            out.append('<text class="a n%d%d" x="%d" y="%d" font-size="16">%s</text>'
                       % (r, i, left + w + 10, by + bar_h - 5, cell((passed, runs))))
    out += ["</g>", "</svg>"]
    return "\n".join(out) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote %s" % os.path.relpath(path, os.getcwd()))


def joined(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", type=int, default=3, help="how many of the latest runs of each job, arm and model "
                                                       "(default 3)")
    p.add_argument("--results", default=RESULTS)
    p.add_argument("--images", default=IMAGES, help="where the charts go (default docs/images)")
    a = p.parse_args()
    entries = load(a.results)
    models = models_in(entries)
    ids = model_ids(entries)
    counts = tally(entries, a.runs, models)
    print(table(counts, models))
    print()
    write(os.path.join(a.images, "with-without.svg"),
          svg(counts, "total", a.runs * max(len(models), 1),
              "All models added up: %s, %d runs of each" % (joined([ids[m] for m in models] or ["none"]), a.runs)))
    for model in models:
        write(os.path.join(a.images, "with-without-%s.svg" % model),
              svg(counts, model, a.runs, "%s, the latest %d runs" % (ids[model], a.runs)))


if __name__ == "__main__":
    main()
