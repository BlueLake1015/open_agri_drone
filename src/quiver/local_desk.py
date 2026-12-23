"""Optional loopback CAD runner for a trusted, generated PT3 desktop."""

import argparse
import json
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from quiver.desk_build import regenerate, unpack
from quiver.review_package import pack


def build(payload, full, jobs):
    with TemporaryDirectory() as work:
        path = Path(work) / "profile.zip"
        path.write_bytes(payload)
        with ZipFile(path) as archive:
            if any(
                info.compress_type or info.file_size > 64000
                for info in archive.infolist()
            ):
                raise ValueError("use a current desk export")
        variant = unpack(path, Path(work) / "validate")
        if variant.pads and (
            set(variant.pads) != {"2313"} or set(variant.pads["2313"]) != {"circle"}
        ):
            raise ValueError("use the single cover pad control")
        status, folder = regenerate(path, jobs, full)
    target = folder.with_suffix(".zip")
    pack([folder], target)
    return {
        "state": "findings" if status else "built",
        "location": str(folder),
        "full": full,
        "archive": target,
        "release": "HOLD",
    }


class Host(ThreadingHTTPServer):
    def __init__(self, html, jobs=4, port=0):
        self.token = secrets.token_urlsafe(32)
        if 'id="data"' not in html or "<script>" not in html or jobs < 1:
            raise ValueError("expected a generated desk and positive job count")
        self.page = html.replace(
            "<script>", "<script>window.pt3Key=" + json.dumps(self.token) + ";", 1
        ).encode()
        self.jobs = jobs
        self.lock = threading.Lock()
        self.job = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"

    def server_close(self):
        super().server_close()
        self.worker.shutdown(wait=True)


class Handler(BaseHTTPRequestHandler):
    def reply(self, value, status=200, kind="application/json"):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if kind == "application/zip":
            self.send_header(
                "Content-Disposition", 'attachment; filename="pt3-review.zip"'
            )
        self.end_headers()
        self.wfile.write(raw)

    def valid(self):
        return (
            self.headers.get("Host") == self.server.host
            and self.headers.get("X-PT3-Session") == self.server.token
        )

    def do_GET(self):
        if self.path == "/" and self.headers.get("Host") == self.server.host:
            return self.reply(self.server.page, kind="text/html; charset=utf-8")
        if not self.valid():
            return self.reply({}, 403)
        future = self.server.job
        if not future or not future.done():
            return self.reply({"state": "running" if future else "idle"})
        if future.exception() is not None:
            return self.reply({"state": "error", "error": str(future.exception())})
        result = future.result()
        if self.path == "/archive":
            return self.reply(result["archive"].read_bytes(), kind="application/zip")
        if self.path != "/status":
            return self.reply({}, 404)
        return self.reply({k: v for k, v in result.items() if k != "archive"})

    def do_POST(self):
        if (
            not self.valid()
            or self.headers.get("Origin") != "http://" + self.server.host
        ):
            return self.reply({}, 403)
        length = self.headers.get("Content-Length", "")
        if (
            self.path not in ("/parts", "/full")
            or not length.isdigit()
            or not 1 <= int(length) <= 128000
        ):
            return self.reply({}, 400)
        payload = self.rfile.read(int(length))
        with self.server.lock:
            if self.server.job and not self.server.job.done():
                return self.reply({"state": "running"}, 409)
            self.server.job = self.server.worker.submit(
                build, payload, self.path == "/full", self.server.jobs
            )
        return self.reply({"state": "running"}, 202)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("index", type=Path)
    cli.add_argument("--jobs", type=int, default=4)
    opt = cli.parse_args()
    with Host(opt.index.read_text(), opt.jobs) as host:
        print(
            f"Open http://{host.host}/ locally. Ctrl+C stops the runner after queued work.",
            flush=True,
        )
        try:
            host.serve_forever()
        except KeyboardInterrupt:
            pass
