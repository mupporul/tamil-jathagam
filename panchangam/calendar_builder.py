"""
Dual-engine Panchangam, Today's Gocharam (Transit), and Monthly Tamil Calendar builder.
Computes Thirukanitha and Vakya strictly independently without mixing engines.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from charts.patrika_view import ICS_ABBR_TA, _format_ics_deg
from engines.constants import NAKSHATRAS, PLANET_META, RASIS, normalize_deg
from models.types import BirthDetails, ChartResult, VerificationStatus
from panchangam.tamil_calendar import (
    FIXED_KARANAS,
    MOVABLE_KARANAS,
    THITHI_NAMES,
    WEEKDAYS_TA_EN,
    YOGAM_NAMES,
)

# 1-indexed 1/8th daytime slot per Python weekday() (Mon=0 .. Sun=6)
_RAHU_SLOT = {0: 2, 1: 7, 2: 5, 3: 6, 4: 4, 5: 3, 6: 8}
_YAMA_SLOT = {0: 4, 1: 3, 2: 2, 3: 1, 4: 7, 5: 6, 6: 5}
_KULI_SLOT = {0: 6, 1: 5, 2: 4, 3: 3, 4: 2, 5: 1, 6: 7}

# Traditional Tamil Nalla Neram windows (morning, evening) in 24h decimal hours
_NALLA_NERAM_SLOTS: Dict[int, Tuple[Tuple[float, float], Tuple[float, float]]] = {
    0: ((6.25, 7.25), (16.75, 17.75)),   # Mon
    1: ((7.75, 8.75), (16.75, 17.75)),   # Tue
    2: ((9.25, 10.25), (16.75, 17.75)),  # Wed
    3: ((10.75, 11.75), (16.75, 17.75)), # Thu
    4: ((9.25, 10.25), (16.75, 17.75)),  # Fri
    5: ((7.75, 8.75), (16.75, 17.75)),   # Sat
    6: ((6.25, 7.25), (15.50, 16.50)),   # Sun
}


def _parse_clock_hour_from_str(s: str, default_h: float) -> float:
    m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?", str(s or ""), flags=re.IGNORECASE)
    if not m:
        return default_h
    h = int(m.group(1))
    mi = int(m.group(2))
    sec = int(m.group(3) or 0)
    ap = (m.group(4) or "").upper()
    if ap == "PM" and h < 12:
        h += 12
    elif ap == "AM" and h == 12:
        h = 0
    return h + mi / 60.0 + sec / 3600.0


def _fmt_hhmm_12h(hour_f: float) -> str:
    tot_min = int(round((hour_f % 24.0) * 60.0)) % (24 * 60)
    h24, m = divmod(tot_min, 60)
    ap = "AM" if h24 < 12 else "PM"
    h12 = h24 % 12 or 12
    return f"{h12}:{m:02d} {ap}"


def _fmt_hhmmss_12h(hour_f: float) -> str:
    tot_sec = int(round((hour_f % 24.0) * 3600.0)) % (24 * 3600)
    h24, rem = divmod(tot_sec, 3600)
    m, sec = divmod(rem, 60)
    ap = "AM" if h24 < 12 else "PM"
    h12 = h24 % 12 or 12
    return f"{h12}:{m:02d}:{sec:02d} {ap}"


def _fmt_range(start_h: float, end_h: float) -> str:
    return f"{_fmt_hhmm_12h(start_h)} - {_fmt_hhmm_12h(end_h)}"


def _compute_day_timings(
    weekday_idx: int, sunrise_str: str, sunset_str: str
) -> Dict[str, str]:
    sr = _parse_clock_hour_from_str(sunrise_str, 6.0)
    ss = _parse_clock_hour_from_str(sunset_str, 18.0)
    if ss <= sr:
        ss = sr + 12.0
    seg = (ss - sr) / 8.0

    def _slot_str(slot_1based: int) -> str:
        s0 = sr + (slot_1based - 1) * seg
        s1 = s0 + seg
        return _fmt_range(s0, s1)

    m_win, e_win = _NALLA_NERAM_SLOTS[weekday_idx]
    return {
        "sunrise_clean": _fmt_hhmmss_12h(sr),
        "sunset_clean": _fmt_hhmmss_12h(ss),
        "rahukalam": _slot_str(_RAHU_SLOT[weekday_idx]),
        "yamagandam": _slot_str(_YAMA_SLOT[weekday_idx]),
        "kuligai": _slot_str(_KULI_SLOT[weekday_idx]),
        "nalla_neram": f"{_fmt_range(*m_win)} / {_fmt_range(*e_win)}",
    }


def _compute_udaya_nazhigai(sunrise_str: str, dt_local: datetime) -> str:
    sr_h = _parse_clock_hour_from_str(sunrise_str, 6.0)
    now_h = dt_local.hour + dt_local.minute / 60.0 + dt_local.second / 3600.0
    diff_h = now_h - sr_h
    if diff_h < 0:
        diff_h += 24.0
    tot_vipala = int(round(diff_h * 2.5 * 3600.0)) % (60 * 3600)
    nazh, rem = divmod(tot_vipala, 3600)
    vin, _sec = divmod(rem, 60)
    return f"{nazh:02d}:{vin:02d}:{_sec:02d}"


def _vratham_markers(sun_lon: float, moon_lon: float, tamil_day: int) -> List[Dict[str, str]]:
    diff = normalize_deg(moon_lon - sun_lon)
    thithi_idx = int(diff // 12.0) % 30
    markers: List[Dict[str, str]] = []
    if tamil_day == 1:
        markers.append({"key": "sankranti", "ta": "மாத பிறப்பு", "en": "Tamil Month Start", "sym": "☼"})
    if thithi_idx == 14:
        markers.append({"key": "pournami", "ta": "பௌர்ணமி", "en": "Pournami", "sym": "○"})
    elif thithi_idx == 29:
        markers.append({"key": "amavasai", "ta": "அமாவாசை", "en": "Amavasai", "sym": "●"})
    elif thithi_idx in (10, 25):
        markers.append({"key": "ekadashi", "ta": "ஏகாதசி", "en": "Ekadashi", "sym": "☾"})
    elif thithi_idx in (12, 27):
        markers.append({"key": "pradosham", "ta": "பிரதோஷம்", "en": "Pradosham", "sym": "★"})
    elif thithi_idx == 18:
        markers.append({"key": "sankatahara", "ta": "சங்கடகர சதுர்த்தி", "en": "Sankatahara Chaturthi", "sym": "◈"})
    elif thithi_idx == 5:
        markers.append({"key": "shashthi", "ta": "சஷ்டி", "en": "Shashthi", "sym": "✦"})
    return markers


def _extract_panchangam_snapshot(birth: BirthDetails, chart: ChartResult) -> Dict[str, Any]:
    p = chart.panchangam
    sun_pos = chart.planets.get("sun")
    moon_pos = chart.planets.get("moon")
    dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
    if not p or not sun_pos or not moon_pos:
        return {
            "available": False,
            "verification_status": chart.verification_status.value,
            "weekday_ta": "",
            "weekday_en": dt_local.strftime("%A"),
            "tamil_year_ta": "—",
            "tamil_year_en": "—",
            "tamil_month_ta": "—",
            "tamil_month_en": "—",
            "tamil_day": None,
            "tamil_date_ta": "—",
            "tamil_date_en": "—",
            "ayanam_ta": "—",
            "ayanam_en": "—",
            "ruthu_ta": "—",
            "ruthu_en": "—",
            "paksham_ta": "—",
            "paksham_en": "—",
            "thithi_ta": "—",
            "thithi_en": "—",
            "nakshatra_ta": "—",
            "nakshatra_en": "—",
            "pada": None,
            "yogam_ta": "—",
            "yogam_en": "—",
            "karanam_ta": "—",
            "karanam_en": "—",
            "sunrise": "—",
            "sunset": "—",
            "udaya_nazhigai": "—",
            "rahukalam": "—",
            "yamagandam": "—",
            "kuligai": "—",
            "nalla_neram": "—",
            "moon_rasi_ta": "—",
            "moon_rasi_en": "—",
            "chandrashtama_ta": "—",
            "chandrashtama_en": "—",
            "markers": [],
        }

    timings = _compute_day_timings(dt_local.weekday(), p.sunrise, p.sunset)
    udaya = _compute_udaya_nazhigai(p.sunrise, dt_local)
    moon_rasi_idx = moon_pos.rasi_index if moon_pos.rasi_index is not None else 0
    chand_idx = (moon_rasi_idx + 5) % 12
    chand_ta, chand_en = RASIS[chand_idx]
    t_day = p.tamil_day_approx if p.tamil_day_approx is not None else 1
    markers = _vratham_markers(sun_pos.longitude_deg or 0.0, moon_pos.longitude_deg or 0.0, t_day)

    return {
        "available": True,
        "verification_status": chart.verification_status.value,
        "weekday_ta": p.weekday_ta,
        "weekday_en": p.weekday_en,
        "tamil_year_ta": p.tamil_year_ta,
        "tamil_year_en": p.tamil_year_en,
        "tamil_month_ta": p.tamil_month_ta,
        "tamil_month_en": p.tamil_month_en,
        "tamil_day": t_day,
        "tamil_date_ta": f"{p.tamil_year_ta}, {p.tamil_month_ta} {t_day}",
        "tamil_date_en": f"{p.tamil_year_en}, {p.tamil_month_en} {t_day}",
        "ayanam_ta": p.ayanam_ta,
        "ayanam_en": p.ayanam_en,
        "ruthu_ta": p.ruthu_ta,
        "ruthu_en": p.ruthu_en,
        "paksham_ta": p.paksham_ta,
        "paksham_en": p.paksham_en,
        "thithi_ta": p.thithi_ta,
        "thithi_en": p.thithi_en,
        "nakshatra_ta": p.nakshatra_ta,
        "nakshatra_en": p.nakshatra_en,
        "pada": p.pada if p.pada is not None else 1,
        "yogam_ta": p.yogam_ta,
        "yogam_en": p.yogam_en,
        "karanam_ta": p.karanam_ta,
        "karanam_en": p.karanam_en,
        "sunrise": timings["sunrise_clean"],
        "sunset": timings["sunset_clean"],
        "udaya_nazhigai": udaya,
        "rahukalam": timings["rahukalam"],
        "yamagandam": timings["yamagandam"],
        "kuligai": timings["kuligai"],
        "nalla_neram": timings["nalla_neram"],
        "moon_rasi_ta": moon_pos.rasi_ta,
        "moon_rasi_en": moon_pos.rasi_en,
        "chandrashtama_ta": chand_ta,
        "chandrashtama_en": chand_en,
        "markers": markers,
    }


def _extract_planet_snapshot(chart: ChartResult) -> Dict[str, Dict[str, Any]]:
    rows: Dict[str, Dict[str, Any]] = {}
    for key, ta_lbl, en_lbl, abbr in PLANET_META:
        pos = chart.planets.get(key)
        if not pos:
            continue
        lon = pos.longitude_deg or 0.0
        ics_abbr = ICS_ABBR_TA.get(key, abbr)
        if pos.retrograde and key not in ("rahu", "ketu", "lagna"):
            ics_abbr = f"{ics_abbr}(வ)"
        rows[key] = {
            "key": key,
            "name_ta": ta_lbl,
            "name_en": en_lbl,
            "abbr": ics_abbr,
            "longitude_deg": round(lon, 6),
            "deg_360": _format_ics_deg(lon),
            "deg_30": _format_ics_deg(pos.deg_in_rasi),
            "rasi_index": pos.rasi_index,
            "rasi_ta": pos.rasi_ta,
            "rasi_en": pos.rasi_en,
            "nakshatra_ta": pos.nakshatra_ta,
            "nakshatra_en": pos.nakshatra_en,
            "pada": pos.pada or 1,
            "retrograde": bool(pos.retrograde),
        }
    return rows


GOCHARAM_ABBR_TA: Dict[str, str] = {
    "sun": "சூரி",
    "moon": "சந்",
    "mars": "செவ்",
    "mercury": "புதன்",
    "jupiter": "குரு",
    "venus": "சுக்",
    "saturn": "சனி",
    "rahu": "ராகு",
    "ketu": "கேது",
}

GOCHARAM_ABBR_EN: Dict[str, str] = {
    "sun": "Sun",
    "moon": "Moon",
    "mars": "Mars",
    "mercury": "Merc",
    "jupiter": "Jup",
    "venus": "Ven",
    "saturn": "Sat",
    "rahu": "Rahu",
    "ketu": "Ketu",
}

RASI_SHORT_TA: Tuple[str, ...] = (
    "மேஷ", "ரிஷ", "மிது", "கட", "சிம்", "கன்",
    "துலா", "விரு", "தனு", "மக", "கும்", "மீன",
)

RASI_SHORT_EN: Tuple[str, ...] = (
    "Ari", "Tau", "Gem", "Can", "Leo", "Vir",
    "Lib", "Sco", "Sag", "Cap", "Aqu", "Pis",
)


def _build_gocharam_boxes(chart: ChartResult) -> Dict[int, List[Dict[str, Any]]]:
    boxes: Dict[int, List[Dict[str, Any]]] = {i: [] for i in range(12)}
    for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos or pos.rasi_index is None:
            continue
        boxes[pos.rasi_index].append(
            {
                "key": key,
                "ta": GOCHARAM_ABBR_TA.get(key, pos.abbr_ta),
                "en": GOCHARAM_ABBR_EN.get(key, key.title()),
                "retrograde": bool(pos.retrograde and key not in ("rahu", "ketu")),
            }
        )
    return boxes


def _compute_month_transits(
    birth: BirthDetails,
    chart: ChartResult,
    engine: Any,
    is_thiru: bool,
) -> List[Dict[str, Any]]:
    """
    Scan the current Tamil month around `birth.date_of_birth` using ONLY `engine`
    and detect non-Moon planetary Rasi entries (பெயர்ச்சி) formatted like `02 - சிம் - செவ்`.
    """
    from datetime import timedelta

    p = chart.panchangam
    if not p or not chart.planets:
        return []

    target_month = p.tamil_month_ta
    target_day = p.tamil_day_approx if p.tamil_day_approx is not None else 1
    anchor_date = date.fromisoformat(birth.date_of_birth)

    def _eval_day(d_obj: date, hms: str) -> ChartResult:
        b = _make_birth_for_place(
            iso_date=d_obj.isoformat(),
            hms_time=hms,
            place=birth.birthplace,
            country=birth.country,
            latitude=birth.latitude,
            longitude=birth.longitude,
            timezone_name=birth.timezone_name,
            utc_offset_hours=birth.utc_offset_hours,
            dst_hours=birth.dst_hours,
        )
        if is_thiru:
            return engine.calculate(b, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
        return engine.calculate(b)

    # Walk backward from anchor_date to locate Tamil day 1 of `target_month`
    probe = anchor_date
    start_date = anchor_date
    for _ in range(max(target_day + 3, 35)):
        prev_d = probe - timedelta(days=1)
        prev_chart = _eval_day(prev_d, birth.time_of_birth)
        prev_p = prev_chart.panchangam
        if not prev_p or prev_p.tamil_month_ta != target_month:
            start_date = probe
            break
        start_date = prev_d
        probe = prev_d

    # Establish baseline positions on the day just before the Tamil month starts
    transit_keys = ("sun", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu")
    day_before = start_date - timedelta(days=1)
    prev_chart = _eval_day(day_before, "23:55:00")
    prev_rasi: Dict[str, int] = {}
    for k in transit_keys:
        pos = prev_chart.planets.get(k)
        if pos and pos.rasi_index is not None:
            prev_rasi[k] = pos.rasi_index

    transits: List[Dict[str, Any]] = []
    for offset in range(34):
        cur_d = start_date + timedelta(days=offset)
        cur_chart = _eval_day(cur_d, "23:55:00")
        cur_p = cur_chart.panchangam
        if not cur_p or cur_p.tamil_month_ta != target_month:
            if offset > 0:
                break
            continue
        t_day = cur_p.tamil_day_approx if cur_p.tamil_day_approx is not None else (offset + 1)
        for k in transit_keys:
            pos = cur_chart.planets.get(k)
            if not pos or pos.rasi_index is None:
                continue
            r_idx = pos.rasi_index
            old_r = prev_rasi.get(k)
            if old_r is not None and r_idx != old_r:
                # Skip Sun on Tamil day 1 (Solar Sankranti defines the Tamil month start itself)
                if not (k == "sun" and t_day <= 1):
                    r_short_ta = RASI_SHORT_TA[r_idx]
                    r_short_en = RASI_SHORT_EN[r_idx]
                    p_ta = GOCHARAM_ABBR_TA[k]
                    p_en = GOCHARAM_ABBR_EN[k]
                    transits.append(
                        {
                            "date": cur_d.isoformat(),
                            "tamil_day": t_day,
                            "planet_key": k,
                            "rasi_index": r_idx,
                            "label_ta": f"{t_day:02d} - {r_short_ta} - {p_ta}",
                            "label_en": f"{t_day:02d} - {r_short_en} - {p_en}",
                        }
                    )
            prev_rasi[k] = r_idx
    return transits



def _make_birth_for_place(
    iso_date: str,
    hms_time: str,
    place: str = "Chennai",
    country: str = "India",
    latitude: float = 13.0827,
    longitude: float = 80.2707,
    timezone_name: str = "Asia/Kolkata",
    utc_offset_hours: float = 5.5,
    dst_hours: float = 0.0,
) -> BirthDetails:
    return BirthDetails(
        name="",
        gender="",
        date_of_birth=iso_date,
        time_of_birth=hms_time,
        country=country,
        state="",
        district=place,
        birthplace=place,
        latitude=latitude,
        longitude=longitude,
        timezone_name=timezone_name,
        utc_offset_hours=utc_offset_hours,
        dst_hours=dst_hours,
    )


def compute_daily_dual_panchangam(
    birth: BirthDetails,
    thiru_engine: Optional[Any] = None,
    vakya_engine: Optional[Any] = None,
) -> Dict[str, Any]:
    from engines.thirukanitha import ThirukanithaEngine
    from engines.vakya import VakyaEngine

    te = thiru_engine or ThirukanithaEngine()
    ve = vakya_engine or VakyaEngine()
    thiru = te.calculate(birth, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
    vakya = ve.calculate(birth)

    t_snap = _extract_panchangam_snapshot(birth, thiru)
    v_snap = _extract_panchangam_snapshot(birth, vakya)

    both_avail = t_snap["available"] and v_snap["available"]
    diffs = {
        "tamil_date": both_avail and ((t_snap["tamil_month_ta"], t_snap["tamil_day"]) != (v_snap["tamil_month_ta"], v_snap["tamil_day"])),
        "thithi": both_avail and (t_snap["thithi_ta"] != v_snap["thithi_ta"]),
        "nakshatra": both_avail and ((t_snap["nakshatra_ta"], t_snap["pada"]) != (v_snap["nakshatra_ta"], v_snap["pada"])),
        "yogam": both_avail and (t_snap["yogam_ta"] != v_snap["yogam_ta"]),
        "karanam": both_avail and (t_snap["karanam_ta"] != v_snap["karanam_ta"]),
        "sunrise": both_avail and (t_snap["sunrise"] != v_snap["sunrise"]),
    }
    return {
        "date": birth.date_of_birth,
        "time": birth.time_of_birth,
        "place": f"{birth.birthplace}, {birth.country}" if birth.country else birth.birthplace,
        "thirukanitha": t_snap,
        "vakya": v_snap,
        "diffs": diffs,
    }


def compute_gocharam_payload(
    birth: BirthDetails,
    thiru_engine: Optional[Any] = None,
    vakya_engine: Optional[Any] = None,
) -> Dict[str, Any]:
    from engines.thirukanitha import ThirukanithaEngine
    from engines.vakya import VakyaEngine

    te = thiru_engine or ThirukanithaEngine()
    ve = vakya_engine or VakyaEngine()
    thiru = te.calculate(birth, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
    vakya = ve.calculate(birth)

    t_planets = _extract_planet_snapshot(thiru)
    v_planets = _extract_planet_snapshot(vakya)
    t_boxes = _build_gocharam_boxes(thiru)
    v_boxes = _build_gocharam_boxes(vakya)
    t_transits = _compute_month_transits(birth, thiru, te, is_thiru=True) if t_planets else []
    v_transits = _compute_month_transits(birth, vakya, ve, is_thiru=False) if v_planets else []

    comparison_rows: List[Dict[str, Any]] = []
    for key, ta_lbl, en_lbl, abbr in PLANET_META:
        if key == "lagna":
            continue
        tp = t_planets.get(key)
        vp = v_planets.get(key)
        both_ok = bool(tp and vp)
        rasi_diff = bool(both_ok and tp["rasi_index"] != vp["rasi_index"])
        nak_diff = bool(both_ok and tp["nakshatra_ta"] != vp["nakshatra_ta"])
        pada_diff = bool(both_ok and tp["pada"] != vp["pada"])
        comparison_rows.append(
            {
                "key": key,
                "name_ta": ta_lbl,
                "name_en": en_lbl,
                "abbr": abbr,
                "thirukanitha": tp,
                "vakya": vp,
                "rasi_differs": rasi_diff,
                "nakshatra_differs": nak_diff,
                "pada_differs": pada_diff,
                "differs": bool(rasi_diff or nak_diff or pada_diff),
            }
        )

    t_snap = _extract_panchangam_snapshot(birth, thiru)
    v_snap = _extract_panchangam_snapshot(birth, vakya)
    both_avail = t_snap["available"] and v_snap["available"]
    diffs = {
        "tamil_date": both_avail and ((t_snap["tamil_month_ta"], t_snap["tamil_day"]) != (v_snap["tamil_month_ta"], v_snap["tamil_day"])),
        "thithi": both_avail and (t_snap["thithi_ta"] != v_snap["thithi_ta"]),
        "nakshatra": both_avail and ((t_snap["nakshatra_ta"], t_snap["pada"]) != (v_snap["nakshatra_ta"], v_snap["pada"])),
        "yogam": both_avail and (t_snap["yogam_ta"] != v_snap["yogam_ta"]),
        "karanam": both_avail and (t_snap["karanam_ta"] != v_snap["karanam_ta"]),
        "sunrise": both_avail and (t_snap["sunrise"] != v_snap["sunrise"]),
    }
    return {
        "birth": {
            "date_of_birth": birth.date_of_birth,
            "time_of_birth": birth.time_of_birth,
            "birthplace": birth.birthplace,
            "country": birth.country,
            "latitude": birth.latitude,
            "longitude": birth.longitude,
            "utc_offset_hours": birth.utc_offset_hours,
            "dst_hours": birth.dst_hours,
        },
        "thirukanitha": {
            "available": bool(t_planets),
            "verification_status": thiru.verification_status.value,
            "flags": [{"code": f.code, "message_ta": f.message_ta, "message_en": f.message_en} for f in thiru.flags],
            "rasi_boxes": t_boxes,
            "month_transits": t_transits,
            "planets": t_planets,
            "panchangam": t_snap,
        },
        "vakya": {
            "available": bool(v_planets),
            "verification_status": vakya.verification_status.value,
            "flags": [{"code": f.code, "message_ta": f.message_ta, "message_en": f.message_en} for f in vakya.flags],
            "rasi_boxes": v_boxes,
            "month_transits": v_transits,
            "planets": v_planets,
            "panchangam": v_snap,
        },
        "planet_comparison": comparison_rows,
        "panchangam_diffs": diffs,
    }


def compute_monthly_dual_calendar(
    year: int,
    month: int,
    place: str = "Chennai",
    country: str = "India",
    latitude: float = 13.0827,
    longitude: float = 80.2707,
    timezone_name: str = "Asia/Kolkata",
    utc_offset_hours: float = 5.5,
    dst_hours: float = 0.0,
) -> Dict[str, Any]:
    from engines.thirukanitha import ThirukanithaEngine
    from engines.vakya import VakyaEngine

    te = ThirukanithaEngine()
    ve = VakyaEngine()

    _, num_days = calendar.monthrange(year, month)
    first_weekday_mon0 = date(year, month, 1).weekday()
    leading_blanks = (first_weekday_mon0 + 1) % 7

    days: List[Dict[str, Any]] = []
    tamil_months_thiru: List[str] = []
    tamil_months_vakya: List[str] = []

    for day_num in range(1, num_days + 1):
        iso_d = f"{year:04d}-{month:02d}-{day_num:02d}"
        b = _make_birth_for_place(
            iso_date=iso_d,
            hms_time="06:30:00",
            place=place,
            country=country,
            latitude=latitude,
            longitude=longitude,
            timezone_name=timezone_name,
            utc_offset_hours=utc_offset_hours,
            dst_hours=dst_hours,
        )
        daily = compute_daily_dual_panchangam(b, thiru_engine=te, vakya_engine=ve)
        t_p = daily["thirukanitha"]
        v_p = daily["vakya"]
        if t_p["available"] and t_p["tamil_month_ta"] not in tamil_months_thiru:
            tamil_months_thiru.append(t_p["tamil_month_ta"])
        if v_p["available"] and v_p["tamil_month_ta"] not in tamil_months_vakya:
            tamil_months_vakya.append(v_p["tamil_month_ta"])

        days.append(
            {
                "date": iso_d,
                "day": day_num,
                "weekday_idx": date(year, month, day_num).weekday(),
                "thirukanitha": t_p,
                "vakya": v_p,
                "diffs": daily["diffs"],
            }
        )

    return {
        "year": year,
        "month": month,
        "month_name_en": calendar.month_name[month],
        "leading_blanks": leading_blanks,
        "num_days": num_days,
        "tamil_months_ta": " - ".join(tamil_months_thiru) if tamil_months_thiru else " - ".join(tamil_months_vakya),
        "tamil_months_vakya_ta": " - ".join(tamil_months_vakya),
        "place": f"{place}, {country}" if country else place,
        "days": days,
    }


VEDIC_6_RITU_TA: Tuple[str, ...] = (
    "வசந்த ருது",
    "கிரீஷ்ம ருது",
    "வர்ஷ ருது",
    "சரத் ருது",
    "ஹேமந்த ருது",
    "சிசிர ருது",
)

SOLAR_MASA_NAME_TA: Tuple[str, ...] = (
    "மேஷ மாதம்",
    "ரிஷப மாதம்",
    "மிதுன மாதம்",
    "கடக மாதம்",
    "சிம்ம மாதம்",
    "கன்னி மாதம்",
    "துலா மாதம்",
    "விருச்சிக மாதம்",
    "தனுர் மாதம்",
    "மகர மாதம்",
    "கும்ப மாதம்",
    "மீன மாதம்",
)

# Standard weekday Shoolam & Pariharam (Mon=0 .. Sun=6)
_SHOOLAM_PARIHARAM: Dict[int, Tuple[str, str]] = {
    0: ("கிழக்கு", "தயிர்"),
    1: ("வடக்கு", "பால்"),
    2: ("வடக்கு", "பால்"),
    3: ("தெற்கு", "தைலம்"),
    4: ("மேற்கு", "வெல்லம்"),
    5: ("கிழக்கு", "தயிர்"),
    6: ("மேற்கு", "வெல்லம்"),
}

# Standard Tamil Amirtha / Marana Nakshatra indices (0..26, Mon=0 .. Sun=6); all others = Siddha Yogam
_AMIRTHA_NAK_BY_WD: Dict[int, set[int]] = {
    0: {3, 6, 14, 21},          # Mon: Rohini, Punarpoosam, Swathi, Thiruvonam
    1: {11, 18},                # Tue: Uthiram, Moolam
    2: {10, 11, 19, 20, 24},    # Wed: Pooram, Uthiram, Pooradam, Uthiradam, Poorattadhi
    3: {14, 18},                # Thu: Swathi, Moolam
    4: {0, 7, 12, 18},          # Fri: Ashwini, Poosam, Hastham, Moolam
    5: {3, 5, 10, 12, 14, 21, 23},  # Sat: Rohini, Thiruvadhirai, Pooram, Hastham, Swathi, Thiruvonam, Sadhayam
    6: {11, 18, 20, 21, 25, 26},    # Sun: Uthiram, Moolam, Uthiradam, Thiruvonam, Uthirattadhi, Revathi
}

_MARANA_NAK_BY_WD: Dict[int, set[int]] = {
    0: {2, 8, 13, 15, 20},      # Mon: Krittika, Aayilyam, Chithirai, Visakam, Uthiradam
    1: {3, 5, 15, 24},          # Tue: Rohini, Thiruvadhirai, Visakam, Poorattadhi
    2: {12},                    # Wed: Hastham
    3: {2, 5, 11, 16, 23},      # Thu: Krittika, Thiruvadhirai, Uthiram, Anusham, Sadhayam
    4: {3, 8, 9, 21},           # Fri: Rohini, Aayilyam, Magam, Thiruvonam
    5: {8, 11, 13, 24},         # Sat: Aayilyam, Uthiram, Chithirai, Poorattadhi
    6: {1, 9, 15, 16, 17, 22},  # Sun: Bharani(Prabalarishta), Magam, Visakam, Anusham, Kettai, Avittam
}

# Gowri Panchangam daytime 8 equal parts from Sunrise -> Sunset (Mon=0 .. Sun=6)
_GOWRI_DAY_SEQ: Dict[int, Tuple[str, ...]] = {
    0: ("அமிர்தம்", "விஷம்", "ரோகம்", "லாபம்", "தனம்", "சுகம்", "சோரம்", "உத்தி"),
    1: ("ரோகம்", "லாபம்", "தனம்", "சுகம்", "சோரம்", "உத்தி", "விஷம்", "அமிர்தம்"),
    2: ("லாபம்", "தனம்", "சுகம்", "சோரம்", "விஷம்", "உத்தி", "அமிர்தம்", "ரோகம்"),
    3: ("தனம்", "சுகம்", "சோரம்", "உத்தி", "அமிர்தம்", "விஷம்", "ரோகம்", "லாபம்"),
    4: ("சுகம்", "சோரம்", "உத்தி", "விஷம்", "அமிர்தம்", "ரோகம்", "லாபம்", "தனம்"),
    5: ("சோரம்", "உத்தி", "விஷம்", "அமிர்தம்", "ரோகம்", "லாபம்", "தனம்", "சுகம்"),
    6: ("உத்தி", "அமிர்தம்", "ரோகம்", "லாபம்", "தனம்", "சுகம்", "சோரம்", "விஷம்"),
}


def compute_vedic_ritu_ta(sun_rasi_idx: int) -> str:
    return VEDIC_6_RITU_TA[(int(sun_rasi_idx) // 2) % 6]


def compute_saka_year(d_obj: date) -> int:
    start_day = 21 if calendar.isleap(d_obj.year) else 22
    if d_obj.month > 3 or (d_obj.month == 3 and d_obj.day >= start_day):
        return d_obj.year - 78
    return d_obj.year - 79


def compute_shoolam_pariharam(weekday_idx: int) -> Tuple[str, str]:
    return _SHOOLAM_PARIHARAM[int(weekday_idx) % 7]


def compute_chandrashtama(moon_nak_idx: int, moon_rasi_idx: int) -> Tuple[str, str]:
    ch_nak_idx = (int(moon_nak_idx) + 12) % 27
    ch_rasi_idx = (int(moon_rasi_idx) + 5) % 12
    return NAKSHATRAS[ch_nak_idx][0], RASIS[ch_rasi_idx][0]


def compute_vara_yogam_ta(weekday_idx: int, nak_idx: int) -> str:
    wd = int(weekday_idx) % 7
    ni = int(nak_idx) % 27
    if wd == 6 and ni == 1:
        return "பிரபலாரிஷ்ட யோகம்"
    if ni in _AMIRTHA_NAK_BY_WD[wd]:
        return "அமிர்த யோகம்"
    if ni in _MARANA_NAK_BY_WD[wd]:
        return "மரண யோகம்"
    return "சித்த யோகம்"


def compute_gowri_day_timings(weekday_idx: int, sunrise_h: float, sunset_h: float) -> Tuple[str, str]:
    wd = int(weekday_idx) % 7
    ss = sunset_h if sunset_h > sunrise_h else (sunrise_h + 12.0)
    seg = (ss - sunrise_h) / 8.0
    seq = _GOWRI_DAY_SEQ[wd]

    def _slot_label(idx: int) -> str:
        s0 = sunrise_h + idx * seg
        s1 = s0 + seg
        return f"{_fmt_hhmm_12h(s0)} - {_fmt_hhmm_12h(s1)} ({seq[idx]})"

    good_order = ("அமிர்தம்", "லாபம்", "தனம்", "சுகம்")
    morning_idx = 0
    for want in good_order:
        found = [i for i in range(4) if seq[i] == want]
        if found:
            morning_idx = found[0]
            break
    else:
        for i in range(4):
            if seq[i] == "உத்தி":
                morning_idx = i
                break

    evening_idx = 7
    for want in good_order:
        found = [i for i in range(4, 8) if seq[i] == want]
        if found:
            evening_idx = found[-1]
            break
    else:
        for i in range(4, 8):
            if seq[i] == "உத்தி":
                evening_idx = i
                break

    return _slot_label(morning_idx), _slot_label(evening_idx)


def _fmt_ta_clock_from_dt(dt_val: datetime, base_date: date) -> str:
    h = dt_val.hour
    m = dt_val.minute
    h12 = h % 12 or 12
    if h < 12:
        prefix = "கா."
    elif h < 16:
        prefix = "மதி."
    elif h < 19:
        prefix = "மா."
    else:
        prefix = "இர."
    day_diff = (dt_val.date() - base_date).days
    suffix = " (மறுநாள்)" if day_diff >= 1 else ""
    return f"{prefix} {h12:02d}:{m:02d}{suffix}"


def _fmt_nazh_vin(nazh_float: float) -> Tuple[int, int, str]:
    tot_vin = max(0, int(round(max(0.0, nazh_float) * 60.0)))
    nazh, vin = divmod(tot_vin, 60)
    return nazh, vin, f"நா. {nazh} வி. {vin:02d}"


def _thithi_name_for_idx(th_idx: int) -> Tuple[str, str]:
    i = int(th_idx) % 30
    if i < 15:
        return THITHI_NAMES[i][0], "வளர்பிறை"
    k_pos = i - 15
    return (THITHI_NAMES[15][0] if k_pos == 14 else THITHI_NAMES[k_pos][0]), "தேய்பிறை"


def _karanam_name_for_idx(kar_idx: int) -> str:
    i = int(kar_idx) % 60
    if i in FIXED_KARANAS:
        return FIXED_KARANAS[i][0]
    return MOVABLE_KARANAS[(i - 1) % 7][0]


def _find_next_discrete_transition(
    jd_start: float,
    fn_idx: Callable[[float], int],
    max_hours: float = 38.0,
    step_hours: float = 0.5,
) -> Optional[Tuple[int, float, int]]:
    idx0 = fn_idx(jd_start)
    step_jd = step_hours / 24.0
    max_steps = int(max_hours / step_hours)
    prev_jd = jd_start
    for step in range(1, max_steps + 1):
        cur_jd = jd_start + step * step_jd
        idx1 = fn_idx(cur_jd)
        if idx1 != idx0:
            lo, hi = prev_jd, cur_jd
            for _ in range(16):
                mid = 0.5 * (lo + hi)
                if fn_idx(mid) == idx0:
                    lo = mid
                else:
                    hi = mid
            return idx0, hi, fn_idx(hi + 1e-6)
        prev_jd = cur_jd
    return None


def _birth_to_dict(birth: BirthDetails) -> Dict[str, Any]:
    return {
        "date_of_birth": birth.date_of_birth,
        "time_of_birth": birth.time_of_birth,
        "birthplace": birth.birthplace,
        "country": birth.country,
        "latitude": birth.latitude,
        "longitude": birth.longitude,
        "timezone_name": birth.timezone_name,
        "utc_offset_hours": birth.utc_offset_hours,
        "dst_hours": birth.dst_hours,
    }


def _assemble_daily_sheet_payload(
    birth: BirthDetails,
    birth_dict: Dict[str, Any],
    chart: ChartResult,
    dt_loc: datetime,
    jd_mid_ut: float,
    jd_rise: float,
    jd_set: float,
    jd_to_local_dt: Callable[[float], datetime],
    sun_moon_at: Callable[[float], Tuple[float, float]],
    lagna_rasi_at: Callable[[float], int],
    engine: Any,
    is_thiru: bool,
    engine_key: str,
    system_label_ta: str,
    footer_title_ta: str,
) -> Dict[str, Any]:
    sunrise_h = (jd_rise - jd_mid_ut) * 24.0
    sunset_h = (jd_set - jd_mid_ut) * 24.0

    def _thithi_idx_at(jd_val: float) -> int:
        s_l, m_l = sun_moon_at(jd_val)
        return int(normalize_deg(m_l - s_l) // 12.0) % 30

    def _nak_idx_at(jd_val: float) -> int:
        _, m_l = sun_moon_at(jd_val)
        return int(m_l // (360.0 / 27.0)) % 27

    def _yogam_idx_at(jd_val: float) -> int:
        s_l, m_l = sun_moon_at(jd_val)
        return int(normalize_deg(s_l + m_l) // (360.0 / 27.0)) % 27

    def _karanam_idx_at(jd_val: float) -> int:
        s_l, m_l = sun_moon_at(jd_val)
        return int(normalize_deg(m_l - s_l) // 6.0) % 60

    th_trans = _find_next_discrete_transition(jd_rise, _thithi_idx_at)
    nak_trans = _find_next_discrete_transition(jd_rise, _nak_idx_at)
    yog_trans = _find_next_discrete_transition(jd_rise, _yogam_idx_at)
    kar_trans = _find_next_discrete_transition(jd_rise, _karanam_idx_at, max_hours=24.0, step_hours=0.25)
    lagna_trans = _find_next_discrete_transition(jd_rise, lagna_rasi_at, max_hours=4.0, step_hours=0.08)

    p = chart.panchangam
    assert p is not None
    sun_pos = chart.planets["sun"]
    moon_pos = chart.planets["moon"]
    timings = _compute_day_timings(dt_loc.weekday(), p.sunrise, p.sunset)
    udaya_nazhigai = _compute_udaya_nazhigai(p.sunrise, dt_loc)
    gowri_morning, gowri_evening = compute_gowri_day_timings(dt_loc.weekday(), sunrise_h, sunset_h)
    shoolam_ta, pariharam_ta = compute_shoolam_pariharam(dt_loc.weekday())

    if th_trans:
        th0, th_end_jd, th1 = th_trans
        th0_ta, _th0_pirai = _thithi_name_for_idx(th0)
        th1_ta, _ = _thithi_name_for_idx(th1)
        th_end_str = _fmt_ta_clock_from_dt(jd_to_local_dt(th_end_jd), dt_loc.date())
        _, _, th_nazh_str = _fmt_nazh_vin((th_end_jd - jd_rise) * 60.0)
        thithi_line = f"{th0_ta} ({th_nazh_str}, {th_end_str} வரை), பின்பு {th1_ta}"
    else:
        thithi_line = p.thithi_ta

    if nak_trans:
        nk0, nk_end_jd, nk1 = nak_trans
        nk0_ta = NAKSHATRAS[nk0][0]
        nk1_ta = NAKSHATRAS[nk1][0]
        nk_end_dt = jd_to_local_dt(nk_end_jd)
        nk_end_str = _fmt_ta_clock_from_dt(nk_end_dt, dt_loc.date())
        _, _, nk_nazh_str = _fmt_nazh_vin((nk_end_jd - jd_rise) * 60.0)
        nak_line = f"{nk0_ta} ({nk_nazh_str}, {nk_end_str} வரை), பின்பு {nk1_ta}"
        vy0 = compute_vara_yogam_ta(dt_loc.weekday(), nk0)
        vy1 = compute_vara_yogam_ta(dt_loc.weekday(), nk1)
        vara_yogam_str = (
            vy0
            if (vy0 == vy1 or nk_end_dt.date() > dt_loc.date())
            else f"{vy0} ({nk_end_str} வரை), பின்பு {vy1}"
        )
        dom_nk = nk1 if (nk_end_dt.date() == dt_loc.date() and nk_end_dt.hour < 13) else nk0
        ch_nak_ta, ch_rasi_ta = compute_chandrashtama(
            dom_nk, int(normalize_deg(sun_moon_at(jd_rise)[1]) // 30.0)
        )
    else:
        nak_line = f"{p.nakshatra_ta} (பாதம் {p.pada})"
        vara_yogam_str = compute_vara_yogam_ta(dt_loc.weekday(), moon_pos.nakshatra_index or 0)
        ch_nak_ta, ch_rasi_ta = compute_chandrashtama(
            moon_pos.nakshatra_index or 0, moon_pos.rasi_index or 0
        )

    if yog_trans:
        yg0, yg_end_jd, yg1 = yog_trans
        yg0_ta = YOGAM_NAMES[yg0][0]
        yg1_ta = YOGAM_NAMES[yg1][0]
        yg_end_str = _fmt_ta_clock_from_dt(jd_to_local_dt(yg_end_jd), dt_loc.date())
        nithya_yogam_line = f"{yg0_ta} ({yg_end_str} வரை), பின்பு {yg1_ta}"
    else:
        nithya_yogam_line = p.yogam_ta

    if kar_trans:
        kr0, kr_end_jd, kr1 = kar_trans
        kr0_ta = _karanam_name_for_idx(kr0)
        kr1_ta = _karanam_name_for_idx(kr1)
        kr_end_str = _fmt_ta_clock_from_dt(jd_to_local_dt(kr_end_jd), dt_loc.date())
        karanam_line = f"{kr0_ta} ({kr_end_str} வரை), பின்பு {kr1_ta}"
    else:
        karanam_line = p.karanam_ta

    rise_lagna_idx = lagna_rasi_at(jd_rise)
    rise_lagna_rasi_ta = RASIS[rise_lagna_idx][0]
    if lagna_trans:
        _, lg_end_jd, _ = lagna_trans
        lg_nazh, lg_vin, lg_iruppu_str = _fmt_nazh_vin((lg_end_jd - jd_rise) * 60.0)
    else:
        lg_nazh, lg_vin, lg_iruppu_str = 0, 0, "—"

    days_total = 366 if calendar.isleap(dt_loc.year) else 365
    yday = dt_loc.timetuple().tm_yday
    rem_days = days_total - yday

    s_rasi_idx = sun_pos.rasi_index if sun_pos.rasi_index is not None else 0
    sun_calc_rasi = s_rasi_idx
    for r_i, r_ta_m in enumerate(
        (
            "சித்திரை", "வைகாசி", "ஆனி", "ஆடி", "ஆவணி", "புரட்டாசி",
            "ஐப்பசி", "கார்த்திகை", "மார்கழி", "தை", "மாசி", "பங்குனி",
        )
    ):
        if p.tamil_month_ta == r_ta_m:
            sun_calc_rasi = r_i
            break

    vrathams = _vratham_markers(
        sun_pos.longitude_deg or 0.0,
        moon_pos.longitude_deg or 0.0,
        p.tamil_day_approx or 1,
    )

    m_nn_raw, e_nn_raw = _NALLA_NERAM_SLOTS[dt_loc.weekday()]
    m_nn_str = _fmt_range(*m_nn_raw)
    e_nn_str = _fmt_range(*e_nn_raw)

    boxes = _build_gocharam_boxes(chart)
    month_transits = _compute_month_transits(birth, chart, engine, is_thiru=is_thiru)
    pirai_short = "வளர்பிறை" if "வளர்பிறை" in p.paksham_ta else "தேய்பிறை"
    paksham_short = "சுக்ல பட்சம்" if pirai_short == "வளர்பிறை" else "கிருஷ்ண பட்சம்"

    return {
        "available": True,
        "engine_key": engine_key,
        "system_label_ta": system_label_ta,
        "footer_title_ta": footer_title_ta,
        "verification_status": chart.verification_status.value,
        "flags": [
            {"code": f.code, "message_ta": f.message_ta, "message_en": f.message_en}
            for f in chart.flags
        ],
        "birth": birth_dict,
        "hero": {
            "day_dd": f"{dt_loc.day:02d}",
            "month_mm": f"{dt_loc.month:02d}",
            "year_yy": f"{dt_loc.year % 100:02d}",
            "month_short_en": dt_loc.strftime("%b").upper(),
            "weekday_short_en": dt_loc.strftime("%a").upper(),
            "weekday_ta": p.weekday_ta,
            "day_of_year": yday,
            "days_remaining": rem_days,
            "days_total": days_total,
        },
        "tamil_card": {
            "tamil_year_ta": p.tamil_year_ta,
            "tamil_month_ta": p.tamil_month_ta,
            "tamil_day": p.tamil_day_approx or 1,
        },
        "header_summary": {
            "ayanam_ta": p.ayanam_ta,
            "tamil_ruthu_ta": p.ruthu_ta,
            "vedic_ritu_ta": compute_vedic_ritu_ta(sun_calc_rasi),
            "saka_year": compute_saka_year(dt_loc.date()),
            "solar_masa_ta": SOLAR_MASA_NAME_TA[sun_calc_rasi],
            "paksham_ta": paksham_short,
            "pirai_ta": pirai_short,
            "vratham_markers": vrathams,
        },
        "panchangam_lines": {
            "thithi_line": thithi_line,
            "nakshatra_line": nak_line,
            "nithya_yogam_line": nithya_yogam_line,
            "vara_yogam_ta": vara_yogam_str,
            "karanam_line": karanam_line,
            "active_thithi_ta": p.thithi_ta,
            "active_nakshatra_ta": f"{p.nakshatra_ta} ({p.pada})",
            "active_yogam_ta": p.yogam_ta,
            "active_karanam_ta": p.karanam_ta,
        },
        "timings_grid": {
            "nalla_neram_morning": m_nn_str,
            "nalla_neram_evening": e_nn_str,
            "gowri_morning": gowri_morning,
            "gowri_evening": gowri_evening,
            "rahukalam": timings["rahukalam"],
            "kuligai": timings["kuligai"],
            "yamagandam": timings["yamagandam"],
            "shoolam_ta": shoolam_ta,
            "pariharam_ta": pariharam_ta,
            "udaya_lagna_rasi_ta": rise_lagna_rasi_ta,
            "lagna_iruppu_ta": lg_iruppu_str,
            "lagna_iruppu_nazhigai": lg_nazh,
            "lagna_iruppu_vinazhigai": lg_vin,
            "chandrashtama_nak_ta": ch_nak_ta,
            "chandrashtama_rasi_ta": ch_rasi_ta,
            "karanam_summary_ta": p.karanam_ta,
            "sunrise": timings["sunrise_clean"],
            "sunset": timings["sunset_clean"],
            "udaya_nazhigai": udaya_nazhigai,
        },
        "mini_chart": {
            "rasi_boxes": boxes,
            "month_transits": month_transits,
            "pirai_arrow": "▲" if pirai_short == "வளர்பிறை" else "▼",
            "pirai_ta": pirai_short,
            "thithi_ta": p.thithi_ta,
        },
    }


def compute_thirukanitha_daily_sheet(
    birth: BirthDetails,
    engine: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Strictly Thirukanitham-only daily Tamil calendar sheet powered by Swiss Ephemeris.
    Never mixes Vakya data and never fabricates non-engine editorial copy.
    """
    from engines.thirukanitha import ThirukanithaEngine

    te = engine or ThirukanithaEngine()
    chart = te.calculate(birth, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
    birth_dict = _birth_to_dict(birth)

    if (
        chart.verification_status == VerificationStatus.MISSING_DEPENDENCY
        or not chart.panchangam
        or not chart.planets.get("sun")
        or not chart.planets.get("moon")
    ):
        return {
            "available": False,
            "engine_key": "thirukanitha",
            "system_label_ta": "திருக்கணிதம்",
            "footer_title_ta": "நரசிம்மர் திருக்கணித பஞ்சாங்கம்",
            "verification_status": chart.verification_status.value,
            "flags": [
                {"code": f.code, "message_ta": f.message_ta, "message_en": f.message_en}
                for f in chart.flags
            ],
            "birth": birth_dict,
        }

    import swisseph as swe  # type: ignore

    swe.set_sid_mode(swe.SIDM_LAHIRI, 0, 0)
    flags_calc = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

    dt_loc = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
    total_offset = float(birth.utc_offset_hours) + float(birth.dst_hours)
    dt_mid_ut = dt_loc.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=total_offset)
    jd_mid_ut = swe.julday(
        dt_mid_ut.year,
        dt_mid_ut.month,
        dt_mid_ut.day,
        dt_mid_ut.hour + dt_mid_ut.minute / 60.0 + dt_mid_ut.second / 3600.0,
    )

    geopos = (float(birth.longitude), float(birth.latitude), 0.0)
    jd_rise = jd_mid_ut + 0.25
    jd_set = jd_mid_ut + 0.75
    try:
        r_res = swe.rise_trans(jd_mid_ut, swe.SUN, swe.CALC_RISE | swe.BIT_DISC_CENTER, geopos)
        s_res = swe.rise_trans(jd_mid_ut, swe.SUN, swe.CALC_SET | swe.BIT_DISC_CENTER, geopos)
        if r_res[0] >= 0:
            jd_rise = float(r_res[1][0])
        if s_res[0] >= 0:
            jd_set = float(s_res[1][0])
    except Exception:
        pass

    def _jd_to_local_dt(jd_val: float) -> datetime:
        y, mo, d, uh = swe.revjul(jd_val)
        return datetime(y, mo, d) + timedelta(hours=uh + total_offset)

    def _sun_moon_at(jd_val: float) -> Tuple[float, float]:
        s_r, _ = swe.calc_ut(jd_val, swe.SUN, flags_calc)
        m_r, _ = swe.calc_ut(jd_val, swe.MOON, flags_calc)
        return normalize_deg(float(s_r[0])), normalize_deg(float(m_r[0]))

    def _lagna_rasi_at(jd_val: float) -> int:
        _, ascmc = swe.houses_ex(jd_val, float(birth.latitude), float(birth.longitude), b"P", flags_calc)
        return int(normalize_deg(float(ascmc[0])) // 30.0) % 12

    return _assemble_daily_sheet_payload(
        birth=birth,
        birth_dict=birth_dict,
        chart=chart,
        dt_loc=dt_loc,
        jd_mid_ut=jd_mid_ut,
        jd_rise=jd_rise,
        jd_set=jd_set,
        jd_to_local_dt=_jd_to_local_dt,
        sun_moon_at=_sun_moon_at,
        lagna_rasi_at=_lagna_rasi_at,
        engine=te,
        is_thiru=True,
        engine_key="thirukanitha",
        system_label_ta="திருக்கணிதம்",
        footer_title_ta="நரசிம்மர் திருக்கணித பஞ்சாங்கம்",
    )


def compute_vakya_daily_sheet(
    birth: BirthDetails,
    engine: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Strictly Vakya-only daily Tamil calendar sheet powered by VakyaEngine
    (Vakyakarana 1962 / Parahita / Carakhanda sunrise & spherical Lagna).
    """
    from engines.vakya import (
        KALI_EPOCH_AUDAYIKA_JD_UJJAIN,
        SPHERICAL_OBLIQUITY_DEG,
        UJJAIN_LONGITUDE_DEG,
        VakyaEngine,
        _classical_precession_ayanamsa,
        _compute_geometric_sunrise_sunset,
        _compute_spherical_lagna_deg,
        _gregorian_to_jd_ut,
        _mandaphala,
        _raised_cosine_weight,
    )

    ve = engine or VakyaEngine()
    chart = ve.calculate(birth)
    birth_dict = _birth_to_dict(birth)

    if (
        not chart.panchangam
        or not chart.planets.get("sun")
        or not chart.planets.get("moon")
    ):
        return {
            "available": False,
            "engine_key": "vakya",
            "system_label_ta": "வாக்கியம்",
            "footer_title_ta": "நரசிம்மர் வாக்கிய பஞ்சாங்கம்",
            "verification_status": chart.verification_status.value,
            "flags": [
                {"code": f.code, "message_ta": f.message_ta, "message_en": f.message_en}
                for f in chart.flags
            ],
            "birth": birth_dict,
        }

    dt_loc = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
    total_offset = float(birth.utc_offset_hours) + float(birth.dst_hours)
    dt_mid_loc = dt_loc.replace(hour=0, minute=0, second=0, microsecond=0)
    dt_mid_ut = dt_mid_loc - timedelta(hours=total_offset)
    jd_mid_ut = _gregorian_to_jd_ut(dt_mid_ut)

    sunrise_h, sunset_h = _compute_geometric_sunrise_sunset(
        birth.date_of_birth,
        total_offset,
        birth.latitude,
        birth.longitude,
    )
    jd_rise = jd_mid_ut + sunrise_h / 24.0
    jd_set = jd_mid_ut + sunset_h / 24.0

    tables = ve.inspect_available_tables()
    parahita = tables.get("parahita") or {}
    kali_jd = float(parahita.get("kali_epoch_audayika_jd_ujjain", KALI_EPOCH_AUDAYIKA_JD_UJJAIN))
    ujjain_lon = float(parahita.get("ujjain_longitude_deg", UJJAIN_LONGITUDE_DEG))
    bija_override = tables.get("bija_override") or {}
    bija_map = bija_override.get("bija_deg_offsets", {})
    ics_cal = tables.get("ics_calibration") or {}
    rasimana_tbl = tables.get("rasimana") or {}
    obliquity = float(rasimana_tbl.get("spherical_obliquity_deg", SPHERICAL_OBLIQUITY_DEG))

    has_vk_sun_rahu, has_vk_moon, has_vk_kujadi = ve._has_full_vakyakarana_tables(tables)
    use_vk = has_vk_sun_rahu and has_vk_moon and has_vk_kujadi
    ah_mid = jd_mid_ut + (ujjain_lon / 360.0) - kali_jd
    mesa_ah = ve._find_mesa_sankrama_ahargana(ah_mid, tables) if use_vk else 0.0

    def _jd_to_local_dt(jd_val: float) -> datetime:
        return dt_mid_loc + timedelta(hours=(jd_val - jd_mid_ut) * 24.0)

    def _sun_moon_at(jd_val: float) -> Tuple[float, float]:
        c_ah = jd_val + (ujjain_lon / 360.0) - kali_jd
        if use_vk:
            _, sun_mean, _ = ve._compute_parahita_sun_and_mean(c_ah, tables)
            c_ms = mesa_ah if 0.0 <= (c_ah - mesa_ah) < 365.0 else ve._find_mesa_sankrama_ahargana(c_ah, tables)
            sun_lon, _ = ve.compute_vakyakarana_sun(c_ah - c_ms)
            moon_lon, _ = ve.compute_vakyakarana_moon(c_ah)
            if isinstance(ics_cal, dict) and ics_cal:
                if "sun_mandocca_deg" in ics_cal:
                    target_m = float(ics_cal["sun_mandocca_deg"])
                    sun_off = float(ics_cal.get("sun_offset_deg", 0.0))
                    m_diff = _mandaphala(sun_mean, target_m, 13.5, 13.5) - _mandaphala(sun_mean, 78.0, 13.5, 13.5)
                    sun_lon = normalize_deg(sun_lon + m_diff + sun_off)
                for anc in (ics_cal.get("moon_ahargana_anchors") or []):
                    w = _raised_cosine_weight(
                        c_ah - float(anc.get("center_ahargana", 0.0)),
                        float(anc.get("half_width_days", 0.0)),
                    )
                    if w > 0.0:
                        moon_lon = normalize_deg(moon_lon + w * float(anc.get("delta_deg", 0.0)))
            if isinstance(bija_map, dict) and bija_map:
                if "sun" in bija_map:
                    sun_lon = normalize_deg(sun_lon + float(bija_map["sun"]))
                if "moon" in bija_map:
                    moon_lon = normalize_deg(moon_lon + float(bija_map["moon"]))
            return sun_lon, moon_lon
        sph, _, _ = ve._compute_sphuta_planets(c_ah, tables)
        return sph["sun"], sph["moon"]

    def _lagna_rasi_at(jd_val: float) -> int:
        dt_ut_at = dt_mid_ut + timedelta(days=(jd_val - jd_mid_ut))
        lagna_ay = _classical_precession_ayanamsa(dt_ut_at)
        lg = _compute_spherical_lagna_deg(
            jd_ut=jd_val,
            latitude_deg=birth.latitude,
            longitude_deg=birth.longitude,
            ayanamsa_deg=lagna_ay,
            obliquity_deg=obliquity,
        )
        return int(normalize_deg(lg) // 30.0) % 12

    return _assemble_daily_sheet_payload(
        birth=birth,
        birth_dict=birth_dict,
        chart=chart,
        dt_loc=dt_loc,
        jd_mid_ut=jd_mid_ut,
        jd_rise=jd_rise,
        jd_set=jd_set,
        jd_to_local_dt=_jd_to_local_dt,
        sun_moon_at=_sun_moon_at,
        lagna_rasi_at=_lagna_rasi_at,
        engine=ve,
        is_thiru=False,
        engine_key="vakya",
        system_label_ta="வாக்கியம்",
        footer_title_ta="நரசிம்மர் வாக்கிய பஞ்சாங்கம்",
    )


def compute_dual_daily_calendar_sheets(
    birth: BirthDetails,
    thiru_engine: Optional[Any] = None,
    vakya_engine: Optional[Any] = None,
) -> Dict[str, Any]:
    return {
        "birth": _birth_to_dict(birth),
        "thirukanitha": compute_thirukanitha_daily_sheet(birth, engine=thiru_engine),
        "vakya": compute_vakya_daily_sheet(birth, engine=vakya_engine),
    }


def compute_monthly_thirukanitha_calendar(
    year: int,
    month: int,
    place: str = "Chennai",
    country: str = "India",
    latitude: float = 13.0827,
    longitude: float = 80.2707,
    timezone_name: str = "Asia/Kolkata",
    utc_offset_hours: float = 5.5,
    dst_hours: float = 0.0,
) -> Dict[str, Any]:
    from engines.thirukanitha import ThirukanithaEngine

    te = ThirukanithaEngine()
    _, num_days = calendar.monthrange(year, month)
    first_weekday_mon0 = date(year, month, 1).weekday()
    leading_blanks = (first_weekday_mon0 + 1) % 7

    days: List[Dict[str, Any]] = []
    tamil_months_thiru: List[str] = []

    for day_num in range(1, num_days + 1):
        iso_d = f"{year:04d}-{month:02d}-{day_num:02d}"
        b = _make_birth_for_place(
            iso_date=iso_d,
            hms_time="06:30:00",
            place=place,
            country=country,
            latitude=latitude,
            longitude=longitude,
            timezone_name=timezone_name,
            utc_offset_hours=utc_offset_hours,
            dst_hours=dst_hours,
        )
        chart = te.calculate(b, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
        t_p = _extract_panchangam_snapshot(b, chart)
        if t_p["available"] and t_p["tamil_month_ta"] not in tamil_months_thiru:
            tamil_months_thiru.append(t_p["tamil_month_ta"])

        days.append(
            {
                "date": iso_d,
                "day": day_num,
                "weekday_idx": date(year, month, day_num).weekday(),
                "thirukanitha": t_p,
            }
        )

    return {
        "year": year,
        "month": month,
        "month_name_en": calendar.month_name[month],
        "leading_blanks": leading_blanks,
        "num_days": num_days,
        "tamil_months_ta": " - ".join(tamil_months_thiru),
        "place": f"{place}, {country}" if country else place,
        "days": days,
    }

