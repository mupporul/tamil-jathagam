"""
Dual-engine Panchangam, Today's Gocharam (Transit), and Monthly Tamil Calendar builder.
Computes Thirukanitha and Vakya strictly independently without mixing engines.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from charts.patrika_view import ICS_ABBR_TA, _format_ics_deg
from engines.constants import PLANET_META, RASIS, normalize_deg
from models.types import BirthDetails, ChartResult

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
