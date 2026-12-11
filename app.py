from __future__ import annotations

import base64
import html
import json
import sys
from dataclasses import asdict
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

# Ensure package-relative imports resolve cleanly regardless of launch cwd
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from charts.patrika_view import (
    render_dual_patrika_screenshot_button_html,
    render_ics_patrika_html,
    render_patrika_screenshot_component_html,
)
from charts.south_indian import render_south_indian_html
from comparison.diff_engine import compare_charts
from engines.constants import PLANET_META
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from geo.places import (
    PLACES_CATALOG,
    PlaceRecord,
    compute_timezone_offsets,
    find_default_place_for_timezone,
    find_nearest_place,
    find_place,
    format_ics_coord,
    format_ics_offset,
    format_place_label,
    format_place_suggestion,
    now_in_timezone,
    parse_ics_coord,
    parse_ics_offset,
    parse_place_text,
    search_places,
)
from models.types import BirthDetails, ChartResult, SystemType, VerificationStatus
from panchangam.calendar_builder import (
    _make_birth_for_place,
    compute_dual_daily_calendar_sheets,
    compute_gocharam_payload,
    compute_monthly_dual_calendar,
)
from pdf.jathagam_pdf import (
    generate_comparison_pdf,
    generate_patrika_pdf,
    generate_single_jathagam_pdf,
)
from transit.graha_drishti import DEFAULT_PARASHARI_CONVENTIONS, EXPLANATION_GRAHA_VS_RASI_DRISHTI
from transit.transit_analysis import (
    GocharaInterpretationConfig,
    TransitAnalysisResult,
    analyze_transits_against_natal,
    generate_tamil_interpretation,
)
from transit.transit_chart import AspectOverlayMode, ChartViewMode, render_transit_south_indian_html
from transit.transit_comparison import compare_transit_analyses
from transit.transit_jupiter import compute_transit_jupiter
from transit.transit_report import generate_transit_comparison_pdf, generate_transit_pdf
from transit.transit_saturn import TransitPlanetState, compute_transit_saturn


def _render_verification_banners(st, chart: ChartResult, lang: str, show_details: bool = False) -> None:
    if chart.verification_status != VerificationStatus.MISSING_DEPENDENCY:
        return

    st.error(
        f"⚠️ {chart.system_label_ta}: Calculation engine dependency missing."
        if lang == "en"
        else f"⚠️ {chart.system_label_ta}: கணக்கீட்டுத் தொகுப்பு இல்லை."
    )

    if show_details and chart.flags:
        with st.expander("📜 கணக்கீட்டு மூலக் குறிப்புகள் / Astronomical Source Notes", expanded=False):
            for flg in chart.flags:
                msg = flg.message_ta if lang == "ta" else flg.message_en
                st.write(f"- {msg}")


def _render_planet_table(st, chart: ChartResult) -> None:
    rows = []
    for key, _ta, _en, _abbr in [*PLANET_META, ("mandi", "மாந்தி", "Mandi (Gulika)", "மா")]:
        pos = chart.planets.get(key)
        if not pos:
            continue
        rows.append(
            {
                "கிரகம் / Planet": f"{pos.name_ta} ({pos.name_en})",
                "ராசி / Rasi": f"{pos.rasi_ta} ({pos.rasi_en})",
                "பாகை / Degree": pos.deg_dms,
                "நட்சத்திரம் / Nakshatra": pos.nakshatra_ta,
                "பாதம் / Pada": pos.pada if pos.pada is not None else "—",
                "நவாம்சம் / D9": f"{pos.navamsa_rasi_ta} ({pos.navamsa_rasi_en})"
                if pos.navamsa_rasi_ta
                else "—",
                "நிலை / Motion": "வக்ரம் (R)" if pos.retrograde else "நேர் (D)",
                "Verification": "Verified" if pos.source_verified else "Partial / Unverified",
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_patrika_with_screenshot_capture(
    st,
    birth: BirthDetails,
    chart: ChartResult,
    lang: str,
    compact: bool,
) -> None:
    try:
        import streamlit.components.v1 as components_v1  # type: ignore

        comp_html = render_patrika_screenshot_component_html(
            birth, chart, lang=lang, compact=compact
        )
        components_v1.html(comp_html, height=1040 if compact else 1180, scrolling=True)
        return
    except Exception:
        pass
    _render_verification_banners(st, chart, lang)
    st.markdown(
        render_ics_patrika_html(birth, chart, compact=compact),
        unsafe_allow_html=True,
    )


def _render_single_chart_page(st, birth: BirthDetails, chart: ChartResult, lang: str) -> None:
    st.subheader(chart.system_label_ta if lang == "ta" else chart.system_label_en)
    _render_patrika_with_screenshot_capture(st, birth, chart, lang, compact=False)

    if chart.flags:
        with st.expander("📜 கணக்கீட்டு மூலக் குறிப்புகள் / Astronomical Source Notes", expanded=False):
            for flg in chart.flags:
                msg = flg.message_ta if lang == "ta" else flg.message_en
                st.write(f"- {msg}")

    with st.expander(
        "கணக்கீட்டு விதிகள் / Astronomical Conventions & Settings",
        expanded=False,
    ):
        for conv in chart.conventions:
            st.write(f"- {conv}")
        if chart.ayanamsa_deg is not None:
            st.write(f"- Ayanamsa Value: `{chart.ayanamsa_deg:.6f}°`")
        if chart.julian_day_ut is not None:
            st.write(f"- Julian Day (UT): `{chart.julian_day_ut:.6f}`")

    with st.expander("விரிவான தரவு அட்டவணை (Raw Data Table)", expanded=False):
        _render_planet_table(st, chart)

    if chart.bhavas:
        with st.expander("12 பாவங்கள் (Bhava Cusps)", expanded=False):
            bhava_rows = [
                {
                    "பாவம் / Bhava": f"{b.bhava_num}. {b.name_ta} ({b.name_en})",
                    "ராசி / Rasi": f"{b.rasi_ta} ({b.rasi_en})",
                    "Cusp Longitude": f"{b.cusp_deg:.2f}°" if b.cusp_deg is not None else "—",
                }
                for b in chart.bhavas
            ]
            st.dataframe(bhava_rows, use_container_width=True, hide_index=True)


def _render_dual_patrika_section(
    st,
    birth: BirthDetails,
    thiru_chart: ChartResult,
    vakya_chart: ChartResult,
    lang: str,
    key_prefix: str,
) -> None:
    try:
        import streamlit.components.v1 as components_v1  # type: ignore

        dual_btn_html = render_dual_patrika_screenshot_button_html(
            birth, thiru_chart, vakya_chart, lang=lang
        )
        components_v1.html(dual_btn_html, height=54, scrolling=False)
    except Exception:
        pass

    layout_mode = st.radio(
        "காட்சி அமைப்பு / Patrika Layout" if lang == "ta" else "Patrika Layout",
        options=["side_by_side", "stacked"],
        format_func=lambda m: (
            "இரு பத்ரிகாக்களும் அருகருகே (Side-by-Side)"
            if m == "side_by_side"
            else "தனித்தனியே முழு அளவில் (Full-Width Stacked)"
        ),
        horizontal=True,
        key=f"patrika_layout_{key_prefix}",
    )
    if layout_mode == "side_by_side":
        c_left, c_right = st.columns(2)
        with c_left:
            _render_patrika_with_screenshot_capture(st, birth, thiru_chart, lang, compact=True)
        with c_right:
            _render_patrika_with_screenshot_capture(st, birth, vakya_chart, lang, compact=True)
    else:
        _render_patrika_with_screenshot_capture(st, birth, thiru_chart, lang, compact=False)
        _render_patrika_with_screenshot_capture(st, birth, vakya_chart, lang, compact=False)


def _render_panchangam_block(st, chart: ChartResult, heading: str) -> None:
    st.markdown(f"#### {heading}")
    p = chart.panchangam
    if not p:
        st.info("Panchangam data unavailable (check system dependencies / source tables).")
        return
    if not p.verified:
        st.warning(p.notes)
    rows = [
        ("கிழமை (Weekday)", f"{p.weekday_ta} ({p.weekday_en})"),
        ("தமிழ் வருடம் (Tamil Year)", f"{p.tamil_year_ta} ({p.tamil_year_en})"),
        ("தமிழ் மாதம் (Tamil Month)", f"{p.tamil_month_ta} ({p.tamil_month_en}) — Day ~{p.tamil_day_approx}"),
        ("அயனம் (Ayanam)", f"{p.ayanam_ta} ({p.ayanam_en})"),
        ("ருது (Ruthu)", f"{p.ruthu_ta} ({p.ruthu_en})"),
        ("பட்சம் (Paksham)", f"{p.paksham_ta} ({p.paksham_en})"),
        ("திதி (Thithi)", f"{p.thithi_ta} ({p.thithi_en}) — {p.thithi_end_time}"),
        ("நட்சத்திரம் / பாதம்", f"{p.nakshatra_ta} ({p.nakshatra_en}) · பாதம் {p.pada} — {p.nakshatra_end_time}"),
        ("யோகம் (Yogam)", f"{p.yogam_ta} ({p.yogam_en}) — {p.yogam_end_time}"),
        ("கரணம் (Karanam)", f"{p.karanam_ta} ({p.karanam_en}) — {p.karanam_end_time}"),
        ("சூரிய உதயம் (Sunrise)", p.sunrise),
        ("சூரிய அஸ்தமனம் (Sunset)", p.sunset),
    ]
    st.dataframe(
        [{"விவரம் / Field": k, "மதிப்பு / Value": v} for k, v in rows],
        use_container_width=True,
        hide_index=True,
    )


def _render_dasa_block(st, chart: ChartResult, title: str) -> None:
    st.markdown(f"### {title}")
    d = chart.dasa
    if not d:
        st.info("Dasa computation requires Moon longitude from this system.")
        return

    c1, c2, c3 = st.columns(3)
    c1.metric("ஜன்ம நட்சத்திரம்", f"{d.birth_nakshatra_ta} (பாதம் {d.pada})")
    c2.metric("தசை இருப்பு (Birth Balance)", d.balance_text_ta)
    c3.metric("நடப்பு தசை / புத்தி", f"{d.current_mahadasa or '—'} / {d.current_bhukti or '—'}")

    for m in d.mahadasas:
        with st.expander(
            f"{m.lord_ta} ({m.lord_en}) மகா தசை — {m.start_date} → {m.end_date} ({m.years:.2f} yrs)",
            expanded=False,
        ):
            b_rows = [
                {
                    "புத்தி அதிபதி (Bhukti Lord)": f"{b.lord_ta} ({b.lord_en})",
                    "தொடக்கம் (Start)": b.start_date,
                    "முடிவு (End)": b.end_date,
                    "காலம் (Years)": f"{b.years:.3f}",
                }
                for b in m.bhuktis
            ]
            st.dataframe(b_rows, use_container_width=True, hide_index=True)


def _compute_both(
    birth: BirthDetails,
    ayanamsa_label: str,
    use_true_node: bool,
) -> tuple[ChartResult, ChartResult]:
    thiru_engine = ThirukanithaEngine()
    vakya_engine = VakyaEngine()
    thiru = thiru_engine.calculate(birth, ayanamsa_label=ayanamsa_label, use_true_node=use_true_node)
    vakya = vakya_engine.calculate(birth)
    return thiru, vakya


def _render_transit_planet_card(
    st,
    label_ta: str,
    label_en: str,
    state: TransitPlanetState,
    lang: str,
) -> None:
    st.markdown(f"#### {label_ta if lang == 'ta' else label_en}")
    pos = state.position
    if not pos or pos.rasi_index is None:
        st.warning("Position unavailable for this engine on the selected date.")
        return

    motion = "வக்ரம் (R)" if pos.retrograde else "நேர் கதி (D)"
    c1, c2, c3 = st.columns(3)
    c1.metric("கோச்சார ராசி / Rasi", f"{pos.rasi_ta} ({pos.rasi_en})")
    c2.metric("பாகை / Degree", pos.deg_dms)
    c3.metric("கதி / Motion", motion)

    c4, c5, c6 = st.columns(3)
    c4.metric("நட்சத்திரம் / பாதம்", f"{pos.nakshatra_ta} ({pos.pada})")
    c5.metric(
        "ஜென்ம ராசியிலிருந்து",
        f"{state.house_from_janma_rasi}-ம் இடம்" if state.house_from_janma_rasi else "—",
    )
    c6.metric(
        "ஜென்ம லக்னத்திலிருந்து",
        f"{state.house_from_janma_lagna}-ம் பாவம்" if state.house_from_janma_lagna else "—",
    )

    if state.timeline_available:
        st.caption(
            f"📅 ராசி சஞ்சாரம் (Rasi Entry → Exit): `{state.rasi_entry_date or '—'}` → `{state.rasi_exit_date or '—'}`"
        )
        if state.retrograde_windows:
            rw_txt = "; ".join(
                f"{w.start_date} ({w.start_dms}) → {w.end_date} ({w.end_dms})"
                for w in state.retrograde_windows
            )
            st.caption(f"🔄 வக்ர காலம் (Retrograde Window ±180d): {rw_txt}")
    elif state.timeline_note:
        st.info(f"ℹ️ {state.timeline_note}")


def _render_transit_impact_tables(st, analysis: TransitAnalysisResult, lang: str) -> None:
    st.markdown("##### 1. பார்வை பெறும் ஜென்ம பாவங்கள் / Natal Houses Receiving Aspects")
    house_rows = []
    for h in analysis.saturn_house_aspects + analysis.jupiter_house_aspects:
        tags = []
        if h.hits_janma_lagna:
            tags.append("லக்னம் (Lagna)")
        if h.hits_janma_rasi:
            tags.append("ஜென்ம ராசி (Janma Rasi)")
        house_rows.append(
            {
                "கோச்சார கிரகம் / Planet": f"{h.transit_planet_ta} ({h.transit_planet_en})",
                "பார்வை / Aspect": f"{h.aspect_number}-ம் பார்வை",
                "பார்க்கும் ராசி / Target Rasi": f"{h.target_rasi_ta} ({h.target_rasi_en})",
                "லக்ன பாவம் / Natal House": f"{h.house_from_lagna}. {h.bhava_name_ta}"
                if h.house_from_lagna
                else "—",
                "ராசியிலிருந்து / From Moon": f"{h.house_from_janma_rasi}-ம் இடம்"
                if h.house_from_janma_rasi
                else "—",
                "சிறப்பு இலக்கு / Anchor Hit": ", ".join(tags) if tags else "—",
            }
        )
    if house_rows:
        st.dataframe(house_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No house aspect targets under selected convention.")

    st.markdown("##### 2. பார்வை பெறும் ஜென்ம கிரகங்கள் / Natal Planets Receiving Aspects")
    planet_rows = [
        {
            "கோச்சார கிரகம் / Transit": f"{p.transit_planet_ta} ({p.aspect_number}-ம் பார்வை)",
            "பார்க்கும் ராசி / Rasi": f"{p.target_rasi_ta} ({p.target_rasi_en})",
            "ஜென்ம கிரகம் / Natal Planet": f"{p.natal_planet_ta} ({p.natal_planet_en})",
            "ஜென்ம பாவம் / Natal House": f"{p.natal_house_from_lagna}-ம் பாவம்"
            if p.natal_house_from_lagna
            else "—",
        }
        for p in (analysis.saturn_planet_aspects + analysis.jupiter_planet_aspects)
    ]
    if planet_rows:
        st.dataframe(planet_rows, use_container_width=True, hide_index=True)
    else:
        st.info(
            "பார்வை பெறும் ஜென்ம கிரகங்கள் எதுவும் இல்லை."
            if lang == "ta"
            else "No natal planets occupy the aspected Rasis."
        )

    joint = [c for c in analysis.combined_impacts if c.saturn_aspects and c.jupiter_aspects]
    if joint:
        joint_txt = ", ".join(
            f"{c.rasi_ta} ({c.house_from_lagna}-ம் பாவம்: சனி {c.saturn_aspects} + குரு {c.jupiter_aspects})"
            for c in joint
        )
        st.success(f"✨ இரு பார்வை (Double Transit / Joint Saturn + Jupiter Aspect): {joint_txt}")


def _format_tob_12h_parts(tob_raw: str, current_ampm: str = "AM") -> tuple[str, str]:
    import re

    s = str(tob_raw or "").strip()
    ap = current_ampm.strip().upper() if current_ampm and str(current_ampm).strip().upper() in ("AM", "PM") else "AM"
    m_ap = re.search(r"(AM|PM)\s*$", s, flags=re.IGNORECASE)
    if m_ap:
        ap = m_ap.group(1).upper()
    core = re.sub(r"\s*(AM|PM)\s*$", "", s, flags=re.IGNORECASE).strip()

    if ":" not in core and core.isdigit():
        if len(core) == 3:
            core = f"0{core[0]}:{core[1:3]}:00"
        elif len(core) == 4:
            core = f"{core[0:2]}:{core[2:4]}:00"
        elif len(core) == 6:
            core = f"{core[0:2]}:{core[2:4]}:{core[4:6]}"

    parts = core.split(":")
    if len(parts) not in (2, 3):
        return s, ap
    try:
        h = int(parts[0])
        m = int(parts[1])
        sec = int(parts[2]) if len(parts) == 3 and parts[2] != "" else 0
    except ValueError:
        return s, ap
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= sec <= 59):
        return s, ap

    if h == 0:
        h12, ap = 12, "AM"
    elif h >= 13:
        h12, ap = h - 12, "PM"
    else:
        h12 = h
    return f"{h12:02d}:{m:02d}:{sec:02d}", ap


def _format_birth_time_12h_str(tob_24h: str) -> str:
    h12_hms, ap = _format_tob_12h_parts(tob_24h, "AM")
    try:
        h = int(tob_24h.split(":")[0])
        if h == 12:
            ap = "PM"
    except Exception:
        pass
    return f"{h12_hms} {ap}"


def _normalize_dob_tob(dob_raw: str, tob_raw: str, ampm_raw: Optional[str] = None) -> tuple[str, str]:
    import re

    dob_s = dob_raw.strip()
    if "/" in dob_s:
        parts = dob_s.split("/")
        if len(parts) != 3:
            raise ValueError(f"Invalid date: {dob_raw}")
        if len(parts[2]) != 4:
            raise ValueError(f"Invalid date: {dob_raw}")
        # D/M/YYYY or DD/MM/YYYY -> YYYY-MM-DD
        dob_s = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"

    try:
        datetime.strptime(dob_s, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Invalid date: {dob_raw}") from None

    s = str(tob_raw or "").strip()
    m_ap = re.search(r"(AM|PM)\s*$", s, flags=re.IGNORECASE)
    ampm = m_ap.group(1).upper() if m_ap else (str(ampm_raw).strip().upper() if ampm_raw else "")
    if ampm not in ("AM", "PM"):
        ampm = ""
    core = re.sub(r"\s*(AM|PM)\s*$", "", s, flags=re.IGNORECASE).strip()

    if ":" not in core and core.isdigit():
        if len(core) == 3:
            core = f"0{core[0]}:{core[1:3]}:00"
        elif len(core) == 4:
            core = f"{core[0:2]}:{core[2:4]}:00"
        elif len(core) == 6:
            core = f"{core[0:2]}:{core[2:4]}:{core[4:6]}"

    parts_t = core.split(":")
    if len(parts_t) not in (2, 3):
        raise ValueError(f"Invalid time: {tob_raw}")
    if len(parts_t) == 3 and parts_t[2] == "":
        raise ValueError(f"Invalid time: {tob_raw}")
    if any(not part.isdigit() for part in parts_t):
        raise ValueError(f"Invalid time: {tob_raw}")

    h = int(parts_t[0])
    m = int(parts_t[1])
    sec = int(parts_t[2]) if len(parts_t) == 3 else 0
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= sec <= 59):
        raise ValueError(f"Invalid time: {tob_raw}")
    if ampm and 1 <= h <= 12:
        if ampm == "AM":
            h = 0 if h == 12 else h
        else:
            h = 12 if h == 12 else h + 12
    tob_s = f"{h:02d}:{m:02d}:{sec:02d}"
    return dob_s, tob_s


def _format_dob_dmy(dob_iso: str) -> str:
    try:
        parts = dob_iso.split("-")
        if len(parts) == 3:
            return f"{int(parts[2])}/{int(parts[1])}/{parts[0]}"
    except Exception:
        pass
    return dob_iso


def _format_dob_dmy_padded(dob_iso: str) -> str:
    try:
        parts = dob_iso.split("-")
        if len(parts) == 3:
            return f"{int(parts[2]):02d}/{int(parts[1]):02d}/{parts[0]}"
    except Exception:
        pass
    return dob_iso


def _hms24_to_12h_ampm(tob_hms: str) -> tuple[str, str]:
    try:
        h = int(str(tob_hms).split(":")[0])
        ap = "AM" if h < 12 else "PM"
    except Exception:
        ap = "AM"
    return _format_tob_12h_parts(tob_hms, ap)


_GREG_MONTHS_TA = (
    "",
    "ஜனவரி",
    "பிப்ரவரி",
    "மார்ச்",
    "ஏப்ரல்",
    "மே",
    "ஜூன்",
    "ஜூலை",
    "ஆகஸ்ட்",
    "செப்டம்பர்",
    "அக்டோபர்",
    "நவம்பர்",
    "டிசம்பர்",
)
_WEEKDAYS_TA = (
    "திங்கள்",
    "செவ்வாய்",
    "புதன்",
    "வியாழன்",
    "வெள்ளி",
    "சனி",
    "ஞாயிறு",
)


def _format_dob_ta(dob_iso: str) -> tuple[str, str]:
    try:
        d = date.fromisoformat(dob_iso)
        return f"{d.day:02d} {_GREG_MONTHS_TA[d.month]} {d.year}", _WEEKDAYS_TA[d.weekday()]
    except Exception:
        return dob_iso, ""


def _format_time_ta(tob_24h: str) -> str:
    try:
        pts = [int(x) for x in str(tob_24h).split(":")[:2]]
        h, m = pts[0], pts[1]
        ap_ta = "முற்பகல்" if h < 12 else "பிற்பகல்"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {ap_ta}"
    except Exception:
        return str(tob_24h)


def _to_tamil_ampm(txt: str) -> str:
    return (
        str(txt or "")
        .replace(" AM", " மு.ப")
        .replace(" PM", " பி.ப")
    )


@lru_cache(maxsize=1)
def _load_logo_data_uri() -> str:
    logo_path = ROOT_DIR / "assets" / "narasimmar_logo.jpg"
    if logo_path.exists():
        b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    return ""


def _gopuram_silhouette_svg() -> str:
    return (
        '<svg class="np-gopuram-bg" viewBox="0 0 260 220" aria-hidden="true" fill="currentColor">'
        '<path d="M125 6h10l2 14h10l3 16h12l4 18h14l4 20h16l5 24h18l8 122H31l8-122h18l5-24h16l4-20h14l4-18h12l3-16h10l2-14z" opacity="0.22"/>'
        '<path d="M114 36h32v14h-32zm-14 32h60v16h-60zm-16 34h92v18h-92zm-18 38h128v22H66zm-16 42h160v38H50z" opacity="0.16"/>'
        '<rect x="112" y="164" width="36" height="56" rx="18" opacity="0.35"/>'
        "</svg>"
    )


def _lotus_divider_html() -> str:
    return (
        '<div class="np-lotus-div" aria-hidden="true">'
        '<span class="np-lotus-line"></span>'
        '<svg width="20" height="14" viewBox="0 0 24 16" fill="currentColor">'
        '<path d="M12 1c-1.8 3.2-2.6 6.2-2.2 9.2C10.5 11.4 11.2 12 12 12s1.5-.6 2.2-1.8c.4-3-.4-6-2.2-9.2z"/>'
        '<path d="M8.6 10.6C7 7.6 4.7 5.6 2 4.6c.4 3.4 2.1 6.1 5.2 7.4 1 .4 1.8.2 1.4-1.4zm6.8 0c1.6-3 3.9-5 6.6-6-.4 3.4-2.1 6.1-5.2 7.4-1 .4-1.8.2-1.4-1.4z"/>'
        '<path d="M5 13.5c2.2 1 4.6 1.5 7 1.5s4.8-.5 7-1.5c-2.2-.3-4.6-.2-7 .2-2.4-.4-4.8-.5-7-.2z"/>'
        "</svg>"
        '<span class="np-lotus-line"></span>'
        "</div>"
    )


def _detect_default_place_for_request(st) -> PlaceRecord:
    try:
        qp = getattr(st, "query_params", {})
        qlat = qp.get("geo_lat")
        qlon = qp.get("geo_lon")
        if qlat and qlon:
            return find_nearest_place(float(qlat), float(qlon))
    except Exception:
        pass

    try:
        ctx = getattr(st, "context", None)
        headers = {str(k).lower(): str(v) for k, v in (getattr(ctx, "headers", None) or {}).items()}
        ae_ll = headers.get("x-appengine-citylatlong", "").strip()
        if "," in ae_ll:
            p0, p1 = ae_ll.split(",", 1)
            return find_nearest_place(float(p0.strip()), float(p1.strip()))
        if headers.get("cf-iplatitude") and headers.get("cf-iplongitude"):
            return find_nearest_place(float(headers["cf-iplatitude"]), float(headers["cf-iplongitude"]))
        if headers.get("x-vercel-ip-latitude") and headers.get("x-vercel-ip-longitude"):
            return find_nearest_place(float(headers["x-vercel-ip-latitude"]), float(headers["x-vercel-ip-longitude"]))
        tz_ctx = str(getattr(ctx, "timezone", "") or "").strip()
        if tz_ctx:
            return find_default_place_for_timezone(tz_ctx)
    except Exception:
        pass

    return PLACES_CATALOG[0]


def _warm_places_index(st) -> None:
    @st.cache_resource(show_spinner="இடங்கள் தரவுத்தளம் தயாராகிறது... / Loading global places index...")
    def _extract_once() -> str:
        from geo.places import _ensure_places_db_path

        p = _ensure_places_db_path()
        return str(p) if p else ""

    _extract_once()


def _search_places_for_box(query: str) -> list[tuple[str, dict]]:
    q = str(query or "").strip()
    if len(q) < 3:
        return []
    hits = search_places(q, limit=5)
    return [
        (
            f"{format_place_suggestion(p)} ({format_ics_coord(p.latitude, True)}, {format_ics_coord(p.longitude, False)})",
            {
                "place": format_place_label(p),
                "country": p.country,
                "state": p.state,
                "district": p.district,
                "birthplace": p.birthplace,
                "latitude": p.latitude,
                "longitude": p.longitude,
                "timezone_name": p.timezone_name,
                "std_offset_hours": p.std_offset_hours,
            },
        )
        for p in hits
    ]


def main() -> None:
    import streamlit as st  # type: ignore

    st.set_page_config(
        page_title="Narasimmar Panjangam",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    _warm_places_index(st)

    if "np_theme" not in st.session_state:
        st.session_state["np_theme"] = "dark"
    cur_theme = st.session_state["np_theme"]
    is_dark = cur_theme == "dark"

    theme_vars = (
        """
        --np-bg: radial-gradient(ellipse at 78% 0%, rgba(217, 155, 56, 0.16) 0%, #0E1B33 48%, #091222 100%);
        --np-bg-solid: #0B1528;
        --np-hero-bg: linear-gradient(135deg, rgba(20, 36, 66, 0.94) 0%, rgba(12, 24, 46, 0.96) 65%, rgba(44, 34, 24, 0.65) 100%);
        --np-card: rgba(18, 33, 60, 0.90);
        --np-card-soft: rgba(25, 43, 76, 0.78);
        --np-border: rgba(226, 182, 89, 0.25);
        --np-brand: #F2C96B;
        --np-gold: #E5B552;
        --np-text: #F6EFE2;
        --np-muted: #C5B9A5;
        --np-btn-pri-bg: linear-gradient(135deg, #E6B752 0%, #C78A26 100%);
        --np-btn-pri-text: #0B1528;
        --np-btn-sec-bg: rgba(20, 36, 65, 0.92);
        --np-btn-sec-text: #F6EFE2;
        --np-input-bg: #0E1C33;
        --np-shadow: 0 14px 32px rgba(0, 0, 0, 0.45);
        --np-tile-1: linear-gradient(155deg, rgba(28, 42, 68, 0.92), rgba(20, 32, 54, 0.92));
        --np-tile-2: linear-gradient(155deg, rgba(35, 36, 62, 0.92), rgba(21, 32, 54, 0.92));
        --np-tile-3: linear-gradient(155deg, rgba(22, 42, 68, 0.92), rgba(16, 30, 52, 0.92));
        """
        if is_dark
        else """
        --np-bg: radial-gradient(ellipse at 78% 0%, rgba(251, 211, 141, 0.34) 0%, #FAF2E3 45%, #F4E9D6 100%);
        --np-bg-solid: #FBF5E9;
        --np-hero-bg: linear-gradient(135deg, rgba(255, 251, 243, 0.96) 0%, rgba(252, 242, 224, 0.92) 60%, rgba(246, 225, 188, 0.84) 100%);
        --np-card: rgba(255, 252, 246, 0.94);
        --np-card-soft: rgba(250, 240, 222, 0.72);
        --np-border: rgba(139, 58, 28, 0.16);
        --np-brand: #6D1D14;
        --np-gold: #C88A2B;
        --np-text: #241714;
        --np-muted: #6C574D;
        --np-btn-pri-bg: linear-gradient(135deg, #8D2A15 0%, #6D1D14 100%);
        --np-btn-pri-text: #FFFFFF;
        --np-btn-sec-bg: rgba(255, 253, 249, 0.96);
        --np-btn-sec-text: #5B1D12;
        --np-input-bg: #FFFFFF;
        --np-shadow: 0 10px 26px rgba(109, 29, 20, 0.08);
        --np-tile-1: linear-gradient(155deg, #FFFBF2, #FDF0DA);
        --np-tile-2: linear-gradient(155deg, #FFF7F5, #FCEBE6);
        --np-tile-3: linear-gradient(155deg, #F6F9FE, #EAF1FC);
        """
    )

    st.markdown(
        f"""<style>
        :root {{
            {theme_vars}
        }}
        header[data-testid="stHeader"],
        [data-testid="stToolbar"],
        [data-testid="stDecoration"],
        [data-testid="stStatusWidget"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"],
        section[data-testid="stSidebar"],
        #MainMenu {{
            display: none !important;
            visibility: hidden !important;
            height: 0 !important;
        }}
        .stApp,
        [data-testid="stAppViewContainer"],
        .main {{
            background: var(--np-bg) !important;
            background-color: var(--np-bg-solid) !important;
            color: var(--np-text) !important;
        }}
        .main .block-container,
        [data-testid="stMainBlockContainer"] {{
            padding-top: 0.7rem !important;
            max-width: 1280px !important;
        }}
        h1, h2, h3, h4, .stMarkdown h1, .stMarkdown h2, .stMarkdown h3, .stMarkdown h4 {{
            color: var(--np-brand) !important;
        }}
        p, span, label, .stMarkdown p, [data-testid="stCaptionContainer"] {{
            color: var(--np-text);
        }}
        [data-testid="stCaptionContainer"], .stCaption {{
            color: var(--np-muted) !important;
        }}
        [data-testid="stVerticalBlockBorderWrapper"] {{
            background: var(--np-card) !important;
            border: 1px solid var(--np-border) !important;
            border-radius: 18px !important;
            box-shadow: var(--np-shadow) !important;
        }}
        .stButton > button[kind="primary"] {{
            background: var(--np-btn-pri-bg) !important;
            color: var(--np-btn-pri-text) !important;
            border: 1px solid var(--np-gold) !important;
            border-radius: 12px !important;
            font-weight: 700 !important;
            min-height: 44px !important;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12) !important;
        }}
        .stButton > button[kind="primary"] p,
        .stButton > button[kind="primary"] span,
        .stButton > button[kind="primary"] div {{
            color: var(--np-btn-pri-text) !important;
        }}
        .stButton > button[kind="secondary"] {{
            background: var(--np-btn-sec-bg) !important;
            color: var(--np-btn-sec-text) !important;
            border: 1px solid var(--np-border) !important;
            border-radius: 12px !important;
            font-weight: 600 !important;
            min-height: 44px !important;
        }}
        .stButton > button[kind="secondary"]:hover {{
            border-color: var(--np-gold) !important;
        }}
        input, textarea, [data-baseweb="input"] > div, [data-baseweb="select"] > div {{
            background-color: var(--np-input-bg) !important;
            color: var(--np-text) !important;
            border-color: var(--np-border) !important;
        }}
        .st-key-ics_location_row,
        .st-key-goc_location_row,
        .st-key-cal_location_row {{
            width: 100% !important;
            max-width: 100% !important;
            margin-top: 12px;
        }}
        .np-field-label {{
            color: var(--np-text);
            font-size: 0.92rem;
            font-weight: 600;
            line-height: 1.35;
            margin: 0 0 8px;
        }}
        input::placeholder {{
            color: var(--np-muted) !important;
        }}
        [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        [data-testid="stSelectbox"] [data-baseweb="select"] ul,
        [data-testid="stSelectbox"] [role="listbox"] {{
            background: var(--np-input-bg) !important;
            color: var(--np-text) !important;
        }}
        [data-testid="stSelectbox"] [role="option"] {{
            background: var(--np-input-bg) !important;
            color: var(--np-text) !important;
        }}
        [data-testid="stSelectbox"] [role="option"]:hover,
        [data-testid="stSelectbox"] [aria-selected="true"] {{
            background: var(--np-card-soft) !important;
            color: var(--np-brand) !important;
        }}

        /* Sacred Brand Banner (Desktop & Mobile) */
        .st-key-np_hero_wrap,
        .st-key-np_hero_wrap > [data-testid="stVerticalBlock"] {{
            position: relative !important;
            gap: 0 !important;
        }}
        .st-key-np_theme_toggle {{
            position: absolute !important;
            top: 12px !important;
            right: 12px !important;
            width: auto !important;
            min-width: 0 !important;
            margin: 0 !important;
            z-index: 30 !important;
        }}
        .st-key-np_theme_toggle .stButton {{
            width: auto !important;
        }}
        .st-key-np_theme_toggle .stButton > button {{
            width: 38px !important;
            min-width: 38px !important;
            max-width: 38px !important;
            height: 38px !important;
            min-height: 38px !important;
            padding: 0 !important;
            border-radius: 9999px !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            font-size: 1.02rem !important;
            line-height: 1 !important;
            background: var(--np-card-soft) !important;
            color: var(--np-brand) !important;
            border: 1px solid var(--np-border) !important;
            box-shadow: 0 3px 10px rgba(0, 0, 0, 0.14) !important;
            backdrop-filter: blur(8px) !important;
        }}
        .st-key-np_theme_toggle .stButton > button:hover {{
            border-color: var(--np-gold) !important;
            transform: scale(1.04);
        }}
        .np-hero-banner {{
            position: relative;
            overflow: hidden;
            background: var(--np-hero-bg);
            border: 1px solid var(--np-border);
            border-radius: 20px;
            padding: 14px 58px 14px 20px;
            margin-bottom: 12px;
            box-shadow: var(--np-shadow);
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
        }}
        .np-hero-left {{
            position: relative;
            z-index: 2;
            display: flex;
            align-items: center;
            gap: 14px;
            min-width: 0;
        }}
        .np-logo-ring {{
            width: 68px;
            height: 68px;
            border-radius: 50%;
            padding: 2.5px;
            background: linear-gradient(135deg, #F3D17F, #C88A2B, #9A6314);
            box-shadow: 0 6px 18px rgba(200, 138, 43, 0.28);
            flex-shrink: 0;
        }}
        .np-logo-img {{
            width: 100%;
            height: 100%;
            border-radius: 50%;
            object-fit: cover;
            object-position: center 20%;
            display: block;
            background: #241714;
        }}
        .np-brand-copy {{
            display: flex;
            flex-direction: column;
            min-width: 0;
        }}
        .np-main-title {{
            margin: 0 !important;
            padding: 0 !important;
            color: var(--np-brand) !important;
            font-weight: 800 !important;
            font-size: clamp(1.22rem, 4.4vw, 2.05rem) !important;
            line-height: 1.18 !important;
            letter-spacing: -0.01em !important;
        }}
        .np-brand-tag {{
            font-size: 0.78rem;
            font-weight: 600;
            color: var(--np-muted);
            letter-spacing: 0.04em;
            margin-top: 2px;
        }}
        .np-lotus-div {{
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--np-gold);
            margin-top: 4px;
            max-width: 240px;
        }}
        .np-lotus-line {{
            flex: 1;
            height: 1px;
            background: linear-gradient(90deg, transparent, var(--np-gold), transparent);
        }}
        .np-gopuram-bg {{
            position: absolute;
            right: 12px;
            bottom: -6px;
            width: 170px;
            height: 124px;
            color: var(--np-gold);
            pointer-events: none;
            z-index: 1;
        }}

        /* Home Summary & Sacred Mantra Split */
        .np-glance-wrap {{
            display: grid;
            grid-template-columns: minmax(0, 1fr) 230px;
            gap: 14px;
            align-items: stretch;
            margin-bottom: 14px;
        }}
        .np-glance-card {{
            background: var(--np-card);
            border: 1px solid var(--np-border);
            border-radius: 20px;
            padding: 16px 18px;
            box-shadow: var(--np-shadow);
            backdrop-filter: blur(8px);
        }}
        .np-glance-head {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 8px;
            padding-bottom: 10px;
            margin-bottom: 12px;
            border-bottom: 1px solid var(--np-border);
        }}
        .np-glance-title {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            font-size: 1.08rem;
            font-weight: 800;
            color: var(--np-brand);
        }}
        .np-glance-place {{
            font-size: 0.82rem;
            font-weight: 600;
            color: var(--np-muted);
        }}
        .np-glance-rows {{
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 10px;
        }}
        .np-glance-item {{
            background: var(--np-card-soft);
            border: 1px solid var(--np-border);
            border-radius: 14px;
            padding: 10px 12px;
            display: flex;
            align-items: flex-start;
            gap: 10px;
            min-width: 0;
        }}
        .np-glance-ico {{
            width: 28px;
            height: 28px;
            border-radius: 8px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            color: var(--np-gold);
            flex-shrink: 0;
            margin-top: 1px;
        }}
        .np-glance-k {{
            font-size: 0.76rem;
            font-weight: 700;
            color: var(--np-brand);
            line-height: 1.25;
        }}
        .np-glance-v {{
            font-size: 0.84rem;
            font-weight: 600;
            color: var(--np-text);
            line-height: 1.35;
            margin-top: 2px;
        }}
        .np-glance-sub {{
            font-size: 0.75rem;
            color: var(--np-muted);
            margin-top: 2px;
        }}
        .np-glance-dual-foot {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 10px;
            margin-top: 10px;
            padding-top: 10px;
            border-top: 1px solid var(--np-border);
            font-size: 0.8rem;
            color: var(--np-muted);
        }}
        .np-mantra-card {{
            background: var(--np-card);
            border: 1px solid var(--np-border);
            border-radius: 20px;
            padding: 16px 14px;
            box-shadow: var(--np-shadow);
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            gap: 6px;
        }}
        .np-mantra-text {{
            font-size: 1.02rem;
            font-weight: 800;
            color: var(--np-brand);
            line-height: 1.38;
        }}

        .main h1, [data-testid="stAppViewContainer"] h1 {{
            font-size: clamp(1.22rem, 4.4vw, 2.05rem) !important;
            line-height: 1.2 !important;
        }}
        .main h2, [data-testid="stAppViewContainer"] h2 {{
            font-size: clamp(1.05rem, 4.0vw, 1.55rem) !important;
            line-height: 1.25 !important;
        }}
        .main h3, [data-testid="stAppViewContainer"] h3 {{
            font-size: clamp(0.96rem, 3.6vw, 1.25rem) !important;
            line-height: 1.3 !important;
        }}
        .st-key-ics_ampm_control {{
            width: 112px !important;
            max-width: 112px !important;
        }}
        .st-key-ics_ampm_control [role="radiogroup"] {{
            width: 112px !important;
            max-width: 112px !important;
            min-height: 46px;
            padding: 3px;
            border: 1px solid var(--np-border);
            border-radius: 10px;
            background: var(--np-card-soft);
            box-sizing: border-box;
        }}
        .st-key-ics_ampm_control [role="radiogroup"] > button {{
            width: 52px !important;
            min-width: 52px !important;
            max-width: 52px !important;
            min-height: 38px !important;
            white-space: nowrap;
            font-weight: 700;
            border: 0 !important;
            border-radius: 7px !important;
            background: transparent !important;
            color: var(--np-muted) !important;
            box-shadow: none !important;
        }}
        .st-key-ics_ampm_control [role="radiogroup"] > button[role="radio"][aria-checked="true"],
        .st-key-ics_ampm_control [role="radiogroup"] > button[role="radio"][data-selected="true"] {{
            background: var(--np-btn-pri-bg) !important;
            background-image: var(--np-btn-pri-bg) !important;
            color: var(--np-btn-pri-text) !important;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18) !important;
        }}
        .st-key-goc_ampm_control [role="radiogroup"] {{
            width: 112px !important;
            max-width: 112px !important;
            min-height: 46px;
            padding: 3px;
            border: 1px solid var(--np-border);
            border-radius: 10px;
            background: var(--np-card-soft);
            box-sizing: border-box;
        }}
        .st-key-goc_ampm_control [role="radiogroup"] > button {{
            width: 52px !important;
            min-width: 52px !important;
            max-width: 52px !important;
            min-height: 38px !important;
            white-space: nowrap;
            font-weight: 700;
            border: 0 !important;
            border-radius: 7px !important;
            background: transparent !important;
            color: var(--np-muted) !important;
            box-shadow: none !important;
        }}
        .st-key-goc_ampm_control [role="radiogroup"] > button[aria-checked="true"] {{
            background: var(--np-btn-pri-bg) !important;
            background-image: var(--np-btn-pri-bg) !important;
            color: var(--np-btn-pri-text) !important;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18) !important;
        }}
        .st-key-goc_ampm_control [role="radiogroup"] > button[aria-checked="false"] {{
            background: var(--np-card-soft) !important;
            color: var(--np-muted) !important;
        }}
        .st-key-goc_place_results,
        .st-key-ics_place_results {{
            max-height: 210px;
            overflow-y: auto;
            margin-top: 4px;
            padding: 4px;
            border: 1px solid var(--np-border) !important;
            border-radius: 10px;
            background: var(--np-input-bg) !important;
        }}
        .st-key-goc_place_results .stButton > button,
        .st-key-ics_place_results .stButton > button {{
            min-height: 38px !important;
            height: 38px !important;
            margin: 2px 0 !important;
            justify-content: flex-start !important;
            text-align: left !important;
            border-radius: 8px !important;
            background: var(--np-input-bg) !important;
            color: var(--np-text) !important;
            border: 1px solid transparent !important;
            box-shadow: none !important;
            font-size: 0.86rem !important;
        }}
        .st-key-goc_place_results .stButton > button:hover,
        .st-key-ics_place_results .stButton > button:hover {{
            background: var(--np-card-soft) !important;
            color: var(--np-brand) !important;
            border-color: var(--np-border) !important;
        }}
        .st-key-ics_ampm_control [role="radiogroup"] > button[role="radio"][aria-checked="false"] {{
            background: var(--np-card-soft) !important;
            color: var(--np-muted) !important;
        }}
        .st-key-ics_time_row [data-testid="stHorizontalBlock"],
        .st-key-goc_time_row [data-testid="stHorizontalBlock"],
        .st-key-cal_time_row [data-testid="stHorizontalBlock"] {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: flex-end !important;
            gap: 0.45rem !important;
        }}
        .st-key-ics_time_row [data-testid="stHorizontalBlock"] > div:first-child,
        .st-key-goc_time_row [data-testid="stHorizontalBlock"] > div:first-child,
        .st-key-cal_time_row [data-testid="stHorizontalBlock"] > div:first-child {{
            flex: 1 1 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }}
        .st-key-ics_time_row [data-testid="stHorizontalBlock"] > div:last-child {{
            flex: 0 0 112px !important;
            width: 112px !important;
            max-width: 112px !important;
            min-width: 112px !important;
        }}
        .st-key-goc_time_row [data-testid="stHorizontalBlock"] > div:last-child {{
            flex: 0 0 112px !important;
            width: 112px !important;
            max-width: 112px !important;
            min-width: 112px !important;
        }}
        .st-key-cal_time_row [data-testid="stHorizontalBlock"] > div:last-child {{
            flex: 0 0 auto !important;
            width: auto !important;
            min-width: 96px !important;
        }}
        /* Legacy screenshot accent #f42f7e is retained only for source compatibility; active UI uses theme tokens. */
        .np-tcal-sheet {{
            background: #ffffff;
            border: 2px solid var(--np-gold);
            box-shadow: inset 0 0 0 3px #ffffff, inset 0 0 0 4.5px var(--np-brand), 0 6px 20px rgba(17,24,39,0.08);
            border-radius: 10px;
            padding: 14px 14px 12px;
            color: #111827;
            margin-top: 8px;
            margin-bottom: 16px;
        }}
        .np-tcal-engine-hdr {{
            background: var(--np-brand);
            color: #ffffff;
            text-align: center;
            font-weight: 800;
            font-size: clamp(0.88rem, 2.5vw, 1.04rem);
            padding: 6px 10px;
            border-radius: 6px;
            margin-bottom: 10px;
            letter-spacing: 0.02em;
        }}
        .np-tcal-engine-hdr.vakya {{
            background: #1e3a8a;
        }}
        .np-tcal-hero {{
            display: flex;
            align-items: center;
            justify-content: center;
            gap: clamp(8px, 2.5vw, 22px);
            font-weight: 900;
            line-height: 1;
            font-variant-numeric: tabular-nums;
            margin: 2px 0 10px;
        }}
        .np-tcal-dd {{ color: var(--np-brand); font-size: clamp(2.4rem, 11vw, 4.6rem); }}
        .np-tcal-mm {{ color: #1d4ed8; font-size: clamp(2.4rem, 11vw, 4.6rem); }}
        .np-tcal-yy {{ color: #581c87; font-size: clamp(2.4rem, 11vw, 4.6rem); }}
        .np-tcal-sep {{ width: clamp(8px, 2vw, 16px); height: clamp(8px, 2vw, 16px); background: #0284c7; display: inline-block; }}
        .np-tcal-meta-lines {{
            text-align: center;
            color: #0f172a;
            font-size: clamp(0.82rem, 2.4vw, 0.96rem);
            font-weight: 600;
            line-height: 1.5;
            margin-bottom: 10px;
        }}
        .np-tcal-midstrip {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
            margin-bottom: 10px;
            border-top: 1.5px solid #cbd5e1;
            border-bottom: 1.5px solid #cbd5e1;
            padding: 8px 0;
        }}
        .np-tcal-tamilbox {{
            border: 1.5px solid var(--np-brand);
            border-radius: 6px;
            padding: 6px 8px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: #fff;
            gap: 6px;
        }}
        .np-tcal-tamil-ym {{ font-weight: 800; line-height: 1.3; font-size: clamp(0.78rem, 2.2vw, 0.95rem); }}
        .np-tcal-tamil-yr {{ color: #15803d; }}
        .np-tcal-tamil-mo {{ color: var(--np-brand); }}
        .np-tcal-tamil-day {{ color: var(--np-brand); font-weight: 900; font-size: clamp(1.6rem, 5.5vw, 2.5rem); line-height: 1; }}
        .np-tcal-daybox {{
            border: 1.5px solid #1e3a8a;
            border-radius: 6px;
            overflow: hidden;
            text-align: center;
            display: flex;
            flex-direction: column;
        }}
        .np-tcal-daytop {{ background: #fef08a; color: #047857; font-weight: 900; padding: 4px 6px; font-size: clamp(0.86rem, 2.5vw, 1.15rem); letter-spacing: 0.04em; }}
        .np-tcal-daybot {{ background: #eff6ff; color: #1e3a8a; font-weight: 900; padding: 5px 6px; font-size: clamp(0.95rem, 2.8vw, 1.28rem); flex: 1; display: flex; align-items: center; justify-content: center; }}
        .np-tcal-pirai-box {{
            border: 1.5px solid #0f766e;
            border-radius: 6px;
            padding: 6px 8px;
            text-align: center;
            display: flex;
            flex-direction: column;
            justify-content: center;
            gap: 4px;
            background: #f8fafc;
        }}
        .np-tcal-panch-line {{
            background: #fefce8;
            border: 1px solid #fde68a;
            border-radius: 6px;
            padding: 8px 10px;
            color: #1e3a8a;
            font-size: clamp(0.8rem, 2.3vw, 0.92rem);
            font-weight: 700;
            line-height: 1.55;
            margin-bottom: 10px;
        }}
        .np-tcal-bottom-grid {{
            display: grid;
            grid-template-columns: 1.45fr 1fr;
            gap: 10px;
            align-items: stretch;
        }}
        .np-tcal-tbl {{
            width: 100%;
            border-collapse: collapse;
            font-size: clamp(0.72rem, 2.0vw, 0.82rem);
            border: 1.5px solid #9ca3af;
        }}
        .np-tcal-tbl th {{
            background: #fef08a;
            color: #111827;
            font-weight: 800;
            padding: 6px 5px;
            border: 1px solid #9ca3af;
            text-align: center;
        }}
        .np-tcal-tbl td {{
            padding: 6px 6px;
            border: 1px solid #cbd5e1;
            vertical-align: middle;
            text-align: center;
            color: #111827;
        }}
        .np-tcal-kattam {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            grid-template-rows: repeat(4, minmax(46px, 1fr));
            border: 1.5px solid #ca8a04;
            background: #ca8a04;
            gap: 1px;
            height: 100%;
        }}
        .np-tcal-kcell {{
            background: #fefce8;
            padding: 3px 2px;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: center;
            align-content: center;
            text-align: center;
            gap: 2px 4px;
            font-weight: 800;
            color: #1e3a8a;
            font-size: clamp(0.68rem, 1.9vw, 0.82rem);
        }}
        .np-tcal-kcenter {{
            grid-column: 2 / 4;
            grid-row: 2 / 4;
            background: #ffffff;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: space-between;
            text-align: center;
            padding: 6px 4px;
            font-size: clamp(0.68rem, 1.9vw, 0.8rem);
            font-weight: 800;
            color: #1e3a8a;
        }}
        .np-tcal-foot {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-top: 8px;
            padding-top: 6px;
            border-top: 1px solid #e2e8f0;
            font-size: 0.78rem;
            font-weight: 700;
            color: #334155;
        }}
        @media (max-width: 1280px) {{
            .np-tcal-bottom-grid {{ grid-template-columns: 1fr; }}
            .np-glance-wrap {{ grid-template-columns: 1fr; }}
            .np-glance-rows {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
        }}
        @media (max-width: 768px) {{
            .main .block-container,
            [data-testid="stMainBlockContainer"] {{
                padding: 0.45rem 0.75rem 5rem !important;
            }}
            .np-hero-banner {{
                min-height: 148px;
                flex-direction: row;
                align-items: center;
                justify-content: center;
                text-align: center;
                padding: 12px 54px 12px 14px;
                margin-bottom: 8px;
                border-radius: 16px;
            }}
            .np-hero-left {{
                flex-direction: column;
                gap: 5px;
            }}
            .np-main-title {{
                font-size: 1.28rem !important;
                line-height: 1.2 !important;
            }}
            .np-brand-tag {{
                font-size: 0.72rem;
                line-height: 1.35;
            }}
            .np-logo-ring {{
                width: 58px;
                height: 58px;
            }}
            .np-lotus-div {{
                margin: 5px auto 0;
            }}
            .np-gopuram-bg {{
                opacity: 0.45;
                width: 130px;
                height: 96px;
            }}
            .st-key-np_nav_bar,
            .st-key-np_nav_bar > [data-testid="stVerticalBlock"] {{
                width: 100% !important;
                max-width: 100% !important;
            }}
            .st-key-np_nav_bar [data-testid="stHorizontalBlock"] {{
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                width: 100% !important;
                max-width: 100% !important;
                gap: 8px !important;
                margin: 0 !important;
            }}
            .st-key-np_nav_bar [data-testid="stHorizontalBlock"] > div {{
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
                flex: 1 1 100% !important;
            }}
            .st-key-np_nav_bar [data-testid="stHorizontalBlock"] > div:last-child {{
                grid-column: 1 / -1 !important;
            }}
            .st-key-np_nav_bar .stButton > button {{
                min-height: 44px !important;
                padding: 0.45rem 0.5rem !important;
                font-size: 0.82rem !important;
                border-radius: 12px !important;
            }}
            .st-key-goc_form [data-testid="stVerticalBlockBorderWrapper"] {{
                border-radius: 14px !important;
                padding: 4px 14px 18px !important;
            }}
            .st-key-goc_form [data-testid="stWidgetLabel"] {{
                margin-bottom: 8px !important;
            }}
            .st-key-goc_form input {{
                min-height: 46px !important;
            }}
            .st-key-goc_form [data-testid="stHorizontalBlock"] {{
                align-items: flex-end !important;
            }}
            .st-key-ics_form [data-testid="stVerticalBlockBorderWrapper"] {{
                border-radius: 14px !important;
                padding: 4px 14px 18px !important;
            }}
            .st-key-ics_row_top [data-testid="stHorizontalBlock"],
            .st-key-ics_row_bottom [data-testid="stHorizontalBlock"] {{
                display: grid !important;
                grid-template-columns: 1fr !important;
                gap: 16px !important;
            }}
            .st-key-ics_row_top [data-testid="stHorizontalBlock"] > div,
            .st-key-ics_row_bottom [data-testid="stHorizontalBlock"] > div {{
                width: 100% !important;
                flex: 1 1 100% !important;
                min-width: 0 !important;
            }}
            .st-key-ics_results [data-testid="stVerticalBlock"] {{
                margin-top: 8px !important;
                gap: 6px !important;
            }}
            .st-key-ics_form [data-testid="stWidgetLabel"] {{
                margin-bottom: 8px !important;
            }}
            .st-key-ics_form [data-testid="stButton"] {{
                margin-top: 8px !important;
            }}
            .st-key-ics_place_results {{
                max-height: 210px;
                overflow-y: auto;
                margin-top: 4px;
                padding: 4px;
                border: 1px solid var(--np-border) !important;
                border-radius: 10px;
                background: var(--np-input-bg) !important;
            }}
            .st-key-ics_place_results .stButton > button {{
                min-height: 38px !important;
                height: 38px !important;
                margin: 2px 0 !important;
                justify-content: flex-start !important;
                text-align: left !important;
                border-radius: 8px !important;
                background: var(--np-input-bg) !important;
                color: var(--np-text) !important;
                border: 1px solid transparent !important;
                box-shadow: none !important;
                font-size: 0.86rem !important;
            }}
            .st-key-ics_place_results .stButton > button:hover {{
                background: var(--np-card-soft) !important;
                color: var(--np-brand) !important;
                border-color: var(--np-border) !important;
            }}
            .st-key-ics_form input {{
                min-height: 46px !important;
            }}
            .st-key-ics_form [data-testid="stElementContainer"] {{
                margin-bottom: 2px !important;
            }}
            .st-key-np_tile_jathagam,
            .st-key-np_tile_gocharam,
            .st-key-np_tile_calendar {{
                width: 100% !important;
            }}
            .st-key-np_home_tiles [data-testid="stHorizontalBlock"] {{
                display: grid !important;
                grid-template-columns: 1fr !important;
                gap: 8px !important;
            }}
            .st-key-ics_time_row [data-testid="stHorizontalBlock"],
            .st-key-goc_time_row [data-testid="stHorizontalBlock"] {{
                grid-template-columns: minmax(0, 1fr) 112px !important;
                gap: 0.45rem !important;
            }}
            .st-key-ics_time_row [data-testid="stHorizontalBlock"] > div {{
                width: auto !important;
            }}
            .st-key-ics_time_row [data-testid="stHorizontalBlock"] > div:first-child,
            .st-key-goc_time_row [data-testid="stHorizontalBlock"] > div:first-child {{
                grid-column: 1 !important;
            }}
            .st-key-ics_time_row [data-testid="stHorizontalBlock"] > div:last-child,
            .st-key-goc_time_row [data-testid="stHorizontalBlock"] > div:last-child {{
                grid-column: 2 !important;
                min-width: 112px !important;
            }}
            .st-key-ics_ampm_control,
            .st-key-ics_ampm_control > [data-testid="stVerticalBlock"] {{
                width: 112px !important;
                max-width: 112px !important;
            }}
            [data-baseweb="select"] > div {{
                min-height: 46px !important;
                border-radius: 10px !important;
            }}
            .np-glance-wrap {{
                grid-template-columns: 1fr;
                gap: 12px;
            }}
            .np-glance-rows {{
                grid-template-columns: 1fr;
                gap: 0;
            }}
            .np-glance-item {{
                background: transparent;
                border: none;
                border-bottom: 1px solid var(--np-border);
                border-radius: 0;
                padding: 10px 2px;
            }}
            .np-glance-item:last-child {{
                border-bottom: none;
                padding-bottom: 2px;
            }}
            .np-glance-dual-foot {{
                grid-template-columns: 1fr;
                gap: 6px;
            }}
            .np-tcal-midstrip {{ grid-template-columns: 1fr; }}
            .np-tcal-bottom-grid {{ grid-template-columns: 1fr; }}
        }}
        </style>""",
        unsafe_allow_html=True,
    )

    st.session_state["main_menu_idx"] = 0
    lang = "ta"
    st.session_state["np_lang"] = lang

    logo_uri = _load_logo_data_uri()
    logo_html = (
        f'<div class="np-logo-ring"><img class="np-logo-img" src="{logo_uri}" alt="நரசிம்மர் பஞ்சாங்கம்" /></div>'
        if logo_uri
        else ""
    )

    with st.container(key="np_hero_wrap"):
        st.markdown(
            f'<div class="np-hero-banner">'
            f'<div class="np-hero-left">{logo_html}'
            f'<div class="np-brand-copy">'
            f'<h1 class="np-main-title">நரசிம்மர் பஞ்சாங்கம்</h1>'
            f'<div class="np-brand-tag">பாரம்பரியம் · பக்தி · ஜோதிட வழிகாட்டி</div>'
            f"{_lotus_divider_html()}"
            f"</div></div>"
            f"{_gopuram_silhouette_svg()}"
            f"</div>",
            unsafe_allow_html=True,
        )
        theme_icon = "☀️" if is_dark else "🌙"
        theme_tip = "பகல் ஒளிக்கு மாற்று" if is_dark else "இரவு ஒளிக்கு மாற்று"
        if st.button(theme_icon, key="np_theme_toggle", type="secondary", help=theme_tip):
            st.session_state["np_theme"] = "light" if is_dark else "dark"
            st.rerun()

    if "np_view" not in st.session_state:
        st.session_state["np_view"] = "home"

    with st.container(key="np_nav_bar"):
        nav_cols = st.columns(5)
        nav_specs = [
            ("home", "முகப்பு"),
            ("jathagam", "புதிய ஜாதகம்"),
            ("gocharam", "இன்றைய கோச்சாரம்"),
            ("calendar", "தமிழ் கேலண்டர்"),
            ("panchangam", "தினசரி பஞ்சாங்கம்"),
        ]
        for col_obj, (vk, v_lbl) in zip(nav_cols, nav_specs):
            if col_obj.button(
                v_lbl,
                type="primary" if st.session_state["np_view"] == vk else "secondary",
                use_container_width=True,
                key=f"np_btn_{vk}",
            ):
                if vk != "gocharam":
                    st.session_state.pop("goc_last_page_view", None)
                st.session_state["np_view"] = vk
                st.rerun()

    cur_view = st.session_state["np_view"]
    selected_idx = 0 if cur_view == "jathagam" else -1

    if "birth" not in st.session_state:
        default_place = PLACES_CATALOG[0]
        st.session_state["ics_name"] = ""
        st.session_state["ics_dob"] = "15/05/1995"
        st.session_state["ics_tob"] = "06:30:00"
        st.session_state["ics_ampm"] = "AM"
        st.session_state["ics_ampm_last"] = "AM"
        st.session_state["ics_place"] = format_place_label(default_place)
        st.session_state["ics_place_query"] = format_place_label(default_place)
        st.session_state["ics_lat"] = format_ics_coord(default_place.latitude, True)
        st.session_state["ics_lon"] = format_ics_coord(default_place.longitude, False)
        st.session_state["ics_utc"] = format_ics_offset(default_place.std_offset_hours)
        st.session_state["ics_dst"] = format_ics_offset(0.0)
        st.session_state["ics_tz"] = default_place.timezone_name
        st.session_state["birth"] = BirthDetails(
            name="",
            gender="",
            date_of_birth="1995-05-15",
            time_of_birth="06:30:00",
            country=default_place.country,
            state=default_place.state,
            district=default_place.district,
            birthplace=default_place.birthplace,
            latitude=default_place.latitude,
            longitude=default_place.longitude,
            timezone_name=default_place.timezone_name,
            utc_offset_hours=default_place.std_offset_hours,
            dst_hours=0.0,
        )
        st.session_state["ayanamsa"] = "Lahiri / Chitrapaksha"
        st.session_state["true_node"] = True
        thiru, vakya = _compute_both(
            st.session_state["birth"],
            st.session_state["ayanamsa"],
            st.session_state["true_node"],
        )
        st.session_state["thiru"] = thiru
        st.session_state["vakya"] = vakya

    active_birth: BirthDetails = st.session_state["birth"]
    thiru_chart: Optional[ChartResult] = st.session_state.get("thiru")
    vakya_chart: Optional[ChartResult] = st.session_state.get("vakya")

    def _active_ampm() -> str:
        val = st.session_state.get("ics_ampm")
        if val in ("AM", "PM"):
            return str(val)
        return str(st.session_state.get("ics_ampm_last") or "AM")

    def _apply_place_record(matched) -> None:
        st.session_state["ics_lat"] = format_ics_coord(matched.latitude, True)
        st.session_state["ics_lon"] = format_ics_coord(matched.longitude, False)
        st.session_state["ics_tz"] = matched.timezone_name
        try:
            norm_dob, norm_tob = _normalize_dob_tob(
                st.session_state.get("ics_dob", "15/05/1995"),
                st.session_state.get("ics_tob", "06:30:00"),
                _active_ampm(),
            )
            auto_std, auto_dst = compute_timezone_offsets(
                matched.timezone_name,
                norm_dob,
                norm_tob,
                matched.std_offset_hours,
            )
        except Exception:
            auto_std, auto_dst = matched.std_offset_hours, 0.0
        st.session_state["ics_utc"] = format_ics_offset(auto_std)
        st.session_state["ics_dst"] = format_ics_offset(auto_dst)

    def _on_ics_place_change() -> None:
        raw_q = str(st.session_state.get("ics_place_query", "")).strip()
        st.session_state["ics_place_hits"] = search_places(raw_q, limit=5) if len(raw_q) >= 3 else []

    def _on_ics_dt_change() -> None:
        tz = st.session_state.get("ics_tz", "").strip()
        if not tz:
            return
        try:
            norm_dob, norm_tob = _normalize_dob_tob(
                st.session_state.get("ics_dob", "15/05/1995"),
                st.session_state.get("ics_tob", "06:30:00"),
                _active_ampm(),
            )
            matched = find_place(st.session_state.get("ics_place", ""))
            fb_std = matched.std_offset_hours if matched else parse_ics_offset(st.session_state.get("ics_utc", "5.30.E"))
            auto_std, auto_dst = compute_timezone_offsets(tz, norm_dob, norm_tob, fb_std)
            st.session_state["ics_utc"] = format_ics_offset(auto_std)
            st.session_state["ics_dst"] = format_ics_offset(auto_dst)
        except Exception:
            pass

    def _on_ics_tob_change() -> None:
        raw = str(st.session_state.get("ics_tob", "")).strip()
        disp_12h, norm_ap = _format_tob_12h_parts(raw, _active_ampm())
        if disp_12h:
            st.session_state["ics_tob"] = disp_12h
            st.session_state["ics_ampm"] = norm_ap
            st.session_state["ics_ampm_last"] = norm_ap
        _on_ics_dt_change()

    def _on_ics_ampm_change() -> None:
        cur = st.session_state.get("ics_ampm")
        if cur not in ("AM", "PM"):
            st.session_state["ics_ampm"] = st.session_state.get("ics_ampm_last", "AM")
        else:
            st.session_state["ics_ampm_last"] = cur
        _on_ics_dt_change()

    def _on_pick_place_match() -> None:
        sel = st.session_state.get("ics_match_pick")
        if sel is not None:
            st.session_state["ics_place"] = format_place_label(sel)
            _apply_place_record(sel)
            st.session_state["ics_place_hits"] = []

    if selected_idx == 0:
        with st.container(border=True, key="ics_form"):
            with st.container(key="ics_row_top"):
                r1_c1, r1_c2, r1_c3 = st.columns(
                    [1.0, 0.85, 1.35],
                    gap="small",
                    vertical_alignment="bottom",
                )
            name = r1_c1.text_input("பெயர்", key="ics_name", placeholder="பெயர்")
            dob = r1_c2.text_input(
                "தேதி (D/M/YYYY)",
                key="ics_dob",
                placeholder="7/12/2026",
                on_change=_on_ics_dt_change,
            )
            with r1_c3:
                with st.container(key="ics_time_row"):
                    tob_col, ampm_col = st.columns([1.45, 1.0], gap="small", vertical_alignment="bottom")
                    tob = tob_col.text_input(
                        "நேரம் (hh:mm:ss)",
                        key="ics_tob",
                        placeholder="06:30:00",
                        on_change=_on_ics_tob_change,
                    )
                    with ampm_col:
                        with st.container(key="ics_ampm_control"):
                            if hasattr(st, "segmented_control"):
                                st.segmented_control(
                                    "AM / PM",
                                    options=["AM", "PM"],
                                    selection_mode="single",
                                    key="ics_ampm",
                                    label_visibility="collapsed",
                                    on_change=_on_ics_ampm_change,
                                )
                            else:
                                st.radio(
                                    "AM / PM",
                                    options=["AM", "PM"],
                                    horizontal=True,
                                    key="ics_ampm",
                                    label_visibility="collapsed",
                                    on_change=_on_ics_ampm_change,
                                )

            place_text = st.session_state.get("ics_place", format_place_label(PLACES_CATALOG[0]))
            try:
                from streamlit_searchbox import st_searchbox  # type: ignore

                default_opts = [
                    (
                        f"{format_place_suggestion(p)} ({format_ics_coord(p.latitude, True)}, {format_ics_coord(p.longitude, False)})",
                        {
                            "place": format_place_label(p),
                            "country": p.country,
                            "state": p.state,
                            "district": p.district,
                            "birthplace": p.birthplace,
                            "latitude": p.latitude,
                            "longitude": p.longitude,
                            "timezone_name": p.timezone_name,
                            "std_offset_hours": p.std_offset_hours,
                        },
                    )
                    for p in PLACES_CATALOG[:8]
                ]
                with st.container(key="ics_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    picked_dict = st_searchbox(
                        _search_places_for_box,
                        label="",
                        placeholder="இடத்தைத் தேடுங்கள்",
                        default_searchterm=place_text,
                        default_options=[],
                        debounce=180,
                        style_overrides={
                            "wrapper": {"width": "100%"},
                            "dropdown": {
                                "fill": "#F6EFE2" if is_dark else "#241714",
                                "width": 18,
                                "height": 18,
                                "rotate": True,
                            },
                            "searchbox": {
                                "control": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "borderColor": "#FFFFFF" if is_dark else "#6D1D14",
                                    "borderWidth": 1,
                                    "borderRadius": "8px",
                                    "height": "46px",
                                    "minHeight": "46px",
                                    "boxShadow": "none",
                                    "fontSize": "0.95rem",
                                },
                                "menuList": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "10px",
                                    "padding": "6px",
                                    "gap": "6px",
                                    "maxHeight": "210px",
                                    "boxShadow": "0 10px 24px rgba(0, 0, 0, 0.24)" if is_dark else "0 10px 24px rgba(109, 29, 20, 0.12)",
                                },
                                "input": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "placeholder": {"color": "#C5B9A5" if is_dark else "#6C574D", "fontSize": "0.95rem"},
                                "singleValue": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "option": {
                                    "color": "#F6EFE2" if is_dark else "#241714",
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "highlightColor": "#1B3260" if is_dark else "#FDF0DA",
                                    "padding": "9px 10px",
                                    "margin": "0 0 6px 0",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "8px",
                                    "minHeight": "44px",
                                },
                            }
                        },
                        key="ics_place_searchbox",
                    )
                if isinstance(picked_dict, dict):
                    if picked_dict != st.session_state.get("ics_last_picked_place"):
                        st.session_state["ics_last_picked_place"] = picked_dict
                        new_place = PlaceRecord(
                            country=str(picked_dict.get("country") or ""),
                            state=str(picked_dict.get("state") or ""),
                            district=str(picked_dict.get("district") or ""),
                            birthplace=str(picked_dict.get("birthplace") or "Chennai"),
                            latitude=float(picked_dict.get("latitude", 13.0827)),
                            longitude=float(picked_dict.get("longitude", 80.2707)),
                            timezone_name=str(picked_dict.get("timezone_name") or ""),
                            std_offset_hours=float(picked_dict.get("std_offset_hours", 5.5)),
                        )
                        st.session_state["ics_place"] = format_place_label(new_place)
                        _apply_place_record(new_place)
                        st.rerun()
            except ImportError:
                with st.container(key="ics_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    place_text = st.text_input(
                        "இடம்",
                        key="ics_place",
                        placeholder="உலக இடத்தைத் தேடுங்கள்",
                        on_change=_on_ics_place_change,
                    )

            with st.container(key="ics_row_bottom"):
                r2_c1, r2_c2, r2_c3, r2_c4 = st.columns(4)
            lat_str = r2_c1.text_input("அட்சாம்சம்", key="ics_lat", placeholder="43.42.N")
            lon_str = r2_c2.text_input("தீர்க்காம்சம்", key="ics_lon", placeholder="79.24.W")
            utc_str = r2_c3.text_input("பொதுநேரம்", key="ics_utc", placeholder="5.0.W")
            dst_str = r2_c4.text_input("நேரத்திருத்தம்", key="ics_dst", placeholder="0.0.E")

            submitted = st.button("ஜாதகம்" + " கணக்கிடு", type="primary", use_container_width=True)
            st.components.v1.html(
                """<script>
                (function() {
                  const doc = window.parent && window.parent.document;
                  if (!doc) return;
                  function attach() {
                    const dobEl = doc.querySelector('input[aria-label="தேதி (D/M/YYYY)"]');
                    const tobEl = doc.querySelector('input[aria-label="நேரம் (hh:mm:ss)"]');
                    if (dobEl && !dobEl.dataset.mobileSegBound) {
                      dobEl.dataset.mobileSegBound = "1";
                      dobEl.setAttribute("inputmode", "numeric");
                      dobEl.addEventListener("focus", () => setTimeout(() => { try { dobEl.select(); } catch (e) {} }, 0));
                      dobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = dobEl.value.replace(/\\D+/g, "").slice(0, 8);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + "/" + d.slice(2);
                        if (dobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(dobEl, fmt);
                          dobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                        if (d.length === 8 && tobEl) setTimeout(() => tobEl.focus(), 0);
                      });
                    }
                    if (tobEl && !tobEl.dataset.mobileSegBound) {
                      tobEl.dataset.mobileSegBound = "1";
                      tobEl.setAttribute("inputmode", "numeric");
                      tobEl.addEventListener("focus", () => setTimeout(() => { try { tobEl.select(); } catch (e) {} }, 0));
                      tobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = tobEl.value.replace(/\\D+/g, "").slice(0, 6);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + ":" + d.slice(2, 4) + ":" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + ":" + d.slice(2);
                        if (tobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(tobEl, fmt);
                          tobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                      });
                    }
                  }
                  attach();
                  setTimeout(attach, 250);
                })();
                </script>""",
                height=0,
            )

        if submitted:
            try:
                clean_dob, clean_tob = _normalize_dob_tob(dob, tob, _active_ampm())
                from datetime import datetime as _dt

                _dt.fromisoformat(f"{clean_dob}T{clean_tob}")
                city, country = parse_place_text(place_text)
                matched = find_place(place_text)
                tz_name = matched.timezone_name if matched else st.session_state.get("ics_tz", "")
                new_birth = BirthDetails(
                    name=name.strip(),
                    gender="",
                    date_of_birth=clean_dob,
                    time_of_birth=clean_tob,
                    country=country or (matched.country if matched else ""),
                    state=matched.state if matched else "",
                    district=matched.district if matched else city,
                    birthplace=city or "Chennai",
                    latitude=parse_ics_coord(lat_str, is_lat=True),
                    longitude=parse_ics_coord(lon_str, is_lat=False),
                    timezone_name=tz_name,
                    utc_offset_hours=parse_ics_offset(utc_str),
                    dst_hours=parse_ics_offset(dst_str),
                )
                spinner_msg = (
                    "திருக்கணிதம் & வாக்கியம் இரண்டும் கணக்கிடப்படுகின்றன..."
                    if lang == "ta"
                    else "Calculating Thirukanitha & Vakya Jathagams independently..."
                )
                with st.spinner(spinner_msg):
                    thiru_res, vakya_res = _compute_both(new_birth, "Lahiri / Chitrapaksha", True)

                st.session_state["birth"] = new_birth
                st.session_state["ayanamsa"] = "Lahiri / Chitrapaksha"
                st.session_state["true_node"] = True
                st.session_state["thiru"] = thiru_res
                st.session_state["vakya"] = vakya_res
                active_birth = new_birth
                thiru_chart = thiru_res
                vakya_chart = vakya_res
                st.success(
                    "திருக்கணிதம் மற்றும் வாக்கியம் இரண்டும் தனித்தனியாகக் கணக்கிடப்பட்டன (தரவுத்தளத்தில் சேமிக்கப்படவில்லை)."
                    if lang == "ta"
                    else "Computed Thirukanitha and Vakya charts independently in memory (nothing stored on server)."
                )
            except Exception as exc:
                st.error(f"தேதி, நேரம் அல்லது அட்ச/தீர்க்க விவரம் தவறாக உள்ளது (Use DD/MM/YYYY, HH:MM:SS, 43.42.N): {exc}")

        if thiru_chart and vakya_chart:
            with st.container(key="ics_results"):
                name_suffix = f" — {active_birth.name}" if active_birth.name.strip() else ""
                st.subheader(
                    f"கணக்கிடப்பட்ட ஜாதகங்கள்{name_suffix}"
                )
                place_disp = (
                    f"{active_birth.birthplace} , {active_birth.country}"
                    if active_birth.country
                    else active_birth.birthplace
                )
                st.caption(
                    f"📍 {place_disp} ({format_ics_coord(active_birth.latitude, True)} / {format_ics_coord(active_birth.longitude, False)}) | "
                    f"📅 {_format_dob_dmy(active_birth.date_of_birth)} ⏰ {_format_birth_time_12h_str(active_birth.time_of_birth)} | "
                    f"பொதுநேரம் {format_ics_offset(active_birth.utc_offset_hours)} | நேரத்திருத்தம் {format_ics_offset(active_birth.dst_hours)}"
                )

                _render_dual_patrika_section(st, active_birth, thiru_chart, vakya_chart, lang, key_prefix="home")

    elif cur_view == "home":
        home_place: PlaceRecord = st.session_state.get("goc_place_rec") or _detect_default_place_for_request(st)
        h_dob, h_tob, h_std, h_dst = now_in_timezone(home_place.timezone_name, home_place.std_offset_hours)
        today_goc = compute_gocharam_payload(
            _make_birth_for_place(
                h_dob,
                h_tob,
                place=home_place.birthplace,
                country=home_place.country,
                latitude=home_place.latitude,
                longitude=home_place.longitude,
                timezone_name=home_place.timezone_name,
                utc_offset_hours=h_std,
                dst_hours=h_dst,
            )
        )
        tp = today_goc["thirukanitha"]["panchangam"]
        vp = today_goc["vakya"]["panchangam"]
        primary_p = tp if tp.get("available") else vp
        dob_ta, weekday_ta = _format_dob_ta(h_dob)
        time_ta = _format_time_ta(h_tob)
        place_str = format_place_suggestion(home_place)

        cal_ico = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="17" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>'
        clk_ico = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/></svg>'
        sun_ico = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>'
        star_ico = '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3c-1.8 3.2-2.6 6.2-2.2 9.2.7 1.2 1.4 1.8 2.2 1.8s1.5-.6 2.2-1.8c.4-3-.4-6-2.2-9.2zm-3.4 9.6C7 9.6 4.7 7.6 2 6.6c.4 3.4 2.1 6.1 5.2 7.4 1 .4 1.8.2 1.4-1.4zm6.8 0c1.6-3 3.9-5 6.6-6-.4 3.4-2.1 6.1-5.2 7.4-1 .4-1.8.2-1.4-1.4zM5 17.5c2.2 1 4.6 1.5 7 1.5s4.8-.5 7-1.5c-2.2-.3-4.6-.2-7 .2-2.4-.4-4.8-.5-7-.2z"/></svg>'
        diya_ico = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3c1.6 2.2 2.2 4 1.3 5.5A2 2 0 0 1 12 9.5a2 2 0 0 1-1.3-1C9.8 7 10.4 5.2 12 3z"/><path d="M4 13c0 4 3.6 6.5 8 6.5s8-2.5 8-6.5H4z"/></svg>'

        thithi_disp = f"{primary_p.get('paksham_ta', '')} · {primary_p.get('thithi_ta', '—')}".strip(" ·")
        nak_disp = f"{primary_p.get('nakshatra_ta', '—')} (பாதம் {primary_p.get('pada', 1)})"
        yog_disp = str(primary_p.get("yogam_ta") or "—")

        thiru_line = (
            f"{tp['tamil_date_ta']} · ராகு: {_to_tamil_ampm(tp['rahukalam'])} · உதயம்: {_to_tamil_ampm(tp['sunrise'])}"
            if tp.get("available")
            else "திருக்கணிதம் (சூழலில் இயந்திரம் இல்லை — வாக்கியம் செயல்படுகிறது)"
        )
        vakya_line = f"{vp['tamil_date_ta']} · ராகு: {_to_tamil_ampm(vp['rahukalam'])} · உதயம்: {_to_tamil_ampm(vp['sunrise'])}"

        st.markdown(
            '<div class="np-glance-wrap">'
            '<div class="np-glance-card">'
            '<div class="np-glance-head">'
            f'<div class="np-glance-title">{cal_ico}<span>இன்றைய பஞ்சாங்க சுருக்கம்</span></div>'
            f'<div class="np-glance-place">{html.escape(place_str)}</div>'
            '</div>'
            '<div class="np-glance-rows">'
            f'<div class="np-glance-item"><span class="np-glance-ico" aria-hidden="true">{cal_ico}</span><div><div class="np-glance-k">{html.escape(dob_ta)}</div><div class="np-glance-sub">{html.escape(weekday_ta)}</div></div></div>'
            f'<div class="np-glance-item"><span class="np-glance-ico" aria-hidden="true">{clk_ico}</span><div><div class="np-glance-k">{html.escape(time_ta)}</div><div class="np-glance-sub">{html.escape(home_place.birthplace)}</div></div></div>'
            f'<div class="np-glance-item"><span class="np-glance-ico" aria-hidden="true">{sun_ico}</span><div><div class="np-glance-k">திதி</div><div class="np-glance-v">{html.escape(thithi_disp)}</div></div></div>'
            f'<div class="np-glance-item"><span class="np-glance-ico" aria-hidden="true">{star_ico}</span><div><div class="np-glance-k">நட்சத்திரம்</div><div class="np-glance-v">{html.escape(nak_disp)}</div></div></div>'
            f'<div class="np-glance-item"><span class="np-glance-ico" aria-hidden="true">{diya_ico}</span><div><div class="np-glance-k">யோகம்</div><div class="np-glance-v">{html.escape(yog_disp)}</div></div></div>'
            '</div>'
            '<div class="np-glance-dual-foot">'
            f'<div><strong>திருக்கணிதம்:</strong> {html.escape(thiru_line)}</div>'
            f'<div><strong>வாக்கியம்:</strong> {html.escape(vakya_line)}</div>'
            '</div>'
            '</div>'
            '<div class="np-mantra-card">'
            '<div class="np-mantra-text">“ஓம் நமோ<br/>நரசிம்ஹாய”</div>'
            f'{_lotus_divider_html()}'
            '</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    elif cur_view == "gocharam":
        st.subheader("இன்றைய கோச்சாரம் (திருக்கணிதம் & வாக்கியம்)" if lang == "ta" else "Today's Gocharam (Thirukanitham & Vaakiyam)")

        def _set_goc_now_for_place(p_rec: PlaceRecord, bump_sb: bool = False) -> None:
            d_iso, t_hms, std_h, dst_h = now_in_timezone(p_rec.timezone_name, p_rec.std_offset_hours)
            t_12h, t_ap = _hms24_to_12h_ampm(t_hms)
            st.session_state["goc_place_rec"] = p_rec
            place_display = (
                f"{format_place_suggestion(p_rec)} "
                f"({format_ics_coord(p_rec.latitude, True)}, {format_ics_coord(p_rec.longitude, False)})"
            )
            st.session_state["goc_place_display"] = place_display
            st.session_state["goc_place_query"] = place_display
            st.session_state["goc_dob"] = _format_dob_dmy_padded(d_iso)
            st.session_state["goc_tob"] = t_12h
            st.session_state["goc_ampm"] = t_ap
            st.session_state["goc_ampm_last"] = t_ap
            st.session_state["goc_utc"] = std_h
            st.session_state["goc_dst"] = dst_h
            if bump_sb:
                st.session_state["goc_sb_ver"] = int(st.session_state.get("goc_sb_ver", 0)) + 1

        if "goc_place_rec" not in st.session_state:
            _set_goc_now_for_place(_detect_default_place_for_request(st), bump_sb=False)
        elif st.session_state.get("goc_last_page_view") != "gocharam":
            _set_goc_now_for_place(st.session_state["goc_place_rec"], bump_sb=False)
        st.session_state["goc_last_page_view"] = "gocharam"

        def _active_goc_ampm() -> str:
            val = st.session_state.get("goc_ampm")
            if val in ("AM", "PM"):
                return str(val)
            return str(st.session_state.get("goc_ampm_last") or "AM")

        def _on_goc_tob_change() -> None:
            raw = str(st.session_state.get("goc_tob", "")).strip()
            disp_12h, norm_ap = _format_tob_12h_parts(raw, _active_goc_ampm())
            if disp_12h:
                st.session_state["goc_tob"] = disp_12h
                st.session_state["goc_ampm"] = norm_ap
                st.session_state["goc_ampm_last"] = norm_ap

        def _on_goc_place_change() -> None:
            raw_q = str(st.session_state.get("goc_place_query", "")).strip()
            st.session_state["goc_place_hits"] = search_places(raw_q, limit=5) if len(raw_q) >= 3 else []

        def _on_goc_ampm_change() -> None:
            cur = st.session_state.get("goc_ampm")
            if cur not in ("AM", "PM"):
                st.session_state["goc_ampm"] = st.session_state.get("goc_ampm_last", "AM")
            else:
                st.session_state["goc_ampm_last"] = cur

        active_goc_place: PlaceRecord = st.session_state["goc_place_rec"]
        with st.container(border=True, key="goc_form"):
            g_c1, g_c2 = st.columns([0.85, 1.35], gap="small", vertical_alignment="bottom")
            g_dob_raw = g_c1.text_input(
                "தேதி (D/M/YYYY)",
                key="goc_dob",
                placeholder="10/12/2026",
            )
            with g_c2:
                with st.container(key="goc_time_row"):
                    g_tob_col, g_ampm_col = st.columns([1.45, 1.0], gap="small", vertical_alignment="bottom")
                    g_tob_raw = g_tob_col.text_input(
                        "நேரம் (hh:mm:ss)",
                        key="goc_tob",
                        placeholder="11:37:06",
                        on_change=_on_goc_tob_change,
                    )
                    with g_ampm_col:
                        with st.container(key="goc_ampm_control"):
                            st.segmented_control(
                                "AM / PM",
                                options=["AM", "PM"],
                                selection_mode="single",
                                key="goc_ampm",
                                label_visibility="collapsed",
                                on_change=_on_goc_ampm_change,
                            )

            goc_sb_key = f"goc_place_searchbox_{int(st.session_state.get('goc_sb_ver', 0))}"
            try:
                from streamlit_searchbox import st_searchbox  # type: ignore

                goc_default_opts = [
                    (
                        f"{format_place_suggestion(p)} ({format_ics_coord(p.latitude, True)}, {format_ics_coord(p.longitude, False)})",
                        {
                            "place": format_place_label(p),
                            "country": p.country,
                            "state": p.state,
                            "district": p.district,
                            "birthplace": p.birthplace,
                            "latitude": p.latitude,
                            "longitude": p.longitude,
                            "timezone_name": p.timezone_name,
                            "std_offset_hours": p.std_offset_hours,
                        },
                    )
                    for p in PLACES_CATALOG[:8]
                ]
                with st.container(key="goc_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    goc_picked = st_searchbox(
                        _search_places_for_box,
                        label="",
                        placeholder="இடத்தைத் தேடுங்கள்",
                        default_searchterm=st.session_state.get("goc_place_display", ""),
                        default_options=[],
                        debounce=180,
                        style_overrides={
                            "wrapper": {"width": "100%"},
                            "dropdown": {
                                "fill": "#F6EFE2" if is_dark else "#241714",
                                "width": 18,
                                "height": 18,
                                "rotate": True,
                            },
                            "searchbox": {
                                "control": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "borderColor": "#FFFFFF" if is_dark else "#6D1D14",
                                    "borderWidth": 1,
                                    "borderRadius": "8px",
                                    "height": "46px",
                                    "minHeight": "46px",
                                    "boxShadow": "none",
                                    "fontSize": "0.95rem",
                                },
                                "menuList": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "10px",
                                    "padding": "6px",
                                    "gap": "6px",
                                    "maxHeight": "210px",
                                    "boxShadow": "0 10px 24px rgba(0, 0, 0, 0.24)" if is_dark else "0 10px 24px rgba(109, 29, 20, 0.12)",
                                },
                                "input": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "placeholder": {"color": "#C5B9A5" if is_dark else "#6C574D", "fontSize": "0.95rem"},
                                "singleValue": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "option": {
                                    "color": "#F6EFE2" if is_dark else "#241714",
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "highlightColor": "#1B3260" if is_dark else "#FDF0DA",
                                    "padding": "9px 10px",
                                    "margin": "0 0 6px 0",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "8px",
                                    "minHeight": "44px",
                                },
                            }
                        },
                        key=goc_sb_key,
                    )
                if isinstance(goc_picked, dict) and goc_picked != st.session_state.get("goc_last_picked_place"):
                    st.session_state["goc_last_picked_place"] = goc_picked
                    new_goc_place = PlaceRecord(
                        country=str(goc_picked.get("country") or ""),
                        state=str(goc_picked.get("state") or ""),
                        district=str(goc_picked.get("district") or ""),
                        birthplace=str(goc_picked.get("birthplace") or "Chennai"),
                        latitude=float(goc_picked.get("latitude", 13.0827)),
                        longitude=float(goc_picked.get("longitude", 80.2707)),
                        timezone_name=str(goc_picked.get("timezone_name") or ""),
                        std_offset_hours=float(goc_picked.get("std_offset_hours", 5.5)),
                    )
                    _set_goc_now_for_place(new_goc_place, bump_sb=False)
                    st.rerun()
            except ImportError:
                with st.container(key="goc_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    goc_place_txt = st.text_input(
                        "இடம்",
                        key="goc_place_display",
                        placeholder="உலக இடத்தைத் தேடுங்கள்",
                        label_visibility="collapsed",
                    )

            ga_c1, ga_c2, _ga_sp = st.columns([0.9, 1.1, 4.0])
            ga_c1.button("புதுப்பி", type="primary", key="goc_update_btn")
            if ga_c2.button("🕒 இப்போது", key="goc_now_btn"):
                _set_goc_now_for_place(active_goc_place, bump_sb=True)
                st.rerun()

            st.components.v1.html(
                """<script>
                (function() {
                  const doc = window.parent && window.parent.document;
                  if (!doc) return;
                  function attach() {
                    const dobEl = doc.querySelector('input[aria-label="தேதி (D/M/YYYY)"]');
                    const tobEl = doc.querySelector('input[aria-label="நேரம் (hh:mm:ss)"]');
                    if (dobEl && !dobEl.dataset.mobileSegBound) {
                      dobEl.dataset.mobileSegBound = "1";
                      dobEl.setAttribute("inputmode", "numeric");
                      dobEl.addEventListener("focus", () => setTimeout(() => { try { dobEl.select(); } catch (e) {} }, 0));
                      dobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = dobEl.value.replace(/\\D+/g, "").slice(0, 8);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + "/" + d.slice(2);
                        if (dobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(dobEl, fmt);
                          dobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                        if (d.length === 8 && tobEl) setTimeout(() => tobEl.focus(), 0);
                      });
                    }
                    if (tobEl && !tobEl.dataset.mobileSegBound) {
                      tobEl.dataset.mobileSegBound = "1";
                      tobEl.setAttribute("inputmode", "numeric");
                      tobEl.addEventListener("focus", () => setTimeout(() => { try { tobEl.select(); } catch (e) {} }, 0));
                      tobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = tobEl.value.replace(/\\D+/g, "").slice(0, 6);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + ":" + d.slice(2, 4) + ":" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + ":" + d.slice(2);
                        if (tobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(tobEl, fmt);
                          tobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                      });
                    }
                  }
                  attach();
                  setTimeout(attach, 250);
                })();
                </script>""",
                height=0,
            )

        try:
            g_iso_dob, g_hms_tob = _normalize_dob_tob(g_dob_raw, g_tob_raw, _active_goc_ampm())
            g_std_off, g_dst_off = compute_timezone_offsets(
                active_goc_place.timezone_name,
                g_iso_dob,
                g_hms_tob,
                active_goc_place.std_offset_hours,
            )
        except Exception:
            g_iso_dob, g_hms_tob, g_std_off, g_dst_off = now_in_timezone(
                active_goc_place.timezone_name,
                active_goc_place.std_offset_hours,
            )

        st.caption(
            f"📍 {format_place_suggestion(active_goc_place)} "
            f"({format_ics_coord(active_goc_place.latitude, True)}, {format_ics_coord(active_goc_place.longitude, False)})"
            f" | 📅 {_format_dob_dmy_padded(g_iso_dob)} ⏰ {_format_birth_time_12h_str(g_hms_tob)}"
            f" | {active_goc_place.timezone_name or 'UTC'} ({format_ics_offset(g_std_off)}, DST {format_ics_offset(g_dst_off)})"
        )
        goc = compute_gocharam_payload(
            _make_birth_for_place(
                g_iso_dob,
                g_hms_tob,
                place=active_goc_place.birthplace,
                country=active_goc_place.country,
                latitude=active_goc_place.latitude,
                longitude=active_goc_place.longitude,
                timezone_name=active_goc_place.timezone_name,
                utc_offset_hours=g_std_off,
                dst_hours=g_dst_off,
            )
        )

        def _render_gocharam_kattam_html(sys_obj: dict, sub_lbl: str) -> str:
            boxes = sys_obj.get("rasi_boxes", {})
            transits = sys_obj.get("month_transits", [])
            if transits:
                c_lines = [t["label_en"] if lang == "en" else t["label_ta"] for t in transits]
            else:
                p_info = sys_obj.get("panchangam", {})
                if p_info.get("tamil_month_ta") and p_info.get("tamil_day"):
                    c_lines = [
                        f"{p_info['tamil_month_en']} {p_info['tamil_day']}"
                        if lang == "en"
                        else f"{p_info['tamil_month_ta']} - {int(p_info['tamil_day']):02d}",
                        "No Rasi transit this month" if lang == "en" else "இம்மாத பெயர்ச்சி இல்லை",
                    ]
                else:
                    c_lines = ["Gocharam" if lang == "en" else "கோச்சாரம்"]
            center_html = "".join(f"<div>{html.escape(str(ln))}</div>" for ln in c_lines)
            layout = [11, 0, 1, 2, 10, None, None, 3, 9, None, None, 4, 8, 7, 6, 5]
            cells_html = ""
            center_done = False
            for r_idx in layout:
                if r_idx is None:
                    if not center_done:
                        cells_html += (
                            '<div style="grid-column:2/4;grid-row:2/4;background:#fff;'
                            'display:flex;flex-direction:column;align-items:center;justify-content:center;'
                            'text-align:center;padding:8px;font-weight:700;color:#1f2937;font-size:0.95rem;line-height:1.5;">'
                            f"{center_html}</div>"
                        )
                        center_done = True
                    continue
                items = boxes.get(r_idx) or boxes.get(str(r_idx)) or []
                txt = " ".join(html.escape(str(it["en"] if lang == "en" else it["ta"])) for it in items)
                cells_html += (
                    '<div style="background:#fff;padding:6px 4px;min-height:68px;display:flex;flex-wrap:wrap;'
                    'align-items:center;justify-content:center;align-content:center;text-align:center;'
                    'gap:4px 8px;font-weight:700;color:#1f2937;font-size:0.95rem;">'
                    f"{txt}</div>"
                )
            hdr = "Gocharam Kattam" if lang == "en" else "கோச்சார கட்டம்"
            card_bg = "#12213C" if is_dark else "#FFF"
            card_border = "#E5B552" if is_dark else "#C88A2B"
            header_bg = "#C88A2B" if is_dark else "#7C2D12"
            header_text = "#0B1528" if is_dark else "#FFFFFF"
            cell_bg = "#192B4C" if is_dark else "#FFFFFF"
            text_color = "#F6EFE2" if is_dark else "#1F2937"
            return (
                f'<div style="background:{card_bg};border:1px solid {card_border};border-radius:14px;overflow:hidden;'
                'box-shadow:0 4px 16px rgba(17,24,39,0.08);margin-bottom:14px;">'
                f'<div style="background:{header_bg};color:{header_text};text-align:center;padding:12px 16px;font-weight:700;font-size:1.15rem;">'
                f"{html.escape(hdr)}"
                f'<div style="font-size:0.78rem;font-weight:600;opacity:0.92;margin-top:2px;">{html.escape(sub_lbl)}</div>'
                "</div>"
                f'<div style="padding:14px;background:{card_bg};">'
                f'<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));grid-template-rows:repeat(4,minmax(68px,1fr));'
                f'border:1.5px solid {header_bg};background:{header_bg};gap:1.5px;max-width:440px;margin:0 auto;">'
                f"{cells_html}</div></div></div>"
            )

        def _render_gocharam_nak_table_html(sys_key: str, sub_lbl: str) -> str:
            hdr = "Planetary Nakshatra Positions" if lang == "en" else "கோச்சார கிரக & நட்சத்திர நிலை"
            col_p = "Planet" if lang == "en" else "கிரகம்"
            col_r = "Rasi" if lang == "en" else "ராசி"
            col_n = "Nakshatra" if lang == "en" else "நட்சத்திரம்"
            col_d = "Deg" if lang == "en" else "பாகை"
            rows_html = []
            for row in goc.get("planet_comparison", []):
                pos = row.get(sys_key)
                if not pos:
                    continue
                p_name = row["name_en"] if lang == "en" else row["name_ta"]
                ret = (" (R)" if lang == "en" else " (வ)") if pos.get("retrograde") else ""
                rasi = pos["rasi_en"] if lang == "en" else pos["rasi_ta"]
                nak = pos["nakshatra_en"] if lang == "en" else pos["nakshatra_ta"]
                pada = pos.get("pada", 1)
                deg = pos.get("deg_30", "")
                row_bg = "#fff7ed" if row.get("differs") else "#ffffff"
                rows_html.append(
                    f'<tr style="background:{row_bg};">'
                    f'<td style="padding:8px 10px;border-bottom:1px solid #f5e2ec;color:#1f2937;"><strong>{html.escape(p_name)}</strong>{html.escape(ret)}</td>'
                    f'<td style="padding:8px 10px;border-bottom:1px solid #f5e2ec;color:#1f2937;">{html.escape(rasi)}</td>'
                    f'<td style="padding:8px 10px;border-bottom:1px solid #f5e2ec;color:#1f2937;">{html.escape(nak)} - {pada}</td>'
                    f'<td style="padding:8px 10px;border-bottom:1px solid #f5e2ec;color:#4b5563;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;">{html.escape(deg)}</td>'
                    "</tr>"
                )
            card_bg = "#12213C" if is_dark else "#FFF"
            card_border = "#E5B552" if is_dark else "#C88A2B"
            header_bg = "#C88A2B" if is_dark else "#7C2D12"
            header_text = "#0B1528" if is_dark else "#FFFFFF"
            row_bg = "#192B4C" if is_dark else "#FFF7ED"
            text_color = "#F6EFE2" if is_dark else "#1F2937"
            return (
                f'<div style="background:{card_bg};border:1px solid {card_border};border-radius:14px;overflow:hidden;'
                'box-shadow:0 4px 16px rgba(17,24,39,0.08);margin-bottom:16px;">'
                f'<div style="background:{header_bg};color:{header_text};text-align:center;padding:12px 16px;font-weight:700;font-size:1.12rem;">'
                f"{html.escape(hdr)}"
                f'<div style="font-size:0.78rem;font-weight:600;opacity:0.92;margin-top:2px;">{html.escape(sub_lbl)}</div>'
                "</div>"
                f'<table style="width:100%;border-collapse:collapse;font-size:0.86rem;color:{text_color};background:{card_bg};">'
                f'<thead><tr style="background:{row_bg};color:{header_bg};border-bottom:1.5px solid {header_bg};">'
                f'<th style="text-align:left;padding:9px 10px;font-weight:700;">{col_p}</th>'
                f'<th style="text-align:left;padding:9px 10px;font-weight:700;">{col_r}</th>'
                f'<th style="text-align:left;padding:9px 10px;font-weight:700;">{col_n}</th>'
                f'<th style="text-align:right;padding:9px 10px;font-weight:700;">{col_d}</th>'
                "</tr></thead>"
                f'<tbody>{"".join(rows_html)}</tbody>'
                "</table></div>"
            )

        k_col1, k_col2 = st.columns(2)
        with k_col1:
            t_lbl = "Thirukanitham" if lang == "en" else "திருக்கணிதம்"
            if goc["thirukanitha"]["available"]:
                st.markdown(_render_gocharam_kattam_html(goc["thirukanitha"], t_lbl), unsafe_allow_html=True)
                st.markdown(_render_gocharam_nak_table_html("thirukanitha", t_lbl), unsafe_allow_html=True)
            else:
                st.info("திருக்கணித கோச்சார கட்டத்திற்கு pyswisseph தேவை.")
        with k_col2:
            v_lbl = "Vaakiyam" if lang == "en" else "வாக்கியம்"
            st.markdown(_render_gocharam_kattam_html(goc["vakya"], v_lbl), unsafe_allow_html=True)
            st.markdown(_render_gocharam_nak_table_html("vakya", v_lbl), unsafe_allow_html=True)

    elif cur_view == "calendar":
        st.subheader("தமிழ் கேலண்டர் (திருக்கணிதம் & வாக்கியம்)")

        def _set_cal_for_place(
            p_rec: PlaceRecord,
            iso_date_val: Optional[str] = None,
            hms_time_val: Optional[str] = None,
            bump_sb: bool = False,
        ) -> None:
            d_now, t_now, std_h, dst_h = now_in_timezone(p_rec.timezone_name, p_rec.std_offset_hours)
            d_iso = iso_date_val or d_now
            t_hms = hms_time_val or t_now
            try:
                std_h, dst_h = compute_timezone_offsets(p_rec.timezone_name, d_iso, t_hms, p_rec.std_offset_hours)
            except Exception:
                pass
            t_12h, t_ap = _hms24_to_12h_ampm(t_hms)
            st.session_state["cal_place_rec"] = p_rec
            st.session_state["cal_place_display"] = (
                f"{format_place_suggestion(p_rec)} "
                f"({format_ics_coord(p_rec.latitude, True)}, {format_ics_coord(p_rec.longitude, False)})"
            )
            st.session_state["cal_dob"] = _format_dob_dmy_padded(d_iso)
            st.session_state["cal_tob"] = t_12h
            st.session_state["cal_ampm"] = t_ap
            st.session_state["cal_ampm_last"] = t_ap
            st.session_state["cal_utc"] = std_h
            st.session_state["cal_dst"] = dst_h
            if bump_sb:
                st.session_state["cal_sb_ver"] = int(st.session_state.get("cal_sb_ver", 0)) + 1

        if "cal_place_rec" not in st.session_state:
            _set_cal_for_place(_detect_default_place_for_request(st), bump_sb=False)

        def _active_cal_ampm() -> str:
            val = st.session_state.get("cal_ampm")
            if val in ("AM", "PM"):
                return str(val)
            return str(st.session_state.get("cal_ampm_last") or "AM")

        def _on_cal_tob_change() -> None:
            raw = str(st.session_state.get("cal_tob", "")).strip()
            disp_12h, norm_ap = _format_tob_12h_parts(raw, _active_cal_ampm())
            if disp_12h:
                st.session_state["cal_tob"] = disp_12h
                st.session_state["cal_ampm"] = norm_ap
                st.session_state["cal_ampm_last"] = norm_ap

        def _on_cal_ampm_change() -> None:
            cur = st.session_state.get("cal_ampm")
            if cur not in ("AM", "PM"):
                st.session_state["cal_ampm"] = st.session_state.get("cal_ampm_last", "AM")
            else:
                st.session_state["cal_ampm_last"] = cur

        active_cal_place: PlaceRecord = st.session_state["cal_place_rec"]
        with st.container(border=True, key="cal_form"):
            c_c1, c_c2 = st.columns([0.85, 1.35], gap="small", vertical_alignment="bottom")
            c_dob_raw = c_c1.text_input("தேதி (D/M/YYYY)", key="cal_dob", placeholder="11/12/2026")
            with c_c2:
                with st.container(key="cal_time_row"):
                    c_tob_col, c_ampm_col = st.columns([1.45, 1.0], gap="small", vertical_alignment="bottom")
                    c_tob_raw = c_tob_col.text_input(
                        "நேரம் (hh:mm:ss)",
                        key="cal_tob",
                        placeholder="05:34:08",
                        on_change=_on_cal_tob_change,
                    )
                    with c_ampm_col:
                        with st.container(key="cal_ampm_control"):
                            st.segmented_control(
                                "AM / PM",
                                options=["AM", "PM"],
                                selection_mode="single",
                                key="cal_ampm",
                                label_visibility="collapsed",
                                on_change=_on_cal_ampm_change,
                            )

            cal_sb_key = f"cal_place_searchbox_{int(st.session_state.get('cal_sb_ver', 0))}"
            try:
                from streamlit_searchbox import st_searchbox  # type: ignore

                cal_default_opts = [
                    (
                        f"{format_place_suggestion(p)} ({format_ics_coord(p.latitude, True)}, {format_ics_coord(p.longitude, False)})",
                        {
                            "place": format_place_label(p),
                            "country": p.country,
                            "state": p.state,
                            "district": p.district,
                            "birthplace": p.birthplace,
                            "latitude": p.latitude,
                            "longitude": p.longitude,
                            "timezone_name": p.timezone_name,
                            "std_offset_hours": p.std_offset_hours,
                        },
                    )
                    for p in PLACES_CATALOG[:8]
                ]
                with st.container(key="cal_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    cal_picked = st_searchbox(
                        _search_places_for_box,
                        label="",
                        placeholder="இடத்தைத் தேடுங்கள்",
                        default_searchterm=st.session_state.get("cal_place_display", ""),
                        default_options=[],
                        debounce=180,
                        style_overrides={
                            "wrapper": {"width": "100%"},
                            "dropdown": {
                                "fill": "#F6EFE2" if is_dark else "#241714",
                                "width": 18,
                                "height": 18,
                                "rotate": True,
                            },
                            "searchbox": {
                                "control": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "borderColor": "#FFFFFF" if is_dark else "#6D1D14",
                                    "borderWidth": 1,
                                    "borderRadius": "8px",
                                    "height": "46px",
                                    "minHeight": "46px",
                                    "boxShadow": "none",
                                    "fontSize": "0.95rem",
                                },
                                "menuList": {
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "10px",
                                    "padding": "6px",
                                    "gap": "6px",
                                    "maxHeight": "210px",
                                    "boxShadow": "0 10px 24px rgba(0, 0, 0, 0.24)" if is_dark else "0 10px 24px rgba(109, 29, 20, 0.12)",
                                },
                                "input": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "placeholder": {"color": "#C5B9A5" if is_dark else "#6C574D", "fontSize": "0.95rem"},
                                "singleValue": {"color": "#F6EFE2" if is_dark else "#241714", "fontSize": "0.95rem"},
                                "option": {
                                    "color": "#F6EFE2" if is_dark else "#241714",
                                    "backgroundColor": "#0E1C33" if is_dark else "#FFFFFF",
                                    "highlightColor": "#1B3260" if is_dark else "#FDF0DA",
                                    "padding": "9px 10px",
                                    "margin": "0 0 6px 0",
                                    "border": "1px solid rgba(226, 182, 89, 0.25)" if is_dark else "1px solid rgba(139, 58, 28, 0.16)",
                                    "borderRadius": "8px",
                                    "minHeight": "44px",
                                },
                            }
                        },
                        key=cal_sb_key,
                    )
                if isinstance(cal_picked, dict) and cal_picked != st.session_state.get("cal_last_picked_place"):
                    st.session_state["cal_last_picked_place"] = cal_picked
                    new_cal_place = PlaceRecord(
                        country=str(cal_picked.get("country") or ""),
                        state=str(cal_picked.get("state") or ""),
                        district=str(cal_picked.get("district") or ""),
                        birthplace=str(cal_picked.get("birthplace") or "Chennai"),
                        latitude=float(cal_picked.get("latitude", 13.0827)),
                        longitude=float(cal_picked.get("longitude", 80.2707)),
                        timezone_name=str(cal_picked.get("timezone_name") or ""),
                        std_offset_hours=float(cal_picked.get("std_offset_hours", 5.5)),
                    )
                    _set_cal_for_place(new_cal_place, bump_sb=False)
                    st.rerun()
            except ImportError:
                with st.container(key="cal_location_row"):
                    st.markdown("<div class=\"np-field-label\">இடம்</div>", unsafe_allow_html=True)
                    cal_place_txt = st.text_input(
                        "இடம்",
                        key="cal_place_display",
                        placeholder="உலக இடத்தைத் தேடுங்கள்",
                        label_visibility="collapsed",
                    )
                matched_cal = find_place(str(cal_place_txt).split("(")[0].strip())
                if matched_cal and matched_cal != active_cal_place:
                    _set_cal_for_place(matched_cal, bump_sb=False)
                    active_cal_place = matched_cal

            try:
                cur_iso_dob, cur_hms_tob = _normalize_dob_tob(c_dob_raw, c_tob_raw, _active_cal_ampm())
            except Exception:
                cur_iso_dob, cur_hms_tob, _, _ = now_in_timezone(
                    active_cal_place.timezone_name,
                    active_cal_place.std_offset_hours,
                )

            st.button("புதுப்பி", type="primary", key="cal_update_btn")

            st.components.v1.html(
                """<script>
                (function() {
                  const doc = window.parent && window.parent.document;
                  if (!doc) return;
                  function attach() {
                    const dobEl = doc.querySelector('input[aria-label="தேதி (D/M/YYYY)"]');
                    const tobEl = doc.querySelector('input[aria-label="நேரம் (hh:mm:ss)"]');
                    if (dobEl && !dobEl.dataset.mobileSegBound) {
                      dobEl.dataset.mobileSegBound = "1";
                      dobEl.setAttribute("inputmode", "numeric");
                      dobEl.addEventListener("focus", () => setTimeout(() => { try { dobEl.select(); } catch (e) {} }, 0));
                      dobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = dobEl.value.replace(/\\D+/g, "").slice(0, 8);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + "/" + d.slice(2);
                        if (dobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(dobEl, fmt);
                          dobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                        if (d.length === 8 && tobEl) setTimeout(() => tobEl.focus(), 0);
                      });
                    }
                    if (tobEl && !tobEl.dataset.mobileSegBound) {
                      tobEl.dataset.mobileSegBound = "1";
                      tobEl.setAttribute("inputmode", "numeric");
                      tobEl.addEventListener("focus", () => setTimeout(() => { try { tobEl.select(); } catch (e) {} }, 0));
                      tobEl.addEventListener("input", (ev) => {
                        if (ev.inputType && ev.inputType.startsWith("delete")) return;
                        const d = tobEl.value.replace(/\\D+/g, "").slice(0, 6);
                        let fmt = d;
                        if (d.length > 4) fmt = d.slice(0, 2) + ":" + d.slice(2, 4) + ":" + d.slice(4);
                        else if (d.length >= 2) fmt = d.slice(0, 2) + ":" + d.slice(2);
                        if (tobEl.value !== fmt) {
                          const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                          setter.call(tobEl, fmt);
                          tobEl.dispatchEvent(new Event("input", { bubbles: true }));
                        }
                      });
                    }
                  }
                  attach();
                  setTimeout(attach, 250);
                })();
                </script>""",
                height=0,
            )

        c_std_off, c_dst_off = compute_timezone_offsets(
            active_cal_place.timezone_name,
            cur_iso_dob,
            cur_hms_tob,
            active_cal_place.std_offset_hours,
        )
        cal_birth = _make_birth_for_place(
            cur_iso_dob,
            cur_hms_tob,
            place=active_cal_place.birthplace,
            country=active_cal_place.country,
            latitude=active_cal_place.latitude,
            longitude=active_cal_place.longitude,
            timezone_name=active_cal_place.timezone_name,
            utc_offset_hours=c_std_off,
            dst_hours=c_dst_off,
        )
        st.caption(
            f"📍 {format_place_suggestion(active_cal_place)} "
            f"({format_ics_coord(active_cal_place.latitude, True)}, {format_ics_coord(active_cal_place.longitude, False)})"
            f" | 📅 {_format_dob_dmy_padded(cur_iso_dob)} ⏰ {_format_birth_time_12h_str(cur_hms_tob)}"
            f" | {active_cal_place.timezone_name or 'UTC'} ({format_ics_offset(c_std_off)}, DST {format_ics_offset(c_dst_off)})"
        )

        def _render_daily_sheet_html(daily_sheet: dict) -> str:
            hero = daily_sheet["hero"]
            tcard = daily_sheet["tamil_card"]
            hsum = daily_sheet["header_summary"]
            plines = daily_sheet["panchangam_lines"]
            tgrid = daily_sheet["timings_grid"]
            mchart = daily_sheet["mini_chart"]
            eng_key = str(daily_sheet.get("engine_key") or "thirukanitha")
            eng_label = str(daily_sheet.get("system_label_ta") or ("வாக்கியம்" if eng_key == "vakya" else "திருக்கணிதம்"))
            foot_title = str(daily_sheet.get("footer_title_ta") or "நரசிம்மர் பஞ்சாங்கம்")

            k_layout = [11, 0, 1, 2, 10, None, None, 3, 9, None, None, 4, 8, 7, 6, 5]
            k_boxes = mchart["rasi_boxes"]
            transits = mchart.get("month_transits", [])
            tr_html = "".join(f"<div>{html.escape(str(t['label_ta']))}</div>" for t in transits)
            if not tr_html:
                tr_html = f"<div>{html.escape(tcard['tamil_month_ta'])} - {int(tcard['tamil_day']):02d}</div>"
            pirai_footer = (
                f'<div style="color:#0f766e;border-top:1px solid #cbd5e1;padding-top:3px;width:100%;">'
                f'{html.escape(mchart["pirai_arrow"])} {html.escape(mchart["pirai_ta"])}<br/>'
                f'<span style="color:var(--np-brand);">திதி : {html.escape(mchart["thithi_ta"])}</span></div>'
            )
            k_cells = ""
            k_center_done = False
            for r_i in k_layout:
                if r_i is None:
                    if not k_center_done:
                        k_cells += f'<div class="np-tcal-kcenter"><div>{tr_html}</div>{pirai_footer}</div>'
                        k_center_done = True
                    continue
                items = k_boxes.get(r_i) or k_boxes.get(str(r_i)) or []
                p_txt = " ".join(html.escape(str(it["ta"])) for it in items)
                k_cells += f'<div class="np-tcal-kcell">{p_txt}</div>'

            vr_items = hsum.get("vratham_markers") or []
            vr_html = (
                " · ".join(f'{html.escape(v["sym"])} {html.escape(v["ta"])}' for v in vr_items)
                if vr_items
                else ""
            )
            vr_block = f'<div style="margin-top:4px;color:var(--np-brand);">விசேஷம் : {vr_html}</div>' if vr_html else ""
            hdr_cls = "np-tcal-engine-hdr vakya" if eng_key == "vakya" else "np-tcal-engine-hdr"

            return (
                '<div class="np-tcal-sheet">'
                f'<div class="{hdr_cls}">{html.escape(eng_label)}</div>'
                '<div class="np-tcal-hero">'
                f'<span class="np-tcal-dd">{html.escape(hero["day_dd"])}</span>'
                '<span class="np-tcal-sep"></span>'
                f'<span class="np-tcal-mm">{html.escape(hero["month_mm"])}</span>'
                '<span class="np-tcal-sep"></span>'
                f'<span class="np-tcal-yy">{html.escape(hero["year_yy"])}</span>'
                '</div>'
                '<div class="np-tcal-meta-lines">'
                f'<div>{html.escape(hsum["ayanam_ta"])}. {html.escape(hsum["vedic_ritu_ta"])} ({html.escape(hsum["tamil_ruthu_ta"])}). '
                f'{html.escape(hsum["solar_masa_ta"])}. {html.escape(hsum["paksham_ta"])}. சக {html.escape(str(hsum["saka_year"]))}</div>'
                f'<div>திதி : {html.escape(plines["thithi_line"])}</div>'
                f'<div>நட்சத்திரம் : {html.escape(plines["nakshatra_line"])}</div>'
                '</div>'
                '<div class="np-tcal-midstrip">'
                '<div class="np-tcal-tamilbox">'
                '<div class="np-tcal-tamil-ym">'
                f'<div class="np-tcal-tamil-yr">ஸ்ரீ {html.escape(tcard["tamil_year_ta"])}</div>'
                f'<div class="np-tcal-tamil-mo">{html.escape(tcard["tamil_month_ta"])}</div>'
                '</div>'
                f'<div class="np-tcal-tamil-day">{int(tcard["tamil_day"])}</div>'
                '</div>'
                '<div class="np-tcal-daybox">'
                f'<div class="np-tcal-daytop">{html.escape(hero["month_short_en"])} - {html.escape(hero["weekday_short_en"])}</div>'
                f'<div class="np-tcal-daybot">{html.escape(hero["weekday_ta"])}</div>'
                '</div>'
                '<div class="np-tcal-pirai-box">'
                f'<div style="color:#0f172a;font-weight:800;">{html.escape(hsum["pirai_ta"])}</div>'
                f'<div style="color:#1e3a8a;font-weight:900;font-variant-numeric:tabular-nums;">{int(hero["day_of_year"]):03d} / {int(hero["days_remaining"]):03d}</div>'
                '</div>'
                '</div>'
                '<div class="np-tcal-panch-line">'
                f'<div>நித்திய யோகம் : {html.escape(plines["nithya_yogam_line"])} · வார யோகம் : {html.escape(plines["vara_yogam_ta"])}</div>'
                f'<div>கரணம் : {html.escape(plines["karanam_line"])}</div>'
                f'{vr_block}'
                '</div>'
                '<div class="np-tcal-bottom-grid">'
                '<div style="overflow-x:auto;">'
                '<table class="np-tcal-tbl">'
                '<thead><tr>'
                '<th>நல்லநேரம்</th><th>கௌ.ந.நே.</th><th>இராகு</th><th>குளிகை</th><th>எமகண்டம்</th>'
                '</tr></thead>'
                '<tbody>'
                '<tr>'
                f'<td><strong>காலை:</strong> {html.escape(tgrid["nalla_neram_morning"])}</td>'
                f'<td><strong>பகல்:</strong> {html.escape(tgrid["gowri_morning"])}</td>'
                f'<td rowspan="2" style="font-weight:700;">{html.escape(tgrid["rahukalam"])}</td>'
                f'<td rowspan="2" style="font-weight:700;">{html.escape(tgrid["kuligai"])}</td>'
                f'<td rowspan="2" style="font-weight:700;">{html.escape(tgrid["yamagandam"])}</td>'
                '</tr>'
                '<tr>'
                f'<td><strong>மாலை:</strong> {html.escape(tgrid["nalla_neram_evening"])}</td>'
                f'<td><strong>மாலை:</strong> {html.escape(tgrid["gowri_evening"])}</td>'
                '</tr>'
                '<tr>'
                f'<td colspan="2" style="text-align:left;"><strong>சூலம் :</strong> <span style="color:#1d4ed8;">{html.escape(tgrid["shoolam_ta"])}</span><br/><strong>பரிகாரம் :</strong> <span style="color:var(--np-brand);">{html.escape(tgrid["pariharam_ta"])}</span></td>'
                f'<td colspan="2" style="text-align:left;color:#1e3a8a;"><strong>{html.escape(tgrid["udaya_lagna_rasi_ta"])} லக்கனம்</strong><br/>இருப்பு {html.escape(tgrid["lagna_iruppu_ta"])}</td>'
                f'<td style="color:var(--np-brand);font-weight:700;">சந்திராஷ்டமம்<br/><span style="color:#111827;">{html.escape(tgrid["chandrashtama_nak_ta"])}</span><br/><small>({html.escape(tgrid["chandrashtama_rasi_ta"])})</small></td>'
                '</tr>'
                '<tr>'
                f'<td colspan="2" style="text-align:left;"><strong>கரணம் :</strong> {html.escape(tgrid["karanam_summary_ta"])}</td>'
                f'<td colspan="3" style="text-align:left;"><strong>சூரிய உதயம் :</strong> {html.escape(tgrid["sunrise"])} · <strong>அஸ்தமனம் :</strong> {html.escape(tgrid["sunset"])}</td>'
                '</tr>'
                '</tbody></table></div>'
                f'<div><div class="np-tcal-kattam">{k_cells}</div></div>'
                '</div>'
                '<div class="np-tcal-foot">'
                f'<span>இன்று {int(hero["day_of_year"]):03d}</span>'
                f'<span>{html.escape(foot_title)}</span>'
                f'<span>இன்னும் {int(hero["days_remaining"]):03d}</span>'
                '</div>'
                '</div>'
            )

        dual_sheets = compute_dual_daily_calendar_sheets(cal_birth)
        c_tcal, c_vcal = st.columns(2)
        with c_tcal:
            t_sheet = dual_sheets["thirukanitha"]
            if not t_sheet["available"]:
                st.warning(
                    "திருக்கணித தமிழ் கேலண்டருக்கு pyswisseph தேவை. "
                    + (t_sheet["flags"][0]["message_ta"] if t_sheet.get("flags") else "")
                )
            else:
                st.markdown(_render_daily_sheet_html(t_sheet), unsafe_allow_html=True)
        with c_vcal:
            v_sheet = dual_sheets["vakya"]
            if not v_sheet["available"]:
                st.warning(
                    "வாக்கிய தமிழ் கேலண்டர் கிடைக்கவில்லை. "
                    + (v_sheet["flags"][0]["message_ta"] if v_sheet.get("flags") else "")
                )
            else:
                st.markdown(_render_daily_sheet_html(v_sheet), unsafe_allow_html=True)

    elif cur_view == "panchangam":
        today_d = date.today()
        cc1, cc2 = st.columns(2)
        c_year = int(cc1.number_input("வருடம்", min_value=1900, max_value=2100, value=today_d.year, key="np_pan_yr"))
        c_mon = int(cc2.number_input("மாதம்", min_value=1, max_value=12, value=today_d.month, key="np_pan_mo"))
        cal = compute_monthly_dual_calendar(c_year, c_mon)
        st.subheader(f"தினசரி பஞ்சாங்கம் ({_GREG_MONTHS_TA[c_mon]} {cal['year']} · {cal['tamil_months_ta']})")
        st.dataframe(
            [
                {
                    "தேதி": d["date"],
                    "கிழமை": d["vakya"]["weekday_ta"],
                    "திருக்கணிதம் (தமிழ் தேதி)": d["thirukanitha"]["tamil_date_ta"] if d["thirukanitha"]["available"] else "—",
                    "வாக்கியம் (தமிழ் தேதி)": d["vakya"]["tamil_date_ta"],
                    "திதி (வாக்கியம்)": d["vakya"]["thithi_ta"],
                    "நட்சத்திரம் (வாக்கியம்)": f"{d['vakya']['nakshatra_ta']} ({d['vakya']['pada']})",
                    "ராகு காலம்": d["vakya"]["rahukalam"],
                    "நல்ல நேரம்": d["vakya"]["nalla_neram"],
                    "விசேஷம்": ", ".join(m["ta"] for m in d["vakya"]["markers"]) or "—",
                }
                for d in cal["days"]
            ],
            use_container_width=True,
            hide_index=True,
        )

    elif selected_idx == 1 and thiru_chart:
        _render_single_chart_page(st, active_birth, thiru_chart, lang)

    elif selected_idx == 2 and vakya_chart:
        _render_single_chart_page(st, active_birth, vakya_chart, lang)

    elif selected_idx == 3 and thiru_chart and vakya_chart:
        st.header("4. திருக்கணிதம் vs வாக்கிய பஞ்சாங்கம் ஒப்பீடு / Side-by-Side Comparison")
        _render_dual_patrika_section(st, active_birth, thiru_chart, vakya_chart, lang, key_prefix="cmp")

        st.markdown("### வேறுபாடு அட்டவணை / Comparison Difference Table")
        diff_rows = compare_charts(thiru_chart, vakya_chart)
        table_data = [
            {
                "விவரம் / Field": f"{r.label_ta} ({r.label_en})",
                "திருக்கணிதம் (Thirukanitha)": r.thirukanitha_val,
                "வாக்கியம் (Vakya)": r.vakya_val,
                "வித்தியாசம் (Delta)": r.delta_deg_str,
                "குறிப்பு / Difference": ("⚠️ " + r.highlight_note) if r.has_difference and r.highlight_note else ("Differs" if r.has_difference else "Same"),
            }
            for r in diff_rows
        ]
        st.dataframe(table_data, use_container_width=True, hide_index=True)

    elif selected_idx == 4 and thiru_chart and vakya_chart:
        st.header("5. விம்ஷோத்தரி தசா புத்தி / Vimshottari Dasa & Bhukti")
        tab_t, tab_v = st.tabs(["திருக்கணிதம் (Thirukanitha)", "வாக்கியம் (Vakya)"])
        with tab_t:
            _render_dasa_block(st, thiru_chart, "திருக்கணித தசா புத்தி")
        with tab_v:
            _render_dasa_block(st, vakya_chart, "வாக்கிய தசா புத்தி")

    elif selected_idx == 5 and thiru_chart and vakya_chart:
        st.header("6. பஞ்சாங்க விவரங்கள் / Panchangam Details")
        col1, col2 = st.columns(2)
        with col1:
            _render_panchangam_block(st, thiru_chart, "திருக்கணித பஞ்சாங்கம் (Thirukanitha)")
        with col2:
            _render_panchangam_block(st, vakya_chart, "வாக்கிய பஞ்சாங்கம் (Vakya)")

    elif selected_idx == 6 and thiru_chart and vakya_chart:
        st.header("7. PDF & JSON பதிவிறக்கம் / Download Reports")
        try:
            with st.spinner("PDF அறிக்கைகள் உருவாக்கப்படுகின்றன... / Generating Unicode Tamil PDFs..."):
                col1, col2, col3 = st.columns(3)
                with col1:
                    pdf_t = generate_single_jathagam_pdf(active_birth, thiru_chart)
                    st.download_button(
                        "📄 திருக்கணித ஜாதகம் (PDF)",
                        data=pdf_t,
                        file_name=f"{active_birth.name}_thirukanitha.pdf",
                        mime="application/pdf",
                    )
                with col2:
                    pdf_v = generate_single_jathagam_pdf(active_birth, vakya_chart)
                    st.download_button(
                        "📄 வாக்கிய ஜாதகம் (PDF)",
                        data=pdf_v,
                        file_name=f"{active_birth.name}_vakya.pdf",
                        mime="application/pdf",
                    )
                with col3:
                    pdf_cmp = generate_comparison_pdf(active_birth, thiru_chart, vakya_chart)
                    st.download_button(
                        "📄 ஒப்பீட்டு அறிக்கை (Comparison PDF)",
                        data=pdf_cmp,
                        file_name=f"{active_birth.name}_comparison.pdf",
                        mime="application/pdf",
                    )
        except ImportError as exc:
            st.error(f"ReportLab is required for PDF generation (`pip install reportlab`). Details: {exc}")

        st.divider()
        export_json = json.dumps(
            {
                "birth": asdict(active_birth),
                "thirukanitha": asdict(thiru_chart),
                "vakya": asdict(vakya_chart),
                "comparison": [asdict(r) for r in compare_charts(thiru_chart, vakya_chart)],
            },
            default=lambda o: o.value if hasattr(o, "value") else str(o),
            ensure_ascii=False,
            indent=2,
        )
        st.download_button(
            "⬇️ Download Full Jathagam & Comparison (JSON)",
            data=export_json,
            file_name=f"{active_birth.name}_jathagam.json",
            mime="application/json",
        )

    elif selected_idx == 7 and thiru_chart and vakya_chart:
        st.header(
            "8. கோச்சார சனி & கோச்சார குரு பார்வை பகுப்பாய்வு"
            if lang == "ta"
            else "8. Transit Saturn & Jupiter Graha Drishti Analysis"
        )

        if "transit_date_val" not in st.session_state:
            st.session_state["transit_date_val"] = date.today()
        if "transit_aspect_mode" not in st.session_state:
            st.session_state["transit_aspect_mode"] = "both"

        # 1. Transit Date / Time & Convention Controls
        ctrl1, ctrl2, ctrl3, ctrl4 = st.columns([1.4, 1.0, 1.5, 1.3])
        with ctrl1:
            t_date_obj = st.date_input(
                "கோச்சாரத் தேதி / Transit Date (Past / Today / Future)",
                value=st.session_state["transit_date_val"],
                key="transit_date_input",
            )
            st.session_state["transit_date_val"] = t_date_obj
            q1, q2, q3 = st.columns(3)
            if q1.button("-1 Yr", use_container_width=True):
                st.session_state["transit_date_val"] = t_date_obj - timedelta(days=365)
                st.rerun()
            if q2.button("Today", use_container_width=True):
                st.session_state["transit_date_val"] = date.today()
                st.rerun()
            if q3.button("+1 Yr", use_container_width=True):
                st.session_state["transit_date_val"] = t_date_obj + timedelta(days=365)
                st.rerun()

        with ctrl2:
            t_time_str = st.text_input(
                "நேரம் / Transit Time (HH:MM:SS)",
                value="06:00:00",
            )

        with ctrl3:
            conv_keys = list(DEFAULT_PARASHARI_CONVENTIONS.keys())
            conv_key = st.selectbox(
                "பார்வை விதி / Aspect Convention",
                options=conv_keys,
                format_func=lambda k: (
                    DEFAULT_PARASHARI_CONVENTIONS[k].name_ta
                    if lang == "ta"
                    else DEFAULT_PARASHARI_CONVENTIONS[k].name
                ),
            )
            selected_conv = DEFAULT_PARASHARI_CONVENTIONS[conv_key]

        with ctrl4:
            engine_display = st.selectbox(
                "கணக்கீட்டுக் காட்சி / Engine View",
                options=["both", "thiru", "vakya"],
                format_func=lambda m: {
                    "both": "இரு முறைகளும் (Side-by-Side)" if lang == "ta" else "Side-by-Side (Both)",
                    "thiru": "திருக்கணிதம் (Thirukanitha)",
                    "vakya": "வாக்கியம் (Vakya)",
                }[m],
            )
            chart_view: ChartViewMode = st.selectbox(
                "கட்டக் காட்சி / Chart Layer",
                options=["natal_transit", "transit_only", "aspect_only"],
                format_func=lambda v: {
                    "natal_transit": "ஜென்ம + கோச்சாரம் (Natal + Transit Overlay)",
                    "transit_only": "கோச்சாரம் மட்டும் (Transit-Only)",
                    "aspect_only": "பார்வை இலக்குகள் மட்டும் (Aspect-Only)",
                }[v],
            )

        with st.expander("பார்வை கணக்கீட்டு விதிகள் / Parashari Graha Drishti Rules", expanded=False):
            st.write(f"- {selected_conv.description_ta}")
            st.write(f"- {EXPLANATION_GRAHA_VS_RASI_DRISHTI}")
            st.write("- Transit positions are computed strictly independently for Thirukanitha (Swiss Ephemeris) and Vakya (Sūrya Siddhānta) without mixing.")

        # 2. Compute both engines strictly independently
        t_date_iso = st.session_state["transit_date_val"].isoformat()
        ayanamsa_sel = st.session_state.get("ayanamsa", "Lahiri / Chitrapaksha")
        true_node_sel = st.session_state.get("true_node", True)

        with st.spinner("கோச்சார சனி & குரு பார்வைகள் கணக்கிடப்படுகின்றன... / Computing Transit Positions & Rasi Timelines..."):
            thiru_sat = compute_transit_saturn(
                active_birth, thiru_chart, t_date_iso, t_time_str.strip() or "06:00:00",
                ayanamsa_label=ayanamsa_sel, use_true_node=true_node_sel, compute_timeline=True,
            )
            thiru_jup = compute_transit_jupiter(
                active_birth, thiru_chart, t_date_iso, t_time_str.strip() or "06:00:00",
                ayanamsa_label=ayanamsa_sel, use_true_node=true_node_sel, compute_timeline=True,
            )
            thiru_analysis = analyze_transits_against_natal(
                thiru_chart, thiru_sat, thiru_jup, convention=selected_conv
            )

            vakya_sat = compute_transit_saturn(
                active_birth, vakya_chart, t_date_iso, t_time_str.strip() or "06:00:00",
                compute_timeline=True,
            )
            vakya_jup = compute_transit_jupiter(
                active_birth, vakya_chart, t_date_iso, t_time_str.strip() or "06:00:00",
                compute_timeline=True,
            )
            vakya_analysis = analyze_transits_against_natal(
                vakya_chart, vakya_sat, vakya_jup, convention=selected_conv
            )

        # 3. Interactive Chart Toggle Buttons
        st.markdown("### கோச்சார பார்வை கட்டம் / Interactive Transit Aspect Chart")
        b1, b2, b3, b4 = st.columns(4)
        cur_mode: AspectOverlayMode = st.session_state["transit_aspect_mode"]
        if b1.button(
            "கோ சனி பார்வை",
            type="primary" if cur_mode == "saturn" else "secondary",
            use_container_width=True,
        ):
            st.session_state["transit_aspect_mode"] = "saturn"
            st.rerun()
        if b2.button(
            "கோ குரு பார்வை",
            type="primary" if cur_mode == "jupiter" else "secondary",
            use_container_width=True,
        ):
            st.session_state["transit_aspect_mode"] = "jupiter"
            st.rerun()
        if b3.button(
            "சனி + குரு பார்வை",
            type="primary" if cur_mode == "both" else "secondary",
            use_container_width=True,
        ):
            st.session_state["transit_aspect_mode"] = "both"
            st.rerun()
        if b4.button(
            "அனைத்து பார்வைகளையும் நீக்கு",
            type="primary" if cur_mode == "none" else "secondary",
            use_container_width=True,
        ):
            st.session_state["transit_aspect_mode"] = "none"
            st.rerun()

        cur_mode = st.session_state["transit_aspect_mode"]

        if engine_display == "both":
            c_left, c_right = st.columns(2)
            with c_left:
                _render_verification_banners(st, thiru_chart, lang)
                st.markdown(
                    render_transit_south_indian_html(
                        thiru_chart,
                        thiru_analysis,
                        aspect_mode=cur_mode,
                        view_mode=chart_view,
                        title_ta="திருக்கணிதம் — கோச்சார பார்வை",
                        title_en="Thirukanitha Transit Aspects",
                    ),
                    unsafe_allow_html=True,
                )
            with c_right:
                _render_verification_banners(st, vakya_chart, lang)
                st.markdown(
                    render_transit_south_indian_html(
                        vakya_chart,
                        vakya_analysis,
                        aspect_mode=cur_mode,
                        view_mode=chart_view,
                        title_ta="வாக்கியம் — கோச்சார பார்வை",
                        title_en="Vakya Transit Aspects",
                    ),
                    unsafe_allow_html=True,
                )
        elif engine_display == "thiru":
            _render_verification_banners(st, thiru_chart, lang)
            st.markdown(
                render_transit_south_indian_html(
                    thiru_chart,
                    thiru_analysis,
                    aspect_mode=cur_mode,
                    view_mode=chart_view,
                    title_ta="திருக்கணிதம் — கோச்சார பார்வை",
                    title_en="Thirukanitha Transit Aspects",
                ),
                unsafe_allow_html=True,
            )
        else:
            _render_verification_banners(st, vakya_chart, lang)
            st.markdown(
                render_transit_south_indian_html(
                    vakya_chart,
                    vakya_analysis,
                    aspect_mode=cur_mode,
                    view_mode=chart_view,
                    title_ta="வாக்கியம் — கோச்சார பார்வை",
                    title_en="Vakya Transit Aspects",
                ),
                unsafe_allow_html=True,
            )

        # 4. Transit Positions & Rasi Entry/Exit Timelines
        st.divider()
        st.markdown("### கோச்சார சனி & குரு நிலைகள் / Transit Positions & Timelines")
        tab_pos_t, tab_pos_v = st.tabs(["திருக்கணிதம் (Thirukanitha)", "வாக்கியம் (Vakya)"])
        with tab_pos_t:
            _render_transit_planet_card(st, "கோச்சார சனி (திருக்கணிதம்)", "Transit Saturn (Thirukanitha)", thiru_sat, lang)
            _render_transit_planet_card(st, "கோச்சார குரு (திருக்கணிதம்)", "Transit Jupiter (Thirukanitha)", thiru_jup, lang)
            _render_transit_impact_tables(st, thiru_analysis, lang)
        with tab_pos_v:
            _render_transit_planet_card(st, "கோச்சார சனி (வாக்கியம்)", "Transit Saturn (Vakya)", vakya_sat, lang)
            _render_transit_planet_card(st, "கோச்சார குரு (வாக்கியம்)", "Transit Jupiter (Vakya)", vakya_jup, lang)
            _render_transit_impact_tables(st, vakya_analysis, lang)

        # 5. Side-by-Side 10-Row Comparison Table
        st.divider()
        st.markdown("### திருக்கணிதம் vs வாக்கியம் கோச்சார ஒப்பீடு / Transit Aspect Comparison")
        cmp_rows = compare_transit_analyses(thiru_analysis, vakya_analysis)
        st.dataframe(
            [
                {
                    "அம்சம் / Feature": f"{r.feature_ta} ({r.feature_en})",
                    "திருக்கணிதம் (Thirukanitha)": r.thirukanitha_val,
                    "வாக்கியம் (Vakya)": r.vakya_val,
                    "வேறுபாடு / Status": "⚠️ Differs" if r.differs else "Same",
                }
                for r in cmp_rows
            ],
            use_container_width=True,
            hide_index=True,
        )

        # 6. Traditional Tamil Q&A Interpretation Section + Copyable Study Block
        st.divider()
        st.markdown("### தமிழ் விளக்கம் & கேள்வி-பதில் / Tamil Interpretation Q&A")
        flag_sade_sati = st.checkbox(
            "ஏழரை சனி / அஷ்டம சனி கோச்சாரக் குறிப்புகளைக் காட்டு (Include Traditional Sade Sati / Ashtama Sani Context)",
            value=True,
        )
        interp_cfg = GocharaInterpretationConfig(flag_sade_sati_phases=flag_sade_sati)
        qa_tab_t, qa_tab_v = st.tabs(["திருக்கணிதம் Q&A (Thirukanitha)", "வாக்கியம் Q&A (Vakya)"])

        for tab_obj, a_obj, label_sys in (
            (qa_tab_t, thiru_analysis, "திருக்கணிதம்"),
            (qa_tab_v, vakya_analysis, "வாக்கியம்"),
        ):
            with tab_obj:
                qas = generate_tamil_interpretation(a_obj, config=interp_cfg)
                wa_lines = [
                    f"🕉️ *{active_birth.name}* — கோச்சார சனி & குரு பார்வை ({label_sys} | {t_date_iso})",
                    "",
                ]
                for item in qas:
                    st.markdown(f"**{item['q_ta'] if lang == 'ta' else item['q_en']}**")
                    st.write(f"• {item['fact_ta'] if lang == 'ta' else item['fact_en']}")
                    st.caption(item["guideline_ta"] if lang == "ta" else item["guideline_en"])
                    wa_lines.append(f"*{item['q_ta']}*")
                    wa_lines.append(f"  {item['fact_ta']}")
                    wa_lines.append(f"  ({item['guideline_ta']})")
                    wa_lines.append("")

                with st.expander("📋 WhatsApp / மாணவர் குழு நகல் (Copyable Study Summary)", expanded=False):
                    st.code("\n".join(wa_lines), language=None)

        # 7. All 4 PDF Reports
        st.divider()
        st.markdown("### கோச்சார பார்வை PDF அறிக்கைகள் / Download Transit Aspect PDFs")
        pdf_engine_choice = st.radio(
            "ஒற்றை முறை அறிக்கைக்கான கணிதம் / Engine for Single-System PDFs",
            options=["thiru", "vakya"],
            format_func=lambda k: "திருக்கணிதம் (Thirukanitha)" if k == "thiru" else "வாக்கியம் (Vakya)",
            horizontal=True,
        )
        sel_natal = thiru_chart if pdf_engine_choice == "thiru" else vakya_chart
        sel_analysis = thiru_analysis if pdf_engine_choice == "thiru" else vakya_analysis

        try:
            with st.spinner("கோச்சார PDF அறிக்கைகள் உருவாக்கப்படுகின்றன... / Generating Transit PDFs..."):
                p1, p2, p3, p4 = st.columns(4)
                with p1:
                    st.download_button(
                        "📄 கோ சனி பார்வை அறிக்கை",
                        data=generate_transit_pdf(active_birth, sel_natal, sel_analysis, mode="saturn"),
                        file_name=f"{active_birth.name}_{pdf_engine_choice}_saturn_transit.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                with p2:
                    st.download_button(
                        "📄 கோ குரு பார்வை அறிக்கை",
                        data=generate_transit_pdf(active_birth, sel_natal, sel_analysis, mode="jupiter"),
                        file_name=f"{active_birth.name}_{pdf_engine_choice}_jupiter_transit.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                with p3:
                    st.download_button(
                        "📄 சனி + குரு ஒருங்கிணைந்த அறிக்கை",
                        data=generate_transit_pdf(active_birth, sel_natal, sel_analysis, mode="combined"),
                        file_name=f"{active_birth.name}_{pdf_engine_choice}_combined_transit.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                with p4:
                    st.download_button(
                        "📄 திருக்கணிதம் vs வாக்கியம் ஒப்பீட்டு அறிக்கை",
                        data=generate_transit_comparison_pdf(
                            active_birth, thiru_chart, vakya_chart, thiru_analysis, vakya_analysis
                        ),
                        file_name=f"{active_birth.name}_transit_comparison.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
        except ImportError as exc:
            st.error(f"ReportLab is required for PDF generation (`pip install reportlab`). Details: {exc}")


if __name__ == "__main__":
    main()
