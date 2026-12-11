from __future__ import annotations

import html
import json
import math
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from engines.constants import NAKSHATRAS, PLANET_META_MAP, RASIS, format_dms, normalize_deg
from geo.places import format_ics_coord
from models.types import BirthDetails, ChartResult, PlanetPosition, VerificationStatus

# ICS-style 2-3 letter Tamil planet labels for grid & table presentation
ICS_ABBR_TA: Dict[str, str] = {
    "lagna": "லக்",
    "sun": "சூரி",
    "moon": "சந்",
    "mars": "செவ்",
    "mercury": "புத",
    "jupiter": "குரு",
    "venus": "சுக்",
    "saturn": "சனி",
    "rahu": "ராகு",
    "ketu": "கேது",
    "mandi": "மாந்",
}

# Traditional 27-Nakshatra Tamil naming syllables (Avakahada Chakra)
NAKSHATRA_SYLLABLES_TA: List[str] = [
    "சு, சே, சோ, ல",          # 0 Ashwini
    "லி, லு, லே, லோ",        # 1 Bharani
    "அ, இ, உ, ஏ",            # 2 Krittika
    "ஓ, வ, வி, வு, வா, வீ",   # 3 Rohini
    "வே, வோ, க, கி",         # 4 Mrigashirsha
    "கு, க, ங, ச",           # 5 Thiruvathirai
    "கே, கோ, ஹ, ஹி",         # 6 Punarvasu
    "ஹு, ஹே, ஹோ, ட",        # 7 Pushya
    "டி, டு, டே, டோ",        # 8 Ashlesha
    "ம, மி, மு, மே",         # 9 Magha
    "மோ, ட, டி, டு",         # 10 Purva Phalguni
    "டே, டோ, ப, பி",         # 11 Uttara Phalguni
    "பு, ஷ, ண, ட",           # 12 Hasta
    "பே, போ, ர, ரி",         # 13 Chitra
    "ரு, ரே, ரோ, த",         # 14 Swati
    "தி, து, தே, தோ",        # 15 Vishakha
    "ந, நி, நு, நே",         # 16 Anuradha
    "நோ, ய, யி, யு",         # 17 Jyeshtha
    "யே, யோ, ப, பி",         # 18 Mula
    "பு, த, ப, ட",           # 19 Purva Ashadha
    "பே, போ, ஜ, ஜி",         # 20 Uttara Ashadha
    "ஜு, ஜே, ஜோ, க",        # 21 Shravana
    "க, கி, கு, கே",         # 22 Dhanishta
    "கோ, ச, சி, சு",         # 23 Shatabhisha
    "சே, சோ, த, தி",         # 24 Purva Bhadrapada
    "து, ச, ஞ, த",           # 25 Uttara Bhadrapada
    "தே, தோ, ச, சி",         # 26 Revati
]

SOUTH_INDIAN_CELLS = [
    (0, 0, 11),  # Meenam
    (0, 1, 0),   # Mesham
    (0, 2, 1),   # Rishabam
    (0, 3, 2),   # Mithunam
    (1, 0, 10),  # Kumbam
    (1, 3, 3),   # Kadagam
    (2, 0, 9),   # Makaram
    (2, 3, 4),   # Simmam
    (3, 0, 8),   # Dhanusu
    (3, 1, 7),   # Viruchigam
    (3, 2, 6),   # Thulam
    (3, 3, 5),   # Kanni
]


def _esc(val: object) -> str:
    return html.escape(str(val or "—"))


def _format_ics_deg(deg_val: Optional[float]) -> str:
    if deg_val is None:
        return "—"
    d = int(deg_val)
    rem_min = (deg_val - d) * 60.0
    m = int(rem_min)
    s = int(round((rem_min - m) * 60.0))
    if s == 60:
        s = 0
        m += 1
    if m == 60:
        m = 0
        d += 1
    return f"{d}:{m:02d}:{s:02d}"


def _clean_clock_str(raw: str) -> str:
    if not raw:
        return "—"
    cleaned = re.sub(r"\s*\([^)]*\)", "", raw).strip()
    # Strip leading zero from hour like 06:14:25 AM -> 6:14:25 AM to match ICS style
    return re.sub(r"^0(\d):", r"\1:", cleaned)


def _format_birth_date(dob_iso: str, weekday_ta: str) -> str:
    try:
        dt = datetime.fromisoformat(f"{dob_iso}T00:00:00")
        return f"{dt.day}/{dt.month}/{dt.year} {weekday_ta}".strip()
    except ValueError:
        return f"{dob_iso} {weekday_ta}".strip()


def _format_birth_time_12h(tob_str: str) -> str:
    try:
        parts = [int(p) for p in tob_str.split(":")]
        h, m = parts[0], parts[1]
        s = parts[2] if len(parts) > 2 else 0
        ampm = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d}:{s:02d} {ampm}" if s else f"{h12}:{m:02d} {ampm}"
    except Exception:
        return tob_str


def _format_offset_ew(hours_val: float) -> str:
    hemi = "E" if hours_val >= 0 else "W"
    abs_h = abs(hours_val)
    hh = int(abs_h)
    mm = int(round((abs_h - hh) * 60.0))
    if mm == 60:
        hh += 1
        mm = 0
    return f"{hh}.{mm:02d}.{hemi}" if mm else f"{hh}.0.{hemi}"


def _compute_udaya_nazhigai(tob_str: str, sunrise_str: str) -> str:
    """Compute Nazhigai:Vinazhigai:Vighati elapsed from engine sunrise to birth time."""
    try:
        t_parts = [int(p) for p in tob_str.split(":")]
        birth_sec = t_parts[0] * 3600 + t_parts[1] * 60 + (t_parts[2] if len(t_parts) > 2 else 0)

        m = re.search(r"(\d{1,2}):(\d{2}):(\d{2})\s*(AM|PM)", sunrise_str, flags=re.IGNORECASE)
        if not m:
            return "—"
        sh, sm, ss, ap = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4).upper()
        if ap == "PM" and sh != 12:
            sh += 12
        elif ap == "AM" and sh == 12:
            sh = 0
        sr_sec = sh * 3600 + sm * 60 + ss

        elapsed_sec = (birth_sec - sr_sec) % 86400
        # 24 hours (86400 s) = 60 Nazhigai -> 1 Nazhigai = 1440 s; 1 Vinazhigai = 24 s; 1 Vighati = 0.4 s
        total_units = int(round(elapsed_sec * 2.5))  # units of 0.4s (Vighati = 1/3600th of a Nazhigai)
        nazhigai = (total_units // 3600) % 60
        rem = total_units % 3600
        vinazhigai = rem // 60
        vighati = rem % 60
        return f"{nazhigai:02d}:{vinazhigai:02d}:{vighati:02d}"
    except Exception:
        return "—"


def _regiomontanus_bhava_sandhis(
    jd_ut: float,
    latitude_deg: float,
    longitude_deg: float,
    ayanamsa_deg: float,
    obliquity_deg: float = 24.0,
) -> Dict[int, float]:
    """Compute sidereal Regiomontanus Bhava Arambha (starting Sandhi) longitudes for houses 1..12."""
    t_cent = (jd_ut - 2451545.0) / 36525.0
    gmst = (
        280.46061837
        + 360.98564736629 * (jd_ut - 2451545.0)
        + 0.000387933 * t_cent * t_cent
        - (t_cent ** 3) / 38710000.0
    ) % 360.0
    ramc = (gmst + longitude_deg) % 360.0
    eps = math.radians(obliquity_deg)
    phi = math.radians(max(-65.0, min(65.0, latitude_deg)))
    r_mc = math.radians(ramc)
    north_vec = (-math.sin(phi) * math.cos(r_mc), -math.sin(phi) * math.sin(r_mc), math.cos(phi))

    def _reg_pt(h_deg: float) -> float:
        a = math.radians(ramc + h_deg)
        q_vec = (math.cos(a), math.sin(a), 0.0)
        nx = north_vec[1] * q_vec[2] - north_vec[2] * q_vec[1]
        ny = north_vec[2] * q_vec[0] - north_vec[0] * q_vec[2]
        nz = north_vec[0] * q_vec[1] - north_vec[1] * q_vec[0]
        lam1 = math.degrees(math.atan2(-nx, ny * math.cos(eps) + nz * math.sin(eps))) % 360.0
        r1 = math.radians(lam1)
        v1 = (math.cos(r1), math.sin(r1) * math.cos(eps), math.sin(r1) * math.sin(eps))
        lam = lam1 if (v1[0] * q_vec[0] + v1[1] * q_vec[1] + v1[2] * q_vec[2]) > 0.0 else (lam1 + 180.0) % 360.0
        return normalize_deg(lam - ayanamsa_deg)

    house_h_starts = {1: 75.0, 2: 105.0, 3: 135.0, 4: 165.0, 5: 195.0, 6: 225.0, 7: 255.0, 8: 285.0, 9: 315.0, 10: 345.0, 11: 15.0, 12: 45.0}
    return {h: _reg_pt(hd) for h, hd in house_h_starts.items()}


def _compute_bhava_shifts(chart: ChartResult, birth: Optional[BirthDetails] = None) -> str:
    """
    Identify planets whose Bhava Chalit house differs from whole-sign Rasi house.
    Uses classical Regiomontanus spherical Bhava Sandhis (obliquity 24.0 deg) for Vakya,
    Placidus Bhava Sandhis when available for Thirukanitha, and Equal (+/-15 deg) fallback.
    """
    lagna = chart.planets.get("lagna")
    if not lagna or lagna.longitude_deg is None or lagna.rasi_index is None:
        return "இல்லை"

    sandhis: Optional[Dict[int, float]] = None
    if chart.system.value == "thirukanitha" and len(chart.bhavas) == 12:
        cusps = {b.bhava_num: b.cusp_deg for b in chart.bhavas}
        if all(h in cusps for h in range(1, 13)):
            sandhis = {}
            for h in range(1, 13):
                prev_h = 12 if h == 1 else h - 1
                span = (cusps[h] - cusps[prev_h]) % 360.0
                sandhis[h] = normalize_deg(cusps[prev_h] + 0.5 * span)
    elif birth is not None and chart.julian_day_ut is not None and chart.ayanamsa_deg is not None:
        sandhis = _regiomontanus_bhava_sandhis(
            chart.julian_day_ut,
            birth.latitude,
            birth.longitude,
            chart.ayanamsa_deg,
            obliquity_deg=24.2,
        )

    bhava1_start = normalize_deg(lagna.longitude_deg - 15.0)
    shifts: List[str] = []
    for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos or pos.longitude_deg is None or pos.rasi_index is None:
            continue
        whole_house = ((pos.rasi_index - lagna.rasi_index) % 12) + 1
        if sandhis is not None:
            bhava_house = whole_house
            for h in range(1, 13):
                nh = 1 if h == 12 else h + 1
                if ((pos.longitude_deg - sandhis[h]) % 360.0) < ((sandhis[nh] - sandhis[h]) % 360.0):
                    bhava_house = h
                    break
        else:
            bhava_house = int(normalize_deg(pos.longitude_deg - bhava1_start) // 30.0) + 1
        if bhava_house != whole_house:
            shifts.append(f"{pos.name_ta}-{bhava_house}")
    return ", ".join(shifts) if shifts else "இல்லை"


def _format_dmy_date(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(f"{iso_str}T00:00:00")
        return f"{dt.day}/{dt.month}/{dt.year}"
    except ValueError:
        return iso_str


def _render_ics_grid_html(
    chart: ChartResult,
    navamsa: bool,
    center_label: str,
    compact: bool = True,
) -> str:
    boxes: Dict[int, List[str]] = {i: [] for i in range(12)}
    for key in ("lagna", "sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos:
            continue
        r_idx = pos.navamsa_rasi_index if navamsa else pos.rasi_index
        if r_idx is None:
            continue
        abbr = ICS_ABBR_TA.get(key, pos.abbr_ta)
        if pos.retrograde and key not in ("rahu", "ketu", "lagna"):
            abbr = f"{abbr}(வ)"
        boxes[r_idx].append(abbr)

    cell_map = {(r, c): r_idx for r, c, r_idx in SOUTH_INDIAN_CELLS}
    min_h = "48px" if compact else "72px"
    font_sz = "11px" if compact else "13px"
    center_sz = "13px" if compact else "16px"

    cells_html: List[str] = []
    for r in range(4):
        for c in range(4):
            if r in (1, 2) and c in (1, 2):
                if r == 1 and c == 1:
                    cells_html.append(
                        f'<div style="grid-column:2 / span 2; grid-row:2 / span 2;'
                        f'background:#ffffff; border:1px solid #b89c14;'
                        f'display:flex; align-items:center; justify-content:center;'
                        f'font-weight:700; font-size:{center_sz}; color:#0b3d91;'
                        f'font-family:\'Noto Sans Tamil\',\'Latha\',sans-serif;">'
                        f'{_esc(center_label)}</div>'
                    )
                continue

            r_idx = cell_map[(r, c)]
            items = boxes[r_idx]
            content = " ".join(_esc(x) for x in items) if items else ""
            # Classic ICS yellow outer rim + white center cell feel
            cells_html.append(
                f'<div style="grid-column:{c + 1}; grid-row:{r + 1};'
                f'background:linear-gradient(180deg,#fffef2 0%,#fff9c4 100%);'
                f'border:1px solid #b89c14; min-height:{min_h}; padding:4px;'
                f'display:flex; align-items:flex-start; justify-content:flex-start;'
                f'box-shadow:inset 0 0 0 2px #fffde7;">'
                f'<div style="font-size:{font_sz}; font-weight:600; color:#0b3d91; line-height:1.35;'
                f'word-spacing:4px; font-family:\'Noto Sans Tamil\',\'Latha\',sans-serif;">'
                f'{content}</div></div>'
            )

    return (
        f'<div style="border:1.5px solid #8a7300; background:#b89c14; padding:2px;">'
        f'<div style="display:grid; grid-template-columns:repeat(4,1fr); grid-template-rows:repeat(4,1fr);'
        f'gap:1px; background:#b89c14;">'
        f'{"".join(cells_html)}'
        f'</div></div>'
    )


def build_patrika_data(birth: BirthDetails, chart: ChartResult) -> Dict[str, object]:
    """Build structured Janma Patrika data shared between HTML and PDF renderers."""
    is_thiru = chart.system.value == "thirukanitha"
    sys_title = (
        "நரசிம்மர் திருக்கணித பஞ்சாங்கம் - ஜன்ம பத்ரிகா"
        if is_thiru
        else "நரசிம்மர் வாக்கிய பஞ்சாங்கம் - ஜன்ம பத்ரிகா"
    )
    sys_sub = (
        f"Swiss Ephemeris · {chart.ayanamsa_name}"
        if is_thiru
        else "ஆரியபட்டீயம் (உதயாதி) + பரஹித சகாப்தம் 444 பீஜ கணிப்பு"
    )
    status_pill = (
        "✅ Verified"
        if chart.verification_status.value == "VERIFIED"
        else ("⚠️ Missing SwissEph" if chart.verification_status.value == "MISSING_DEPENDENCY" else "ℹ️ 248 வாக்கிய அட்டவணை நிலுவையில்")
    )

    p = chart.panchangam
    lagna = chart.planets.get("lagna")
    moon = chart.planets.get("moon")
    d = chart.dasa

    aya_disp = (
        f"{chart.ayanamsa_name.split('/')[0].strip()} ({format_dms(chart.ayanamsa_deg)})"
        if is_thiru and chart.ayanamsa_deg is not None
        else ("வாக்கியம்" if not is_thiru else "—")
    )
    sunrise_clean = _clean_clock_str(p.sunrise) if p else "—"
    sunset_clean = _clean_clock_str(p.sunset) if p else "—"
    if p:
        short_pak = "வளர்பிறை" if "வளர்பிறை" in p.paksham_ta else ("தேய்பிறை" if "தேய்பிறை" in p.paksham_ta else p.paksham_ta)
        paksha_thithi = f"{short_pak}/{p.thithi_ta}"
    else:
        paksha_thithi = "—"
    nak_pada = f"{moon.nakshatra_ta} {moon.pada}" if moon and moon.pada else (moon.nakshatra_ta if moon else "—")

    left_pairs: List[Tuple[str, str]] = [
        ("லக்னம்", lagna.rasi_ta if lagna else "—"),
        ("ராசி", moon.rasi_ta if moon else "—"),
        ("நட்சத்திரம்", nak_pada),
        ("பட்சம் & திதி", paksha_thithi),
        ("யோகம்", p.yogam_ta if p else "—"),
        ("கரணம்", p.karanam_ta if p else "—"),
        ("சூரிய உதயம்", sunrise_clean),
        ("சூரிய அஸ்தமனம்", sunset_clean),
        ("அயனாம்சம்", aya_disp),
    ]

    tamil_date_str = (
        f"{p.tamil_year_ta}, {p.tamil_month_ta}-{p.tamil_day_approx}"
        if p and p.tamil_day_approx is not None
        else (f"{p.tamil_year_ta}, {p.tamil_month_ta}" if p else "—")
    )
    udaya_nazhigai = _compute_udaya_nazhigai(birth.time_of_birth, sunrise_clean)
    coords_str = f"{format_ics_coord(birth.latitude, True)}/{format_ics_coord(birth.longitude, False)}"
    nak_syllables = (
        NAKSHATRA_SYLLABLES_TA[moon.nakshatra_index]
        if moon and moon.nakshatra_index is not None and 0 <= moon.nakshatra_index < 27
        else "—"
    )
    city_label = f"{birth.birthplace} , {birth.country}" if birth.country else birth.birthplace

    right_pairs: List[Tuple[str, str]] = [
        ("பிறந்த தேதி", _format_birth_date(birth.date_of_birth, p.weekday_ta if p else "")),
        ("பிறந்த நேரம்", _format_birth_time_12h(birth.time_of_birth)),
        ("தமிழ் தேதி", tamil_date_str),
        ("உதய நாழிகை", udaya_nazhigai),
        ("பிறந்த நகரம்", city_label),
        ("அட்ச தீர்க்கம்", coords_str),
        ("பொது நேரம்", _format_offset_ew(birth.utc_offset_hours)),
        ("நேரத்திருத்தம்", _format_offset_ew(birth.dst_hours)),
        ("நட்சத்திர எழுத்து", nak_syllables),
    ]

    planet_rows: List[Dict[str, str]] = []
    for key in ("lagna", "sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu", "mandi"):
        pos: Optional[PlanetPosition] = chart.planets.get(key)
        if not pos:
            continue
        abbr = ICS_ABBR_TA.get(key, pos.abbr_ta)
        if pos.retrograde and key not in ("rahu", "ketu", "lagna"):
            abbr = f"{abbr}(வ)"
        nak_lord_ta = "—"
        if pos.nakshatra_index is not None and 0 <= pos.nakshatra_index < 27:
            lord_key = NAKSHATRAS[pos.nakshatra_index][2]
            nak_lord_ta = PLANET_META_MAP[lord_key][0]
        planet_rows.append(
            {
                "abbr": abbr,
                "deg_360": _format_ics_deg(pos.longitude_deg),
                "nakshatra_ta": pos.nakshatra_ta,
                "pada": str(pos.pada if pos.pada else "—"),
                "nak_lord_ta": nak_lord_ta,
                "rasi_ta": pos.rasi_ta,
                "deg_30": _format_ics_deg(pos.deg_in_rasi),
            }
        )

    retro_list = [
        chart.planets[k].name_ta
        for k in ("mars", "mercury", "jupiter", "venus", "saturn")
        if k in chart.planets and chart.planets[k].retrograde
    ]
    retro_text = ", ".join(retro_list) if retro_list else "இல்லை"
    bhava_text = _compute_bhava_shifts(chart, birth)

    if d:
        dasa_bal_text = f"{d.dasa_lord_ta} திசை {d.balance_years} வருடம் {d.balance_months} மாதம் {d.balance_days} நாள்"
        cur_maha_line = "—"
        today_iso = datetime.now().strftime("%Y-%m-%d")
        for m_per in d.mahadasas:
            if m_per.start_date <= today_iso <= m_per.end_date:
                cur_b_str = ""
                for b_per in m_per.bhuktis:
                    if b_per.start_date <= today_iso <= b_per.end_date:
                        cur_b_str = f" , {b_per.lord_ta} புத்தி {_format_dmy_date(b_per.end_date)} வரை"
                        break
                cur_maha_line = f"{m_per.lord_ta} திசை {_format_dmy_date(m_per.end_date)} வரை{cur_b_str}"
                break
    else:
        dasa_bal_text = "—"
        cur_maha_line = "—"

    rasi_boxes: Dict[int, List[str]] = {i: [] for i in range(12)}
    navamsa_boxes: Dict[int, List[str]] = {i: [] for i in range(12)}
    for key in ("lagna", "sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos:
            continue
        abbr = ICS_ABBR_TA.get(key, pos.abbr_ta)
        if pos.retrograde and key not in ("rahu", "ketu", "lagna"):
            abbr = f"{abbr}(வ)"
        if pos.rasi_index is not None:
            rasi_boxes[pos.rasi_index].append(abbr)
        if pos.navamsa_rasi_index is not None:
            navamsa_boxes[pos.navamsa_rasi_index].append(abbr)

    return {
        "is_thiru": is_thiru,
        "display_name": (birth.name or "").strip(),
        "sys_title": sys_title,
        "sys_sub": sys_sub,
        "status_pill": status_pill,
        "left_pairs": left_pairs,
        "right_pairs": right_pairs,
        "planet_rows": planet_rows,
        "retro_text": retro_text,
        "bhava_text": bhava_text,
        "dasa_bal_text": dasa_bal_text,
        "cur_maha_line": cur_maha_line,
        "rasi_boxes": rasi_boxes,
        "navamsa_boxes": navamsa_boxes,
    }


def render_ics_patrika_html(
    birth: BirthDetails,
    chart: ChartResult,
    compact: bool = True,
) -> str:
    """
    Render an authentic ICS-style Tamil Janma Patrika HTML card for a single chart
    (Thirukanitha OR Vakya) using only that chart's own independent data.
    """
    pdata = build_patrika_data(birth, chart)
    is_thiru = bool(pdata["is_thiru"])
    sys_title = str(pdata["sys_title"])
    sys_sub = str(pdata["sys_sub"])
    status_pill = str(pdata["status_pill"])
    left_pairs: List[Tuple[str, str]] = pdata["left_pairs"]  # type: ignore[assignment]
    right_pairs: List[Tuple[str, str]] = pdata["right_pairs"]  # type: ignore[assignment]
    planet_rows: List[Dict[str, str]] = pdata["planet_rows"]  # type: ignore[assignment]
    retro_text = str(pdata["retro_text"])
    bhava_text = str(pdata["bhava_text"])
    dasa_bal_text = str(pdata["dasa_bal_text"])
    cur_maha_line = str(pdata["cur_maha_line"])

    base_font = "11px" if compact else "13px"
    tbl_font = "10.5px" if compact else "12.5px"
    pad_cell = "2px 4px" if compact else "4px 7px"

    meta_rows_html: List[str] = []
    for (lk, lv), (rk, rv) in zip(left_pairs, right_pairs):
        meta_rows_html.append(
            f'<tr>'
            f'<td style="padding:1px 3px; color:#111827; font-weight:500; white-space:nowrap;">{_esc(lk)}</td>'
            f'<td style="padding:1px 2px; color:#111827; width:8px;">:</td>'
            f'<td style="padding:1px 6px 1px 2px; color:#0b3d91; font-weight:600;">{_esc(lv)}</td>'
            f'<td style="padding:1px 3px; color:#111827; font-weight:500; white-space:nowrap;">{_esc(rk)}</td>'
            f'<td style="padding:1px 2px; color:#111827; width:8px;">:</td>'
            f'<td style="padding:1px 2px; color:#0b3d91; font-weight:600;">{_esc(rv)}</td>'
            f'</tr>'
        )

    planet_rows_html: List[str] = []
    for row in planet_rows:
        planet_rows_html.append(
            f'<tr style="border-bottom:1px solid #e5efe5;">'
            f'<td style="padding:{pad_cell}; color:#0b3d91; font-weight:700; border-right:1px solid #c8decb;">{_esc(row["abbr"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; font-variant-numeric:tabular-nums; border-right:1px solid #c8decb;">{_esc(row["deg_360"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; border-right:1px solid #c8decb;">{_esc(row["nakshatra_ta"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; text-align:center; border-right:1px solid #c8decb;">{_esc(row["pada"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; border-right:1px solid #c8decb;">{_esc(row["nak_lord_ta"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; border-right:1px solid #c8decb;">{_esc(row["rasi_ta"])}</td>'
            f'<td style="padding:{pad_cell}; color:#0b3d91; font-variant-numeric:tabular-nums;">{_esc(row["deg_30"])}</td>'
            f'</tr>'
        )

    rasi_grid = _render_ics_grid_html(chart, navamsa=False, center_label="ராசி", compact=compact)
    navamsa_grid = _render_ics_grid_html(chart, navamsa=True, center_label="நவாம்சம்", compact=compact)

    display_name = str(pdata.get("display_name") or "")
    name_block_html = (
        f'<div style="font-size:13px; font-weight:700; color:#0b7a2a; margin-top:4px;">{_esc(display_name)}</div>'
        if display_name
        else ""
    )
    raw_html = f"""
    <div style="border:2px solid #1b365d; padding:3px; background:#ffffff; margin-bottom:8px;
                font-family:'Noto Sans Tamil','Latha','Mukta Malar','Segoe UI',sans-serif;">
      <div style="border:1px solid #335c9c; padding:10px 12px; background:#ffffff;">
        <div style="text-align:center; border-bottom:1.5px solid #0d2b6b; padding-bottom:6px; margin-bottom:6px;">
          <div style="font-size:15px; font-weight:800; color:#0b7a2a;">{_esc(sys_title)}</div>
          <div style="font-size:11px; color:#0d2b6b; margin-top:2px;">{_esc(sys_sub)} · <span style="font-weight:700;">{_esc(status_pill)}</span></div>
        </div>
        <div style="margin-bottom:6px;">
          <div style="font-size:9.5px; color:#0d2b6b; text-align:center; line-height:1.35; width:100%;">
            ஜனனீ ஜன்ம ஸௌக்யானாம் வர்த்தனீ குலஸம்பதாம் | பதவீ பூர்வ புண்யானாம் லிக்யதே ஜன்ம பத்ரிகா.
          </div>
          {name_block_html}
        </div>
        <div style="overflow-x:auto; max-width:100%;">
        <table style="width:100%; border-collapse:collapse; font-size:{base_font}; margin-bottom:8px;">
          {"".join(meta_rows_html)}
        </table>
        </div>
        <div style="text-align:center; font-size:12px; font-weight:700; color:#0b3d91; margin:4px 0 4px 0;">
          துல்லியமான கிரக நிலைகள் ({'திருக்கணிதம்' if is_thiru else 'வாக்கிய பஞ்சாங்கம்'})
        </div>
        <div style="overflow-x:auto; max-width:100%; margin-bottom:10px;">
        <table style="width:100%; border-collapse:collapse; border:1.5px solid #1f7a38; font-size:{tbl_font};">
          <thead>
            <tr style="background:#f6fbf6; border-bottom:1.5px solid #1f7a38;">
              <th style="padding:{pad_cell}; color:#b22222; text-align:left; border-right:1px solid #c8decb;">கிரகம்</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:left; border-right:1px solid #c8decb;">பாகை</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:left; border-right:1px solid #c8decb;">நட்சத்திரம்</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:center; border-right:1px solid #c8decb;">பாதம்</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:left; border-right:1px solid #c8decb;">நட்-அதிபதி</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:left; border-right:1px solid #c8decb;">ராசி</th>
              <th style="padding:{pad_cell}; color:#b22222; text-align:left;">பாகை</th>
            </tr>
          </thead>
          <tbody>
            {"".join(planet_rows_html)}
          </tbody>
        </table>
        </div>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:8px;">
          <div>{rasi_grid}</div>
          <div>{navamsa_grid}</div>
        </div>
        <div style="font-size:{base_font}; line-height:1.55; border-top:1px solid #e2e8f0; padding-top:6px;">
          <div><span style="color:#111827; font-weight:600;">கிரக வக்ர நிலை :</span> <span style="color:#0b3d91; font-weight:600;">{_esc(retro_text)}</span></div>
          <div><span style="color:#111827; font-weight:600;">பாவக மாற்றம் :</span> <span style="color:#0b3d91; font-weight:600;">{_esc(bhava_text)}</span></div>
          <div><span style="color:#111827; font-weight:600;">திசை இருப்பு :</span> <span style="color:#0b3d91; font-weight:600;">{_esc(dasa_bal_text)}</span></div>
          <div><span style="color:#111827; font-weight:600;">நடப்பு திசை புத்தி :</span> <span style="color:#0b3d91; font-weight:600;">{_esc(cur_maha_line)}</span></div>
        </div>
      </div>
    </div>
    """
    return "\n".join(line.strip() for line in raw_html.splitlines() if line.strip())


def _banner_meta(chart: ChartResult, lang: str) -> Tuple[str, str, str, str]:
    if chart.verification_status == VerificationStatus.VERIFIED:
        txt = (
            f"✅ {chart.system_label_ta}: Verified astronomical computation"
            if lang == "en"
            else f"✅ {chart.system_label_ta}: சரிபார்க்கப்பட்ட கணக்கீடு"
        )
        return txt, "#ecfdf5", "#a7f3d0", "#065f46"
    if chart.verification_status == VerificationStatus.MISSING_DEPENDENCY:
        txt = (
            f"⚠️ {chart.system_label_ta}: Calculation engine dependency missing."
            if lang == "en"
            else f"⚠️ {chart.system_label_ta}: கணக்கீட்டுத் தொகுப்பு இல்லை."
        )
        return txt, "#fef2f2", "#fecaca", "#991b1b"
    txt = (
        f"ℹ️ {chart.system_label_ta}: Āryabhaṭīya + Parahita Śakābda 444 Bīja active; 1962 Vākyakaraṇa 248 Candravākya & 2,075 Kujādi tables loaded (publisher-specific modern Bīja calibration pending)"
        if lang == "en"
        else f"ℹ️ {chart.system_label_ta}: ஆரியபட்டீயம் + பரஹித சகாப்தம் 444 பீஜ கணிப்பு (வாக்கியகரணம் 1962: 248 சந்திர வாக்கியம் & 2,075 குஜாதி அட்டவணைகள் இணைக்கப்பட்டுள்ளன; நவீன பதிப்பு பீஜத் திருத்தம் நிலுவையில்)"
    )
    return txt, "#fffbeb", "#fde68a", "#92400e"


def render_patrika_screenshot_component_html(
    birth: BirthDetails,
    chart: ChartResult,
    lang: str = "ta",
    compact: bool = True,
) -> str:
    """
    Render a self-contained HTML component containing:
      1. A Screenshot (PNG) download button right above the verification banner & Patrika card
      2. The verification banner + Janma Patrika HTML card
      3. Browser-native lossless PNG capture (SVG foreignObject -> HiDPI Canvas,
         with Canvas 2D browser-shaped Tamil fallback) using zero external CDNs.
    """
    pdata = build_patrika_data(birth, chart)
    is_thiru = bool(pdata["is_thiru"])
    sys_slug = "thirukanitha" if is_thiru else "vakya"
    banner_txt, b_bg, b_border, b_fg = _banner_meta(chart, lang)
    patrika_html = render_ics_patrika_html(birth, chart, compact=compact)

    safe_slug = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in (birth.name or "").strip()).strip("_") or "jathagam"
    file_name = f"{safe_slug}_{sys_slug}_patrika.png"

    if lang == "en":
        btn_label = (
            "📸 Download Screenshot (PNG) — நரசிம்மர் திருக்கணித பஞ்சாங்கம்"
            if is_thiru
            else "📸 Download Screenshot (PNG) — நரசிம்மர் வாக்கிய பஞ்சாங்கம்"
        )
        busy_label = "⏳ Capturing screenshot..."
    else:
        btn_label = (
            "📸 நரசிம்மர் திருக்கணித பஞ்சாங்கம் - Screenshot பதிவிறக்கம் (PNG)"
            if is_thiru
            else "📸 நரசிம்மர் வாக்கிய பஞ்சாங்கம் - Screenshot பதிவிறக்கம் (PNG)"
        )
        busy_label = "⏳ Screenshot எடுக்கப்படுகிறது..."

    show_status_banner = chart.verification_status == VerificationStatus.MISSING_DEPENDENCY
    payload_json = json.dumps(
        {
            "pdata": pdata,
            "birthName": birth.name,
            "bannerText": banner_txt if show_status_banner else "",
            "bannerBg": b_bg,
            "bannerBorder": b_border,
            "bannerFg": b_fg,
            "fileName": file_name,
            "btnLabel": btn_label,
            "busyLabel": busy_label,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    status_banner_html = (
        f'<div id="statusBanner" style="background:{b_bg}; border:1px solid {b_border}; color:{b_fg}; border-radius:8px; padding:10px 12px; font-size:13px; margin-bottom:10px; line-height:1.45;">{_esc(banner_txt)}</div>'
        if show_status_banner
        else ""
    )

    return f"""<!doctype html>
<html lang="ta">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 2px;
    background: transparent;
    font-family: 'Noto Sans Tamil', 'Latha', 'Mukta Malar', 'Segoe UI', system-ui, sans-serif;
  }}
  .dl-bar {{
    margin-bottom: 8px;
  }}
  .dl-btn {{
    width: 100%;
    background: #ffffff;
    color: #7c2d12;
    border: 1.5px solid #c9b59c;
    border-radius: 7px;
    padding: 8px 12px;
    font-size: 13.5px;
    font-weight: 700;
    cursor: pointer;
    font-family: inherit;
  }}
  .dl-btn:hover:not(:disabled) {{
    background: #fdf6ea;
    border-color: #7c2d12;
  }}
  .dl-btn:disabled {{
    opacity: 0.65;
    cursor: wait;
  }}
  .capture-wrap {{
    background: #ffffff;
    padding: 4px;
    border-radius: 6px;
  }}
  @media (max-width: 520px) {{
    .dl-btn {{
      font-size: 12px;
      padding: 7px 10px;
      line-height: 1.3;
    }}
  }}
</style>
</head>
<body>
  <div class="dl-bar">
    <button id="shotBtn" type="button" class="dl-btn">{_esc(btn_label)}</button>
  </div>
  {status_banner_html}
  <div id="captureRoot" class="capture-wrap">
    {patrika_html}
  </div>
  <script>
    const PAYLOAD = {payload_json};

    function syncHeight() {{
      try {{
        if (!window.frameElement) return;
        const bar = document.querySelector(".dl-bar");
        const banner = document.getElementById("statusBanner");
        const cap = document.getElementById("captureRoot");
        const contentH = (bar ? bar.offsetHeight + 10 : 44) + (banner ? banner.offsetHeight + 12 : 0) + (cap ? cap.scrollHeight : document.body.scrollHeight);
        const rootH = Math.ceil(contentH) + 18;
        const fr = window.frameElement;
        fr.height = String(rootH);
        fr.style.height = rootH + "px";
        fr.style.minHeight = rootH + "px";
        let p = fr.parentElement;
        for (let depth = 0; p && depth < 4; depth += 1) {{
          if (p.style) {{
            p.style.height = "auto";
            p.style.maxHeight = "none";
            if (depth === 0) {{
              p.style.minHeight = rootH + "px";
            }}
          }}
          p = p.parentElement;
        }}
      }} catch (_e) {{}}
    }}

    function canvasHasVisibleInk(ctx, w, h) {{
      try {{
        const data = ctx.getImageData(0, 0, w, h).data;
        let nonWhite = 0;
        const step = Math.max(4, Math.floor((w * h) / 4500)) * 4;
        for (let i = 0; i < data.length; i += step) {{
          if (data[i] < 245 || data[i + 1] < 245 || data[i + 2] < 245) {{
            nonWhite += 1;
            if (nonWhite >= 25) return true;
          }}
        }}
        return false;
      }} catch (_e) {{
        return false;
      }}
    }}

    function trimCanvasBottomWhitespace(canvas, padBottom) {{
      try {{
        const w = canvas.width;
        const h = canvas.height;
        const ctx = canvas.getContext("2d");
        const data = ctx.getImageData(0, 0, w, h).data;
        let lastInkY = -1;
        for (let y = h - 1; y >= 0; y -= 1) {{
          const rowOff = y * w * 4;
          for (let x = 0; x < w; x += 4) {{
            const i = rowOff + x * 4;
            if (data[i] < 245 || data[i + 1] < 245 || data[i + 2] < 245) {{
              lastInkY = y;
              break;
            }}
          }}
          if (lastInkY !== -1) break;
        }}
        if (lastInkY < 40) return canvas;
        const outH = Math.min(h, lastInkY + (padBottom || 24));
        if (outH >= h - 8) return canvas;
        const out = document.createElement("canvas");
        out.width = w;
        out.height = outH;
        const octx = out.getContext("2d");
        octx.fillStyle = "#ffffff";
        octx.fillRect(0, 0, w, outH);
        octx.drawImage(canvas, 0, 0, w, outH, 0, 0, w, outH);
        return out;
      }} catch (_e) {{
        return canvas;
      }}
    }}

    async function captureDomToCanvas(el, targetWidth) {{
      if (document.fonts && document.fonts.ready) {{
        try {{ await document.fonts.ready; }} catch (_e) {{}}
      }}
      const rect = el.getBoundingClientRect();
      const w = Math.max(targetWidth || 680, Math.ceil(rect.width));
      const stage = document.createElement("div");
      stage.style.position = "fixed";
      stage.style.left = "-9999px";
      stage.style.top = "0";
      stage.style.width = w + "px";
      stage.style.pointerEvents = "none";
      stage.style.zIndex = "-1";
      const clone = el.cloneNode(true);
      clone.style.position = "static";
      clone.style.left = "0";
      clone.style.top = "0";
      clone.style.right = "auto";
      clone.style.bottom = "auto";
      clone.style.margin = "0";
      clone.style.transform = "none";
      clone.style.width = w + "px";
      clone.style.height = "auto";
      clone.style.maxHeight = "none";
      clone.style.overflow = "visible";
      clone.style.background = "#ffffff";
      clone.style.padding = "10px 10px 24px 10px";
      clone.style.boxSizing = "border-box";
      clone.style.fontFamily = "'Noto Sans Tamil','Latha','Mukta Malar','Segoe UI',system-ui,sans-serif";
      stage.appendChild(clone);
      document.body.appendChild(stage);
      let h = 640;
      let xhtml = "";
      try {{
        const cRect = clone.getBoundingClientRect();
        const measuredH = Math.max(460, Math.ceil(Math.max(clone.scrollHeight, cRect.height)));
        h = measuredH + 180;
        xhtml = new XMLSerializer().serializeToString(clone);
      }} finally {{
        stage.remove();
      }}
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '">' +
        '<foreignObject x="0" y="0" width="' + w + '" height="' + h + '"><div xmlns="http://www.w3.org/1999/xhtml">' + xhtml + '</div></foreignObject></svg>';
      const svgUrl = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
      const img = await new Promise((resolve, reject) => {{
        const im = new Image();
        im.onload = () => resolve(im);
        im.onerror = () => reject(new Error("svg_load_error"));
        im.src = svgUrl;
      }});
      if (typeof img.decode === "function") {{
        try {{ await img.decode(); }} catch (_e) {{}}
      }}
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = w * scale;
      canvas.height = h * scale;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0);
      if (!canvasHasVisibleInk(ctx, canvas.width, canvas.height)) {{
        throw new Error("blank_svg_canvas");
      }}
      return trimCanvasBottomWhitespace(canvas, 24);
    }}

    async function captureDomPng(el) {{
      const canvas = await captureDomToCanvas(el, 680);
      return await new Promise((resolve, reject) => {{
        try {{
          canvas.toBlob((blob) => {{
            if (blob && blob.size > 1500) resolve(blob);
            else reject(new Error("empty_blob"));
          }}, "image/png");
        }} catch (err) {{
          reject(err);
        }}
      }});
    }}

    function drawFallbackPngBlob() {{
      const pd = PAYLOAD.pdata;
      const w = 1120;
      const h = 1530;
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      const ff = "'Noto Sans Tamil','Latha',system-ui,sans-serif";

      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);

      const cx = 32, cy = 24, cw = w - 64, ch = h - 48;
      ctx.strokeStyle = "#1b365d";
      ctx.lineWidth = 4;
      ctx.strokeRect(cx, cy, cw, ch);
      ctx.strokeStyle = "#335c9c";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(cx + 6, cy + 6, cw - 12, ch - 12);

      ctx.textAlign = "center";
      ctx.fillStyle = "#0b7a2a";
      ctx.font = "bold 25px " + ff;
      ctx.fillText(pd.sys_title, w / 2, cy + 44);
      ctx.fillStyle = "#0d2b6b";
      ctx.font = "16px " + ff;
      ctx.fillText(pd.sys_sub + " · " + pd.status_pill, w / 2, cy + 74);
      ctx.beginPath();
      ctx.moveTo(cx + 24, cy + 92);
      ctx.lineTo(cx + cw - 24, cy + 92);
      ctx.strokeStyle = "#0d2b6b";
      ctx.lineWidth = 2;
      ctx.stroke();

      const dispName = String(pd.display_name || PAYLOAD.birthName || "").trim();
      ctx.textAlign = "center";
      ctx.fillStyle = "#0d2b6b";
      ctx.font = "13.5px " + ff;
      ctx.fillText("ஜனனீ ஜன்ம ஸௌக்யானாம் வர்த்தனீ குலஸம்பதாம் | பதவீ பூர்வ புண்யானாம் லிக்யதே ஜன்ம பத்ரிகா.", w / 2, cy + 118);
      if (dispName) {{
        ctx.textAlign = "left";
        ctx.fillStyle = "#0b7a2a";
        ctx.font = "bold 20px " + ff;
        ctx.fillText(dispName, cx + 26, cy + 146);
      }}

      ctx.textAlign = "left";
      let my = dispName ? cy + 180 : cy + 158;
      for (let i = 0; i < pd.left_pairs.length; i++) {{
        const [lk, lv] = pd.left_pairs[i];
        const [rk, rv] = pd.right_pairs[i];
        ctx.fillStyle = "#111827";
        ctx.font = "16px " + ff;
        ctx.fillText(lk, cx + 26, my);
        ctx.fillText(":", cx + 190, my);
        ctx.fillText(rk, w / 2 + 12, my);
        ctx.fillText(":", w / 2 + 178, my);
        ctx.fillStyle = "#0b3d91";
        ctx.font = "bold 16px " + ff;
        ctx.fillText(String(lv).slice(0, 26), cx + 206, my);
        ctx.fillText(String(rv).slice(0, 28), w / 2 + 194, my);
        my += 27;
      }}

      my += 14;
      ctx.textAlign = "center";
      ctx.fillStyle = "#0b3d91";
      ctx.font = "bold 19px " + ff;
      ctx.fillText("துல்லியமான கிரக நிலைகள் (" + (pd.is_thiru ? "திருக்கணிதம்" : "வாக்கிய பஞ்சாங்கம்") + ")", w / 2, my);
      my += 16;
      const tx = cx + 26, tw = cw - 52;
      const colW = [100, 128, 186, 68, 134, 152, tw - (100 + 128 + 186 + 68 + 134 + 152)];
      const headers = ["கிரகம்", "பாகை", "நட்சத்திரம்", "பாதம்", "நட்-அதிபதி", "ராசி", "பாகை"];
      const rowH = 31;
      const th = (1 + pd.planet_rows.length) * rowH;

      ctx.fillStyle = "#f6fbf6";
      ctx.fillRect(tx, my, tw, rowH);
      ctx.strokeStyle = "#1f7a38";
      ctx.lineWidth = 2.2;
      ctx.strokeRect(tx, my, tw, th);
      ctx.beginPath();
      ctx.moveTo(tx, my + rowH);
      ctx.lineTo(tx + tw, my + rowH);
      ctx.stroke();

      let vx = tx;
      ctx.textAlign = "left";
      ctx.fillStyle = "#b22222";
      ctx.font = "bold 15.5px " + ff;
      for (let i = 0; i < headers.length; i++) {{
        ctx.fillText(headers[i], vx + 8, my + 21);
        vx += colW[i];
      }}

      let ry = my + rowH;
      for (const r of pd.planet_rows) {{
        ctx.strokeStyle = "#e5efe5";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(tx, ry + rowH);
        ctx.lineTo(tx + tw, ry + rowH);
        ctx.stroke();
        const vals = [r.abbr, r.deg_360, r.nakshatra_ta, r.pada, r.nak_lord_ta, r.rasi_ta, r.deg_30];
        vx = tx;
        ctx.fillStyle = "#0b3d91";
        for (let i = 0; i < vals.length; i++) {{
          ctx.font = (i === 0 ? "bold " : "") + "15.5px " + ff;
          ctx.fillText(String(vals[i]), vx + 8, ry + 21);
          vx += colW[i];
        }}
        ry += rowH;
      }}

      const cells = [[0,0,11],[0,1,0],[0,2,1],[0,3,2],[1,0,10],[1,3,3],[2,0,9],[2,3,4],[3,0,8],[3,1,7],[3,2,6],[3,3,5]];
      const gSize = 400;
      const gTop = ry + 26;
      function drawGrid(gx, gy, boxes, label) {{
        const cs = gSize / 4;
        ctx.fillStyle = "#b89c14";
        ctx.fillRect(gx - 2, gy - 2, gSize + 4, gSize + 4);
        for (const [rr, cc, rIdx] of cells) {{
          const x0 = gx + cc * cs, y0 = gy + rr * cs;
          ctx.fillStyle = "#fff9c4";
          ctx.fillRect(x0, y0, cs, cs);
          ctx.strokeStyle = "#b89c14";
          ctx.lineWidth = 1.5;
          ctx.strokeRect(x0, y0, cs, cs);
          const items = boxes[String(rIdx)] || boxes[rIdx] || [];
          ctx.fillStyle = "#0b3d91";
          ctx.font = "bold 16px " + ff;
          ctx.textAlign = "left";
          for (let k = 0; k < items.length; k += 2) {{
            ctx.fillText(items.slice(k, k + 2).join(" "), x0 + 8, y0 + 24 + (k / 2) * 20);
          }}
        }}
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(gx + cs, gy + cs, cs * 2, cs * 2);
        ctx.strokeStyle = "#b89c14";
        ctx.strokeRect(gx + cs, gy + cs, cs * 2, cs * 2);
        ctx.fillStyle = "#0b3d91";
        ctx.font = "bold 22px " + ff;
        ctx.textAlign = "center";
        ctx.fillText(label, gx + gSize / 2, gy + gSize / 2 + 8);
      }}
      drawGrid(w / 2 - gSize - 26, gTop, pd.rasi_boxes, "ராசி");
      drawGrid(w / 2 + 26, gTop, pd.navamsa_boxes, "நவாம்சம்");

      let fy = gTop + gSize + 36;
      ctx.textAlign = "left";
      const footer = [
        ["கிரக வக்ர நிலை :", pd.retro_text],
        ["பாவக மாற்றம் :", pd.bhava_text],
        ["திசை இருப்பு :", pd.dasa_bal_text],
        ["நடப்பு திசை புத்தி :", pd.cur_maha_line],
      ];
      for (const [lbl, val] of footer) {{
        ctx.fillStyle = "#111827";
        ctx.font = "bold 16px " + ff;
        ctx.fillText(lbl, cx + 26, fy);
        ctx.fillStyle = "#0b3d91";
        ctx.fillText(String(val).slice(0, 72), cx + 220, fy);
        fy += 27;
      }}

      return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob), "image/png"));
    }}

    document.getElementById("shotBtn").addEventListener("click", async () => {{
      const btn = document.getElementById("shotBtn");
      btn.disabled = true;
      btn.textContent = PAYLOAD.busyLabel;
      try {{
        let blob = null;
        try {{
          blob = await captureDomPng(document.getElementById("captureRoot"));
        }} catch (_e) {{
          blob = null;
        }}
        if (!blob) {{
          blob = await drawFallbackPngBlob();
        }}
        if (blob) {{
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = PAYLOAD.fileName;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1500);
        }}
      }} finally {{
        btn.disabled = false;
        btn.textContent = PAYLOAD.btnLabel;
      }}
    }});

    window.addEventListener("load", syncHeight);
    window.addEventListener("resize", syncHeight);
    if (typeof ResizeObserver !== "undefined") {{
      try {{
        new ResizeObserver(syncHeight).observe(document.body);
      }} catch (_e) {{}}
    }}
    if (document.fonts && document.fonts.ready) {{
      document.fonts.ready.then(syncHeight).catch(() => {{}});
    }}
    setTimeout(syncHeight, 100);
    setTimeout(syncHeight, 400);
    setTimeout(syncHeight, 900);
  </script>
</body>
</html>"""


def render_dual_patrika_screenshot_button_html(
    birth: BirthDetails,
    thiru_chart: ChartResult,
    vakya_chart: ChartResult,
    lang: str = "ta",
) -> str:
    """
    Render a compact standalone button component ('நரசிம்மர் திருக்கணித vs வாக்கியம்')
    that exports both Thirukanitha and Vakya Patrikas side-by-side into a single PNG.
    """
    t_pdata = build_patrika_data(birth, thiru_chart)
    v_pdata = build_patrika_data(birth, vakya_chart)
    t_b_txt, t_b_bg, t_b_br, t_b_fg = _banner_meta(thiru_chart, lang)
    v_b_txt, v_b_bg, v_b_br, v_b_fg = _banner_meta(vakya_chart, lang)
    t_html = render_ics_patrika_html(birth, thiru_chart, compact=True)
    v_html = render_ics_patrika_html(birth, vakya_chart, compact=True)

    safe_slug = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in (birth.name or "").strip()).strip("_") or "jathagam"
    file_name = f"{safe_slug}_narasimmar_thirukanitha_vs_vakya.png"
    btn_label = "📸 நரசிம்மர் திருக்கணித vs வாக்கியம்"
    busy_label = "⏳ Capturing side-by-side PNG..." if lang == "en" else "⏳ இரு பத்ரிகாக்களும் PNG-ஆக எடுக்கப்படுகின்றன..."

    payload_json = json.dumps(
        {
            "birthName": birth.name,
            "fileName": file_name,
            "btnLabel": btn_label,
            "busyLabel": busy_label,
            "thiru": {
                "pdata": t_pdata,
                "bannerText": t_b_txt if thiru_chart.verification_status == VerificationStatus.MISSING_DEPENDENCY else "",
                "bannerBg": t_b_bg,
                "bannerBorder": t_b_br,
                "bannerFg": t_b_fg,
                "patrikaHtml": t_html,
            },
            "vakya": {
                "pdata": v_pdata,
                "bannerText": v_b_txt if vakya_chart.verification_status == VerificationStatus.MISSING_DEPENDENCY else "",
                "bannerBg": v_b_bg,
                "bannerBorder": v_b_br,
                "bannerFg": v_b_fg,
                "patrikaHtml": v_html,
            },
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="ta">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 2px;
    background: transparent;
    font-family: 'Noto Sans Tamil', 'Latha', 'Mukta Malar', 'Segoe UI', system-ui, sans-serif;
  }}
  .dual-btn {{
    width: 100%;
    background: #7c2d12;
    color: #ffffff;
    border: 1.5px solid #7c2d12;
    border-radius: 7px;
    padding: 9px 14px;
    font-size: 14px;
    font-weight: 700;
    cursor: pointer;
    font-family: inherit;
    transition: background 0.15s;
  }}
  .dual-btn:hover:not(:disabled) {{
    background: #9a3412;
  }}
  .dual-btn:disabled {{
    opacity: 0.7;
    cursor: wait;
  }}
</style>
</head>
<body>
  <button id="dualShotBtn" type="button" class="dual-btn">{_esc(btn_label)}</button>
  <script>
    const DUAL_PAYLOAD = {payload_json};

    function bannerDiv(card) {{
      return '<div style="background:' + card.bannerBg + '; border:1px solid ' + card.bannerBorder + '; color:' + card.bannerFg + '; border-radius:8px; padding:10px 12px; font-size:13px; margin-bottom:10px; line-height:1.45;">' +
        String(card.bannerText || "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;") +
        '</div>';
    }}

    function canvasHasVisibleInk(ctx, w, h) {{
      try {{
        const data = ctx.getImageData(0, 0, w, h).data;
        let nonWhite = 0;
        const step = Math.max(4, Math.floor((w * h) / 4500)) * 4;
        for (let i = 0; i < data.length; i += step) {{
          if (data[i] < 245 || data[i + 1] < 245 || data[i + 2] < 245) {{
            nonWhite += 1;
            if (nonWhite >= 25) return true;
          }}
        }}
        return false;
      }} catch (_e) {{
        return false;
      }}
    }}

    function trimCanvasBottomWhitespace(canvas, padBottom) {{
      try {{
        const w = canvas.width;
        const h = canvas.height;
        const ctx = canvas.getContext("2d");
        const data = ctx.getImageData(0, 0, w, h).data;
        let lastInkY = -1;
        for (let y = h - 1; y >= 0; y -= 1) {{
          const rowOff = y * w * 4;
          for (let x = 0; x < w; x += 4) {{
            const i = rowOff + x * 4;
            if (data[i] < 245 || data[i + 1] < 245 || data[i + 2] < 245) {{
              lastInkY = y;
              break;
            }}
          }}
          if (lastInkY !== -1) break;
        }}
        if (lastInkY < 40) return canvas;
        const outH = Math.min(h, lastInkY + (padBottom || 24));
        if (outH >= h - 8) return canvas;
        const out = document.createElement("canvas");
        out.width = w;
        out.height = outH;
        const octx = out.getContext("2d");
        octx.fillStyle = "#ffffff";
        octx.fillRect(0, 0, w, outH);
        octx.drawImage(canvas, 0, 0, w, outH, 0, 0, w, outH);
        return out;
      }} catch (_e) {{
        return canvas;
      }}
    }}

    async function captureSingleCardDomCanvas(card) {{
      if (document.fonts && document.fonts.ready) {{
        try {{ await document.fonts.ready; }} catch (_e) {{}}
      }}
      const w = 700;
      const stage = document.createElement("div");
      stage.style.position = "fixed";
      stage.style.left = "-9999px";
      stage.style.top = "0";
      stage.style.width = w + "px";
      stage.style.pointerEvents = "none";
      stage.style.zIndex = "-1";
      const box = document.createElement("div");
      box.style.position = "static";
      box.style.left = "0";
      box.style.top = "0";
      box.style.margin = "0";
      box.style.width = w + "px";
      box.style.height = "auto";
      box.style.background = "#ffffff";
      box.style.padding = "10px 10px 24px 10px";
      box.style.boxSizing = "border-box";
      box.style.fontFamily = "'Noto Sans Tamil','Latha','Mukta Malar','Segoe UI',system-ui,sans-serif";
      box.innerHTML = card.patrikaHtml;
      stage.appendChild(box);
      document.body.appendChild(stage);
      let h = 680;
      let xhtml = "";
      try {{
        const rect = box.getBoundingClientRect();
        const measuredH = Math.max(500, Math.ceil(Math.max(box.scrollHeight, rect.height)));
        h = measuredH + 180;
        xhtml = new XMLSerializer().serializeToString(box);
      }} finally {{
        stage.remove();
      }}
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '">' +
        '<foreignObject x="0" y="0" width="' + w + '" height="' + h + '"><div xmlns="http://www.w3.org/1999/xhtml">' + xhtml + '</div></foreignObject></svg>';
      const svgUrl = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
      const img = await new Promise((resolve, reject) => {{
        const im = new Image();
        im.onload = () => resolve(im);
        im.onerror = () => reject(new Error("svg_load_error"));
        im.src = svgUrl;
      }});
      if (typeof img.decode === "function") {{
        try {{ await img.decode(); }} catch (_e) {{}}
      }}
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = w * scale;
      canvas.height = h * scale;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0);
      if (!canvasHasVisibleInk(ctx, canvas.width, canvas.height)) {{
        throw new Error("blank_svg_canvas");
      }}
      return trimCanvasBottomWhitespace(canvas, 24);
    }}

    function renderSingleCardFallbackCanvas(card, birthName) {{
      const cardW = 1120;
      const cardH = 1530;
      const canvas = document.createElement("canvas");
      canvas.width = cardW;
      canvas.height = cardH;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, cardW, cardH);
      drawSingleCardOnCtx(ctx, 0, cardW, cardH, card, birthName);
      return canvas;
    }}

    async function captureSingleCardCanvas(card, birthName) {{
      try {{
        return await captureSingleCardDomCanvas(card);
      }} catch (_e) {{
        return renderSingleCardFallbackCanvas(card, birthName);
      }}
    }}

    async function captureDualDomPng() {{
      const [c1, c2] = await Promise.all([
        captureSingleCardCanvas(DUAL_PAYLOAD.thiru, DUAL_PAYLOAD.birthName),
        captureSingleCardCanvas(DUAL_PAYLOAD.vakya, DUAL_PAYLOAD.birthName),
      ]);
      const pad = 28;
      const gap = 28;
      const outW = pad * 2 + c1.width + gap + c2.width;
      const outH = pad * 2 + Math.max(c1.height, c2.height);
      const canvas = document.createElement("canvas");
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, outW, outH);
      ctx.drawImage(c1, pad, pad);
      ctx.drawImage(c2, pad + c1.width + gap, pad);
      if (!canvasHasVisibleInk(ctx, outW, outH)) {{
        throw new Error("blank_dual_canvas");
      }}
      return await new Promise((resolve, reject) => {{
        try {{
          canvas.toBlob((blob) => {{
            if (blob && blob.size > 2500) resolve(blob);
            else reject(new Error("empty_blob"));
          }}, "image/png");
        }} catch (err) {{
          reject(err);
        }}
      }});
    }}

    function drawSingleCardOnCtx(ctx, ox, cardW, cardH, card, birthName) {{
      const pd = card.pdata;
      const ff = "'Noto Sans Tamil','Latha',system-ui,sans-serif";
      const midX = ox + cardW / 2;

      const cx = ox + 20, cy = 24, cw = cardW - 40, ch = cardH - 48;
      ctx.strokeStyle = "#1b365d";
      ctx.lineWidth = 4;
      ctx.strokeRect(cx, cy, cw, ch);
      ctx.strokeStyle = "#335c9c";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(cx + 6, cy + 6, cw - 12, ch - 12);

      ctx.textAlign = "center";
      ctx.fillStyle = "#0b7a2a";
      ctx.font = "bold 25px " + ff;
      ctx.fillText(pd.sys_title, midX, cy + 44);
      ctx.fillStyle = "#0d2b6b";
      ctx.font = "16px " + ff;
      ctx.fillText(pd.sys_sub + " · " + pd.status_pill, midX, cy + 74);
      ctx.beginPath();
      ctx.moveTo(cx + 24, cy + 92);
      ctx.lineTo(cx + cw - 24, cy + 92);
      ctx.strokeStyle = "#0d2b6b";
      ctx.lineWidth = 2;
      ctx.stroke();

      const dispName = String(pd.display_name || birthName || "").trim();
      ctx.textAlign = "center";
      ctx.fillStyle = "#0d2b6b";
      ctx.font = "13.5px " + ff;
      ctx.fillText("ஜனனீ ஜன்ம ஸௌக்யானாம் வர்த்தனீ குலஸம்பதாம் | பதவீ பூர்வ புண்யானாம் லிக்யதே ஜன்ம பத்ரிகா.", midX, cy + 118);
      if (dispName) {{
        ctx.textAlign = "left";
        ctx.fillStyle = "#0b7a2a";
        ctx.font = "bold 20px " + ff;
        ctx.fillText(dispName, cx + 26, cy + 146);
      }}

      ctx.textAlign = "left";
      let my = dispName ? cy + 180 : cy + 158;
      for (let i = 0; i < pd.left_pairs.length; i++) {{
        const [lk, lv] = pd.left_pairs[i];
        const [rk, rv] = pd.right_pairs[i];
        ctx.fillStyle = "#111827";
        ctx.font = "16px " + ff;
        ctx.fillText(lk, cx + 26, my);
        ctx.fillText(":", cx + 190, my);
        ctx.fillText(rk, midX + 12, my);
        ctx.fillText(":", midX + 178, my);
        ctx.fillStyle = "#0b3d91";
        ctx.font = "bold 16px " + ff;
        ctx.fillText(String(lv).slice(0, 26), cx + 206, my);
        ctx.fillText(String(rv).slice(0, 28), midX + 194, my);
        my += 27;
      }}

      my += 14;
      ctx.textAlign = "center";
      ctx.fillStyle = "#0b3d91";
      ctx.font = "bold 19px " + ff;
      ctx.fillText("துல்லியமான கிரக நிலைகள் (" + (pd.is_thiru ? "திருக்கணிதம்" : "வாக்கிய பஞ்சாங்கம்") + ")", midX, my);
      my += 16;
      const tx = cx + 26, tw = cw - 52;
      const colW = [100, 128, 186, 68, 134, 152, tw - (100 + 128 + 186 + 68 + 134 + 152)];
      const headers = ["கிரகம்", "பாகை", "நட்சத்திரம்", "பாதம்", "நட்-அதிபதி", "ராசி", "பாகை"];
      const rowH = 31;
      const th = (1 + pd.planet_rows.length) * rowH;

      ctx.fillStyle = "#f6fbf6";
      ctx.fillRect(tx, my, tw, rowH);
      ctx.strokeStyle = "#1f7a38";
      ctx.lineWidth = 2.2;
      ctx.strokeRect(tx, my, tw, th);
      ctx.beginPath();
      ctx.moveTo(tx, my + rowH);
      ctx.lineTo(tx + tw, my + rowH);
      ctx.stroke();

      let vx = tx;
      ctx.textAlign = "left";
      ctx.fillStyle = "#b22222";
      ctx.font = "bold 15.5px " + ff;
      for (let i = 0; i < headers.length; i++) {{
        ctx.fillText(headers[i], vx + 8, my + 21);
        vx += colW[i];
      }}

      let ry = my + rowH;
      for (const r of pd.planet_rows) {{
        ctx.strokeStyle = "#e5efe5";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(tx, ry + rowH);
        ctx.lineTo(tx + tw, ry + rowH);
        ctx.stroke();
        const vals = [r.abbr, r.deg_360, r.nakshatra_ta, r.pada, r.nak_lord_ta, r.rasi_ta, r.deg_30];
        vx = tx;
        ctx.fillStyle = "#0b3d91";
        for (let i = 0; i < vals.length; i++) {{
          ctx.font = (i === 0 ? "bold " : "") + "15.5px " + ff;
          ctx.fillText(String(vals[i]), vx + 8, ry + 21);
          vx += colW[i];
        }}
        ry += rowH;
      }}

      const cells = [[0,0,11],[0,1,0],[0,2,1],[0,3,2],[1,0,10],[1,3,3],[2,0,9],[2,3,4],[3,0,8],[3,1,7],[3,2,6],[3,3,5]];
      const gSize = 400;
      const gTop = ry + 26;
      function drawGrid(gx, gy, boxes, label) {{
        const cs = gSize / 4;
        ctx.fillStyle = "#b89c14";
        ctx.fillRect(gx - 2, gy - 2, gSize + 4, gSize + 4);
        for (const [rr, cc, rIdx] of cells) {{
          const x0 = gx + cc * cs, y0 = gy + rr * cs;
          ctx.fillStyle = "#fff9c4";
          ctx.fillRect(x0, y0, cs, cs);
          ctx.strokeStyle = "#b89c14";
          ctx.lineWidth = 1.5;
          ctx.strokeRect(x0, y0, cs, cs);
          const items = boxes[String(rIdx)] || boxes[rIdx] || [];
          ctx.fillStyle = "#0b3d91";
          ctx.font = "bold 16px " + ff;
          ctx.textAlign = "left";
          for (let k = 0; k < items.length; k += 2) {{
            ctx.fillText(items.slice(k, k + 2).join(" "), x0 + 8, y0 + 24 + (k / 2) * 20);
          }}
        }}
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(gx + cs, gy + cs, cs * 2, cs * 2);
        ctx.strokeStyle = "#b89c14";
        ctx.strokeRect(gx + cs, gy + cs, cs * 2, cs * 2);
        ctx.fillStyle = "#0b3d91";
        ctx.font = "bold 22px " + ff;
        ctx.textAlign = "center";
        ctx.fillText(label, gx + gSize / 2, gy + gSize / 2 + 8);
      }}
      drawGrid(midX - gSize - 26, gTop, pd.rasi_boxes, "ராசி");
      drawGrid(midX + 26, gTop, pd.navamsa_boxes, "நவாம்சம்");

      let fy = gTop + gSize + 36;
      ctx.textAlign = "left";
      const footer = [
        ["கிரக வக்ர நிலை :", pd.retro_text],
        ["பாவக மாற்றம் :", pd.bhava_text],
        ["திசை இருப்பு :", pd.dasa_bal_text],
        ["நடப்பு திசை புத்தி :", pd.cur_maha_line],
      ];
      for (const [lbl, val] of footer) {{
        ctx.fillStyle = "#111827";
        ctx.font = "bold 16px " + ff;
        ctx.fillText(lbl, cx + 26, fy);
        ctx.fillStyle = "#0b3d91";
        ctx.fillText(String(val).slice(0, 72), cx + 220, fy);
        fy += 27;
      }}
    }}

    function drawDualFallbackPngBlob() {{
      const cardW = 1120;
      const cardH = 1530;
      const gap = 24;
      const totalW = cardW * 2 + gap * 3;
      const canvas = document.createElement("canvas");
      canvas.width = totalW;
      canvas.height = cardH;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, totalW, cardH);

      drawSingleCardOnCtx(ctx, gap, cardW, cardH, DUAL_PAYLOAD.thiru, DUAL_PAYLOAD.birthName);
      drawSingleCardOnCtx(ctx, gap * 2 + cardW, cardW, cardH, DUAL_PAYLOAD.vakya, DUAL_PAYLOAD.birthName);
      return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob), "image/png"));
    }}

    document.getElementById("dualShotBtn").addEventListener("click", async () => {{
      const btn = document.getElementById("dualShotBtn");
      btn.disabled = true;
      btn.textContent = DUAL_PAYLOAD.busyLabel;
      try {{
        let blob = null;
        try {{
          blob = await captureDualDomPng();
        }} catch (_e) {{
          blob = null;
        }}
        if (!blob) {{
          blob = await drawDualFallbackPngBlob();
        }}
        if (blob) {{
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = DUAL_PAYLOAD.fileName;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1500);
        }}
      }} finally {{
        btn.disabled = false;
        btn.textContent = DUAL_PAYLOAD.btnLabel;
      }}
    }});
  </script>
</body>
</html>"""
