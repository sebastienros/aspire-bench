# DP: does the dev channel plus aspire-skills `dev-perf` deliver the measured gains?

Card DP, opened 2026-12-17. The [telemetry program](REPORT.md) (2026-11-09 to 2026-11-24) found where the
shipped Aspire agent surface cost time and tokens and filed the fixes ([upstream-issues](../upstream-issues/README.md)).
Several have landed since: this card measures what landed, with the suite's existing scenarios, and says which
gains were delivered, which were not, and what to change next.

## What changed

**Aspire CLI**, daily `17.1.0-preview.1.26616.10` (`0951e79b`, built 2026-12-16; the `dev` channel of
`aspire.dev/install.sh`), 488 commits after the program's pin `17.1.0-preview.1.26567.3` (`30326eb8`). It
contains every merged fix from the program:

| Issue | Merged in | What the agent sees |
|---|---|---|
| microsoft/aspire#22508 plain output | PR 22581 | No table borders or dashboard links when stdout is not a terminal |
| microsoft/aspire#22507 MCP compact telemetry | PR 22580 | `list_traces` / `list_structured_logs` under the harness limit; `limit`, `traceId`, `severity` |
| microsoft/aspire#22510 stop teardown race | PR 22583 | `aspire stop` returns after teardown |
| microsoft/aspire#22509 JS OTLP without SDK | PR 22579 | (not exercised: no scenario has a JS resource without an SDK) |
| microsoft/aspire#16827 `aspire wait --all` | PR 22606 | One wait for the whole app |
| microsoft/aspire#22506, #22605 AGENTS.md | PRs 22582, 23028 | `aspire new` / `aspire agent init` write `AGENTS.md`: start, `wait --all`, `describe`, `logs`, and "When it is slow: `aspire otel traces -n 15 --search "duration:>500"`" |

Also in the range, not filed by the program: `aspire otel traces --view Summary` (PR 22835), `aspire logs
--head` (PR 22833), incidental blank rows removed from CLI output (PR 22976). `aspire start` still returns
before resources are healthy (the program's T2.2 measured no gain from a blocking start and held that ask).
`aspire describe` still has no `connect` entry (microsoft/aspire#22505 open).

**Skills**, `microsoft/aspire-skills` branch `dev-perf` at `7669d87a` (2026-12-15), against v0.0.6 (`e529b608`,
which is also `main`): router removed (#195, the program's aspire-skills#179), Aspireify streamlined (#194, #180),
scoped advance approval for Project v2 migration (#197, #182), `aspire wait --all` in orchestration (#234), terminal
console logs routed to monitoring (#237). **No `aspire-diagnose`** (aspire-skills#178 open). `aspire-monitoring`'s
description now claims "slow or failing requests", the opposite of the lean set's narrowing. Apart from the router
(20.7 KB), the skills grew: aspireify 23.9 → 25.7 KB, orchestration 23.2 → 24.0 KB, monitoring 14.7 → 14.8 KB.

**Delivery as shipped (requirement, 2026-12-17).** Results are to be shared, so the headline arms must use
exactly what a developer gets, not a copy assembled by the benchmark:

- **CLI**: the image downloads the pinned tarball by URL and SHA-256. On 2026-12-17 `install.sh -q dev`
  (`aka.ms/dotnet/9/aspire/daily`) served byte-identical tarballs for linux x64 and arm64
  ([evidence/dp/dev-channel.txt](evidence/dp/dev-channel.txt)), so the pinned build **is** the dev channel of that
  day; pinning keeps every trial on the same build if the channel moves during the run.
- **Skills**: arms `aspire-devperf-plugin` and `aspire-devperf-plugin-mcp` run `aspire agent init --agents copilot
  --skills aspire --scope project` of the dev CLI at image build, which writes `AGENTS.md` and registers the
  `aspire@aspire-skills` plugin in `.github/copilot/settings.json`; the marketplace source gets `"ref":
  "dev-perf"`. The marketplace entry is `"source": "./"`, so the plugin (its seven skills and its `extensions/`)
  comes from the same ref. The copied `aspire-devperf*` arms stay as the controlled comparison (same files, no
  plugin machinery).
- **Delivery is verified, not assumed.** The program never established that Copilot CLI installs a plugin declared
  this way (t01b-plugin, FINDINGS F04), and locally `copilot plugin list` in such a folder reports no plugin and
  `copilot plugin install aspire@aspire-skills` fails with "Marketplace not found": the `plugin` commands do not
  read project settings. Each plugin-arm verifier writes `/logs/verifier/plugin-evidence.txt` before grading:
  every aspire `SKILL.md` on the machine with its digest, every aspire-skills checkout with its commit and branch,
  the Copilot state folders and its plugin log lines.
- **Probe `dpprobe` (2026-12-17, 4 luna `slow-sql` trials, ledger `excluded`): the MSBench Copilot runner never
  installs the plugin.** On Copilot CLI 1.0.99 (2 trials) and 1.0.125-2 (2 trials) the settings carried `"ref":
  "dev-perf"` and `AGENTS.md` was present, but no aspire `SKILL.md` existed outside `/app`, no aspire-skills checkout,
  no plugin or marketplace line in `/root/.copilot/logs`, and no skill was loaded. The runner drives Copilot through
  `copilot-cli-eval-driver` (`@github/copilot-agent-executor-plugin` 0.9.3), which takes skills from the task's
  `skills_dir` and the workspace, not from plugins declared in `.github/copilot/settings.json`.
- **Delivery used instead (`SKILLS=plugin-branch`).** The image runs `aspire agent init --skills aspire` exactly as
  above (so `AGENTS.md`, the plugin registration at `dev-perf` and Aspire's telemetry hook are there as a developer
  has them), clones `microsoft/aspire-skills` at branch `dev-perf`, **fails the build unless HEAD is `7669d87a`**, and
  gives that checkout's `skills/` folder, unmodified (its `evals/` included), to the runner's `skills_dir` only: the
  user-level place an installed plugin's skills live, nothing in the workspace. Equivalence with a real install was
  checked locally: Copilot CLI 1.0.126's own installer, given that checkout as the marketplace
  (`copilot plugin marketplace add`, then `copilot plugin install aspire@aspire-skills`), reports "Installed 7
  skills" loaded from its `skills/`, whose files hash identically (tree digest `sha256:11b09ed0…`) to
  `common/skills/devperf` apart from the 9 `evals/` files that snapshot drops. Not delivered: the plugin's three
  `extensions/` (interactive canvas UIs). Probe `dpprobe2` checks that skills given this way are loaded.

- **Probes `dpprobe2` and `dpprobe3` (2026-12-17/18, luna, Copilot CLI 1.0.99, ledger `excluded`): no plugin route
  reaches the agent on this harness.**
  - Skills only in the task's `skills_dir` (`dpprobe2`, 2 `cold-start` + 2 `slow-sql`): present on disk
    (digests equal to the branch), never loaded. Every skill load the program ever recorded reports
    `"skillSource":"project"` (read from `/app/.github/skills`).
  - Plugin installed by Copilot CLI 1.0.99's own installer at user scope (`dpprobe3`, `copilot plugin marketplace add
    /opt/aspire-skills` + `copilot plugin install aspire@aspire-skills` as root at build; `/root/.copilot/settings.json`
    registers the checkout and enables `aspire@aspire-skills`): 0 skill loads in 4 trials. The runner starts Copilot
    with `COPILOT_HOME` set to a fresh `/tmp/eval-copilot-home-…` (`cpd-bench-runner.log`) and fixed flags (no
    `--plugin-dir`), so user-level installs are never seen; the program already found that the workspace is trusted
    for MCP sources only (repository hooks not loaded, PLAN T3.9).
  - Control in the same round: the same files copied into `.github/skills` (`aspire-devperf`, `cold-start`, 2 trials):
    `aspire-orchestration` loaded in 2 of 2, `skillSource` `project`.
  - So on MSBench's Copilot runner the only delivery that reaches the agent is the workspace copy. The plugin arms
    as built measure "plugin registered, `AGENTS.md` present, no skills" and are not reported as plugin delivery.

- **Decision (user, 2026-12-17): branch-pinned workspace delivery.** The headline arms are `aspire-devperf-branch`
  and `aspire-devperf-branch-mcp`: the image runs `aspire agent init --agents copilot --skills aspire --scope project`
  of the dev CLI (so `AGENTS.md` and the plugin registration at ref `dev-perf` are there as a developer has them),
  clones `microsoft/aspire-skills` at branch `dev-perf`, **refuses the build unless HEAD is `7669d87a`**, records
  `dev-perf commit:7669d87a…` in `/etc/aspire-skills-ref`, copies the branch's `skills/` folder unmodified (`evals/`
  included) into `/app/.github/skills`, the scope this runner loads, and deletes the clone. Expected tree digest of
  `/app/.github/skills`: `sha256:ac3727f8fac375fc5fcfe78b6e033d18ffdb38ef8804457c1bddb5cafaa360f0`; every trial's
  verifier records the tree digest and every `skillSource` the agent's log reports, and a trial is reported only if
  its digest matches. What to say when sharing: dev-channel CLI `17.1.0-preview.1.26616.10`, aspire-skills `dev-perf`
  @ `7669d87a`, the skill files byte-identical to what Copilot CLI's plugin installer installs from that commit,
  delivered at project scope because MSBench's Copilot runner loads no plugin.

`stable` has none of this. The baseline is the program's own pin, not `stable`: every earlier number is on it,
all the fixes merged after it, and it is the same 17.1 line.

## Design

Two runs in the same window, interleaved by scenario, both on Copilot CLI 1.0.99 (the program's pinned agent).

- **`dp`** (treatment): `track/` re-pinned to the dev daily (`tools/track.sh repin --matrix devperf`), 62 cells.
  Skill sets vary **inside** the run, so skill effects are same-round comparisons at a fixed CLI.
- **`dpc`** (control): the program's unchanged tasks at pin 2026-11-17 (`dataset.jsonl`), the same scenarios and
  every arm that exists there. CLI effects are cross-run comparisons of `× raw` (each arm divided by its own run's
  `raw` median).

| Arm | Skills | MCP | `/app/AGENTS.md` | In |
|---|---|---|---|---|
| `raw` | – | – | – | dp, dpc |
| `aspire-cli` | none | no | none | dp, dpc |
| `aspire-skills` | v0.0.6 | no | none | dp, dpc |
| `aspire-skills-mcp` | v0.0.6 | yes | none | dp, dpc |
| `aspire-lean` | the program's lean set (v0.0.6 + `aspire-diagnose`, no router, monitoring narrowed) | no | none | dp, dpc |
| `aspire-devperf` | dev-perf | no | none | dp |
| `aspire-devperf-mcp` | dev-perf | yes | none | dp |
| `aspire-devperf-diag` | dev-perf + `aspire-diagnose` | no | none | dp (diagnosis scenarios) |
| `aspire-cli-init` | none | no | as `aspire agent init` writes it | dp |
| `aspire-devperf-init` | dev-perf | no | as written | dp |
| `aspire-devperf-mcp-init` | dev-perf | yes | as written | dp |
| `aspire-devperf-branch` | aspire-skills **branch `dev-perf`**, cloned at build, build refused unless `7669d87a`, `skills/` copied unmodified (`evals/` included) into `.github/skills`, after `aspire agent init --skills aspire` | no | written by `agent init` | dp |
| `aspire-devperf-branch-mcp` | same | yes | written by `agent init` | dp |

`AGENTS.md` is [common/agents-md/cli-init-26616.md](common/agents-md/cli-init-26616.md), byte-identical to what
`aspire agent init --non-interactive --agents copilot --skills none` of the dev CLI writes beside this AppHost
(999 bytes). The branch arms' own `agent init --skills aspire` writes the same file plus one sentence about the plugin
(1,134 bytes, see Results). `aspire-devperf-mcp-init` is the closest to what a developer on the dev channel gets after
`aspire agent init` with skills and MCP (skills copied from `dev-perf`, since the plugin would fetch `main`).

Scenarios: `slow-sql`, `slow-redis`, `read-only` (all arms), `cold-start` (all but `-diag`), `stuck-db` (the
router's guardrail: `aspire-skills`, `aspire-devperf`, `aspire-lean`), `restart-change` and `port-conflict`
(orchestration and the stop/wait fixes: `raw`, `aspire-cli`, `aspire-skills`, `aspire-devperf`). The authoring
scenarios (`adoption`, `add-dependency`, `migration`) use the vendored-package template, which the `track/`
re-pin does not cover yet; they are a second step (Aspireify and migration changes are therefore not measured
in this round).

Models and n: luna × 6 in every cell of both runs (rounds `dp`, `dpc`); terra × 6 (rounds `dp-terra`, `dpc-terra`)
in the diagnosis and cold-start cells of `raw`, `aspire-cli`, `aspire-skills`, `aspire-skills-mcp`, `aspire-lean`
(both runs) and `aspire-devperf-branch`, `aspire-devperf-branch-mcp`, `aspire-devperf-mcp-init` (`dp`). Oracle gates first, round `dp-gate`: every `dp` cell must fail before and pass after its reference
repair.

## Decision rules (written 2026-12-17, before any `dp` or `dpc` trial)

Ratios are luna median agent seconds unless stated; p is the exact two-sided Mann-Whitney test of
[stats.py](tools/stats.py) (6 vs 6: smallest p 0.0022), reported, with the bootstrap 90 % interval of the ratio.
"Improved" = ratio ≤ 0.80; "level" = 0.80–1.20; "worse" = ≥ 1.20. Pass counts are reported beside every ratio; a
cell that loses more than one pass out of six is "worse" whatever its time.

- **E1 CLI alone.** `aspire-cli` `× raw` in `dp` against `dpc`, per scenario. Same for `aspire-skills-mcp`
  (MCP compact output with the shipped skills).
- **E2 dev-perf skills against v0.0.6**, within `dp`: `aspire-devperf` ÷ `aspire-skills` and `aspire-devperf-mcp` ÷
  `aspire-skills-mcp`, per scenario. Guards: `stuck-db`, `restart-change`, `port-conflict` passes of
  `aspire-devperf` ≥ `aspire-skills`' minus one.
- **E3 the generated `AGENTS.md`**, within `dp`: `aspire-cli-init` ÷ `aspire-cli`, `aspire-devperf-init` ÷
  `aspire-devperf`.
- **E4 gap to the program's proposal**, within `dp`: `aspire-devperf` ÷ `aspire-lean`, and `aspire-devperf-diag` ÷
  `aspire-devperf` (what `aspire-diagnose` still adds on top of dev-perf).
- **E5 headline**, the question asked: `aspire-devperf-branch-mcp` (and `aspire-devperf-branch`) `× raw` in `dp`
  against `aspire-skills-mcp` (and `aspire-skills`) `× raw` in `dpc`: everything a developer gets, then and now,
  plus pass rates. `aspire-devperf-mcp-init` is the same content copied; if the two differ, delivery matters.

### Predictions, from the program's single-change results

- E1: time level on every scenario (T1.4 and the plain-output patch moved bytes read, not time); chars read
  down on `aspire-skills-mcp`. `cold-start` level (without `AGENTS.md` nothing tells the agent about `wait --all`).
- E2: router removal improved `read-only` (T1.3: 0.61× pooled) and was not established on `slow-sql` (0.74×,
  p = 0.37); expect `read-only` improved, `slow-sql` level-to-improved, `cold-start` level, guards held.
  `slow-redis` luna stays near 0/6 on both arms (dev-perf has no dependency step).
- E3: T2.10 measured a hand-written file with the same `duration:>` filter: command selection fixed, `slow-sql`
  time level (0.93×), `cold-start` 0.86×. Expect the same.
- E4: `slow-redis` luna: `aspire-devperf` ≤ 2/6, `aspire-lean` and `aspire-devperf-diag` ≥ 4/6. On `slow-sql` and
  `read-only`, `aspire-devperf` slower than `aspire-lean`.
- E5: improved on `read-only`; level on `slow-sql`; `slow-redis` pass rate unchanged at luna's floor; `cold-start`
  improved only through `AGENTS.md`.

If E4 holds, the next change is the one the program already measured: ship `aspire-diagnose` (or its dependency
step inside `aspire-monitoring`) and narrow monitoring's description back.

## Results

Full tables: [results/dp.md](results/dp.md) (`tools/dp_report.py`). Luna unless a cell names terra; ratios are median
agent seconds; "abs" is an arm's absolute `dp` ÷ `dpc` median (not pre-registered); `*` = bootstrap 90 % interval
excludes 1.

### Answer

On this suite, the dev-channel CLI plus `dev-perf` is **not measurably slower than what shipped, and better in places**. Two cells are worse by the literal rule: luna `slow-sql` without MCP, explained by `raw` drift, and terra `slow-redis` with MCP, whose interval includes 1. Most of
the gain comes with MCP on, and dev-perf passes more often there. It does **not deliver the program's diagnosis gains**.
On luna's log-visible faults the dev-perf set still takes 1.8× the lean set's time, and it removes the `slow-redis` cause
in 0 of 6 trials. Terra shows the same gap on `slow-redis`: the branch passed 4/6 against 6/6 for both v0.0.6 and lean, and took 1.62× lean's time. Adding `aspire-diagnose` to dev-perf, and changing nothing else, closes the luna gaps. Cold-start time did not
move with any change; its tokens fell (0.60–0.75×).

| Rule | Prediction | Outcome | Verdict |
|---|---|---|---|
| E1 `aspire-cli` (CLI alone) | level | by the rule, worse on `slow-sql` (1.46, CI 1.00–2.38) and improved on `restart-change` (0.71); both track `raw`'s own drift (0.83×, 1.38×), and the absolute ratios are 1.21 (CI 0.92–1.75) and 0.98. Level in the other cells; luna `slow-redis` is at the floor | **level once raw drift is removed**, as predicted; worse by the literal rule on luna `slow-sql` |
| E1 `aspire-skills-mcp` | time level, chars read down | `read-only` 0.53* (abs 0.57*); terra `slow-sql` 0.78* (abs 0.79*); `slow-sql` passes 3/6 against 6/6; terra `slow-redis` 1.31 (CI 0.79–1.75) with tokens 2.01*. MCP characters read **per call went up** 1.6–3.5× | **mixed**; the chars prediction was wrong (see mechanisms) |
| E2 dev-perf ÷ v0.0.6, no MCP | `read-only` improved, `slow-sql` level to improved, `cold-start` level, guards held | time level (1.13, 1.05, 0.87, `restart-change` 0.83), except `stuck-db` 1.21: worse by the rule, CI 0.90–1.68, p 0.31. Guards: `stuck-db` 6/6 = 6/6 and `restart-change` 6/6 = 6/6 held; **`port-conflict` 1/6 against 3/6, broken** | **level, `stuck-db` worse by the rule, one guard broken** |
| E2 dev-perf ÷ v0.0.6, MCP | (same) | `slow-sql` 0.76 with passes 6/6 against 3/6; `read-only` 0.68* with 6/6 against 3/6; `cold-start` tokens 0.60 (p 0.009) | **improved** |
| E3 `AGENTS.md` | command selection fixed, `slow-sql` ≈ 0.93, `cold-start` ≈ 0.86 | duration filter 0/18 → 12/18 (no skills), 3/18 → 11/18 (dev-perf); time 0.99 and 0.91 on `slow-sql`; **`cold-start` 1.00 and 0.99**; `read-only` without skills 4/6 against 6/6 | **selection yes, time level**; worse by the pass rule on `read-only` without skills; the cold-start prediction failed |
| E4 dev-perf ÷ lean | dev-perf slower; `slow-redis` dev-perf ≤ 2/6, lean and `-diag` ≥ 4/6 | 1.80 (p 0.009) and 1.86 (p 0.002); `slow-redis` 0/6, lean 5/6, `-diag` 4/6. `-diag` ÷ dev-perf 0.50 (p 0.026) and 0.65 (p 0.002); `-diag` ÷ lean 0.90 and 1.20 (1.202: on the worse threshold, CI 0.94–1.43, p 0.24) | **confirmed in full** |
| E5 branch ÷ shipped then, no MCP | `read-only` improved, `slow-sql` level, `slow-redis` at the floor, `cold-start` improved only through `AGENTS.md` | luna 1.33 (CI 0.69–4.32; abs 1.10), 0.88, 0/6 against 1/6 (floor), 1.07; terra 0.87 (abs 0.88*), 0.86 (abs 0.89*), passes 4/6 against 5/6, 0.98 | **level**, except luna `slow-sql`, worse by the literal rule (1.33) where `raw` drifted 0.83× and the absolute ratio is 1.10 |
| E5 branch + MCP ÷ shipped + MCP then | (same) | luna 0.92, **0.47 with 5/6 against 0/6**, 0/6 = 0/6, 1.10; terra **0.73\*** (abs 0.74\*), **0.72** (abs 0.74\*), 1.27 (CI 0.82–1.85; tokens 1.60\*), 0.99 | **improved on `read-only` and terra `slow-sql`**; worse by the rule on terra `slow-redis`; level elsewhere |
| Delivery: branch ÷ copy + `AGENTS.md` | equal | 0.87–1.16 in 12 cells; one p 0.041 among about 130 tests | **equal** |

Inside `dp` the comparison is cleaner (same CLI and window). The branch against v0.0.6:
- without MCP: terra `read-only` 0.83 (p 0.015) and `cold-start` tokens 0.75 (terra p 0.002), but **terra `slow-redis`
  4/6 against 6/6**: worse by the pass rule. Both failures left the status call at 523 and 652 ms after their repair.
  Against lean on the same cell: 1.62× time (p 0.015), 2.96× tokens, 4/6 against 6/6.
- with MCP: luna passes 6/6 against 3/6 (`slow-sql`) and 5/6 against 3/6 (`read-only`), and terra tokens 0.71–0.80.
  Read the pass counts pooled. The three dev-perf MCP arms pass 18/18 on `slow-sql` and 16/18 on `read-only`.
  v0.0.6 + MCP's 3/6 on `slow-sql` in `dp` is atypical: that arm passed 30/35 at the 11-17 pin, and its three
  failures here left "Adding 5 squares" at 2.2–2.4 s.

The 5/6 against 0/6 in E5 rests on an unlucky control cell. The same arm at the same pin passed 4/6 in round `t01b`,
so the pin's pooled control is 4/12.

### Data quality

- 852 trials submitted; 849 graded.
- Three infrastructure failures:
  - Two runs died at the MSBench runner's `az login` before the task started: `dpc` `port-conflict` `aspire-skills`, and `dp-terra` `cold-start` `aspire-devperf-mcp-init`. Those cells are n = 5.
  - One verifier timeout: `dp` `slow-redis` `raw`. The agent there made a code-only change, left the exporter running and did not restart. It would grade as a failure: raw becomes 1/6, a floor cell, and no verdict moves.
- Every `dp` trial reports `17.1.0-preview.1.26616.10+0951e79b`, and every `dpc` trial `17.1.0-preview.1.26567.3+30326eb8`.
- All 96 branch-arm trials carry tree digest `ac3727f8…`.
- Their `AGENTS.md` (1,134 bytes) is the 999-byte `cli-init-26616.md` plus one sentence: "`aspire agent init` registered the `microsoft/aspire-skills` plugin…" ([evidence/dp/agents-md-skills-aspire-26616.md](evidence/dp/agents-md-skills-aspire-26616.md), regenerated with the same CLI).
- The `dpc` tasks build from four suite commits (`305a8ede` for `slow-sql`, `read-only` and `cold-start`; `c28f654e`
  for `slow-redis` and `stuck-db`; `15f2000e` for `port-conflict`; `4b6f5a14` for `restart-change`). `dp` builds from
  `03301964`. Diffed per scenario:
  - **Same code:** every inject and verify function of the measured faults, comments aside, and every scenario
    prompt.
  - **Exporter script:** it now finds the cache's plain-text port from its `--port` argument, the one
    microsoft/aspire#22350 swapped on 2026-11-20. It works on both pins.
  - **The lean set's `aspire-diagnose` differs:** its Redis recipe went from a fixed `-p 6380` to a loop that
    probes 6379 and 6380, for the same swap. So `aspire-lean` in `dp` is not the same skill text as in `dpc`.
  - **v0.0.6 and the program's other sets:** unchanged.
- `raw` against `raw` across the runs (the noise floor) is 0.83–1.09, with two exceptions:
  - `restart-change` 1.38, which makes that scenario's registered E1 ratios (0.71, 0.56) mostly raw drift;
  - luna `slow-redis`, which is at the floor.

### Mechanisms

- **MCP compaction shipped as F31 measured it.**
  - Control pin: every large `list_traces` / `list_structured_logs` result exceeded Copilot CLI's ~20 KB limit, so the model got the 837-character spill notice (median 837 characters per call).
  - Dev build: the compact results arrive inline (medians 11,052 and 15,830 characters).
  - The agent reads the data instead of a file path. Per-call MCP characters therefore rise, and input tokens rise where the model then makes more calls (terra `slow-redis`).
  - Every MCP arm called the telemetry tools in 15–18 of 18 diagnosis trials.
- **dev-perf's routing.**
  - Luna loaded a skill more often than with v0.0.6: `read-only` 6/6 against 4/6, `slow-sql` 3/6 against 1/6, `slow-redis` 5/6 against 2/6.
  - The skill it loads is `aspire-monitoring`, whose description now claims "slow or failing requests" (32 of 36 diagnosis trials of `aspire-devperf` and the branch arm). It is not the fast path. With it the agent reached the duration filter in 3/18 trials, against 12/18 with `aspire-diagnose`.
- **`AGENTS.md` meets the skills.**
  - Its "When it is slow" line is followed (11–12 of 18), but time does not follow (F33 replicated on the shipped file).
  - Its `aspire wait --all` was used in 3/6 cold starts without skills and in **0 of 89 with any skill set**. The workspace README then named per-resource waits; with that sentence removed, 12/12 control cold starts used `--all` (DPW2).
  - dev-perf's orchestration skill gives `aspire wait api cache …` first; 44 of 53 dev-perf cold starts used it, with about half the wait calls of v0.0.6 (13 against 24 per 12 trials).
  - Cold-start time was level whatever the wait form (F21: the time is the AppHost's own start-up).
- **`port-conflict` is F55, unchanged in the dev build.** All five failing dev-perf trials, and two of the three failing
  v0.0.6 trials, end with the admin at `localhost:5039` answering 404 from the other team's process. The third v0.0.6
  failure got HTTP 500 from a square. The dev-perf agents stopped at 371–409 s, well short of the 900 s limit,
  believing the app was up.
- **Lean terra `slow-redis` 1.77\* (abs) cannot be pinned on the CLI.** The CLI, the skill's Redis recipe and the
  exporter script all differ between the runs. Time to root cause is the same (17 s); in `dp` four of six trials then
  rewrote and restarted the exporter instead of stopping it. Across the 11-17 pin's rounds the same arm patched in 0/6
  to 5/6 trials (F20).

### Next change

- **Ship `aspire-diagnose`** (aspire-skills#178), and narrow `aspire-monitoring`'s description back to dashboards and exports.
  - `aspire-devperf-diag` adds `aspire-diagnose` and leaves monitoring's broad description in place. It loaded
    `aspire-diagnose` in 18 of 18 trials and `aspire-monitoring` in none. That brought dev-perf to the lean set's
    level on luna (0.90×, 1.20×, `slow-redis` 4/6 against 5/6). On this suite, then, narrowing monitoring was not
    needed and was not tested.
  - It was measured without MCP and `AGENTS.md`, on luna only. The confirming run is `dev-perf + aspire-diagnose` as delivered (branch, `AGENTS.md`, MCP) on luna and terra.
- **F55 needs the product fix** (microsoft/aspire#9717). No skill text changed it.
- **Not measured here:** the Aspireify and Project v2 migration changes (authoring scenarios, second step).

## DPD: confirming run, dev-perf + `aspire-diagnose` as delivered

Opened 2026-12-18 (user decision: submit). DP's E4 showed that adding the suite's `aspire-diagnose` to dev-perf closes the
gap to the lean set on luna, but that arm (`aspire-devperf-diag`) was a copy, without `AGENTS.md` or MCP, luna only.
This run measures the proposed next change the way a developer would get it.

**Arms** (same CLI pin, `track/` suite `03301964`, matrix `devperf2` = `devperf` plus the cells below; every `devperf`
task regenerated byte-identical):

| Arm | Skills | MCP | `AGENTS.md` |
|---|---|---|---|
| `aspire-devperf-branch` | branch `dev-perf` @ `7669d87a` as in DP | no | `agent init --skills aspire` |
| `aspire-devperf-branch-mcp` | same | yes | same |
| `aspire-devperf-branch-diag` | the same clone and copy, then `common/skills/new` (`aspire-diagnose` only) copied beside it; nothing else changed | no | same |
| `aspire-devperf-branch-diag-mcp` | same | yes | same |

The expected `/app/.github/skills` tree digest for the `-diag` arms is
`sha256:ef84037fc73d54df7be01872856b7f551ea2fdc546e917b5eb1cff5a6955e6d1`. It was computed locally from
`7669d87a:skills` plus `track/common/skills/new`, with the method that reproduces the branch-only `ac3727f8…`. A trial is
reported only if its digest matches.

**Cells and n:**
- Rounds `dpd` (luna) and `dpd-terra`, 6 trials per cell.
- The four arms on `slow-sql`, `read-only`, `slow-redis` and `cold-start`, on both models.
- `stuck-db` (luna) for `aspire-devperf-branch` and `-branch-diag`: `aspire-diagnose` must not take over a restart job.
- 204 trials. No `raw` and no lean set: every registered comparison is within the round.

### Decision rules (written 2026-12-18, before any `dpd` trial)

DP's thresholds apply: ratio of median agent seconds ≤ 0.80 is improved, 0.80–1.20 level, ≥ 1.20 worse. A cell that loses
more than one pass of six is worse whatever its time. Where both arms pass at most 1/6, only pass counts are read.

- **D1, the change:** `-branch-diag` ÷ `-branch` and `-branch-diag-mcp` ÷ `-branch-mcp`, per diagnosis scenario and model.
  On `slow-redis` the pass count decides. Gaining two or more passes of six is improved.
- **D2, guards:**
  - `cold-start`: both ratios < 1.20 and no pass lost on either model.
  - `stuck-db`: `-branch-diag` passes ≥ `-branch` − 1.
- **D3, selection:** `aspire-diagnose` loaded in ≥ 5/6 trials of every diagnosis cell of the `-diag` arms.
- **Ship verdict:** "ship `aspire-diagnose` in dev-perf" if D1 is improved or level in every cell and improved in at
  least two, D2 holds, and D3 holds in non-MCP cells.

### Predictions

- D1 without MCP, luna: `slow-sql` and `read-only` improved, near DP's 0.50× and 0.65×; `slow-redis` ≥ 4/6 against ≤ 1/6.
- D1 without MCP, terra: `slow-redis` 6/6 and improved, against DP's branch 4/6; `slow-sql` and `read-only` level to improved.
  In DP the branch ran 1.17× and 1.06× lean there.
- D1 with MCP: smaller gains, because `-branch-mcp` already passed 6/6 and 5/6 on luna. `slow-redis` luna passes rise
  to ≥ 3/6. The MCP trace route may compete with the skill's CLI duration filter.
- D2 holds: `cold-start` level, `stuck-db` 6/6 on both.
- D3 holds without MCP (18/18 in DP). With MCP it is ≥ 5/6 but not certain.

### DPD results

Rounds `dpd` (luna, 108) and `dpd-terra` (96), 2026-12-18; tables in [results/dp.md §5](results/dp.md).
- **Data:** 204 of 204 graded, no infrastructure failure.
- **Digests:** every trial's skills tree matches its arm (`ef84037f…` on the 102 `-diag` trials, `ac3727f8…` on the 102 branch trials).
- **Oracle gate:** `dpd-gate` 10/10.

**Verdict: ship `aspire-diagnose` in `dev-perf`.** All three rules hold. D1 is improved in 8 of 12 cells and level in the
other 4 (terra `slow-sql` on both arms, and terra `read-only` and `slow-redis` with MCP). No cell is worse.

| D1 cell | No MCP: passes, time ÷ branch | With MCP: passes, time ÷ branch-mcp |
|---|---|---|
| luna `slow-sql` | 6/6 = 6/6, **0.58** (p 0.026), tokens 0.41 | 6/6 = 6/6, **0.71** (CI 0.37–0.97), tokens 0.55 |
| terra `slow-sql` | 6/6 = 6/6, 0.96 (level), tokens 0.73 (p 0.002) | 6/6 = 6/6, 0.81 (level, CI 0.72–0.92), tokens 0.69 |
| luna `read-only` | **6/6 vs 4/6**, **0.63** (p 0.004) | **6/6 vs 4/6**, **0.57** (p 0.004) |
| terra `read-only` | 6/6 = 6/6, **0.65** (p 0.004) | 6/6 = 6/6, 0.91 (level), tokens 0.88 |
| luna `slow-redis` | **4/6 vs 1/6** (improved by passes; time 1.20) | **5/6 vs 0/6** (improved by passes) |
| terra `slow-redis` | **6/6 vs 4/6**, 0.38 (p 0.004) | 6/6 vs 5/6: level by the pass rule (+1), time **0.39** (p 0.004), tokens 0.30 |

- **D2 guards hold.**
  - `cold-start`: ratios 1.02, 0.95, 0.91 and 0.92; 6/6 everywhere.
  - `stuck-db`: 6/6 on both arms, at 1.04×.
  - `aspire-diagnose` was loaded in none of the 30 guard trials of the `-diag` arms, so it does not take over start or restart jobs.
- **D3 holds, MCP included.** `aspire-diagnose` was loaded in 72 of 72 diagnosis trials of the `-diag` arms, and
  `aspire-monitoring` in none. The branch arms loaded `aspire-monitoring` in 71 of 72.
- **Remaining failures:** all three are luna `slow-redis`. The agent saw the cause, then patched the application
  instead of stopping the exporter; the status call stayed at 688–776 ms. This is the failure F33 recorded.

**Predictions:**
- **Without MCP: correct.**
  - Luna 0.58 and 0.63, against the 0.50 and 0.65 predicted.
  - Luna `slow-redis` 4/6.
  - Terra `slow-redis` 6/6 and improved.
  - Terra `slow-sql` level and `read-only` improved.
- **With MCP: half wrong.** The gains were not smaller on luna (0.71, 0.57, `slow-redis` 5/6 against ≥ 3/6 predicted).
  On terra they were smaller (0.81, 0.91). The MCP route did not compete with the skill: it was loaded 36/36 with MCP.
- **Branch arm replicate:** it varied from DP. Luna `read-only` passed 4/6 here against 6/6 in `dp`, and luna `slow-redis` 1/6 against 0/6.
  So the D1 pass gains on luna `read-only` partly reflect the control's draw.

**Limits:**
- One app, n = 6 per cell.
- `aspire-diagnose` is the suite's version, with the Redis port-probe recipe of 2026-11-20. It names PostgreSQL and
  Redis only in its dependency step.
- Authoring scenarios are not measured.

## DPW: `aspire wait --all` first in `aspire-orchestration` (aspire-skills#265)

Opened 2026-12-18 (user request). In DP and DPD, none of 89 cold starts with any skill set used `aspire wait --all`. The
dev-perf skills offered it last, behind a condition, and agents followed the skill over `AGENTS.md`.
[microsoft/aspire-skills#265](https://github.com/microsoft/aspire-skills/pull/265) reorders the guidance: `--all` after
a start, and named resources only when the task needs just those.

**Arms** (same CLI pin and suite `03301964`, matrix `devperf3` = `devperf2` + one cell; every earlier task regenerated
byte-identical):
- `aspire-devperf-branch`: the control, as in DP and DPD.
- `aspire-devperf-pr265`: the same delivery (`agent init --skills aspire`, then the clone and copy), from branch
  `sebros/orchestration-wait-all-first`, build refused unless HEAD is `2e40898b`. Only `aspire-orchestration/SKILL.md`
  and `references/agent-workflows.md` differ from `7669d87a`. Expected tree digest:
  `sha256:1495d952e96ea5e029e29ac6d629f766f42d2d753f294fb88b901bd286fb5e31`.

**Cells:** `cold-start` on both arms, luna (round `dpw`) and terra (round `dpw-terra`), 6 trials each: 24 trials.

### Decision rules (written 2026-12-18, before any `dpw` trial)

- **W1, adoption:** `aspire wait --all` used in ≥ 4 of 6 `-pr265` trials on each model, against the control's count.
- **W2, guard:** time `-pr265` ÷ control < 1.20 on each model, with no pass lost. DP's thresholds apply.
- **Verdict:** "merge" if W1 and W2 hold on both models.

### Predictions

- W1: `--all` in 5–6 of 6 on both models; the control stays at 0. Wait calls drop to about one per trial (control about two).
- W2: time level (0.90–1.10×), because cold-start time is the AppHost's own start-up (F21). Tokens level.

### DPW results

Rounds `dpw` (luna) and `dpw-terra`, 2026-12-18; tables in [results/dp.md §6](results/dp.md).
- **Data:** 24 of 24 graded, all passed.
- **Digests:** every trial's skills tree matches its arm.
- **Oracle gate:** `dpw-gate` 1/1.

| Model | Arm | `--all` | several names in one call | one name per call only | wait calls (median) | Median s | Tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| luna | branch (control) | 0/6 | 6/6 | 0/6 | 1 | 48 | 105,828 |
| luna | #265 | 1/6 | 1/6 | 4/6 | 2 | 48 | 90,746 |
| terra | branch (control) | 0/6 | 6/6 | 0/6 | 1 | 50 | 92,545 |
| terra | #265 | **6/6** | 0/6 | 0/6 | 1 | 52 | 92,765 |

- **W1 adoption: holds on terra (6/6), fails on luna (1/6).** All six luna trials loaded the #265 `aspire-orchestration`
  and then read the workspace `README.md`. That file says "Start with `aspire start … --isolated`, then
  `aspire wait boardadmin` and `aspire wait bingoboard`". Four luna trials ran exactly those two waits.
  - With the control's skill, luna used the combined form (`aspire wait boardadmin bingoboard`) in 6/6, despite the README.
  - #265's "name resources only when the task needs just those" seems to have let luna treat the README's list as the
    task's subset.
  - The README is the same for both arms. A repository whose own docs name per-resource waits will keep getting
    them from the cheapest model.
- **W2 guard: holds.** Time ratios 0.99 (CI 0.93–1.10) on luna and 1.04 (CI 0.98–1.17) on terra; tokens 0.86 and 1.00;
  no pass lost.
- **Verdict by the rule: not "merge"**, because W1 fails on luna. The change is harmless (W2), it makes the strong model
  follow `--all`, and it aligns the skill with `AGENTS.md`. It does not override a README that names the waits. The
  time prediction held; the adoption prediction (5–6/6 on both models) did not.
- **What would settle luna:** say in the skill that `--all` applies even when the project's docs list resources one
  by one; or run luna on a README that gives only the start command.

### DPW2: the same cells with a README that gives only the start command

Opened 2026-12-18 (user decision: remove the per-resource waits from the README rather than add a tie-breaker to the skill).
- **The change:** `common/aspire-overlay/README.md` now says only "Start with `aspire start --apphost apphost.cs
  --non-interactive --isolated`." The sentence "then `aspire wait boardadmin` and `aspire wait bingoboard`" is gone.
- **The re-pin:** `track/` was re-pinned with `tools/track.sh repin --matrix devperf3`, giving suite `08c4cd8`, tasks `42c1745`,
  dataset `ed5b473`. Against suite `03301964`, only `PIN.json` and this README differ.
- **Reach:** every `track/` Aspire task's workspace changes. Earlier rounds keep their own pins.

**Cells:** the same as DPW. `cold-start` × (`aspire-devperf-branch`, `aspire-devperf-pr265`) × (luna, terra) × 6, in rounds `dpw2`
and `dpw2-terra`: 24 trials. Both cells were gated again on the new suite.

**Rules:** W1 and W2 as written for DPW, judged on `dpw2` alone.

**Predictions:**
- `-pr265` uses `--all` in ≥ 5/6 on both models.
- The control keeps the named-resources form, as its skill leads with it.
- Time is level on both models.

#### DPW2 results

Rounds `dpw2` and `dpw2-terra`, 2026-12-18; tables in [results/dp.md §7](results/dp.md).
- **Data:** 24 of 24 graded, all passed.
- **Digests:** all match their arm.
- **Oracle gate:** `dpw2-gate` 2/2.

| Model | Arm | `--all` | wait calls (median) | Median s | Tokens |
|---|---|---:|---:|---:|---:|
| luna | branch (control) | **6/6** | 1 | 51 | 101,530 |
| luna | #265 | 6/6 | 1 | 48 | 112,160 |
| terra | branch (control) | **6/6** | 1 | 50 | 92,556 |
| terra | #265 | 6/6 | 1 | 49 | 92,716 |

- **W1 holds and W2 holds**: time 0.95× (CI 0.86–1.09) and 0.98× (CI 0.91–1.12). But the control also used `--all` in 12 of 12
  trials, so **#265 makes no measurable difference once the README stops naming the resources.** Every control trial
  loaded the unchanged `aspire-orchestration`, read the README, and ran `aspire wait --all --apphost apphost.cs`.
- **The prediction that the control would keep naming resources was wrong.** So was the mechanism written for DP, that agents
  take the first form a skill shows. The named waits in DP, DPD and DPW came from the workspace README, which spelled out
  `aspire wait boardadmin` and `aspire wait bingoboard`. The "0 of 89 cold starts used `--all`" above was measured with that README.
- **For the PR:** #265 is harmless (level time, tokens and passes) and makes the skill agree with `AGENTS.md`. On this
  fixture it changes behavior only where a project doc lists the resources, and there it moved terra to `--all` and
  luna away from it (DPW).
