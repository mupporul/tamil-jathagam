from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# Ensure package-relative imports resolve cleanly regardless of launch cwd
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from charts.south_indian import render_south_indian_html
from comparison.diff_engine import compare_charts
from engines.constants import PLANET_META
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from geo.places import (
    PLACES_CATALOG,
    compute_timezone_offsets,
    get_countries,
    get_districts,
    get_places,
    get_states,
)
from models.types import BirthDetails, ChartResult, VerificationStatus
from pdf.jathagam_pdf import generate_comparison_pdf, generate_single_jathagam_pdf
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
    if chart.verification_status == VerificationStatus.VERIFIED:
        st.success(
            f"✅ {chart.system_label_ta}: Verified astronomical computation"
            if lang == "en"
            else f"✅ {chart.system_label_ta}: சரிபார்க்கப்பட்ட கணக்கீடு"
        )
        return

    if chart.verification_status == VerificationStatus.MISSING_DEPENDENCY:
        st.error(
            f"⚠️ {chart.system_label_ta}: Calculation engine dependency missing."
            if lang == "en"
            else f"⚠️ {chart.system_label_ta}: கணக்கீட்டுத் தொகுப்பு இல்லை."
        )
    else:
        st.warning(
            f"ℹ️ {chart.system_label_ta}: Āryabhaṭīya + Parahita Śakābda 444 Bīja active (248 Chandravakya digitization pending)"
            if lang == "en"
            else f"ℹ️ {chart.system_label_ta}: ஆரியபட்டீயம் + பரஹித சகாப்தம் 444 பீஜ கணிப்பு (முழு 248 வாக்கிய அட்டவணை நிலுவையில்)"
        )

    if show_details and chart.flags:
        with st.expander("📜 கணக்கீட்டு மூலக் குறிப்புகள் / Astronomical Source Notes", expanded=False):
            for flg in chart.flags:
                msg = flg.message_ta if lang == "ta" else flg.message_en
                st.write(f"- {msg}")


def _render_planet_table(st, chart: ChartResult) -> None:
    rows = []
    for key, _ta, _en, _abbr in PLANET_META:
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


def _render_single_chart_page(st, chart: ChartResult, lang: str) -> None:
    st.subheader(chart.system_label_ta if lang == "ta" else chart.system_label_en)
    _render_verification_banners(st, chart, lang, show_details=True)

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

    col_d1, col_d9 = st.columns(2)
    with col_d1:
        st.markdown(
            render_south_indian_html(
                chart,
                navamsa=False,
                title_ta="ராசி கட்டம் (D1)",
                title_en="Rasi Chart (D1)",
            ),
            unsafe_allow_html=True,
        )
    with col_d9:
        st.markdown(
            render_south_indian_html(
                chart,
                navamsa=True,
                title_ta="நவாம்ச கட்டம் (D9)",
                title_en="Navamsa Chart (D9)",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("### கிரக நிலைகள் (Planetary Positions)")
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


def _normalize_dob_tob(dob_raw: str, tob_raw: str) -> tuple[str, str]:
    dob_s = dob_raw.strip()
    if "/" in dob_s:
        parts = dob_s.split("/")
        if len(parts) == 3 and len(parts[2]) == 4:
            # DD/MM/YYYY -> YYYY-MM-DD
            dob_s = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    tob_s = tob_raw.strip()
    if len(tob_s) == 5 and tob_s.count(":") == 1:
        tob_s = f"{tob_s}:00"
    elif len(tob_s) == 4 and tob_s.count(":") == 1:
        tob_s = f"0{tob_s}:00"
    return dob_s, tob_s


def main() -> None:
    import streamlit as st  # type: ignore

    st.set_page_config(
        page_title="தமிழ் ஜாதகம் | திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்",
        layout="wide",
    )

    st.markdown(
        "<style>.main { background-color: #FCF9F2; } h1, h2, h3 { color: #7C2D12; }</style>",
        unsafe_allow_html=True,
    )

    if "main_menu_idx" not in st.session_state:
        st.session_state["main_menu_idx"] = 0

    menu_items = [
        ("1. புதிய ஜாதகம் உருவாக்கு", "1. Create New Jathagam"),
        ("2. திருக்கணித ஜாதகம்", "2. Thirukanitha Jathagam"),
        ("3. வாக்கிய ஜாதகம்", "3. Vakya Jathagam"),
        ("4. ஜாதக ஒப்பீடு", "4. Compare Both Systems"),
        ("5. தசா புத்தி", "5. Dasa & Bhukti"),
        ("6. பஞ்சாங்க விவரங்கள்", "6. Panchangam Details"),
        ("7. PDF & JSON பதிவிறக்கம்", "7. Download PDF / JSON"),
        ("8. கோச்சார சனி & குரு பார்வை", "8. Transit Saturn & Jupiter Aspects"),
    ]

    with st.sidebar:
        st.title("🕉️ தமிழ் ஜாதகம்")
        lang = st.radio(
            "மொழி / Language",
            options=["ta", "en"],
            format_func=lambda x: "தமிழ் (Tamil)" if x == "ta" else "English",
            horizontal=True,
        )

        st.radio(
            "பட்டியல் / Main Menu",
            options=list(range(len(menu_items))),
            format_func=lambda i: menu_items[i][0] if lang == "ta" else menu_items[i][1],
            key="main_menu_idx",
        )

        st.divider()
        st.caption(
            "🔒 தனியுரிமை: வாடிக்கையாளர் பிறப்பு விவரங்கள் எங்கும் சேமிக்கப்படுவதில்லை."
            if lang == "ta"
            else "🔒 Zero-Storage Mode: Client birth details are processed in memory only and never saved to disk or database."
        )

    st.title(
        "தமிழ் ஜாதக உருவாக்கி — திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்"
        if lang == "ta"
        else "Tamil Jathagam Generator — Thirukanitha & Vakya Panchangam"
    )
    st.caption(
        "இரண்டு சுயாதீன வானியல் கணக்கீட்டு முறைகள் — தரவு கலப்பில்லாத ஒப்பீடு"
        if lang == "ta"
        else "Two strictly independent calculation engines with transparent verification and zero client data retention"
    )

    # Top horizontal quick-navigation bar so users never get stuck if sidebar is collapsed
    nav_cols = st.columns(len(menu_items))
    cur_idx = int(st.session_state["main_menu_idx"])
    for i, (ta_lbl, en_lbl) in enumerate(menu_items):
        short_lbl = ta_lbl if lang == "ta" else en_lbl
        if nav_cols[i].button(
            short_lbl,
            key=f"top_nav_{i}",
            type="primary" if cur_idx == i else "secondary",
            use_container_width=True,
        ):
            st.session_state["main_menu_idx"] = i
            st.rerun()

    selected_idx = int(st.session_state["main_menu_idx"])

    if "birth" not in st.session_state:
        default_place = PLACES_CATALOG[0]
        st.session_state["birth"] = BirthDetails(
            name="Sample Jathagam",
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

    if selected_idx == 0:
        st.header("1. புதிய ஜாதகம் உருவாக்கு / Create New Jathagam")

        countries = get_countries()
        c_col1, c_col2, c_col3, c_col4 = st.columns(4)
        with c_col1:
            country = st.selectbox(
                "நாடு / Country",
                options=countries,
                index=countries.index(active_birth.country) if active_birth.country in countries else 0,
            )
        states = get_states(country)
        with c_col2:
            state = st.selectbox(
                "மாநிலம் / State",
                options=states,
                index=states.index(active_birth.state) if active_birth.state in states else 0,
            )
        districts = get_districts(country, state)
        with c_col3:
            district = st.selectbox(
                "மாவட்டம் / District",
                options=districts,
                index=districts.index(active_birth.district) if active_birth.district in districts else 0,
            )
        places = get_places(country, state, district)
        place_names = [p.birthplace for p in places]
        with c_col4:
            place_name = st.selectbox(
                "பிறந்த ஊர் / Birthplace",
                options=place_names,
                index=place_names.index(active_birth.birthplace) if active_birth.birthplace in place_names else 0,
            )
        matched_place = next((p for p in places if p.birthplace == place_name), PLACES_CATALOG[0])
        place_key_suffix = f"{country}_{state}_{district}_{place_name}"

        with st.form("birth_details_form"):
            r1_c1, r1_c2, r1_c3, r1_c4 = st.columns(4)
            name = r1_c1.text_input("பெயர் / Name", value=active_birth.name)
            gender_opts = ["", "Male / ஆண்", "Female / பெண்", "Other / பிற"]
            gender = r1_c2.selectbox(
                "பாலினம் / Gender (Optional)",
                options=gender_opts,
                index=gender_opts.index(active_birth.gender) if active_birth.gender in gender_opts else 0,
            )
            dob = r1_c3.text_input("பிறந்த தேதி (YYYY-MM-DD or DD/MM/YYYY)", value=active_birth.date_of_birth)
            tob = r1_c4.text_input("பிறந்த நேரம் (HH:MM or HH:MM:SS 24h)", value=active_birth.time_of_birth)

            try:
                norm_dob, norm_tob = _normalize_dob_tob(dob, tob)
                auto_std, auto_dst = compute_timezone_offsets(
                    matched_place.timezone_name,
                    norm_dob,
                    norm_tob,
                    matched_place.std_offset_hours,
                )
            except Exception:
                auto_std, auto_dst = matched_place.std_offset_hours, 0.0

            r2_c1, r2_c2, r2_c3, r2_c4 = st.columns(4)
            lat = r2_c1.number_input(
                "அட்சரேகை / Latitude",
                value=float(matched_place.latitude),
                format="%.4f",
                key=f"lat_{place_key_suffix}",
            )
            lon = r2_c2.number_input(
                "தீர்க்கரேகை / Longitude",
                value=float(matched_place.longitude),
                format="%.4f",
                key=f"lon_{place_key_suffix}",
            )
            tz_name = r2_c3.text_input(
                "நேர மண்டலம் / Timezone",
                value=matched_place.timezone_name,
                key=f"tz_{place_key_suffix}",
            )
            utc_off = r2_c4.number_input(
                "UTC Offset (Hours)",
                value=float(auto_std),
                step=0.5,
                format="%.2f",
                key=f"utc_{place_key_suffix}",
            )

            r3_c1, r3_c2, r3_c3 = st.columns(3)
            dst_hrs = r3_c1.number_input(
                "DST Adjustment (Hours)",
                value=float(auto_dst),
                step=0.5,
                format="%.2f",
                key=f"dst_{place_key_suffix}",
            )
            ayanamsa = r3_c2.selectbox(
                "Thirukanitha Ayanamsa",
                options=list(ThirukanithaEngine.AYANAMSA_MODES.keys()),
                index=0,
            )
            node_mode = r3_c3.radio(
                "Rahu / Ketu Mode (Thirukanitha)",
                options=["True Node", "Mean Node"],
                horizontal=True,
            )

            submitted = st.form_submit_button("கணக்கிடு / Calculate Both Jathagams", type="primary")

        if submitted:
            try:
                clean_dob, clean_tob = _normalize_dob_tob(dob, tob)
                new_birth = BirthDetails(
                    name=name.strip() or "Unnamed",
                    gender=gender,
                    date_of_birth=clean_dob,
                    time_of_birth=clean_tob,
                    country=country,
                    state=state,
                    district=district,
                    birthplace=place_name,
                    latitude=float(lat),
                    longitude=float(lon),
                    timezone_name=tz_name.strip(),
                    utc_offset_hours=float(utc_off),
                    dst_hours=float(dst_hrs),
                )
                use_true = node_mode == "True Node"
                spinner_msg = (
                    "திருக்கணிதம் & வாக்கியம் இரண்டும் கணக்கிடப்படுகின்றன..."
                    if lang == "ta"
                    else "Calculating Thirukanitha & Vakya Jathagams independently..."
                )
                with st.spinner(spinner_msg):
                    thiru_res, vakya_res = _compute_both(new_birth, ayanamsa, use_true)

                st.session_state["birth"] = new_birth
                st.session_state["ayanamsa"] = ayanamsa
                st.session_state["true_node"] = use_true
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
                st.error(f"தேதி அல்லது நேரம் தவறாக உள்ளது (Use YYYY-MM-DD & HH:MM:SS): {exc}")

        if thiru_chart and vakya_chart:
            st.divider()
            st.subheader(
                f"உடனடி ஒப்பீட்டு முடிவுகள் / Calculated Jathagams — {active_birth.name}"
            )
            st.caption(
                f"📍 {active_birth.birthplace}, {active_birth.district} ({active_birth.latitude:.4f}° N, {active_birth.longitude:.4f}° E) | "
                f"📅 {active_birth.date_of_birth} ⏰ {active_birth.time_of_birth} | UTC+{active_birth.utc_offset_hours + active_birth.dst_hours:.2f}"
            )

            c_left, c_right = st.columns(2)
            with c_left:
                _render_verification_banners(st, thiru_chart, lang)
                st.markdown(
                    render_south_indian_html(thiru_chart, False, "திருக்கணிதம் — ராசி (D1)", "Thirukanitha D1"),
                    unsafe_allow_html=True,
                )
            with c_right:
                _render_verification_banners(st, vakya_chart, lang)
                st.markdown(
                    render_south_indian_html(vakya_chart, False, "வாக்கியம் — ராசி (D1)", "Vakya D1"),
                    unsafe_allow_html=True,
                )

            with st.expander("நவாம்ச கட்டங்கள் (Navamsa D9 Charts)", expanded=False):
                d9_l, d9_r = st.columns(2)
                with d9_l:
                    st.markdown(
                        render_south_indian_html(thiru_chart, True, "திருக்கணிதம் — நவாம்சம் (D9)", "Thirukanitha D9"),
                        unsafe_allow_html=True,
                    )
                with d9_r:
                    st.markdown(
                        render_south_indian_html(vakya_chart, True, "வாக்கியம் — நவாம்சம் (D9)", "Vakya D9"),
                        unsafe_allow_html=True,
                    )

            st.markdown("### திருக்கணிதம் vs வாக்கியம் ஒப்பீடு / Planetary Comparison")
            diff_rows = compare_charts(thiru_chart, vakya_chart)
            st.dataframe(
                [
                    {
                        "விவரம் / Field": f"{r.label_ta} ({r.label_en})",
                        "திருக்கணிதம் (Thirukanitha)": r.thirukanitha_val,
                        "வாக்கியம் (Vakya)": r.vakya_val,
                        "வித்தியாசம் (Delta)": r.delta_deg_str,
                        "வேறுபாடு": ("⚠️ " + r.highlight_note) if r.has_difference and r.highlight_note else ("Differs" if r.has_difference else "Same"),
                    }
                    for r in diff_rows
                ],
                use_container_width=True,
                hide_index=True,
            )

            st.markdown("### அடுத்த பகுதிகள் / Explore Detailed Sections")
            j1, j2, j3, j4 = st.columns(4)
            if j1.button("📅 தசா புத்தி / Dasa & Bhukti", use_container_width=True):
                st.session_state["main_menu_idx"] = 4
                st.rerun()
            if j2.button("🗓️ பஞ்சாங்கம் / Panchangam", use_container_width=True):
                st.session_state["main_menu_idx"] = 5
                st.rerun()
            if j3.button("🪐 கோச்சார சனி & குரு பார்வை", use_container_width=True):
                st.session_state["main_menu_idx"] = 7
                st.rerun()
            if j4.button("📄 PDF பதிவிறக்கம் / Download PDFs", use_container_width=True):
                st.session_state["main_menu_idx"] = 6
                st.rerun()

    elif selected_idx == 1 and thiru_chart:
        _render_single_chart_page(st, thiru_chart, lang)

    elif selected_idx == 2 and vakya_chart:
        _render_single_chart_page(st, vakya_chart, lang)

    elif selected_idx == 3 and thiru_chart and vakya_chart:
        st.header("4. திருக்கணிதம் vs வாக்கிய பஞ்சாங்கம் ஒப்பீடு / Side-by-Side Comparison")
        c_left, c_right = st.columns(2)
        with c_left:
            _render_verification_banners(st, thiru_chart, lang)
            st.markdown(render_south_indian_html(thiru_chart, False, "திருக்கணிதம் — ராசி (D1)", "Thirukanitha D1"), unsafe_allow_html=True)
        with c_right:
            _render_verification_banners(st, vakya_chart, lang)
            st.markdown(render_south_indian_html(vakya_chart, False, "வாக்கியம் — ராசி (D1)", "Vakya D1"), unsafe_allow_html=True)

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
