"""The local platform server takes only a strict, capped Content-Length."""
import socket
import threading
from pathlib import Path

import pytest

from nyaya_verify.platform import service

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def address():
    server = service.make_server(service.Platform.from_config(ROOT / "configs" / "platform.yaml"), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("header,status", [("Content-Length: -1", 400), ("Content-Length: +5", 400),
                                           ("Content-Length: 5\r\nContent-Length: 6", 400),
                                           (f"Content-Length: {service.MAX_BODY + 1}", 413),
                                           ("Transfer-Encoding: chunked", 411), ("X-None: 1", 411)])
def test_bad_lengths_are_refused_without_reading_the_body(address, header, status):
    with socket.create_connection(address, timeout=5) as s:          # the connection stays open: no end of stream
        s.sendall(f"POST /verify/aml HTTP/1.1\r\nHost: x\r\n{header}\r\n\r\n".encode())
        assert s.recv(200).split()[1] == str(status).encode()
