#!/usr/bin/env bash
# One-line launcher for the Fintwin game.
#   fintwin-game/play.sh [release_dir]      (default: newest folder in twin/releases, e.g. v0.1-tiny)
# Starts the engine API on 127.0.0.1:8810 (reuses it if already up), then opens the Unity project; press Play.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${FINTWIN_PORT:-8810}"
REL="${1:-$(ls -d "$HERE"/../twin/releases/*/ 2>/dev/null | sort -V | tail -1)}"
[ -d "$REL" ] || { echo "No twin release found (looked in $HERE/../twin/releases). Pass one: play.sh <release_dir>"; exit 1; }
REL="$(cd "$REL" && pwd)"
if curl -sf "http://127.0.0.1:$PORT/game/world" >/dev/null 2>&1; then
  echo "Engine API already running on :$PORT"
else
  echo "Starting engine API on :$PORT for $REL"
  (cd "$HERE/engine" && PYTHONPATH=. nohup python3 -m fintwin_game.server "$REL" >/tmp/fintwin-engine.log 2>&1 &)
  for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PORT/game/world" >/dev/null 2>&1 && break; sleep 0.5; done
  curl -sf "http://127.0.0.1:$PORT/game/world" >/dev/null || { echo "Engine failed to start; see /tmp/fintwin-engine.log"; exit 1; }
fi
UNITY="${UNITY_CLI:-$HOME/.unity/bin/unity}"
command -v unity >/dev/null 2>&1 && UNITY="$(command -v unity)"
if [ -x "$UNITY" ]; then
  echo "Opening Unity project..."; nohup "$UNITY" open "$HERE/unity/FintwinGame" --accept-upgrades </dev/null >/tmp/fintwin-unity-open.log 2>&1 &
else
  echo "Unity CLI not found; open fintwin-game/unity/FintwinGame in Unity Hub."
fi
echo "Engine ready at http://127.0.0.1:$PORT. In Unity: open Assets/Scenes/SampleScene and press Play."
