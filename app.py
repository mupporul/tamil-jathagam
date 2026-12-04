from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

# Ensure package-relative imports resolve cleanly regardless of launch cwd
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from charts.south_indian import render_south_indian_html
from comparison.diff_engine import compare_charts
from db.storage import (
    delete_birth_record,
    init_db,
    list_birth_records,
    save_birth_record,
    save_chart_snapshot,
)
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

DB_PATH = ROOT_DIR / "tamil_jathagam.db"


def _render_verification_banners(st, chart: ChartResult, lang: str) -> None:
    if chart.verification_status == VerificationStatus.VERIFIED:
        st.success(
            f"✅ {chart.system_label_ta}: Verified astronomical computation"
            if lang == "en"
            else f"✅ {chart.system_label_ta}: சரிபார்க்கப்பட்ட கணக்கீடு"
        )
        return

    for flg in chart.flags:
        msg = flg.message_ta if lang == "ta" else flg.message_en
        src = f"\n\nRequired source: `{flg.required_source}`" if flg.required_source else ""
        if flg.severity == "error":
            st.error(f"**{flg.code}** — {msg}{src}")
        else:
            st.warning(f"**{flg.code}** — {msg}{src}")


def _render_planet_table(st, chart: ChartResult, lang: str) -> None:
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
                "Verification": "Verified" if pos.source_verified else "Unverified",
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_single_chart_page(st, chart: ChartResult, lang: str) -> None:
    st.subheader(chart.system_label_ta if lang == "ta" else chart.system_label_en)
    _render_verification_banners(st, chart, lang)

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
    _render_planet_table(st, chart, lang)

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


def main() -> None:
    import streamlit as st  # type: ignore

    st.set_page_config(
        page_title="தமிழ் ஜாதகம் | திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்",
        layout="wide",
    )
    init_db(DB_PATH)

    st.markdown(
        """
        <style>
        .main { background-color: #FCF9F2; }
        h1, h2, h3 { color: #7C2D12; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.title("🕉️ தமிழ் ஜாதகம்")
        lang = st.radio(
            "மொழி / Language",
            options=["ta", "en"],
            format_func=lambda x: "தமிழ் (Tamil)" if x == "ta" else "English",
            horizontal=True,
        )

        menu_items = [
            ("1. புதிய ஜாதகம் உருவாக்கு", "1. Create New Jathagam"),
            ("2. திருக்கணித ஜாதகம்", "2. Thirukanitha Jathagam"),
            ("3. வாக்கிய ஜாதகம்", "3. Vakya Jathagam"),
            ("4. ஜாதக ஒப்பீடு", "4. Compare Both Systems"),
            ("5. தசா புத்தி", "5. Dasa & Bhukti"),
            ("6. பஞ்சாங்க விவரங்கள்", "6. Panchangam Details"),
            ("7. PDF பதிவிறக்கம்", "7. PDF Export"),
            ("8. பழைய ஜாதகங்கள்", "8. Saved Records"),
        ]
        selected_idx = st.radio(
            "பட்டியல் / Main Menu",
            options=list(range(len(menu_items))),
            format_func=lambda i: menu_items[i][0] if lang == "ta" else menu_items[i][1],
        )

    st.title(
        "தமிழ் ஜாதக உருவாக்கி — திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்"
        if lang == "ta"
        else "Tamil Jathagam Generator — Thirukanitha & Vakya Panchangam"
    )
    st.caption(
        "இரண்டு சுயாதீன வானியல் கணக்கீட்டு முறைகள் — தரவு கலப்பில்லாத ஒப்பீடு"
        if lang == "ta"
        else "Two strictly independent calculation engines with transparent verification and side-by-side comparison"
    )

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

    # 1. Create New Jathagam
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

        with st.form("birth_details_form"):
            r1_c1, r1_c2, r1_c3, r1_c4 = st.columns(4)
            name = r1_c1.text_input("பெயர் / Name", value=active_birth.name)
            gender = r1_c2.selectbox(
                "பாலினம் / Gender (Optional)",
                options=["", "Male / ஆண்", "Female / பெண்", "Other / பிற"],
                index=0,
            )
            dob = r1_c3.text_input("பிறந்த தேதி (YYYY-MM-DD)", value=active_birth.date_of_birth)
            tob = r1_c4.text_input("பிறந்த நேரம் (HH:MM:SS 24h)", value=active_birth.time_of_birth)

            # Auto compute lat/lon/tz + allow manual correction
            try:
                auto_std, auto_dst = compute_timezone_offsets(
                    matched_place.timezone_name,
                    dob,
                    tob,
                    matched_place.std_offset_hours,
                )
            except Exception:
                auto_std, auto_dst = matched_place.std_offset_hours, 0.0

            r2_c1, r2_c2, r2_c3, r2_c4 = st.columns(4)
            lat = r2_c1.number_input("அட்சரேகை / Latitude", value=float(matched_place.latitude), format="%.4f")
            lon = r2_c2.number_input("தீர்க்கரேகை / Longitude", value=float(matched_place.longitude), format="%.4f")
            tz_name = r2_c3.text_input("நேர மண்டலம் / Timezone", value=matched_place.timezone_name)
            utc_off = r2_c4.number_input("UTC Offset (Hours)", value=float(auto_std), step=0.5, format="%.2f")

            r3_c1, r3_c2, r3_c3 = st.columns(3)
            dst_hrs = r3_c1.number_input("DST Adjustment (Hours)", value=float(auto_dst), step=0.5, format="%.2f")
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

            save_record_chk = st.checkbox("SQLite தரவுத்தளத்தில் சேமி / Save to Saved Records", value=True)
            submitted = st.form_submit_button("கணக்கிடு / Calculate Both Jathagams", type="primary")

        if submitted:
            new_birth = BirthDetails(
                name=name.strip() or "Unnamed",
                gender=gender,
                date_of_birth=dob.strip(),
                time_of_birth=tob.strip(),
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
            thiru_res, vakya_res = _compute_both(new_birth, ayanamsa, use_true)

            if save_record_chk:
                rec_id = save_birth_record(DB_PATH, new_birth)
                new_birth.id = rec_id
                save_chart_snapshot(DB_PATH, rec_id, thiru_res)
                save_chart_snapshot(DB_PATH, rec_id, vakya_res)

            st.session_state["birth"] = new_birth
            st.session_state["ayanamsa"] = ayanamsa
            st.session_state["true_node"] = use_true
            st.session_state["thiru"] = thiru_res
            st.session_state["vakya"] = vakya_res
            st.success(
                "திருக்கணிதம் மற்றும் வாக்கியம் இரண்டும் தனித்தனியாகக் கணக்கிடப்பட்டன."
                if lang == "ta"
                else "Computed Thirukanitha and Vakya charts independently."
            )

    # 2. Thirukanitha Jathagam
    elif selected_idx == 1 and thiru_chart:
        _render_single_chart_page(st, thiru_chart, lang)

    # 3. Vakya Jathagam
    elif selected_idx == 2 and vakya_chart:
        _render_single_chart_page(st, vakya_chart, lang)

    # 4. Compare Both Systems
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

    # 5. Dasa & Bhukti
    elif selected_idx == 4 and thiru_chart and vakya_chart:
        st.header("5. விம்ஷோத்தரி தசா புத்தி / Vimshottari Dasa & Bhukti")
        tab_t, tab_v = st.tabs(["திருக்கணிதம் (Thirukanitha)", "வாக்கியம் (Vakya)"])
        with tab_t:
            _render_dasa_block(st, thiru_chart, "திருக்கணித தசா புத்தி")
        with tab_v:
            _render_dasa_block(st, vakya_chart, "வாக்கிய தசா புத்தி")

    # 6. Panchangam Details
    elif selected_idx == 5 and thiru_chart and vakya_chart:
        st.header("6. பஞ்சாங்க விவரங்கள் / Panchangam Details")
        col1, col2 = st.columns(2)
        with col1:
            _render_panchangam_block(st, thiru_chart, "திருக்கணித பஞ்சாங்கம் (Thirukanitha)")
        with col2:
            _render_panchangam_block(st, vakya_chart, "வாக்கிய பஞ்சாங்கம் (Vakya)")

    # 7. PDF Export
    elif selected_idx == 6 and thiru_chart and vakya_chart:
        st.header("7. PDF பதிவிறக்கம் / Download Bilingual PDF Reports")
        try:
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
            st.error(
                f"ReportLab is required for PDF generation (`pip install reportlab`). Details: {exc}"
            )

    # 8. Saved Records
    elif selected_idx == 7:
        st.header("8. பழைய ஜாதகங்கள் / Saved Jathagam Records")
        records = list_birth_records(DB_PATH)
        if not records:
            st.info("No saved birth records yet. Create one in section 1.")
        else:
            for rec in records:
                with st.container(border=True):
                    c1, c2, c3 = st.columns([4, 1, 1])
                    c1.markdown(
                        f"**{rec.name}** — {rec.date_of_birth} {rec.time_of_birth} · "
                        f"{rec.birthplace}, {rec.state}, {rec.country} ({rec.latitude:.4f}, {rec.longitude:.4f})"
                    )
                    if c2.button("Load", key=f"load_{rec.id}"):
                        t_res, v_res = _compute_both(
                            rec,
                            st.session_state.get("ayanamsa", "Lahiri / Chitrapaksha"),
                            st.session_state.get("true_node", True),
                        )
                        st.session_state["birth"] = rec
                        st.session_state["thiru"] = t_res
                        st.session_state["vakya"] = v_res
                        st.success(f"Loaded {rec.name}!")
                    if rec.id is not None and c3.button("Delete", key=f"del_{rec.id}"):
                        delete_birth_record(DB_PATH, rec.id)
                        st.rerun()


if __name__ == "__main__":
    main()
