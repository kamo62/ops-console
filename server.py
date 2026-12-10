"""Serve the read-only Ops Console on loopback using the standard library."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ops_data import DEFAULT_DATA, OpsData

WEB_ROOT = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


class ConsoleHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in ASSETS:
            name, mime = ASSETS[url.path]
            self.respond(200, self.server.assets[name], mime)
        elif url.path == "/favicon.ico":
            self.respond(204, b"", "image/x-icon")
        elif url.path == "/api/catalog":
            self.json_response(200, self.server.data.catalog())
        elif url.path == "/api/service":
            self.serve_service(url.query)
        else:
            self.json_response(404, {"error": "Page or endpoint not found."})

    def serve_service(self, query):
        args = parse_qs(query)
        if set(args) != {"ref", "case"} or any(len(values) != 1 for values in args.values()):
            self.json_response(400, {"error": "Supply one service reference and one capture ID."})
            return
        try:
            view = self.server.data.service_view(args["ref"][0], args["case"][0])
        except KeyError:
            self.json_response(404, {"error": "Unknown service or evidence capture."})
        else:
            self.json_response(200, view)

    def json_response(self, status, data):
        self.respond(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def respond(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)


def make_server(port, folder=DEFAULT_DATA):
    data = OpsData(folder)
    assets = {name: (WEB_ROOT / name).read_bytes() for name, _ in ASSETS.values()}
    server = ThreadingHTTPServer(("127.0.0.1", port), ConsoleHandler)
    server.data = data
    server.assets = assets
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    try:
        server = make_server(args.port, args.data)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Cannot start Ops Console: {error}\n")
    with server:
        print(f"Ops Console running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
