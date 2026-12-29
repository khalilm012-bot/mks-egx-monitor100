import json
import os
from pathlib import Path
import requests
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = BASE_DIR / "cache"
CACHE_DIR.mkdir(exist_ok=True)


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def rating_6_level(score_label_ratio: float, mode: str) -> str:
    if mode == "ocf":
        if score_label_ratio >= 1.20:
            return "ممتاز"
        if score_label_ratio >= 1.00:
            return "جيد جداً"
        if score_label_ratio >= 0.80:
            return "جيد"
        if score_label_ratio >= 0.60:
            return "مقبول"
        if score_label_ratio >= 0.30:
            return "ضعيف"
        return "ضعيف جداً"

    if mode == "roe":
        if score_label_ratio >= 25.0:
            return "ممتاز"
        if score_label_ratio >= 20.0:
            return "جيد جداً"
        if score_label_ratio >= 15.0:
            return "جيد"
        if score_label_ratio >= 10.0:
            return "مقبول"
        if score_label_ratio >= 5.0:
            return "ضعيف"
        return "ضعيف جداً"

    if mode == "pb":
        if score_label_ratio < 1.0:
            return "ممتاز"
        if score_label_ratio <= 1.4:
            return "جيد جداً"
        if score_label_ratio <= 2.2:
            return "جيد"
        if score_label_ratio <= 3.0:
            return "مقبول"
        if score_label_ratio <= 4.5:
            return "ضعيف"
        return "ضعيف جداً"

    if mode == "pe_vs_sector":
        # score_label_ratio = pe / sector_avg_pe
        if score_label_ratio <= 0.70:
            return "ممتاز"
        if score_label_ratio <= 0.85:
            return "جيد جداً"
        if score_label_ratio <= 0.95:
            return "جيد"
        if score_label_ratio <= 1.05:
            return "مقبول"
        if score_label_ratio <= 1.25:
            return "ضعيف"
        return "ضعيف جداً"

    # fv_discount_pct: موجب يعني السعر أقل من القيمة العادلة
    if score_label_ratio >= 25.0:
        return "ممتاز"
    if score_label_ratio >= 15.0:
        return "جيد جداً"
    if score_label_ratio >= 5.0:
        return "جيد"
    if score_label_ratio >= -5.0:
        return "مقبول"
    if score_label_ratio >= -15.0:
        return "ضعيف"
    return "ضعيف جداً"


def fetch_price_and_peaks(symbol: str, manual_peak: float) -> dict:
    cache_file = CACHE_DIR / f"{symbol.replace('.', '_')}.json"
    cached = load_json(cache_file, {})

    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period="2y", interval="1d")
        if hist is not None and not hist.empty:
            close_s = hist["Close"].dropna()
            high_s = hist["High"].dropna()
            price = float(close_s.iloc[-1])

            peak_2y = max(float(high_s.max()), float(manual_peak or 0.0))
            peak_1y = float(high_s.tail(252).max()) if len(high_s) >= 1 else peak_2y
            peak_3m = float(high_s.tail(63).max()) if len(high_s) >= 1 else peak_2y

            prev_1w = float(close_s.iloc[-6]) if len(close_s) >= 6 else float(close_s.iloc[0])
            prev_3m = float(close_s.iloc[-64]) if len(close_s) >= 64 else float(close_s.iloc[0])

            ret_1w_pct = round(((price - prev_1w) / prev_1w) * 100, 2) if prev_1w else 0.0
            ret_3m_pct = round(((price - prev_3m) / prev_3m) * 100, 2) if prev_3m else 0.0

            payload = {
                "price": price,
                "peak_2y": peak_2y,
                "peak_1y": peak_1y,
                "peak_3m": peak_3m,
                "ret_1w_pct": ret_1w_pct,
                "ret_3m_pct": ret_3m_pct,
            }
            save_json(cache_file, payload)
            return payload
    except Exception:
        pass

    return {
        "price": cached.get("price"),
        "peak_2y": float(cached.get("peak_2y") or manual_peak or 0.0),
        "peak_1y": float(cached.get("peak_1y") or cached.get("peak_2y") or manual_peak or 0.0),
        "peak_3m": float(cached.get("peak_3m") or cached.get("peak_2y") or manual_peak or 0.0),
        "ret_1w_pct": float(cached.get("ret_1w_pct") or 0.0),
        "ret_3m_pct": float(cached.get("ret_3m_pct") or 0.0),
    }


def compute_fair_value(item: dict) -> float:
    if item.get("type") == "bank":
        bv = float(item.get("book_value") or 0.0)
        target_pb = float(item.get("target_pb") or 1.2)
        return round(bv * target_pb, 2)

    eps = float(item.get("eps") or 0.0)
    target_pe = float(item.get("target_pe") or 8.0)
    fcf_ps = float(item.get("fcf_per_share") or 0.0)

    fv_pe = eps * target_pe
    fv_fcf = (fcf_ps / 0.14) if fcf_ps > 0 else fv_pe
    return round(0.50 * fv_pe + 0.50 * fv_fcf, 2)


def evaluate_tranche(drop_pct: float, pb: float, rules: dict) -> tuple[int, str]:
    pb_lt_1 = 0 < pb < 1.0
    first_min = float(rules.get("pb_lt_1_first_tranche_pct", 10.0)) if pb_lt_1 else float(rules.get("standard_first_tranche_min_pct", 15.0))
    step = float(rules.get("next_tranche_step_pct", 10.0))

    if drop_pct < first_min:
        return 0, "WAIT"

    tranche = 1 + int((drop_pct - first_min) // step)
    return tranche, f"BUY_TRANCHE_{tranche}"


def check_liquidity_warning(volume_data: dict, rules: dict) -> tuple[bool, list[float]]:
    sessions = volume_data.get("sessions", [])
    n = int(rules.get("low_volume_consecutive_sessions", 3))
    threshold = float(rules.get("min_market_turnover_egp", 10_000_000_000))

    last_n = sessions[-n:] if len(sessions) >= n else sessions
    values = [float(s.get("stocks_turnover_egp", 0.0)) for s in last_n]
    warning = len(values) == n and all(v < threshold for v in values)
    return warning, values


def evaluate_universe(watchlist: dict, volume_data: dict) -> dict:
    rules = watchlist.get("rules", {})
    liq_warning, last_vols = check_liquidity_warning(volume_data, rules)

    raw_rows = []
    sector_pe_values: dict[str, list[float]] = {}

    for index_name, items in watchlist.get("indices", {}).items():
        for item in items:
            m = fetch_price_and_peaks(item["symbol"], item.get("manual_2y_peak", 0.0))
            price = m.get("price")
            peak_2y = float(m.get("peak_2y") or 0.0)
            if not price or not peak_2y:
                continue

            peak_1y = float(m.get("peak_1y") or peak_2y)
            peak_3m = float(m.get("peak_3m") or peak_2y)

            drop_2y = round(((peak_2y - price) / peak_2y) * 100, 2)
            drop_1y = round(((peak_1y - price) / peak_1y) * 100, 2) if peak_1y else 0.0
            drop_3m = round(((peak_3m - price) / peak_3m) * 100, 2) if peak_3m else 0.0

            pe = float(item.get("pe") or 0.0)
            pb = float(item.get("pb") or 0.0)
            roe = float(item.get("roe") or 0.0)
            ocf_to_ni = float(item.get("ocf_to_ni") or 0.0)
            fair_value = compute_fair_value(item)
            fv_disc_pct = round(((fair_value - price) / fair_value) * 100, 2) if fair_value > 0 else 0.0

            sector = item.get("sector", "عام")
            if pe > 0:
                sector_pe_values.setdefault(sector, []).append(pe)

            tranche, _ = evaluate_tranche(drop_2y, pb, rules)

            raw_rows.append({
                "index": index_name,
                "symbol": item["symbol"],
                "name": item["name"],
                "sector": sector,
                "type": item.get("type", "non_bank"),
                "price": round(float(price), 2),
                "peak_2y": round(peak_2y, 2),
                "peak_1y": round(peak_1y, 2),
                "peak_3m": round(peak_3m, 2),
                "drop_pct": drop_2y,
                "drop_1y_pct": drop_1y,
                "drop_3m_pct": drop_3m,
                "ret_1w_pct": float(m.get("ret_1w_pct") or 0.0),
                "ret_3m_pct": float(m.get("ret_3m_pct") or 0.0),
                "fair_value": fair_value,
                "fv_disc_pct": fv_disc_pct,
                "below_fv": price <= fair_value if fair_value > 0 else False,
                "pe": pe,
                "pb": pb,
                "roe": roe,
                "ocf_to_ni": ocf_to_ni,
                "tranche": tranche,
            })

    sector_avg_pe = {
        sec: (sum(vals) / len(vals)) for sec, vals in sector_pe_values.items() if vals
    }

    sector_drops: dict[str, list[float]] = {}
    sector_1w: dict[str, list[float]] = {}
    sector_3m: dict[str, list[float]] = {}

    for row in raw_rows:
        sec = row["sector"]
        sector_drops.setdefault(sec, []).append(row["drop_pct"])
        sector_1w.setdefault(sec, []).append(row["ret_1w_pct"])
        sector_3m.setdefault(sec, []).append(row["ret_3m_pct"])

        avg_pe = sector_avg_pe.get(sec, row["pe"] if row["pe"] > 0 else 1.0)
        pe_ratio = (row["pe"] / avg_pe) if avg_pe > 0 else 1.0

        row["sector_avg_pe"] = round(avg_pe, 2)
        row["ocf_rating"] = "غير مطبق (بنك)" if row["type"] == "bank" else rating_6_level(row["ocf_to_ni"], "ocf")
        row["pe_rating"] = rating_6_level(pe_ratio, "pe_vs_sector")
        row["pb_rating"] = rating_6_level(row["pb"], "pb")
        row["roe_rating"] = rating_6_level(row["roe"], "roe")
        row["fv_rating"] = rating_6_level(row["fv_disc_pct"], "fv")

        ratings_for_score = [row["pe_rating"], row["pb_rating"], row["roe_rating"], row["fv_rating"]]
        if row["type"] != "bank":
            ratings_for_score.append(row["ocf_rating"])

        score_map = {"ممتاز": 5, "جيد جداً": 4, "جيد": 3, "مقبول": 2, "ضعيف": 1, "ضعيف جداً": 0}
        avg_score = sum(score_map.get(r, 2) for r in ratings_for_score) / len(ratings_for_score)

        if avg_score >= 3.5:
            row["overall_verdict"] = "كويس"
        elif avg_score >= 2.2:
            row["overall_verdict"] = "متوسط"
        else:
            row["overall_verdict"] = "وحش / ضعيف"

        row["comment"] = (
            f"القطاع: {sec} | هبوط من قمة سنتين {row['drop_pct']}%، سنة {row['drop_1y_pct']}%، 3 شهور {row['drop_3m_pct']}%. "
            f"التقييم العام: {row['overall_verdict']} (كاش: {row['ocf_rating']}، مضاعف الربحية: {row['pe_rating']}، القيمة العادلة: {row['fv_rating']})."
        )

    sector_weak = {
        sec: (sum(drops) / len(drops)) >= 10.0 and sum(1 for d in drops if d >= 8.0) >= (len(drops) / 2)
        for sec, drops in sector_drops.items()
    }

    sector_stats = []
    for sec, drops in sector_drops.items():
        w1 = sector_1w.get(sec, [0.0])
        m3 = sector_3m.get(sec, [0.0])
        avg_1w = round(sum(w1) / len(w1), 2)
        avg_3m = round(sum(m3) / len(m3), 2)
        avg_drop_2y = round(sum(drops) / len(drops), 2)
        sec_rows = [r for r in raw_rows if r["sector"] == sec]
        sector_stats.append({
            "sector": sec,
            "stocks_count": len(sec_rows),
            "week_1_change_pct": avg_1w,
            "months_3_change_pct": avg_3m,
            "avg_drop_2y_pct": avg_drop_2y,
            "avg_pe": round(sector_avg_pe.get(sec, 0.0), 2),
            "avg_pb": round(sum(r["pb"] for r in sec_rows) / len(sec_rows), 2),
            "sector_weak": sector_weak.get(sec, False),
        })

    for row in raw_rows:
        sec_ok = sector_weak.get(row["sector"], False)
        row["sector_weak"] = sec_ok
        if row["tranche"] == 0:
            row["decision"] = "HOLD / WAIT"
        elif not row["below_fv"] or not sec_ok:
            row["decision"] = "WATCHLIST_ONLY"
        elif liq_warning:
            row["decision"] = f"BUY_TRANCHE_{row['tranche']}_WITH_LIQUIDITY_WARNING"
        else:
            row["decision"] = f"BUY_TRANCHE_{row['tranche']}"

    return {
        "liquidity_warning": liq_warning,
        "last_3_sessions_egp": last_vols,
        "sector_weakness": sector_weak,
        "sector_stats": sector_stats,
        "rows": raw_rows,
    }


def send_telegram_message(text: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=15)
    return resp.ok


def build_telegram_report(report: dict) -> str:
    lines = ["MK System Trading — EGX Monitor"]
    if report["liquidity_warning"]:
        vols_b = [round(v / 1e9, 2) for v in report["last_3_sessions_egp"]]
        lines.append(f"تحذير سيولة: آخر 3 جلسات تحت 10 مليار جنيه ({vols_b})")

    actionable = [r for r in report["rows"] if r["decision"].startswith("BUY_")]
    if not actionable:
        lines.append("لا توجد إشارات شراء مكتملة الفلاتر حالياً.")
    else:
        for r in actionable:
            lines.append(
                f"- {r['index']} | {r['name']} ({r['sector']}): سعر {r['price']} | عادل {r['fair_value']} | {r['overall_verdict']} | {r['decision']}"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    watchlist = load_json(DATA_DIR / "watchlist.json", {})
    volume_data = load_json(DATA_DIR / "volume_history.json", {})
    result = evaluate_universe(watchlist, volume_data)
    print(build_telegram_report(result))