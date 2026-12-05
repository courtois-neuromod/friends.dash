"""Static server for the player: `/` is the player dir, `/bundle/` a bundle dir.

Stdlib only. Adds what a video player needs (HTTP Range, correct MIME types, no-cache JSON) to
`SimpleHTTPRequestHandler`, and guards against path traversal.

Traversal guard: the URL path is percent-decoded, then rejected (404) if any segment is `..`,
contains a backslash or a NUL. The remaining segments are joined to the root *without resolving
symlinks*, so a symlink inside the bundle (e.g. `source_data` links) is followed, while no URL can
climb out of its root. Directory listings are not served.
"""

import argparse
import errno
import mimetypes
import os
import re
import sys
import urllib.parse
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CHUNK = 1 << 20
BUNDLE_PREFIX = "/bundle/"
_QUIET_ERRORS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")

MIME = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".bin": "application/octet-stream",
    ".mp4": "video/mp4",
    ".json": "application/json",
    ".css": "text/css",
    ".html": "text/html",
    ".png": "image/png",
}


def parse_range(header, size):
    """Return (start, end) inclusive for a single `bytes=` range, None if unparsable
    (ignored, full response), or False if unsatisfiable (416)."""
    match = _RANGE.match((header or "").strip())
    if not match or (match.group(1) == "" and match.group(2) == ""):
        return None
    first, last = match.groups()
    if first == "":  # suffix: last n bytes
        n = int(last)
        if n == 0 or size == 0:
            return False
        return max(size - n, 0), size - 1
    start = int(first)
    end = size - 1 if last == "" else min(int(last), size - 1)
    if start >= size or (last != "" and int(last) < start):
        return False
    return start, end


class PlayerHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, player_dir, bundle_dir, **kwargs):
        self.player_dir = Path(player_dir)
        self.bundle_dir = Path(bundle_dir)
        super().__init__(*args, directory=str(self.player_dir), **kwargs)

    # -- routing ------------------------------------------------------------------------------
    def translate_path(self, path):
        """Map a URL path to a file under one of the two roots; None when it is not allowed."""
        path = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
        root = self.player_dir
        if path.startswith(BUNDLE_PREFIX):
            root, path = self.bundle_dir, path[len(BUNDLE_PREFIX) - 1:]
        segments = [s for s in path.split("/") if s not in ("", ".")]
        if any(s == ".." or "\\" in s or "\0" in s for s in segments):
            return None
        return os.path.join(root, *segments)

    def guess_type(self, path):
        suffix = os.path.splitext(str(path))[1].lower()
        return MIME.get(suffix) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"

    def _fail(self, status, headers=()):
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send_head(self):
        """Headers for GET/HEAD; returns an open file positioned at the range start, or None."""
        path = self.translate_path(self.path)
        if path is not None and os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if path is None or not os.path.isfile(path):
            self._fail(HTTPStatus.NOT_FOUND)
            return None
        try:
            handle = open(path, "rb")
        except OSError:
            self._fail(HTTPStatus.NOT_FOUND)
            return None
        size = os.fstat(handle.fileno()).st_size
        span = parse_range(self.headers.get("Range"), size)
        if span is False:
            handle.close()
            self._fail(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE,
                       [("Content-Range", f"bytes */{size}"), ("Accept-Ranges", "bytes")])
            return None
        start, end = span if span else (0, size - 1)
        self.send_response(HTTPStatus.PARTIAL_CONTENT if span else HTTPStatus.OK)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        if span:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        length = end - start + 1 if size else 0
        self.send_header("Content-Length", str(length))
        if path.endswith(".json"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        handle.seek(start)
        self._remaining = length
        return handle

    def _stream(self, handle):
        try:
            remaining = self._remaining
            while remaining > 0:
                chunk = handle.read(min(CHUNK, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        finally:
            handle.close()

    def do_GET(self):
        try:
            handle = self.send_head()
            if handle:
                self._stream(handle)
        except _QUIET_ERRORS:
            self.close_connection = True

    def do_HEAD(self):
        try:
            handle = self.send_head()
            if handle:
                handle.close()
        except _QUIET_ERRORS:
            self.close_connection = True

    def handle(self):
        try:
            super().handle()
        except _QUIET_ERRORS:
            pass

    def log_message(self, format, *args):  # noqa: A002
        if os.environ.get("PLAYER_SERVE_QUIET") != "1":
            super().log_message(format, *args)


def make_server(player_dir, bundle_dir, host="127.0.0.1", port=8000, fallback=0):
    """
    A ThreadingHTTPServer (not started); `port=0` picks a free port (`server.server_port`).

    When `port` is busy, tries the next `fallback` ports, then lets the OS pick one; with
    `fallback=0` a busy port raises OSError.
    """
    handler = partial(PlayerHandler, player_dir=player_dir, bundle_dir=bundle_dir)
    candidates = [port] if not port or not fallback else [
        *range(port, port + fallback + 1), 0]
    for candidate in candidates:
        try:
            server = ThreadingHTTPServer((host, candidate), handler)
        except OSError as err:
            if err.errno != errno.EADDRINUSE or candidate == candidates[-1]:
                raise
            continue
        server.daemon_threads = True
        return server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--player", default="output_data/player")
    parser.add_argument("--bundle", default="output_data/bundle")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    server = make_server(args.player, args.bundle, args.host, args.port, fallback=20)
    print(f"Serving http://{args.host}:{server.server_port}/  (bundle: {args.bundle})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
