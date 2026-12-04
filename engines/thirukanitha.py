from __future__ import annotations

from datetime import datetime, timedelta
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


def _local_to_ut_datetime(birth: BirthDetails) -> datetime:
    dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
    total_offset = birth.utc_offset_hours + birth.dst_hours
    return dt_local - timedelta(hours=total_offset)


def _format_ut_to_local(jd_ut: float, birth: BirthDetails, swe_module) -> str:
    year, month, day, ut_hour = swe_module.revjul(jd_ut)
    dt_ut = datetime(year, month, day) + timedelta(hours=ut_hour)
    dt_loc = dt_ut + timedelta(hours=(birth.utc_offset_hours + birth.dst_hours))
    return dt_loc.strftime("%I:%M:%S %p")


class ThirukanithaEngine:
    """
    Independent Drik Ganita (Thirukanitha) astronomical calculation engine
    powered by Swiss Ephemeris (pyswisseph).
    Never shares planetary tables or positions with the Vakya engine.
    """

    AYANAMSA_MODES = {
        "Lahiri / Chitrapaksha": "SIDM_LAHIRI",
        "KP (Krishnamurti)": "SIDM_KRISHNAMURTI",
        "Raman": "SIDM_RAMAN",
    }

    def calculate(
        self,
        birth: BirthDetails,
        ayanamsa_label: str = "Lahiri / Chitrapaksha",
        use_true_node: bool = True,
    ) -> ChartResult:
        try:
            import swisseph as swe  # type: ignore
        except ImportError:
            return ChartResult(
                system=SystemType.THIRUKANITHA,
                system_label_ta="திருக்கணிதம் (Drik Ganita)",
                system_label_en="Thirukanitha Panchangam (Drik Ganita)",
                ayanamsa_name=ayanamsa_label,
                ayanamsa_deg=None,
                julian_day_ut=None,
                verification_status=VerificationStatus.MISSING_DEPENDENCY,
                flags=[
                    VerificationFlag(
                        code="MISSING_SWISSEPH",
                        severity="error",
                        message_en=(
                            "pyswisseph (Swiss Ephemeris) is not installed in this Python runtime. "
                            "Install `pip install pyswisseph` to compute verified Drik Ganita positions."
                        ),
                        message_ta=(
                            "இந்த Python சூழலில் pyswisseph (Swiss Ephemeris) நிறுவப்படவில்லை. "
                            "திருக்கணிதக் கணக்கீட்டிற்கு `pip install pyswisseph` நிறுவவும்."
                        ),
                        required_source="pyswisseph>=2.10.3.2",
                    )
                ],
                conventions=[
                    "Drik Ganita engine strictly requires Swiss Ephemeris; never fabricates dummy positions."
                ],
            )

        sidm_attr = self.AYANAMSA_MODES.get(ayanamsa_label, "SIDM_LAHIRI")
        swe.set_sid_mode(getattr(swe, sidm_attr), 0, 0)

        dt_ut = _local_to_ut_datetime(birth)
        ut_hours = dt_ut.hour + dt_ut.minute / 60.0 + dt_ut.second / 3600.0
        jd_ut = swe.julday(dt_ut.year, dt_ut.month, dt_ut.day, ut_hours)
        ayanamsa_deg = float(swe.get_ayanamsa_ut(jd_ut))

        flags_calc = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
        body_map = {
            "sun": swe.SUN,
            "moon": swe.MOON,
            "mars": swe.MARS,
            "mercury": swe.MERCURY,
            "jupiter": swe.JUPITER,
            "venus": swe.VENUS,
            "saturn": swe.SATURN,
            "rahu": swe.TRUE_NODE if use_true_node else swe.MEAN_NODE,
        }

        planets: Dict[str, PlanetPosition] = {}

        # 1. Ascendant (Lagna) & 12 Bhava Cusps (Whole/Equal or Placidus Sidereal)
        cusps, ascmc = swe.houses_ex(jd_ut, birth.latitude, birth.longitude, b"P", flags_calc)
        lagna_lon = normalize_deg(float(ascmc[0]))
        planets["lagna"] = self._build_planet_pos("lagna", lagna_lon, speed=None)

        bhavas: List[BhavaCusp] = []
        for idx in range(12):
            cusp_deg = normalize_deg(float(cusps[idx]))
            r_idx, r_ta, r_en, _ = rasi_from_longitude(cusp_deg)
            b_ta, b_en = BHAVA_NAMES[idx]
            bhavas.append(
                BhavaCusp(
                    bhava_num=idx + 1,
                    name_ta=b_ta,
                    name_en=b_en,
                    cusp_deg=cusp_deg,
                    rasi_index=r_idx,
                    rasi_ta=r_ta,
                    rasi_en=r_en,
                )
            )

        # 2. Sun .. Rahu
        for key, body_id in body_map.items():
            res, _retflag = swe.calc_ut(jd_ut, body_id, flags_calc)
            lon = normalize_deg(float(res[0]))
            speed = float(res[3])
            planets[key] = self._build_planet_pos(key, lon, speed=speed)

        # 3. Ketu (exact 180° opposite Rahu)
        rahu_lon = planets["rahu"].longitude_deg or 0.0
        ketu_lon = normalize_deg(rahu_lon + 180.0)
        planets["ketu"] = self._build_planet_pos(
            "ketu",
            ketu_lon,
            speed=planets["rahu"].speed_deg_per_day,
            force_retrograde=True,
        )

        # 4. Sunrise & Sunset at birthplace
        sunrise_str = "—"
        sunset_str = "—"
        try:
            geopos = (birth.longitude, birth.latitude, 0.0)
            jd_midnight_ut = jd_ut - (ut_hours / 24.0)
            rs_rise = swe.rise_trans(jd_midnight_ut, swe.SUN, swe.CALC_RISE | swe.BIT_DISC_CENTER, geopos)
            rs_set = swe.rise_trans(jd_midnight_ut, swe.SUN, swe.CALC_SET | swe.BIT_DISC_CENTER, geopos)
            if rs_rise[0] >= 0:
                sunrise_str = _format_ut_to_local(rs_rise[1][0], birth, swe)
            if rs_set[0] >= 0:
                sunset_str = _format_ut_to_local(rs_set[1][0], birth, swe)
        except Exception:
            pass

        # 5. Panchangam & Vimshottari Dasa
        sun_lon = planets["sun"].longitude_deg or 0.0
        moon_lon = planets["moon"].longitude_deg or 0.0
        panchangam = compute_tamil_panchangam(
            birth=birth,
            sun_sidereal_lon=sun_lon,
            moon_sidereal_lon=moon_lon,
            sunrise_str=sunrise_str,
            sunset_str=sunset_str,
            verified=True,
            notes="Computed from Swiss Ephemeris sidereal longitudes.",
        )
        dasa = compute_vimshottari_dasa(birth.date_of_birth, moon_lon)

        return ChartResult(
            system=SystemType.THIRUKANITHA,
            system_label_ta="திருக்கணிதம் (Drik Ganita)",
            system_label_en="Thirukanitha Panchangam (Drik Ganita)",
            ayanamsa_name=ayanamsa_label,
            ayanamsa_deg=ayanamsa_deg,
            julian_day_ut=jd_ut,
            verification_status=VerificationStatus.VERIFIED,
            flags=[],
            conventions=[
                f"Engine: Swiss Ephemeris (pyswisseph) · Sidereal Ayanamsa: {ayanamsa_label}",
                f"Node mode: {'True Node' if use_true_node else 'Mean Node'}",
                "House cusps: Placidus Sidereal; D1/D9: Whole-sign South Indian & Parashara Navamsa",
                "Birth local time converted to UT using explicit UTC offset + DST adjustment",
            ],
            planets=planets,
            bhavas=bhavas,
            panchangam=panchangam,
            dasa=dasa,
        )

    @staticmethod
    def _build_planet_pos(
        key: str,
        lon: float,
        speed: Optional[float],
        force_retrograde: bool = False,
    ) -> PlanetPosition:
        ta, en, abbr = PLANET_META_MAP[key]
        r_idx, r_ta, r_en, deg_in = rasi_from_longitude(lon)
        nak_idx, nak_ta, nak_en, pada = nakshatra_from_longitude(lon)
        nav_idx, nav_ta, nav_en = navamsa_rasi_from_longitude(lon)
        is_retro = force_retrograde or (speed is not None and speed < 0 and key not in ("sun", "moon", "lagna"))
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
            retrograde=is_retro,
            navamsa_rasi_index=nav_idx,
            navamsa_rasi_ta=nav_ta,
            navamsa_rasi_en=nav_en,
            speed_deg_per_day=speed,
            source_verified=True,
        )
