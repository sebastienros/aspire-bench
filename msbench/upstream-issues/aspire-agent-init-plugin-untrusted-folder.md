---
repo: microsoft/aspire
title: "`aspire agent init`: skills registered as a plugin are silently missing for agents in an untrusted folder (CI, fresh containers, `copilot -p`)"
finding: DP
labels: []
status: filed
issue: https://github.com/microsoft/aspire/issues/23359
---

## Summary

`aspire agent init --skills aspire` registers the Aspire skills as a Copilot CLI plugin in
`.github/copilot/settings.json` (and offers to remove copied skill folders, #22080). Copilot CLI loads
project-declared plugins **only in a folder the user has trusted**. On a developer machine the trust prompt was
accepted once, so everything works. In any fresh environment (a CI job running `copilot -p`, a new dev
container or codespace, an evaluation harness, a teammate's first headless run), the folder is untrusted, the
plugin is skipped, and the agent runs **without any Aspire skill**. Nothing reports the gap: `agent init`
succeeds, the session starts, and a request for an Aspire skill returns "Skill not found".

Skills copied into `.github/skills` load in the same untrusted folder.

## Repro

Aspire CLI `17.1.0-preview.1.26616.10` (dev channel), Copilot CLI `1.0.126-4`, macOS. `GH_TOKEN` from `gh auth token`;
a fresh `COPILOT_HOME` stands in for a CI machine.

```bash
WORK=$(mktemp -d); export GH_TOKEN="$(gh auth token)"
PROMPT='Use the skill tool to load the skill named "aspire-orchestration". Then reply with exactly LOADED or NOT_FOUND. Do nothing else.'
mkapp() { mkdir -p "$1" && cd "$1" && git init -q . \
  && printf '#:sdk Aspire.AppHost.Sdk@17.1.0-preview.1.26616.10\nvar b = DistributedApplication.CreateBuilder(args);\nb.Build().Run();\n' > apphost.cs \
  && git add -A && git commit -qm init; }

# A: what `aspire agent init` produces
mkapp "$WORK/plugin"
aspire agent init --non-interactive --agents copilot --skills aspire --scope project --mcp=false
COPILOT_HOME="$WORK/home-a" copilot -p "$PROMPT" --allow-all-tools --log-dir "$WORK/log-a" --log-level all

# B: the same skills copied into the repository
mkapp "$WORK/copy"
git clone -q --depth 1 https://github.com/microsoft/aspire-skills "$WORK/src"
mkdir -p .github/skills && cp -R "$WORK/src/skills/." .github/skills/
COPILOT_HOME="$WORK/home-b" copilot -p "$PROMPT" --allow-all-tools

# A again, with the folder trusted in the fresh home
mkdir -p "$WORK/home-t" && printf '{"trusted_folders":["%s"]}\n' "$WORK/plugin" > "$WORK/home-t/config.json"
cd "$WORK/plugin" && COPILOT_HOME="$WORK/home-t" copilot -p "$PROMPT" --allow-all-tools
```

## Result

| Case | Result |
|---|---|
| A: plugin registered by `aspire agent init`, fresh home | `✗ skill(aspire-orchestration) Skill not found` → `NOT_FOUND`. Log: `Plugin maintenance skipped {"reason":"untrusted"}`, `Plugins loaded: []` |
| B: same skills in `.github/skills`, fresh home | `LOADED` |
| A with the folder in `trusted_folders` | `LOADED`; the plugin is installed into `installed-plugins/aspire-skills` at session start |

The same happens on a hosted evaluation runner that starts Copilot with a fresh per-task `COPILOT_HOME`:
plugin-registered skills were never available to the agent in 4 of 4 sessions (Copilot CLI 1.0.99 and 1.0.125),
while the same skill files copied into `.github/skills` were loaded.

## Why it matters

Unattended agents (CI jobs, coding agents, fresh containers) are the ones that never pass a trust prompt, so they are the ones that lose these skills.
In a repository where `agent init` replaced the copied skills with the plugin, those agents silently lose the
Aspire guidance (start/wait flow, diagnostics, guardrails) and fall back to generic exploration.

## Suggested changes

1. Keep copied skills as the default for workspaces that run headless or in CI. Do not offer to remove existing
   copies by default, or say what is lost when they are removed.
2. In the generated `AGENTS.md`, state that Aspire skills come from a plugin that loads only in a trusted folder,
   so a headless agent knows they may be missing.
3. Have `aspire agent init --non-interactive` warn that agents in a fresh environment get the plugin only after
   the folder is trusted, and name the copy option.

## Limits

Three local runs on one Copilot CLI version. Whether Copilot CLI offers a supported way to pre-trust a folder for
CI (the repro writes `trusted_folders` in `config.json`, which describes itself as managed automatically) is not
established. The unpinned marketplace installs the `main` branch of aspire-skills; that does not affect the trust
behaviour.
