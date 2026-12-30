import os
from pathlib import Path
import streamlit as st

from egx_monitor import (
    BASE_DIR,
    DATA_DIR,
    build_telegram_report,
    evaluate_universe,
    load_json,
    save_json,
    send_telegram_report,
)

st.set_page_config(
    page_title="MK System Trading — EGX Monitor",
    page_icon="📈",
    layout="wide",
)


def _get_password() -> str:
    pw = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if pw:
        return pw
    try:
        return str(st.secrets.get("DASHBOARD_PASSWORD", "")).strip()
    except Exception:
        return ""


def check_password() -> bool:
    expected = _get_password()
    if not expected:
        return True
    if st.session_state.get("auth_ok"):
        return True

    st.markdown("### تسجيل الدخول — MK System Trading")
    pw_input = st.text_input("كلمة المرور", type="password")
    if st.button("دخول"):
        if pw_input == expected:
            st.session_state["auth_ok"] = True
            st.rerun()
        else:
            st.error("كلمة المرور غير صحيحة.")
    return False


if not check_password():
    st.stop()

st.markdown(
    """
    <style>
    .stApp { background-color: #0b0d10; color: #f5f5f5; }
    .mks-card {
        background: #141820;
        border: 1px solid #2b313c;
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
    }
    .mks-gold { color: #e5c158; }

    .mks-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin: 10px 0 18px 0;
    }
    .mks-kpi {
        background: #141820;
        border: 1px solid #2c3340;
        border-radius: 12px;
        padding: 14px 16px;
    }
    .mks-kpi-label {
        font-size: 0.95rem;
        font-weight: 700;
        margin-bottom: 6px;
        letter-spacing: 0.2px;
    }
    .mks-kpi-val {
        font-size: 2rem;
        font-weight: 800;
        line-height: 1.15;
    }
    .kpi-gold { color: #e5c158; }
    .kpi-green { color: #2ecc71; }
    .kpi-pink { color: #ff6b9d; }
    .kpi-white { color: #ffffff; }

    .stTabs [data-baseweb="tab"] {
        color: #cbd5e1 !important;
        font-weight: 700;
    }
    .stTabs [aria-selected="true"] {
        color: #e5c158 !important;
    }
    @media (max-width: 900px) {
        .mks-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

logo_path = BASE_DIR / "assets" / "logo.png"

watchlist_path = DATA_DIR / "watchlist.json"
volume_path = DATA_DIR / "volume_history.json"

watchlist = load_json(watchlist_path, {"indices": {}})
volume_data = load_json(volume_path, {"sessions": []})

with st.sidebar:
    st.markdown("### التحكم وتليجرام")
    if st.button("تحديث الأسعار الآن", width="stretch"):
        st.cache_data.clear()
        st.session_state.pop("egx_report", None)
        st.rerun()

    if st.button("إرسال التقرير لتليجرام", width="stretch"):
        rep = st.session_state.get("egx_report")
        if rep:
            ok = send_telegram_report(rep)
            st.success("تم الإرسال." if ok else "تعذر الإرسال.")

    st.divider()
    st.markdown("### تحديث سيولة جلسة اليوم (الأحد–الخميس)")
    session_date = st.text_input("تاريخ الجلسة", value="2026-12-29")
    turnover_b = st.number_input("حجم تداول الأسهم (مليار جنيه)", min_value=0.0, value=9.50, step=0.25)
    if st.button("حفظ الجلسة", width="stretch"):
        sessions = volume_data.get("sessions", [])
        if not isinstance(sessions, list):
            sessions = []
        sessions.append({
            "date": session_date,
            "stocks_turnover_egp": float(turnover_b) * 1e9,
        })
        volume_data["sessions"] = sessions
        save_json(volume_path, volume_data)
        st.session_state.pop("egx_report", None)
        st.success("تم حفظ الجلسة.")
        st.rerun()


@st.cache_data(ttl=900, show_spinner=False)
def _cached_report(watchlist_data: dict, volume_raw: dict) -> dict:
    return evaluate_universe(watchlist_data, volume_raw)


report = st.session_state.get("egx_report")
if not report:
    with st.spinner("جاري تحميل بيانات السوق..."):
        report = _cached_report(watchlist, volume_data)
        st.session_state["egx_report"] = report

col_logo, col_title, col_liq = st.columns([1.2, 4.3, 2.0])
with col_logo:
    if logo_path.exists():
        st.image(str(logo_path), width="stretch")
with col_title:
    st.markdown("## MK System Trading — EGX Monitor")
    st.caption("متابعة EGX30 وEGX70 والقطاعات • بيانات مجانية مع كاش محلي وتقييم لفظي للأساسيات والقمم")
with col_liq:
    liq_label = "تحذير سيولة" if report.get("liquidity_warning") else "سيولة طبيعية"
    liq_color = "#ff6b9d" if report.get("liquidity_warning") else "#2ecc71"
    st.markdown(
        f'<div class="mks-card" style="text-align:center;color:{liq_color};"><strong>{liq_label}</strong></div>',
        unsafe_allow_html=True,
    )

rows = report.get("rows", []) if isinstance(report, dict) else []
if not rows:
    st.warning("لا توجد بيانات متاحة حالياً. تأكد من الاتصال أو وجود كاش محلي.")
    st.stop()

top_cards = sorted(
    rows,
    key=lambda r: float(r.get("fv_disc_pct", 0) or 0),
    reverse=True,
)[:3]

card_cols = st.columns(3)
for idx, r in enumerate(top_cards):
    with card_cols[idx]:
        fv_val = r.get("fair_value", "-")
        fv_rating = r.get("fv_rating", "غير متاح")
        st.markdown(
            f"""
            <div class="mks-card">
                <div class="mks-gold"><strong>{r.get('name', '')}</strong> ({r.get('symbol', '')})</div>
                <div>السعر: <strong>{r.get('price', 0)}</strong></div>
                <div>القيمة العادلة: <strong class="kpi-green">{fv_val}</strong> ({fv_rating})</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

st.divider()

f1, f2, f3 = st.columns(3)
indices_opts = ["الكل"] + sorted({str(r.get("index", "")) for r in rows if r.get("index")})
sectors_opts = ["الكل"] + sorted({str(r.get("sector", "")) for r in rows if r.get("sector")})
verdicts_opts = ["الكل"] + sorted({str(r.get("overall_verdict", "")) for r in rows if r.get("overall_verdict")})

sel_idx = f1.selectbox("المؤشر", indices_opts)
sel_sec = f2.selectbox("القطاع", sectors_opts)
sel_ver = f3.selectbox("التقييم الشامل", verdicts_opts)

filtered = [
    r for r in rows
    if (sel_idx == "الكل" or r.get("index") == sel_idx)
    and (sel_sec == "الكل" or r.get("sector") == sel_sec)
    and (sel_ver == "الكل" or r.get("overall_verdict") == sel_ver)
]

shown_count = len(filtered)
good_count = sum(1 for r in filtered if r.get("fv_rating") in ("ممتاز", "جيد جداً", "جيد"))
sector_weakness = report.get("sector_weakness", {})
weak_sectors = sum(1 for v in sector_weakness.values() if v)
max_drop = max((float(r.get("drop_pct", 0) or 0) for r in filtered), default=0.0)

st.markdown(
    f"""
    <div class="mks-kpi-grid">
        <div class="mks-kpi">
            <div class="mks-kpi-label kpi-gold">الأسهم المعروضة</div>
            <div class="mks-kpi-val kpi-gold">{shown_count}</div>
        </div>
        <div class="mks-kpi">
            <div class="mks-kpi-label kpi-green">أسهم تقييمها كويس</div>
            <div class="mks-kpi-val kpi-green">{good_count}</div>
        </div>
        <div class="mks-kpi">
            <div class="mks-kpi-label kpi-pink">قطاعات في تراجع</div>
            <div class="mks-kpi-val kpi-pink">{weak_sectors}</div>
        </div>
        <div class="mks-kpi">
            <div class="mks-kpi-label kpi-white">أكبر خصم من قمة سنتين</div>
            <div class="mks-kpi-val kpi-white">{max_drop:.2f}%</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_table, tab_cards, tab_sectors = st.tabs([
    "جدول الأسهم المفلتر",
    "بطاقة السهم التفصيلية",
    "أداء القطاعات (أسبوع / 3 شهور / سنتين)",
])

with tab_table:
    table_rows = [
        {
            "المؤشر": r.get("index", ""),
            "الرمز": r.get("symbol", ""),
            "السهم": r.get("name", ""),
            "القطاع": r.get("sector", ""),
            "السعر": r.get("price", 0),
            "التقييم الشامل": r.get("overall_verdict", ""),
            "القيمة العادلة": r.get("fair_value", "-"),
            "تقييم القيمة العادلة": r.get("fv_rating", "غير متاح"),
            "تغير سنتين": f"-{r.get('drop_pct', 0)}%",
            "تغير سنة": f"-{r.get('drop_1y_pct', 0)}%",
            "تغير 3 شهور": f"{r.get('ret_3m_pct', 0)}%",
        }
        for r in filtered
    ]
    st.dataframe(table_rows, width="stretch", hide_index=True)

with tab_cards:
    for r in filtered:
        st.markdown(
            f"""
            <div class="mks-card">
                <strong class="mks-gold">{r.get('name', '')}</strong> ({r.get('symbol', '')}) — {r.get('sector', '')}<br>
                السعر: {r.get('price', 0)} | القيمة العادلة: <span class="kpi-green">{r.get('fair_value', '-')}</span> ({r.get('fv_rating', 'غير متاح')})<br>
                هبوط سنتين: <span class="kpi-pink">-{r.get('drop_pct', 0)}%</span> | تغير 3 شهور: {r.get('ret_3m_pct', 0)}%
            </div>
            """,
            unsafe_allow_html=True,
        )

with tab_sectors:
    sector_stats = report.get("sector_stats", [])
    if sector_stats:
        st.dataframe(sector_stats, width="stretch", hide_index=True)
    else:
        st.info("لا توجد بيانات قطاعات حالياً.")
