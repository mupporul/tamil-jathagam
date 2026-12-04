from __future__ import annotations

from typing import Dict, List, Literal, Optional, Tuple

from charts.south_indian import SOUTH_INDIAN_CELLS, group_planets_by_rasi
from engines.constants import RASIS
from models.types import ChartResult
from transit.graha_drishti import house_count_from_anchor
from transit.transit_analysis import TransitAnalysisResult

AspectOverlayMode = Literal["saturn", "jupiter", "both", "none"]
ChartViewMode = Literal["natal_transit", "transit_only", "aspect_only"]

# Cell center coordinates inside a 560x560 SVG coordinate space
CELL_SIZE = 140
RASI_TO_GRID: Dict[int, Tuple[int, int]] = {r_idx: (r, c) for r, c, r_idx in SOUTH_INDIAN_CELLS}


def _cell_center(rasi_idx: int) -> Tuple[float, float]:
    row, col = RASI_TO_GRID[rasi_idx]
    return (col + 0.5) * CELL_SIZE, (row + 0.5) * CELL_SIZE


def _shrink_line(
    x1: float, y1: float, x2: float, y2: float, pad_start: float = 22.0, pad_end: float = 26.0
) -> Tuple[float, float, float, float]:
    import math

    dx = x2 - x1
    dy = y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return x1, y1, x2, y2
    ux, uy = dx / dist, dy / dist
    return x1 + ux * pad_start, y1 + uy * pad_start, x2 - ux * pad_end, y2 - uy * pad_end


def render_transit_south_indian_html(
    natal_chart: ChartResult,
    analysis: TransitAnalysisResult,
    aspect_mode: AspectOverlayMode = "both",
    view_mode: ChartViewMode = "natal_transit",
    title_ta: str = "கோச்சார பார்வை — ராசி கட்டம்",
    title_en: str = "Transit Graha Drishti Chart",
) -> str:
    """
    Render an interactive South Indian 4x4 Rasi chart with:
    - 12 Rasi Tamil names & Natal House numbers (1..12)
    - Natal planets (in natal_transit mode)
    - Transit Saturn (கோ.சனி / ♄) & Transit Jupiter (கோ.குரு / ♃)
    - Non-color-only Aspect markers (♄3/♄7/♄10, ♃5/♃7/♃9)
    - Directional SVG arrow lines connecting transit planet to aspect-receiving Rasis
    - Accessible bilingual Legend
    """
    show_saturn = aspect_mode in ("saturn", "both")
    show_jupiter = aspect_mode in ("jupiter", "both")

    natal_boxes = group_planets_by_rasi(natal_chart, navamsa=False)
    lagna_idx = analysis.natal_lagna_rasi_index
    moon_idx = analysis.natal_moon_rasi_index

    sat_rasi = (
        analysis.saturn.position.rasi_index
        if analysis.saturn.position
        else None
    )
    jup_rasi = (
        analysis.jupiter.position.rasi_index
        if analysis.jupiter.position
        else None
    )

    sat_aspect_map: Dict[int, List[int]] = {}
    if show_saturn:
        for t in analysis.saturn_targets:
            sat_aspect_map.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    jup_aspect_map: Dict[int, List[int]] = {}
    if show_jupiter:
        for t in analysis.jupiter_targets:
            jup_aspect_map.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    svg_elements: List[str] = []

    # 1. Draw the 12 outer Rasi cells
    for row, col, r_idx in SOUTH_INDIAN_CELLS:
        x = col * CELL_SIZE
        y = row * CELL_SIZE
        r_ta, _r_en = RASIS[r_idx]
        house_num = house_count_from_anchor(r_idx, lagna_idx) if lagna_idx is not None else None
        is_lagna = lagna_idx == r_idx
        is_moon_rasi = moon_idx == r_idx

        has_sat_src = show_saturn and sat_rasi == r_idx
        has_jup_src = show_jupiter and jup_rasi == r_idx
        sat_hits = sat_aspect_map.get(r_idx, [])
        jup_hits = jup_aspect_map.get(r_idx, [])

        # Determine cell fill & border visually cleanly
        fill = "#FFFBF2"
        stroke = "#CBB182"
        stroke_w = "1.2"
        dash = ""

        if sat_hits and jup_hits:
            fill = "#F5F3FF"
            stroke = "#7E22CE"
            stroke_w = "2.5"
        elif sat_hits:
            fill = "#EEF2FF"
            stroke = "#3730A3"
            stroke_w = "2.2"
            dash = "4,2"
        elif jup_hits:
            fill = "#FEF3C7"
            stroke = "#B45309"
            stroke_w = "2.2"

        if has_sat_src or has_jup_src:
            stroke = "#1E293B"
            stroke_w = "2.8"

        svg_elements.append(
            f'<rect x="{x + 3}" y="{y + 3}" width="{CELL_SIZE - 6}" height="{CELL_SIZE - 6}" rx="8" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{stroke_w}" '
            + (f'stroke-dasharray="{dash}" ' if dash else "")
            + "/>"
        )

        # Header row inside cell: Rasi Tamil name + House number
        house_badge = f"பாவம் {house_num}" if house_num is not None else ""
        if is_lagna:
            house_badge = f"லக் ({house_num})"
        elif is_moon_rasi:
            house_badge = f"ராசி ({house_num})" if house_num is not None else "ராசி"

        svg_elements.append(
            f'<text x="{x + 10}" y="{y + 19}" font-size="10.5" font-weight="700" fill="#7C5D36">{r_ta}</text>'
        )
        if house_badge:
            svg_elements.append(
                f'<text x="{x + CELL_SIZE - 10}" y="{y + 19}" font-size="9.5" font-weight="700" '
                f'fill="#9A3412" text-anchor="end">{house_badge}</text>'
            )

        # Natal planets line (in natal_transit mode)
        cur_y = y + 42
        if view_mode == "natal_transit":
            n_items = " ".join(natal_boxes.get(r_idx, []))
            if n_items:
                svg_elements.append(
                    f'<text x="{x + 10}" y="{cur_y}" font-size="11.5" font-weight="700" fill="#1F160E">{n_items[:19]}</text>'
                )
                cur_y += 20
        elif view_mode == "aspect_only":
            if not (sat_hits or jup_hits or has_sat_src or has_jup_src):
                svg_elements.append(
                    f'<text x="{x + CELL_SIZE / 2}" y="{y + 74}" font-size="10" fill="#A89F91" text-anchor="middle">—</text>'
                )

        # Transit planets occupying this Rasi
        if view_mode in ("natal_transit", "transit_only", "aspect_only"):
            if sat_rasi == r_idx and (show_saturn or aspect_mode == "none"):
                retro_s = "(வ)" if analysis.saturn.position and analysis.saturn.position.retrograde else ""
                svg_elements.append(
                    f'<rect x="{x + 9}" y="{cur_y - 11}" width="{CELL_SIZE - 18}" height="17" rx="4" fill="#312E81" />'
                    f'<text x="{x + CELL_SIZE / 2}" y="{cur_y + 1}" font-size="10" font-weight="700" '
                    f'fill="#FFFFFF" text-anchor="middle">♄ கோ.சனி{retro_s}</text>'
                )
                cur_y += 20
            if jup_rasi == r_idx and (show_jupiter or aspect_mode == "none"):
                retro_j = "(வ)" if analysis.jupiter.position and analysis.jupiter.position.retrograde else ""
                svg_elements.append(
                    f'<rect x="{x + 9}" y="{cur_y - 11}" width="{CELL_SIZE - 18}" height="17" rx="4" fill="#B45309" />'
                    f'<text x="{x + CELL_SIZE / 2}" y="{cur_y + 1}" font-size="10" font-weight="700" '
                    f'fill="#FFFFFF" text-anchor="middle">♃ கோ.குரு{retro_j}</text>'
                )
                cur_y += 20

        # Non-color-only Aspect Markers at bottom of cell
        markers: List[str] = []
        for a in sat_hits:
            markers.append(f"♄{a}")
        for a in jup_hits:
            markers.append(f"♃{a}")
        if markers:
            marker_str = " · ".join(markers)
            pill_fill = "#6D28D9" if (sat_hits and jup_hits) else ("#3730A3" if sat_hits else "#92400E")
            svg_elements.append(
                f'<rect x="{x + 9}" y="{y + CELL_SIZE - 26}" width="{CELL_SIZE - 18}" height="18" rx="4" fill="{pill_fill}" />'
                f'<text x="{x + CELL_SIZE / 2}" y="{y + CELL_SIZE - 14}" font-size="10" font-weight="800" '
                f'fill="#FFFFFF" text-anchor="middle">{marker_str}</text>'
            )

    # 2. Center 2x2 Panel
    cx, cy = CELL_SIZE, CELL_SIZE
    csize = CELL_SIZE * 2
    sys_lbl = analysis.system.value.upper()
    mode_lbl = {
        "saturn": "கோச்சார சனி பார்வை (3, 7, 10)",
        "jupiter": "கோச்சார குரு பார்வை (5, 7, 9)",
        "both": "சனி + குரு ஒருங்கிணைந்த பார்வை",
        "none": "பார்வை கோடுகள் நீக்கப்பட்டது",
    }[aspect_mode]
    svg_elements.append(
        f'<rect x="{cx + 4}" y="{cy + 4}" width="{csize - 8}" height="{csize - 8}" rx="10" '
        f'fill="#FFF8EB" stroke="#C89B54" stroke-dasharray="5,3" stroke-width="1.5" />'
        f'<text x="280" y="245" font-size="15" font-weight="800" fill="#7C2D12" text-anchor="middle">{title_ta}</text>'
        f'<text x="280" y="264" font-size="11" fill="#5C4530" text-anchor="middle">{title_en}</text>'
        f'<text x="280" y="286" font-size="11" font-weight="700" fill="#9A3412" text-anchor="middle">{sys_lbl} · {analysis.saturn.transit_date}</text>'
        f'<text x="280" y="308" font-size="11" font-weight="700" fill="#1E3A8A" text-anchor="middle">{mode_lbl}</text>'
    )

    # 3. Directional Aspect Arrow Lines (rendered over center/boxes with clear labels)
    if show_saturn and sat_rasi is not None:
        sx, sy = _cell_center(sat_rasi)
        for t in analysis.saturn_targets:
            tx, ty = _cell_center(t.target_rasi_index)
            x1, y1, x2, y2 = _shrink_line(sx, sy, tx, ty, pad_start=18, pad_end=22)
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            svg_elements.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#3730A3" stroke-width="2.4" stroke-dasharray="6,3" marker-end="url(#arrowSaturn)" opacity="0.88" />'
                f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="11" fill="#312E81" stroke="#FFFFFF" stroke-width="1.2" />'
                f'<text x="{mx:.1f}" y="{my + 3.5:.1f}" font-size="9.5" font-weight="800" fill="#FFFFFF" text-anchor="middle">♄{t.aspect_number}</text>'
            )

    if show_jupiter and jup_rasi is not None:
        jx, jy = _cell_center(jup_rasi)
        for t in analysis.jupiter_targets:
            tx, ty = _cell_center(t.target_rasi_index)
            # Offset slightly (+5px) so Saturn & Jupiter parallel lines remain visibly separate
            x1, y1, x2, y2 = _shrink_line(jx + 5, jy + 5, tx + 5, ty + 5, pad_start=18, pad_end=22)
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            svg_elements.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#B45309" stroke-width="2.4" marker-end="url(#arrowJupiter)" opacity="0.88" />'
                f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="11" fill="#B45309" stroke="#FFFFFF" stroke-width="1.2" />'
                f'<text x="{mx:.1f}" y="{my + 3.5:.1f}" font-size="9.5" font-weight="800" fill="#FFFFFF" text-anchor="middle">♃{t.aspect_number}</text>'
            )

    legend_html = (
        '<div style="display:flex; flex-wrap:wrap; gap:8px; justify-content:center; margin-top:10px; font-size:11px; color:#2C221B;">'
        '<span style="padding:3px 7px; border-radius:4px; background:#312E81; color:#fff; font-weight:700;">♄ கோ.சனி (Transit Saturn)</span>'
        '<span style="padding:3px 7px; border-radius:4px; background:#EEF2FF; border:1px dashed #3730A3; color:#312E81; font-weight:700;">♄3 · ♄7 · ♄10 சனி பார்வை</span>'
        '<span style="padding:3px 7px; border-radius:4px; background:#B45309; color:#fff; font-weight:700;">♃ கோ.குரு (Transit Jupiter)</span>'
        '<span style="padding:3px 7px; border-radius:4px; background:#FEF3C7; border:1px solid #B45309; color:#92400E; font-weight:700;">♃5 · ♃7 · ♃9 குரு பார்வை</span>'
        '<span style="padding:3px 7px; border-radius:4px; background:#6D28D9; color:#fff; font-weight:700;">♄+♃ இரு பார்வை (Combined Aspect)</span>'
        '</div>'
    )

    raw_html = (
        '<div style="max-width:580px; margin:0 auto; background:#EFE3C8; padding:10px; border-radius:14px; border:1px solid #CBB182;">'
        '<svg viewBox="0 0 560 560" width="100%" xmlns="http://www.w3.org/2000/svg" style="display:block; background:#E8D8B8; border-radius:10px;">'
        '<defs>'
        '<marker id="arrowSaturn" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
        '<path d="M0,0 L0,6 L7,3 z" fill="#3730A3" />'
        '</marker>'
        '<marker id="arrowJupiter" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
        '<path d="M0,0 L0,6 L7,3 z" fill="#B45309" />'
        '</marker>'
        '</defs>'
        f'{"".join(svg_elements)}'
        '</svg>'
        f'{legend_html}'
        '</div>'
    )
    return "\n".join(line.strip() for line in raw_html.splitlines() if line.strip())
