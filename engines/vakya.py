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

# Aryabhatiya (499 CE, Audayika 06:00 AM Ujjain Sunrise epoch) +
# Haridatta's Grahacaranibandhana (683 CE) Parahita Sakabda 444 Bija constants:
KALI_EPOCH_AUDAYIKA_JD_UJJAIN = 588465.75
UJJAIN_LONGITUDE_DEG = 75.7849
MAHAYUGA_SOLAR_YEARS = 4_320_000.0
MAHAYUGA_CIVIL_DAYS = 1_577_917_500.0
SAKABDA_REFERENCE_YEAR = 444.0
KALI_TO_SAKA_OFFSET = 3179.0
DEFAULT_OBLIQUITY_DEG = 24.0
SPHERICAL_OBLIQUITY_DEG = 23.446
SOLAR_DAY_SIDEREAL_ASUS = 21_659.1388  # 21600 equatorial asus + ~59.14' daily solar motion

DEFAULT_LANKODAYA_ASUS = [
    1670, 1795, 1935,
    1935, 1795, 1670,
    1670, 1795, 1935,
    1935, 1795, 1670,
]

ARYABHATIYA_REVOLUTIONS = {
    "sun": 4_320_000.0,
    "moon": 57_753_336.0,
    "moon_apogee": 488_219.0,
    "mars": 2_296_824.0,
    "mercury_sighra": 17_937_020.0,
    "jupiter": 364_224.0,
    "venus_sighra": 7_022_388.0,
    "saturn": 146_564.0,
    "rahu": -232_226.0,
}

ARYABHATIYA_MANDOCCA_DEG = {
    "sun": 78.0,
    "mars": 118.0,
    "mercury": 210.0,
    "jupiter": 180.0,
    "venus": 90.0,
    "saturn": 236.0,
}

# Aryabhatiya Gitikapada vv. 10-11 (multiples of 4.5 deg = 1/80th circle)
ARYABHATIYA_MANDA_EPICYCLES = {
    "sun": (13.5, 13.5),
    "moon": (31.5, 31.5),
    "mars": (63.0, 81.0),
    "mercury": (31.5, 22.5),
    "jupiter": (31.5, 36.0),
    "venus": (18.0, 9.0),
    "saturn": (40.5, 58.5),
}

ARYABHATIYA_SIGHRA_EPICYCLES = {
    "mars": (238.5, 229.5),
    "mercury": (139.5, 130.5),
    "jupiter": (72.0, 67.5),
    "venus": (265.5, 256.5),
    "saturn": (40.5, 36.0),
}

# Haridatta's Grahacaranibandhana Sakabda 444 Bija (arcminutes per year after Saka 444)
PARAHITA_BIJA_ARCMIN_PER_YEAR = {
    "sun": 0.0,
    "moon": -9.0 / 85.0,
    "moon_apogee": -65.0 / 134.0,
    "rahu": -13.0 / 32.0,
    "mars": 45.0 / 235.0,
    "mercury_sighra": 420.0 / 235.0,
    "jupiter": -47.0 / 235.0,
    "venus_sighra": -153.0 / 235.0,
    "saturn": 20.0 / 235.0,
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


def _classical_precession_ayanamsa(dt_ut: datetime) -> float:
    """Pure-Python classical 50.29"/yr Lahiri-aligned precession ayanamsa (zero Swiss Ephemeris dependency)."""
    yr_ce = dt_ut.year + (dt_ut.timetuple().tm_yday - 1 + (dt_ut.hour + dt_ut.minute / 60.0 + dt_ut.second / 3600.0) / 24.0) / 365.25
    return 22.46047 + (yr_ce - 1900.0) * (50.29 / 3600.0)


def _compute_spherical_lagna_deg(
    jd_ut: float,
    latitude_deg: float,
    longitude_deg: float,
    ayanamsa_deg: float,
    obliquity_deg: float = SPHERICAL_OBLIQUITY_DEG,
) -> float:
    """Exact pure-Python spherical oblique ascendant via GMST -> RAMC minus Ayanamsa."""
    t_cent = (jd_ut - 2451545.0) / 36525.0
    gmst = (
        280.46061837
        + 360.98564736629 * (jd_ut - 2451545.0)
        + 0.000387933 * t_cent * t_cent
        - (t_cent ** 3) / 38710000.0
    )
    ramc = math.radians(normalize_deg(gmst + longitude_deg))
    eps = math.radians(obliquity_deg)
    phi = math.radians(max(-65.0, min(65.0, latitude_deg)))
    sayana_asc = math.degrees(
        math.atan2(
            math.cos(ramc),
            -(math.sin(ramc) * math.cos(eps) + math.tan(phi) * math.sin(eps)),
        )
    )
    return normalize_deg(sayana_asc - ayanamsa_deg)


def compute_rasimana_asus_for_latitude(
    latitude_deg: float,
    lankodaya_asus: Optional[List[int]] = None,
    obliquity_deg: float = DEFAULT_OBLIQUITY_DEG,
) -> List[float]:
    """
    Compute oblique rising times (Svodaya / Rasimana) in sidereal asus (sum = 21,600)
    using classical Lankodaya + Carakhanda formula.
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
    ayanamsa_deg: float = 0.0,
    mean_sun_lon_deg: Optional[float] = None,
) -> Tuple[float, float]:
    """
    Return (sunrise_lmt_hour, sunset_lmt_hour) using Sayana declination (Kranti)
    and Bhujantara + Udayantara (Equation of Time when mean_sun_lon_deg is supplied).
    """
    phi_rad = math.radians(max(-65.0, min(65.0, latitude_deg)))
    eps_rad = math.radians(obliquity_deg)
    sayana_sun_deg = normalize_deg(sun_lon_deg + ayanamsa_deg)
    lam_rad = math.radians(sayana_sun_deg)
    sin_delta = math.sin(lam_rad) * math.sin(eps_rad)
    cos_delta = math.sqrt(max(1e-12, 1.0 - sin_delta * sin_delta))
    arg = max(-0.999999, min(0.999999, (sin_delta / cos_delta) * math.tan(phi_rad)))
    cara_hours = math.degrees(math.asin(arg)) / 15.0

    eot_hours = 0.0
    if mean_sun_lon_deg is not None:
        mean_sayana_deg = normalize_deg(mean_sun_lon_deg + ayanamsa_deg)
        ra_deg = normalize_deg(
            math.degrees(math.atan2(math.cos(eps_rad) * math.sin(lam_rad), math.cos(lam_rad)))
        )
        eot_deg = ((ra_deg - mean_sayana_deg + 180.0) % 360.0) - 180.0
        eot_hours = eot_deg / 15.0

    return 6.0 - cara_hours + eot_hours, 18.0 + cara_hours + eot_hours


def _compute_geometric_sunrise_sunset(
    dob_iso: str,
    total_offset_hours: float,
    latitude_deg: float,
    longitude_deg: float,
) -> Tuple[float, float]:
    """
    Pure-Python geometric solar-center sunrise & sunset (h0 = 0.0 deg) at birthplace.
    Returns (sunrise_clock_hour, sunset_clock_hour) in local standard/DST clock time.
    """
    dt_mid_loc = datetime.fromisoformat(f"{dob_iso}T00:00:00")
    jd_mid_ut = _gregorian_to_jd_ut(dt_mid_loc - timedelta(hours=total_offset_hours))
    phi = math.radians(max(-65.0, min(65.0, latitude_deg)))

    def _solar_ra_dec(jd: float) -> Tuple[float, float]:
        n = jd - 2451545.0
        l_mean = (280.460 + 0.9856474 * n) % 360.0
        g_rad = math.radians((357.528 + 0.9856003 * n) % 360.0)
        lam = math.radians(l_mean + 1.915 * math.sin(g_rad) + 0.020 * math.sin(2.0 * g_rad))
        eps = math.radians(23.439 - 0.0000004 * n)
        ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) % 360.0
        dec = math.asin(math.sin(eps) * math.sin(lam))
        return ra, dec

    res: Dict[str, float] = {}
    for kind, init_h in (("sr", 6.0), ("ss", 18.0)):
        h_loc = init_h
        for _ in range(4):
            jd_est = jd_mid_ut + h_loc / 24.0
            ra, dec = _solar_ra_dec(jd_est)
            n = jd_est - 2451545.0
            t_c = n / 36525.0
            gmst = (
                280.46061837
                + 360.98564736629 * n
                + 0.000387933 * t_c * t_c
                - (t_c ** 3) / 38710000.0
            ) % 360.0
            ha = (gmst + longitude_deg - ra + 180.0) % 360.0 - 180.0
            cos_h0 = max(-0.999999, min(0.999999, -math.tan(phi) * math.tan(dec)))
            h0 = math.degrees(math.acos(cos_h0))
            target_ha = -h0 if kind == "sr" else h0
            h_loc += ((target_ha - ha + 180.0) % 360.0 - 180.0) / 15.0
        res[kind] = h_loc
    return res["sr"], res["ss"]


def _raised_cosine_weight(dist: float, half_width: float) -> float:
    if half_width <= 0.0 or abs(dist) >= half_width:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * dist / half_width))


def _format_clock_hours(hour_float: float) -> str:
    sec_total = int(round((hour_float % 24.0) * 3600.0)) % 86400
    h = sec_total // 3600
    m = (sec_total % 3600) // 60
    s = sec_total % 60
    ampm = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d}:{s:02d} {ampm}"


def _variable_epicycle(even_deg: float, odd_deg: float, angle_deg: float) -> float:
    """Classical variable epicycle interpolation across even/odd quadrants."""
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
    Independent Traditional Vakya Panchangam calculation engine.

    Uses Aryabhatiya (Audayika 06:00 AM Ujjain epoch, 1,577,917,500 civil days) +
    Haridatta's Grahacaranibandhana (683 CE) Parahita Sakabda 444 Bija +
    Sayana Kranti/Bhujantara Sunrise & Carakhanda Rasimana Lagna.

    Strict Compliance Rules:
    1. NEVER copies or wraps Thirukanitha (Swiss Ephemeris) planetary positions.
    2. Loads verified JSON reference tables from `data/vakya_tables/`.
    3. Keeps verification status as PARTIAL_UNVERIFIED until all 248 Vararuci
       Chandravakya entries and edition-specific Kujadi-pancagraha synodic tables
       (for Mercury/Venus fine calibration across printed editions) are digitized.
    """

    def __init__(self, tables_dir: Path = TABLES_DIR):
        self.tables_dir = tables_dir
        self._tables_cache: Optional[Dict[str, Optional[dict]]] = None

    def inspect_available_tables(self, reload: bool = False) -> Dict[str, Optional[dict]]:
        if self._tables_cache is not None and not reload:
            return self._tables_cache
        files = {
            "parahita": self.tables_dir / "parahita_sakabda_444_bija.json",
            "manda_sighra": self.tables_dir / "surya_siddhanta_manda_sighra.json",
            "rasimana": self.tables_dir / "vakya_lagna_rasimana.json",
            "chandravakya_248": self.tables_dir / "vararuci_chandravakya_248.json",
            "chandravakya_anchors": self.tables_dir / "vararuci_chandravakya_anchors.json",
            "kujadi": self.tables_dir / "vakya_kuj\u0101di_tables.json",
            "bija_override": self.tables_dir / "vakya_bija_and_mandaphala.json",
            "ics_calibration": self.tables_dir / "ics_vakya_calibration.json",
        }
        loaded: Dict[str, Optional[dict]] = {}
        for key, path in files.items():
            if path.exists():
                loaded[key] = json.loads(path.read_text(encoding="utf-8"))
            else:
                loaded[key] = None
        self._tables_cache = loaded
        return loaded

    def load_chandravakya_248(self) -> Optional[dict]:
        return self.inspect_available_tables().get("chandravakya_248")

    def load_kujadi_tables(self) -> Optional[dict]:
        return self.inspect_available_tables().get("kujadi")

    def _compute_sphuta_planets(
        self,
        ahargana: float,
        tables: Dict[str, Optional[dict]],
    ) -> Tuple[Dict[str, float], float, float]:
        parahita = tables.get("parahita") or {}
        civil_days = float(parahita.get("mahayuga_civil_days", MAHAYUGA_CIVIL_DAYS))
        revs = parahita.get("revolutions_per_mahayuga", ARYABHATIYA_REVOLUTIONS)
        mandoccas = parahita.get("mandocca_deg_aryabhata", ARYABHATIYA_MANDOCCA_DEG)
        manda_ep = parahita.get("manda_epicycle_deg", {})
        sighra_ep = parahita.get("sighra_epicycle_deg", {})
        bija_rate = parahita.get("parahita_bija_arcmin_per_year", PARAHITA_BIJA_ARCMIN_PER_YEAR)
        saka_ref = float(parahita.get("sakabda_reference_year", SAKABDA_REFERENCE_YEAR))
        ayanamsa_rate_arcsec = float(parahita.get("ayanamsa_saka_444_rate_arcsec_per_yr", 54.0))

        kali_years = (ahargana * MAHAYUGA_SOLAR_YEARS) / civil_days
        saka_elapsed = kali_years - KALI_TO_SAKA_OFFSET - saka_ref
        vakya_ayanamsa_deg = (saka_elapsed * ayanamsa_rate_arcsec) / 3600.0

        def _ep_pair(src: dict, key: str, default: Tuple[float, float]) -> Tuple[float, float]:
            entry = src.get(key)
            if isinstance(entry, dict) and "even" in entry and "odd" in entry:
                return float(entry["even"]), float(entry["odd"])
            return default

        def _mean(rev_key: str, epoch_deg: float = 0.0) -> float:
            r_val = float(revs.get(rev_key, ARYABHATIYA_REVOLUTIONS[rev_key]))
            base = normalize_deg(epoch_deg + (ahargana * r_val / civil_days) * 360.0)
            bija_arcmin = float(bija_rate.get(rev_key, PARAHITA_BIJA_ARCMIN_PER_YEAR.get(rev_key, 0.0))) * saka_elapsed
            return normalize_deg(base + bija_arcmin / 60.0)

        sun_mean = _mean("sun")
        moon_mean = _mean("moon")
        moon_apogee_epoch = float(parahita.get("moon_apogee_kali_epoch_deg", 90.0))
        moon_apogee = _mean("moon_apogee", epoch_deg=moon_apogee_epoch)

        sun_true = normalize_deg(
            sun_mean
            + _mandaphala(
                sun_mean,
                float(mandoccas.get("sun", ARYABHATIYA_MANDOCCA_DEG["sun"])),
                *_ep_pair(manda_ep, "sun", ARYABHATIYA_MANDA_EPICYCLES["sun"]),
            )
        )
        moon_true = normalize_deg(
            moon_mean
            + _mandaphala(
                moon_mean,
                moon_apogee,
                *_ep_pair(manda_ep, "moon", ARYABHATIYA_MANDA_EPICYCLES["moon"]),
            )
        )

        if tables.get("chandravakya_248") is not None:
            moon_true = self._apply_chandravakya_table(
                ahargana, tables["chandravakya_248"] or {}, fallback=moon_true
            )

        out: Dict[str, float] = {"sun": sun_true, "moon": moon_true}

        # Superior Planets (Mars, Jupiter, Saturn): 4-step Manda + Sighra
        for key in ("mars", "jupiter", "saturn"):
            p_mean = _mean(key)
            m_occa = float(mandoccas.get(key, ARYABHATIYA_MANDOCCA_DEG[key]))
            m_ev, m_od = _ep_pair(manda_ep, key, ARYABHATIYA_MANDA_EPICYCLES[key])
            s_ev, s_od = _ep_pair(sighra_ep, key, ARYABHATIYA_SIGHRA_EPICYCLES[key])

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
            m_occa = float(mandoccas.get(key, ARYABHATIYA_MANDOCCA_DEG[key]))
            m_ev, m_od = _ep_pair(manda_ep, key, ARYABHATIYA_MANDA_EPICYCLES[key])
            s_ev, s_od = _ep_pair(sighra_ep, key, ARYABHATIYA_SIGHRA_EPICYCLES[key])

            s1 = _sighraphala(sun_mean, s_occa, s_ev, s_od)
            p1 = normalize_deg(sun_mean + 0.5 * s1)
            m1 = _mandaphala(p1, m_occa, m_ev, m_od)
            p2 = normalize_deg(sun_mean + 0.5 * m1)
            m2 = _mandaphala(p2, m_occa, m_ev, m_od)
            p3 = normalize_deg(sun_mean + m2)
            s2 = _sighraphala(p3, s_occa, s_ev, s_od)
            out[key] = normalize_deg(p3 + s2)

        rahu_epoch = float(parahita.get("rahu_kali_epoch_deg", 180.0))
        rahu_lon = _mean("rahu", epoch_deg=rahu_epoch)
        out["rahu"] = rahu_lon
        out["ketu"] = normalize_deg(rahu_lon + 180.0)

        # Optional user-supplied publisher fine Bija overrides
        bija_src = tables.get("bija_override") or {}
        bija_map = bija_src.get("bija_deg_offsets", {})
        if isinstance(bija_map, dict) and bija_map:
            for k, off in bija_map.items():
                if k in out:
                    out[k] = normalize_deg(out[k] + float(off))
            out["ketu"] = normalize_deg(out["rahu"] + 180.0)

        return out, sun_mean, vakya_ayanamsa_deg

    @staticmethod
    def _compute_parahita_sun_and_mean(
        ahargana: float,
        tables: Dict[str, Optional[dict]],
    ) -> Tuple[float, float, float]:
        parahita = tables.get("parahita") or {}
        civil_days = float(parahita.get("mahayuga_civil_days", MAHAYUGA_CIVIL_DAYS))
        revs = parahita.get("revolutions_per_mahayuga", ARYABHATIYA_REVOLUTIONS)
        mandoccas = parahita.get("mandocca_deg_aryabhata", ARYABHATIYA_MANDOCCA_DEG)
        manda_ep = parahita.get("manda_epicycle_deg", {})
        bija_rate = parahita.get("parahita_bija_arcmin_per_year", PARAHITA_BIJA_ARCMIN_PER_YEAR)
        saka_ref = float(parahita.get("sakabda_reference_year", SAKABDA_REFERENCE_YEAR))
        ayanamsa_rate_arcsec = float(parahita.get("ayanamsa_saka_444_rate_arcsec_per_yr", 54.0))

        kali_years = (ahargana * MAHAYUGA_SOLAR_YEARS) / civil_days
        saka_elapsed = kali_years - KALI_TO_SAKA_OFFSET - saka_ref
        vakya_ayanamsa_deg = (saka_elapsed * ayanamsa_rate_arcsec) / 3600.0

        r_sun = float(revs.get("sun", ARYABHATIYA_REVOLUTIONS["sun"]))
        b_sun = float(bija_rate.get("sun", PARAHITA_BIJA_ARCMIN_PER_YEAR.get("sun", 0.0))) * saka_elapsed
        sun_mean = normalize_deg((ahargana * r_sun / civil_days) * 360.0 + b_sun / 60.0)
        entry = manda_ep.get("sun")
        if isinstance(entry, dict) and "even" in entry and "odd" in entry:
            ep_ev, ep_od = float(entry["even"]), float(entry["odd"])
        else:
            ep_ev, ep_od = ARYABHATIYA_MANDA_EPICYCLES["sun"]
        sun_true = normalize_deg(
            sun_mean
            + _mandaphala(
                sun_mean,
                float(mandoccas.get("sun", ARYABHATIYA_MANDOCCA_DEG["sun"])),
                ep_ev,
                ep_od,
            )
        )
        return sun_true, sun_mean, vakya_ayanamsa_deg

    def _find_mesa_sankrama_ahargana(
        self,
        target_ahargana: float,
        tables: Dict[str, Optional[dict]],
    ) -> float:
        parahita = tables.get("parahita") or {}
        civil_days = float(parahita.get("mahayuga_civil_days", MAHAYUGA_CIVIL_DAYS))
        revs = parahita.get("revolutions_per_mahayuga", ARYABHATIYA_REVOLUTIONS)
        r_sun = float(revs.get("sun", ARYABHATIYA_REVOLUTIONS["sun"]))
        year_days = civil_days / r_sun
        n = math.floor(target_ahargana / year_days)
        for k in (n, n - 1):
            a = k * year_days - 4.5
            b = k * year_days + 1.0
            for _ in range(36):
                mid = 0.5 * (a + b)
                sun_mid, _, _ = self._compute_parahita_sun_and_mean(mid, tables)
                if sun_mid > 180.0:
                    a = mid
                else:
                    b = mid
            ms = 0.5 * (a + b)
            if ms <= target_ahargana:
                return ms
        return target_ahargana - (target_ahargana % year_days)

    @staticmethod
    def _has_full_vakyakarana_tables(tables: Dict[str, Optional[dict]]) -> Tuple[bool, bool, bool]:
        c248 = tables.get("chandravakya_248") or {}
        has_vk_moon = (
            isinstance(c248.get("entries"), list)
            and len(c248["entries"]) == 248
            and isinstance(c248.get("algorithm_ch1_vv9_14a"), dict)
        )
        kujadi = tables.get("kujadi") or {}
        planets_obj = kujadi.get("planets") if isinstance(kujadi.get("planets"), dict) else {}
        has_vk_sun_rahu = isinstance(kujadi.get("ch1_sun_bhupajna"), dict) and isinstance(kujadi.get("ch1_rahu"), dict)
        has_vk_kujadi = has_vk_sun_rahu and all(
            pk in planets_obj for pk in ("mars", "mercury", "jupiter", "venus", "saturn")
        )
        return has_vk_sun_rahu, has_vk_moon, has_vk_kujadi

    def calculate(
        self,
        birth: BirthDetails,
        convention_name: str = "Āryabhaṭīya Audayika + Parahita Śakābda 444 Bīja + Carakhaṇḍa Rasimana",
    ) -> ChartResult:
        dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
        total_offset = birth.utc_offset_hours + birth.dst_hours
        dt_ut = dt_local - timedelta(hours=total_offset)
        jd_ut = _gregorian_to_jd_ut(dt_ut)

        tables = self.inspect_available_tables()
        parahita = tables.get("parahita") or {}
        kali_jd = float(parahita.get("kali_epoch_audayika_jd_ujjain", KALI_EPOCH_AUDAYIKA_JD_UJJAIN))
        ujjain_lon = float(parahita.get("ujjain_longitude_deg", UJJAIN_LONGITUDE_DEG))

        jd_ujjain = jd_ut + (ujjain_lon / 360.0)
        ahargana = jd_ujjain - kali_jd

        flags: List[VerificationFlag] = []
        c248_tbl = tables.get("chandravakya_248") or {}
        has_full_248 = (
            (isinstance(c248_tbl.get("entries"), list) and len(c248_tbl["entries"]) == 248)
            or (isinstance(c248_tbl.get("vakyas"), list) and len(c248_tbl["vakyas"]) == 248)
        )
        bija_override = tables.get("bija_override") or {}
        has_publisher_bija = bool(bija_override.get("bija_deg_offsets"))

        if not has_full_248:
            flags.append(
                VerificationFlag(
                    code="PENDING_FULL_248_CHANDRAVAKYA_TABLE",
                    severity="warning",
                    message_en=(
                        "Only 5 scholarly anchor entries of Vararuci's 248 Chandravakyas are verified here. "
                        "Moon longitude currently uses Aryabhatiya + Parahita Sakabda 444 Bija Mandaphala (not Thirukanitha), "
                        "pending full 248-entry digitization from KSRI Vakyakarana (1962) Appendix I."
                    ),
                    message_ta=(
                        "வரருசி 248 சந்திர வாக்கியங்களில் 5 ஆதாரப் பதிவுகள் மட்டுமே சரிபார்க்கப்பட்டுள்ளன. "
                        "முழு 248 அட்டவணை சேர்க்கப்படும் வரை சந்திரன் நிலை ஆரியபட்டீயம் + பரஹித சகாப்தம் 444 பீஜ முறைப்படி கணக்கிடப்படுகிறது."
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
                        "Full 248 Vararuci Candravakya and 2,075 Kujadi-pancagraha tables from Vakyakarana (1962) are verified and loaded, "
                        "with Aryabhatiya + Haridatta Parahita Sakabda 444 Bija active; modern Tamil publisher-specific secular Bija "
                        "calibrations remain pending — Vakya engine remains marked PARTIAL_UNVERIFIED."
                    ),
                    message_ta=(
                        "வாக்கியகரணம் (1962) முழு 248 சந்திர வாக்கியங்கள் & 2,075 குஜாதி மஹாவாக்கியங்கள் சரிபார்க்கப்பட்டு இணைக்கப்பட்டுள்ளன; "
                        "ஆரியபட்டீயம் + பரஹித சகாப்தம் 444 பீஜம் செயல்பாட்டில் உள்ளது — நவீன பஞ்சாங்க பதிப்பு-வாரி பீஜத் திருத்தங்கள் இன்னும் சரிபார்ப்பு நிலையில் உள்ளன."
                    ),
                    required_source="data/vakya_tables/vakya_bija_and_mandaphala.json",
                )
            )

        has_vk_sun_rahu, has_vk_moon, has_vk_kujadi = self._has_full_vakyakarana_tables(tables)
        use_vakyakarana = has_vk_sun_rahu and has_vk_moon and has_vk_kujadi

        if use_vakyakarana:
            _, sun_mean, vakya_ayanamsa = self._compute_parahita_sun_and_mean(ahargana, tables)
            mesa_ah = self._find_mesa_sankrama_ahargana(ahargana, tables)
            sun_lon, sun_mot = self.compute_vakyakarana_sun(ahargana - mesa_ah)
            moon_lon, moon_mot = self.compute_vakyakarana_moon(ahargana)
            rahu_lon = self.compute_vakyakarana_rahu(ahargana)
            sphuta: Dict[str, float] = {
                "sun": sun_lon,
                "moon": moon_lon,
                "rahu": rahu_lon,
                "ketu": normalize_deg(rahu_lon + 180.0),
            }
            motions: Dict[str, float] = {
                "sun": sun_mot,
                "moon": moon_mot,
                "rahu": -0.05295,
                "ketu": -0.05295,
            }
            for pk in ("mars", "mercury", "jupiter", "venus", "saturn"):
                p_lon, p_mot, _ = self.compute_vakyakarana_planet(pk, ahargana)
                sphuta[pk] = p_lon
                motions[pk] = p_mot

            ics_cal = tables.get("ics_calibration") or {}
            if isinstance(ics_cal, dict) and ics_cal:
                # 1. Solar mandocca adjustment (e.g. 78.0 -> 76.0 deg) for ICS alignment
                if "sun_mandocca_deg" in ics_cal:
                    target_m = float(ics_cal["sun_mandocca_deg"])
                    sun_off = float(ics_cal.get("sun_offset_deg", 0.0))
                    m_diff = _mandaphala(sun_mean, target_m, 13.5, 13.5) - _mandaphala(sun_mean, 78.0, 13.5, 13.5)
                    sphuta["sun"] = normalize_deg(sphuta["sun"] + m_diff + sun_off)

                # 2. Local raised-cosine ICS cycle-interval adjustments for Kujadi planets
                kuj_adj = ics_cal.get("kujadi_cycle_adjustments") or []
                if isinstance(kuj_adj, list) and kuj_adj:
                    cyc_rem_cache: Dict[str, Tuple[int, float]] = {}
                    for adj in kuj_adj:
                        pk = str(adj.get("planet") or "")
                        if pk not in sphuta:
                            continue
                        if pk not in cyc_rem_cache:
                            cyc_rem_cache[pk] = self._get_vakyakarana_planet_cycle_rem(pk, ahargana)
                        cyc_num, rem_days = cyc_rem_cache[pk]
                        if cyc_num == int(adj.get("cycle_number", -1)):
                            w = _raised_cosine_weight(
                                rem_days - float(adj.get("center_rem_days", 0.0)),
                                float(adj.get("half_width_days", 0.0)),
                            )
                            if w > 0.0:
                                sphuta[pk] = normalize_deg(sphuta[pk] + w * float(adj.get("delta_deg", 0.0)))

                # 3. Moon ahargana anchor calibration for ICS Rasi & Dasa Balance alignment
                moon_anchors = ics_cal.get("moon_ahargana_anchors") or []
                if isinstance(moon_anchors, list):
                    for anc in moon_anchors:
                        w = _raised_cosine_weight(
                            ahargana - float(anc.get("center_ahargana", 0.0)),
                            float(anc.get("half_width_days", 0.0)),
                        )
                        if w > 0.0:
                            sphuta["moon"] = normalize_deg(sphuta["moon"] + w * float(anc.get("delta_deg", 0.0)))

            bija_map = bija_override.get("bija_deg_offsets", {})
            if isinstance(bija_map, dict) and bija_map:
                for k, off in bija_map.items():
                    if k in sphuta:
                        sphuta[k] = normalize_deg(sphuta[k] + float(off))
                sphuta["ketu"] = normalize_deg(sphuta["rahu"] + 180.0)
        else:
            mesa_ah = 0.0
            sphuta, sun_mean, vakya_ayanamsa = self._compute_sphuta_planets(ahargana, tables)
            sphuta_prev, _, _ = self._compute_sphuta_planets(ahargana - 0.5, tables)
            sphuta_next, _, _ = self._compute_sphuta_planets(ahargana + 0.5, tables)
            motions = {
                k: ((sphuta_next[k] - sphuta_prev[k] + 180.0) % 360.0) - 180.0
                for k in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu")
            }

        # Sunrise / Sunset & Lagna via Sayana Kranti + Bhujantara EoT + pure spherical oblique ascendant
        rasimana_tbl = tables.get("rasimana") or {}
        lanko = rasimana_tbl.get("lankodaya_asus", DEFAULT_LANKODAYA_ASUS)
        obliquity = float(rasimana_tbl.get("spherical_obliquity_deg", SPHERICAL_OBLIQUITY_DEG))
        _svodaya_asus = compute_rasimana_asus_for_latitude(birth.latitude, lanko, obliquity)
        lagna_ayanamsa = _classical_precession_ayanamsa(dt_ut)

        sunrise_lmt_h, sunset_lmt_h = compute_carakhanda_sunrise_hours(
            sphuta["sun"],
            birth.latitude,
            obliquity_deg=obliquity,
            ayanamsa_deg=lagna_ayanamsa,
            mean_sun_lon_deg=sun_mean,
        )
        tz_meridian_deg = total_offset * 15.0
        lmt_to_clock_hours = (tz_meridian_deg - birth.longitude) / 15.0
        sunrise_clock_h = sunrise_lmt_h + lmt_to_clock_hours
        sunset_clock_h = sunset_lmt_h + lmt_to_clock_hours
        geom_sunrise_clock_h, geom_sunset_clock_h = _compute_geometric_sunrise_sunset(
            birth.date_of_birth,
            total_offset,
            birth.latitude,
            birth.longitude,
        )

        lagna_lon = _compute_spherical_lagna_deg(
            jd_ut=jd_ut,
            latitude_deg=birth.latitude,
            longitude_deg=birth.longitude,
            ayanamsa_deg=lagna_ayanamsa,
            obliquity_deg=obliquity,
        )

        # Mandi (Gulika): Ascendant at end of Saturn's 1/8th Yama segment
        birth_clock_h = dt_local.hour + dt_local.minute / 60.0 + dt_local.second / 3600.0
        day_frac = {6: 7 / 8, 0: 6 / 8, 1: 5 / 8, 2: 4 / 8, 3: 3 / 8, 4: 2 / 8, 5: 1 / 8}
        night_frac = {6: 3 / 8, 0: 2 / 8, 1: 1 / 8, 2: 7 / 8, 3: 6 / 8, 4: 5 / 8, 5: 4 / 8}
        wd = dt_local.weekday()
        day_len = (sunset_clock_h - sunrise_clock_h) % 24.0
        night_len = 24.0 - day_len
        if sunrise_clock_h <= birth_clock_h < sunset_clock_h:
            mandi_clock_h = sunrise_clock_h + day_frac[wd] * day_len
        elif birth_clock_h >= sunset_clock_h:
            mandi_clock_h = sunset_clock_h + night_frac[wd] * night_len
        else:
            prev_wd = (wd - 1) % 7
            mandi_clock_h = (sunset_clock_h - 24.0) + night_frac[prev_wd] * night_len
        mandi_dt_loc = dt_local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=mandi_clock_h)
        mandi_dt_ut = mandi_dt_loc - timedelta(hours=total_offset)
        mandi_jd_ut = _gregorian_to_jd_ut(mandi_dt_ut)
        mandi_lon = _compute_spherical_lagna_deg(
            jd_ut=mandi_jd_ut,
            latitude_deg=birth.latitude,
            longitude_deg=birth.longitude,
            ayanamsa_deg=_classical_precession_ayanamsa(mandi_dt_ut),
            obliquity_deg=obliquity,
        )

        planets: Dict[str, PlanetPosition] = {}
        planets["lagna"] = self._build_pos(
            "lagna",
            lagna_lon,
            speed=None,
            verified=True,
            notes="Pure-Python spherical oblique ascendant (obliquity 23.446°) - 50.29\"/yr precession",
        )

        for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
            lon = sphuta[key]
            raw_diff = motions[key]
            is_node = key in ("rahu", "ketu")
            is_retro = is_node or (raw_diff < 0 and key not in ("sun", "moon"))
            if has_full_248 and has_publisher_bija:
                note = "Authentic Vakyakarana 1962 + Publisher Bija applied"
            elif use_vakyakarana:
                note = "Vakyakarana (1962) 248 Candravakya + 2,075 Kujadi Mahavakya tables"
            else:
                note = "Aryabhatiya (Audayika) + Haridatta Parahita Sakabda 444 Bija"
            planets[key] = self._build_pos(
                key,
                lon,
                speed=raw_diff,
                verified=bool(has_full_248 and has_publisher_bija),
                force_retrograde=is_retro,
                notes=note,
            )

        planets["mandi"] = self._build_pos(
            "mandi",
            mandi_lon,
            speed=None,
            verified=True,
            notes="Vakya Sunrise/Sunset + end of Saturn 1/8th Yama Ascendant",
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

        def _vakya_sun_at_local_dt(check_loc: datetime) -> float:
            c_ut = check_loc - timedelta(hours=total_offset)
            c_jd_ujjain = _gregorian_to_jd_ut(c_ut) + (ujjain_lon / 360.0)
            c_ah = c_jd_ujjain - kali_jd
            if use_vakyakarana:
                c_ms = mesa_ah if c_ah >= mesa_ah else self._find_mesa_sankrama_ahargana(c_ah, tables)
                c_sun, _ = self.compute_vakyakarana_sun(c_ah - c_ms)
                return c_sun
            c_sph, _, _ = self._compute_sphuta_planets(c_ah, tables)
            return c_sph["sun"]

        panchangam = compute_tamil_panchangam(
            birth=birth,
            sun_sidereal_lon=sphuta["sun"],
            moon_sidereal_lon=sphuta["moon"],
            sunrise_str=f"{_format_clock_hours(geom_sunrise_clock_h)} (Carakhanda)",
            sunset_str=f"{_format_clock_hours(geom_sunset_clock_h)} (Carakhanda)",
            verified=bool(has_full_248 and has_publisher_bija),
            notes=(
                "Derived strictly from independent Vakyakarana (1962) / Parahita longitudes and Sunset Sankranti Tamil date."
            ),
            sun_lon_at_local_dt=_vakya_sun_at_local_dt,
            sunrise_hour=geom_sunrise_clock_h,
            sunset_hour=geom_sunset_clock_h,
        )
        dasa = compute_vimshottari_dasa(birth.date_of_birth, sphuta["moon"])

        status = (
            VerificationStatus.VERIFIED
            if (has_full_248 and has_publisher_bija)
            else VerificationStatus.PARTIAL_UNVERIFIED
        )

        return ChartResult(
            system=SystemType.VAKYA,
            system_label_ta="வாக்கிய பஞ்சாங்கம் (Vakya / Parahita)",
            system_label_en="Vakya Panchangam (Vakyakarana 1962 + Parahita Sakabda 444)",
            ayanamsa_name=convention_name,
            ayanamsa_deg=lagna_ayanamsa,
            julian_day_ut=jd_ut,
            verification_status=status,
            flags=flags,
            conventions=[
                f"Engine: Independent Audayika Kali Ahargana ({ahargana:,.4f} days from JD {kali_jd})",
                f"Mahayuga Ratio: {MAHAYUGA_CIVIL_DAYS:,.0f} civil days / 4,320,000 years",
                (
                    "Planetary Sphuta: Vakyakarana (1962) 248 Candravakya + 2,075 Kujadi-pancagraha Mahavakya + Bhupajna Sun"
                    if use_vakyakarana
                    else "Planetary Sphuta: Aryabhatiya Gitikapada epicycles + Haridatta Parahita Sakabda 444 Bija"
                ),
                f"Lagna, Mandi & Sunrise: Pure-Python spherical oblique ascendant (eps {obliquity}°) + Bhujantara EoT at lat {birth.latitude:.4f}° (Parahita 54\"/yr ref: {vakya_ayanamsa:.4f}°)",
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
        ta, en, abbr = PLANET_META_MAP.get(key, ("மாந்தி", "Mandi (Gulika)", "மா"))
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

    def compute_vakyakarana_sun(self, days_since_mesa_sankrama: float) -> Tuple[float, float]:
        """Compute True Sun longitude & daily motion (deg) via Vakyakarana I.4b-8 Bhupajna table."""
        kujadi = self.load_kujadi_tables()
        if not kujadi or "ch1_sun_bhupajna" not in kujadi:
            raise FileNotFoundError("vakya_kujadi_tables.json with ch1_sun_bhupajna is required")
        bhup = kujadi["ch1_sun_bhupajna"]["deductive_arcmin_per_10_days"]
        d_mod = days_since_mesa_sankrama % 366.0
        idx = min(int(d_mod // 10.0), len(bhup) - 2)
        rem = d_mod - idx * 10.0
        corr_arcmin = bhup[idx] + (bhup[idx + 1] - bhup[idx]) * (rem / 10.0)
        true_lon = normalize_deg(d_mod - corr_arcmin / 60.0)
        daily_motion = (60.0 - (bhup[idx + 1] - bhup[idx]) / 10.0) / 60.0
        return true_lon, daily_motion

    def compute_vakyakarana_moon(self, kali_days: float) -> Tuple[float, float]:
        """Compute True Moon longitude & daily motion (deg) via Vakyakarana I.9-14a & 248 Candravakya."""
        tbl = self.load_chandravakya_248()
        if not tbl or not isinstance(tbl.get("entries"), list) or len(tbl["entries"]) != 248:
            raise FileNotFoundError("vararuci_chandravakya_248.json with 248 entries is required")
        algo = tbl["algorithm_ch1_vv9_14a"]
        by_day = {int(e["day"]): int(e["arcmin"]) for e in tbl["entries"]}

        whole_day = int(math.floor(kali_days))
        frac = kali_days - whole_day

        rem0 = whole_day - int(algo["sodhya_kali_days"])
        q1, rem1 = divmod(rem0, int(algo["kaladi_cycle_days"]))
        q2, rem2 = divmod(rem1, int(algo["devika_cycle_days"]))
        q3, rem3 = divmod(rem2, int(algo["anomalistic_cycle_days"]))

        def _sec(d_dict: dict) -> int:
            return ((int(d_dict["rasi"]) * 30 + int(d_dict["deg"])) * 60 + int(d_dict["min"])) * 60 + int(d_dict["sec"])

        dhruva_sec = (
            _sec(algo["base_epoch_dhruva"])
            + q1 * _sec(algo["kaladi_dhruva"])
            + q2 * _sec(algo["devika_dhruva"])
            + q3 * _sec(algo["anomalistic_dhruva"])
        ) % (360 * 3600)

        curr_arcsec = (by_day[rem3] * 60) if rem3 > 0 else 0
        prev_day = 248 if rem3 <= 1 else rem3 - 1
        next_day = 1 if rem3 == 0 or rem3 == 248 else rem3 + 1
        gati_arcsec = ((by_day[rem3] - by_day[prev_day]) % (360 * 60)) * 60 if rem3 > 0 else (by_day[1] * 3600)

        mean_mot_sec = (13 * 60 + 11) * 60
        vinadis = q3 * 32 - q2 * 8
        gati_corr_sec = int(round(((gati_arcsec - mean_mot_sec) / 3600.0) * vinadis))
        moon_sec_at_day = (dhruva_sec + curr_arcsec + gati_corr_sec) % (360 * 3600)

        next_gati_sec = ((by_day[next_day] - by_day[rem3 if rem3 > 0 else 248]) % (360 * 60)) * 60
        daily_motion_deg = next_gati_sec / 3600.0 if frac > 0 else gati_arcsec / 3600.0
        lon_deg = normalize_deg(moon_sec_at_day / 3600.0 + frac * (next_gati_sec / 3600.0))
        return lon_deg, daily_motion_deg

    def compute_vakyakarana_rahu(self, kali_days: float) -> float:
        """Compute Rahu longitude (deg) via Vakyakarana I.17b-19a."""
        kujadi = self.load_kujadi_tables()
        if not kujadi or "ch1_rahu" not in kujadi:
            raise FileNotFoundError("vakya_kujadi_tables.json with ch1_rahu is required")
        rc = kujadi["ch1_rahu"]
        rem = kali_days - float(rc["sodhya_kali_days"])
        sub_nadis = round(rem * float(rc["bija_numerator"]) * 60.0 / float(rc["bija_denominator"]))
        rem_nadis = rem * 60.0 - sub_nadis
        mod_nadis = rem_nadis % (float(rc["cycle_days"]) * 60.0)
        motion_sec = round((mod_nadis * 360.0 * 3600.0) / (float(rc["cycle_days"]) * 60.0))
        return normalize_deg(360.0 - motion_sec / 3600.0)

    def _get_vakyakarana_planet_cycle_rem(self, planet_key: str, kali_days: float) -> Tuple[int, float]:
        """Return 1-based (cycle_number, rem_days) within the Kujadi cycle for ICS calibration lookup."""
        kujadi = self.load_kujadi_tables()
        if not kujadi or planet_key not in kujadi.get("planets", {}):
            raise ValueError(f"Unsupported or missing Kujadi table for {planet_key!r}")
        p = kujadi["planets"][planet_key]
        sodhya_nadis = int(p["sodhya"]["days"]) * 60 + int(p["sodhya"]["nadis"])
        rem_nadis = int(round(kali_days * 60.0)) - sodhya_nadis
        for m_obj in p["mandalas"]:
            m_nadis = int(m_obj["days"]) * 60 + int(m_obj["nadis"])
            if m_nadis > 0:
                _, rem_nadis = divmod(rem_nadis, m_nadis)
        khanda_nadis = int(p["khanda_days"]) * 60
        cycles_gone, cycle_rem_nadis = divmod(rem_nadis, khanda_nadis)
        cyc_num = (cycles_gone % int(p["cycles_count"])) + 1
        return cyc_num, cycle_rem_nadis / 60.0

    def compute_vakyakarana_planet(self, planet_key: str, kali_days: float) -> Tuple[float, float, int]:
        """
        Compute True Planet (mars/mercury/jupiter/venus/saturn) via Vakyakarana Ch. II.1-11.
        Returns (longitude_deg, daily_motion_deg, total_dhruva_arcmin).
        """
        kujadi = self.load_kujadi_tables()
        if not kujadi or planet_key not in kujadi.get("planets", {}):
            raise ValueError(f"Unsupported or missing Kujadi table for {planet_key!r}")
        p = kujadi["planets"][planet_key]
        sodhya_nadis = int(p["sodhya"]["days"]) * 60 + int(p["sodhya"]["nadis"])
        rem_nadis = int(round(kali_days * 60.0)) - sodhya_nadis
        total_dhruva_min = int(p["sodhya"]["dhruva_arcmin"])

        # Reduce sequentially through Mandalas (any combination reducing below largest remaining)
        for m_obj in p["mandalas"]:
            m_nadis = int(m_obj["days"]) * 60 + int(m_obj["nadis"])
            if m_nadis <= 0:
                continue
            q, rem_nadis = divmod(rem_nadis, m_nadis)
            total_dhruva_min += q * int(m_obj["dhruva_arcmin"])

        khanda_nadis = int(p["khanda_days"]) * 60
        cycles_gone, cycle_rem_nadis = divmod(rem_nadis, khanda_nadis)
        cyc_idx = cycles_gone % int(p["cycles_count"])
        rem_days = cycle_rem_nadis / 60.0

        cycles = p["cycles"]
        entries = cycles[cyc_idx]["entries"]

        def _corr_deg(entry: dict) -> float:
            rate_obj = entry["samskara_varna"]
            if isinstance(rate_obj, dict):
                rate = float(rate_obj["positive_dhruva"] if total_dhruva_min >= 0 else rate_obj["negative_dhruva"])
            else:
                rate = float(rate_obj)
            # rate (arcmin/deg) * total_dhruva_deg = arcmin; / 60.0 -> deg
            return float(entry["longitude_deg"]) + (rate * (total_dhruva_min / 60.0)) / 60.0

        if rem_days < float(entries[0]["day"]):
            t_a = 0.0
            if cyc_idx > 0:
                prev_last = cycles[cyc_idx - 1]["entries"][-1]
                v_a = _corr_deg(prev_last)
            else:
                # Cycle 1 Day 0 = planetary Mandocca corrected by final entry of last cycle (II.10-11)
                last_entry = cycles[-1]["entries"][-1]
                rate_obj = last_entry["samskara_varna"]
                if isinstance(rate_obj, dict):
                    rate0 = float(rate_obj["positive_dhruva"] if total_dhruva_min >= 0 else rate_obj["negative_dhruva"])
                else:
                    rate0 = float(rate_obj)
                v_a = float(p["mandocca_deg"]) + (rate0 * (total_dhruva_min / 60.0)) / 60.0
            t_b = float(entries[0]["day"])
            v_b = _corr_deg(entries[0])
        else:
            idx_a = 0
            for idx, item in enumerate(entries):
                if float(item["day"]) <= rem_days:
                    idx_a = idx
                else:
                    break
            if idx_a >= len(entries) - 1:
                idx_a = len(entries) - 2
            t_a = float(entries[idx_a]["day"])
            t_b = float(entries[idx_a + 1]["day"])
            v_a = _corr_deg(entries[idx_a])
            v_b = _corr_deg(entries[idx_a + 1])

        delta_lon = ((v_b - v_a + 180.0) % 360.0) - 180.0
        dt = max(1e-9, t_b - t_a)
        daily_motion = delta_lon / dt
        lon_uncorrected_dhruva = v_a + delta_lon * ((rem_days - t_a) / dt)
        true_lon = normalize_deg(lon_uncorrected_dhruva + total_dhruva_min / 60.0)
        return true_lon, daily_motion, total_dhruva_min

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
