#!/usr/bin/env python3
"""期权链抓取：按 options_watch.json 抓候选的 put（或 call）买卖价，写 options_chain.json

为什么有它：期权报价曾是 COO 期权流水线唯一要用户手动截图的数据（2026-10-29 首跑发现）。
数据源（2026-10-29 在 Actions 上实测两源同一合约 bid/ask 基本一致，均约 15 分钟延迟）：
  主：CBOE 官方延迟报价 JSON —— 交易所发布，带报价时间戳与希腊字母（需浏览器指纹与请求头）
  备一：Nasdaq 期权链 JSON —— 带 ET 报价时间戳（AS OF ... ET）与双边买卖价，同价口径一致
  备二：yfinance option_chain —— 抓价脚本已在用，零新依赖；无时间戳（仅供非定价参考）
只存买卖价等原始字段，不信任任一源自带的 IV（两源算法不同，UBER 同一合约 64% vs 67%）；
IV 一律由 tools/option_quote.py 从中间价反解，口径与「平台报价反解」一致（profile 1.1x）。
"""
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from json_load import load_json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
import yfinance as yf

try:
    from curl_cffi import requests as _curl_requests
except ImportError:
    _curl_requests = None

OCC = re.compile(r"^([A-Z.]+)(\d{6})([CP])(\d{8})$")


NASDAQ_OCC = re.compile(r"(\d{6})([CP])(\d{8})$", re.I)
NASDAQ_LAST = re.compile(
    r"\$?([\d,]+(?:\.\d+)?)\s*\(AS OF\s+([A-Z]{3}\s+\d{1,2},\s+\d{4}\s+\d{1,2}:\d{2}\s*[AP]M)\s+(?:ET|EST|EDT)\)",
    re.I,
)
NASDAQ_SPOT_ONLY = re.compile(r"\$?([\d,]+(?:\.\d+)?)")
ET = ZoneInfo("America/New_York")
ETF_HINTS = {
    "SPY", "QQQ", "IWM", "TLT", "GLD", "SLV", "HYG", "USO", "XLE", "XLF",
    "GDX", "XLP", "FXI", "EWZ", "KRE", "EEM", "ARKK", "XLU", "DIA", "SMH",
}
CHROME_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
_SESSION = None
_CBOE_403_STREAK = 0


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get_session(reset=False):
    global _SESSION
    if _SESSION is not None and not reset:
        return _SESSION
    sess = _curl_requests.Session(impersonate="chrome") if _curl_requests else requests.Session()
    if not _curl_requests:
        sess.headers.update(CHROME_HEADERS)
    _SESSION = sess
    return _SESSION


def _num(val):
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s == "--":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _int(val, default=0):
    n = _num(val)
    return int(round(n)) if n is not None else default


def _parse_nasdaq_last(text):
    if not text:
        return None, None
    m = NASDAQ_LAST.search(text)
    if m:
        spot = float(m.group(1).replace(",", ""))
        ts_raw = " ".join(m.group(2).split()).title()
        try:
            dt_et = datetime.strptime(ts_raw, "%b %d, %Y %I:%M %p").replace(tzinfo=ET)
            return spot, dt_et.astimezone(timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            return spot, None
    sm = NASDAQ_SPOT_ONLY.search(text)
    return (float(sm.group(1).replace(",", "")), None) if sm else (None, None)


def from_cboe(t, pick, right, band):
    global _CBOE_403_STREAK
    if _CBOE_403_STREAK >= 3:
        raise RuntimeError("CBOE 连续返回 403，跳过以加速切换到备用源")
    # 关注清单扩到 60 只（2026-11-05）：CBOE 会对连续请求回 429，且 Cloudflare 会拦截裸 UA
    headers = {**CHROME_HEADERS, "Referer": "https://www.cboe.com/", "Origin": "https://www.cboe.com"}
    url = f"https://cdn-api.cboe.com/api/global/delayed_quotes/options/{t}.json"
    r = None
    for i in range(6):
        sess = _get_session(reset=(i > 0 and r is not None and r.status_code == 403))
        r = sess.get(url, timeout=30, headers=headers)
        if r.status_code == 429:
            time.sleep(2 ** i)
            continue
        if r.status_code == 403 and i == 0 and _CBOE_403_STREAK == 0:
            time.sleep(0.5)
            continue
        break
    if r.status_code == 403:
        _CBOE_403_STREAK += 1
    else:
        _CBOE_403_STREAK = 0
    r.raise_for_status()
    j = r.json()
    data = j["data"]
    spot = float(data["current_price"])
    rows = []
    for o in data.get("options", []):
        m = OCC.match(o.get("option", ""))
        if not m or m.group(3) not in right:
            continue
        e = f"20{m.group(2)[:2]}-{m.group(2)[2:4]}-{m.group(2)[4:]}"
        if not pick(e):
            continue
        k = int(m.group(4)) / 1000
        if abs(k / spot - 1) > band:
            continue
        rows.append({"expiry": e, "right": m.group(3), "strike": k, "bid": o.get("bid"), "ask": o.get("ask"),
                     "delta": o.get("delta"), "oi": o.get("open_interest"), "volume": o.get("volume"),
                     "last_trade": o.get("last_trade_time")})
    # CBOE 顶层 timestamp 是 UTC（2026-10-29 实测：14:39:11 对应运行时刻 14:39:35Z）；
    # 而每个合约的 last_trade_time 是美东时间——两者口径不同，别混用
    return {"source": "cboe", "quote_time_utc": j.get("timestamp"), "spot": spot, "rows": rows}


def from_nasdaq(t, pick, right, band, date_range=None):
    headers = {**CHROME_HEADERS, "Referer": "https://www.nasdaq.com/"}
    today = datetime.now(timezone.utc).date()
    lo_d, hi_d = date_range or ((today + timedelta(days=1)).isoformat(), (today + timedelta(days=60)).isoformat())
    classes = ("etf", "stocks") if t.upper() in ETF_HINTS else ("stocks", "etf")
    sess = _get_session()
    data = None
    raw_rows = []
    for ac in classes:
        url = (
            f"https://api.nasdaq.com/api/quote/{t}/option-chain"
            f"?assetclass={ac}&limit=9999&fromdate={lo_d}&todate={hi_d}"
        )
        r = sess.get(url, timeout=30, headers=headers)
        r.raise_for_status()
        payload = (r.json() or {}).get("data") or {}
        candidate_rows = ((payload.get("table") or {}).get("rows")) or []
        if candidate_rows:
            data = payload
            raw_rows = candidate_rows
            break
    if not raw_rows or not data:
        return {"source": "nasdaq", "quote_time_utc": None, "spot": None, "rows": []}

    spot, quote_time_utc = _parse_nasdaq_last(data.get("lastTrade"))
    if spot is None:
        raise ValueError(f"Nasdaq 缺少现价：{data.get('lastTrade')!r}")

    rows = []
    for nr in raw_rows:
        dd = nr.get("drillDownURL") or ""
        m = NASDAQ_OCC.search(dd)
        if not m:
            continue
        ymd, _, k_str = m.groups()
        e = f"20{ymd[:2]}-{ymd[2:4]}-{ymd[4:]}"
        if not pick(e):
            continue
        k = int(k_str) / 1000
        if abs(k / spot - 1) > band:
            continue
        for rt, prefix in (("P", "p_"), ("C", "c_")):
            if rt not in right:
                continue
            bid = _num(nr.get(prefix + "Bid"))
            ask = _num(nr.get(prefix + "Ask"))
            if bid is None and ask is None:
                continue
            rows.append({
                "expiry": e,
                "right": rt,
                "strike": k,
                "bid": bid if bid is not None else 0.0,
                "ask": ask if ask is not None else 0.0,
                "delta": None,
                "oi": _int(nr.get(prefix + "Openinterest"), 0),
                "volume": _num(nr.get(prefix + "Volume")),
                "last_trade": None,
            })
    return {"source": "nasdaq", "quote_time_utc": quote_time_utc, "spot": spot, "rows": rows}


def from_yf(t, pick, right, band):
    tk = yf.Ticker(t)
    spot = float(tk.fast_info["last_price"])
    rows = []
    for e in tk.options:
        if not pick(e):
            continue
        ch = tk.option_chain(e)
        for rt, df in (("P", ch.puts), ("C", ch.calls)):
            if rt not in right:
                continue
            for _, r in df.iterrows():
                k = float(r["strike"])
                if abs(k / spot - 1) <= band:
                    rows.append({"expiry": e, "right": rt, "strike": k, "bid": float(r["bid"]), "ask": float(r["ask"]),
                                 "delta": None, "oi": int(r["openInterest"] or 0), "volume": None,
                                 "last_trade": str(r["lastTradeDate"])})
    return {"source": "yfinance", "quote_time_utc": None, "spot": spot, "rows": rows}


def _put(S, K, s, T):
    from statistics import NormalDist
    N = NormalDist()
    d1 = (math.log(S / K) + 0.5 * s * s * T) / (s * math.sqrt(T))
    return K * N.cdf(-(d1 - s * math.sqrt(T))) - S * N.cdf(-d1)


def atm_iv(res):
    """最近到期日、最接近平值的 put 中间价反解 IV——给 option_quote 的 IV 历史分位用（2026-11-05）。"""
    rows = [r for r in res["rows"] if r.get("right", "P") == "P" and r["bid"] and r["ask"]]
    if not rows:
        return None, None
    exp = min(r["expiry"] for r in rows)
    r = min((r for r in rows if r["expiry"] == exp), key=lambda r: abs(r["strike"] - res["spot"]))
    T = max((datetime.fromisoformat(exp).replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).days, 1) / 365
    mid, lo, hi = (r["bid"] + r["ask"]) / 2, 0.01, 5.0
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if _put(res["spot"], r["strike"], m, T) < mid else (lo, m)
    return exp, round((lo + hi) / 2, 4)


def main():
    w = load_json("options_watch.json")
    # right：「P」「C」或「PC」（两侧都抓，2026-11-05 起卖 call 纳入策略）
    right, band = w.get("right", "P"), w.get("band", 0.2)
    # 到期日：dte = [最短, 最长] 天（2026-11-05 用户定新仓 20–45 天，每天自动滚动，不用手改日期）；
    # 旧写法 expiries 列表仍兼容。持仓的到期日不在窗口里时写进 expiries 一起抓。
    lo, hi = w.get("dte", [None, None])
    fixed = set(w.get("expiries", []))
    today = datetime.now(timezone.utc).date()

    def pick(e):
        d = (datetime.fromisoformat(e).date() - today).days
        return e in fixed or (lo is not None and lo <= d <= hi)
    try:  # 写进触发文件内容：扫描会话据此确认这份链是自己触发的那次（11/05 重跑问题 8）
        trig = open("price_fetch_trigger.txt").read().strip()
    except OSError:
        trig = None
    dates = [datetime.fromisoformat(e).date() for e in fixed]
    if lo is not None:
        dates.append(today + timedelta(days=lo))
    if hi is not None:
        dates.append(today + timedelta(days=hi))
    nasdaq_range = (min(dates).isoformat(), max(dates).isoformat()) if dates else None

    def _from_nasdaq(t, pick_fn, rt, bd):
        return from_nasdaq(t, pick_fn, rt, bd, date_range=nasdaq_range)

    _from_nasdaq.__name__ = "from_nasdaq"

    out = {"updated_at": now(), "trigger": trig, "watch": w, "tickers": {}}
    for t in w["tickers"]:
        time.sleep(0.4)
        errs = []
        for fn in (from_cboe, _from_nasdaq, from_yf):
            try:
                res = fn(t, pick, right, band)
                if res["rows"]:
                    res["errors"] = errs
                    out["tickers"][t] = res
                    break
                errs.append(f"{fn.__name__}: 无匹配合约")
            except Exception as e:  # 单个标的失败不影响其他标的；失败原因写进产物
                errs.append(f"{fn.__name__}: {repr(e)[:200]}")
        else:
            out["tickers"][t] = {"source": None, "rows": [], "errors": errs}
    # HV30（2026-11-05 修）：option_quote 原只从仓库价格缓存的收盘历史算 HV，新并入的 49/60 只历史不足 15 天 →
    #   IV/HV ≥ 1.1 过滤对它们静默失效。这里用 yfinance 日线（一次批量请求）直接算，写进每个标的。
    try:
        px = yf.download(list(w["tickers"]), period="1y", interval="1d", auto_adjust=True, progress=False)["Close"]
        for t, r in out["tickers"].items():
            full = px[t].dropna().tolist() if t in px else []
            if len(full) >= 60:  # 一年内单日最大跌 / 涨（跳空压力的实证档，tools/gap_stress.py 用）
                rets = sorted(b / a - 1 for a, b in zip(full, full[1:]))
                r["move_1y"] = {"worst_down": round(rets[0], 4), "worst_up": round(rets[-1], 4),
                                "p01": round(rets[len(rets) // 100], 4), "p99": round(rets[-len(rets) // 100 - 1], 4),
                                "days": len(rets)}
            c = full[-31:]
            if len(c) >= 21:
                lr = [math.log(b / a) for a, b in zip(c, c[1:])]
                m = sum(lr) / len(lr)
                r["hv30"] = round(math.sqrt(sum((x - m) ** 2 for x in lr) / (len(lr) - 1) * 252), 4)
    except Exception as e:  # HV 取不到不影响期权链本身；option_quote 会标 ⚠ 无HV
        out["hv_error"] = repr(e)[:200]
    with open("options_chain.json", "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open("options_iv_history.jsonl", "a") as f:
        for t, r in out["tickers"].items():
            if r["rows"]:
                exp, iv = atm_iv(r)
                if iv:
                    f.write(json.dumps({"date": out["updated_at"][:10], "ticker": t, "expiry": exp, "atm_iv": iv}) + "\n")
    for t, r in out["tickers"].items():
        print(f"{t:6} {r['source']!s:9} {len(r['rows']):3} 行  {'; '.join(r['errors'])}")


if __name__ == "__main__":
    main()
