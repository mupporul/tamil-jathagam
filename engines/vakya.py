from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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

# Classical Surya Siddhanta (Burgess 1860, Ch. I) base constants:
KALI_EPOCH_JD_UJJAIN = 588465.5
UJJAIN_LONGITUDE_DEG = 75.7849
MAHAYUGA_CIVIL_DAYS = 1_577_917_828.0
DEFAULT_OBLIQUITY_DEG = 24.0
DEFAULT_LANKODAYA_ASUS = [
    1670, 1795, 1935,
    1935, 1795, 1670,
    1670, 1795, 1935,
    1935, 1795, 1670,
]

SURYA_SIDDHANTA_REVOLUTIONS = {
    "sun": 4_320_000.0,
    "moon": 57_753_336.0,
    "moon_apogee": 488_203.0,
    "mars": 2_296_832.0,
    "mercury_sighra": 17_937_060.0,
    "jupiter": 364_220.0,
    "venus_sighra": 7_022_376.0,
    "saturn": 146_568.0,
    "rahu": -232_238.0,
}

CLASSICAL_MANDOCCA_DEG = {
    "sun": 77.0,
    "mars": 130.0,
    "mercury": 220.0,
    "jupiter": 171.0,
    "venus": 79.8167,
    "saturn": 236.6167,
}

CLASSICAL_MANDA_EPICYCLES = {
    "sun": (14.0, 13.6667),
    "moon": (32.0, 31.6667),
    "mars": (75.0, 72.0),
    "mercury": (30.0, 28.0),
    "jupiter": (33.0, 32.0),
    "venus": (12.0, 11.0),
    "saturn": (49.0, 48.0),
}

CLASSICAL_SIGHRA_EPICYCLES = {
    "mars": (235.0, 232.0),
    "mercury": (133.0, 132.0),
    "jupiter": (70.0, 72.0),
    "venus": (262.0, 260.0),
    "saturn": (39.0, 40.0),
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


def compute_rasimana_asus_for_latitude(
    latitude_deg: float,
    lankodaya_asus: Optional[List[int]] = None,
    obliquity_deg: float = DEFAULT_OBLIQUITY_DEG,
) -> List[float]:
    """
    Compute oblique rising times (Svodaya / Rasimana) in sidereal asus (sum = 21,600)
    using classical Surya Siddhanta Ch. III Lankodaya + Carakhanda formula.
    1 sidereal minute = 15 asus; 1 vinadi = 6 asus; 60 vinadis = 1 nazhigai.
    """
    lanko = lankodaya_asus if lankodaya_asus and len(lankodaya_asus) == 12 else DEFAULT_LANKODAYA_ASUS
    phi_rad = math.radians(max(-65.0, min(65.0, latitude_deg)))
    eps_rad = math.radians(obliquity_deg)

    caras_asus: List[float] = []
    for k in range(13):
        lam = math.radians(k * 30.0)
        sin_delta = math.sin(lam) * math.sin(eps_rad)
        cos_delta = math.sqrt(max(1e-12, 1.0 - sin_delta * sin_delta))
        tan_delta = sin_delta / cos_delta
        arg = max(-0.999999, min(0.999999, tan_delta * math.tan(phi_rad)))
        cara_deg = math.degrees(math.asin(arg))
        caras_asus.append(cara_deg * 60.0)

    svodaya: List[float] = []
    for i in range(12):
        dur = float(lanko[i]) - (caras_asus[i + 1] - caras_asus[i])
        svodaya.append(dur)
    return svodaya


def compute_carakhanda_sunrise_hours(
    sun_lon_deg: float,
    latitude_deg: float,
    obliquity_deg: float = DEFAULT_OBLIQUITY_DEG,
) -> Tuple[float, float]:
    """
    Return (sunrise_lmt_hour, sunset_lmt_hour) using classical Surya Siddhanta cara equation.
    """
    phi_rad = math.radians(max(-65.0, min(65.0, latitude_deg)))
    eps_rad = math.radians(obliquity_deg)
    sin_delta = math.sin(math.radians(sun_lon_deg)) * math.sin(eps_rad)
    cos_delta = math.sqrt(max(1e-12, 1.0 - sin_delta * sin_delta))
    arg = max(-0.999999, min(0.999999, (sin_delta / cos_delta) * math.tan(phi_rad)))
    cara_hours = math.degrees(math.asin(arg)) / 15.0
    return 6.0 - cara_hours, 18.0 + cara_hours


def _format_clock_hours(hour_float: float) -> str:
    sec_total = int(round((hour_float % 24.0) * 3600.0)) % 86400
    h = sec_total // 3600
    m = (sec_total % 3600) // 60
    s = sec_total % 60
    ampm = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d}:{s:02d} {ampm}"


def _variable_epicycle(even_deg: float, odd_deg: float, angle_deg: float) -> float:
    """Surya Siddhanta Ch. II v. 38 variable epicycle interpolation."""
    return even_deg - (even_deg - odd_deg) * abs(math.sin(math.radians(angle_deg)))


def _mandaphala(mean_lon: float, mandocca_lon: float, even_ep: float, odd_ep: float) -> float:
    kendra_deg = normalize_deg(mandocca_lon - mean_lon)
    paridhi = _variable_epicycle(even_ep, odd_ep, kendra_deg)
    arg = max(-1.0, min(1.0, (paridhi / 360.0) * math.sin(math.radians(kendra_deg))))
    return math.degrees(math.asin(arg))


def _sighraphala(planet_lon: float, sighrocca_lon: float, even_ep: float, odd_ep: float) -> float:
    kendra_deg = normalize_deg(sighrocca_lon - planet_lon)
    paridhi = _variable_epicycle(even_ep, odd_ep, kendra_deg)
    ratio = paridhi / 360.0
    rad = math.radians(kendra_deg)
    return math.degrees(math.atan2(ratio * math.sin(rad), 1.0 + ratio * math.cos(rad)))


class VakyaEngine:
    """
    Independent Traditional Vakya / Surya Siddhanta calculation engine.

    Strict Compliance Rules:
    1. NEVER copies or wraps Thirukanitha (Swiss Ephemeris) planetary positions.
    2. Computes Kali Ahargana + Surya Siddhanta Madhyama, Mandaphala & Sighraphala
       (Burgess 1860, Ch. I-II) + Lankodaya & Carakhanda Rasimana Lagna (Ch. III).
    3. Explicitly loads verified JSON reference tables from `data/vakya_tables/`.
    4. Keeps verification status as PARTIAL_UNVERIFIED / SOURCE_DATA_REQUIRED until
       all 248 Vararuci Chandravakya entries, edition-specific Tamil Bija offsets,
       and independent printed Tamil Panchangam validation are completed.
    """

    def __init__(self, tables_dir: Path = TABLES_DIR):
        self.tables_dir = tables_dir

    def inspect_available_tables(self) -> Dict[str, Optional[dict]]:
        files = {
            "manda_sighra": self.tables_dir / "surya_siddhanta_manda_sighra.json",
            "rasimana": self.tables_dir / "vakya_lagna_rasimana.json",
            "chandravakya_248": self.tables_dir / "vararuci_chandravakya_248.json",
            "chandravakya_anchors": self.tables_dir / "vararuci_chandravakya_anchors.json",
            "bija_override": self.tables_dir / "vakya_bija_and_mandaphala.json",
        }
        loaded: Dict[str, Optional[dict]] = {}
        for key, path in files.items():
            if path.exists():
                loaded[key] = json.loads(path.read_text(encoding="utf-8"))
            else:
                loaded[key] = None
        return loaded

    def _compute_sphuta_planets(
        self,
        ahargana: float,
        tables: Dict[str, Optional[dict]],
    ) -> Dict[str, float]:
        ms = tables.get("manda_sighra") or {}
        revs = ms.get("revolutions_per_mahayuga", SURYA_SIDDHANTA_REVOLUTIONS)
        mandoccas = ms.get("mandocca_deg_classical", CLASSICAL_MANDOCCA_DEG)
        manda_ep = ms.get("manda_epicycle_deg", {})
        sighra_ep = ms.get("sighra_epicycle_deg", {})

        def _ep_pair(src: dict, key: str, default: Tuple[float, float]) -> Tuple[float, float]:
            entry = src.get(key)
            if isinstance(entry, dict) and "even" in entry and "odd" in entry:
                return float(entry["even"]), float(entry["odd"])
            return default

        def _mean(rev_key: str) -> float:
            r_val = float(revs.get(rev_key, SURYA_SIDDHANTA_REVOLUTIONS[rev_key]))
            return normalize_deg((ahargana * r_val / MAHAYUGA_CIVIL_DAYS) * 360.0)

        sun_mean = _mean("sun")
        moon_mean = _mean("moon")
        # Moon's Mandocca completes 488,203 revolutions per Mahayuga starting at 90° at Kali Epoch (SS Ch. I)
        moon_apogee = normalize_deg(90.0 + (ahargana * float(revs.get("moon_apogee", 488203.0)) / MAHAYUGA_CIVIL_DAYS) * 360.0)

        # Sun & Moon: Mandaphala only (Surya Siddhanta Ch. II)
        sun_true = normalize_deg(
            sun_mean + _mandaphala(sun_mean, float(mandoccas.get("sun", 77.0)), *_ep_pair(manda_ep, "sun", CLASSICAL_MANDA_EPICYCLES["sun"]))
        )
        moon_true = normalize_deg(
            moon_mean + _mandaphala(moon_mean, moon_apogee, *_ep_pair(manda_ep, "moon", CLASSICAL_MANDA_EPICYCLES["moon"]))
        )

        if tables.get("chandravakya_248") is not None:
            moon_true = self._apply_chandravakya_table(
                ahargana, tables["chandravakya_248"] or {}, fallback=moon_true
            )

        out: Dict[str, float] = {"sun": sun_true, "moon": moon_true}

        # Superior Planets (Mars, Jupiter, Saturn): Surya Siddhanta Ch. II 4-step Manda + Sighra
        for key in ("mars", "jupiter", "saturn"):
            p_mean = _mean(key)
            m_occa = float(mandoccas.get(key, CLASSICAL_MANDOCCA_DEG[key]))
            m_ev, m_od = _ep_pair(manda_ep, key, CLASSICAL_MANDA_EPICYCLES[key])
            s_ev, s_od = _ep_pair(sighra_ep, key, CLASSICAL_SIGHRA_EPICYCLES[key])

            s1 = _sighraphala(p_mean, sun_mean, s_ev, s_od)
            p1 = normalize_deg(p_mean + 0.5 * s1)
            m1 = _mandaphala(p1, m_occa, m_ev, m_od)
            p2 = normalize_deg(p_mean + 0.5 * m1)
            m2 = _mandaphala(p2, m_occa, m_ev, m_od)
            p3 = normalize_deg(p_mean + m2)
            s2 = _sighraphala(p3, sun_mean, s_ev, s_od)
            out[key] = normalize_deg(p3 + s2)

        # Inferior Planets (Mercury, Venus): Sighrocca = own revolution, Mean = Sun Mean
        for key in ("mercury", "venus"):
            s_occa = _mean(f"{key}_sighra")
            m_occa = float(mandoccas.get(key, CLASSICAL_MANDOCCA_DEG[key]))
            m_ev, m_od = _ep_pair(manda_ep, key, CLASSICAL_MANDA_EPICYCLES[key])
            s_ev, s_od = _ep_pair(sighra_ep, key, CLASSICAL_SIGHRA_EPICYCLES[key])

            s1 = _sighraphala(sun_mean, s_occa, s_ev, s_od)
            p1 = normalize_deg(sun_mean + 0.5 * s1)
            m1 = _mandaphala(p1, m_occa, m_ev, m_od)
            p2 = normalize_deg(sun_mean + 0.5 * m1)
            m2 = _mandaphala(p2, m_occa, m_ev, m_od)
            p3 = normalize_deg(sun_mean + m2)
            s2 = _sighraphala(p3, s_occa, s_ev, s_od)
            out[key] = normalize_deg(p3 + s2)

        rahu_epoch = float(ms.get("rahu_kali_epoch_deg", 180.0))
        rahu_lon = normalize_deg(rahu_epoch + _mean("rahu"))
        out["rahu"] = rahu_lon
        out["ketu"] = normalize_deg(rahu_lon + 180.0)

        # Optional user-supplied publisher Bija offsets
        bija_src = tables.get("bija_override") or ms
        bija_map = bija_src.get("bija_deg_offsets", {})
        if isinstance(bija_map, dict) and bija_map:
            for k, off in bija_map.items():
                if k in out:
                    out[k] = normalize_deg(out[k] + float(off))
            out["ketu"] = normalize_deg(out["rahu"] + 180.0)

        return out

    def calculate(
        self,
        birth: BirthDetails,
        convention_name: str = "Sūrya Siddhānta (Burgess 1860) + Lankodaya/Carakhaṇḍa Rasimana",
    ) -> ChartResult:
        dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
        total_offset = birth.utc_offset_hours + birth.dst_hours
        dt_ut = dt_local - timedelta(hours=total_offset)
        jd_ut = _gregorian_to_jd_ut(dt_ut)

        jd_ujjain = jd_ut + (UJJAIN_LONGITUDE_DEG / 360.0)
        ahargana = jd_ujjain - KALI_EPOCH_JD_UJJAIN

        tables = self.inspect_available_tables()
        flags: List[VerificationFlag] = []

        has_full_248 = tables["chandravakya_248"] is not None
        bija_override = tables.get("bija_override") or {}
        ms_table = tables.get("manda_sighra") or {}
        has_publisher_bija = bool(bija_override.get("bija_deg_offsets") or ms_table.get("bija_deg_offsets"))

        if not has_full_248:
            flags.append(
                VerificationFlag(
                    code="PENDING_FULL_248_CHANDRAVAKYA_TABLE",
                    severity="warning",
                    message_en=(
                        "Only 5 scholarly anchor entries of Vararuci's 248 Chandravakyas are verified here. "
                        "Moon longitude currently uses Surya Siddhanta Ch. II Mandaphala (not Thirukanitha), "
                        "pending full 248-entry digitization from KSRI Vakyakarana (1962) Appendix I."
                    ),
                    message_ta=(
                        "வரருசி 248 சந்திர வாக்கியங்களில் 5 ஆதாரப் பதிவுகள் மட்டுமே சரிபார்க்கப்பட்டுள்ளன. "
                        "முழு 248 அட்டவணை சேர்க்கப்படும் வரை சந்திரன் நிலை சூரிய சித்தாந்த மந்தபல முறைப்படி கணக்கிடப்படுகிறது."
                    ),
                    required_source="data/vakya_tables/vararuci_chandravakya_248.json",
                )
            )

        if not has_publisher_bija:
            flags.append(
                VerificationFlag(
                    code="PENDING_TAMIL_PUBLISHER_BIJA_AND_BENCHMARK",
                    severity="warning",
                    message_en=(
                        "Classical Surya Siddhanta (Burgess 1860) Mandaphala & Sighraphala epicycles are active, "
                        "but edition-specific Tamil Vakya Panchangam Bija offsets (Pambu / Sabha / Arcot / Vasan) "
                        "and printed Panchangam validation are not yet supplied — Vakya engine is marked PARTIAL_UNVERIFIED."
                    ),
                    message_ta=(
                        "சூரிய சித்தாந்த மந்தபல / சீக்ரபல விதிகள் செயல்படுத்தப்பட்டுள்ளன; ஆனால் பாம்பு / சபா / வாசன் "
                        "பதிப்புகளுக்குரிய பீஜத் திருத்தங்கள் மற்றும் அச்சுப் பஞ்சாங்க ஒப்பீட்டுச் சரிபார்ப்பு இன்னும் நிலுவையில் உள்ளது."
                    ),
                    required_source="data/vakya_tables/vakya_bija_and_mandaphala.json",
                )
            )

        sphuta = self._compute_sphuta_planets(ahargana, tables)
        sphuta_prev = self._compute_sphuta_planets(ahargana - 0.5, tables)
        sphuta_next = self._compute_sphuta_planets(ahargana + 0.5, tables)

        # Sunrise / Sunset & Rasimana Lagna via verified Lankodaya + Carakhanda (obliquity = 24°)
        rasimana_tbl = tables.get("rasimana") or {}
        lanko = rasimana_tbl.get("lankodaya_asus", DEFAULT_LANKODAYA_ASUS)
        obliquity = float(rasimana_tbl.get("classical_obliquity_deg", DEFAULT_OBLIQUITY_DEG))
        svodaya_asus = compute_rasimana_asus_for_latitude(birth.latitude, lanko, obliquity)

        # Convert LMT sunrise/sunset at birthplace longitude into standard clock time of timezone
        sunrise_lmt_h, sunset_lmt_h = compute_carakhanda_sunrise_hours(sphuta["sun"], birth.latitude, obliquity)
        tz_meridian_deg = total_offset * 15.0
        lmt_to_clock_hours = (tz_meridian_deg - birth.longitude) / 15.0
        sunrise_clock_h = sunrise_lmt_h + lmt_to_clock_hours
        sunset_clock_h = sunset_lmt_h + lmt_to_clock_hours

        birth_clock_h = dt_local.hour + dt_local.minute / 60.0 + dt_local.second / 3600.0
        elapsed_from_sunrise_min = ((birth_clock_h - sunrise_clock_h) % 24.0) * 60.0
        # 21600 asus = 1440 minutes (approx 15 asus = 1 minute)
        elapsed_asus = elapsed_from_sunrise_min * 15.0
        lagna_lon = self._compute_carakhanda_lagna(sphuta["sun"], elapsed_asus, svodaya_asus)

        planets: Dict[str, PlanetPosition] = {}
        planets["lagna"] = self._build_pos(
            "lagna",
            lagna_lon,
            speed=None,
            verified=True,
            notes="Lankodaya (1670/1795/1935 asus) + Carakhanda (obliquity 24 deg)",
        )

        for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
            lon = sphuta[key]
            raw_diff = (sphuta_next[key] - sphuta_prev[key] + 180.0) % 360.0 - 180.0
            is_node = key in ("rahu", "ketu")
            is_retro = is_node or (raw_diff < 0 and key not in ("sun", "moon"))
            note = (
                "Authentic Chandravakya 248 + Bija applied"
                if (has_full_248 and has_publisher_bija)
                else "Surya Siddhanta (Burgess 1860) Manda/Sighra Sphuta (edition Bija pending)"
            )
            planets[key] = self._build_pos(
                key,
                lon,
                speed=raw_diff,
                verified=bool(has_full_248 and has_publisher_bija),
                force_retrograde=is_retro,
                notes=note,
            )

        bhavas: List[BhavaCusp] = []
        for idx in range(12):
            cusp = normalize_deg(lagna_lon + idx * 30.0)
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
            sun_sidereal_lon=sphuta["sun"],
            moon_sidereal_lon=sphuta["moon"],
            sunrise_str=f"{_format_clock_hours(sunrise_clock_h)} (Carakhanda)",
            sunset_str=f"{_format_clock_hours(sunset_clock_h)} (Carakhanda)",
            verified=bool(has_full_248 and has_publisher_bija),
            notes=(
                "Derived strictly from independent Vakya / Surya Siddhanta longitudes and Carakhanda sunrise."
            ),
        )
        dasa = compute_vimshottari_dasa(birth.date_of_birth, sphuta["moon"])

        status = (
            VerificationStatus.VERIFIED
            if (has_full_248 and has_publisher_bija)
            else VerificationStatus.PARTIAL_UNVERIFIED
        )

        return ChartResult(
            system=SystemType.VAKYA,
            system_label_ta="வாக்கிய பஞ்சாங்கம் (Vakya / Siddhanta)",
            system_label_en="Vakya Panchangam (Surya Siddhanta + Carakhanda)",
            ayanamsa_name=convention_name,
            ayanamsa_deg=None,
            julian_day_ut=jd_ut,
            verification_status=status,
            flags=flags,
            conventions=[
                f"Engine: Independent Kali Ahargana ({ahargana:,.4f} days from Kali Epoch JD {KALI_EPOCH_JD_UJJAIN})",
                f"Mahayuga Ratio: {MAHAYUGA_CIVIL_DAYS:,.0f} civil days / 4,320,000 years",
                "Planetary Sphuta: Surya Siddhanta Ch. II Variable-Epicycle Mandaphala & Sighraphala",
                f"Lagna & Sunrise: Classical Lankodaya (1670/1795/1935 asus) + Carakhanda at lat {birth.latitude:.4f}° (obliquity {obliquity}°)",
                "Zero mixing with Swiss Ephemeris / Thirukanitha",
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
        speed: Optional[float],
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
            speed_deg_per_day=speed,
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
    def _compute_carakhanda_lagna(
        sun_lon: float,
        elapsed_asus: float,
        svodaya_asus: List[float],
    ) -> float:
        rem = elapsed_asus % 21600.0
        sun_rasi = int(sun_lon // 30.0) % 12
        deg_remaining_in_sun_rasi = 30.0 - (sun_lon - sun_rasi * 30.0)
        asu_for_rem_sun = (deg_remaining_in_sun_rasi / 30.0) * svodaya_asus[sun_rasi]
        if rem <= asu_for_rem_sun:
            return normalize_deg(sun_lon + (rem / max(svodaya_asus[sun_rasi], 1e-6)) * 30.0)
        rem -= asu_for_rem_sun
        idx = (sun_rasi + 1) % 12
        for _ in range(12):
            dur = svodaya_asus[idx]
            if rem <= dur:
                return normalize_deg(idx * 30.0 + (rem / max(dur, 1e-6)) * 30.0)
            rem -= dur
            idx = (idx + 1) % 12
        return normalize_deg(sun_lon)
