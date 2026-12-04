from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from api_bridge import calculate_transit_payload
from engines.constants import nakshatra_from_longitude, rasi_from_longitude
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from models.types import BirthDetails, ChartResult, PlanetPosition, SystemType, VerificationStatus
from transit.graha_drishti import (
    DEFAULT_PARASHARI_CONVENTIONS,
    AspectConvention,
    compute_aspect_targets,
    house_count_from_anchor,
)
from transit.transit_analysis import analyze_transits_against_natal, generate_tamil_interpretation
from transit.transit_chart import render_transit_south_indian_html
from transit.transit_comparison import compare_transit_analyses
from transit.transit_jupiter import compute_transit_jupiter
from transit.transit_report import generate_transit_comparison_pdf, generate_transit_pdf
from transit.transit_saturn import TransitPlanetState, compute_transit_saturn


def _sample_birth() -> BirthDetails:
    return BirthDetails(
        name="Arun Kumar",
        gender="Male",
        date_of_birth="1995-05-15",
        time_of_birth="06:30:00",
        country="India",
        state="Tamil Nadu",
        district="Chennai",
        birthplace="Chennai",
        latitude=13.0827,
        longitude=80.2707,
        timezone_name="Asia/Kolkata",
        utc_offset_hours=5.5,
        dst_hours=0.0,
    )


def _pos(key: str, ta: str, en: str, abbr: str, lon: float, retro: bool = False) -> PlanetPosition:
    r_idx, r_ta, r_en, deg_in = rasi_from_longitude(lon)
    n_idx, n_ta, n_en, pada = nakshatra_from_longitude(lon)
    return PlanetPosition(
        key=key,
        name_ta=ta,
        name_en=en,
        abbr_ta=abbr,
        longitude_deg=lon,
        rasi_index=r_idx,
        rasi_ta=r_ta,
        rasi_en=r_en,
        deg_in_rasi=deg_in,
        deg_dms=f"{int(deg_in)}° 00′ 00″",
        nakshatra_index=n_idx,
        nakshatra_ta=n_ta,
        nakshatra_en=n_en,
        pada=pada,
        retrograde=retro,
        source_verified=True,
    )


def _synthetic_chart(sys_type: SystemType, lagna_lon: float, moon_lon: float, sun_lon: float) -> ChartResult:
    return ChartResult(
        system=sys_type,
        system_label_ta=sys_type.value,
        system_label_en=sys_type.value,
        ayanamsa_name="Test",
        ayanamsa_deg=24.0,
        julian_day_ut=2450000.5,
        verification_status=VerificationStatus.VERIFIED,
        planets={
            "lagna": _pos("lagna", "லக்னம்", "Lagna", "லக்", lagna_lon),
            "moon": _pos("moon", "சந்திரன்", "Moon", "சந்", moon_lon),
            "sun": _pos("sun", "சூரியன்", "Sun", "சூரி", sun_lon),
        },
    )


class TestParashariGrahaDrishti(unittest.TestCase):
    def test_saturn_aspects_3_7_10_clockwise_inclusive(self) -> None:
        # Saturn in Kumbam (10):
        # 1=Kumbam(10), 2=Meenam(11), 3=Mesham(0), 7=Simmam(4), 10=Viruchigam(7)
        targets = compute_aspect_targets("saturn", 10)
        self.assertEqual([(t.aspect_number, t.target_rasi_index) for t in targets], [(3, 0), (7, 4), (10, 7)])

        # Saturn in Meenam (11): 3rd=Rishabam(1), 7th=Kanni(5), 10th=Dhanusu(8)
        targets_meenam = compute_aspect_targets("saturn", 11)
        self.assertEqual(
            [(t.aspect_number, t.target_rasi_index) for t in targets_meenam],
            [(3, 1), (7, 5), (10, 8)],
        )

    def test_jupiter_aspects_5_7_9_clockwise_inclusive(self) -> None:
        # Jupiter in Rishabam (1):
        # 1=Rishabam(1), 5=Kanni(5), 7=Viruchigam(7), 9=Makaram(9)
        targets = compute_aspect_targets("jupiter", 1)
        self.assertEqual([(t.aspect_number, t.target_rasi_index) for t in targets], [(5, 5), (7, 7), (9, 9)])

    def test_configurable_aspect_convention(self) -> None:
        seventh_only = DEFAULT_PARASHARI_CONVENTIONS["seventh_only"]
        sat_7 = compute_aspect_targets("saturn", 0, seventh_only)
        jup_7 = compute_aspect_targets("jupiter", 0, seventh_only)
        self.assertEqual([t.target_rasi_index for t in sat_7], [6])
        self.assertEqual([t.target_rasi_index for t in jup_7], [6])

        custom = AspectConvention(name="Custom", name_ta="Custom", saturn_aspects=(3, 10), jupiter_aspects=(5, 9))
        self.assertEqual([t.aspect_number for t in compute_aspect_targets("saturn", 2, custom)], [3, 10])

    def test_house_count_from_anchor_inclusive(self) -> None:
        self.assertEqual(house_count_from_anchor(4, 4), 1)
        self.assertEqual(house_count_from_anchor(0, 10), 3)
        self.assertEqual(house_count_from_anchor(9, 10), 12)


class TestTransitAnalysisSeparationAndComparison(unittest.TestCase):
    def test_natal_houses_vs_natal_planets_and_combined_impacts(self) -> None:
        # Natal: Lagna in Mesham(0, 10 deg), Moon in Simmam(4, 130 deg), Sun in Viruchigam(7, 220 deg)
        natal = _synthetic_chart(SystemType.THIRUKANITHA, lagna_lon=10.0, moon_lon=130.0, sun_lon=220.0)
        # Transit Saturn in Kumbam(10, 315 deg, Retrograde) -> aspects Mesham(0: Lagna), Simmam(4: Moon), Viruchigam(7: Sun)
        # Transit Jupiter in Rishabam(1, 45 deg, Direct) -> aspects Kanni(5), Viruchigam(7: Sun), Makaram(9)
        sat_state = TransitPlanetState(
            planet_key="saturn",
            system=SystemType.THIRUKANITHA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("saturn", "சனி", "Saturn", "சனி", 315.0, retro=True),
            house_from_janma_rasi=house_count_from_anchor(10, 4),  # 7th from Moon
            house_from_janma_lagna=house_count_from_anchor(10, 0),  # 11th from Lagna
            verification_status=VerificationStatus.VERIFIED,
        )
        jup_state = TransitPlanetState(
            planet_key="jupiter",
            system=SystemType.THIRUKANITHA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("jupiter", "குரு", "Jupiter", "குரு", 45.0, retro=False),
            house_from_janma_rasi=house_count_from_anchor(1, 4),  # 10th from Moon
            house_from_janma_lagna=house_count_from_anchor(1, 0),  # 2nd from Lagna
            verification_status=VerificationStatus.VERIFIED,
        )

        analysis = analyze_transits_against_natal(natal, sat_state, jup_state)
        self.assertEqual(len(analysis.saturn_house_aspects), 3)
        self.assertEqual(len(analysis.jupiter_house_aspects), 3)
        self.assertTrue(any(h.hits_janma_lagna for h in analysis.saturn_house_aspects))
        self.assertTrue(any(h.hits_janma_rasi for h in analysis.saturn_house_aspects))

        # Natal planets hit by Saturn: Moon (in Simmam) and Sun (in Viruchigam)
        sat_hit_planets = {p.natal_planet_key for p in analysis.saturn_planet_aspects}
        self.assertEqual(sat_hit_planets, {"moon", "sun"})
        # Natal planets hit by Jupiter: Sun (in Viruchigam)
        jup_hit_planets = {p.natal_planet_key for p in analysis.jupiter_planet_aspects}
        self.assertEqual(jup_hit_planets, {"sun"})

        # Double transit on Viruchigam (7 = 8th house from Mesham Lagna)
        viru = next(c for c in analysis.combined_impacts if c.rasi_index == 7)
        self.assertEqual(viru.saturn_aspects, [10])
        self.assertEqual(viru.jupiter_aspects, [7])
        self.assertEqual(viru.house_from_lagna, 8)

        # Tamil interpretation Q&A includes retrograde marker and 6 items
        qas = generate_tamil_interpretation(analysis)
        self.assertEqual(len(qas), 6)
        self.assertIn("வக்ரம்", qas[0]["fact_ta"])

    def test_interactive_chart_modes_and_legends(self) -> None:
        natal = _synthetic_chart(SystemType.VAKYA, lagna_lon=10.0, moon_lon=130.0, sun_lon=220.0)
        sat_state = TransitPlanetState(
            planet_key="saturn",
            system=SystemType.VAKYA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("saturn", "சனி", "Saturn", "சனி", 315.0, retro=True),
            house_from_janma_rasi=7,
            house_from_janma_lagna=11,
            verification_status=VerificationStatus.PARTIAL_UNVERIFIED,
        )
        jup_state = TransitPlanetState(
            planet_key="jupiter",
            system=SystemType.VAKYA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("jupiter", "குரு", "Jupiter", "குரு", 45.0, retro=False),
            house_from_janma_rasi=10,
            house_from_janma_lagna=2,
            verification_status=VerificationStatus.PARTIAL_UNVERIFIED,
        )
        analysis = analyze_transits_against_natal(natal, sat_state, jup_state)

        html_sat = render_transit_south_indian_html(natal, analysis, aspect_mode="saturn", view_mode="natal_transit")
        self.assertIn("♄3", html_sat)
        self.assertNotIn("arrowJupiter", html_sat.split("</defs>")[1])

        html_jup = render_transit_south_indian_html(natal, analysis, aspect_mode="jupiter", view_mode="transit_only")
        self.assertIn("♃5", html_jup)
        self.assertIn("கோ.குரு", html_jup)

        html_none = render_transit_south_indian_html(natal, analysis, aspect_mode="none", view_mode="aspect_only")
        self.assertIn("பார்வை கோடுகள் நீக்கப்பட்டது", html_none)

    def test_ten_row_comparison_and_stateless_bridge_and_vakya_honesty(self) -> None:
        birth = _sample_birth()
        vakya_natal = VakyaEngine().calculate(birth)
        v_sat_2024 = compute_transit_saturn(birth, vakya_natal, "2024-08-15", "06:00:00")
        v_sat_2027 = compute_transit_saturn(birth, vakya_natal, "2027-08-15", "06:00:00")
        v_jup_2024 = compute_transit_jupiter(birth, vakya_natal, "2024-08-15", "06:00:00")

        # Strict honesty: Vakya omits unverified Rasi entry/exit dates until publisher tables are supplied
        self.assertFalse(v_sat_2024.timeline_available)
        self.assertIsNone(v_sat_2024.rasi_entry_date)
        self.assertIsNone(v_sat_2024.rasi_exit_date)

        # Past vs future dates must shift longitudes cleanly
        self.assertIsNotNone(v_sat_2024.position)
        self.assertIsNotNone(v_sat_2027.position)
        self.assertNotAlmostEqual(
            v_sat_2024.position.longitude_deg,  # type: ignore[arg-type]
            v_sat_2027.position.longitude_deg,  # type: ignore[arg-type]
            places=1,
        )

        # Comparison table must contain all 10 required rows
        t_dummy_natal = _synthetic_chart(SystemType.THIRUKANITHA, 30.0, 100.0, 40.0)
        t_sat = TransitPlanetState(
            planet_key="saturn",
            system=SystemType.THIRUKANITHA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("saturn", "சனி", "Saturn", "சனி", 322.0, retro=True),
            house_from_janma_rasi=8,
            house_from_janma_lagna=10,
            verification_status=VerificationStatus.VERIFIED,
        )
        t_jup = TransitPlanetState(
            planet_key="jupiter",
            system=SystemType.THIRUKANITHA,
            transit_date="2024-08-15",
            transit_time="06:00:00",
            position=_pos("jupiter", "குரு", "Jupiter", "குரு", 52.0, retro=False),
            house_from_janma_rasi=11,
            house_from_janma_lagna=1,
            verification_status=VerificationStatus.VERIFIED,
        )
        t_analysis = analyze_transits_against_natal(t_dummy_natal, t_sat, t_jup)
        v_analysis = analyze_transits_against_natal(vakya_natal, v_sat_2024, v_jup_2024)
        rows = compare_transit_analyses(t_analysis, v_analysis)
        self.assertEqual(len(rows), 10)
        self.assertEqual(
            [r.feature_key for r in rows],
            [
                "transit_saturn_rasi",
                "transit_jupiter_rasi",
                "saturn_aspect_3",
                "saturn_aspect_7",
                "saturn_aspect_10",
                "jupiter_aspect_5",
                "jupiter_aspect_7",
                "jupiter_aspect_9",
                "affected_natal_houses",
                "affected_natal_planets",
            ],
        )

        # Stateless JSON bridge
        bridge_out = calculate_transit_payload(
            {
                "name": "Transit Bridge Test",
                "date_of_birth": "1995-05-15",
                "time_of_birth": "06:30:00",
                "transit_date": "2024-08-15",
                "compute_timeline": False,
            }
        )
        self.assertEqual(bridge_out["transit_date"], "2024-08-15")
        self.assertEqual(len(bridge_out["comparison"]), 10)
        self.assertIn("vakya_interpretation", bridge_out)


class TestLiveSwissEphAndTransitPDFs(unittest.TestCase):
    def test_live_thirukanitha_retrograde_rasi_dates_and_all_4_pdfs(self) -> None:
        try:
            import swisseph  # noqa: F401
        except ImportError:
            self.skipTest("pyswisseph not installed in this environment")

        birth = _sample_birth()
        thiru_natal = ThirukanithaEngine().calculate(birth)
        vakya_natal = VakyaEngine().calculate(birth)

        # Known retrograde dates in 2024:
        # Saturn in Kumbam retrograde on 2024-08-15; Jupiter in Rishabam retrograde on 2024-11-15
        t_sat = compute_transit_saturn(birth, thiru_natal, "2024-08-15", "06:00:00", compute_timeline=True)
        t_jup = compute_transit_jupiter(birth, thiru_natal, "2024-11-15", "06:00:00", compute_timeline=True)
        self.assertTrue(t_sat.position and t_sat.position.retrograde)
        self.assertEqual(t_sat.position.rasi_index, 10)  # Kumbam
        self.assertTrue(t_sat.timeline_available)
        self.assertIsNotNone(t_sat.rasi_entry_date)
        self.assertIsNotNone(t_sat.rasi_exit_date)
        self.assertGreater(len(t_sat.retrograde_windows), 0)

        self.assertTrue(t_jup.position and t_jup.position.retrograde)
        self.assertEqual(t_jup.position.rasi_index, 1)  # Rishabam
        self.assertTrue(t_jup.timeline_available)

        # Compare against Vakya independently on same date
        v_sat = compute_transit_saturn(birth, vakya_natal, "2024-08-15", "06:00:00")
        v_jup = compute_transit_jupiter(birth, vakya_natal, "2024-11-15", "06:00:00")
        t_analysis = analyze_transits_against_natal(thiru_natal, t_sat, t_jup)
        v_analysis = analyze_transits_against_natal(vakya_natal, v_sat, v_jup)

        # Ensure Thirukanitha and Vakya longitudes are NOT identical copies
        self.assertNotAlmostEqual(
            t_sat.position.longitude_deg,  # type: ignore[arg-type]
            v_sat.position.longitude_deg,  # type: ignore[union-attr, arg-type]
            places=2,
        )

        try:
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("reportlab not installed in this environment")

        pdf_sat = generate_transit_pdf(birth, thiru_natal, t_analysis, mode="saturn")
        pdf_jup = generate_transit_pdf(birth, thiru_natal, t_analysis, mode="jupiter")
        pdf_comb = generate_transit_pdf(birth, thiru_natal, t_analysis, mode="combined")
        pdf_cmp = generate_transit_comparison_pdf(birth, thiru_natal, vakya_natal, t_analysis, v_analysis)

        for pdf_bytes in (pdf_sat, pdf_jup, pdf_comb, pdf_cmp):
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
            self.assertGreater(len(pdf_bytes), 1500)


if __name__ == "__main__":
    unittest.main()
