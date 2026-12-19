#!/usr/bin/env python3
"""A failed SEC fetch must not be cached as empty data.

The old fetch_frame body caught every exception, wrote {"data": []}, and
returned {} on the next call without retrying. fetch_sic cached {"sic": ""}.
"""
import io
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import burry_screener as bs  # noqa: E402
import sec_cache  # noqa: E402
import ses_universe as su  # noqa: E402


def _http_error(code):
    return urllib.error.HTTPError(
        "https://data.sec.gov/example", code, "error", hdrs=None, fp=io.BytesIO()
    )


class SecCache(unittest.TestCase):
    def test_timeout_is_not_cached_and_the_next_call_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "frame.json")
            calls = {"n": 0}

            def boom():
                calls["n"] += 1
                raise TimeoutError("sec timeout")

            with self.assertRaises(TimeoutError):
                sec_cache.load_or_fetch_frame(path, boom)
            self.assertFalse(os.path.exists(path))
            with self.assertRaises(TimeoutError):
                sec_cache.load_or_fetch_frame(path, boom)
            self.assertEqual(calls["n"], 2)

    def test_404_is_cached_as_empty_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "frame.json")
            def missing():
                raise _http_error(404)

            raw = sec_cache.load_or_fetch_frame(path, missing)
            self.assertEqual(raw, {"data": []})
            self.assertTrue(os.path.exists(path))
            again = sec_cache.load_or_fetch_frame(path, lambda: {"data": [{"cik": 1}]})
            self.assertEqual(again, {"data": []})

    def test_success_is_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "frame.json")
            payload = {"data": [{"cik": 320193, "val": 1, "entityName": "Apple"}]}
            self.assertEqual(sec_cache.load_or_fetch_frame(path, lambda: payload), payload)
            self.assertEqual(
                sec_cache.load_or_fetch_frame(path, lambda: {"data": []}),
                payload,
            )

    def test_sic_timeout_is_not_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "sic.json")

            def boom():
                raise TimeoutError("sec timeout")

            with self.assertRaises(TimeoutError):
                sec_cache.load_or_fetch_sic(path, boom)
            self.assertFalse(os.path.exists(path))


class ScreenerFetch(unittest.TestCase):
    def test_ses_universe_timeout_does_not_poison_the_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            su.CACHE_DIR = directory
            calls = {"n": 0}

            def boom(url):
                calls["n"] += 1
                raise TimeoutError("sec timeout")

            with mock.patch.object(su, "_get", boom), mock.patch.object(su.time, "sleep"):
                with self.assertRaises(TimeoutError):
                    su.fetch_frame("Revenues", 2024)
                self.assertEqual(os.listdir(directory), [])
                with self.assertRaises(TimeoutError):
                    su.fetch_frame("Revenues", 2024)
            self.assertEqual(calls["n"], 2)

    def test_burry_timeout_does_not_poison_the_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            bs.CACHE_DIR = directory
            calls = {"n": 0}

            def boom(url, timeout=120):
                calls["n"] += 1
                raise TimeoutError("sec timeout")

            with mock.patch.object(bs, "_get", boom), mock.patch.object(bs.time, "sleep"):
                with self.assertRaises(TimeoutError):
                    bs.fetch_frame("Revenues", 2024)
                self.assertEqual(os.listdir(directory), [])
                with self.assertRaises(TimeoutError):
                    bs.fetch_frame("Revenues", 2024)
            self.assertEqual(calls["n"], 2)

    def test_ses_sic_timeout_does_not_poison_the_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            su.SIC_CACHE = directory
            calls = {"n": 0}

            def boom(url):
                calls["n"] += 1
                raise TimeoutError("sec timeout")

            with mock.patch.object(su, "_get", boom), mock.patch.object(su.time, "sleep"):
                with self.assertRaises(TimeoutError):
                    su.fetch_sic("0000320193")
                self.assertEqual(os.listdir(directory), [])
                with self.assertRaises(TimeoutError):
                    su.fetch_sic("0000320193")
            self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main()
