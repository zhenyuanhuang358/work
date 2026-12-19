#!/usr/bin/env python3
"""Cache a successful SEC JSON response. Do not cache a failed fetch.

ses_universe.fetch_frame and burry_screener.fetch_frame used to catch every
exception, write {"data": []}, and treat the next run as a cache hit. A
timeout then became a permanent empty slice. fetch_sic did the same with
{"sic": "", "desc": ""}.

A frames 404 is cached as empty: that concept/year has no SEC frame. Any
other error is raised and leaves no cache file, so the next run retries.
"""
import json
import os
import urllib.error

import jsonsafe as _jsonsafe


def load_or_fetch_frame(path, fetch):
    if os.path.exists(path):
        return _jsonsafe.load(path)
    try:
        raw = fetch()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raw = {"data": []}
        else:
            raise
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(raw, handle)
    return raw


def load_or_fetch_sic(path, fetch):
    if os.path.exists(path):
        data = _jsonsafe.load(path)
        return data.get("sic", ""), data.get("desc", "")
    raw = fetch()
    out = {"sic": str(raw.get("sic", "")), "desc": raw.get("sicDescription", "")}
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle)
    return out["sic"], out["desc"]
