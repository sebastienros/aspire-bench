#!/usr/bin/env bash
set -euo pipefail
mkdir -p /logs/verifier
printf '0\n' >/logs/verifier/reward.txt
{
  echo "== /app/.github/copilot/settings.json"; cat /app/.github/copilot/settings.json
  echo "== /app/AGENTS.md bytes"; wc -c </app/AGENTS.md
  echo "== /etc/aspire-skills-ref"; cat /etc/aspire-skills-ref
  echo "== /app/.github/skills tree"; (cd /app/.github/skills && find . -type f | LC_ALL=C sort | xargs sha256sum | sed 's/^/sha256:/'; printf 'tree sha256:%s\n' "$(find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -d' ' -f1)")
  echo "== aspire SKILL.md files on the machine (outside /app)"
  find / -xdev \( -path /proc -o -path /sys -o -path /app -o -path /var/lib/docker \) -prune -o -name SKILL.md -path '*aspire*' -print | LC_ALL=C sort | while read -r f; do printf 'sha256:%s  %s\n' "$(sha256sum <"$f" | cut -d' ' -f1)" "$f"; done
  echo "== git checkouts of aspire-skills"
  find / -xdev \( -path /proc -o -path /sys -o -path /var/lib/docker \) -prune -o -type d -name .git -print | while read -r g; do
    r="$(dirname "$g")"; u="$(git -C "$r" remote get-url origin 2>/dev/null)"
    case "$u" in *aspire-skills*) echo "$r origin=$u commit:$(git -C "$r" rev-parse HEAD) branch=$(git -C "$r" rev-parse --abbrev-ref HEAD)";; esac
  done
  echo "== /root/.copilot/settings.json"; cat /root/.copilot/settings.json
  echo "== skill loads in the runner's Copilot log (skillSource)"; grep -ohE '"skillSource":"[a-z]+"|"skillName":"[a-z-]+"' /output/copilot-cli.log /root/.copilot/logs/* 2>/dev/null | sort | uniq -c
  echo "== copilot state"; for h in /root /home/*; do [ -d "$h/.copilot" ] && find "$h/.copilot" -maxdepth 3 -not -path '*/logs/*' | LC_ALL=C sort; done
  echo "== copilot log lines on plugins"; grep -rhiE 'plugin|marketplace' /root/.copilot/logs /home/*/.copilot/logs 2>/dev/null | tail -200
} >/logs/verifier/plugin-evidence.txt 2>&1 || true
node /opt/benchmark/bench.mjs verify
printf '1\n' >/logs/verifier/reward.txt
