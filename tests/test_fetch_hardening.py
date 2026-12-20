"""B4 PR1: fetch hardening for many pages, and verify-mode outages.

A wall-clock deadline per fetch (slow drip and stalled headers), a 2 MB
raw cap with the extracted text capped and marked, the live-runner
guard on allow_private, and verify legs marked invalid on a verifier
outage. Loopback servers only; no real network, no spend."""
from __future__ import annotations

import http.server
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.run_research import verify_leg_status  # noqa: E402
from mini_aurion import fetcher  # noqa: E402
from mini_aurion.fetcher import (FetchBackend, FetchError,  # noqa: E402
                                 cap_text, fetch_page, fetch_url,
                                 require_public_only)

LONG_TEXT = "word " * 4000  # 20,000 chars


class _Slow(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/drip":
            # Each byte arrives well inside the socket timeout; only a
            # whole-fetch deadline can stop this.
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "500")
            self.end_headers()
            for _ in range(500):
                try:
                    self.wfile.write(b"x")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(0.1)
        elif self.path == "/stall":
            time.sleep(3)
            self._plain(b"late")
        elif self.path == "/long":
            self._plain(LONG_TEXT.encode())
        elif self.path == "/mid":
            # Bigger than the old 256 KB cap, well under 2 MB.
            self._plain(b"y" * 400_000)
        elif self.path == "/hop":
            self.send_response(302)
            self.send_header("Location", "/stall")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._plain(b"ok page")

    def _plain(self, data: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass


class _ServerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-fhard-")
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                                      _Slow)
        self.server.daemon_threads = True
        thread = threading.Thread(target=self.server.serve_forever,
                                  daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"


class DeadlineTests(_ServerCase):
    def _assert_deadline(self, path, deadline):
        started = time.monotonic()
        with self.assertRaises(FetchError) as ctx:
            fetch_page(self.base + path, allow_private=True,
                       timeout_seconds=10, deadline_seconds=deadline)
        elapsed = time.monotonic() - started
        self.assertEqual(ctx.exception.code, "FETCH_DEADLINE")
        self.assertLess(elapsed, deadline + 1.5)

    def test_slow_drip_body_hits_the_deadline(self):
        # 500 bytes at 10/s is 50 s; the socket timeout (10 s) never
        # fires because every byte is on time.
        self._assert_deadline("/drip", 1.0)

    def test_stalled_headers_hit_the_deadline(self):
        self._assert_deadline("/stall", 1.0)

    def test_deadline_spans_redirect_hops(self):
        self._assert_deadline("/hop", 1.0)

    def test_fast_page_is_unaffected(self):
        out = fetch_page(self.base + "/ok", allow_private=True,
                         deadline_seconds=5.0)
        self.assertEqual(out["text"], "ok page")
        self.assertFalse(out["truncated"])


class CapTests(_ServerCase):
    def test_default_raw_cap_admits_pages_past_the_old_cap(self):
        self.assertGreaterEqual(fetcher.DEFAULT_MAX_BYTES, 2_000_000)
        out = fetch_page(self.base + "/mid", allow_private=True,
                         max_text_chars=1_000_000)
        self.assertEqual(len(out["text"]), 400_000)

    def test_extracted_text_is_capped_and_marked_in_the_snapshot(self):
        out = fetch_url(self.base + "/long", snapshot_dir=self.dir,
                        allow_private=True, max_text_chars=1000)
        self.assertTrue(out["truncated"])
        self.assertTrue(out["text"].startswith("word word"))
        self.assertIn("[text truncated: showing 1000 of", out["text"])
        stored = json.loads((Path(self.dir) / "snapshots" /
                             f"{out['snapshot']}.json").read_text())
        self.assertEqual(stored["text"], out["text"])

    def test_cap_text_leaves_short_text_alone(self):
        self.assertEqual(cap_text("short", 10), ("short", False))
        text, cut = cap_text("x" * 20, 10)
        self.assertTrue(cut)
        self.assertTrue(text.startswith("x" * 10 + "\n[text truncated"))

    def test_backend_receipt_detail_names_truncation(self):
        backend = FetchBackend(self.dir, allow_private=True,
                               max_text_chars=1000)
        backend.call("fetch_url", {"url": self.base + "/long"})
        self.assertTrue(backend.last_receipt_detail["truncated"])


class PublicOnlyTests(unittest.TestCase):
    def test_default_backend_passes(self):
        require_public_only(FetchBackend("/tmp/nowhere"))

    def test_private_backend_is_refused(self):
        with self.assertRaises(FetchError) as ctx:
            require_public_only(
                FetchBackend("/tmp/nowhere", allow_private=True))
        self.assertEqual(ctx.exception.code, "FETCH_PRIVATE_ENABLED")

    def test_unknown_backend_is_refused(self):
        with self.assertRaises(FetchError):
            require_public_only(object())


class VerifyLegTests(unittest.TestCase):
    def test_outage_marks_the_leg_invalid(self):
        status, reasons = verify_leg_status(
            [{"support": "supported"}, {"support": "error"},
             {"support": "unsupported"}])
        self.assertEqual(status, "invalid")
        self.assertIn("1 support checks errored", reasons[0])

    def test_flags_without_outage_stay_a_result(self):
        status, reasons = verify_leg_status(
            [{"support": "supported"}, {"support": "unsupported"},
             {"support": None}])
        self.assertEqual(status, "complete")
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
