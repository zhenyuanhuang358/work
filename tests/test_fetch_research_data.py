#!/usr/bin/env python3
"""A failed annual statement must be recorded. except Exception: pass hides it."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import fetch_research_data as fr  # noqa: E402


class Frame:
    def __init__(self, series):
        self.columns = list(series)
        self._series = series
        self.empty = not series

    def __getitem__(self, column):
        return self._series[column]


class Boom:
    @property
    def financials(self):
        raise RuntimeError("boom")

    @property
    def balance_sheet(self):
        raise RuntimeError("boom")


class Empty:
    financials = Frame({})
    balance_sheet = Frame({})


class Good:
    financials = Frame({"2024-09-28": {"Total Revenue": 100}})
    balance_sheet = Frame({"2024-09-28": {"Cash": 40}})


def sections(errors):
    return {item["section"]: item["error"] for item in errors}


class AnnualStatements(unittest.TestCase):
    def test_exception_is_recorded_not_swallowed(self):
        income, balance, errors = fr.read_annual_statements(Boom())
        self.assertEqual(income, {})
        self.assertEqual(balance, {})
        found = sections(errors)
        self.assertIn("boom", found.get("annual_income", ""),
                      "record the failure on statement_errors; do not pass")
        self.assertIn("boom", found.get("annual_balance", ""),
                      "record the failure on statement_errors; do not pass")

    def test_empty_provider_frame_is_recorded(self):
        income, balance, errors = fr.read_annual_statements(Empty())
        self.assertEqual(income, {})
        self.assertEqual(balance, {})
        found = sections(errors)
        self.assertIn("no annual income statement", found.get("annual_income", ""))
        self.assertIn("no annual balance sheet", found.get("annual_balance", ""))

    def test_present_statements_have_no_error(self):
        income, balance, errors = fr.read_annual_statements(Good())
        self.assertEqual(errors, [])
        self.assertEqual(income["2024-09-28"]["Total Revenue"], 100)
        self.assertEqual(balance["2024-09-28"]["Cash"], 40)

    def test_quote_survives_a_statement_failure(self):
        class Ticker:
            info = {"longName": "Example", "currency": "USD", "currentPrice": 10}

            @property
            def financials(self):
                raise RuntimeError("income down")

            @property
            def balance_sheet(self):
                return Frame({})

        fr.yf = type("Yf", (), {"Ticker": staticmethod(lambda ticker: Ticker())})()
        fr.HAS_YFINANCE = True
        data = fr.fetch_via_yfinance("EX")
        self.assertNotIn("error", data)
        self.assertEqual(data["market_data"]["price"], 10)
        self.assertEqual(data["annual_income"], {})
        self.assertIn("income down", sections(data["statement_errors"])["annual_income"])
        self.assertIn("no annual balance sheet", sections(data["statement_errors"])["annual_balance"])

    def test_manifest_names_the_statement_failure(self):
        payload = {
            "ticker": "EX",
            "market_data": {"price": 10},
            "statement_errors": [{"section": "annual_income", "error": "income down"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            cwd = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch.object(fr, "fetch", return_value=payload), \
                        mock.patch.object(fr.time, "sleep"), \
                        mock.patch.object(sys, "argv", ["fetch_research_data.py", "EX"]):
                    fr.main()
                with open("research_cache/ex.json", encoding="utf-8") as handle:
                    saved = json.load(handle)
                with open("research_cache/_manifest.json", encoding="utf-8") as handle:
                    manifest = json.load(handle)
            finally:
                os.chdir(cwd)
        self.assertEqual(saved["statement_errors"][0]["error"], "income down")
        entry = manifest["entries"][0]
        self.assertTrue(entry["ok"])
        self.assertEqual(entry["statement_errors"][0]["section"], "annual_income")


if __name__ == "__main__":
    unittest.main()
