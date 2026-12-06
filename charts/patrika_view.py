from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from engines.constants import NAKSHATRAS, PLANET_META_MAP, RASIS, format_dms, normalize_deg
from models.types import BirthDetails, ChartResult, PlanetPosition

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


def _compute_bhava_shifts(chart: ChartResult) -> str:
    """Identify planets whose Equal-Bhava-Madhya house (+/-15 deg around Lagna) differs from whole-sign Rasi house."""
    lagna = chart.planets.get("lagna")
    if not lagna or lagna.longitude_deg is None or lagna.rasi_index is None:
        return "இல்லை"
    bhava1_start = normalize_deg(lagna.longitude_deg - 15.0)
    shifts: List[str] = []
    for key in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos or pos.longitude_deg is None or pos.rasi_index is None:
            continue
        whole_house = ((pos.rasi_index - lagna.rasi_index) % 12) + 1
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
        "திருக்கணிதம் (Drik Ganita) — ஜன்ம பத்ரிகா"
        if is_thiru
        else "வாக்கிய பஞ்சாங்கம் (Vakya / Parahita) — ஜன்ம பத்ரிகா"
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
    lat_hemi = "N" if birth.latitude >= 0 else "S"
    lon_hemi = "E" if birth.longitude >= 0 else "W"
    coords_str = f"{abs(birth.latitude):.2f}.{lat_hemi}/{abs(birth.longitude):.2f}.{lon_hemi}"
    nak_syllables = (
        NAKSHATRA_SYLLABLES_TA[moon.nakshatra_index]
        if moon and moon.nakshatra_index is not None and 0 <= moon.nakshatra_index < 27
        else "—"
    )

    right_pairs: List[Tuple[str, str]] = [
        ("பிறந்த தேதி", _format_birth_date(birth.date_of_birth, p.weekday_ta if p else "")),
        ("பிறந்த நேரம்", _format_birth_time_12h(birth.time_of_birth)),
        ("தமிழ் தேதி", tamil_date_str),
        ("உதய நாழிகை", udaya_nazhigai),
        ("பிறந்த நகரம்", f"{birth.birthplace}, {birth.country}"),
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
    bhava_text = _compute_bhava_shifts(chart)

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

    raw_html = f"""
    <div style="border:2px solid #1b365d; padding:3px; background:#ffffff; margin-bottom:8px;
                font-family:'Noto Sans Tamil','Latha','Mukta Malar','Segoe UI',sans-serif;">
      <div style="border:1px solid #335c9c; padding:10px 12px; background:#ffffff;">
        <div style="text-align:center; border-bottom:1.5px solid #0d2b6b; padding-bottom:6px; margin-bottom:6px;">
          <div style="font-size:15px; font-weight:800; color:#0b7a2a;">{_esc(sys_title)}</div>
          <div style="font-size:12.5px; font-weight:700; color:#b22222; margin-top:2px;">பிறப்பு ஜாதகம் : {_esc(birth.name)}</div>
          <div style="font-size:11px; color:#0d2b6b; margin-top:2px;">{_esc(sys_sub)} · <span style="font-weight:700;">{_esc(status_pill)}</span></div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:6px;">
          <div style="font-size:12px; font-weight:700; color:#0b7a2a;">ஜெய் ஸ்ரீ</div>
          <div style="font-size:9.5px; color:#0d2b6b; text-align:right; line-height:1.3;">
            ஜனனீ ஜன்ம ஸௌக்யானாம் வர்த்தனீ குலஸம்பதாம் | பதவீ பூர்வ புண்யானாம் லிக்யதே ஜன்ம பத்ரிகா.
          </div>
        </div>
        <table style="width:100%; border-collapse:collapse; font-size:{base_font}; margin-bottom:8px;">
          {"".join(meta_rows_html)}
        </table>
        <div style="text-align:center; font-size:12px; font-weight:700; color:#0b3d91; margin:4px 0 4px 0;">
          துல்லியமான கிரக நிலைகள் ({'திருக்கணிதம்' if is_thiru else 'வாக்கிய பஞ்சாங்கம்'})
        </div>
        <table style="width:100%; border-collapse:collapse; border:1.5px solid #1f7a38; font-size:{tbl_font}; margin-bottom:10px;">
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
