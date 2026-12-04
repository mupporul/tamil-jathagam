from __future__ import annotations

from typing import Dict, List

from engines.constants import RASIS
from models.types import ChartResult

# South Indian 4x4 grid positions -> (row, col, rasi_index)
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


def group_planets_by_rasi(chart: ChartResult, navamsa: bool = False) -> Dict[int, List[str]]:
    boxes: Dict[int, List[str]] = {i: [] for i in range(12)}
    for key in ("lagna", "sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"):
        pos = chart.planets.get(key)
        if not pos:
            continue
        r_idx = pos.navamsa_rasi_index if navamsa else pos.rasi_index
        if r_idx is None:
            continue
        label = pos.abbr_ta + ("(வ)" if pos.retrograde and key not in ("rahu", "ketu") else "")
        boxes[r_idx].append(label)
    return boxes


def render_south_indian_html(
    chart: ChartResult,
    navamsa: bool = False,
    title_ta: str = "ராசி கட்டம் (D1)",
    title_en: str = "Rasi Chart (D1)",
) -> str:
    """Render an authentic South Indian 4x4 square horoscope chart in HTML."""
    boxes = group_planets_by_rasi(chart, navamsa=navamsa)
    lagna_pos = chart.planets.get("lagna")
    lagna_rasi = (
        (lagna_pos.navamsa_rasi_index if navamsa else lagna_pos.rasi_index)
        if lagna_pos
        else None
    )

    cell_map = {(r, c): r_idx for r, c, r_idx in SOUTH_INDIAN_CELLS}
    rows_html: List[str] = []

    for r in range(4):
        for c in range(4):
            if r in (1, 2) and c in (1, 2):
                if r == 1 and c == 1:
                    badge = (
                        "✅ Verified"
                        if chart.verification_status.value == "VERIFIED"
                        else "⚠️ Source Table Required"
                    )
                    rows_html.append(
                        f"""
                        <div style="grid-column: 2 / span 2; grid-row: 2 / span 2;
                                    background:#FFF8EB; border:1px dashed #C89B54;
                                    border-radius:8px; display:flex; flex-direction:column;
                                    align-items:center; justify-content:center; padding:8px; text-align:center;">
                          <div style="font-weight:700; color:#7C2D12; font-size:14px;">{title_ta}</div>
                          <div style="font-size:11px; color:#5C4530; margin-top:2px;">{title_en}</div>
                          <div style="font-size:11px; color:#9A3412; margin-top:4px; font-weight:600;">{chart.system_label_ta}</div>
                          <div style="font-size:10px; color:#6F4E28; margin-top:4px;">{badge}</div>
                        </div>
                        """
                    )
                continue

            r_idx = cell_map[(r, c)]
            r_ta, _r_en = RASIS[r_idx]
            items = boxes[r_idx]
            is_lagna = lagna_rasi == r_idx
            bg = "#FEF3C7" if is_lagna else "#FFFBF2"
            border = "2px solid #B45309" if is_lagna else "1px solid #D6BA89"
            planets_str = " ".join(items) if items else "—"

            rows_html.append(
                f"""
                <div style="grid-column:{c + 1}; grid-row:{r + 1};
                            background:{bg}; border:{border}; border-radius:8px;
                            padding:6px; display:flex; flex-direction:column;
                            justify-content:space-between; min-height:88px;">
                  <div style="font-size:10px; color:#8C6D46; font-weight:700; display:flex; justify-content:space-between;">
                    <span>{r_ta}</span>
                    <span>{"லக்" if is_lagna else ""}</span>
                  </div>
                  <div style="font-size:14px; font-weight:800; color:#2C221B; text-align:center; line-height:1.35;">
                    {planets_str}
                  </div>
                  <div></div>
                </div>
                """
            )

    raw_html = (
        f'<div style="max-width:440px; margin:0 auto; background:#E8D8B8; padding:8px; '
        f'border-radius:12px; border:1px solid #CBB182; '
        f'display:grid; grid-template-columns:repeat(4,1fr); grid-template-rows:repeat(4,1fr); gap:6px;">'
        f'{"".join(rows_html)}'
        f'</div>'
    )
    return "\n".join(line.strip() for line in raw_html.splitlines() if line.strip())
