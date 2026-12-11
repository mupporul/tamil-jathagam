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
from geo.places import (
    compute_timezone_offsets,
    find_default_place_for_timezone,
    find_nearest_place,
    find_place,
    format_ics_coord,
    format_ics_offset,
    get_districts,
    now_in_timezone,
    parse_ics_coord,
    parse_ics_offset,
    parse_place_text,
    search_places,
)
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

        # ICS D.M.N/S/E/W, H.M.E/W, and Place parsing
        self.assertAlmostEqual(parse_ics_coord("43.42.N", is_lat=True), 43.7, places=4)
        self.assertAlmostEqual(parse_ics_coord("79.24.W", is_lat=False), -79.4, places=4)
        self.assertEqual(format_ics_coord(43.7, is_lat=True), "43.42.N")
        self.assertEqual(format_ics_coord(-79.4, is_lat=False), "79.24.W")
        self.assertEqual(parse_ics_offset("5.0.W"), -5.0)
        self.assertEqual(parse_ics_offset("5.30.E"), 5.5)
        self.assertEqual(format_ics_offset(-5.0), "5.0.W")
        self.assertEqual(format_ics_offset(5.5), "5.30.E")
        self.assertEqual(parse_place_text("Toronto , Canada"), ("Toronto", "Canada"))
        self.assertIsNotNone(find_place("Toronto , Canada"))

        # India & Global GeoNames SQLite search (towns, villages, aliases, world cities)
        lalgudi_hits = search_places("Lalgudi", limit=5)
        self.assertTrue(any(p.birthplace == "Lalgudi" and p.country == "India" for p in lalgudi_hits))
        tk_hits = search_places("Tirukkovilur", limit=5)
        self.assertTrue(any("Tirukkoyilur" in p.birthplace and p.country == "India" for p in tk_hits))
        tokyo_hits = search_places("Tokyo", limit=5)
        self.assertTrue(any(p.birthplace == "Tokyo" and p.country == "Japan" for p in tokyo_hits))
        paris_hits = search_places("Paris , France", limit=5)
        self.assertTrue(any(p.birthplace == "Paris" and p.country == "France" for p in paris_hits))

        # Nearest-place geo lookup + timezone default + current zone clock
        nearest_uk = find_nearest_place(52.57, -0.24)
        self.assertEqual(nearest_uk.birthplace, "Peterborough")
        self.assertEqual(nearest_uk.country, "United Kingdom")
        self.assertEqual(nearest_uk.timezone_name, "Europe/London")

        tz_london = find_default_place_for_timezone("Europe/London")
        self.assertEqual(tz_london.timezone_name, "Europe/London")
        self.assertEqual(tz_london.country, "United Kingdom")

        tz_chennai = find_default_place_for_timezone("Asia/Calcutta")
        self.assertEqual(tz_chennai.birthplace, "Chennai")

        z_date, z_time, z_std, z_dst = now_in_timezone("Asia/Kolkata", 5.5)
        self.assertRegex(z_date, r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(z_time, r"^\d{2}:\d{2}:\d{2}$")
        self.assertEqual(z_std, 5.5)
        self.assertEqual(z_dst, 0.0)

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
        # Empty tables dir must flag both missing 248 Candravakya and pending publisher Bija
        empty_dir = Path(tempfile.mkdtemp())
        res_empty = VakyaEngine(tables_dir=empty_dir).calculate(_sample_birth())
        self.assertEqual(res_empty.system, SystemType.VAKYA)
        self.assertEqual(res_empty.verification_status, VerificationStatus.PARTIAL_UNVERIFIED)
        empty_codes = {f.code for f in res_empty.flags}
        self.assertIn("PENDING_FULL_248_CHANDRAVAKYA_TABLE", empty_codes)
        self.assertIn("PENDING_TAMIL_PUBLISHER_BIJA_AND_BENCHMARK", empty_codes)

        # Default repo tables now include vararuci_chandravakya_248.json & vakya_kujadi_tables.json,
        # so PENDING_FULL_248_CHANDRAVAKYA_TABLE clears while publisher Bija remains pending.
        res = VakyaEngine().calculate(_sample_birth())
        self.assertEqual(res.system, SystemType.VAKYA)
        self.assertEqual(res.verification_status, VerificationStatus.PARTIAL_UNVERIFIED)
        codes = {f.code for f in res.flags}
        self.assertNotIn("PENDING_FULL_248_CHANDRAVAKYA_TABLE", codes)
        self.assertIn("PENDING_TAMIL_PUBLISHER_BIJA_AND_BENCHMARK", codes)
        # Carakhanda Lagna & Aryabhatiya/Parahita planets ARE computed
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
        self.assertEqual(res.planets["mercury"].nakshatra_ta, "பூசம்")
        self.assertEqual(res.planets["mercury"].pada, 4)
        self.assertAlmostEqual(res.planets["mercury"].longitude_deg or 0.0, 105.4256, delta=0.05)
        self.assertIn("6:14:", res.panchangam.sunrise)  # type: ignore[union-attr]
        self.assertIn("6:35:", res.panchangam.sunset)  # type: ignore[union-attr]
        self.assertIsNotNone(res.dasa)
        self.assertEqual((res.dasa.balance_years, res.dasa.balance_months, res.dasa.balance_days), (7, 6, 20))  # type: ignore[union-attr]
        from charts.patrika_view import build_patrika_data
        j_pdata = build_patrika_data(tirunelveli, res)
        self.assertEqual(j_pdata["bhava_text"], "சூரியன்-8, புதன்-8, குரு-9, சனி-9, ராகு-8, கேது-2")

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

    def test_vakyakarana_1962_six_ics_reconciliation_and_margazhi_year_rollover(self) -> None:
        ve = VakyaEngine()

        def _bd(name: str, dob: str, tob: str, place: str, lat: float, lon: float) -> BirthDetails:
            return BirthDetails(
                name=name,
                gender="Male",
                date_of_birth=dob,
                time_of_birth=tob,
                country="India",
                state="Tamil Nadu",
                district=place,
                birthplace=place,
                latitude=lat,
                longitude=lon,
                timezone_name="Asia/Kolkata",
                utc_offset_hours=5.5,
                dst_hours=0.0,
            )

        # 1. Sasimalini (1978-01-11 02:55, Jaffna): Margazhi Jan rollover -> Pingala; Mars/Jup/Sat retrograde
        res78 = ve.calculate(_bd("Sasimalini", "1978-01-11", "02:55:00", "Jaffna", 9.6667, 80.0000))
        self.assertIsNotNone(res78.panchangam)
        self.assertEqual(res78.panchangam.tamil_year_ta, "பிங்கள")  # type: ignore[union-attr]
        self.assertEqual(res78.panchangam.tamil_month_ta, "மார்கழி")  # type: ignore[union-attr]
        self.assertEqual(res78.planets["lagna"].nakshatra_ta, "அனுஷம்")
        self.assertEqual(res78.planets["lagna"].pada, 1)
        self.assertTrue(res78.planets["mars"].retrograde)
        self.assertTrue(res78.planets["jupiter"].retrograde)
        self.assertTrue(res78.planets["saturn"].retrograde)
        self.assertAlmostEqual(res78.planets["jupiter"].longitude_deg or 0.0, 66.048, delta=0.05)

        # 2. Muruanandam (1980-05-10 19:00, Pattukkottai): Vakyakarana Mars/Mercury/Jupiter alignment + Sat (R)
        res80m = ve.calculate(_bd("Muruanandam", "1980-05-10", "19:00:00", "Pattukkottai", 10.4167, 79.3167))
        self.assertIsNotNone(res80m.panchangam)
        self.assertEqual(res80m.panchangam.tamil_year_ta, "ரௌத்ரி")  # type: ignore[union-attr]
        self.assertEqual(res80m.panchangam.tamil_month_ta, "சித்திரை")  # type: ignore[union-attr]
        self.assertEqual(res80m.panchangam.tamil_day_approx, 28)  # type: ignore[union-attr]
        self.assertEqual(res80m.planets["mars"].rasi_ta, "சிம்மம்")
        self.assertEqual(res80m.planets["mercury"].rasi_ta, "ரிஷபம்")
        self.assertAlmostEqual(res80m.planets["mars"].longitude_deg or 0.0, 127.265, delta=0.05)
        self.assertAlmostEqual(res80m.planets["jupiter"].longitude_deg or 0.0, 129.184, delta=0.05)
        self.assertTrue(res80m.planets["saturn"].retrograde)

        # 3. Dinesh (1990-10-03 13:11, Chennai): no retrogrades, exact Purattasi-17
        res90 = ve.calculate(_bd("Dinesh", "1990-10-03", "13:11:00", "Chennai", 13.0667, 80.2667))
        self.assertIsNotNone(res90.panchangam)
        self.assertEqual(res90.panchangam.tamil_year_ta, "பிரமோதூத")  # type: ignore[union-attr]
        self.assertEqual(res90.panchangam.tamil_month_ta, "புரட்டாசி")  # type: ignore[union-attr]
        self.assertEqual(res90.panchangam.tamil_day_approx, 17)  # type: ignore[union-attr]
        self.assertAlmostEqual(res90.planets["mars"].longitude_deg or 0.0, 50.311, delta=0.05)
        self.assertAlmostEqual(res90.planets["jupiter"].longitude_deg or 0.0, 106.031, delta=0.05)

        # 4. Harsha vardhini (2004-01-12 11:55, Nagercoil): Margazhi Jan rollover -> Subhanu, Margazhi-28; Jup Direct
        res04 = ve.calculate(_bd("Harsha", "2004-01-12", "11:55:00", "Nagercoil", 8.1667, 77.4167))
        self.assertIsNotNone(res04.panchangam)
        self.assertEqual(res04.panchangam.tamil_year_ta, "சுபானு")  # type: ignore[union-attr]
        self.assertEqual(res04.panchangam.tamil_month_ta, "மார்கழி")  # type: ignore[union-attr]
        self.assertEqual(res04.panchangam.tamil_day_approx, 28)  # type: ignore[union-attr]
        self.assertFalse(res04.planets["jupiter"].retrograde)
        self.assertAlmostEqual(res04.planets["jupiter"].longitude_deg or 0.0, 146.684, delta=0.05)

        # 5. Prasanam (2026-11-27 11:51, Lalgudi): Karthigai-11, Sat (R)
        res26n = ve.calculate(_bd("PrasanamNov", "2026-11-27", "11:51:00", "Lalgudi", 10.8667, 78.8167))
        self.assertIsNotNone(res26n.panchangam)
        self.assertEqual(res26n.panchangam.tamil_year_ta, "பராபவ")  # type: ignore[union-attr]
        self.assertEqual(res26n.panchangam.tamil_month_ta, "கார்த்திகை")  # type: ignore[union-attr]
        self.assertEqual(res26n.panchangam.tamil_day_approx, 11)  # type: ignore[union-attr]
        self.assertTrue(res26n.planets["saturn"].retrograde)
        self.assertAlmostEqual(res26n.planets["mars"].longitude_deg or 0.0, 123.522, delta=0.05)
        self.assertAlmostEqual(res26n.planets["jupiter"].longitude_deg or 0.0, 124.038, delta=0.05)

        # 6. Pune (2026-12-06 17:32, Pune): Karthigai-20, Saturn Direct, Venus 0.00'
        res26d = ve.calculate(_bd("PuneDec", "2026-12-06", "17:32:00", "Pune", 18.5167, 73.8667))
        self.assertIsNotNone(res26d.panchangam)
        self.assertEqual(res26d.panchangam.tamil_year_ta, "பராபவ")  # type: ignore[union-attr]
        self.assertEqual(res26d.panchangam.tamil_month_ta, "கார்த்திகை")  # type: ignore[union-attr]
        self.assertEqual(res26d.panchangam.tamil_day_approx, 20)  # type: ignore[union-attr]
        self.assertFalse(res26d.planets["saturn"].retrograde)
        self.assertAlmostEqual(res26d.planets["venus"].longitude_deg or 0.0, 188.058, delta=0.05)
        self.assertAlmostEqual(res26d.planets["saturn"].longitude_deg or 0.0, 335.148, delta=0.05)

        from charts.patrika_view import build_patrika_data
        s_pdata = build_patrika_data(_bd("Sasimalini", "1978-01-11", "02:55:00", "Jaffna", 9.6667, 80.0000), res78)
        self.assertEqual(s_pdata["bhava_text"], "சூரியன்-3, சுக்கிரன்-3")
        self.assertEqual((res78.dasa.balance_years, res78.dasa.balance_months, res78.dasa.balance_days), (3, 3, 23))  # type: ignore[union-attr]
        self.assertEqual(res90.planets["moon"].rasi_ta, "மீனம்")
        self.assertAlmostEqual(res90.planets["saturn"].longitude_deg or 0.0, 242.886, delta=0.05)
        p_pdata = build_patrika_data(_bd("PuneDec", "2026-12-06", "17:32:00", "Pune", 18.5167, 73.8667), res26d)
        self.assertEqual(p_pdata["bhava_text"], "ராகு-10, கேது-4")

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
                "date_of_birth": "7/12/2026",
                "time_of_birth": "10:50:00",
                "place": "Toronto , Canada",
                "latitude": "43.42.N",
                "longitude": "79.24.W",
                "utc_offset_hours": "5.0.W",
                "dst_hours": "0.0.E",
            }
        )
        self.assertEqual(payload["birth"]["date_of_birth"], "2026-12-07")
        self.assertAlmostEqual(payload["birth"]["latitude"], 43.7, places=4)
        self.assertAlmostEqual(payload["birth"]["longitude"], -79.4, places=4)
        self.assertEqual(payload["birth"]["utc_offset_hours"], -5.0)
        self.assertEqual(payload["birth"]["dst_hours"], 0.0)
        self.assertEqual(payload["birth"]["birthplace"], "Toronto")
        self.assertEqual(payload["birth"]["country"], "Canada")
        self.assertIn("thirukanitha", payload)
        self.assertIn("vakya", payload)
        self.assertIn("comparison", payload)

        pm_payload = calculate_jathagam_payload(
            {
                "name": "PM Test",
                "date_of_birth": "5/8/1980",
                "time_of_birth": "05:20:00",
                "ampm": "PM",
                "place": "Tirunelveli , India",
                "latitude": "8.43.N",
                "longitude": "77.45.E",
                "utc_offset_hours": "5.30.E",
                "dst_hours": "0.0.E",
            }
        )
        self.assertEqual(pm_payload["birth"]["time_of_birth"], "17:20:00")
        from api_bridge import _normalize_time_24h
        self.assertEqual(_normalize_time_24h("12:00:00", "AM"), "00:00:00")
        self.assertEqual(_normalize_time_24h("12:00:00", "PM"), "12:00:00")
        self.assertEqual(_normalize_time_24h("6:30pm"), "18:30:00")
        self.assertEqual(_normalize_time_24h("0630", "PM"), "18:30:00")

    def test_ics_patrika_html_layout_and_escaping(self) -> None:
        birth = _sample_birth()
        birth.name = "<script>alert(1)</script>"
        vakya_res = VakyaEngine().calculate(birth)
        patrika = render_ics_patrika_html(birth, vakya_res, compact=True)
        self.assertFalse(any(line.startswith("    ") for line in patrika.splitlines()))
        self.assertNotIn("<script>", patrika)
        self.assertNotIn("ஜெய் ஸ்ரீ", patrika)
        self.assertNotIn("பிறப்பு ஜாதகம் :", patrika)
        self.assertNotIn("Sample Jathagam", patrika)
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


class TestVakyakarana1962TablesAndUI(unittest.TestCase):
    @staticmethod
    def _fmt_rasi_dms(deg: float) -> str:
        sec = round((deg % 360.0) * 3600.0) % (360 * 3600)
        r, rem = divmod(sec, 30 * 3600)
        d, rem = divmod(rem, 3600)
        m, s = divmod(rem, 60)
        return f"{r}r {d:02d}° {m:02d}' {s:02d}\""

    def test_chandravakya_248_symmetry_and_errata(self) -> None:
        ve = VakyaEngine()
        tbl = ve.load_chandravakya_248()
        self.assertIsNotNone(tbl)
        assert tbl is not None
        entries = tbl["entries"]
        self.assertEqual(len(entries), 248)
        by_day = {int(e["day"]): e for e in entries}

        # Day 148 printed typo (4r 26° 17') vs verified symmetry correction (4r 26° 27')
        d148 = by_day[148]
        self.assertEqual(d148["printed"], {"rasi": 4, "deg": 26, "min": 17})
        self.assertEqual(d148["verified"], {"rasi": 4, "deg": 26, "min": 27})

        # Day 124 midpoint and all-248 symmetry around 0r 27° 44' (1664 arcmin)
        self.assertEqual(by_day[124]["verified"], {"rasi": 6, "deg": 13, "min": 52})
        target = 27 * 60 + 44
        mismatches = 0
        for d in range(1, 248):
            if (by_day[d]["arcmin"] + by_day[248 - d]["arcmin"]) % (360 * 60) != target:
                mismatches += 1
        self.assertEqual(mismatches, 0)

    def test_kujadi_2075_counts_and_verified_errata(self) -> None:
        ve = VakyaEngine()
        kujadi = ve.load_kujadi_tables()
        self.assertIsNotNone(kujadi)
        assert kujadi is not None
        gt = kujadi["grand_totals"]
        self.assertEqual(gt["mars"], 570)
        self.assertEqual(gt["mercury"], 528)
        self.assertEqual(gt["jupiter"], 231)
        self.assertEqual(gt["venus"], 195)
        self.assertEqual(gt["saturn"], 551)
        self.assertEqual(gt["kujadi_total"], 2075)

        def _entry(planet: str, cyc: int, day: int) -> dict:
            for c in kujadi["planets"][planet]["cycles"]:
                if c["cycle"] == cyc:
                    for e in c["entries"]:
                        if e["day"] == day:
                            return e
            raise KeyError((planet, cyc, day))

        self.assertEqual(_entry("mars", 8, 570)["verified"], {"rasi": 0, "deg": 13, "min": 24})
        self.assertEqual(_entry("mercury", 4, 86)["verified"], {"rasi": 8, "deg": 14, "min": 48})
        self.assertEqual(_entry("jupiter", 10, 289)["verified"], {"rasi": 4, "deg": 15, "min": 13})
        self.assertEqual(_entry("venus", 2, 320)["verified"], {"rasi": 7, "deg": 13, "min": 19})
        self.assertEqual(_entry("saturn", 21, 318)["verified"], {"rasi": 4, "deg": 23, "min": 37})

    def test_vakyakarana_worked_examples_kali_1844004_and_venus_c1d0(self) -> None:
        ve = VakyaEngine()
        sun_deg, _ = ve.compute_vakyakarana_sun(180.0 + 19.0 / 60.0 + 41.0 / 3600.0)
        self.assertEqual(self._fmt_rasi_dms(sun_deg), "5r 23° 28' 33\"")

        moon_deg, _ = ve.compute_vakyakarana_moon(1844004.0)
        self.assertEqual(self._fmt_rasi_dms(moon_deg), "4r 11° 17' 32\"")

        rahu_deg = ve.compute_vakyakarana_rahu(1844004.0)
        self.assertEqual(self._fmt_rasi_dms(rahu_deg), "1r 01° 06' 34\"")

        mars_deg, _, mars_dhruva = ve.compute_vakyakarana_planet("mars", 1844004.0)
        self.assertEqual(mars_dhruva, -852)
        self.assertEqual(self._fmt_rasi_dms(mars_deg), "3r 11° 13' 55\"")

        venus_deg, _, venus_dhruva = ve.compute_vakyakarana_planet("venus", 1844004.0)
        self.assertEqual(venus_dhruva, -876)
        self.assertEqual(self._fmt_rasi_dms(venus_deg), "6r 02° 26' 27\"")

        # Cycle 1 Day 0 Mandocca interpolation boundary for Venus
        v_c1d0, _, _ = ve.compute_vakyakarana_planet("venus", 1561937.0 + 44.0 / 60.0 + 20.0)
        self.assertTrue(0.0 <= v_c1d0 < 360.0)

    def test_app_ui_restricted_to_create_new_jathagam_only(self) -> None:
        app_src = (ROOT_DIR / "app.py").read_text(encoding="utf-8")
        self.assertIn("Narasimmar Panjangam", app_src)
        self.assertIn("st.button(\"ஜாதகம்\"", app_src)
        self.assertIn("st_searchbox", app_src)
        self.assertIn("_warm_places_index", app_src)
        for lbl in ("பெயர்", "தேதி (D/M/YYYY)", "நேரம் (hh:mm:ss)", "AM / PM", "இடம்", "அட்சாம்சம்", "தீர்க்காம்சம்", "பொதுநேரம்", "நேரத்திருத்தம்"):
            self.assertIn(lbl, app_src)
        self.assertIn('selected_idx = 0 if cur_view == "jathagam" else -1', app_src)
        for home_opt in ("இன்றைய கோச்சாரம்", "தமிழ் கேலண்டர்", "தினசரி பஞ்சாங்கம்", "புதிய ஜாதகம்"):
            self.assertIn(home_opt, app_src)
        self.assertNotIn("Akshaya Lagna Paddati", app_src)
        self.assertIn("render_patrika_screenshot_component_html", app_src)
        self.assertIn("render_dual_patrika_screenshot_button_html", app_src)
        self.assertIn("_render_patrika_with_screenshot_capture", app_src)
        for excluded in (
            "1. புதிய ஜாதகம் உருவாக்கு / Create New Jathagam",
            "திருக்கணிதம் vs வாக்கியம் ஒப்பீடு / Planetary Comparison",
            "தமிழ் ஜாதக உருவாக்கி",
            "இரண்டு சுயாதீன வானியல் கணக்கீட்டு முறைகள்",
            "top_nav_",
            "பட்டியல் / Main Menu",
            "Explore Detailed Sections",
            "பாலினம் / Gender",
            "Thirukanitha Ayanamsa",
            "Rahu / Ketu Mode",
            "நாடு / Country",
            "மாநிலம் / State",
            "மாவட்டம் / District",
        ):
            self.assertNotIn(excluded, app_src)

        from app import _format_tob_12h_parts, _hms24_to_12h_ampm, _normalize_dob_tob, _search_places_for_box

        self.assertEqual(_search_places_for_box("Ti"), [])
        tirun_hits = _search_places_for_box("Tirun")
        self.assertTrue(any("Tirunelveli" in lbl and val["country"] == "India" for lbl, val in tirun_hits))
        self.assertEqual(_normalize_dob_tob("7/12/2026", "05:20:00", "PM"), ("2026-12-07", "17:20:00"))
        self.assertEqual(_normalize_dob_tob("7/12/2026", "12:15:00", "AM"), ("2026-12-07", "00:15:00"))
        self.assertEqual(_hms24_to_12h_ampm("00:15:00"), ("12:15:00", "AM"))
        self.assertEqual(_hms24_to_12h_ampm("12:15:00"), ("12:15:00", "PM"))
        with self.assertRaises(ValueError):
            _normalize_dob_tob("7/12/2026", "T", "AM")
        with self.assertRaises(ValueError):
            _normalize_dob_tob("7/12/2026", "25:00:00", "AM")
        with self.assertRaises(ValueError):
            _normalize_dob_tob("31/02/2026", "11:20:00", "AM")
        self.assertEqual(_format_tob_12h_parts("17:20:00", "AM"), ("05:20:00", "PM"))
        self.assertEqual(_format_tob_12h_parts("00:15:00", "PM"), ("12:15:00", "AM"))

    def test_patrika_screenshot_component_html_and_shared_data(self) -> None:
        from charts.patrika_view import (
            build_patrika_data,
            render_dual_patrika_screenshot_button_html,
            render_patrika_screenshot_component_html,
        )

        birth = _sample_birth()
        birth.name = "</script><script>alert(1)</script>"
        vakya = VakyaEngine().calculate(birth)
        thiru = ThirukanithaEngine().calculate(birth)

        v_data = build_patrika_data(birth, vakya)
        t_data = build_patrika_data(birth, thiru)
        self.assertEqual(v_data["sys_title"], "நரசிம்மர் வாக்கிய பஞ்சாங்கம் - ஜன்ம பத்ரிகா")
        self.assertEqual(t_data["sys_title"], "நரசிம்மர் திருக்கணித பஞ்சாங்கம் - ஜன்ம பத்ரிகா")
        self.assertGreaterEqual(len(v_data["planet_rows"]), 10)  # type: ignore[arg-type]

        comp_v = render_patrika_screenshot_component_html(birth, vakya, lang="ta", compact=True)
        comp_t = render_patrika_screenshot_component_html(birth, thiru, lang="ta", compact=True)
        self.assertIn("நரசிம்மர் வாக்கிய பஞ்சாங்கம் - ஜன்ம பத்ரிகா", comp_v)
        self.assertIn("நரசிம்மர் திருக்கணித பஞ்சாங்கம் - ஜன்ம பத்ரிகா", comp_t)
        self.assertIn("_vakya_patrika.png", comp_v)
        self.assertIn("_thirukanitha_patrika.png", comp_t)
        self.assertIn("image/png", comp_v)
        self.assertNotIn("</script><script>alert(1)</script>", comp_v)
        self.assertNotIn("window.open", comp_v)
        self.assertNotIn("window.alert", comp_v)
        self.assertIn("ResizeObserver", comp_v)
        self.assertIn("overflow-x:auto", comp_v)
        self.assertIn("canvasHasVisibleInk", comp_v)
        self.assertIn("trimCanvasBottomWhitespace", comp_v)
        self.assertIn('clone.style.position = "static"', comp_v)
        self.assertNotIn('<div id="statusBanner"', comp_v)
        self.assertNotIn("பீஜத் திருத்தம் நிலுவையில்", comp_v)
        missing_chart = self._dummy_dummy_missing(SystemType.THIRUKANITHA) if hasattr(self, "_dummy_dummy_missing") else ChartResult(
            system=SystemType.THIRUKANITHA,
            system_label_ta="திருக்கணிதம் (Drik Ganita)",
            system_label_en="Thirukanitha (Drik Ganita)",
            ayanamsa_name="Lahiri",
            ayanamsa_deg=None,
            julian_day_ut=0.0,
            verification_status=VerificationStatus.MISSING_DEPENDENCY,
        )
        comp_missing = render_patrika_screenshot_component_html(birth, missing_chart, lang="ta", compact=True)
        self.assertIn('<div id="statusBanner"', comp_missing)
        self.assertLess(comp_missing.index('id="statusBanner"'), comp_missing.index('id="captureRoot"'))

        dual_btn = render_dual_patrika_screenshot_button_html(birth, thiru, vakya, lang="ta")
        self.assertIn("நரசிம்மர் திருக்கணித vs வாக்கியம்", dual_btn)
        self.assertIn("_narasimmar_thirukanitha_vs_vakya.png", dual_btn)
        self.assertIn("drawDualFallbackPngBlob", dual_btn)
        self.assertIn("canvasHasVisibleInk", dual_btn)
        self.assertIn("trimCanvasBottomWhitespace", dual_btn)
        self.assertIn("captureSingleCardCanvas", dual_btn)
        self.assertIn('box.style.position = "static"', dual_btn)
        self.assertIn("box.innerHTML = card.patrikaHtml;", dual_btn)
        self.assertNotIn("box.innerHTML = bannerDiv", dual_btn)
        self.assertNotIn("</script><script>alert(1)</script>", dual_btn)
        self.assertIn("text-align:center;", v_html := render_ics_patrika_html(birth, vakya, compact=True))
        self.assertNotIn("text-align:right; line-height:1.3; margin-left:auto;", v_html)
        self.assertIn('ctx.fillText("ஜனனீ ஜன்ம ஸௌக்யானாம்', comp_v)
        self.assertNotIn('ctx.textAlign = "right";\n      ctx.fillStyle = "#0d2b6b";', comp_v)
        self.assertIn('ctx.fillText("ஜனனீ ஜன்ம ஸௌக்யானாம்', dual_btn)
        self.assertNotIn('ctx.textAlign = "right";\n      ctx.fillStyle = "#0d2b6b";', dual_btn)

        server_path = ROOT_DIR.parent / "server.mjs"
        if server_path.exists():
            srv_src = server_path.read_text(encoding="utf-8")
            for token in (
                'id="dobDay"',
                'id="dobMonth"',
                'id="dobYear"',
                'id="tobHour"',
                'id="tobMin"',
                'id="tobSec"',
                'inputmode="numeric"',
                'id="view-home"',
                'id="view-gocharam"',
                'id="view-calendar"',
                'id="view-panchangam"',
                '"/api/gocharam"',
                '"/api/calendar"',
                '"/api/calendar/daily"',
                '"/api/places/detect"',
                'id="gocDay"',
                'id="gocHour"',
                'id="gocPlaceInput"',
                'id="calDay"',
                'id="calHour"',
                'id="calPlaceInput"',
                'id="calDailySheetContainer"',
                "np-tcal-sheet",
                "np-tcal-dual-grid",
                "compute_dual_daily_calendar_sheets",
                "detectInitialGeoCity",
                "இன்றைய கோச்சாரம்",
                "கோச்சார கட்டம்",
                "கோச்சார கிரக & நட்சத்திர நிலை",
                "goc-planet-table",
                "#f42f7e",
                "தமிழ் கேலண்டர்",
                "புதிய ஜாதகம்",
                "/assets/narasimmar_logo.jpg",
                "np-hero-banner",
                "நரசிம்மர் பஞ்சாங்கம்",
                "ஓம் நமோ",
                "theme-round-btn",
                'data-theme="dark"',
                "prefers-color-scheme: dark",
                "homeGlanceRows",
            ):
                self.assertIn(token, srv_src)
            self.assertNotIn('ctx.textAlign = "right";\n      ctx.fillStyle = "#0d2b6b";', srv_src)
            self.assertNotIn("Akshaya Lagna Paddati", srv_src)
            for forbidden in (
                "இராசிபலன்",
                "mahacalendar",
                "பணம் பேசத்",
                "பாரதியார் பிறந்த",
                "பூவரசன் குப்பம்",
                "calPrevDayBtn",
                "calTodayBtn",
                "calNextDayBtn",
                "calMonthlyDetails",
                "மாதாந்திர நாட்காட்டி",
                "◀ நேற்று",
                "நாளை ▶",
            ):
                self.assertNotIn(forbidden, srv_src)

        self.assertTrue((ROOT_DIR / "assets" / "narasimmar_logo.jpg").exists())
        app_src = (ROOT_DIR / "app.py").read_text(encoding="utf-8")
        self.assertIn("கோச்சார கட்டம்", app_src)
        self.assertIn("கோச்சார கிரக & நட்சத்திர நிலை", app_src)
        self.assertIn("goc_dob", app_src)
        self.assertIn("goc_tob", app_src)
        self.assertIn("goc_ampm", app_src)
        self.assertIn("compute_dual_daily_calendar_sheets", app_src)
        self.assertIn("cal_dob", app_src)
        self.assertIn("cal_tob", app_src)
        self.assertIn("cal_place_searchbox", app_src)
        self.assertIn("now_in_timezone", app_src)
        self.assertIn("_detect_default_place_for_request", app_src)
        self.assertIn("stToolbar", app_src)
        self.assertIn("stSidebarCollapsedControl", app_src)
        self.assertIn("np-main-title", app_src)
        self.assertIn("np-hero-banner", app_src)
        self.assertIn("np_hero_wrap", app_src)
        self.assertIn("நரசிம்மர் பஞ்சாங்கம்", app_src)
        self.assertIn("ஓம் நமோ", app_src)
        self.assertIn("np_theme_toggle", app_src)
        self.assertIn('st.session_state["np_theme"] = "dark"', app_src)
        self.assertIn("_load_logo_data_uri", app_src)
        self.assertIn("clamp(", app_src)
        self.assertIn('lang = "ta"', app_src)
        self.assertNotIn("np_lang_ctrl", app_src)
        self.assertNotIn("சரிபார்க்கப்பட்ட கணக்கீடு", app_src)
        self.assertNotIn("பீஜத் திருத்தம் நிலுவையில்", app_src)
        self.assertIn("#f42f7e", app_src)
        for forbidden in (
            "இராசிபலன்",
            "mahacalendar",
            "பணம் பேசத்",
            "பாரதியார் பிறந்த",
            "பூவரசன் குப்பம்",
            "cal_prev_day_btn",
            "cal_today_btn",
            "cal_next_day_btn",
            "மாதாந்திர நாட்காட்டி",
            "◀ நேற்று",
            "நாளை ▶",
        ):
            self.assertNotIn(forbidden, app_src)

    def test_gocharam_and_monthly_dual_tamil_calendar(self) -> None:
        from datetime import date as _date
        from panchangam.calendar_builder import (
            _make_birth_for_place,
            compute_chandrashtama,
            compute_dual_daily_calendar_sheets,
            compute_gocharam_payload,
            compute_gowri_day_timings,
            compute_monthly_dual_calendar,
            compute_monthly_thirukanitha_calendar,
            compute_saka_year,
            compute_shoolam_pariharam,
            compute_thirukanitha_daily_sheet,
            compute_vakya_daily_sheet,
            compute_vara_yogam_ta,
            compute_vedic_ritu_ta,
        )

        goc = compute_gocharam_payload(_make_birth_for_place("2026-12-09", "14:17:00"))
        self.assertTrue(goc["vakya"]["available"])
        self.assertEqual(len(goc["planet_comparison"]), 9)
        self.assertIn("rahukalam", goc["vakya"]["panchangam"])
        self.assertIn("nalla_neram", goc["vakya"]["panchangam"])
        self.assertEqual(len(goc["vakya"]["rasi_boxes"]), 12)
        self.assertIn("month_transits", goc["vakya"])
        self.assertIn("month_transits", goc["thirukanitha"])
        all_v_labels = [it["ta"] for items in goc["vakya"]["rasi_boxes"].values() for it in items]
        self.assertIn("சூரி", all_v_labels)
        self.assertIn("புதன்", all_v_labels)
        for tr in goc["vakya"]["month_transits"]:
            self.assertRegex(tr["label_ta"], r"^\d{2} - .+ - .+$")

        cal = compute_monthly_dual_calendar(2026, 12)
        self.assertEqual(cal["num_days"], 31)
        self.assertEqual(len(cal["days"]), 31)
        self.assertIn("கார்த்திகை", cal["tamil_months_vakya_ta"])
        self.assertIn("மார்கழி", cal["tamil_months_vakya_ta"])
        # December 2026 must contain at least one Pournami and one Amavasai marker
        all_marker_keys = {
            m["key"]
            for d in cal["days"]
            for m in d["vakya"]["markers"]
        }
        self.assertIn("pournami", all_marker_keys)
        self.assertIn("amavasai", all_marker_keys)
        self.assertIn("sankranti", all_marker_keys)

        # Verify pure Thirukanitham & Vakya daily calendar helper formulas
        self.assertEqual(compute_saka_year(_date(2026, 12, 11)), 1948)
        self.assertEqual(compute_saka_year(_date(2026, 1, 15)), 1947)
        self.assertEqual(compute_vedic_ritu_ta(7), "சரத் ருது")  # Vrischikam
        self.assertEqual(compute_shoolam_pariharam(4), ("மேற்கு", "வெல்லம்"))  # Friday
        self.assertEqual(compute_chandrashtama(19, 8), ("மிருகசீரிஷம்", "ரிஷபம்"))  # Pooradam -> Mrigasirsham
        self.assertEqual(compute_vara_yogam_ta(4, 19), "சித்த யோகம்")  # Fri + Pooradam
        gm, ge = compute_gowri_day_timings(4, 6.3333, 17.75)
        self.assertIn("-", gm)
        self.assertIn("-", ge)

        t_mcal = compute_monthly_thirukanitha_calendar(2026, 12)
        self.assertEqual(t_mcal["num_days"], 31)
        self.assertNotIn("vakya", t_mcal["days"][0])

        cal_b = _make_birth_for_place("2026-12-11", "05:34:08")
        v_sheet = compute_vakya_daily_sheet(cal_b)
        self.assertTrue(v_sheet["available"])
        self.assertEqual(v_sheet["engine_key"], "vakya")
        self.assertEqual(v_sheet["system_label_ta"], "வாக்கியம்")
        self.assertEqual(v_sheet["footer_title_ta"], "நரசிம்மர் வாக்கிய பஞ்சாங்கம்")
        self.assertEqual(v_sheet["hero"]["day_dd"], "11")
        self.assertEqual(v_sheet["hero"]["month_mm"], "12")
        self.assertEqual(v_sheet["hero"]["year_yy"], "26")
        self.assertEqual(v_sheet["header_summary"]["saka_year"], 1948)
        self.assertEqual(v_sheet["timings_grid"]["shoolam_ta"], "மேற்கு")
        self.assertEqual(len(v_sheet["mini_chart"]["rasi_boxes"]), 12)

        dual = compute_dual_daily_calendar_sheets(cal_b)
        self.assertTrue(dual["vakya"]["available"])
        self.assertEqual(dual["thirukanitha"]["engine_key"], "thirukanitha")
        self.assertEqual(dual["vakya"]["engine_key"], "vakya")

        sheet = compute_thirukanitha_daily_sheet(cal_b)
        try:
            import swisseph  # type: ignore # noqa: F401
            self.assertTrue(sheet["available"])
            self.assertEqual(sheet["hero"]["day_dd"], "11")
            self.assertEqual(sheet["hero"]["month_mm"], "12")
            self.assertEqual(sheet["hero"]["year_yy"], "26")
            self.assertEqual(sheet["header_summary"]["saka_year"], 1948)
        except ImportError:
            self.assertFalse(sheet["available"])
            self.assertEqual(sheet["verification_status"], "MISSING_DEPENDENCY")

    def test_patrika_pdf_generator_and_shared_data(self) -> None:
        from charts.patrika_view import build_patrika_data
        from pdf.jathagam_pdf import generate_patrika_pdf

        birth = _sample_birth()
        vakya = VakyaEngine().calculate(birth)
        thiru = ThirukanithaEngine().calculate(birth)
        v_data = build_patrika_data(birth, vakya)
        t_data = build_patrika_data(birth, thiru)
        self.assertEqual(v_data["sys_title"], "நரசிம்மர் வாக்கிய பஞ்சாங்கம் - ஜன்ம பத்ரிகா")
        self.assertEqual(t_data["sys_title"], "நரசிம்மர் திருக்கணித பஞ்சாங்கம் - ஜன்ம பத்ரிகா")
        self.assertGreaterEqual(len(v_data["planet_rows"]), 10)  # type: ignore[arg-type]

        try:
            import reportlab  # type: ignore # noqa: F401
        except ImportError:
            self.skipTest("reportlab not installed in this environment")

        pdf_v = generate_patrika_pdf(birth, vakya, lang="ta")
        pdf_t = generate_patrika_pdf(birth, thiru, lang="ta")
        self.assertTrue(pdf_v.startswith(b"%PDF-"))
        self.assertTrue(pdf_t.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_v), 2000)
        self.assertGreater(len(pdf_t), 2000)


if __name__ == "__main__":
    unittest.main()
