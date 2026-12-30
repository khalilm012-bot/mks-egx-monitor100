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
    "EGX70": "^EGX70.CA",
    "EGX100": "^EGX100.CA",
}


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_cached_indices(ttl_seconds: int = 900) -> dict:
    cache_file = CACHE_DIR / "indices_cache.json"
    now = time.time()

    if cache_file.exists():
        cached = load_json(cache_file, {})
        if now - cached.get("timestamp", 0) < ttl_seconds and cached.get("data"):
            return cached["data"]

    results = {}
    for name, symbol in INDEX_SYMBOLS.items():
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")
            if hist is not None and not hist.empty:
                closes = hist["Close"].dropna()
                if len(closes) >= 2:
                    last_val = float(closes.iloc[-1])
                    prev_val = float(closes.iloc[-2])
                    chg_pct = ((last_val - prev_val) / prev_val) * 100 if prev_val else 0.0
                    results[name] = {
                        "price": round(last_val, 2),
                        "change_pct": round(chg_pct, 2),
                    }
                elif len(closes) == 1:
                    results[name] = {
                        "price": round(float(closes.iloc[-1]), 2),
                        "change_pct": 0.0,
                    }
        except Exception:
            continue

    if results:
        save_json(cache_file, {"timestamp": now, "data": results})
        return results

    cached = load_json(cache_file, {})
    return cached.get("data", {})


def get_telegram_credentials() -> tuple[str, str]:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", DEFAULT_CHAT_ID).strip()

    if not token:
        try:
            import streamlit as st

            token = str(st.secrets.get("TELEGRAM_BOT_TOKEN", "")).strip()
            chat_id = str(st.secrets.get("TELEGRAM_CHAT_ID", chat_id)).strip()
        except Exception:
            pass

    return token, chat_id


def build_daily_report() -> str:
    watchlist = load_json(DATA_DIR / "watchlist.json", {"stocks": []})
    volume_history = load_json(DATA_DIR / "volume_history.json", {})
    indices = get_cached_indices()

    lines = ["📊 *تقرير البورصة المصرية اليومي (EGX)*", ""]

    if indices:
        lines.append("*المؤشرات:*")
        for k, v in indices.items():
            sign = "+" if v.get("change_pct", 0) >= 0 else ""
            lines.append(f"• {k}: {v.get('price')} ({sign}{v.get('change_pct')}%)")
        lines.append("")

    stocks = watchlist.get("stocks", []) if isinstance(watchlist, dict) else []
    if stocks:
        ranked = []
        for item in stocks:
            if isinstance(item, dict):
                sym = item.get("symbol", item.get("name", "N/A"))
                chg = float(item.get("change_pct", 0) or 0)
                score = item.get("rating", item.get("score", "-"))
                ranked.append((sym, chg, score))
            else:
                ranked.append((str(item), 0.0, "-"))

        gainers = sorted(ranked, key=lambda x: x[1], reverse=True)[:5]
        losers = sorted(ranked, key=lambda x: x[1])[:5]

        lines.append("*أفضل الصاعدين:*")
        for sym, chg, score in gainers:
            lines.append(f"• {sym}: {chg:+.2f}% | تقييم: {score}")

        lines.append("")
        lines.append("*الأكثر تراجعاً:*")
        for sym, chg, score in losers:
            lines.append(f"• {sym}: {chg:+.2f}% | تقييم: {score}")
        lines.append("")

    if isinstance(volume_history, dict) and volume_history:
        lines.append(f"*سجل السيولة:* {len(volume_history)} سجل متاح")

    if len(lines) == 2:
        lines.append("لا توجد بيانات متاحة حالياً في المؤشرات أو ملفات المتابعة.")

    return "\n".join(lines).strip()


def send_telegram_report(force: bool = False) -> bool:
    token, chat_id = get_telegram_credentials()
    if not token or not chat_id:
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
        return False

    message = build_daily_report()
    if not message and not force:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "Markdown",
        }
    ).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return '"ok":true' in body.lower()
    except urllib.error.HTTPError:
        payload_plain = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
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
def build_telegram_report(*args, **kwargs):
    return ""
def evaluate_universe(*args, **kwargs):
    return None
