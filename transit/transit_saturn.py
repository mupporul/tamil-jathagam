from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from models.types import (
    BirthDetails,
    ChartResult,
    PlanetPosition,
    SystemType,
    VerificationFlag,
    VerificationStatus,
)
from transit.graha_drishti import house_count_from_anchor


@dataclass
class RetrogradeWindow:
    start_date: str
    end_date: str
    start_dms: str
    end_dms: str


@dataclass
class TransitPlanetState:
    planet_key: str
    system: SystemType
    transit_date: str
    transit_time: str
    position: Optional[PlanetPosition]
    house_from_janma_rasi: Optional[int]
    house_from_janma_lagna: Optional[int]
    verification_status: VerificationStatus
    flags: List[VerificationFlag] = field(default_factory=list)
    rasi_entry_date: Optional[str] = None
    rasi_exit_date: Optional[str] = None
    retrograde_windows: List[RetrogradeWindow] = field(default_factory=list)
    timeline_available: bool = False
    timeline_note: str = ""


from geo.places import compute_timezone_offsets


def _build_transit_birth(natal_birth: BirthDetails, transit_date: str, transit_time: str) -> BirthDetails:
    std_off = natal_birth.utc_offset_hours
    dst_off = natal_birth.dst_hours
    if natal_birth.timezone_name:
        try:
            std_off, dst_off = compute_timezone_offsets(
                natal_birth.timezone_name,
                transit_date,
                transit_time,
                natal_birth.utc_offset_hours,
            )
        except Exception:
            pass

    return BirthDetails(
        name=f"{natal_birth.name} (Transit {transit_date})",
        gender=natal_birth.gender,
        date_of_birth=transit_date,
        time_of_birth=transit_time,
        country=natal_birth.country,
        state=natal_birth.state,
        district=natal_birth.district,
        birthplace=natal_birth.birthplace,
        latitude=natal_birth.latitude,
        longitude=natal_birth.longitude,
        timezone_name=natal_birth.timezone_name,
        utc_offset_hours=std_off,
        dst_hours=dst_off,
    )


def _scan_rasi_entry_exit_thirukanitha(
    swe_module,
    body_id: int,
    ayanamsa_label: str,
    target_date: date,
    current_rasi_idx: int,
    max_days: int,
    step_days: int,
    utc_offset: float,
) -> Tuple[Optional[str], Optional[str], List[RetrogradeWindow]]:
    """
    Scan forward and backward using verified Swiss Ephemeris sidereal longitudes
    to determine Rasi entry/exit dates and retrograde intervals within the stay.
    """
    sidm_attr = ThirukanithaEngine.AYANAMSA_MODES.get(ayanamsa_label, "SIDM_LAHIRI")
    swe_module.set_sid_mode(getattr(swe_module, sidm_attr), 0, 0)
    flags = swe_module.FLG_SWIEPH | swe_module.FLG_SIDEREAL | swe_module.FLG_SPEED

    def _eval(d: date) -> Tuple[int, float, float]:
        dt_ut = datetime(d.year, d.month, d.day, 12, 0, 0) - timedelta(hours=utc_offset)
        ut_h = dt_ut.hour + dt_ut.minute / 60.0 + dt_ut.second / 3600.0
        jd = swe_module.julday(dt_ut.year, dt_ut.month, dt_ut.day, ut_h)
        res, _ = swe_module.calc_ut(jd, body_id, flags)
        lon = float(res[0]) % 360.0
        spd = float(res[3])
        return int(lon // 30.0) % 12, lon, spd

    # Backward scan to find entry date into current_rasi_idx
    entry_date: Optional[date] = None
    prev_d = target_date
    for offset in range(step_days, max_days + step_days, step_days):
        d_probe = target_date - timedelta(days=offset)
        r_idx, _, _ = _eval(d_probe)
        if r_idx != current_rasi_idx:
            # Refine day-by-day between d_probe and prev_d
            cur = d_probe
            while cur <= prev_d:
                cur_r, _, _ = _eval(cur)
                if cur_r == current_rasi_idx:
                    entry_date = cur
                    break
                cur += timedelta(days=1)
            break
        prev_d = d_probe

    # Forward scan to find exit date from current_rasi_idx
    exit_date: Optional[date] = None
    prev_f = target_date
    for offset in range(step_days, max_days + step_days, step_days):
        d_probe = target_date + timedelta(days=offset)
        r_idx, _, _ = _eval(d_probe)
        if r_idx != current_rasi_idx:
            cur = prev_f
            while cur <= d_probe:
                cur_r, _, _ = _eval(cur)
                if cur_r != current_rasi_idx:
                    exit_date = cur
                    break
                cur += timedelta(days=1)
            break
        prev_f = d_probe

    # Scan retrograde intervals in [target_date - 180d, target_date + 180d]
    retro_windows: List[RetrogradeWindow] = []
    win_start: Optional[date] = None
    win_start_lon: float = 0.0
    prev_lon: float = 0.0
    scan_start = target_date - timedelta(days=180)
    for i in range(0, 365, 3):
        d_cur = scan_start + timedelta(days=i)
        _, lon, spd = _eval(d_cur)
        if spd < 0 and win_start is None:
            win_start = d_cur
            win_start_lon = lon
        elif spd >= 0 and win_start is not None:
            retro_windows.append(
                RetrogradeWindow(
                    start_date=win_start.isoformat(),
                    end_date=d_cur.isoformat(),
                    start_dms=f"{win_start_lon % 30.0:.1f}°",
                    end_dms=f"{prev_lon % 30.0:.1f}°",
                )
            )
            win_start = None
        prev_lon = lon
    if win_start is not None:
        retro_windows.append(
            RetrogradeWindow(
                start_date=win_start.isoformat(),
                end_date=(scan_start + timedelta(days=364)).isoformat(),
                start_dms=f"{win_start_lon % 30.0:.1f}°",
                end_dms=f"{prev_lon % 30.0:.1f}°",
            )
        )

    return (
        entry_date.isoformat() if entry_date else None,
        exit_date.isoformat() if exit_date else None,
        retro_windows,
    )


def compute_transit_planet_for_engine(
    planet_key: str,
    natal_birth: BirthDetails,
    natal_chart: ChartResult,
    transit_date: str,
    transit_time: str = "06:00:00",
    ayanamsa_label: str = "Lahiri / Chitrapaksha",
    use_true_node: bool = True,
    compute_timeline: bool = True,
) -> TransitPlanetState:
    """
    Compute transit Saturn or Jupiter strictly using natal_chart's own engine
    (THIRUKANITHA or VAKYA) without ever cross-contaminating positions.
    """
    transit_birth = _build_transit_birth(natal_birth, transit_date, transit_time)

    if natal_chart.system == SystemType.THIRUKANITHA:
        t_chart = ThirukanithaEngine().calculate(
            transit_birth, ayanamsa_label=ayanamsa_label, use_true_node=use_true_node
        )
    elif natal_chart.system == SystemType.VAKYA:
        t_chart = VakyaEngine().calculate(transit_birth)
    else:
        raise ValueError(f"Unsupported engine system: {natal_chart.system}")

    pos = t_chart.planets.get(planet_key)
    natal_moon = natal_chart.planets.get("moon")
    natal_lagna = natal_chart.planets.get("lagna")

    h_rasi = (
        house_count_from_anchor(pos.rasi_index, natal_moon.rasi_index)
        if pos and pos.rasi_index is not None and natal_moon and natal_moon.rasi_index is not None
        else None
    )
    h_lagna = (
        house_count_from_anchor(pos.rasi_index, natal_lagna.rasi_index)
        if pos and pos.rasi_index is not None and natal_lagna and natal_lagna.rasi_index is not None
        else None
    )

    entry_str: Optional[str] = None
    exit_str: Optional[str] = None
    retro_windows: List[RetrogradeWindow] = []
    timeline_ok = False
    timeline_note = ""

    if compute_timeline and pos and pos.rasi_index is not None:
        if natal_chart.system == SystemType.THIRUKANITHA and t_chart.verification_status == VerificationStatus.VERIFIED:
            try:
                import swisseph as swe  # type: ignore

                body_id = swe.SATURN if planet_key == "saturn" else swe.JUPITER
                max_days = 1150 if planet_key == "saturn" else 520
                step_days = 10 if planet_key == "saturn" else 5
                entry_str, exit_str, retro_windows = _scan_rasi_entry_exit_thirukanitha(
                    swe_module=swe,
                    body_id=body_id,
                    ayanamsa_label=ayanamsa_label,
                    target_date=date.fromisoformat(transit_date),
                    current_rasi_idx=pos.rasi_index,
                    max_days=max_days,
                    step_days=step_days,
                    utc_offset=transit_birth.utc_offset_hours + transit_birth.dst_hours,
                )
                timeline_ok = True
                timeline_note = "Computed via verified Swiss Ephemeris sidereal ephemeris."
            except ImportError:
                timeline_note = "Swiss Ephemeris unavailable for entry/exit scan."
        elif natal_chart.system == SystemType.VAKYA:
            if t_chart.verification_status == VerificationStatus.VERIFIED:
                timeline_note = "Vakya verified timeline active."
            else:
                timeline_ok = False
                timeline_note = (
                    "Rasi entry/exit & retrograde calendar omitted for Vakya because publisher Bija "
                    "offsets are not yet verified (prevents showing unverified transition dates)."
                )

    return TransitPlanetState(
        planet_key=planet_key,
        system=natal_chart.system,
        transit_date=transit_date,
        transit_time=transit_time,
        position=pos,
        house_from_janma_rasi=h_rasi,
        house_from_janma_lagna=h_lagna,
        verification_status=t_chart.verification_status,
        flags=list(t_chart.flags),
        rasi_entry_date=entry_str,
        rasi_exit_date=exit_str,
        retrograde_windows=retro_windows,
        timeline_available=timeline_ok,
        timeline_note=timeline_note,
    )


def compute_transit_saturn(
    natal_birth: BirthDetails,
    natal_chart: ChartResult,
    transit_date: str,
    transit_time: str = "06:00:00",
    ayanamsa_label: str = "Lahiri / Chitrapaksha",
    use_true_node: bool = True,
    compute_timeline: bool = True,
) -> TransitPlanetState:
    """Compute independent Transit Saturn (கோச்சார சனி) state for the chart's engine."""
    return compute_transit_planet_for_engine(
        planet_key="saturn",
        natal_birth=natal_birth,
        natal_chart=natal_chart,
        transit_date=transit_date,
        transit_time=transit_time,
        ayanamsa_label=ayanamsa_label,
        use_true_node=use_true_node,
        compute_timeline=compute_timeline,
    )
