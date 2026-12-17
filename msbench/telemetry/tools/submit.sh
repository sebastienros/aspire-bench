#!/usr/bin/env bash
# Submits one cell (scenario x arm x model) to MSBench on CES staging and records the run.
#   [BENCH_AGENT=<harness>] [BENCH_TASK=<card>] tools/submit.sh <scenario> <arm> <model|oracle> [repeat] [round]
# `oracle` runs Harbor's reference solution (no model inference) to gate the remote graph.
# BENCH_AGENT picks the harness, each pinned to one package version:
#   github-copilot-cli (default)  Copilot CLI, the harness every result before T0.4 used
#   vscode                        VS Code agent mode; assets from agents/vscode (gen-tasks.mjs agent-assets)
#   claude-code                   Claude Code (the CLI is `latest` at setup, recorded per trial; the -cc arms are its variants)
# BENCH_AGENT_TIMEOUT_MULTIPLIER (optional) scales task.toml's agent timeout through Harbor, so a
# harness with fixed start-up overhead (VS Code: ~50 s launch + 186 s transport fallback, T0.4) gets
# the same working budget; it is recorded in the ledger as agent_timeout_multiplier.
# Every submission appends one JSON line per returned run ID to results/ledger.jsonl, with the
# harness, the Aspire build and skills tag the task was pinned to (and BENCH_TASK, the plan card, if set).
# BENCH_LEDGER names another ledger file; the selection benchmark (T3.9) keeps its runs in
# results/selection-ledger.jsonl so they never enter trials.jsonl, the cells or the series.
# BENCH_EXCLUDED=<reason> writes the ledger line with that `excluded` reason (pilots and probes).
# BENCH_DATASET=<path> submits from another dataset file (T4.5: track/dataset.jsonl, whose core tasks live
# under track/tasks at a newer pin); the row is found by scenario and arm, and the ledger line records
# `dataset` and `task_path`. Unset: dataset.jsonl and tasks/<scenario>/<arm>, as before.
set -euo pipefail
suite="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo="$(cd "$suite/../.." && pwd)"
scenario="$1"; arm="$2"; model="$3"; repeat="${4:-1}"; round="${5:-r1}"
data="${TELEMETRY_DATA_DIR:-$HOME/.aspire-bench/telemetry-runs}"
mkdir -p "$data/logs" "$suite/results"
ledger="${BENCH_LEDGER:-results/ledger.jsonl}"; [[ "$ledger" == /* ]] || ledger="$suite/$ledger"
export PATH="$HOME/Library/Application Support/pipx/venvs/msbench-cli/bin:$HOME/.local/bin:$PATH"
export MSBENCH_DISABLE_RUN_ANALYSIS=1
agent="${BENCH_AGENT:-github-copilot-cli}"
dataset="${BENCH_DATASET:-$suite/dataset.jsonl}"; [[ "$dataset" == /* ]] || dataset="$suite/$dataset"
if [[ -n "${BENCH_DATASET:-}" ]]; then
    task_dir="$(jq -er --arg b "aspire-telemetry-$scenario" --arg v "$arm" 'select(.variant_of_benchmark == $b and .benchmark_variant == $v) | .task_path' "$dataset")"
else
    task_dir="msbench/telemetry/tasks/$scenario/$arm"
fi
# The agent package (and for Copilot CLI the CLI itself) is pinned so every cell of a harness runs
# the same build.
agent_env=(); agent_assets=""
case "$agent" in
    github-copilot-cli)
        agent_package="github-copilot-cli=github-copilot-cli-pkg-main-20261014-215627"
        # BENCH_COPILOT_VERSION overrides the CLI (DP plugin probe); the ledger records it as copilot_cli_version.
        export USE_COPILOT_CLI_VERSION="${BENCH_COPILOT_VERSION:-1.0.99-0}"
        agent_env=(--env USE_COPILOT_CLI_VERSION) ;;
    vscode)
        # @vscode/vscode-copilot-evaluation-agent, published 2026-11-17.
        agent_package="vscode=0.20261117.7"
        # T4.8: the assets' agentSeconds (1,087 s) needs Harbor's outer budget raised with it.
        BENCH_AGENT_TIMEOUT_MULTIPLIER="${BENCH_AGENT_TIMEOUT_MULTIPLIER:-1.5}" ;;
    claude-code)
        agent_package="claude-code=v0.33.1794879102"
        # T4.7: the package installs @anthropic-ai/claude-code@latest in Harbor's agent setup. Its CLAUDE_CODE_VERSION
        # pin cannot be used here: on CES --env reaches the runner but not setup, and the runner then refuses the
        # mismatch (probes p4-probe-cc, 2026-11-19). The version every trial used is recorded instead (collect.py
        # agent_version). ALLOWED_TOOLS is read by the runner: its default list plus the aspire MCP server's tools,
        # which it would otherwise refuse in its non-interactive permission mode; the same for every claude-code arm.
        export ALLOWED_TOOLS="Bash,Edit,Glob,Grep,KillShell,LSP,MCPSearch,NotebookEdit,Read,Skill,Task,TaskCreate,TaskGet,TaskList,TaskOutput,TaskUpdate,ToolSearch,Write,mcp__aspire"
        agent_env=(--env ALLOWED_TOOLS) ;;
    *) echo "Unknown BENCH_AGENT '$agent' (github-copilot-cli, vscode, claude-code)" >&2; exit 1 ;;
esac

# T4.7: a -cc arm carries skills and MCP only where Claude Code reads them; under another harness it would be its
# parent arm with extra files.
if [[ "$arm" == *-cc && "$model" != oracle && "$agent" != claude-code ]]; then
    echo "Arm $arm is for BENCH_AGENT=claude-code only" >&2; exit 1
fi
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
log="$data/logs/$round-$scenario-$arm-$model${BENCH_AGENT:+-$agent}-$stamp.log"
common=(--dataset "$dataset" --benchmark "aspire-telemetry-$scenario" --variant "$arm"
    --backend ces-staging --acr msbenchstaging.azurecr.io --num_retries 0 --no-wait
    --data-dir "$data" --tag suite=aspire-telemetry --tag "round=$round" --tag "arm=$arm")
if [[ "$model" == oracle ]]; then
    mode=(--config fix_validation --workers 1 --tag kind=validation-no-model)
else
    mode=(--agent "$agent_package" --model "$model" ${agent_env[@]+"${agent_env[@]}"}
        --workers 1 --repeat "$repeat" --parallel_repeats --tag kind=model --tag "agent=$agent")
    # T4.4: BENCH_RESUME_TRAJECTORY=1 asks Harbor to resume each later step of a multi-step task in the
    # previous step's session (--harbor-resume-trajectory); oracle does not support it. Recorded in the ledger.
    if [[ "${BENCH_RESUME_TRAJECTORY:-}" == 1 ]]; then mode+=(--harbor-resume-trajectory); fi
    if [[ -n "${BENCH_AGENT_TIMEOUT_MULTIPLIER:-}" ]]; then
        mode+=(--harbor_agent_timeout_multiplier "$BENCH_AGENT_TIMEOUT_MULTIPLIER")
    fi
fi
# Read before submitting, so a run is never submitted without its ledger line.
# The toolchain pins as the remote build sees them: the task's Dockerfile at the dataset's task
# commit, and the skills provenance at the suite commit that task's compose file names.
task_sha="$(jq -er --arg p "$task_dir" 'select(.task_path == $p) | .task_repo_commit' "$dataset")"
dockerfile="$(git -C "$repo" show "$task_sha:$task_dir/environment/Dockerfile")"
suite_ref="$(git -C "$repo" show "$task_sha:$task_dir/environment/docker-compose.yaml" | grep -oE 'aspire-bench\.git#[0-9a-f]{40}:msbench/telemetry/(track/)?common' | head -1 | cut -d'#' -f2)"
suite_sha="${suite_ref%%:*}"; common_dir="${suite_ref#*:}"
# The current template declares ASPIRE_VERSION in two stages (same value): take the first.
aspire_build="$(sed -nE 's/^ARG ASPIRE_VERSION=(.*)/\1/p' <<<"$dockerfile" | head -1)+$(sed -nE 's/^ARG ASPIRE_COMMIT=(.*)/\1/p' <<<"$dockerfile" | head -1)"
skills_sha="$(git -C "$repo" show "$suite_sha:$common_dir/skills/PROVENANCE.md" | grep -m1 -oE '^\| `current` \| `microsoft/aspire-skills` @ `[0-9a-f]{40}` \(v[0-9.]+' | sed -E 's/.*@ `([0-9a-f]{40})` \((v[0-9.]+)/\2 \1/')"
# T2.10: the -agents arms copy common/agents-md/<AGENTS_MD>.md to /app/AGENTS.md; record its size.
agents_md="$(git -C "$repo" show "$task_sha:$task_dir/environment/docker-compose.yaml" | sed -nE 's/^ +AGENTS_MD: ([a-z0-9-]+)$/\1/p')"
agents_md_bytes="$([[ -n "$agents_md" ]] && git -C "$repo" show "$suite_sha:$common_dir/agents-md/$agents_md.md" | wc -c | tr -d ' ' || true)"
[[ -z "$agents_md" || "$agents_md_bytes" =~ ^[0-9]+$ ]] || { echo "Cannot read AGENTS.md for $task_dir at $suite_sha" >&2; exit 1; }
# VS Code does not read task.toml's MCP servers; it gets the same server from the assets folder that
# matches the task (see vscodeOverrides in gen-tasks.mjs).
if [[ "$agent" == vscode && "$model" != oracle ]]; then
    if git -C "$repo" show "$task_sha:$task_dir/task.toml" | grep -q '^\[\[environment.mcp_servers\]\]'; then
        agent_assets="$suite/agents/vscode/mcp"
    else
        agent_assets="$suite/agents/vscode/base"
    fi
    mode+=(--agent_assets "$agent_assets")
fi
[[ "$aspire_build" =~ ^[0-9][^+]*\+[0-9a-f]{40}$ && "$skills_sha" =~ ^v[0-9.]+\ [0-9a-f]{40}$ ]] || { echo "Cannot read pins for $task_dir at $task_sha" >&2; exit 1; }
# BENCH_DRY_RUN=1 prints what would be submitted (and the pins read) and submits nothing.
if [[ "${BENCH_DRY_RUN:-}" == 1 ]]; then
    echo "dry run: $task_dir @ ${task_sha:0:7} ($aspire_build, skills $skills_sha) dataset ${dataset#"$suite/"} round $round model $model x $repeat"
    exit 0
fi
cd "$repo"
msbench-cli run "${common[@]}" "${mode[@]}" >"$log" 2>&1 || { tail -30 "$log" >&2; exit 1; }
dataset_sha="$(shasum -a 256 "$dataset" | cut -d' ' -f1)"
dataset_rel="$([[ -n "${BENCH_DATASET:-}" ]] && echo "${dataset#"$suite/"}" || true)"
assets_sha="$([[ -n "$agent_assets" ]] && shasum -a 256 "$agent_assets/user-overrides.yaml" | cut -d' ' -f1 || true)"
# An oracle gate runs no harness.
if [[ "$model" == oracle ]]; then agent=""; agent_package=""; fi
grep -oE 'run[-_ ]?(id|ID)[^0-9]{0,12}[0-9]{16}|run-analysis/[0-9]{16}' "$log" | grep -oE '[0-9]{16}' | sort -u |
while read -r run_id; do
    jq -nc --arg run_id "$run_id" --arg scenario "$scenario" --arg arm "$arm" --arg model "$model" --arg round "$round" \
        --arg submitted_at "$stamp" --arg dataset_sha256 "$dataset_sha" --arg log "$log" --arg task_sha "$task_sha" \
        --arg aspire_build "$aspire_build" --arg skills_sha "$skills_sha" --arg task "${BENCH_TASK:-}" \
        --arg agent "$agent" --arg timeout_mult "${BENCH_AGENT_TIMEOUT_MULTIPLIER:-}" --arg agent_package "$agent_package" --arg assets "${agent_assets#"$suite/"}" --arg assets_sha "$assets_sha" \
        --arg agents_md "$agents_md" --arg agents_md_bytes "$agents_md_bytes" --arg resume "${BENCH_RESUME_TRAJECTORY:-}" --arg excluded "${BENCH_EXCLUDED:-}" --arg cc_version "${CLAUDE_CODE_VERSION:-}" \
        --arg dataset_rel "$dataset_rel" --arg task_path "$task_dir" --arg copilot_version "${BENCH_COPILOT_VERSION:-}" \
        '{run_id: $run_id, scenario: $scenario, arm: $arm, model: $model, round: $round, submitted_at: $submitted_at,
          dataset_sha256: $dataset_sha256, log: $log, task_repo_commit: $task_sha, aspire_build: $aspire_build,
          skills_sha: $skills_sha}
         + (if $agent == "" then {} else {agent: $agent} end)
         + (if $agent_package == "" then {} else {agent_package: $agent_package} end)
         + (if $assets == "" then {} else {agent_assets: $assets, agent_assets_sha256: $assets_sha} end)
         + (if $task == "" then {} else {task: $task} end)
         + (if $agents_md == "" then {} else {agents_md: $agents_md, agents_md_bytes: ($agents_md_bytes|tonumber)} end)
         + (if $timeout_mult == "" or $agent == "" then {} else {agent_timeout_multiplier: ($timeout_mult|tonumber)} end)
         + (if $resume == "1" and $agent != "" then {resume_trajectory: true} else {} end)
         + (if $excluded == "" then {} else {excluded: $excluded} end)
         + (if $agent != "claude-code" then {} else {agent_cli_version_requested: $cc_version} end)
         + (if $dataset_rel == "" then {} else {dataset: $dataset_rel, task_path: $task_path} end)
         + (if $copilot_version == "" or $agent != "github-copilot-cli" then {} else {copilot_cli_version: $copilot_version} end)' | tee -a "$ledger"
done
