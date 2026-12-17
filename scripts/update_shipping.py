#!/usr/bin/env python3
"""Update shipping-data.json from public quote endpoints.

Sources that are not stable/free (Baltic, SCFI/CCFI, ISM) are preserved from
the existing JSON until a licensed or stable public source is configured.
The page labels every value with its own date and frequency.
"""
import json
import re
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "shipping-data.json"
TAIPEI = timezone(timedelta(hours=8))
HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"}


def fetch(url, encoding="utf-8"):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode(encoding, errors="replace")


def fnum(value):
    try:
        return float(value)
    except Exception:
        return None


def update_ec(data):
    contracts = ["EC0", "EC2703", "EC2704", "EC2705", "EC2706", "EC2709"]
    text = fetch("https://hq.sinajs.cn/list=" + ",".join("nf_" + c for c in contracts), "gb18030")
    rows = []
    for code in contracts:
        m = re.search(rf'hq_str_nf_{code}="([^"]*)"', text)
        if not m or not m.group(1):
            continue
        p = m.group(1).split(",")
        # Sina futures fields used here: open, high, low, last, bid, ask,
        # latest/close, settlement, previous settlement, ... date at index 17.
        price = fnum(p[8]) or fnum(p[6])
        prev = fnum(p[10])
        if price is None:
            continue
        change = price - prev if prev else None
        rows.append({
            "contract": "EC 主連" if code == "EC0" else code,
            "price": price,
            "change": round(change, 2) if change is not None else None,
            "change_pct": round(change / prev * 100, 2) if change is not None and prev else None,
            "date": p[17] if len(p) > 17 else "",
            "source": "新浪財經 EC 期貨行情",
        })
    if rows:
        data["ec_futures"] = rows


def update_stocks(data):
    watch = [("2603", "長榮"), ("2609", "陽明"), ("2615", "萬海"),
             ("2637", "慧洋"), ("2606", "裕民"), ("2617", "台航"),
             ("2612", "中航"), ("2605", "新興")]
    rows = []
    for code, name in watch:
        try:
            raw = fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.TW?range=5d&interval=1d")
            meta = json.loads(raw)["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
            change = meta.get("fulldayChange")
            change_pct = meta.get("fulldayChangePercent") or meta.get("regularMarketChangePercent")
            rows.append({
                "code": code, "name": name, "price": price,
                "change": round(change, 2) if change is not None else None,
                "change_pct": round(change_pct, 2) if change_pct is not None else None,
                "time": datetime.fromtimestamp(meta["regularMarketTime"], TAIPEI).strftime("%Y-%m-%d %H:%M"),
                "source": "Yahoo Finance（可能延遲）",
            })
        except Exception as exc:
            print(f"stock {code} skipped: {exc}")
    if rows:
        data["stocks"] = rows


def update_revenues(data):
    raw = fetch("https://openapi.twse.com.tw/v1/opendata/t187ap05_L")
    rows = json.loads(raw)
    wanted = {"2603": "貨櫃", "2609": "貨櫃", "2615": "貨櫃", "2637": "散裝",
              "2606": "散裝", "2617": "散裝", "2612": "散裝", "2605": "散裝"}
    out = []
    for r in rows:
        code = str(r.get("公司代號", ""))
        if code not in wanted:
            continue
        ym = str(r.get("資料年月", ""))
        month = f"{int(ym[:3]) + 1911}-{ym[3:]}" if len(ym) == 5 and ym.isdigit() else ym
        out.append({
            "code": code, "name": r.get("公司名稱"), "group": wanted[code], "month": month,
            "revenue_100m": round(float(r["營業收入-當月營收"]) / 100000, 2),
            "mom_pct": round(float(r["營業收入-上月比較增減(%)"]), 2),
            "yoy_pct": round(float(r["營業收入-去年同月增減(%)"]), 2),
            "ytd_yoy_pct": round(float(r["累計營業收入-前期比較增減(%)"]), 2),
            "source": "證交所 OpenAPI",
        })
    if out:
        data["revenues"] = out


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    for fn in (update_ec, update_stocks, update_revenues):
        try:
            fn(data)
        except Exception as exc:
            print(f"{fn.__name__} skipped: {exc}")
    data["updated_at"] = datetime.now(TAIPEI).isoformat(timespec="seconds")
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("updated", data["updated_at"])


if __name__ == "__main__":
    main()
