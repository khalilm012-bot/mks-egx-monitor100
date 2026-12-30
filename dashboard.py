import json
import os
from pathlib import Path
import pandas as pd
import streamlit as st

import egx_monitor as _egx

BASE_DIR = Path(getattr(_egx, "BASE_DIR", Path(__file__).resolve().parent))
DATA_DIR = Path(getattr(_egx, "DATA_DIR", BASE_DIR / "data"))


def _fallback_load_json(path, default):
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _fallback_save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _fallback_evaluate_universe(watchlist, volume_data):
    rows = []
    if isinstance(watchlist, dict):
        for idx_name, items in watchlist.get("indices", {}).items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        rows.append({
                            "index": idx_name,
                            "symbol": item.get("symbol", ""),
                            "name": item.get("name", item.get("symbol", "")),
                            "sector": item.get("sector", "عام"),
                            "price": item.get("price", 0),
                            "drop_pct": 0.0,
                            "overall_verdict": "متوسط",
                            "decision": "WATCHLIST_ONLY",
                        })
    sessions = volume_data.get("sessions", []) if isinstance(volume_data, dict) else []
    last_3 = [s.get("stocks_turnover_egp", 0) for s in sessions[-3:]]
    return {
        "rows": rows,
        "sector_stats": [],
        "sector_weakness": {},
        "last_3_sessions_egp": last_3,
        "liquidity_warning": False,
    }


def _fallback_build_telegram_report(report):
    rows = report.get("rows", []) if isinstance(report, dict) else []
    return f"MK System EGX Monitor — عدد الأسهم: {len(rows)}"


def _get_secret(key: str) -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    try:
        return str(st.secrets.get(key, "")).strip()
    except Exception:
        return ""


def _fallback_send_telegram_message(message: str) -> bool:
    token = _get_secret("TELEGRAM_BOT_TOKEN")
    chat_id = _get_secret("TELEGRAM_CHAT_ID") or str(getattr(_egx, "DEFAULT_CHAT_ID", "")).strip()
    if not token or not chat_id:
        return False
    import urllib.parse
    import urllib.request

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return '"ok":true' in body.lower()
    except Exception:
        return False


def _to_plain_dict(obj) -> dict:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump()
        except Exception:
            pass
    if hasattr(obj, "dict"):
        try:
            return obj.dict()
        except Exception:
            pass
    if hasattr(obj, "__dict__"):
        return dict(vars(obj))
    return {}


def _report_get(report_dict: dict, keys, default=None):
    for k in keys:
        if k in report_dict and report_dict[k] is not None:
            return report_dict[k]
    return default


load_json = getattr(_egx, "load_json", _fallback_load_json)
save_json = getattr(_egx, "save_json", _fallback_save_json)
evaluate_universe = getattr(_egx, "evaluate_universe", _fallback_evaluate_universe)
build_telegram_report = getattr(_egx, "build_telegram_report", _fallback_build_telegram_report)
send_telegram_message = getattr(_egx, "send_telegram_message", _fallback_send_telegram_message)

st.set_page_config(
    page_title="MK System Trading — EGX Monitor",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .stApp {
        background-color: #0B0E13;
        color: #F3F4F6;
      }
      [data-testid="stHorizontalBlock"] {
        direction: ltr;
      }
      .mks-rtl, .mks-rtl p, .mks-rtl div, .mks-rtl span, .mks-rtl h2, .mks-rtl h3, .mks-rtl small {
        direction: rtl;
        unicode-bidi: plaintext;
        text-align: right;
      }
      .mks-card {
        background: #11151C;
        border: 1px solid rgba(212, 175, 55, 0.25);
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
        direction: rtl;
        text-align: right;
      }
      .mks-pick {
        background: #141923;
        border: 1px solid rgba(212, 175, 55, 0.45);
        border-radius: 12px;
        padding: 12px 14px;
        direction: rtl;
        text-align: right;
      }
      .mks-gold { color: #D4AF37; font-weight: 700; }
      .mks-warn { color: #F59E0B; font-weight: 700; }
      .mks-ok { color: #10B981; font-weight: 700; }
      .mks-bad { color: #EF4444; font-weight: 700; }
      [data-testid="stSidebar"] * {
        direction: rtl;
        text-align: right;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# حماية اختيارية بكلمة مرور عبر DASHBOARD_PASSWORD في ملف .env أو Streamlit Secrets
APP_PASSWORD = _get_secret("DASHBOARD_PASSWORD")

if APP_PASSWORD:
    if "mks_auth" not in st.session_state:
        st.session_state["mks_auth"] = False
    if not st.session_state["mks_auth"]:
        st.markdown("<div class='mks-rtl'><h3>تسجيل الدخول — MK System Trading</h3></div>", unsafe_allow_html=True)
        pwd = st.text_input("كلمة المرور", type="password")
        if st.button("دخول"):
            if pwd == APP_PASSWORD:
                st.session_state["mks_auth"] = True
                st.rerun()
            else:
                st.error("كلمة المرور غير صحيحة.")
        st.stop()


def translate_decision(val: str) -> str:
    val = str(val or "")
    decision_map = {
        "HOLD / WAIT": "انتظار",
        "WATCHLIST_ONLY": "مراقبة فقط",
    }
    if val in decision_map:
        return decision_map[val]
    warn = " (تحذير سيولة)" if "_WITH_LIQUIDITY_WARNING" in val else ""
    base = val.replace("_WITH_LIQUIDITY_WARNING", "")
    if base.startswith("BUY_TRANCHE_"):
        num = base.replace("BUY_TRANCHE_", "")
        return f"شراء — شريحة {num}{warn}"
    return val


def safe_series(frame: pd.DataFrame, col: str, fallback_col: str = "") -> pd.Series:
    if col in frame.columns:
        return pd.to_numeric(frame[col], errors="coerce").fillna(0.0)
    if fallback_col and fallback_col in frame.columns:
        return pd.to_numeric(frame[fallback_col], errors="coerce").fillna(0.0)
    return pd.Series(0.0, index=frame.index)


def calc_fv_rating_from_prices(row: pd.Series) -> str:
    existing = str(row.get("fv_rating", "")).strip()
    if existing and existing != "غير متاح":
        return existing
    try:
        price = float(row.get("price", 0) or 0)
        fv = float(row.get("fair_value", 0) or 0)
    except (TypeError, ValueError):
        return "غير متاح"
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


logo_candidates = [
    BASE_DIR / "assets" / "mks_logo.png",
    BASE_DIR / "assets" / "mks_logo.jpg",
    BASE_DIR / "assets" / "logo.png",
]
logo_path = next((p for p in logo_candidates if p.exists()), None)

watchlist = load_json(DATA_DIR / "watchlist.json", {"rules": {}, "indices": {}})
volume_data = load_json(DATA_DIR / "volume_history.json", {"sessions": []})

with st.sidebar:
    st.markdown("### التحكم وتليجرام")
    refresh_clicked = st.button("تحديث الأسعار الآن", use_container_width=True)
    send_tg_clicked = st.button("إرسال التقرير لتليجرام", use_container_width=True)

    st.divider()
    st.markdown("### تحديث سيولة جلسة اليوم (الأحد–الخميس)")
    session_date = st.text_input("تاريخ الجلسة", value="2026-12-29")
    turnover_b = st.number_input("حجم تداول الأسهم (مليار جنيه)", min_value=0.0, value=9.5, step=0.5)
    if st.button("حفظ الجلسة", use_container_width=True):
        sessions = volume_data.get("sessions", []) if isinstance(volume_data, dict) else []
        sessions = [s for s in sessions if s.get("date") != session_date]
        sessions.append({"date": session_date, "stocks_turnover_egp": float(turnover_b) * 1e9})
        sessions.sort(key=lambda x: x["date"])
        if not isinstance(volume_data, dict):
            volume_data = {}
        volume_data["sessions"] = sessions
        save_json(DATA_DIR / "volume_history.json", volume_data)
        st.success("تم حفظ الجلسة وتحديث فلتر 3 جلسات.")

if refresh_clicked:
    st.cache_data.clear()


@st.cache_data(ttl=300, show_spinner="جاري تحديث البيانات...")
def run_evaluation(wl_raw: str, vol_raw: str) -> dict:
    raw = evaluate_universe(json.loads(wl_raw), json.loads(vol_raw))
    return _to_plain_dict(raw)


report = run_evaluation(
    json.dumps(watchlist, ensure_ascii=False),
    json.dumps(volume_data, ensure_ascii=False),
)

col_logo, col_title, col_status = st.columns([1.2, 4.8, 2.5])
with col_logo:
    if logo_path:
        st.image(str(logo_path), width=110)
    else:
        st.markdown("<div class='mks-gold' style='font-size:22px;'>MK SYSTEM</div>", unsafe_allow_html=True)

with col_title:
    st.markdown(
        """
        <div class='mks-rtl'>
          <h2 style='margin-bottom:4px;'>MK System Trading — EGX Monitor</h2>
          <small style='color:#9CA3AF;'>متابعة EGX30 وEGX70 والقطاعات • بيانات مجانية مع كاش محلي وتقييم لفظي للأساسيات والقمم</small>
        </div>
        """,
        unsafe_allow_html=True,
    )

with col_status:
    vols = _report_get(report, ["last_3_sessions_egp", "last_3_sessions", "recent_volumes_egp"], [])
    if not isinstance(vols, (list, tuple)):
        vols = []
    vols_text = " | ".join(f"{float(v) / 1e9:.2f}B" for v in vols if v is not None)
    liq_warn = bool(_report_get(report, ["liquidity_warning", "low_liquidity"], False))
    if liq_warn:
        st.markdown(
            f"<div class='mks-card mks-warn'>تحذير سيولة: 3 جلسات تحت 10 مليار<br><span dir='ltr'>{vols_text}</span></div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"<div class='mks-card mks-ok'>سيولة طبيعية<br><span dir='ltr'>{vols_text}</span></div>",
            unsafe_allow_html=True,
        )

rows_data = _report_get(report, ["rows", "stocks", "results"], [])
sec_data = _report_get(report, ["sector_stats", "sectors"], [])
df = pd.DataFrame(rows_data if isinstance(rows_data, list) else [])
sec_df = pd.DataFrame(sec_data if isinstance(sec_data, list) else [])
if df.empty:
    st.warning("لا توجد بيانات متاحة حالياً. تأكد من الاتصال أو وجود كاش محلي.")
    st.stop()

s_2y = safe_series(df, "drop_pct")
s_1y = safe_series(df, "drop_1y_pct", "drop_pct")
s_3m = safe_series(df, "drop_3m_pct", "drop_pct")

df["drop_pct"] = s_2y
df["drop_1y_pct"] = s_1y
df["drop_3m_pct"] = s_3m
df["drop_2y_signed"] = s_2y.apply(lambda v: f"-{v:.2f}%" if v > 0 else "0.00%")
df["drop_1y_signed"] = s_1y.apply(lambda v: f"-{v:.2f}%" if v > 0 else "0.00%")
df["drop_3m_signed"] = s_3m.apply(lambda v: f"-{v:.2f}%" if v > 0 else "0.00%")

if "overall_verdict" not in df.columns:
    df["overall_verdict"] = "متوسط"
if "fv_rating" not in df.columns:
    df["fv_rating"] = "غير متاح"
if "fair_value" in df.columns and "price" in df.columns:
    df["fv_rating"] = df.apply(calc_fv_rating_from_prices, axis=1)
if "decision" not in df.columns:
    df["decision"] = "WATCHLIST_ONLY"
if "sector" not in df.columns:
    df["sector"] = "عام"

df["decision_ar"] = df["decision"].apply(translate_decision)

# الأسهم المميزة للأسبوع (دائماً 3 بطاقات مرتبة تنازلياً حسب الهبوط من قمة سنتين)
st.markdown("<div class='mks-rtl'><h3>الأسهم المميزة للأسبوع (الأكثر هبوطاً مع تقييم جيد)</h3></div>", unsafe_allow_html=True)
good_picks = df[df["overall_verdict"] == "كويس"].sort_values(by="drop_pct", ascending=False).head(3)
if len(good_picks) < 3:
    rest = df[~df.index.isin(good_picks.index)].sort_values(by=["overall_verdict", "drop_pct"], ascending=[True, False])
    good_picks = pd.concat([good_picks, rest]).head(3)

pick_cols = st.columns(3)
ranks = ["المركز الأول", "المركز الثاني", "المركز الثالث"]
for i, (_, r) in enumerate(good_picks.iterrows()):
    with pick_cols[i]:
        verdict_label = r.get("overall_verdict", "متوسط")
        verdict_color = "mks-ok" if verdict_label == "كويس" else "mks-warn"
        st.markdown(
            f"""
            <div class='mks-pick'>
              <div class='mks-gold'>{ranks[i]} — {r.get('name', '')} ({r.get('symbol', '')})</div>
              <div>القطاع: <b>{r.get('sector', '')}</b> | التقييم الشامل: <b class='{verdict_color}'>{verdict_label}</b></div>
              <div>السعر: <b>{r.get('price', '')}</b> | تغير سنتين: <b class='mks-warn'>{r.get('drop_2y_signed', '0.00%')}</b></div>
              <div>القيمة العادلة: <b>{r.get('fair_value', '')}</b> ({r.get('fv_rating', '')})</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

st.divider()

# فلاتر المؤشر والقطاع والتقييم الشامل
f1, f2, f3 = st.columns([2, 3, 2])
selected_index = f1.selectbox("المؤشر", ["الكل", "EGX30", "EGX70"])
sector_options = ["الكل"] + sorted(df["sector"].unique().tolist())
selected_sector = f2.selectbox("القطاع", sector_options)
selected_verdict = f3.selectbox("التقييم الشامل", ["الكل", "كويس", "متوسط", "وحش / ضعيف"])

filtered = df.copy()
if selected_index != "الكل" and "index" in filtered.columns:
    filtered = filtered[filtered["index"] == selected_index]
if selected_sector != "الكل":
    filtered = filtered[filtered["sector"] == selected_sector]
if selected_verdict != "الكل":
    filtered = filtered[filtered["overall_verdict"] == selected_verdict]

sector_weak_map = _report_get(report, ["sector_weakness"], {})
if not isinstance(sector_weak_map, dict):
    sector_weak_map = {}
k1, k2, k3, k4 = st.columns(4)
k1.metric("الأسهم المعروضة", len(filtered))
k2.metric("أسهم تقييمها كويس", int((filtered["overall_verdict"] == "كويس").sum()))
k3.metric("قطاعات في تراجع", int(sum(1 for v in sector_weak_map.values() if v)))
k4.metric("أكبر خصم من قمة سنتين", f"{filtered['drop_pct'].max():.2f}%" if not filtered.empty else "0.00%")

tab_stocks, tab_sectors, tab_card = st.tabs(["جدول الأسهم المفلتر", "أداء القطاعات (أسبوع / 3 شهور / سنتين)", "بطاقة السهم التفصيلية"])

rename_map = {
    "index": "المؤشر",
    "symbol": "الرمز",
    "name": "السهم",
    "sector": "القطاع",
    "price": "السعر",
    "overall_verdict": "التقييم الشامل",
    "fair_value": "القيمة العادلة",
    "fv_rating": "تقييم القيمة العادلة",
    "drop_2y_signed": "تغير سنتين",
    "drop_1y_signed": "تغير سنة",
    "drop_3m_signed": "تغير 3 شهور",
    "decision_ar": "القرار",
}

with tab_stocks:
    cols_show = [c for c in rename_map.keys() if c in filtered.columns]
    st.dataframe(filtered[cols_show].rename(columns=rename_map), use_container_width=True, hide_index=True)

with tab_sectors:
    if not sec_df.empty and "sector_weak" in sec_df.columns:
        sec_view = sec_df.copy()
        sec_view["sector_weak_ar"] = sec_view["sector_weak"].apply(lambda v: "نعم" if v else "لا")
        sec_rename = {
            "sector": "القطاع",
            "stocks_count": "عدد الأسهم",
            "week_1_change_pct": "تغير أسبوع %",
            "months_3_change_pct": "تغير 3 شهور %",
            "avg_drop_2y_pct": "متوسط هبوط سنتين %",
            "avg_pe": "متوسط مضاعف الربحية",
            "avg_pb": "متوسط القيمة الدفترية",
            "sector_weak_ar": "قطاع في تراجع",
        }
        sec_cols = [c for c in sec_rename.keys() if c in sec_view.columns]
        st.dataframe(sec_view[sec_cols].rename(columns=sec_rename), use_container_width=True, hide_index=True)
    else:
        st.info("بيانات إحصاءات القطاعات غير متاحة في الكاش الحالي.")

    sec_choice = st.selectbox("قارن شركات قطاع محدد", sorted(df["sector"].unique()), key="sec_cmp")
    cmp_cols = [
        c for c in ["symbol", "name", "price", "overall_verdict", "ret_1w_pct", "ret_3m_pct", "drop_2y_signed", "pe", "pb", "roe", "decision_ar"]
        if c in df.columns
    ]
    st.dataframe(
        df[df["sector"] == sec_choice][cmp_cols].rename(columns={
            "symbol": "الرمز",
            "name": "السهم",
            "price": "السعر",
            "overall_verdict": "التقييم الشامل",
            "ret_1w_pct": "تغير أسبوع %",
            "ret_3m_pct": "تغير 3 شهور %",
            "drop_2y_signed": "تغير سنتين",
            "pe": "مضاعف الربحية",
            "pb": "القيمة الدفترية",
            "roe": "عائد حقوق الملكية %",
            "decision_ar": "القرار",
        }),
        use_container_width=True,
        hide_index=True,
    )

with tab_card:
    pick_options = [f"{r.get('name', '')} ({r.get('symbol', '')}) — {r.get('sector', '')}" for _, r in df.iterrows()]
    picked = st.selectbox("اختر سهماً لعرض بطاقته الكاملة", pick_options)
    idx = pick_options.index(picked)
    row = df.iloc[idx]

    verdict_val = str(row.get("overall_verdict", "متوسط"))
    verdict_cls = "mks-ok" if verdict_val == "كويس" else ("mks-bad" if "وحش" in verdict_val else "mks-warn")
    st.markdown(
        f"""
        <div class='mks-card'>
          <div style='font-size:20px;' class='mks-gold'>{row.get('name', '')} ({row.get('symbol', '')}) — القطاع: {row.get('sector', '')}</div>
          <div style='margin-top:6px;' class='{verdict_cls}'>التقييم الشامل: {verdict_val} | السعر الحالي: {row.get('price', '')} | القرار: {row.get('decision_ar', '')}</div>
          <hr style='border-color:rgba(212,175,55,0.2);'>
          <div>• التدفقات النقدية التشغيلية (OCF / NI): <b>{row.get('ocf_to_ni', '-')}</b> — <b>{row.get('ocf_rating', '-')}</b></div>
          <div>• مضاعف الربحية (P/E): <b>{row.get('pe', '-')}</b> (متوسط القطاع {row.get('sector_avg_pe', '-')}) — <b>{row.get('pe_rating', '-')}</b></div>
          <div>• مضاعف القيمة الدفترية (P/B): <b>{row.get('pb', '-')}</b> — <b>{row.get('pb_rating', '-')}</b></div>
          <div>• عائد حقوق الملكية (ROE): <b>{row.get('roe', '-')}%</b> — <b>{row.get('roe_rating', '-')}</b></div>
          <div>• القيمة العادلة: <b>{row.get('fair_value', '-')}</b> (خصم {row.get('fv_disc_pct', '-')}%) — <b>{row.get('fv_rating', '-')}</b></div>
          <hr style='border-color:rgba(212,175,55,0.2);'>
          <div>• التراجع من قمة آخر سنتين: <b>{row.get('drop_2y_signed', '0.00%')}</b> | آخر سنة: <b>{row.get('drop_1y_signed', '0.00%')}</b> | آخر 3 شهور: <b>{row.get('drop_3m_signed', '0.00%')}</b></div>
          <div>• تغير السعر: آخر أسبوع <b>{row.get('ret_1w_pct', 0)}%</b> | آخر 3 شهور <b>{row.get('ret_3m_pct', 0)}%</b></div>
          <div style='margin-top:8px; color:#D1D5DB;'><b>الكومنت:</b> {row.get('comment', '')}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

if send_tg_clicked:
    msg = build_telegram_report(report)
    try:
        ok = bool(send_telegram_message(msg))
    except TypeError:
        token = _get_secret("TELEGRAM_BOT_TOKEN")
        chat_id = _get_secret("TELEGRAM_CHAT_ID") or str(getattr(_egx, "DEFAULT_CHAT_ID", "")).strip()
        ok = bool(send_telegram_message(token, chat_id, msg)) if token and chat_id else False
    if ok:
        st.sidebar.success("تم إرسال التقرير لتليجرام.")
    else:
        st.sidebar.error("تحقق من TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID في Streamlit Secrets أو .env.")
