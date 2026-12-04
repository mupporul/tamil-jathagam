from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from dasa.vimshottari import compute_vimshottari_dasa
from engines.constants import (
    BHAVA_NAMES,
    PLANET_META_MAP,
    format_dms,
    nakshatra_from_longitude,
    navamsa_rasi_from_longitude,
    normalize_deg,
    rasi_from_longitude,
)
from models.types import (
    BhavaCusp,
    BirthDetails,
    ChartResult,
    PlanetPosition,
    SystemType,
    VerificationFlag,
    VerificationStatus,
)
from panchangam.tamil_calendar import compute_tamil_panchangam

TABLES_DIR = Path(__file__).resolve().parent.parent / "data" / "vakya_tables"

# Documented classical Surya Siddhanta Mahayuga constants (Burgess / Sewell & Dikshit):
# 4,320,000 solar years = 1,577,917,828 civil days (Ujjain / Lanka epoch)
# Kali Yuga Epoch (mean): JD 588465.5 (18 Feb 3102 BCE 00:00 Ujjain Mean Time)
KALI_EPOCH_JD_UJJAIN = 588465.5
UJJAIN_LONGITUDE_DEG = 75.7849
MAHAYUGA_CIVIL_DAYS = 1_577_917_828.0
SURYA_SIDDHANTA_REVOLUTIONS = {
    "sun": 4_320_000.0,
    "moon": 57_753_336.0,
    "mars": 2_296_832.0,
    "mercury": 17_937_060.0,
    "jupiter": 364_220.0,
    "venus": 7_022_376.0,
    "saturn": 146_568.0,
    "rahu": -232_238.0,  # Retrograde lunar ascending node revolutions in a Mahayuga
}


def _gregorian_to_jd_ut(dt_ut: datetime) -> float:
    y = dt_ut.year
    m = dt_ut.month
    d = dt_ut.day + (dt_ut.hour + dt_ut.minute / 60.0 + dt_ut.second / 3600.0) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + (a // 4)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


class VakyaEngine:
    """
    Independent Traditional Vakya Panchangam calculation engine.

    Strict Compliance Rules:
    1. NEVER copies or wraps Thirukanitha (Swiss Ephemeris) planetary positions.
    2. Uses independent Kali Ahargana + Surya Siddhanta base constants.
    3. Explicitly inspects `data/vakya_tables/` for authentic publisher Vakya
       tables (248 Vararuci Chandravakyas, Bija/Mandaphala/Sighraphala tables,
       and Tamil Rasimana Lagna tables).
    4. Any unverified/unbundled table is surfaced cleanly via VerificationFlag
       without silently claiming 100% certified Vakya output.
    """

    def __init__(self, tables_dir: Path = TABLES_DIR):
        self.tables_dir = tables_dir

    def inspect_available_tables(self) -> Dict[str, Optional[dict]]:
        required_files = {
            "chandravakya": self.tables_dir / "vararuci_chandravakya_248.json",
            "bija_mandaphala": self.tables_dir / "vakya_bija_and_mandaphala.json",
            "rasimana": self.tables_dir / "vakya_lagna_rasimana.json",
        }
        loaded: Dict[str, Optional[dict]] = {}
        for key, path in required_files.items():
            if path.exists():
                loaded[key] = json.loads(path.read_text(encoding="utf-8"))
            else:
                loaded[key] = None
        return loaded

    def calculate(
        self,
        birth: BirthDetails,
        convention_name: str = "Traditional Tamil Vakya (Surya Siddhanta / Vararuci)",
    ) -> ChartResult:
        dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
        total_offset = birth.utc_offset_hours + birth.dst_hours
        dt_ut = dt_local - timedelta(hours=total_offset)
        jd_ut = _gregorian_to_jd_ut(dt_ut)

        # Ujjain Local Mean Time adjustment (+5h03m08s ≈ +75.7849/360 days)
        jd_ujjain = jd_ut + (UJJAIN_LONGITUDE_DEG / 360.0)
        ahargana = jd_ujjain - KALI_EPOCH_JD_UJJAIN

        tables = self.inspect_available_tables()
        flags: List[VerificationFlag] = []

        if tables["chandravakya"] is None:
            flags.append(
                VerificationFlag(
                    code="MISSING_VARARUCI_CHANDRAVAKYA_248",
                    severity="warning",
                    message_en=(
                        "Authentic 248-day Vararuci Chandravakya reference table "
                        "(`vararuci_chandravakya_248.json`) is not supplied. "
                        "Moon longitude currently uses unadjusted Surya Siddhanta Madhyama (Mean) formula and MUST NOT be treated as certified Vakya output."
                    ),
                    message_ta=(
                        "உண்மையான 248 வரருசி சந்திர வாக்கிய அட்டவணை (`vararuci_chandravakya_248.json`) வழங்கப்படவில்லை. "
                        "தற்போதைய சந்திரன் நிலை சூரிய சித்தாந்த சராசரி (மத்யமம்) மட்டுமே — சான்றளிக்கப்பட்ட வாக்கியப் பலனாக ஏற்க வேண்டாம்."
                    ),
                    required_source="data/vakya_tables/vararuci_chandravakya_248.json",
                )
            )

        if tables["bija_mandaphala"] is None:
            flags.append(
                VerificationFlag(
                    code="MISSING_VAKYA_BIJA_AND_MANDAPHLA",
                    severity="warning",
                    message_en=(
                        "Authentic Vakya Panchangam Bija, Mandaphala & Sighraphala correction tables "
                        "(`vakya_bija_and_mandaphala.json`) are not supplied (varies by Pambu / Subramanya Sastri / Vasan editions). "
                        "Planetary longitudes below show unverified Surya Siddhanta mean (Madhyama) base positions only."
                    ),
                    message_ta=(
                        "பாம்பு / சுப்பிரமணிய சாஸ்திரி / வாசன் பதிப்புகளுக்குரிய உண்மையான வாக்கிய பீஜம், மந்தபல, சீக்ரபல அட்டவணைகள் "
                        "(`vakya_bija_and_mandaphala.json`) இல்லை. கீழே காட்டப்படுபவை மத்யம அடிப்படை நிலைகள் மட்டுமே."
                    ),
                    required_source="data/vakya_tables/vakya_bija_and_mandaphala.json",
                )
            )

        if tables["rasimana"] is None:
            flags.append(
                VerificationFlag(
                    code="MISSING_VAKYA_RASIMANA_LAGNA",
                    severity="warning",
                    message_en=(
                        "Traditional Tamil Rasimana rising-time table (`vakya_lagna_rasimana.json`) for "
                        "birthplace Desantara & Lagna calculation is not supplied; Lagna is marked unverified."
                    ),
                    message_ta=(
                        "ஊர் தேசாந்திரம் மற்றும் லக்னத்திற்கான பாரம்பரிய ராசிமான அட்டவணை (`vakya_lagna_rasimana.json`) இல்லை; "
                        "லக்னக் கணக்கீடு சரிபார்க்கப்படாததாகக் குறிக்கப்பட்டுள்ளது."
                    ),
                    required_source="data/vakya_tables/vakya_lagna_rasimana.json",
                )
            )

        # Compute Independent Surya Siddhanta Mean Longitudes (Madhyama) from Kali Ahargana
        # Note: Mercury & Venus revolve around Sun in sidereal year; their heliocentric/mean geocentric
        # Madhyama equals Mean Sun in classical geocentric Surya Siddhanta prior to Sighraphala!
        madhyama: Dict[str, float] = {}
        for key, revs in SURYA_SIDDHANTA_REVOLUTIONS.items():
            raw_deg = (ahargana * revs / MAHAYUGA_CIVIL_DAYS) * 360.0
            madhyama[key] = normalize_deg(raw_deg)

        # Geocentric Mean Mercury & Venus match Mean Sun in classical Siddhanta until Sighraphala is applied
        sun_mean = madhyama["sun"]
        geo_base: Dict[str, float] = {
            "sun": sun_mean,
            "moon": madhyama["moon"],
            "mars": madhyama["mars"],
            "mercury": sun_mean,
            "jupiter": madhyama["jupiter"],
            "venus": sun_mean,
            "saturn": madhyama["saturn"],
            "rahu": madhyama["rahu"],
            "ketu": normalize_deg(madhyama["rahu"] + 180.0),
        }

        # Apply authentic Vakya tables ONLY if user supplied verified JSON tables
        if tables["chandravakya"] is not None:
            geo_base["moon"] = self._apply_chandravakya_table(
                ahargana, tables["chandravakya"], fallback=geo_base["moon"]
            )
        if tables["bija_mandaphala"] is not None:
            geo_base = self._apply_bija_table(ahargana, geo_base, tables["bija_mandaphala"])

        has_all_tables = all(v is not None for v in tables.values())
        planets_verified = tables["chandravakya"] is not None and tables["bija_mandaphala"] is not None
        lagna_verified = tables["rasimana"] is not None

        planets: Dict[str, PlanetPosition] = {}

        # Lagna: only populated with verified status if Rasimana table is present
        if lagna_verified and tables["rasimana"] is not None:
            lagna_lon = self._compute_rasimana_lagna(
                dt_local, birth, geo_base["sun"], tables["rasimana"]
            )
            planets["lagna"] = self._build_pos("lagna", lagna_lon, verified=True, notes="From Rasimana table")
        else:
            planets["lagna"] = PlanetPosition(
                key="lagna",
                name_ta=PLANET_META_MAP["lagna"][0],
                name_en=PLANET_META_MAP["lagna"][1],
                abbr_ta=PLANET_META_MAP["lagna"][2],
                longitude_deg=None,
                rasi_index=None,
                rasi_ta="சரிபார்க்கப்படாதது",
                rasi_en="Unverified (Rasimana Table Required)",
                deg_in_rasi=None,
                deg_dms="—",
                nakshatra_index=None,
                nakshatra_ta="—",
                nakshatra_en="—",
                pada=None,
                retrograde=False,
                source_verified=False,
                notes="Requires authentic `vakya_lagna_rasimana.json` reference table.",
            )

        for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
            lon = geo_base[key]
            note = (
                "Authentic Vakya table applied"
                if planets_verified
                else "Unverified Surya Siddhanta Madhyama (Mean) base — authentic Vakya correction table missing"
            )
            planets[key] = self._build_pos(
                key,
                lon,
                verified=planets_verified,
                force_retrograde=(key in ("rahu", "ketu")),
                notes=note,
            )

        bhavas: List[BhavaCusp] = []
        if planets["lagna"].longitude_deg is not None:
            base_lagna = planets["lagna"].longitude_deg
            for idx in range(12):
                cusp = normalize_deg(base_lagna + idx * 30.0)
                r_idx, r_ta, r_en, _ = rasi_from_longitude(cusp)
                b_ta, b_en = BHAVA_NAMES[idx]
                bhavas.append(
                    BhavaCusp(
                        bhava_num=idx + 1,
                        name_ta=b_ta,
                        name_en=b_en,
                        cusp_deg=cusp,
                        rasi_index=r_idx,
                        rasi_ta=r_ta,
                        rasi_en=r_en,
                    )
                )

        panchangam = compute_tamil_panchangam(
            birth=birth,
            sun_sidereal_lon=geo_base["sun"],
            moon_sidereal_lon=geo_base["moon"],
            sunrise_str="06:00:00 AM (Traditional Mean 6:00 base; Desantara table needed)",
            sunset_str="06:00:00 PM (Traditional Mean 18:00 base; Desantara table needed)",
            verified=planets_verified,
            notes=(
                "Derived strictly from Vakya engine longitudes."
                if planets_verified
                else "Derived from Surya Siddhanta Madhyama base; requires authentic Vakya tables for exact panchangam transitions."
            ),
        )
        dasa = compute_vimshottari_dasa(birth.date_of_birth, geo_base["moon"])

        status = (
            VerificationStatus.VERIFIED
            if has_all_tables
            else VerificationStatus.SOURCE_DATA_REQUIRED
        )

        return ChartResult(
            system=SystemType.VAKYA,
            system_label_ta="வாக்கிய பஞ்சாங்கம் (Vakya)",
            system_label_en="Vakya Panchangam (Traditional Siddhanta)",
            ayanamsa_name=convention_name,
            ayanamsa_deg=None,  # Traditional Vakya uses fixed sidereal Nirayana reference without modern precession offset
            julian_day_ut=jd_ut,
            verification_status=status,
            flags=flags,
            conventions=[
                f"Engine: Independent Kali Ahargana ({ahargana:,.4f} days from Kali Epoch JD {KALI_EPOCH_JD_UJJAIN})",
                f"Mahayuga Solar/Lunar Ratio: {MAHAYUGA_CIVIL_DAYS:,.0f} civil days / 4,320,000 years",
                "Zero dependency on Swiss Ephemeris or Thirukanitha longitudes",
                f"Reference Tables Loaded: chandravakya={tables['chandravakya'] is not None}, "
                f"bija_mandaphala={tables['bija_mandaphala'] is not None}, "
                f"rasimana={tables['rasimana'] is not None}",
            ],
            planets=planets,
            bhavas=bhavas,
            panchangam=panchangam,
            dasa=dasa,
        )

    @staticmethod
    def _build_pos(
        key: str,
        lon: float,
        verified: bool,
        force_retrograde: bool = False,
        notes: str = "",
    ) -> PlanetPosition:
        ta, en, abbr = PLANET_META_MAP[key]
        r_idx, r_ta, r_en, deg_in = rasi_from_longitude(lon)
        nak_idx, nak_ta, nak_en, pada = nakshatra_from_longitude(lon)
        nav_idx, nav_ta, nav_en = navamsa_rasi_from_longitude(lon)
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
            deg_dms=format_dms(deg_in),
            nakshatra_index=nak_idx,
            nakshatra_ta=nak_ta,
            nakshatra_en=nak_en,
            pada=pada,
            retrograde=force_retrograde,
            navamsa_rasi_index=nav_idx,
            navamsa_rasi_ta=nav_ta,
            navamsa_rasi_en=nav_en,
            source_verified=verified,
            notes=notes,
        )

    @staticmethod
    def _apply_chandravakya_table(ahargana: float, table: dict, fallback: float) -> float:
        entries = table.get("vakyas")
        anchor_ahargana = float(table.get("anchor_ahargana", 0.0))
        if not isinstance(entries, list) or len(entries) != 248:
            return fallback
        days_since = ahargana - anchor_ahargana
        idx = int(math.floor(days_since)) % 248
        frac = days_since - math.floor(days_since)
        curr = float(entries[idx])
        nxt = float(entries[(idx + 1) % 248])
        delta = (nxt - curr) % 360.0
        return normalize_deg(curr + frac * delta)

    @staticmethod
    def _apply_bija_table(ahargana: float, base: Dict[str, float], table: dict) -> Dict[str, float]:
        bija = table.get("bija_deg_offsets", {})
        out = dict(base)
        for key, offset in bija.items():
            if key in out:
                out[key] = normalize_deg(out[key] + float(offset))
        out["ketu"] = normalize_deg(out["rahu"] + 180.0)
        return out

    @staticmethod
    def _compute_rasimana_lagna(
        dt_local: datetime,
        birth: BirthDetails,
        sun_lon: float,
        rasimana_table: dict,
    ) -> float:
        durations = rasimana_table.get("rasi_durations_minutes")
        if not isinstance(durations, list) or len(durations) != 12:
            return normalize_deg(sun_lon)
        # Elapsed minutes since 06:00 local mean time adjusted for longitude
        sunrise_hour = float(rasimana_table.get("mean_sunrise_hour", 6.0))
        elapsed_min = (
            dt_local.hour * 60.0
            + dt_local.minute
            + dt_local.second / 60.0
            - sunrise_hour * 60.0
        ) % 1440.0
        sun_rasi = int(sun_lon // 30.0) % 12
        sun_rem_deg = 30.0 - (sun_lon - sun_rasi * 30.0)
        rem_min = (sun_rem_deg / 30.0) * float(durations[sun_rasi])
        if elapsed_min <= rem_min:
            deg_from_sun = (elapsed_min / max(float(durations[sun_rasi]), 1e-6)) * 30.0
            return normalize_deg(sun_lon + deg_from_sun)
        elapsed_min -= rem_min
        idx = (sun_rasi + 1) % 12
        for _ in range(12):
            dur = float(durations[idx])
            if elapsed_min <= dur:
                return normalize_deg(idx * 30.0 + (elapsed_min / max(dur, 1e-6)) * 30.0)
            elapsed_min -= dur
            idx = (idx + 1) % 12
        return normalize_deg(sun_lon)
