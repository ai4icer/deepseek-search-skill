#!/usr/bin/env python3
"""Offline tests for ds_search.py — no network, no API key, no spend.

Run: python3 -m unittest discover -s tests -v
"""
import io
import json
import os
import sys
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ds_search  # noqa: E402


class TestBuildRequestBody(unittest.TestCase):
    def test_never_sends_ori_question(self):
        body = ds_search.build_request_body("  ADPLL 综述 ", 10)
        self.assertEqual(body, {"query": "ADPLL 综述", "count": 10,
                                "need_content": False})
        self.assertNotIn("ori_question", body)

    def test_empty_query_rejected(self):
        for bad in ("", "   ", None, 42):
            with self.assertRaises(ValueError):
                ds_search.build_request_body(bad, 10)

    def test_count_range_enforced_not_clamped(self):
        for bad in (0, 51, -1, True, "10"):
            with self.assertRaises(ValueError):
                ds_search.build_request_body("q", bad)
        self.assertEqual(ds_search.build_request_body("q", 1)["count"], 1)
        self.assertEqual(ds_search.build_request_body("q", 50)["count"], 50)


class TestParseResults(unittest.TestCase):
    def test_skips_malformed_items(self):
        payload = {"results": [
            {"title": "A", "url": "https://example.com/a", "snippet": "s"},
            {"title": "no url"},
            "not a dict",
            {"url": "https://example.com/b"},
        ]}
        out = ds_search.parse_results(payload)
        self.assertEqual([r["url"] for r in out],
                         ["https://example.com/a", "https://example.com/b"])
        self.assertEqual(out[1]["title"], "")

    def test_dedupes_and_filters_non_http_urls(self):
        payload = {"results": [
            {"title": " A ", "url": " https://example.com/a ", "snippet": " s "},
            {"title": "dup", "url": "https://example.com/a/"},
            {"title": "ftp", "url": "ftp://example.com/x"},
            {"title": 42, "url": "https://example.com/b", "date": 2026},
        ]}
        out = ds_search.parse_results(payload)
        self.assertEqual([r["url"] for r in out],
                         ["https://example.com/a", "https://example.com/b"])
        self.assertEqual(out[0]["title"], "A")
        self.assertEqual(out[0]["snippet"], "s")
        self.assertEqual(out[1]["title"], "")
        self.assertIsNone(out[1]["date"])

    def test_dedupes_canonical_url_variants(self):
        payload = {"results": [
            {"title": "A", "url": "https://Example.com/a?utm_source=x#top"},
            {"title": "frag dup", "url": "https://example.com/a#other"},
            {"title": "port dup", "url": "https://example.com:443/a/"},
            {"title": "page 2", "url": "https://example.com/a?page=2"},
            {"title": "page 2 dup",
             "url": "https://example.com/a?utm_medium=y&page=2"},
        ]}
        out = ds_search.parse_results(payload)
        self.assertEqual([r["title"] for r in out], ["A", "page 2"])

    def test_text_whitespace_collapsed(self):
        payload = {"results": [{
            "title": "Line one\n  line\ttwo",
            "url": "https://example.com/a",
            "snippet": "a\n\nb"}]}
        out = ds_search.parse_results(payload)
        self.assertEqual(out[0]["title"], "Line one line two")
        self.assertEqual(out[0]["snippet"], "a b")

    def test_bad_shape_raises(self):
        for bad in (None, [], {}, {"results": "nope"}):
            with self.assertRaises(ValueError):
                ds_search.parse_results(bad)


class TestSpendGate(unittest.TestCase):
    def test_check_mode_spends_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ds_search.main(["--check"]), 0)

    def test_no_key_exit_2(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ds_search.main(["query", "--yes-spend"]), 2)

    def test_no_yes_spend_exit_3_and_no_network(self):
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-only"}), \
                mock.patch.object(ds_search, "search") as fake:
            self.assertEqual(ds_search.main(["query"]), 3)
            fake.assert_not_called()

    def test_dry_run_no_key_no_network_no_spend(self):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(ds_search, "search") as fake, \
                redirect_stdout(buf):
            self.assertEqual(
                ds_search.main(["ADPLL 综述", "--count", "5", "--dry-run"]), 0)
            fake.assert_not_called()
        body = json.loads("\n".join(buf.getvalue().splitlines()[1:-1]))
        self.assertEqual(body, {"query": "ADPLL 综述", "count": 5,
                                "need_content": False})

    def test_non_finite_timeout_fails_fast(self):
        for bad in ("nan", "inf", "-5"):
            with self.assertRaises(SystemExit) as ctx:
                ds_search.main(["query", "--timeout", bad, "--dry-run"])
            self.assertEqual(ctx.exception.code, 2)

    def test_invalid_count_fails_fast(self):
        with self.assertRaises(SystemExit) as ctx:
            ds_search.main(["query", "--count", "0", "--yes-spend"])
        self.assertEqual(ctx.exception.code, 2)


    def test_credentialed_and_malformed_urls_dropped_not_fatal(self):
        out = ds_search.parse_results({"results": [
            {"url": "https://user:pass@example.com/a", "title": "leak"},
            {"url": "https://example.com:99999/b", "title": "bad port"},
            {"url": "https://example.com/c", "title": "ok",
             "date": "2026-12-20\nsecond line"},
        ]})
        self.assertEqual([r["title"] for r in out], ["ok"])
        self.assertEqual(out[0]["date"], "2026-12-20 second line")

    def test_ansi_and_control_chars_stripped(self):
        out = ds_search.parse_results({"results": [{
            "url": "https://example.com/a",
            "title": "\x1b[31mRed\x1b[0m\x07 title\x00",
            "snippet": "fake\nline \x1b]8;;https://evil.example\x07link\x1b]8;;\x07",
        }]})
        self.assertEqual(out[0]["title"], "Red title")
        self.assertNotIn("\x1b", out[0]["snippet"])
        self.assertNotIn("\x07", out[0]["snippet"])

    def test_oversized_response_refused(self):
        import io
        from unittest import mock

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        big = b"x" * (ds_search.MAX_RESPONSE_BYTES + 1)
        fake_opener = mock.Mock()
        fake_opener.open.return_value = FakeResp(big)
        with mock.patch.object(ds_search.urllib.request, "build_opener",
                               return_value=fake_opener):
            with self.assertRaises(ValueError):
                ds_search.search("query", 5, "test-key")

    def test_whitespace_url_dropped_and_bidi_stripped(self):
        out = ds_search.parse_results({"results": [
            {"url": "https://exa mple.com/a", "title": "broken"},
            {"url": "https://example.com/b", "title": "x\u202eevil\ufeff title"},
        ]})
        self.assertEqual([r["title"] for r in out], ["xevil title"])


    def test_invisible_char_url_rejected_not_rewritten(self):
        out = ds_search.parse_results({"results": [
            {"url": "https://exa\u202emple.com/a", "title": "bidi host"},
            {"url": "https://example.com/\x1b[31mb", "title": "ansi path"},
            {"url": "https://example.com/c", "title": "clean"},
        ]})
        self.assertEqual([r["url"] for r in out], ["https://example.com/c"])

    def test_search_rejects_malformed_api_key(self):
        for bad in ("", "  ", "key with space", "key\nInjected: 1", None):
            with self.assertRaises(ValueError):
                ds_search.search("q", 1, bad)


if __name__ == "__main__":
    unittest.main()
