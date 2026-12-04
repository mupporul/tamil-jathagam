from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import List, Optional

from charts.south_indian import SOUTH_INDIAN_CELLS, group_planets_by_rasi
from comparison.diff_engine import compare_charts
from engines.constants import PLANET_META, RASIS
from models.types import BirthDetails, ChartResult

FONT_CANDIDATES = [
    (
        "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf",
    ),
    (
        "/usr/share/fonts/truetype/noto/NotoSerifTamil-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSerifTamil-Bold.ttf",
    ),
]


def _register_tamil_fonts(pdfmetrics, TTFont) -> tuple[str, str]:
    for reg_path, bold_path in FONT_CANDIDATES:
        if Path(reg_path).exists():
            pdfmetrics.registerFont(TTFont("TamilReg", reg_path))
            if Path(bold_path).exists():
                pdfmetrics.registerFont(TTFont("TamilBold", bold_path))
                return "TamilReg", "TamilBold"
            return "TamilReg", "TamilReg"
    # Fallback search across /usr/share/fonts (Streamlit Cloud / Docker / Debian)
    fonts_root = Path("/usr/share/fonts")
    if fonts_root.exists():
        reg_matches = sorted(fonts_root.rglob("Noto*Tamil*Regular.ttf"))
        bold_matches = sorted(fonts_root.rglob("Noto*Tamil*Bold.ttf"))
        if reg_matches:
            pdfmetrics.registerFont(TTFont("TamilReg", str(reg_matches[0])))
            if bold_matches:
                pdfmetrics.registerFont(TTFont("TamilBold", str(bold_matches[0])))
                return "TamilReg", "TamilBold"
            return "TamilReg", "TamilReg"
    return "Helvetica", "Helvetica-Bold"


def _draw_south_indian_grid(c, x: float, y: float, size: float, chart: ChartResult, navamsa: bool, title: str, font_reg: str, font_bold: str) -> None:
    from reportlab.lib import colors

    cell_size = size / 4.0
    boxes = group_planets_by_rasi(chart, navamsa=navamsa)
    c.setStrokeColor(colors.HexColor("#7C2D12"))
    c.setLineWidth(1.0)
    c.rect(x, y, size, size)

    # Grid lines around 2x2 center
    for i in range(1, 4):
        c.line(x + i * cell_size, y, x + i * cell_size, y + (cell_size if i in (1, 3) else size))
        c.line(x, y + i * cell_size, x + size, y + i * cell_size)
    # Draw outer columns cleanly over middle
    c.setFillColor(colors.HexColor("#FFF8EB"))
    c.rect(x + cell_size, y + cell_size, cell_size * 2, cell_size * 2, fill=1, stroke=1)

    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 10)
    c.drawCentredString(x + size / 2.0, y + size / 2.0 + 6, title)
    c.setFont(font_reg, 8)
    c.drawCentredString(x + size / 2.0, y + size / 2.0 - 8, chart.system_label_en)

    for row, col, r_idx in SOUTH_INDIAN_CELLS:
        cx = x + col * cell_size
        cy = y + (3 - row) * cell_size
        r_ta, _ = RASIS[r_idx]
        c.setFillColor(colors.HexColor("#8C6D46"))
        c.setFont(font_reg, 7)
        c.drawString(cx + 3, cy + cell_size - 10, r_ta)
        items = " ".join(boxes[r_idx]) or "—"
        c.setFillColor(colors.HexColor("#1F160E"))
        c.setFont(font_bold, 8.5)
        c.drawCentredString(cx + cell_size / 2.0, cy + cell_size / 2.0 - 4, items[:24])


def generate_single_jathagam_pdf(birth: BirthDetails, chart: ChartResult) -> bytes:
    """Generate a bilingual Unicode Tamil PDF report for one engine (Thirukanitha or Vakya)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_reg, font_bold = _register_tamil_fonts(pdfmetrics, TTFont)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    # Header
    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 16)
    c.drawString(40, height - 42, f"{chart.system_label_ta} — {birth.name}")
    c.setFont(font_reg, 9.5)
    c.setFillColor(colors.HexColor("#3F2E1E"))
    c.drawString(
        40,
        height - 58,
        f"DOB: {birth.date_of_birth} | TOB: {birth.time_of_birth} | Place: {birth.birthplace}, {birth.state}, {birth.country} "
        f"({birth.latitude:.4f}, {birth.longitude:.4f}) | Status: {chart.verification_status.value}",
    )

    # Verification Flags if any
    y_cursor = height - 76
    for flg in chart.flags:
        c.setFillColor(colors.HexColor("#B91C1C"))
        c.setFont(font_bold, 8.5)
        c.drawString(40, y_cursor, f"[!] {flg.code}: {flg.message_en[:105]}")
        y_cursor -= 12

    # D1 & D9 South Indian Charts
    chart_top = y_cursor - 205
    _draw_south_indian_grid(c, 40, chart_top, 220, chart, False, "ராசி கட்டம் (D1)", font_reg, font_bold)
    _draw_south_indian_grid(c, 310, chart_top, 220, chart, True, "நவாம்ச கட்டம் (D9)", font_reg, font_bold)

    # Panchangam Summary
    y_cursor = chart_top - 22
    if chart.panchangam:
        p = chart.panchangam
        c.setFillColor(colors.HexColor("#7C2D12"))
        c.setFont(font_bold, 11)
        c.drawString(40, y_cursor, "பஞ்சாங்க விவரங்கள் (Panchangam Details)")
        y_cursor -= 14
        c.setFillColor(colors.black)
        c.setFont(font_reg, 9)
        lines = [
            f"கிழமை: {p.weekday_ta} ({p.weekday_en}) | தமிழ் வருடம்/மாதம்: {p.tamil_year_ta} - {p.tamil_month_ta} {p.tamil_day_approx or ''}",
            f"அயனம்: {p.ayanam_ta} | ருது: {p.ruthu_ta} | பட்சம்: {p.paksham_ta}",
            f"திதி: {p.thithi_ta} | நட்சத்திரம்: {p.nakshatra_ta} (பாதம் {p.pada}) | யோகம்: {p.yogam_ta} | கரணம்: {p.karanam_ta}",
            f"சூரிய உதயம்: {p.sunrise} | சூரிய அஸ்தமனம்: {p.sunset}",
        ]
        for ln in lines:
            c.drawString(40, y_cursor, ln)
            y_cursor -= 13

    # Planetary Positions Table
    y_cursor -= 8
    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 11)
    c.drawString(40, y_cursor, "கிரக நிலைகள் (Planetary Positions)")
    y_cursor -= 14
    c.setFont(font_bold, 8.5)
    c.setFillColor(colors.black)
    c.drawString(40, y_cursor, "கிரகம் / Planet")
    c.drawString(165, y_cursor, "ராசி / Rasi")
    c.drawString(275, y_cursor, "பாகை (Degree)")
    c.drawString(370, y_cursor, "நட்சத்திரம் & பாதம்")
    c.drawString(500, y_cursor, "வக்ரம்")
    y_cursor -= 12

    c.setFont(font_reg, 8.5)
    for key, _ta, _en, _abbr in [*PLANET_META, ("mandi", "மாந்தி", "Mandi (Gulika)", "மா")]:
        pos = chart.planets.get(key)
        if not pos:
            continue
        c.drawString(40, y_cursor, f"{pos.name_ta} ({pos.name_en})")
        c.drawString(165, y_cursor, pos.rasi_ta)
        c.drawString(275, y_cursor, pos.deg_dms)
        c.drawString(370, y_cursor, f"{pos.nakshatra_ta} ({pos.pada or '—'})")
        c.drawString(500, y_cursor, "வக்ரம்" if pos.retrograde else "நேர்")
        y_cursor -= 12

    # Dasa Summary
    if chart.dasa:
        y_cursor -= 10
        c.setFillColor(colors.HexColor("#7C2D12"))
        c.setFont(font_bold, 11)
        c.drawString(40, y_cursor, "விம்ஷோத்தரி தசா புத்தி (Vimshottari Dasa)")
        y_cursor -= 14
        c.setFont(font_reg, 9)
        c.setFillColor(colors.black)
        c.drawString(40, y_cursor, f"{chart.dasa.balance_text_ta} | {chart.dasa.balance_text_en}")
        y_cursor -= 13
        for m in chart.dasa.mahadasas[:9]:
            if y_cursor < 45:
                c.showPage()
                y_cursor = height - 45
                c.setFont(font_reg, 9)
            c.drawString(40, y_cursor, f"{m.lord_ta} ({m.lord_en}): {m.start_date} → {m.end_date} ({m.years} yrs)")
            y_cursor -= 11

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_comparison_pdf(birth: BirthDetails, thiru: ChartResult, vakya: ChartResult) -> bytes:
    """Generate a combined side-by-side comparison PDF report."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_reg, font_bold = _register_tamil_fonts(pdfmetrics, TTFont)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.setFont(font_bold, 15)
    c.drawString(40, height - 42, f"திருக்கணிதம் vs வாக்கிய பஞ்சாங்கம் ஒப்பீடு — {birth.name}")
    c.setFont(font_reg, 9)
    c.setFillColor(colors.black)
    c.drawString(40, height - 58, f"DOB: {birth.date_of_birth} {birth.time_of_birth} | Place: {birth.birthplace}")

    rows = compare_charts(thiru, vakya)
    y = height - 85
    c.setFont(font_bold, 8.5)
    c.drawString(40, y, "விவரம் (Detail)")
    c.drawString(165, y, "திருக்கணிதம்")
    c.drawString(315, y, "வாக்கியம்")
    c.drawString(465, y, "வித்தியாசம் (Delta)")
    y -= 14

    c.setFont(font_reg, 8.5)
    for row in rows:
        if y < 50:
            c.showPage()
            y = height - 50
            c.setFont(font_reg, 8.5)
        c.setFillColor(colors.HexColor("#B91C1C") if row.has_difference else colors.black)
        c.drawString(40, y, f"{row.label_ta}")
        c.drawString(165, y, row.thirukanitha_val[:26])
        c.drawString(315, y, row.vakya_val[:26])
        c.drawString(465, y, row.delta_deg_str[:22])
        y -= 13

    c.showPage()
    c.save()
    return buf.getvalue()
