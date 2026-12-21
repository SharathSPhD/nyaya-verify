"""Content-Length is checked before reading, and an early refusal never leaves body bytes to be parsed."""
import socket
import threading

import pytest

from nyaya_verify.sdk import Nyaya
from nyaya_verify.server import make_app


@pytest.fixture
def port():
    s = make_app(Nyaya(), port=0, api_key="k", max_body=1000)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def raw(port, head, body=b""):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as c:
        c.sendall(head.encode() + body)
        got = b""
        try:
            while chunk := c.recv(65536):
                got += chunk
        except (ConnectionError, TimeoutError):
            pass
    return got


@pytest.mark.parametrize("length", ["-1", "abc", "1e9"])
def test_bad_content_length_is_refused_without_reading_past_the_cap(port, length):
    got = raw(port, f"POST /v1/verify/aml HTTP/1.1\r\nHost: x\r\nX-API-Key: k\r\nContent-Length: {length}\r\n\r\n")
    assert got.startswith(b"HTTP/1.1 400")


@pytest.mark.parametrize("path,key", [("/v1/verify/aml", "wrong"), ("/nowhere", "k")])
def test_body_of_a_refused_request_is_not_parsed_as_a_new_request(port, path, key):
    smuggled = b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n"
    got = raw(port, f"POST {path} HTTP/1.1\r\nHost: x\r\nX-API-Key: {key}\r\nContent-Length: {len(smuggled)}\r\n\r\n",
              smuggled)
    assert got.count(b"HTTP/1.1 ") == 1
