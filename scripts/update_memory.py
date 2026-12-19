#!/usr/bin/env python3
"""Update memory-data.json from public endpoints.

Stocks: Yahoo Finance chart API (may be delayed).
Taiwan revenues: TWSE OpenAPI. Institutional: TWSE T86.
News: Google News RSS. DRAM/NAND spot & contract prices have no stable
free API; seed values in the JSON are preserved with their dates until a
licensed/stable source is configured. HBM has no public spot price.
"""
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "memory-data.json"
TAIPEI = timezone(timedelta(hours=8))
HEADERS = {"User-Agent": "Mozilla/5.0"}

GLOBAL = [("MU", "美光 Micron", "DRAM/HBM/NAND", "USD"),
          ("005930.KS", "三星電子 Samsung", "DRAM/HBM/NAND", "KRW"),
          ("000660.KS", "SK 海力士 SK hynix", "DRAM/HBM/NAND", "KRW"),
          ("285A.T", "鎧俠 Kioxia", "NAND", "JPY"),
          ("SNDK", "SanDisk", "NAND", "USD"),
          ("WDC", "Western Digital", "NAND/HDD", "USD")]
TAIWAN = [("2408", "南亞科", "DRAM"), ("2344", "華邦電", "DRAM/NOR"),
          ("2337", "旺宏", "NOR/NAND"), ("8299", "群聯", "NAND 控制/模組"),
          ("3260", "威剛", "模組"), ("2451", "創見", "模組"),
          ("4967", "十銓", "模組"), ("8271", "宇瞻", "模組")]


def fetch(url, headers=None):
    req = urllib.request.Request(url, headers=headers or HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def quote(symbol):
    raw = fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/"
                f"{urllib.parse.quote(symbol)}?range=5d&interval=1d")
    result = json.loads(raw)["chart"]["result"][0]
    meta = result["meta"]
    closes = [c for c in result["indicators"]["quote"][0].get("close", []) if c is not None]
    price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    # Daily change vs previous trading day close. Do NOT use
    # chartPreviousClose: with range=5d it is the close before the
    # 5-day window, which caused cross-dashboard % mismatches.
    prev = closes[-2] if len(closes) >= 2 else meta.get("previousClose")
    change = price - prev if price is not None and prev else None
    return price, change, (change / prev * 100 if change is not None and prev else None), meta


def update_stocks(data):
    rows = []
    for symbol, name, group, currency in GLOBAL:
        try:
            price, change, pct, meta = quote(symbol)
            rows.append({"code": symbol, "name": name, "group": group, "market": "全球",
                         "currency": currency, "price": price,
                         "change": round(change, 2) if change is not None else None,
                         "change_pct": round(pct, 2) if pct is not None else None,
                         "time": datetime.fromtimestamp(meta["regularMarketTime"], TAIPEI).strftime("%Y-%m-%d %H:%M"),
                         "source": "Yahoo Finance（可能延遲）"})
        except Exception as exc:
            print(f"stock {symbol} skipped: {exc}")
    for code, name, group in TAIWAN:
        try:
            try:
                price, change, pct, meta = quote(code + ".TW")
            except Exception:
                price, change, pct, meta = quote(code + ".TWO")  # 上櫃：群聯、威剛等
            rows.append({"code": code, "name": name, "group": group, "market": "台股",
                         "currency": "TWD", "price": price,
                         "change": round(change, 2) if change is not None else None,
                         "change_pct": round(pct, 2) if pct is not None else None,
                         "time": datetime.fromtimestamp(meta["regularMarketTime"], TAIPEI).strftime("%Y-%m-%d %H:%M"),
                         "source": "Yahoo Finance（可能延遲）"})
        except Exception as exc:
            print(f"stock {code} skipped: {exc}")
    if rows:
        data["stocks"] = rows


def update_revenues(data):
    rows = json.loads(fetch("https://openapi.twse.com.tw/v1/opendata/t187ap05_L"))
    wanted = {c: g for c, _, g in TAIWAN}
    out = []
    for r in rows:
        code = str(r.get("公司代號", ""))
        if code not in wanted:
            continue
        ym = str(r.get("資料年月", ""))
        month = f"{int(ym[:3]) + 1911}-{ym[3:]}" if len(ym) == 5 and ym.isdigit() else ym
        out.append({"code": code, "name": r.get("公司名稱"), "group": wanted[code],
                    "month": month,
                    "revenue_100m": round(float(r["營業收入-當月營收"]) / 100000, 2),
                    "mom_pct": round(float(r["營業收入-上月比較增減(%)"]), 2),
                    "yoy_pct": round(float(r["營業收入-去年同月增減(%)"]), 2),
                    "ytd_yoy_pct": round(float(r["累計營業收入-前期比較增減(%)"]), 2),
                    "source": "證交所 OpenAPI"})
    order = {c: i for i, (c, _, _) in enumerate(TAIWAN)}
    out.sort(key=lambda x: order.get(x["code"], 99))
    if out:
        data["revenues"] = out


def _shares(value):
    return int(str(value).replace(",", "").strip() or 0)


def update_institutional(data):
    """三大法人買賣超：證交所 T86（官方），每日盤後公布。"""
    now = datetime.now(TAIPEI)
    existing = data.get("institutional") or {}
    if existing.get("date") == now.strftime("%Y-%m-%d"):
        return
    if existing.get("rows") and now.hour < 15:
        return
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
               "Referer": "https://www.twse.com.tw/zh/trading/foreign/T86.html"}
    for back in range(0, 11):
        day = now - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        ymd = day.strftime("%Y%m%d")
        url = ("https://www.twse.com.tw/rwd/zh/fund/T86"
               f"?date={ymd}&selectType=ALLBUT0999&response=json")
        try:
            payload = json.loads(fetch(url, headers=headers))
        except Exception as exc:
            print(f"T86 {ymd} fetch failed: {exc}")
            time.sleep(0.5)
            continue
        if payload.get("stat") != "OK" or not payload.get("data"):
            time.sleep(0.5)
            continue
        by_code = {str(r[0]).strip(): r for r in payload["data"]}
        rows = []
        for code, name, _ in TAIWAN:
            if code not in by_code:
                continue
            r = by_code[code]
            foreign = _shares(r[4]) + _shares(r[7])
            trust, dealer, total = _shares(r[10]), _shares(r[11]), _shares(r[18])
            rows.append({"code": code, "name": name,
                         "foreign_lots": round(foreign / 1000, 1),
                         "trust_lots": round(trust / 1000, 1),
                         "dealer_lots": round(dealer / 1000, 1),
                         "total_lots": round(total / 1000, 1)})
        if len(rows) < 4:
            print(f"T86 {ymd} too few watch codes, keep old data")
            return
        date = day.strftime("%Y-%m-%d")
        if existing.get("date") and existing["date"] > date:
            return
        data["institutional"] = {"date": date, "unit": "張",
                                 "source": "證交所三大法人買賣超日報（T86）",
                                 "rows": rows}
        print(f"T86 updated {date}")
        return
    print("T86 no published day found in last 10 days, keep old data")


def update_news(data):
    queries = [("DRAM OR HBM OR 記憶體 美光 三星 SK海力士 南亞科 群聯", "zh-TW", "TW"),
               ("Micron Samsung SK hynix HBM DRAM NAND price", "en-US", "US")]
    items, seen = [], set()
    for q, lang, region in queries:
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
               + f"&hl={lang}&gl={region}&ceid={region}:{lang.split('-')[0]}")
        try:
            root = ET.fromstring(fetch(url))
        except Exception as exc:
            print(f"news skipped: {exc}")
            continue
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            when = ""
            try:
                when = parsedate_to_datetime(item.findtext("pubDate")).astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
            source = item.find("source")
            items.append({"title": title, "link": link, "time": when,
                          "source": source.text if source is not None else "Google News"})
            if len(items) >= 20:
                break
    if items:
        data["news"] = items


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    for fn in (update_stocks, update_revenues, update_institutional, update_news):
        try:
            fn(data)
        except Exception as exc:
            print(f"{fn.__name__} skipped: {exc}")
    data["updated_at"] = datetime.now(TAIPEI).isoformat(timespec="seconds")
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("updated", data["updated_at"])


if __name__ == "__main__":
    main()
