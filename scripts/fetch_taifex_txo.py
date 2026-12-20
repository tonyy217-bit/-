#!/usr/bin/env python3
"""
Fetch daily EOD TAIFEX Options (TXO + Stock Options) and Futures (TX + Stock Futures)
from TAIFEX OpenAPI, match futures settlement prices, compute exact calendar DTE for
Taiwan weekly Wednesday (W) / Friday (F) and monthly expiries, and output `data/taifex-opt-eod.json`.

Uses Python 3 standard library only (zero external dependencies).
"""

import calendar
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.request

OPT_URL = os.environ.get("TAIFEX_OPT_URL", "https://openapi.taifex.com.tw/v1/DailyMarketReportOpt")
FUT_URL = os.environ.get("TAIFEX_FUT_URL", "https://openapi.taifex.com.tw/v1/DailyMarketReportFut")
USER_AGENT = "TAIFEX-IV-Observer-GitHubActions/1.0"

OUT_DIR = os.environ.get("TAIFEX_OUT_DIR", "data")
EOD_PATH = os.path.join(OUT_DIR, "taifex-opt-eod.json")

# Known contract labels & multipliers (all other stock options default to 2000 shares/contract)
CONTRACT_META = {
    "TXO": {"name": "TXO 臺指選擇權", "multiplier": 50, "unit": "點", "isStock": False, "fut": "TX"},
    "TGO": {"name": "TGO 黃金選擇權", "multiplier": 100, "unit": "元", "isStock": False, "fut": "TGF"},
    "TEO": {"name": "TEO 電子選擇權", "multiplier": 1000, "unit": "點", "isStock": False, "fut": "TE"},
    "TFO": {"name": "TFO 金融選擇權", "multiplier": 250, "unit": "點", "isStock": False, "fut": "TF"},
    "CCO": {"name": "CCO 聯電 (2303)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CCF"},
    "DHO": {"name": "DHO 鴻海 (2317)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DHF"},
    "CDO": {"name": "CDO 台積電 (2330)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CDF"},
    "CDA": {"name": "CDA 台積電調整契約 (2330)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CDF"},
    "NYO": {"name": "NYO 元大台灣50ETF (0050)", "multiplier": 10000, "unit": "元", "isStock": True, "fut": "NYF"},
    "CKO": {"name": "CKO 國泰金 (2882)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CKF"},
    "CZO": {"name": "CZO 長榮 (2603)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CZF"},
    "CHO": {"name": "CHO 友達 (2409)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CHF"},
    "OKO": {"name": "OKO 富邦深100ETF (00639)", "multiplier": 1000, "unit": "元", "isStock": True, "fut": "OKF"},
    "DXO": {"name": "DXO 緯創 (3231)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DXF"},
    "CEO": {"name": "CEO 富邦金 (2881)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CEF"},
    "DQO": {"name": "DQO 群創 (3481)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DQF"},
    "DVO": {"name": "DVO 聯發科 (2454)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DVF"},
    "OAO": {"name": "OAO 富邦上証ETF (006205)", "multiplier": 1000, "unit": "元", "isStock": True, "fut": "OAF"},
    "CSO": {"name": "CSO 華新 (1605)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CSF"},
    "CAO": {"name": "CAO 南亞 (1303)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CAF"},
    "CFO": {"name": "CFO 台塑 (1301)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CFF"},
    "OBO": {"name": "OBO 元大上證50ETF (006206)", "multiplier": 1000, "unit": "元", "isStock": True, "fut": "OBF"},
    "DFO": {"name": "DFO 台泥 (1101)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DFF"},
    "OJO": {"name": "OJO 國泰中國A50ETF (00636)", "multiplier": 1000, "unit": "元", "isStock": True, "fut": "OJF"},
    "CBO": {"name": "CBO 中鋼 (2002)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CBF"},
    "HSO": {"name": "HSO 長榮航 (2618)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "HSF"},
    "CGO": {"name": "CGO 仁寶 (2324)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CGF"},
    "CMO": {"name": "CMO 台新金 (2887)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CMF"},
    "CNO": {"name": "CNO 中信金 (2891)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "CNF"},
    "DGO": {"name": "DGO 台化 (1326)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DGF"},
    "DJO": {"name": "DJO 華碩 (2357)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DJF"},
    "DKO": {"name": "DKO 廣達 (2382)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DKF"},
    "DSO": {"name": "DSO 宏碁 (2353)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "DSF"},
    "IJO": {"name": "IJO 大立光 (3008)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "IJF"},
    "IRO": {"name": "IRO 欣興 (3037)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "IRF"},
    "OOO": {"name": "OOO 群益深証中小ETF (00643)", "multiplier": 1000, "unit": "元", "isStock": True, "fut": "OOF"},
    "OZO": {"name": "OZO 日月光投控 (3711)", "multiplier": 2000, "unit": "元", "isStock": True, "fut": "OZF"},
}


def fetch_json(url: str) -> list:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_num(val) -> float:
    if val is None:
        return 0.0
    s = str(val).strip()
    if s in ("", "-", "NULL", "null"):
        return 0.0
    try:
        v = float(s.replace(",", ""))
    except ValueError:
        return 0.0
    return v if math.isfinite(v) else 0.0  # NaN / Inf from source -> 0, never emit NaN


def parse_taifex_date(raw) -> dt.date | None:
    """Parse YYYYMMDD / YYYY/MM/DD / ROC YYYMMDD. Return None if invalid
    (never silently substitute today: that would corrupt every DTE)."""
    s = str(raw or "").strip().replace("/", "").replace("-", "")
    try:
        if len(s) == 8 and s.isdigit():
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        if len(s) == 7 and s.isdigit():
            return dt.date(int(s[:3]) + 1911, int(s[3:5]), int(s[5:7]))
    except ValueError:
        return None
    return None


def nth_weekday(year: int, month: int, n: int, weekday: int) -> dt.date | None:
    if not (1 <= month <= 12 and 1 <= n <= 5):
        return None
    cal = calendar.monthcalendar(year, month)
    days = [week[weekday] for week in cal if week[weekday] != 0]
    if n > len(days):
        return None  # e.g. W5/F5 in a 4-week month: do not clamp to week 4
    return dt.date(year, month, days[n - 1])

# TAIFEX weekday closures (2026-2027 published schedule; typhoon/force-majeure
# closures are announced ad hoc and cannot be known in advance).
# If the nominal expiry (Wed/Fri) is a closure, TAIFEX moves the last trading
# day to the NEXT business day (e.g. 202612F4: Fri 2026-12-25 closed ->
# Mon 2026-12-28; 202701F1: Fri 2027-01-01 closed -> Mon 2027-01-04).
TAIFEX_HOLIDAYS = {
    dt.date(2026,1,1), dt.date(2026,2,12), dt.date(2026,2,13),
    dt.date(2026,2,16), dt.date(2026,2,17), dt.date(2026,2,18),
    dt.date(2026,2,19), dt.date(2026,2,20), dt.date(2026,2,27),
    dt.date(2026,4,3), dt.date(2026,4,6), dt.date(2026,5,1),
    dt.date(2026,6,19), dt.date(2026,9,25), dt.date(2026,9,28),
    dt.date(2026,10,9), dt.date(2026,10,26), dt.date(2026,12,25),
    dt.date(2027,1,1), dt.date(2027,2,2), dt.date(2027,2,3),
    dt.date(2027,2,4), dt.date(2027,2,5), dt.date(2027,2,8),
    dt.date(2027,2,9), dt.date(2027,2,10), dt.date(2027,3,1),
    dt.date(2027,4,5), dt.date(2027,4,6), dt.date(2027,4,30),
    dt.date(2027,6,9), dt.date(2027,9,15), dt.date(2027,9,28),
    dt.date(2027,10,11), dt.date(2027,10,25), dt.date(2027,12,24),
    dt.date(2027,12,31),
}


def next_business_day(d: dt.date) -> dt.date:
    """TAIFEX rule: expiry on a holiday/weekend moves to the next business day."""
    while d.weekday() >= 5 or d in TAIFEX_HOLIDAYS:
        d += dt.timedelta(days=1)
    return d


def estimate_expiry_date(code: str) -> dt.date | None:
    m = re.match(r"^(\d{4})(\d{2})(?:([WF])(\d))?$", code.strip())
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    # Monthly = 3rd Wednesday; W1..W5 = that week's Wednesday (TXO + stock
    # weekly); F1..F5 = that week's Friday (TXO Friday weekly, since 2025).
    # Holiday nominal expiry -> next business day (see TAIFEX_HOLIDAYS).
    kind, week = m.group(3), m.group(4)
    if kind == "F":
        nominal = nth_weekday(year, month, int(week), calendar.FRIDAY)
    elif kind == "W":
        nominal = nth_weekday(year, month, int(week), calendar.WEDNESDAY)
    else:
        nominal = nth_weekday(year, month, 3, calendar.WEDNESDAY)
    return next_business_day(nominal) if nominal else None


def main() -> int:
    opt_rows = fetch_json(OPT_URL)
    fut_rows = fetch_json(FUT_URL)
    if not isinstance(opt_rows, list) or not opt_rows:
        print("ERROR: options feed empty/invalid; keeping existing data file untouched", file=sys.stderr)
        return 1
    if not isinstance(fut_rows, list):
        fut_rows = []  # futures are optional (PCP forward); missing -> futuresPrice null

    # 1. Index all Regular-session futures settlement prices by (Contract, ContractMonth)
    fut_map: dict[str, dict[str, float]] = {}
    for row in fut_rows:
        session = str(row.get("TradingSession", "Regular")).strip()
        if session not in ("Regular", "一般", ""):
            continue
        f_code = str(row.get("Contract", "")).strip()
        cm = str(row.get("ContractMonth(Week)", "")).strip()
        if not f_code or not cm or "/" in cm:
            continue
        settle = parse_num(row.get("SettlementPrice")) or parse_num(row.get("Close"))
        if settle > 0:
            fut_map.setdefault(f_code, {})[cm] = settle

    # 2. Group all TAIFEX options (TXO + Stock Options) by Contract -> Expiry -> Strike
    grouped: dict[str, dict[str, dict[float, dict]]] = {}
    contract_oi_total: dict[str, int] = {}
    trade_date_str = ""

    for row in opt_rows:
        session = str(row.get("TradingSession", "Regular")).strip()
        if session not in ("Regular", "一般", ""):
            continue
        c_code = str(row.get("Contract", "")).strip()
        exp_code = str(row.get("ContractMonth(Week)", "")).strip()
        if not c_code or not exp_code:
            continue
        if not trade_date_str and row.get("Date"):
            trade_date_str = str(row["Date"]).strip()

        strike = parse_num(row.get("StrikePrice"))
        if strike <= 0:
            continue

        side_raw = str(row.get("CallPut", "")).strip().lower()
        if side_raw in ("call", "c", "買權"):
            side = "call"
        elif side_raw in ("put", "p", "賣權"):
            side = "put"
        else:
            continue  # unknown side: skip, never guess put
        oi = max(0, int(parse_num(row.get("OpenInterest"))))

        grouped.setdefault(c_code, {}).setdefault(exp_code, {})
        if strike not in grouped[c_code][exp_code]:
            grouped[c_code][exp_code][strike] = {
                "strike": int(strike) if strike.is_integer() else strike,
                "call": {},
                "put": {},
            }

        bid = parse_num(row.get("BestBid"))
        ask = parse_num(row.get("BestAsk"))
        if bid > 0 and ask > 0 and bid > ask:
            bid, ask = ask, bid  # crossed EOD quote: fields transposed, swap back
        grouped[c_code][exp_code][strike][side] = {
            "settle": parse_num(row.get("SettlementPrice")),
            "close": parse_num(row.get("Close")),
            "bid": bid,
            "ask": ask,
            "oi": oi,
        }
        contract_oi_total[c_code] = contract_oi_total.get(c_code, 0) + oi

    trade_date = parse_taifex_date(trade_date_str)
    if trade_date is None:
        print(f"ERROR: cannot parse trade date {trade_date_str!r}; keeping existing file", file=sys.stderr)
        return 1

    # Keep TXO first, then all active contracts sorted by total Open Interest
    sorted_contracts = sorted(
        grouped.keys(),
        key=lambda c: (0 if c == "TXO" else 1, -contract_oi_total.get(c, 0), c),
    )

    contracts_out = {}
    for c_code in sorted_contracts:
        # Filter out completely dormant stock option contracts with zero OI
        if False:  # include all contracts incl. zero-OI stock options (user asked for more)
            continue

        meta = CONTRACT_META.get(
            c_code,
            {
                "name": f"{c_code} 個股選擇權",
                "multiplier": 2000,
                "unit": "元",
                "isStock": True,
                "fut": c_code[:-1] + "F" if len(c_code) == 3 and c_code.endswith("O") else "",
            },
        )
        f_code = meta.get("fut", "")
        f_months = fut_map.get(f_code, {})

        expiries = []
        for exp_code in sorted(grouped[c_code].keys()):
            exp_date = estimate_expiry_date(exp_code)
            if exp_date is None:
                continue  # unknown expiry: skip rather than invent a DTE
            dte = (exp_date - trade_date).days  # real calendar DTE as of trade date; 0 = expiry day
            if dte < 0 or exp_date < dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date():  # expired in Taipei (e.g. Friday expiry in weekend EOD snapshot)
                continue
            chain = [grouped[c_code][exp_code][k] for k in sorted(grouped[c_code][exp_code].keys())]
            if len(chain) < 3:
                continue
            base_month = exp_code[:6]
            expiries.append({
                "code": exp_code,
                "expiryDate": exp_date.isoformat(),
                "dte": dte,
                # Exact contract-month futures only. Missing month -> null
                # (frontend falls back to PCP forward and says so); never
                # substitute the nearest month's price for a far expiry.
                "futuresPrice": f_months.get(base_month),
                "chain": chain,
            })

        if expiries:
            expiries.sort(key=lambda x: x["dte"])
            contracts_out[c_code] = {
                "contract": c_code,
                "name": meta["name"],
                "multiplier": meta["multiplier"],
                "unit": meta["unit"],
                "isStock": meta["isStock"],
                "expiries": expiries,
            }

    tx_months = fut_map.get("TX", {})
    tx_near = min(tx_months) if tx_months else None
    payload = {
        "date": trade_date.isoformat(),
        "reference": {"TX": {"month": tx_near, "settlement": tx_months.get(tx_near) if tx_near else None}},
        "updatedAtUtc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "isDemo": False,
        "contracts": contracts_out,
    }

    if not contracts_out:
        print("ERROR: no valid contracts after filtering; keeping existing data file untouched", file=sys.stderr)
        return 1

    # Serialize first with allow_nan=False so a NaN can never reach disk.
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    if os.path.exists(EOD_PATH):
        try:
            with open(EOD_PATH, encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old, dict) and str(old.get("date", "")) > payload["date"]:
                print(f"ERROR: feed date {payload['date']} older than existing {old.get('date')}; not overwriting", file=sys.stderr)
                return 1
            if isinstance(old, dict) and old.get("date") == payload["date"] and old.get("contracts") == contracts_out:
                print(f"Unchanged {EOD_PATH} | Date: {payload['date']} | Contracts: {len(contracts_out)}")
                return 0
        except (OSError, ValueError):
            pass  # unreadable old file: proceed to replace it atomically below

    os.makedirs(OUT_DIR, exist_ok=True)
    tmp_path = EOD_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp_path, EOD_PATH)  # atomic: readers never see a half-written file

    print(f"Saved {EOD_PATH} | Date: {payload['date']} | Contracts: {len(contracts_out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
