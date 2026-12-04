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
from charts.south_indian import group_planets_by_rasi, render_south_indian_html
from comparison.diff_engine import compare_charts
from dasa.vimshottari import compute_vimshottari_dasa
from db.storage import (
    delete_birth_record,
    get_latest_snapshots,
    init_db,
    list_birth_records,
    save_birth_record,
    save_chart_snapshot,
)
from engines.constants import (
    nakshatra_from_longitude,
    navamsa_rasi_from_longitude,
    normalize_deg,
    rasi_from_longitude,
)
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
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
        # Mesham (Fire sign, 0°) starts D9 from Mesham (0)
        self.assertEqual(navamsa_rasi_from_longitude(1.0)[0], 0)
        # Rishabam (Earth sign, 30°..60°) starts D9 from Makaram (9)
        self.assertEqual(navamsa_rasi_from_longitude(31.0)[0], 9)
        # Mithunam (Air sign, 60°..90°) starts D9 from Thulam (6)
        self.assertEqual(navamsa_rasi_from_longitude(61.0)[0], 6)
        # Kadagam (Water sign, 90°..120°) starts D9 from Kadagam (3)
        self.assertEqual(navamsa_rasi_from_longitude(91.0)[0], 3)

    def test_vimshottari_total_120_years_and_balance(self) -> None:
        # Moon at exact start of Ashwini (0.0°) -> full Ketu 7 years balance
        dasa_start = compute_vimshottari_dasa("2000-01-01", 0.0)
        self.assertEqual(dasa_start.dasa_lord_en, "Ketu")
        self.assertEqual(dasa_start.balance_years, 7)
        self.assertEqual(len(dasa_start.mahadasas), 9)
        self.assertEqual(len(dasa_start.mahadasas[0].bhuktis), 9)
        total_years = sum(m.years for m in dasa_start.mahadasas)
        self.assertAlmostEqual(total_years, 120.0, places=3)

        # Midpoint of Ashwini (6.66666°) -> half Ketu = 3.5 years balance
        dasa_mid = compute_vimshottari_dasa("2000-01-01", 360.0 / 54.0)
        self.assertEqual(dasa_mid.balance_years, 3)
        self.assertAlmostEqual(sum(m.years for m in dasa_mid.mahadasas), 116.5, places=1)


class TestGeoAndPanchangam(unittest.TestCase):
    def test_geo_catalog_and_dst(self) -> None:
        chennai = find_place("Chennai")
        self.assertIsNotNone(chennai)
        self.assertIn("Madurai", get_districts("India", "Tamil Nadu"))

        # New York in July has DST +1h over UTC-5
        std, dst = compute_timezone_offsets("America/New_York", "2024-07-04", "12:00:00", -5.0)
        self.assertEqual(std, -5.0)
        self.assertEqual(dst, 1.0)

    def test_tamil_panchangam_chithirai_vaikasi_thithi(self) -> None:
        birth = _sample_birth()
        # Sun at 30.5° (Vaikasi), Moon at 205.5° (175° ahead -> 168°..180° Pournami)
        p = compute_tamil_panchangam(birth, 30.5, 205.5, "05:50:00 AM", "06:28:00 PM")
        self.assertEqual(p.tamil_month_ta, "வைகாசி")
        self.assertEqual(p.thithi_ta, "பௌர்ணமி")
        self.assertEqual(p.ayanam_en, "Uttarayanam")
        # At 180° elongation (210.5°), Krishna Paksha Prathama begins
        p2 = compute_tamil_panchangam(birth, 30.5, 210.5, "05:50:00 AM", "06:28:00 PM")
        self.assertEqual(p2.thithi_ta, "பிரதமை")
        self.assertIn("Krishna", p2.paksham_en)


class TestIndependentEnginesAndHonestyFlags(unittest.TestCase):
    def test_vakya_honestly_flags_missing_authentic_tables(self) -> None:
        engine = VakyaEngine(tables_dir=Path(tempfile.mkdtemp()))
        res = engine.calculate(_sample_birth())
        self.assertEqual(res.system, SystemType.VAKYA)
        self.assertEqual(res.verification_status, VerificationStatus.SOURCE_DATA_REQUIRED)
        codes = {f.code for f in res.flags}
        self.assertIn("MISSING_VARARUCI_CHANDRAVAKYA_248", codes)
        self.assertIn("MISSING_VAKYA_BIJA_AND_MANDAPHLA", codes)
        self.assertIn("MISSING_VAKYA_RASIMANA_LAGNA", codes)
        # Lagna must stay unverified rather than invented when Rasimana is absent
        self.assertFalse(res.planets["lagna"].source_verified)
        self.assertIsNone(res.planets["lagna"].longitude_deg)

    def test_vakya_accepts_supplied_reference_tables(self) -> None:
        tmp_dir = Path(tempfile.mkdtemp())
        (tmp_dir / "vararuci_chandravakya_248.json").write_text(
            json.dumps({"anchor_ahargana": 0.0, "vakyas": [float((i * 13) % 360) for i in range(248)]}),
            encoding="utf-8",
        )
        (tmp_dir / "vakya_bija_and_mandaphala.json").write_text(
            json.dumps({"bija_deg_offsets": {"sun": 0.1, "moon": 0.2}}),
            encoding="utf-8",
        )
        (tmp_dir / "vakya_lagna_rasimana.json").write_text(
            json.dumps({"mean_sunrise_hour": 6.0, "rasi_durations_minutes": [120.0] * 12}),
            encoding="utf-8",
        )
        res = VakyaEngine(tables_dir=tmp_dir).calculate(_sample_birth())
        self.assertEqual(res.verification_status, VerificationStatus.VERIFIED)
        self.assertTrue(res.planets["lagna"].source_verified)
        self.assertIsNotNone(res.planets["lagna"].longitude_deg)

    def test_thirukanitha_behavior_with_or_without_swisseph(self) -> None:
        res = ThirukanithaEngine().calculate(_sample_birth())
        try:
            import swisseph  # type: ignore # noqa: F401
            self.assertEqual(res.verification_status, VerificationStatus.VERIFIED)
            self.assertIn("sun", res.planets)
            self.assertEqual(len(res.bhavas), 12)
        except ImportError:
            self.assertEqual(res.verification_status, VerificationStatus.MISSING_DEPENDENCY)
            self.assertEqual(res.flags[0].code, "MISSING_SWISSEPH")


class TestComparisonChartsAndSqlitePersistence(unittest.TestCase):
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

    def test_comparison_highlights_rasi_and_nakshatra_differences(self) -> None:
        thiru = self._dummy_chart(SystemType.THIRUKANITHA, 29.8)  # Mesham / Krittika 1
        vakya = self._dummy_chart(SystemType.VAKYA, 30.2)         # Rishabam / Krittika 2
        rows = compare_charts(thiru, vakya)
        by_key = {r.field_key: r for r in rows}
        self.assertTrue(by_key["rasi"].has_difference)
        self.assertTrue(by_key["pada"].has_difference)
        self.assertTrue(by_key["moon"].has_difference)

        html = render_south_indian_html(thiru)
        self.assertIn("மேஷம்", html)
        self.assertIn("மீனம்", html)
        boxes = group_planets_by_rasi(thiru)
        self.assertIn("சந்", boxes[0])

    def test_sqlite_round_trip_and_api_bridge(self) -> None:
        tmp_db = Path(tempfile.mkdtemp()) / "test_jathagam.db"
        init_db(tmp_db)
        birth = _sample_birth()
        rec_id = save_birth_record(tmp_db, birth)
        records = list_birth_records(tmp_db)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].name, "Arun Kumar")

        vakya = VakyaEngine().calculate(birth)
        save_chart_snapshot(tmp_db, rec_id, vakya)
        snaps = get_latest_snapshots(tmp_db, rec_id)
        self.assertIn("vakya", snaps)

        delete_birth_record(tmp_db, rec_id)
        self.assertEqual(len(list_birth_records(tmp_db)), 0)

        payload = calculate_jathagam_payload(
            {
                "name": "Bridge Test",
                "date_of_birth": "1995-05-15",
                "time_of_birth": "06:30:00",
            }
        )
        self.assertIn("thirukanitha", payload)
        self.assertIn("vakya", payload)
        self.assertIn("comparison", payload)


if __name__ == "__main__":
    unittest.main()
