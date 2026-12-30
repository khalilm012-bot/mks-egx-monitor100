import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yfinance as yf
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = BASE_DIR / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_CHAT_ID = "-1004447789730"

INDEX_SYMBOLS = {
    "EGX30": "^CASE30",
    "EGX70": "^EGX70",
}

_RATE_LIMITED_UNTIL = 0.0


def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return {} if default is None else default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _get_secret(key: str) -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    try:
        import streamlit as st
        return str(st.secrets.get(key, "")).strip()
    except Exception:
        return ""


def send_telegram_message(message: str, chat_id: str = "") -> bool:
    token = _get_secret("TELEGRAM_BOT_TOKEN")
    target_chat = (chat_id or _get_secret("TELEGRAM_CHAT_ID") or DEFAULT_CHAT_ID).strip()
    if not token or not target_chat:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": target_chat,
        "text": message,
        "parse_mode": "Markdown",
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return '"ok":true' in body.lower()
    except urllib.error.HTTPError:
        payload_plain = urllib.parse.urlencode({"chat_id": target_chat, "text": message}).encode("utf-8")
        req_plain = urllib.request.Request(url, data=payload_plain, method="POST")
        try:
            with urllib.request.urlopen(req_plain, timeout=20) as resp:
                body = resp.read().decode("utf-8", errors="ignore")
                return '"ok":true' in body.lower()
        except Exception as e:
            print("Telegram send error:", e)
            return False
    except Exception as e:
        print("Telegram send error:", e)
        return False


def send_telegram_report(report_or_force=False) -> bool:
    if isinstance(report_or_force, dict):
        msg = build_telegram_report(report_or_force)
        return send_telegram_message(msg)
    return False


def build_telegram_report(report: dict) -> str:
    if not isinstance(report, dict):
        return "MK System EGX Monitor — لا يوجد تقرير."
    rows = report.get("rows", [])
    liq = "تحذير سيولة" if report.get("liquidity_warning") else "سيولة طبيعية"
    lines = [
        "*MK System Trading — EGX Monitor*",
        f"الحالة: {liq} | عدد الأسهم: {len(rows)}",
    ]
    for r in rows[:10]:
        lines.append(
            f"• {r.get('name', '')} ({r.get('symbol', '')}): {r.get('price', 0)} | هبوط سنتين: -{r.get('drop_pct', 0)}%"
        )
    return "\n".join(lines)


def _read_cache_file(cache_file: Path):
    if not cache_file.exists():
        return []
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        if isinstance(cached, list):
            return [float(x) for x in cached]
    except Exception:
        pass
    return []


def _fetch_history_cached(yf_symbol: str, max_age_sec: int = 86400):
    global _RATE_LIMITED_UNTIL
    safe_name = yf_symbol.replace("/", "_").replace("^", "IDX_")
    cache_file = CACHE_DIR / f"{safe_name}.json"
    cached_closes = _read_cache_file(cache_file)

    if cache_file.exists() and cached_closes:
        try:
            age = time.time() - cache_file.stat().st_mtime
            if age < max_age_sec:
                return cached_closes
        except Exception:
            pass

    if time.time() < _RATE_LIMITED_UNTIL:
        return cached_closes

    closes = []
    candidates = [yf_symbol]
    if not yf_symbol.endswith(".CA") and not yf_symbol.startswith("^"):
        candidates.append(f"{yf_symbol}.CA")

    for sym in candidates:
        try:
            hist = yf.Ticker(sym).history(period="2y", interval="1d")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                series = hist["Close"].dropna()
                if not series.empty:
                    closes = [float(x) for x in series.tolist()]
                    break
        except Exception as e:
            msg = str(e).lower()
            if "429" in msg or "rate limit" in msg or "too many requests" in msg:
                _RATE_LIMITED_UNTIL = time.time() + 1800
                break
            continue

    if closes:
        try:
            cache_file.write_text(json.dumps(closes), encoding="utf-8")
        except Exception:
            pass
        return closes

    return cached_closes


def _calc_fv_rating(price: float, fv: float) -> str:
    if price <= 0 or fv <= 0:
        return "غير متاح"
    disc_pct = ((fv - price) / fv) * 100.0
    if disc_pct >= 25.0:
        return "ممتاز"
    if disc_pct >= 15.0:
        return "جيد جداً"
    if disc_pct >= 5.0:
        return "جيد"
    if disc_pct >= -5.0:
        return "مقبول"
    if disc_pct >= -15.0:
        return "ضعيف"
    return "ضعيف جداً"


def evaluate_universe(watchlist=None, volume_data=None):
    rows = []
    sector_buckets = {}

    fundamentals_cache = load_json(DATA_DIR / "fundamentals.json", {})
    if not isinstance(fundamentals_cache, dict):
        fundamentals_cache = {}

    indices = (watchlist or {}).get("indices", {}) if isinstance(watchlist, dict) else {}
    for idx_name, items in indices.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol", "")).strip()
            yf_symbol = str(item.get("yf_symbol") or item.get("ticker") or symbol).strip()
            name = str(item.get("name") or symbol).strip()
            sector = str(item.get("sector") or "عام").strip()

            price = float(item.get("price", 0) or 0)
            drop_2y = float(item.get("drop_pct", 0) or 0)
            drop_1y = float(item.get("drop_1y_pct", drop_2y) or 0)
            drop_3m = float(item.get("drop_3m_pct", drop_2y) or 0)
            ret_1w = float(item.get("ret_1w_pct", 0) or 0)
            ret_3m = float(item.get("ret_3m_pct", 0) or 0)
            high_2y = price

            if yf_symbol:
                closes = _fetch_history_cached(yf_symbol)
                if closes:
                    price = float(closes[-1])
                    high_2y = max(closes)
                    drop_2y = max(0.0, ((high_2y - price) / high_2y) * 100.0) if high_2y > 0 else 0.0

                    closes_1y = closes[-252:]
                    high_1y = max(closes_1y)
                    drop_1y = max(0.0, ((high_1y - price) / high_1y) * 100.0) if high_1y > 0 else 0.0

                    closes_3m = closes[-63:]
                    high_3m = max(closes_3m)
                    drop_3m = max(0.0, ((high_3m - price) / high_3m) * 100.0) if high_3m > 0 else 0.0
                    if len(closes_3m) >= 2 and closes_3m[0] > 0:
                        ret_3m = ((price - closes_3m[0]) / closes_3m[0]) * 100.0

                    closes_1w = closes[-5:]
                    if len(closes_1w) >= 2 and closes_1w[0] > 0:
                        ret_1w = ((price - closes_1w[0]) / closes_1w[0]) * 100.0

            raw_fv = item.get("fair_value", 0)
            try:
                fair_value = float(raw_fv or 0)
            except (TypeError, ValueError):
                fair_value = 0.0

            if fair_value <= 0:
                f_entry = fundamentals_cache.get(symbol) or fundamentals_cache.get(yf_symbol) or {}
                if isinstance(f_entry, dict):
                    try:
                        fair_value = float(f_entry.get("fair_value", 0) or 0)
                    except (TypeError, ValueError):
                        fair_value = 0.0

            if fair_value <= 0 and price > 0 and high_2y > 0:
                fair_value = round(high_2y * 0.9, 2)

            fv_disc_pct = round(((fair_value - price) / fair_value) * 100.0, 2) if (price > 0 and fair_value > 0) else 0.0
            fv_rating = _calc_fv_rating(price, fair_value)

            row = {
                "index": idx_name,
                "symbol": symbol,
                "name": name,
                "sector": sector,
                "price": round(price, 2),
                "drop_pct": round(drop_2y, 2),
                "drop_1y_pct": round(drop_1y, 2),
                "drop_3m_pct": round(drop_3m, 2),
                "ret_1w_pct": round(ret_1w, 2),
                "ret_3m_pct": round(ret_3m, 2),
                "fair_value": fair_value if fair_value > 0 else "-",
                "fv_disc_pct": fv_disc_pct,
                "fv_rating": fv_rating,
                "overall_verdict": item.get("overall_verdict", "متوسط"),
                "decision": item.get("decision", "WATCHLIST_ONLY"),
                "comment": item.get("comment", ""),
            }
            rows.append(row)
            sector_buckets.setdefault(sector, []).append(row)

    sector_stats = []
    sector_weakness = {}
    for sec, sec_rows in sector_buckets.items():
        avg_1w = sum(r["ret_1w_pct"] for r in sec_rows) / len(sec_rows)
        avg_3m = sum(r["ret_3m_pct"] for r in sec_rows) / len(sec_rows)
        avg_drop_2y = sum(r["drop_pct"] for r in sec_rows) / len(sec_rows)
        is_weak = avg_1w < 0 and avg_3m < 0
        sector_weakness[sec] = is_weak
        sector_stats.append({
            "sector": sec,
            "stocks_count": len(sec_rows),
            "week_1_change_pct": round(avg_1w, 2),
            "months_3_change_pct": round(avg_3m, 2),
            "avg_drop_2y_pct": round(avg_drop_2y, 2),
            "sector_weak": is_weak,
        })

    sessions = (volume_data or {}).get("sessions", []) if isinstance(volume_data, dict) else []
    last_3 = [float(s.get("stocks_turnover_egp", 0) or 0) for s in sessions[-3:]]
    liquidity_warning = len(last_3) >= 3 and all(v < 10e9 for v in last_3)

    return {
        "rows": rows,
        "sector_stats": sector_stats,
        "sector_weakness": sector_weakness,
        "last_3_sessions_egp": last_3,
        "liquidity_warning": liquidity_warning,
    }
