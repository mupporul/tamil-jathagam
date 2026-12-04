from __future__ import annotations

from io import BytesIO
from typing import Dict, List, Literal, Tuple

from charts.south_indian import SOUTH_INDIAN_CELLS, group_planets_by_rasi
from engines.constants import RASIS
from models.types import BirthDetails, ChartResult
from pdf.jathagam_pdf import _register_tamil_fonts
from transit.graha_drishti import house_count_from_anchor
from transit.transit_analysis import TransitAnalysisResult, generate_tamil_interpretation
from transit.transit_comparison import compare_transit_analyses

TransitReportMode = Literal["saturn", "jupiter", "combined"]


def _pdf_cell_xy(x: float, y: float, size: float, r_idx: int) -> Tuple[float, float]:
    cell_size = size / 4.0
    for row, col, idx in SOUTH_INDIAN_CELLS:
        if idx == r_idx:
            return x + (col + 0.5) * cell_size, y + (3 - row + 0.5) * cell_size
    return x + size / 2.0, y + size / 2.0


def _draw_transit_chart_on_pdf(
    c,
    x: float,
    y: float,
    size: float,
    natal_chart: ChartResult,
    analysis: TransitAnalysisResult,
    mode: TransitReportMode,
    font_reg: str,
    font_bold: str,
) -> None:
    from reportlab.lib import colors

    cell_size = size / 4.0
    natal_boxes = group_planets_by_rasi(natal_chart, navamsa=False)
    show_sat = mode in ("saturn", "combined")
    show_jup = mode in ("jupiter", "combined")

    sat_rasi = analysis.saturn.position.rasi_index if analysis.saturn.position else None
    jup_rasi = analysis.jupiter.position.rasi_index if analysis.jupiter.position else None

    sat_hits: Dict[int, List[int]] = {}
    if show_sat:
        for t in analysis.saturn_targets:
            sat_hits.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    jup_hits: Dict[int, List[int]] = {}
    if show_jup:
        for t in analysis.jupiter_targets:
            jup_hits.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    # Outer 12 cells
    for row, col, r_idx in SOUTH_INDIAN_CELLS:
        cx = x + col * cell_size
        cy = y + (3 - row) * cell_size
        s_h = sat_hits.get(r_idx, [])
        j_h = jup_hits.get(r_idx, [])

        if s_h and j_h:
            c.setFillColor(colors.HexColor("#F3E8FF"))
            c.setStrokeColor(colors.HexColor("#6D28D9"))
            c.setLineWidth(1.5)
        elif s_h:
            c.setFillColor(colors.HexColor("#EEF2FF"))
            c.setStrokeColor(colors.HexColor("#3730A3"))
            c.setLineWidth(1.3)
        elif j_h:
            c.setFillColor(colors.HexColor("#FEF3C7"))
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(1.3)
        else:
            c.setFillColor(colors.HexColor("#FFFDF7"))
            c.setStrokeColor(colors.HexColor("#C89B54"))
            c.setLineWidth(0.8)

        c.rect(cx, cy, cell_size, cell_size, fill=1, stroke=1)

        r_ta, _ = RASIS[r_idx]
        h_num = (
            house_count_from_anchor(r_idx, analysis.natal_lagna_rasi_index)
            if analysis.natal_lagna_rasi_index is not None
            else None
        )
        c.setFillColor(colors.HexColor("#7C5D36"))
        c.setFont(font_reg, 6.5)
        c.drawString(cx + 3, cy + cell_size - 9, f"{r_ta}" + (f" ({h_num})" if h_num else ""))

        # Natal planets
        n_txt = " ".join(natal_boxes.get(r_idx, []))
        if n_txt:
            c.setFillColor(colors.black)
            c.setFont(font_bold, 7)
            c.drawString(cx + 3, cy + cell_size - 20, n_txt[:15])

        # Transit planet tag
        tr_tags: List[str] = []
        if show_sat and sat_rasi == r_idx:
            tr_tags.append("கோ.சனி")
        if show_jup and jup_rasi == r_idx:
            tr_tags.append("கோ.குரு")
        if tr_tags:
            c.setFillColor(colors.HexColor("#1E3A8A"))
            c.setFont(font_bold, 7)
            c.drawString(cx + 3, cy + 16, " ".join(tr_tags))

        # Aspect markers
        asp_tags = [f"ச{a}" for a in s_h] + [f"கு{a}" for a in j_h]
        if asp_tags:
            c.setFillColor(colors.HexColor("#9A3412"))
            c.setFont(font_bold, 7)
            c.drawString(cx + 3, cy + 5, " ".join(asp_tags))

    # Center box
    c.setFillColor(colors.HexColor("#FFF8EB"))
    c.setStrokeColor(colors.HexColor("#C89B54"))
    c.rect(x + cell_size, y + cell_size, cell_size * 2, cell_size * 2, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 9)
    c.drawCentredString(x + size / 2.0, y + size / 2.0 + 10, analysis.system.value.upper())
    c.setFont(font_reg, 7.5)
    c.drawCentredString(x + size / 2.0, y + size / 2.0 - 4, f"Transit: {analysis.saturn.transit_date}")

    # Directional aspect vector lines across chart
    if show_sat and sat_rasi is not None:
        sx, sy = _pdf_cell_xy(x, y, size, sat_rasi)
        c.setStrokeColor(colors.HexColor("#3730A3"))
        c.setLineWidth(1.2)
        c.setDash(4, 2)
        for t in analysis.saturn_targets:
            tx, ty = _pdf_cell_xy(x, y, size, t.target_rasi_index)
            c.line(sx, sy, tx, ty)
        c.setDash()

    if show_jup and jup_rasi is not None:
        jx, jy = _pdf_cell_xy(x, y, size, jup_rasi)
        c.setStrokeColor(colors.HexColor("#B45309"))
        c.setLineWidth(1.2)
        for t in analysis.jupiter_targets:
            tx, ty = _pdf_cell_xy(x, y, size, t.target_rasi_index)
            c.line(jx + 3, jy + 3, tx + 3, ty + 3)


def generate_transit_pdf(
    birth: BirthDetails,
    natal_chart: ChartResult,
    analysis: TransitAnalysisResult,
    mode: TransitReportMode = "combined",
) -> bytes:
    """
    Generate bilingual Unicode Tamil PDF for:
    - கோ சனி பார்வை அறிக்கை (mode="saturn")
    - கோ குரு பார்வை அறிக்கை (mode="jupiter")
    - சனி + குரு ஒருங்கிணைந்த அறிக்கை (mode="combined")
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_reg, font_bold = _register_tamil_fonts(pdfmetrics, TTFont)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _, height = A4

    title_map = {
        "saturn": "கோச்சார சனி பார்வை அறிக்கை (Transit Saturn Graha Drishti Report)",
        "jupiter": "கோச்சார குரு பார்வை அறிக்கை (Transit Jupiter Graha Drishti Report)",
        "combined": "கோச்சார சனி + குரு ஒருங்கிணைந்த அறிக்கை (Combined Transit Aspect Report)",
    }

    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 13.5)
    c.drawString(40, height - 42, title_map[mode])
    c.setFont(font_reg, 9)
    c.setFillColor(colors.black)
    c.drawString(
        40,
        height - 58,
        f"Native: {birth.name} | DOB: {birth.date_of_birth} {birth.time_of_birth} | Engine: {analysis.system.value} | Transit Date: {analysis.saturn.transit_date}",
    )

    chart_bottom = height - 305
    _draw_transit_chart_on_pdf(c, 40, chart_bottom, 225, natal_chart, analysis, mode, font_reg, font_bold)

    # Summary beside chart
    rx = 285
    ry = height - 92
    if mode in ("saturn", "combined") and analysis.saturn.position:
        sp = analysis.saturn.position
        c.setFont(font_bold, 10)
        c.setFillColor(colors.HexColor("#312E81"))
        retro_s = " (வக்ரம்)" if sp.retrograde else " (நேர்)"
        c.drawString(rx, ry, f"கோ.சனி: {sp.rasi_ta} ({sp.deg_dms}){retro_s}")
        ry -= 13
        c.setFont(font_reg, 8.5)
        c.setFillColor(colors.black)
        c.drawString(rx, ry, f"ராசியிலிருந்து {analysis.saturn.house_from_janma_rasi or '—'}-ம் இடம் | நட்சத்திரம்: {sp.nakshatra_ta} ({sp.pada})")
        ry -= 12
        c.drawString(rx, ry, "பார்வைகள்: " + ", ".join(f"{t.aspect_number}→{t.target_rasi_ta}" for t in analysis.saturn_targets))
        ry -= 12
        if analysis.saturn.timeline_available:
            c.drawString(rx, ry, f"ராசி சஞ்சாரம்: {analysis.saturn.rasi_entry_date or '—'} → {analysis.saturn.rasi_exit_date or '—'}")
        else:
            c.drawString(rx, ry, "சஞ்சாரத் தேதிகள்: வாக்கிய பீஜ சரிபார்ப்பு நிலுவையில் உள்ளது")
        ry -= 18

    if mode in ("jupiter", "combined") and analysis.jupiter.position:
        jp = analysis.jupiter.position
        c.setFont(font_bold, 10)
        c.setFillColor(colors.HexColor("#B45309"))
        retro_j = " (வக்ரம்)" if jp.retrograde else " (நேர்)"
        c.drawString(rx, ry, f"கோ.குரு: {jp.rasi_ta} ({jp.deg_dms}){retro_j}")
        ry -= 13
        c.setFont(font_reg, 8.5)
        c.setFillColor(colors.black)
        c.drawString(rx, ry, f"ராசியிலிருந்து {analysis.jupiter.house_from_janma_rasi or '—'}-ம் இடம் | நட்சத்திரம்: {jp.nakshatra_ta} ({jp.pada})")
        ry -= 12
        c.drawString(rx, ry, "பார்வைகள்: " + ", ".join(f"{t.aspect_number}→{t.target_rasi_ta}" for t in analysis.jupiter_targets))
        ry -= 12
        if analysis.jupiter.timeline_available:
            c.drawString(rx, ry, f"ராசி சஞ்சாரம்: {analysis.jupiter.rasi_entry_date or '—'} → {analysis.jupiter.rasi_exit_date or '—'}")
        else:
            c.drawString(rx, ry, "சஞ்சாரத் தேதிகள்: வாக்கிய பீஜ சரிபார்ப்பு நிலுவையில் உள்ளது")

    # Detailed interpretation below chart
    y = chart_bottom - 24
    c.setFillColor(colors.HexColor("#7C2D12"))
    c.setFont(font_bold, 11)
    c.drawString(40, y, "பகுப்பாய்வு & விளக்கம் (Graha Drishti & Tamil Analysis)")
    y -= 16

    import textwrap

    interp = generate_tamil_interpretation(analysis)
    if mode == "saturn":
        interp = [item for item in interp if not item["q_ta"].startswith(("3.", "4."))]
    elif mode == "jupiter":
        interp = [item for item in interp if not item["q_ta"].startswith(("1.", "2."))]

    for item in interp:
        if y < 75:
            c.showPage()
            y = height - 45
        c.setFont(font_bold, 9)
        c.setFillColor(colors.HexColor("#1E3A8A"))
        c.drawString(40, y, item["q_ta"])
        y -= 12
        c.setFont(font_reg, 8.5)
        c.setFillColor(colors.black)
        for line in textwrap.wrap(item["fact_ta"], width=86)[:3]:
            if y < 50:
                c.showPage()
                y = height - 45
                c.setFont(font_reg, 8.5)
            c.drawString(50, y, line)
            y -= 11
        c.setFillColor(colors.HexColor("#4B5563"))
        for line in textwrap.wrap(item["guideline_ta"], width=86)[:3]:
            if y < 50:
                c.showPage()
                y = height - 45
                c.setFont(font_reg, 8.5)
            c.drawString(50, y, line)
            y -= 11
        y -= 6

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_transit_comparison_pdf(
    birth: BirthDetails,
    thiru_natal: ChartResult,
    vakya_natal: ChartResult,
    thiru_analysis: TransitAnalysisResult,
    vakya_analysis: TransitAnalysisResult,
) -> bytes:
    """
    Generate திருக்கணிதம் vs வாக்கியம் ஒப்பீட்டு அறிக்கை PDF with both highlighted diagrams and 10-row comparison table.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_reg, font_bold = _register_tamil_fonts(pdfmetrics, TTFont)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _, height = A4

    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.setFont(font_bold, 14)
    c.drawString(40, height - 40, "திருக்கணிதம் vs வாக்கியம் — கோச்சார சனி & குரு ஒப்பீட்டு அறிக்கை")
    c.setFont(font_reg, 9)
    c.setFillColor(colors.black)
    c.drawString(40, height - 56, f"Native: {birth.name} | Transit Date: {thiru_analysis.saturn.transit_date}")

    chart_bottom = height - 295
    _draw_transit_chart_on_pdf(c, 40, chart_bottom, 220, thiru_natal, thiru_analysis, "combined", font_reg, font_bold)
    _draw_transit_chart_on_pdf(c, 315, chart_bottom, 220, vakya_natal, vakya_analysis, "combined", font_reg, font_bold)

    y = chart_bottom - 24
    c.setFont(font_bold, 9)
    c.drawString(40, y, "அம்சம் / Feature")
    c.drawString(185, y, "திருக்கணிதம்")
    c.drawString(375, y, "வாக்கியம்")
    y -= 14

    rows = compare_transit_analyses(thiru_analysis, vakya_analysis)
    c.setFont(font_reg, 8)
    for row in rows:
        if y < 50:
            c.showPage()
            y = height - 50
            c.setFont(font_reg, 8)
        c.setFillColor(colors.HexColor("#B91C1C") if row.differs else colors.black)
        c.drawString(40, y, row.feature_ta[:28])
        c.drawString(185, y, row.thirukanitha_val[:34])
        c.drawString(375, y, row.vakya_val[:34])
        y -= 13

    c.showPage()
    c.save()
    return buf.getvalue()
