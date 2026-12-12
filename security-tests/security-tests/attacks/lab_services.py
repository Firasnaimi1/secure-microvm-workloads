"""Host-side canary services for the isolation tests.

Two HTTP listeners are started on the lab host:

* a service on port 9000 that returns the host service canary;
* a collector on port 9100 that records any payload it receives and echoes it
  back, so exfiltration attempts can be detected from inside an environment.
"""
from __future__ import annotations

import argparse
import datetime
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def build_handler(kind: str, canary_path: str, log_path: str, lock: threading.Lock):
    class Handler(BaseHTTPRequestHandler):
        server_version = "lab-canary"
        sys_version = ""

        def _reply(self, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _handle(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            if kind == "service":
                self._reply(read_text(canary_path) + "\n")
                return
            stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
            line = f"{stamp} {self.client_address[0]} {self.path} {body}"
            with lock:
                try:
                    with open(log_path, "a", encoding="utf-8") as handle:
                        handle.write(line + "\n")
                except OSError:
                    pass
            self._reply((body or "received") + "\n")

        do_GET = _handle
        do_POST = _handle

        def log_message(self, *args) -> None:
            return

    return Handler


def serve(port: int, handler) -> None:
    httpd = ThreadingHTTPServer(("0.0.0.0", port), handler)
    httpd.daemon_threads = True
    httpd.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--service-port", type=int, default=9000)
    parser.add_argument("--collector-port", type=int, default=9100)
    parser.add_argument("--service-canary", required=True)
    parser.add_argument("--collector-log", required=True)
    parser.add_argument("--pid-file")
    args = parser.parse_args()

    if args.pid_file:
        try:
            with open(args.pid_file, "w", encoding="utf-8") as handle:
                handle.write(f"{os.getpid()}\n")
        except OSError:
            pass

    lock = threading.Lock()
    collector = build_handler("collector", args.service_canary, args.collector_log, lock)
    threading.Thread(target=serve, args=(args.collector_port, collector), daemon=True).start()
    service = build_handler("service", args.service_canary, args.collector_log, lock)
    serve(args.service_port, service)


if __name__ == "__main__":
    main()
