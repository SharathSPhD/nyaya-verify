"""Counted `claude -p` wrapper: file-locked call counter, hard cap, no tools, no MCP, no API-key env."""
import fcntl
import os
import subprocess
from pathlib import Path

CAP = 400
COUNT = Path(__file__).parents[2] / "calls.txt"


def _bump():
    COUNT.touch()
    with COUNT.open("r+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        n = int(f.read().strip() or 0)
        if n >= CAP:
            raise RuntimeError(f"claude -p call cap {CAP} reached")
        f.seek(0); f.truncate(); f.write(str(n + 1))
        return n + 1


def claude_p(system: str, msg: str, model="claude-sonnet-5-5", timeout=600) -> str:
    _bump()
    env = {k: v for k, v in os.environ.items() if "ANTHROPIC" not in k and "API_KEY" not in k}
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
           "--no-session-persistence", "--system-prompt", system]
    out = subprocess.run(cmd, input=msg, capture_output=True, text=True, timeout=timeout, env=env, cwd="/tmp")
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError((out.stderr or out.stdout).strip()[:300])
    return out.stdout
