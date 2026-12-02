#!/usr/bin/env python3
import os
import sys
import unittest
from unittest.mock import patch

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import fetch_options as fo  # noqa: E402


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class FetchOptionsSourceTest(unittest.TestCase):
    def setUp(self):
        fo._SESSION = None
        fo._CBOE_403_STREAK = 0

    def test_cboe_retries_403_once_and_sends_browser_headers(self):
        calls = []

        class FakeSession:
            def get(self, url, timeout=30, headers=None):
                calls.append((url, headers))
                if len(calls) == 1:
                    return FakeResponse(403)
                return FakeResponse(200, {
                    "timestamp": "2026-12-02 15:53:32",
                    "data": {
                        "current_price": 59.5,
                        "options": [{
                            "option": "INTC261224P00050000",
                            "bid": 0.45,
                            "ask": 0.50,
                            "delta": -0.15,
                            "open_interest": 120,
                            "volume": 15,
                            "last_trade_time": "2026-12-02T10:50:00",
                        }],
                    },
                })

        with patch.object(fo, "_get_session", return_value=FakeSession()), patch.object(fo.time, "sleep"):
            res = fo.from_cboe("INTC", lambda e: e == "2026-12-24", "P", 0.35)

        self.assertEqual(res["source"], "cboe")
        self.assertEqual(res["quote_time_utc"], "2026-12-02 15:53:32")
        self.assertEqual(len(res["rows"]), 1)
        self.assertEqual(calls[0][1]["Referer"], "https://www.cboe.com/")
        self.assertEqual(len(calls), 2)

    def test_cboe_circuit_breaker_stops_after_three_consecutive_403(self):
        calls = []

        class FakeSession:
            def get(self, url, timeout=30, headers=None):
                calls.append(url)
                return FakeResponse(403)

        with patch.object(fo, "_get_session", return_value=FakeSession()), patch.object(fo.time, "sleep"):
            for sym in ("AAA", "BBB", "CCC"):
                with self.assertRaises(RuntimeError):
                    fo.from_cboe(sym, lambda e: True, "P", 0.35)
            with self.assertRaisesRegex(RuntimeError, "连续返回 403"):
                fo.from_cboe("DDD", lambda e: True, "P", 0.35)

        # AAA(2 tries) + BBB(1) + CCC(1) = 4 HTTP calls, DDD skipped cleanly
        self.assertEqual(len(calls), 4)

    def test_nasdaq_parses_et_timestamp_and_etf_fallback(self):
        urls = []

        class FakeSession:
            def get(self, url, timeout=30, headers=None):
                urls.append(url)
                if "assetclass=etf" in url:
                    return FakeResponse(200, {
                        "data": {
                            "lastTrade": "LAST TRADE: $79.88 (AS OF DEC 2, 2026 10:53 AM ET)",
                            "table": {
                                "rows": [{
                                    "drillDownURL": "/market-activity/etf/tlt/option-chain/call-put-options/tlt---261224c00072000",
                                    "p_Bid": "0.18",
                                    "p_Ask": "0.20",
                                    "p_Openinterest": "1,250",
                                    "p_Volume": "--",
                                    "c_Bid": "--",
                                    "c_Ask": "--",
                                }]
                            },
                        }
                    })
                return FakeResponse(200, {"data": None})

        with patch.object(fo, "_get_session", return_value=FakeSession()):
            res = fo.from_nasdaq("TLT", lambda e: e == "2026-12-24", "PC", 0.35, date_range=("2026-12-22", "2027-01-16"))

        self.assertEqual(res["source"], "nasdaq")
        self.assertEqual(res["quote_time_utc"], "2026-12-02T15:53:00+00:00")
        self.assertAlmostEqual(res["spot"], 79.88)
        self.assertEqual(len(res["rows"]), 1)
        row = res["rows"][0]
        self.assertEqual((row["right"], row["strike"], row["bid"], row["ask"], row["oi"]), ("P", 72.0, 0.18, 0.20, 1250))
        self.assertTrue("assetclass=etf" in urls[0])

    def test_nasdaq_missing_timestamp_stays_none(self):
        spot, ts = fo._parse_nasdaq_last("LAST TRADE: $50.10")
        self.assertEqual(spot, 50.10)
        self.assertIsNone(ts)


if __name__ == "__main__":
    unittest.main()
