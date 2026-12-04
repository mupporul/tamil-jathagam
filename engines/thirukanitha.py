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

        # 4. Sunrise & Sunset at birthplace (anchored strictly to birth's local midnight)
        sunrise_str = "—"
        sunset_str = "—"
        sunrise_hour: Optional[float] = None
        sunset_hour: Optional[float] = None
        dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
        total_offset = birth.utc_offset_hours + birth.dst_hours
        dt_local_mid_ut = dt_local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=total_offset)
        jd_local_mid_ut = swe.julday(
            dt_local_mid_ut.year,
            dt_local_mid_ut.month,
            dt_local_mid_ut.day,
            dt_local_mid_ut.hour + dt_local_mid_ut.minute / 60.0 + dt_local_mid_ut.second / 3600.0,
        )

        jd_rise_today: Optional[float] = None
        jd_set_today: Optional[float] = None
        try:
            geopos = (birth.longitude, birth.latitude, 0.0)
            rs_rise = swe.rise_trans(jd_local_mid_ut, swe.SUN, swe.CALC_RISE | swe.BIT_DISC_CENTER, geopos)
            rs_set = swe.rise_trans(jd_local_mid_ut, swe.SUN, swe.CALC_SET | swe.BIT_DISC_CENTER, geopos)
            if rs_rise[0] >= 0:
                jd_rise_today = float(rs_rise[1][0])
                sunrise_str = _format_ut_to_local(jd_rise_today, birth, swe)
                sunrise_hour = (jd_rise_today - jd_local_mid_ut) * 24.0
            if rs_set[0] >= 0:
                jd_set_today = float(rs_set[1][0])
                sunset_str = _format_ut_to_local(jd_set_today, birth, swe)
                sunset_hour = (jd_set_today - jd_local_mid_ut) * 24.0
        except Exception:
            pass

        # 4b. Mandi (Gulika) = Ascendant at end of Saturn's 1/8th Yama segment (daytime or nighttime)
        if jd_rise_today is not None and jd_set_today is not None:
            try:
                day_frac = {6: 7 / 8, 0: 6 / 8, 1: 5 / 8, 2: 4 / 8, 3: 3 / 8, 4: 2 / 8, 5: 1 / 8}
                night_frac = {6: 3 / 8, 0: 2 / 8, 1: 1 / 8, 2: 7 / 8, 3: 6 / 8, 4: 5 / 8, 5: 4 / 8}
                wd = dt_local.weekday()
                jd_mandi_ut: Optional[float] = None
                if jd_rise_today <= jd_ut < jd_set_today:
                    jd_mandi_ut = jd_rise_today + day_frac[wd] * (jd_set_today - jd_rise_today)
                elif jd_ut >= jd_set_today:
                    rs_next = swe.rise_trans(jd_set_today, swe.SUN, swe.CALC_RISE | swe.BIT_DISC_CENTER, geopos)
                    if rs_next[0] >= 0:
                        jd_rise_next = float(rs_next[1][0])
                        jd_mandi_ut = jd_set_today + night_frac[wd] * (jd_rise_next - jd_set_today)
                else:
                    prev_wd = (wd - 1) % 7
                    rs_prev = swe.rise_trans(jd_local_mid_ut - 1.0, swe.SUN, swe.CALC_SET | swe.BIT_DISC_CENTER, geopos)
                    if rs_prev[0] >= 0:
                        jd_set_prev = float(rs_prev[1][0])
                        jd_mandi_ut = jd_set_prev + night_frac[prev_wd] * (jd_rise_today - jd_set_prev)

                if jd_mandi_ut is not None:
                    _, m_ascmc = swe.houses_ex(jd_mandi_ut, birth.latitude, birth.longitude, b"P", flags_calc)
                    mandi_lon = normalize_deg(float(m_ascmc[0]))
                    planets["mandi"] = self._build_planet_pos("mandi", mandi_lon, speed=None)
            except Exception:
                pass

        # 5. Panchangam (with exact Sunset Sankranti callback) & Vimshottari Dasa
        def _swe_sun_at_local_dt(check_loc: datetime) -> float:
            c_ut = check_loc - timedelta(hours=total_offset)
            c_uh = c_ut.hour + c_ut.minute / 60.0 + c_ut.second / 3600.0
            c_jd = swe.julday(c_ut.year, c_ut.month, c_ut.day, c_uh)
            c_res, _ = swe.calc_ut(c_jd, swe.SUN, flags_calc)
            return normalize_deg(float(c_res[0]))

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
            sun_lon_at_local_dt=_swe_sun_at_local_dt,
            sunrise_hour=sunrise_hour,
            sunset_hour=sunset_hour,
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
        ta, en, abbr = PLANET_META_MAP.get(key, ("மாந்தி", "Mandi (Gulika)", "மா"))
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
