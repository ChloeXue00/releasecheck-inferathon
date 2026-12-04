"""Serve the local ReleaseCheck workspace and its same-origin JSON API."""

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from cases import public_cases
from releasecheck import ROOT, ReleaseCheck, portable_state


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "public"), **kwargs)

    def json_response(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def local_origin(self):
        port = self.server.server_address[1]
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = self.headers.get("Host", "")
        return host in allowed and self.headers.get("Origin") in {None, f"http://{host}"}

    def do_GET(self):
        if not self.local_origin():
            self.json_response({"error": "Use the local ReleaseCheck address."}, 403)
            return
        path = urlsplit(self.path).path
        if path == "/api/cases":
            self.json_response(public_cases())
        elif path.startswith("/api/"):
            self.json_response({"error": "Unknown API route."}, 404)
        else:
            super().do_GET()

    def do_POST(self):
        if not self.local_origin():
            self.json_response({"error": "Use the local ReleaseCheck address."}, 403)
            return
        path = urlsplit(self.path).path
        if path not in {"/api/triage", "/api/decision"}:
            self.json_response({"error": "Unknown API route."}, 404)
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response({"error": "Send a JSON request body."}, 415)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 28_000:
                raise ValueError("Request body size is invalid.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise ValueError("Expected a JSON object.")
            if path == "/api/triage":
                state = self.server.app.triage(request.get("report"), request.get("requested_action"))
            else:
                state = self.server.app.decide(request.get("id"), request.get("approve"))
        except KeyError:
            self.json_response({"error": "This triage session is no longer available."}, 404)
        except (ValueError, UnicodeError) as error:
            self.json_response({"error": str(error)}, 400)
        else:
            self.json_response(portable_state(state))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8174)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.app = ReleaseCheck()
        print(f"ReleaseCheck on http://127.0.0.1:{server.server_address[1]}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
