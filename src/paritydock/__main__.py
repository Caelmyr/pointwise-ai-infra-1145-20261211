"""ParityDock command line and local shadow worker gateway."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from .api import directory, invoke
from .common import Fault, encoding
from .storage import Dock
from .workload import benchmark, demo, replay


def handle(dock, path, body=None):
    path = urlsplit(path).path
    if body is None:
        if path == "/healthz":
            return 200, {"ready": True, "service": "paritydock"}
        if path == "/routes":
            return 200, directory()
    elif path.startswith("/dock/"):
        try:
            return 200, invoke(dock, path[6:], body)
        except Fault as fault:
            return 404 if fault.code.endswith("-missing") else 409, fault.response()
    return 404, {"error": "route-missing"}


def serve(dock, host, port):
    class Handler(BaseHTTPRequestHandler):
        def output(self, result):
            status, body = result
            payload = encoding(body) + b"\n"
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self.output(handle(dock, self.path))

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 10_000_000:
                    raise ValueError("invalid body length")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("expected object")
            except (ValueError, UnicodeError):
                self.output((400, {"error": "invalid-json"}))
                return
            self.output(handle(dock, self.path, body))

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer((host, port), Handler) as server:
        print(encoding({"port": server.server_port, "host": host}).decode(), flush=True)
        server.serve_forever()


def json_arg(text):
    try:
        body = json.loads(Path(text[1:]).read_bytes() if text.startswith("@") else text)
    except (OSError, ValueError) as cause:
        raise Fault("invalid-json") from cause
    if not isinstance(body, dict):
        raise Fault("expected-object")
    return body


def main(argv=None):
    parser = argparse.ArgumentParser(prog="paritydock")
    parser.add_argument("--db", default=":memory:")
    actions = parser.add_subparsers(dest="action", required=True)
    for route in directory()["POST"]:
        command = actions.add_parser(route[6:])
        command.add_argument("body", nargs="?", default="{}")
    actions.add_parser("demo")
    actions.add_parser("routes")
    server = actions.add_parser("serve")
    server.add_argument("--port", type=int, default=23343)
    server.add_argument("--host", default="127.0.0.1")
    bench = actions.add_parser("bench")
    bench.add_argument("--count", type=int, default=128)
    bench.add_argument("--runs", type=int, default=4)
    fuzz = actions.add_parser("fuzz")
    fuzz.add_argument("--seed", type=int, default=31)
    fuzz.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args(argv)
    try:
        if args.action == "routes":
            result = directory()
        elif args.action == "demo":
            result = demo()
        elif args.action == "bench":
            result = benchmark(args.count, args.runs)
        elif args.action == "fuzz":
            result = replay(args.seed, args.rounds)
        else:
            dock = Dock(args.db)
            try:
                if args.action == "serve":
                    serve(dock, args.host, args.port)
                    return 0
                result = invoke(dock, args.action, json_arg(args.body))
            finally:
                dock.close()
        print(encoding(result).decode())
        return int(args.action == "fuzz" and bool(result["mismatch"]))
    except Fault as fault:
        print(encoding(fault.response()).decode(), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
