#!/usr/bin/env python3
"""Card DP (DEVPERF.md): the dev-channel CLI with aspire-skills dev-perf, against the program's pin.

Reads results/trials.jsonl (rounds dp, dpc, dp-terra, dpc-terra) and writes results/dp.md:
  1. every cell of both runs (n, passes, median agent seconds and input tokens, x raw of its own run, skill loads)
  2. within-run comparisons in `dp` (E2, E3, E4, delivery): ratio of median agent seconds, exact two-sided
     Mann-Whitney p (stats.py), bootstrap 90 % interval of the ratio; same for input tokens
  3. cross-run comparisons (E1, E5): (arm / raw in dp) / (arm / raw in dpc), bootstrap 90 % interval with the four
     samples resampled independently
  4. branch-arm delivery evidence: every aspire-devperf-branch* trial's skills tree digest must equal the dev-perf
     7669d87a tree, from /logs/verifier/plugin-evidence.txt in the extracted artifacts
  6. DPW (aspire-skills#265, rounds dpw and dpw-terra): cold-start wait forms (`--all`, several names, one name)
     read from each trial's copilot-cli.jsonl, time and tokens against the dev-perf branch, tree digests
  5. DPD (confirming run, rounds dpd and dpd-terra): its cells, D1/D2 pairs, D3 (aspire-diagnose loads) and the
     tree digest of each branch arm (the -diag arms: dev-perf 7669d87a + common/skills/new)

  dp_report.py [--out results/dp.md]
"""
import argparse
import glob
import json
import os
import random
import re
import statistics
import sys
import zlib
from collections import defaultdict
from pathlib import Path

SUITE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SUITE / "tools"))
from stats import mann_whitney, bootstrap_ratio  # noqa: E402

EXPECTED_TREE = "ac3727f8fac375fc5fcfe78b6e033d18ffdb38ef8804457c1bddb5cafaa360f0"
EXTRACTED = Path(os.environ.get("TELEMETRY_DATA_DIR", Path.home() / ".aspire-bench/telemetry-runs")) / "extracted"
EXPECTED_TREE_DIAG = "ef84037fc73d54df7be01872856b7f551ea2fdc546e917b5eb1cff5a6955e6d1"
ROUNDS = {"dp": ("dp", "gpt-6-luna"), "dpc": ("dpc", "gpt-6-luna"),
          "dp-terra": ("dp", "gpt-6.1-terra"), "dpc-terra": ("dpc", "gpt-6.1-terra"),
          "dpd": ("dpd", "gpt-6-luna"), "dpd-terra": ("dpd", "gpt-6.1-terra"),
          "dpw": ("dpw", "gpt-6-luna"), "dpw-terra": ("dpw", "gpt-6.1-terra"),
          "dpw2": ("dpw2", "gpt-6-luna"), "dpw2-terra": ("dpw2", "gpt-6.1-terra")}
EXPECTED_TREE_PR265 = "1495d952e96ea5e029e29ac6d629f766f42d2d753f294fb88b901bd286fb5e31"
DPD_ARMS = ["aspire-devperf-branch", "aspire-devperf-branch-mcp", "aspire-devperf-branch-diag",
            "aspire-devperf-branch-diag-mcp"]
DPD_PAIRS = [("D1 + aspire-diagnose", "aspire-devperf-branch-diag", "aspire-devperf-branch"),
             ("D1 + aspire-diagnose, MCP", "aspire-devperf-branch-diag-mcp", "aspire-devperf-branch-mcp")]
SCENARIOS = ["slow-sql", "read-only", "slow-redis", "cold-start", "stuck-db", "restart-change", "port-conflict"]
ARM_ORDER = ["raw", "aspire-cli", "aspire-cli-init", "aspire-skills", "aspire-skills-mcp", "aspire-lean",
             "aspire-devperf", "aspire-devperf-mcp", "aspire-devperf-diag", "aspire-devperf-init",
             "aspire-devperf-mcp-init", "aspire-devperf-branch", "aspire-devperf-branch-mcp"]
WITHIN = [  # (label, A, B): A / B inside dp
    ("E2 dev-perf vs v0.0.6", "aspire-devperf", "aspire-skills"),
    ("E2 dev-perf vs v0.0.6, MCP", "aspire-devperf-mcp", "aspire-skills-mcp"),
    ("E3 AGENTS.md, no skills", "aspire-cli-init", "aspire-cli"),
    ("E3 AGENTS.md, dev-perf", "aspire-devperf-init", "aspire-devperf"),
    ("E4 dev-perf vs lean", "aspire-devperf", "aspire-lean"),
    ("E4 + aspire-diagnose", "aspire-devperf-diag", "aspire-devperf"),
    ("E4 + aspire-diagnose vs lean", "aspire-devperf-diag", "aspire-lean"),
    ("Delivery: branch vs copy + AGENTS.md", "aspire-devperf-branch", "aspire-devperf-init"),
    ("Delivery: branch vs copy + AGENTS.md, MCP", "aspire-devperf-branch-mcp", "aspire-devperf-mcp-init"),
    ("Branch vs v0.0.6 (same CLI)", "aspire-devperf-branch", "aspire-skills"),
    ("Branch vs v0.0.6 (same CLI), MCP", "aspire-devperf-branch-mcp", "aspire-skills-mcp"),
    ("Branch vs lean", "aspire-devperf-branch", "aspire-lean"),
]
CROSS = [  # (label, arm in dp, arm in dpc): each divided by its own run's raw
    ("E1 CLI alone", "aspire-cli", "aspire-cli"),
    ("E1 CLI with v0.0.6 skills", "aspire-skills", "aspire-skills"),
    ("E1 CLI with v0.0.6 skills + MCP", "aspire-skills-mcp", "aspire-skills-mcp"),
    ("E1 CLI with lean skills", "aspire-lean", "aspire-lean"),
    ("E5 headline: branch vs shipped then", "aspire-devperf-branch", "aspire-skills"),
    ("E5 headline: branch + MCP vs shipped + MCP then", "aspire-devperf-branch-mcp", "aspire-skills-mcp"),
]


def load():
    cells = defaultdict(list)
    for line in open(SUITE / "results/trials.jsonl"):
        t = json.loads(line)
        if t.get("round") not in ROUNDS or t.get("excluded") or t.get("infrastructure_failure"):
            continue
        if t.get("agent_seconds") is None:
            continue
        run, model = ROUNDS[t["round"]]
        cells[(run, t["scenario"], model, t["arm"])].append(t)
    return cells


def med(trials, key):
    values = [t.get(key) or 0 for t in trials]
    return statistics.median(values) if values else None


def passes(trials):
    return sum(1 for t in trials if t.get("reward") == 1)


def fmt(x, digits=2):
    return "–" if x is None else f"{x:.{digits}f}"


def span(interval):
    """A 90 % interval as text, starred when it excludes 1."""
    if not interval:
        return "–"
    low, high = interval
    return f"{low:.2f}–{high:.2f}" + (" *" if low > 1 or high < 1 else "")


def compare(a, b, key, seed):
    va, vb = [t.get(key) or 0 for t in a], [t.get(key) or 0 for t in b]
    if not va or not vb or not statistics.median(vb):
        return None
    ratio = statistics.median(va) / statistics.median(vb)
    interval = bootstrap_ratio(va, vb, seed)
    return ratio, mann_whitney(va, vb), interval


def cross(a, ar, b, br, key, seed, reps=10000):
    """(median a / median ar) / (median b / median br) and its percentile bootstrap 90 % interval."""
    v = [[t.get(key) or 0 for t in s] for s in (a, ar, b, br)]
    if not all(v) or not statistics.median(v[1]) or not statistics.median(v[2]):
        return None
    point = (statistics.median(v[0]) / statistics.median(v[1])) / (statistics.median(v[2]) / statistics.median(v[3]))
    rng, out = random.Random(seed), []
    for _ in range(reps):
        m = [statistics.median(rng.choices(s, k=len(s))) for s in v]
        if not m[1] or not m[2] or not m[3]:
            continue
        out.append((m[0] / m[1]) / (m[2] / m[3]))
    out.sort()
    return point, (out[int(0.05 * len(out))], out[int(0.95 * len(out)) - 1]) if out else None


def evidence(trials, expected=EXPECTED_TREE):
    """(matching, total, missing) tree digests of branch-arm trials."""
    good = bad = missing = 0
    for t in trials:
        files = glob.glob(str(EXTRACTED / t["run_id"] / "**/plugin-evidence.txt"), recursive=True)
        text = open(files[0]).read() if files else ""
        if f"tree sha256:{expected}" in text:
            good += 1
        elif text:
            bad += 1
        else:
            missing += 1
    return good, bad, missing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(SUITE / "results/dp.md"))
    args = parser.parse_args()
    cells = load()
    models = sorted({k[2] for k in cells}, key=lambda m: (m != "gpt-6-luna", m))
    lines = ["# DP results: dev-channel CLI + aspire-skills dev-perf vs the program's pin", "",
             "Generated by `tools/dp_report.py` from `results/trials.jsonl` (rounds `dp`, `dpc`, `dp-terra`, `dpc-terra`).",
             "Design and decision rules: [DEVPERF.md](../DEVPERF.md). Medians over graded trials; infrastructure failures",
             "and excluded rounds left out. `× raw` divides by the same run's `raw` median (time / input tokens).", ""]
    lines += ["## 1. Cells", ""]
    for scenario in SCENARIOS:
        for model in models:
            rows = [(run, arm) for run in ("dpc", "dp") for arm in ARM_ORDER if cells.get((run, scenario, model, arm))]
            if not rows:
                continue
            lines += [f"### {scenario} / {model}", "",
                      "| Run | Arm | n | Pass | Median s | × raw | Median input tok | × raw | Skill loaded | Tool chars (med) | $ (med) |",
                      "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for run, arm in rows:
                trials = cells[(run, scenario, model, arm)]
                raw = cells.get((run, scenario, model, "raw"), [])
                s, tok = med(trials, "agent_seconds"), med(trials, "input_tokens")
                rs, rt = med(raw, "agent_seconds"), med(raw, "input_tokens")
                loaded = sum(1 for t in trials if t.get("skills_loaded"))
                lines.append(f"| {run} | `{arm}` | {len(trials)} | {passes(trials)}/{len(trials)} | {s:.0f} | "
                             f"{fmt(s / rs if rs else None)} | {tok:,.0f} | {fmt(tok / rt if rt else None)} | "
                             f"{loaded}/{len(trials)} | {med(trials, 'tool_result_content_chars'):,.0f} | "
                             f"{med(trials, 'cost_usd'):.3f} |")
            lines.append("")
    lines += ["## 2. Within `dp` (same CLI, same window)", "",
              f"About {len(WITHIN) * 8} tests in this table: read a lone p < 0.05 with that in mind. `*` marks a 90 %",
              "interval that excludes 1.", "",
              "| Comparison | Scenario | Model | Pass A / B | Time A÷B | p | 90 % CI | Tokens A÷B | p |",
              "|---|---|---|---|---:|---:|---|---:|---:|"]
    for label, a, b in WITHIN:
        for scenario in SCENARIOS:
            for model in models:
                ta, tb = cells.get(("dp", scenario, model, a)), cells.get(("dp", scenario, model, b))
                if not ta or not tb:
                    continue
                time = compare(ta, tb, "agent_seconds", zlib.crc32(repr((label, scenario, model)).encode()))
                tok = compare(ta, tb, "input_tokens", zlib.crc32(repr((label, scenario, model, 1)).encode()))
                ci = span(time and time[2])
                lines.append(f"| {label} (`{a}` ÷ `{b}`) | {scenario} | {model} | {passes(ta)}/{len(ta)} vs "
                             f"{passes(tb)}/{len(tb)} | {fmt(time and time[0])} | {fmt(time and time[1], 3)} | {ci} | "
                             f"{fmt(tok and tok[0])} | {fmt(tok and tok[1], 3)} |")
    lines += ["", "## 3. Across runs (`× raw` in `dp` ÷ `× raw` in `dpc`)", "",
              "The registered measure (Time, Tokens) divides each arm by its own run's `raw`, so it inherits `raw`'s own",
              "drift between the runs. The noise-floor rows show that drift (`raw` in `dp` ÷ `raw` in `dpc`, absolute), and",
              "`Abs time` gives each arm's absolute `dp` ÷ `dpc` median seconds (not pre-registered). `*` marks a 90 %",
              "interval that excludes 1. Where both cells pass at most 1 of 6, times are times to a wrong answer: read the",
              "pass counts only.", "",
              "| Comparison | Scenario | Model | Pass dp / dpc | Time | 90 % CI | Tokens | 90 % CI | Abs time | 90 % CI |",
              "|---|---|---|---|---:|---|---:|---|---:|---|"]
    for scenario in SCENARIOS:
        for model in models:
            a, b = cells.get(("dp", scenario, model, "raw")), cells.get(("dpc", scenario, model, "raw"))
            if not a or not b:
                continue
            time = compare(a, b, "agent_seconds", zlib.crc32(repr(("floor", scenario, model)).encode()))
            tok = compare(a, b, "input_tokens", zlib.crc32(repr(("floor", scenario, model, 1)).encode()))
            lines.append(f"| Noise floor: `raw` vs `raw`, absolute | {scenario} | {model} | {passes(a)}/{len(a)} vs "
                         f"{passes(b)}/{len(b)} | {fmt(time and time[0])} | {span(time and time[2])} | "
                         f"{fmt(tok and tok[0])} | {span(tok and tok[2])} | | |")
    for label, a, b in CROSS:
        for scenario in SCENARIOS:
            for model in models:
                parts = [cells.get(k) for k in (("dp", scenario, model, a), ("dp", scenario, model, "raw"),
                                                 ("dpc", scenario, model, b), ("dpc", scenario, model, "raw"))]
                if not all(parts):
                    continue
                time = cross(*parts, "agent_seconds", zlib.crc32(repr((label, scenario, model)).encode()))
                tok = cross(*parts, "input_tokens", zlib.crc32(repr((label, scenario, model, 1)).encode()))
                absolute = compare(parts[0], parts[2], "agent_seconds", zlib.crc32(repr(("abs", label, scenario, model)).encode()))
                lines.append(f"| {label} (`{a}` vs `{b}`) | {scenario} | {model} | {passes(parts[0])}/{len(parts[0])} vs "
                             f"{passes(parts[2])}/{len(parts[2])} | {fmt(time and time[0])} | {span(time and time[1])} | "
                             f"{fmt(tok and tok[0])} | {span(tok and tok[1])} | {fmt(absolute and absolute[0])} | "
                             f"{span(absolute and absolute[2])} |")
    lines += ["", "## 4. Branch-arm delivery evidence", "",
              f"Expected `/app/.github/skills` tree digest (dev-perf `7669d87a`, `evals/` included): `sha256:{EXPECTED_TREE}`.", "",
              "| Arm | Model | Trials | Digest matches | Other digest | No evidence file |", "|---|---|---:|---:|---:|---:|"]
    for arm in ("aspire-devperf-branch", "aspire-devperf-branch-mcp"):
        for model in models:
            trials = [t for (run, _, m, a), ts in cells.items() if run == "dp" and m == model and a == arm for t in ts]
            if trials:
                good, bad, missing = evidence(trials)
                lines.append(f"| `{arm}` | {model} | {len(trials)} | {good} | {bad} | {missing} |")
    if any(run == "dpd" for run, *_ in cells):
        lines += dpd_section(cells, models)
    for run, title in (("dpw", "6. DPW: `aspire wait --all` first (aspire-skills#265, rounds `dpw`, `dpw-terra`)"),
                       ("dpw2", "7. DPW2: the same cells, README without per-resource waits (rounds `dpw2`, `dpw2-terra`)")):
        if any(r == run for r, *_ in cells):
            lines += dpw_section(cells, models, run, title)
    Path(args.out).write_text("\n".join(lines) + "\n")
    print(f"wrote {args.out}: {sum(len(v) for v in cells.values())} trials in {len(cells)} cells")


WAIT_VALUE_FLAGS = {"--apphost", "--status", "--timeout", "--format", "-t", "--project"}


def wait_forms(trial):
    """Every `aspire wait` the agent ran, as (`all` | `several` | `one`), from the trial's Copilot log."""
    files = glob.glob(str(EXTRACTED / trial["run_id"] / "*/output/copilot-cli.jsonl"))
    forms = []
    for line in open(files[0], errors="replace") if files else []:
        if '"tool.execution_start"' not in line or "aspire wait" not in line:
            continue
        try:
            command = json.loads(line)["data"]["arguments"].get("command", "")
        except (ValueError, KeyError, AttributeError):
            continue
        for call in re.findall(r"aspire wait[^;&|\n]*", command):
            tokens, names, skip = call.split()[2:], [], False
            for token in tokens:
                if skip:
                    skip = False
                elif token in WAIT_VALUE_FLAGS:
                    skip = True
                elif not token.startswith(("-", ">", "2>")):
                    names.append(token)
            forms.append("all" if "--all" in tokens else "several" if len(names) > 1 else "one")
    return forms


def dpw_section(cells, models, run, title):
    lines = ["", f"## {title}", "",
             "Rules W1–W2 in [DEVPERF.md](../DEVPERF.md#dpw-aspire-wait---all-first-in-aspire-orchestration-aspire-skills265). "
             "Wait forms count trials that ran at least one such call; `calls` is the median number of `aspire wait` calls.", "",
             "| Model | Arm | n | Pass | Median s | Median input tok | `--all` | several names | one name only | calls (med) | Digest ok |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    arms = [("aspire-devperf-branch", EXPECTED_TREE), ("aspire-devperf-pr265", EXPECTED_TREE_PR265)]
    for model in models:
        for arm, expected in arms:
            trials = cells.get((run, "cold-start", model, arm))
            if not trials:
                continue
            forms = [wait_forms(t) for t in trials]
            good, _, _ = evidence(trials, expected)
            lines.append(f"| {model} | `{arm}` | {len(trials)} | {passes(trials)}/{len(trials)} | "
                         f"{med(trials, 'agent_seconds'):.0f} | {med(trials, 'input_tokens'):,.0f} | "
                         f"{sum('all' in f for f in forms)}/{len(trials)} | "
                         f"{sum('several' in f and 'all' not in f for f in forms)}/{len(trials)} | "
                         f"{sum(bool(f) and set(f) == {'one'} for f in forms)}/{len(trials)} | "
                         f"{statistics.median(len(f) for f in forms):.0f} | {good}/{len(trials)} |")
    lines += ["", "| Comparison | Model | Pass A / B | Time A÷B | p | 90 % CI | Tokens A÷B | p |",
              "|---|---|---|---:|---:|---|---:|---:|"]
    for model in models:
        ta, tb = cells.get((run, "cold-start", model, "aspire-devperf-pr265")), cells.get((run, "cold-start", model, "aspire-devperf-branch"))
        if not ta or not tb:
            continue
        time = compare(ta, tb, "agent_seconds", zlib.crc32(repr((run, model)).encode()))
        tok = compare(ta, tb, "input_tokens", zlib.crc32(repr((run, model, 1)).encode()))
        lines.append(f"| W2 `aspire-devperf-pr265` ÷ `aspire-devperf-branch` | {model} | {passes(ta)}/{len(ta)} vs "
                     f"{passes(tb)}/{len(tb)} | {fmt(time and time[0])} | {fmt(time and time[1], 3)} | "
                     f"{span(time and time[2])} | {fmt(tok and tok[0])} | {fmt(tok and tok[1], 3)} |")
    return lines


def dpd_section(cells, models):
    lines = ["", "## 5. DPD: dev-perf branch + `aspire-diagnose` as delivered (rounds `dpd`, `dpd-terra`)", "",
             "Rules D1–D3 in [DEVPERF.md](../DEVPERF.md#dpd-confirming-run-dev-perf--aspire-diagnose-as-delivered). "
             "`diagnose` = trials that loaded `aspire-diagnose`; `monitoring` = trials that loaded `aspire-monitoring`.", "",
             "| Scenario | Model | Arm | n | Pass | Median s | Median input tok | diagnose | monitoring | Tool chars (med) |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for scenario in SCENARIOS:
        for model in models:
            for arm in DPD_ARMS:
                trials = cells.get(("dpd", scenario, model, arm))
                if not trials:
                    continue
                loads = lambda name: sum(1 for t in trials if name in (t.get("skills_loaded") or []))
                lines.append(f"| {scenario} | {model} | `{arm}` | {len(trials)} | {passes(trials)}/{len(trials)} | "
                             f"{med(trials, 'agent_seconds'):.0f} | {med(trials, 'input_tokens'):,.0f} | "
                             f"{loads('aspire-diagnose')}/{len(trials)} | {loads('aspire-monitoring')}/{len(trials)} | "
                             f"{med(trials, 'tool_result_content_chars'):,.0f} |")
    lines += ["", "| Comparison | Scenario | Model | Pass A / B | Time A÷B | p | 90 % CI | Tokens A÷B | p |",
              "|---|---|---|---|---:|---:|---|---:|---:|"]
    for label, a, b in DPD_PAIRS:
        for scenario in SCENARIOS:
            for model in models:
                ta, tb = cells.get(("dpd", scenario, model, a)), cells.get(("dpd", scenario, model, b))
                if not ta or not tb:
                    continue
                time = compare(ta, tb, "agent_seconds", zlib.crc32(repr(("dpd", label, scenario, model)).encode()))
                tok = compare(ta, tb, "input_tokens", zlib.crc32(repr(("dpd", label, scenario, model, 1)).encode()))
                lines.append(f"| {label} (`{a}` ÷ `{b}`) | {scenario} | {model} | {passes(ta)}/{len(ta)} vs "
                             f"{passes(tb)}/{len(tb)} | {fmt(time and time[0])} | {fmt(time and time[1], 3)} | "
                             f"{span(time and time[2])} | {fmt(tok and tok[0])} | {fmt(tok and tok[1], 3)} |")
    lines += ["", f"Expected tree digests: branch `sha256:{EXPECTED_TREE}`, branch + `aspire-diagnose` "
              f"`sha256:{EXPECTED_TREE_DIAG}`.", "",
              "| Arm | Model | Trials | Digest matches | Other digest | No evidence file |", "|---|---|---:|---:|---:|---:|"]
    for arm in DPD_ARMS:
        expected = EXPECTED_TREE_DIAG if "-diag" in arm else EXPECTED_TREE
        for model in models:
            trials = [t for (run, _, m, a), ts in cells.items() if run == "dpd" and m == model and a == arm for t in ts]
            if trials:
                good, bad, missing = evidence(trials, expected)
                lines.append(f"| `{arm}` | {model} | {len(trials)} | {good} | {bad} | {missing} |")
    return lines


if __name__ == "__main__":
    main()
