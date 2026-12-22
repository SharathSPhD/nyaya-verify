"""No unauthenticated API on a network address unless the operator asks for it by name."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from nyaya_verify.platform.service import Platform, make_server
from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import InsecureBind, check_bind, make_app

ROOT = Path(__file__).parents[1]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("NYAYA_API_KEY", "NYAYA_INSECURE_NO_AUTH", "NYAYA_API_AUTH", "NYAYA_BEHIND_TLS_PROXY",
              "NYAYA_INSECURE_PUBLIC", "NYAYA_APPROVERS"):
        monkeypatch.delenv(k, raising=False)


@pytest.mark.parametrize("host", ["0.0.0.0", "", "10.0.0.5", "::", "myhost.internal"])
def test_network_address_without_key_is_refused(host):
    with pytest.raises(InsecureBind, match="NYAYA_API_KEY"):
        check_bind(host, None)
    with pytest.raises(InsecureBind):
        check_bind(host, "")


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.1.1", "::1", "localhost"])
def test_loopback_needs_no_key(host):
    check_bind(host, None)


def test_make_app_refuses_then_starts_with_key_or_explicit_override(monkeypatch):
    with pytest.raises(InsecureBind):
        make_app(Nyaya(), host="0.0.0.0", port=0)
    with pytest.raises(InsecureBind, match="NYAYA_API_AUTH"):     # one shared key and no TLS is not enough
        make_app(Nyaya(), host="0.0.0.0", port=0, api_key="k")
    make_app(Nyaya(), host="0.0.0.0", port=0, insecure_no_auth=True).server_close()
    monkeypatch.setenv("NYAYA_INSECURE_NO_AUTH", "1")
    make_app(Nyaya(), host="0.0.0.0", port=0).server_close()


def test_platform_server_has_no_auth_so_needs_the_override():
    plat = Platform.from_config(ROOT / "configs" / "platform.yaml")
    with pytest.raises(InsecureBind):
        make_server(plat, "0.0.0.0", 0)
    make_server(plat, "0.0.0.0", 0, insecure_no_auth=True).server_close()


def test_cli_serve_exits_with_the_reason():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-m", "nyaya_verify.cli", "serve", "--host", "0.0.0.0", "--port", "0"],
                       env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "refusing to listen" in r.stderr and "Traceback" not in r.stderr


def test_docker_files_do_not_switch_the_check_off():
    compose, docker = ROOT / "docker-compose.yml", ROOT / "Dockerfile"
    if not compose.exists() or not docker.exists():
        pytest.skip("no container files in this tree")
    text = compose.read_text()
    assert "NYAYA_API_AUTH:" in text and "NYAYA_BEHIND_TLS_PROXY:" in text
    assert "8787:8787" not in text                      # only the TLS proxy publishes a port
    for f in (compose, docker):
        code = "\n".join(ln for ln in f.read_text().splitlines() if not ln.lstrip().startswith("#"))
        assert "INSECURE" not in code and "--insecure-no-auth" not in code
