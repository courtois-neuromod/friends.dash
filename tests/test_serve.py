import http.client
import threading

import pytest

from analysis.serve import make_server, parse_range

DATA = bytes(range(256)) * 40  # 10240 bytes


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("serve")
    player, bundle = root / "player", root / "bundle"
    (player / "js").mkdir(parents=True)
    (bundle / "stim").mkdir(parents=True)
    (player / "index.html").write_text("<html>player</html>")
    (player / "js" / "main.js").write_text("export {};")
    (bundle / "index.json").write_text("{}")
    (bundle / "stim" / "video.mp4").write_bytes(DATA)
    (bundle / "brain.bin").write_bytes(DATA[:100])
    (bundle / "index.html").write_text("bundle index")
    (root / "secret.txt").write_text("secret")
    (bundle / "link.txt").symlink_to(root / "secret.txt")  # symlinks inside the bundle: allowed
    httpd = make_server(player, bundle, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_port
    httpd.shutdown()
    httpd.server_close()


def get(port, path, method="GET", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp, body


def test_full_get(server):
    resp, body = get(server, "/bundle/stim/video.mp4")
    assert resp.status == 200 and body == DATA
    assert resp.getheader("Accept-Ranges") == "bytes"
    assert resp.getheader("Content-Length") == str(len(DATA))
    assert resp.getheader("Content-Type") == "video/mp4"


def test_range(server):
    resp, body = get(server, "/bundle/stim/video.mp4", headers={"Range": "bytes=10-19"})
    assert resp.status == 206 and body == DATA[10:20]
    assert resp.getheader("Content-Range") == f"bytes 10-19/{len(DATA)}"
    assert resp.getheader("Content-Length") == "10"
    assert resp.getheader("Accept-Ranges") == "bytes"


def test_open_ended_and_suffix_and_clamped(server):
    resp, body = get(server, "/bundle/stim/video.mp4", headers={"Range": "bytes=10000-"})
    assert resp.status == 206 and body == DATA[10000:]
    resp, body = get(server, "/bundle/stim/video.mp4", headers={"Range": "bytes=-5"})
    assert resp.status == 206 and body == DATA[-5:]
    assert resp.getheader("Content-Range") == f"bytes {len(DATA) - 5}-{len(DATA) - 1}/{len(DATA)}"
    resp, body = get(server, "/bundle/stim/video.mp4", headers={"Range": "bytes=10-99999"})
    assert resp.status == 206 and body == DATA[10:]


@pytest.mark.parametrize("rng", ["bytes=10240-", "bytes=20000-30000", "bytes=-0", "bytes=5-2"])
def test_unsatisfiable(server, rng):
    resp, _ = get(server, "/bundle/stim/video.mp4", headers={"Range": rng})
    assert resp.status == 416
    assert resp.getheader("Content-Range") == f"bytes */{len(DATA)}"


def test_head(server):
    resp, body = get(server, "/bundle/stim/video.mp4", method="HEAD")
    assert resp.status == 200 and body == b""
    assert resp.getheader("Content-Length") == str(len(DATA))
    resp, body = get(server, "/bundle/stim/video.mp4", method="HEAD",
                     headers={"Range": "bytes=0-9"})
    assert resp.status == 206 and body == b"" and resp.getheader("Content-Length") == "10"


@pytest.mark.parametrize("path", [
    "/bundle/../secret.txt", "/bundle/../../etc/passwd", "/bundle/%2e%2e/secret.txt",
    "/bundle/%2e%2e/%2e%2e/etc/passwd", "/../etc/passwd", "/%2e%2e/etc/passwd",
    "/bundle/stim/..%2f..%2fsecret.txt", "/bundle/..\\secret.txt", "/bundle/%00",
])
def test_traversal(server, path):
    resp, body = get(server, path)
    assert resp.status in (400, 403, 404)
    assert b"secret" not in body


def test_symlink_inside_bundle_allowed(server):
    resp, body = get(server, "/bundle/link.txt")
    assert resp.status == 200 and body == b"secret"


def test_routing(server):
    resp, body = get(server, "/")
    assert resp.status == 200 and body == b"<html>player</html>"
    resp, body = get(server, "/bundle/")
    assert body == b"bundle index"
    assert get(server, "/index.json")[0].status == 404
    assert get(server, "/bundle/js/main.js")[0].status == 404
    assert get(server, "/js/main.js")[0].status == 200
    assert get(server, "/bundle/nope.bin")[0].status == 404


def test_mime_and_cache(server):
    resp, _ = get(server, "/js/main.js")
    assert resp.getheader("Content-Type").startswith("text/javascript")
    resp, _ = get(server, "/bundle/brain.bin")
    assert resp.getheader("Content-Type") == "application/octet-stream"
    assert resp.getheader("Cache-Control") is None
    resp, _ = get(server, "/bundle/index.json")
    assert resp.getheader("Content-Type").startswith("application/json")
    assert resp.getheader("Cache-Control") == "no-cache"
    assert resp.getheader("Accept-Ranges") == "bytes"


def test_parse_range():
    assert parse_range("bytes=0-0", 10) == (0, 0)
    assert parse_range("bytes=-100", 10) == (0, 9)
    assert parse_range("items=1-2", 10) is None
    assert parse_range(None, 10) is None


def test_busy_port_falls_back(tmp_path):
    busy = make_server(tmp_path, tmp_path, port=0)
    try:
        taken = busy.server_port
        with pytest.raises(OSError):
            make_server(tmp_path, tmp_path, port=taken)
        other = make_server(tmp_path, tmp_path, port=taken, fallback=3)
        assert other.server_port != taken
        other.server_close()
    finally:
        busy.server_close()
