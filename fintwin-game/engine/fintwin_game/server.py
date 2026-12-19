import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .store import Store

ROUTES = [(r"/game/world", "world"), (r"/game/country/([A-Z]{2})", "country"), (r"/game/bank/(B\d+)", "bank"),
          (r"/game/account/([\w]+)", "account"), (r"/game/txn/(T\d+)", "txn"),
          (r"/game/flows", "flows"), (r"/game/cases", "cases"), (r"/game/lane/([\w]+)", "lane"), (r"/game/packet/(T\d+)", "packet"), (r"/game/reveal/(T\d+)", "reveal"), (r"/game/packets/([A-Z]{2})", "packets")]


def make_server(release, port=8810):
    st = Store(release)

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            p = self.path.split("?")[0].rstrip("/")
            for pat, fn in ROUTES:
                m = re.fullmatch(pat, p)
                if m:
                    res = getattr(st, fn)(*m.groups())
                    body = json.dumps(res if res is not None else {"error": "not found"}).encode()
                    self.send_response(200 if res is not None else 404)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    return self.wfile.write(body)
            self.send_response(404); self.end_headers()
        def log_message(self, *a): pass

    return ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    import os; make_server(Path(sys.argv[1]), int(os.environ.get("FINTWIN_PORT", "8810"))).serve_forever()
