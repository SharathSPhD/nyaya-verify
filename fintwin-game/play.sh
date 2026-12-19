#!/usr/bin/env bash
# One-line launcher: fresh twin release -> engine API (port 8810) -> the game.
#   fintwin-game/play.sh [release_dir]
# Release choice: argument, else the newest MANIFEST among ~/fin1/nyaya-verify-main/twin/releases/* and ~/fin1/twin-runs/*/release
# (the main clone is fast-forwarded first, like start-twin.sh). Any engine of ours already on the port is stopped and restarted,
# so a relaunch always serves fresh data. Then it runs the built player (Builds/FintwinGame.app) or opens the Unity project.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${FINTWIN_PORT:-8810}"
MAIN="${FINTWIN_MAIN:-$HOME/fin1/nyaya-verify-main}"
RUNS="${FINTWIN_RUNS:-$HOME/fin1/twin-runs}"
if [ -d "$MAIN/.git" ] || [ -f "$MAIN/.git" ]; then
  git -C "$MAIN" fetch -q origin 2>/dev/null && { git -C "$MAIN" merge -q --ff-only origin/main 2>/dev/null || git -C "$MAIN" checkout -q --detach origin/main 2>/dev/null || true; } || true
fi
if [ -n "${1:-}" ]; then REL="$1"; else
  REL="$(ls -td "$MAIN"/twin/releases/*/ "$RUNS"/*/release/ 2>/dev/null | while read -r d; do [ -f "$d/MANIFEST.json" ] && echo "$(stat -f %m "$d/MANIFEST.json") $d"; done | sort -rn | head -1 | cut -d' ' -f2-)"
fi
[ -n "$REL" ] && [ -d "$REL" ] || { echo "No twin release found (looked in $MAIN/twin/releases and $RUNS/*/release). Pass one: play.sh <release_dir>"; exit 1; }
REL="$(cd "$REL" && pwd)"
# stop our own engine if one is already serving (check the command line before killing)
for pid in $(lsof -ti tcp:"$PORT" -sTCP:LISTEN 2>/dev/null || true); do
  if ps -o command= -p "$pid" | grep -q "fintwin_game.server"; then kill "$pid" 2>/dev/null || true; sleep 0.5; else echo "Port $PORT is used by another program (pid $pid); set FINTWIN_PORT"; exit 1; fi
done
PY="$HOME/fin1/twin-venv-main/bin/python3.12"; [ -x "$PY" ] || PY=python3
echo "Release: $REL"
( cd "$HERE/engine" && PYTHONPATH=. FINTWIN_PORT="$PORT" exec nohup "$PY" -m fintwin_game.server "$REL" ) >/tmp/fintwin-engine.log 2>&1 </dev/null &
for _ in $(seq 1 120); do curl -sf "http://127.0.0.1:$PORT/game/world" >/dev/null 2>&1 && break; sleep 0.5; done
curl -sf "http://127.0.0.1:$PORT/game/world" >/dev/null || { echo "Engine failed to start; see /tmp/fintwin-engine.log"; exit 1; }
echo "Engine API ready on :$PORT"
APP="$HERE/unity/FintwinGame/Builds/FintwinGame.app"
UNITY="${UNITY_CLI:-$HOME/.unity/bin/unity}"; command -v unity >/dev/null 2>&1 && UNITY="$(command -v unity)"
if [ -d "$APP" ] && [ -z "${FINTWIN_EDITOR:-}" ]; then
  open -n "$APP"; echo "Game launched. F = fullscreen, A = agent plays, Esc = back."
elif [ -x "$UNITY" ]; then
  nohup "$UNITY" open "$HERE/unity/FintwinGame" --accept-upgrades </dev/null >/tmp/fintwin-unity-open.log 2>&1 &
  echo "Opening the Unity project: press Play."
else echo "No built player and no Unity CLI: open fintwin-game/unity/FintwinGame in Unity Hub and press Play."; fi
