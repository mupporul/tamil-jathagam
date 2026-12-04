from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from api_bridge import calculate_jathagam_payload
from charts.patrika_view import render_ics_patrika_html
from charts.south_indian import group_planets_by_rasi, render_south_indian_html
from comparison.diff_engine import compare_charts
from dasa.vimshottari import compute_vimshottari_dasa
from engines.constants import (
    nakshatra_from_longitude,
    navamsa_rasi_from_longitude,
    rasi_from_longitude,
)
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import (
    DEFAULT_LANKODAYA_ASUS,
    VakyaEngine,
    compute_rasimana_asus_for_latitude,
)
from geo.places import compute_timezone_offsets, find_place, get_districts
from models.types import BirthDetails, ChartResult, PlanetPosition, SystemType, VerificationStatus
from panchangam.tamil_calendar import compute_tamil_panchangam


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


class TestAstronomicalHelpers(unittest.TestCase):
    def test_rasi_and_nakshatra_boundaries(self) -> None:
        r_idx, r_ta, _, deg = rasi_from_longitude(45.5)
        self.assertEqual(r_idx, 1)  # Rishabam
        self.assertEqual(r_ta, "ரிஷபம்")
        self.assertAlmostEqual(deg, 15.5)

        nak_idx, nak_ta, _, pada = nakshatra_from_longitude(0.5)
        self.assertEqual(nak_idx, 0)  # Ashwini
        self.assertEqual(nak_ta, "அஸ்வினி")
        self.assertEqual(pada, 1)

        nak_idx2, _, _, pada2 = nakshatra_from_longitude(13.34)
        self.assertEqual(nak_idx2, 1)  # Bharani
        self.assertEqual(pada2, 1)

    def test_parashara_navamsa_fire_earth_air_water(self) -> None:
        self.assertEqual(navamsa_rasi_from_longitude(1.0)[0], 0)
        self.assertEqual(navamsa_rasi_from_longitude(31.0)[0], 9)
        self.assertEqual(navamsa_rasi_from_longitude(61.0)[0], 6)
        self.assertEqual(navamsa_rasi_from_longitude(91.0)[0], 3)

    def test_vimshottari_total_120_years_and_balance(self) -> None:
        dasa_start = compute_vimshottari_dasa("2000-01-01", 0.0)
        self.assertEqual(dasa_start.dasa_lord_en, "Ketu")
        self.assertEqual(dasa_start.balance_years, 7)
        self.assertEqual(len(dasa_start.mahadasas), 9)
        self.assertEqual(len(dasa_start.mahadasas[0].bhuktis), 9)
        self.assertAlmostEqual(sum(m.years for m in dasa_start.mahadasas), 120.0, places=3)


class TestGeoAndPanchangam(unittest.TestCase):
    def test_geo_catalog_and_dst(self) -> None:
        chennai = find_place("Chennai")
        self.assertIsNotNone(chennai)
        self.assertIn("Madurai", get_districts("India", "Tamil Nadu"))
        std, dst = compute_timezone_offsets("America/New_York", "2024-07-04", "12:00:00", -5.0)
        self.assertEqual(std, -5.0)
        self.assertEqual(dst, 1.0)

    def test_tamil_panchangam_thithi(self) -> None:
        birth = _sample_birth()
        p = compute_tamil_panchangam(birth, 30.5, 205.5, "05:50:00 AM", "06:28:00 PM")
        self.assertEqual(p.tamil_month_ta, "வைகாசி")
        self.assertEqual(p.thithi_ta, "பௌர்ணமி")
        self.assertEqual(p.ayanam_en, "Uttarayanam")

    def test_lankodaya_and_carakhanda_rasimana_invariants(self) -> None:
        self.assertEqual(sum(DEFAULT_LANKODAYA_ASUS), 21600)
        # Equator must return exact Lankodaya
        eq = compute_rasimana_asus_for_latitude(0.0)
        for a, b in zip(eq, DEFAULT_LANKODAYA_ASUS):
            self.assertAlmostEqual(a, float(b), places=6)
        # Chennai Carakhanda must still sum strictly to 21,600 asus (24 sidereal hours)
        chn = compute_rasimana_asus_for_latitude(13.0827)
        self.assertAlmostEqual(sum(chn), 21600.0, places=6)
        # Northern hemisphere Mesham rises faster than Kanni
        self.assertLess(chn[0], chn[5])


class TestIndependentEnginesAndHonestyFlags(unittest.TestCase):
    def test_vakya_stays_partial_unverified_without_full_248_and_bija(self) -> None:
        res = VakyaEngine().calculate(_sample_birth())
        self.assertEqual(res.system, SystemType.VAKYA)
        self.assertEqual(res.verification_status, VerificationStatus.PARTIAL_UNVERIFIED)
        codes = {f.code for f in res.flags}
        self.assertIn("PENDING_FULL_248_CHANDRAVAKYA_TABLE", codes)
        self.assertIn("PENDING_TAMIL_PUBLISHER_BIJA_AND_BENCHMARK", codes)
        # Carakhanda Lagna & Surya Siddhanta planets ARE computed
        self.assertIsNotNone(res.planets["lagna"].longitude_deg)
        self.assertTrue(res.planets["lagna"].source_verified)
        self.assertIsNotNone(res.planets["sun"].longitude_deg)

    def test_vakya_marks_verified_only_when_full_248_and_bija_supplied(self) -> None:
        tmp_dir = Path(tempfile.mkdtemp())
        (tmp_dir / "vararuci_chandravakya_248.json").write_text(
            json.dumps({"anchor_ahargana": 0.0, "vakyas": [float((i * 13) % 360) for i in range(248)]}),
            encoding="utf-8",
        )
        (tmp_dir / "vakya_bija_and_mandaphala.json").write_text(
            json.dumps({"bija_deg_offsets": {"sun": 0.0}}),
            encoding="utf-8",
        )
        res = VakyaEngine(tables_dir=tmp_dir).calculate(_sample_birth())
        self.assertEqual(res.verification_status, VerificationStatus.VERIFIED)

    def test_parahita_sakabda_444_1980_tirunelveli_alignment(self) -> None:
        tirunelveli = BirthDetails(
            name="Benchmark",
            gender="Female",
            date_of_birth="1980-08-05",
            time_of_birth="17:20:00",
            country="India",
            state="Tamil Nadu",
            district="Tirunelveli",
            birthplace="Tirunelveli",
            latitude=8.7139,
            longitude=77.7567,
            timezone_name="Asia/Kolkata",
            utc_offset_hours=5.5,
            dst_hours=0.0,
        )
        res = VakyaEngine().calculate(tirunelveli)
        self.assertEqual(res.planets["lagna"].rasi_ta, "மகரம்")
        self.assertEqual(res.planets["lagna"].nakshatra_ta, "உத்திராடம்")
        self.assertEqual(res.planets["lagna"].pada, 2)
        self.assertEqual(res.planets["rahu"].rasi_ta, "கடகம்")  # 7th from Makaram Lagna
        self.assertEqual(res.planets["ketu"].rasi_ta, "மகரம்")  # 1st with Lagna
        self.assertEqual(res.planets["moon"].nakshatra_ta, "ரோகிணி")
        self.assertEqual(res.planets["moon"].pada, 1)
        self.assertEqual(res.planets["saturn"].rasi_ta, "சிம்மம்")
        self.assertEqual(res.planets["jupiter"].rasi_ta, "சிம்மம்")
        self.assertEqual(res.planets["mandi"].rasi_ta, "விருச்சிகம்")
        self.assertEqual(res.planets["mandi"].nakshatra_ta, "அனுஷம்")
        self.assertEqual(res.planets["mandi"].pada, 3)
        self.assertIsNotNone(res.panchangam)
        self.assertEqual(res.panchangam.tamil_year_ta, "ரௌத்ரி")  # type: ignore[union-attr]
        self.assertEqual(res.panchangam.tamil_month_ta, "ஆடி")  # type: ignore[union-attr]
        self.assertEqual(res.panchangam.tamil_day_approx, 21)  # type: ignore[union-attr]
        self.assertEqual(res.panchangam.yogam_ta, "துருவம்")  # type: ignore[union-attr]
        self.assertEqual(res.panchangam.karanam_ta, "வணிசை")  # type: ignore[union-attr]

    def test_parahita_1976_and_2006_ics_benchmarks_mandi_and_tamil_dates(self) -> None:
        tirunelveli_1976 = BirthDetails(
            name="1976 Benchmark",
            gender="Male",
            date_of_birth="1976-08-08",
            time_of_birth="23:45:00",
            country="India",
            state="Tamil Nadu",
            district="Tirunelveli",
            birthplace="Tirunelveli",
            latitude=8.7167,
            longitude=77.7000,
            timezone_name="Asia/Kolkata",
            utc_offset_hours=5.5,
            dst_hours=0.0,
        )
        res76 = VakyaEngine().calculate(tirunelveli_1976)
        self.assertEqual(res76.planets["lagna"].rasi_ta, "மேஷம்")
        self.assertEqual(res76.planets["lagna"].nakshatra_ta, "பரணி")
        self.assertEqual(res76.planets["lagna"].pada, 3)
        self.assertEqual(res76.planets["mandi"].rasi_ta, "மேஷம்")
        self.assertEqual(res76.planets["mandi"].nakshatra_ta, "அஸ்வினி")
        self.assertEqual(res76.planets["mandi"].pada, 3)
        self.assertIsNotNone(res76.panchangam)
        self.assertEqual(res76.panchangam.tamil_year_ta, "நள")  # type: ignore[union-attr]
        self.assertEqual(res76.panchangam.tamil_month_ta, "ஆடி")  # type: ignore[union-attr]
        self.assertEqual(res76.panchangam.tamil_day_approx, 24)  # type: ignore[union-attr]

        chennai_2006 = BirthDetails(
            name="2006 Benchmark",
            gender="Male",
            date_of_birth="2006-09-18",
            time_of_birth="07:10:00",
            country="India",
            state="Tamil Nadu",
            district="Chennai",
            birthplace="Chennai",
            latitude=13.0667,
            longitude=80.2667,
            timezone_name="Asia/Kolkata",
            utc_offset_hours=5.5,
            dst_hours=0.0,
        )
        res06 = VakyaEngine().calculate(chennai_2006)
        self.assertEqual(res06.planets["lagna"].rasi_ta, "கன்னி")
        self.assertEqual(res06.planets["lagna"].nakshatra_ta, "ஹஸ்தம்")
        self.assertEqual(res06.planets["lagna"].pada, 3)
        self.assertEqual(res06.planets["mandi"].rasi_ta, "மகரம்")
        self.assertEqual(res06.planets["mandi"].nakshatra_ta, "உத்திராடம்")
        self.assertEqual(res06.planets["mandi"].pada, 4)
        self.assertEqual(res06.planets["moon"].rasi_ta, "கடகம்")
        self.assertEqual(res06.planets["moon"].nakshatra_ta, "பூசம்")
        self.assertEqual(res06.planets["moon"].pada, 3)
        self.assertIsNotNone(res06.panchangam)
        self.assertEqual(res06.panchangam.tamil_year_ta, "விய")  # type: ignore[union-attr]
        self.assertEqual(res06.panchangam.tamil_month_ta, "புரட்டாசி")  # type: ignore[union-attr]
        self.assertEqual(res06.panchangam.tamil_day_approx, 2)  # type: ignore[union-attr]
        self.assertEqual(res06.panchangam.yogam_ta, "பரிகம்")  # type: ignore[union-attr]
        self.assertEqual(res06.panchangam.karanam_ta, "பாலவம்")  # type: ignore[union-attr]

    def test_parahita_1954_retrograde_and_presunrise_ics_benchmark(self) -> None:
        tirukoyilur_1954 = BirthDetails(
            name="1954 Retrograde Benchmark",
            gender="Female",
            date_of_birth="1954-12-07",
            time_of_birth="01:30:00",
            country="India",
            state="Tamil Nadu",
            district="Viluppuram",
            birthplace="Tirukoyilur",
            latitude=11.9500,
            longitude=79.2000,
            timezone_name="Asia/Kolkata",
            utc_offset_hours=5.5,
            dst_hours=0.0,
        )
        res54 = VakyaEngine().calculate(tirukoyilur_1954)
        self.assertEqual(res54.planets["lagna"].rasi_ta, "கன்னி")
        self.assertEqual(res54.planets["lagna"].nakshatra_ta, "ஹஸ்தம்")
        self.assertEqual(res54.planets["lagna"].pada, 1)
        self.assertEqual(res54.planets["moon"].rasi_ta, "மேஷம்")
        self.assertEqual(res54.planets["moon"].nakshatra_ta, "அஸ்வினி")
        self.assertEqual(res54.planets["moon"].pada, 3)
        self.assertEqual(res54.planets["mandi"].rasi_ta, "கடகம்")
        self.assertEqual(res54.planets["mandi"].nakshatra_ta, "பூசம்")
        self.assertEqual(res54.planets["mandi"].pada, 1)
        # Retrograde planets must match ICS: Jupiter & Venus retrograde; Mars, Mercury, Saturn direct
        self.assertTrue(res54.planets["jupiter"].retrograde)
        self.assertTrue(res54.planets["venus"].retrograde)
        self.assertFalse(res54.planets["mars"].retrograde)
        self.assertFalse(res54.planets["mercury"].retrograde)
        self.assertFalse(res54.planets["saturn"].retrograde)
        self.assertIsNotNone(res54.panchangam)
        self.assertEqual(res54.panchangam.tamil_year_ta, "ஜய")  # type: ignore[union-attr]
        self.assertEqual(res54.panchangam.tamil_month_ta, "கார்த்திகை")  # type: ignore[union-attr]
        self.assertEqual(res54.panchangam.tamil_day_approx, 21)  # type: ignore[union-attr]
        self.assertEqual(res54.panchangam.thithi_ta, "துவாதசி")  # type: ignore[union-attr]
        self.assertEqual(res54.panchangam.yogam_ta, "வாரியான்")  # type: ignore[union-attr]
        self.assertEqual(res54.panchangam.karanam_ta, "பவம்")  # type: ignore[union-attr]

    def test_parahita_2026_mumbai_jupiter_retrograde_benchmark(self) -> None:
        mumbai_2026 = BirthDetails(
            name="2026 Mumbai Benchmark",
            gender="Male",
            date_of_birth="2026-01-28",
            time_of_birth="08:45:00",
            country="India",
            state="Maharashtra",
            district="Mumbai",
            birthplace="Mumbai",
            latitude=18.9667,
            longitude=72.8167,
            timezone_name="Asia/Kolkata",
            utc_offset_hours=5.5,
            dst_hours=0.0,
        )
        res26 = VakyaEngine().calculate(mumbai_2026)
        self.assertEqual(res26.planets["lagna"].rasi_ta, "கும்பம்")
        self.assertEqual(res26.planets["lagna"].nakshatra_ta, "சதயம்")
        self.assertEqual(res26.planets["lagna"].pada, 1)
        self.assertEqual(res26.planets["jupiter"].rasi_ta, "மிதுனம்")
        self.assertEqual(res26.planets["jupiter"].nakshatra_ta, "புனர்பூசம்")
        self.assertEqual(res26.planets["jupiter"].pada, 2)
        self.assertTrue(res26.planets["jupiter"].retrograde)
        self.assertFalse(res26.planets["mars"].retrograde)
        self.assertFalse(res26.planets["mercury"].retrograde)
        self.assertFalse(res26.planets["venus"].retrograde)
        self.assertFalse(res26.planets["saturn"].retrograde)
        self.assertEqual(res26.planets["mandi"].rasi_ta, "மேஷம்")
        self.assertEqual(res26.planets["mandi"].nakshatra_ta, "பரணி")
        self.assertEqual(res26.planets["mandi"].pada, 4)
        self.assertIsNotNone(res26.panchangam)
        self.assertEqual(res26.panchangam.tamil_year_ta, "விஸ்வாவசு")  # type: ignore[union-attr]
        self.assertEqual(res26.panchangam.tamil_month_ta, "தை")  # type: ignore[union-attr]
        self.assertEqual(res26.panchangam.tamil_day_approx, 14)  # type: ignore[union-attr]
        self.assertEqual(res26.panchangam.thithi_ta, "தசமி")  # type: ignore[union-attr]
        self.assertEqual(res26.panchangam.karanam_ta, "கரசை")  # type: ignore[union-attr]

    def test_thirukanitha_behavior_with_or_without_swisseph(self) -> None:
        res = ThirukanithaEngine().calculate(_sample_birth())
        try:
            import swisseph  # type: ignore # noqa: F401
            self.assertEqual(res.verification_status, VerificationStatus.VERIFIED)
            self.assertIn("sun", res.planets)
            self.assertIn("mandi", res.planets)
            self.assertEqual(len(res.bhavas), 12)
        except ImportError:
            self.assertEqual(res.verification_status, VerificationStatus.MISSING_DEPENDENCY)
            self.assertEqual(res.flags[0].code, "MISSING_SWISSEPH")


class TestComparisonChartsAndStatelessBridge(unittest.TestCase):
    def _dummy_chart(self, sys_type: SystemType, moon_lon: float) -> ChartResult:
        r_idx, r_ta, r_en, deg_in = rasi_from_longitude(moon_lon)
        n_idx, n_ta, n_en, pada = nakshatra_from_longitude(moon_lon)
        moon = PlanetPosition(
            key="moon",
            name_ta="சந்திரன்",
            name_en="Moon",
            abbr_ta="சந்",
            longitude_deg=moon_lon,
            rasi_index=r_idx,
            rasi_ta=r_ta,
            rasi_en=r_en,
            deg_in_rasi=deg_in,
            deg_dms="10° 00′ 00″",
            nakshatra_index=n_idx,
            nakshatra_ta=n_ta,
            nakshatra_en=n_en,
            pada=pada,
            navamsa_rasi_index=0,
            navamsa_rasi_ta="மேஷம்",
            navamsa_rasi_en="Mesham",
        )
        return ChartResult(
            system=sys_type,
            system_label_ta=sys_type.value,
            system_label_en=sys_type.value,
            ayanamsa_name="Test",
            ayanamsa_deg=24.0,
            julian_day_ut=2450000.5,
            verification_status=VerificationStatus.VERIFIED,
            planets={"moon": moon},
            dasa=compute_vimshottari_dasa("1995-05-15", moon_lon),
        )

    def test_comparison_and_stateless_bridge(self) -> None:
        thiru = self._dummy_chart(SystemType.THIRUKANITHA, 29.8)
        vakya = self._dummy_chart(SystemType.VAKYA, 30.2)
        rows = compare_charts(thiru, vakya)
        by_key = {r.field_key: r for r in rows}
        self.assertTrue(by_key["rasi"].has_difference)
        self.assertTrue(by_key["pada"].has_difference)

        html = render_south_indian_html(thiru)
        self.assertIn("மேஷம்", html)
        self.assertIn("சந்", group_planets_by_rasi(thiru)[0])
        self.assertFalse(any(line.startswith("    ") for line in html.splitlines()))

        payload = calculate_jathagam_payload(
            {
                "name": "Stateless Bridge Test",
                "date_of_birth": "1995-05-15",
                "time_of_birth": "06:30:00",
            }
        )
        self.assertIn("thirukanitha", payload)
        self.assertIn("vakya", payload)
        self.assertIn("comparison", payload)

    def test_ics_patrika_html_layout_and_escaping(self) -> None:
        birth = _sample_birth()
        birth.name = "<script>alert(1)</script>"
        vakya_res = VakyaEngine().calculate(birth)
        patrika = render_ics_patrika_html(birth, vakya_res, compact=True)
        self.assertFalse(any(line.startswith("    ") for line in patrika.splitlines()))
        self.assertNotIn("<script>", patrika)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", patrika)
        for token in (
            "நட்-அதிபதி",
            "உதய நாழிகை",
            "நட்சத்திர எழுத்து",
            "மாந்",
            "ராசி",
            "நவாம்சம்",
            "திசை இருப்பு",
            "நடப்பு திசை புத்தி",
        ):
            self.assertIn(token, patrika)


if __name__ == "__main__":
    unittest.main()
