from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Tuple

from engines.constants import NAKSHATRAS, PLANET_META_MAP, nakshatra_from_longitude, normalize_deg
from models.types import BhuktiPeriod, DasaPeriod, DasaSummary

VIMS_ORDER: List[Tuple[str, float]] = [
    ("ketu", 7.0),
    ("venus", 20.0),
    ("sun", 6.0),
    ("moon", 10.0),
    ("mars", 7.0),
    ("rahu", 18.0),
    ("jupiter", 16.0),
    ("saturn", 19.0),
    ("mercury", 17.0),
]

LORD_YEARS = dict(VIMS_ORDER)
TOTAL_DASA_YEARS = 120.0
DAYS_PER_YEAR = 365.2425


def _add_years_as_days(start_dt: datetime, years: float) -> datetime:
    return start_dt + timedelta(days=years * DAYS_PER_YEAR)


def _years_to_ymd(years_float: float) -> Tuple[int, int, int]:
    y = int(years_float)
    rem_months = (years_float - y) * 12.0
    m = int(rem_months)
    d = int(round((rem_months - m) * 30.0))
    if d >= 30:
        d -= 30
        m += 1
    if m >= 12:
        m -= 12
        y += 1
    return y, m, d


def compute_vimshottari_dasa(
    dob_str: str,
    moon_sidereal_lon: float,
    reference_date: str | None = None,
) -> DasaSummary:
    """
    Independent Vimshottari Mahadasa & Antardasa (Bhukti) calculator
    driven strictly by the engine's own Moon longitude.
    """
    norm_moon = normalize_deg(moon_sidereal_lon)
    nak_idx, nak_ta, nak_en, pada = nakshatra_from_longitude(norm_moon)
    nak_span = 360.0 / 27.0
    traversed_in_nak = (norm_moon - nak_idx * nak_span) / nak_span
    remaining_fraction = max(0.0, min(1.0, 1.0 - traversed_in_nak))

    start_lord_key = NAKSHATRAS[nak_idx][2]
    start_lord_idx = [k for k, _ in VIMS_ORDER].index(start_lord_key)
    start_lord_years = LORD_YEARS[start_lord_key]
    balance_years_float = start_lord_years * remaining_fraction

    by, bm, bd = _years_to_ymd(balance_years_float)
    lord_ta, lord_en, _ = PLANET_META_MAP[start_lord_key]

    birth_dt = datetime.fromisoformat(f"{dob_str}T00:00:00")
    ref_dt = (
        datetime.fromisoformat(f"{reference_date}T00:00:00")
        if reference_date
        else datetime.now()
    )

    mahadasas: List[DasaPeriod] = []
    cursor_dt = birth_dt
    current_maha_label: str | None = None
    current_bhukti_label: str | None = None

    for cycle_offset in range(9):
        idx = (start_lord_idx + cycle_offset) % 9
        m_key, m_full_years = VIMS_ORDER[idx]
        m_ta, m_en, _ = PLANET_META_MAP[m_key]

        if cycle_offset == 0:
            # First Dasa runs for remaining balance from birth; Antardasas run from theoretical start
            theoretical_start = _add_years_as_days(birth_dt, -(m_full_years - balance_years_float))
            m_end_dt = _add_years_as_days(birth_dt, balance_years_float)
            actual_dur_years = balance_years_float
        else:
            theoretical_start = cursor_dt
            m_end_dt = _add_years_as_days(cursor_dt, m_full_years)
            actual_dur_years = m_full_years

        bhuktis: List[BhuktiPeriod] = []
        b_cursor = theoretical_start
        for b_offset in range(9):
            b_idx = (idx + b_offset) % 9
            b_key, b_full_years = VIMS_ORDER[b_idx]
            b_ta, b_en, _ = PLANET_META_MAP[b_key]
            bhukti_years = (m_full_years * b_full_years) / TOTAL_DASA_YEARS
            b_end = _add_years_as_days(b_cursor, bhukti_years)

            if b_end > birth_dt:
                clipped_start = max(b_cursor, birth_dt)
                bhuktis.append(
                    BhuktiPeriod(
                        lord_key=b_key,
                        lord_ta=b_ta,
                        lord_en=b_en,
                        start_date=clipped_start.strftime("%Y-%m-%d"),
                        end_date=b_end.strftime("%Y-%m-%d"),
                        years=round(bhukti_years, 3),
                    )
                )
                if clipped_start <= ref_dt <= b_end:
                    current_maha_label = f"{m_ta} ({m_en})"
                    current_bhukti_label = f"{b_ta} ({b_en})"
            b_cursor = b_end

        mahadasas.append(
            DasaPeriod(
                lord_key=m_key,
                lord_ta=m_ta,
                lord_en=m_en,
                start_date=cursor_dt.strftime("%Y-%m-%d"),
                end_date=m_end_dt.strftime("%Y-%m-%d"),
                years=round(actual_dur_years, 3),
                bhuktis=bhuktis,
            )
        )
        cursor_dt = m_end_dt

    return DasaSummary(
        birth_nakshatra_ta=nak_ta,
        birth_nakshatra_en=nak_en,
        pada=pada,
        dasa_lord_ta=lord_ta,
        dasa_lord_en=lord_en,
        balance_years=by,
        balance_months=bm,
        balance_days=bd,
        balance_text_ta=f"{lord_ta} தசை இருப்பு: {by} வரு {bm} மா {bd} நா",
        balance_text_en=f"{lord_en} Dasa Balance: {by}y {bm}m {bd}d",
        current_mahadasa=current_maha_label,
        current_bhukti=current_bhukti_label,
        mahadasas=mahadasas,
    )
