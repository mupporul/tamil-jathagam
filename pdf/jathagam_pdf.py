from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import List, Optional

from charts.patrika_view import build_patrika_data
from charts.south_indian import SOUTH_INDIAN_CELLS, group_planets_by_rasi
from comparison.diff_engine import compare_charts
from engines.constants import PLANET_META, RASIS
from models.types import BirthDetails, ChartResult, VerificationStatus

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


def _draw_patrika_south_indian_grid(
    c,
    x: float,
    y: float,
    size: float,
    boxes: dict,
    center_label: str,
    font_reg: str,
    font_bold: str,
) -> None:
    from reportlab.lib import colors

    cell_size = size / 4.0
    c.setStrokeColor(colors.HexColor("#8A7300"))
    c.setLineWidth(1.2)
    c.setFillColor(colors.HexColor("#B89C14"))
    c.rect(x - 1.5, y - 1.5, size + 3.0, size + 3.0, fill=1, stroke=1)

    for row, col, r_idx in SOUTH_INDIAN_CELLS:
        cx = x + col * cell_size
        cy = y + (3 - row) * cell_size
        c.setFillColor(colors.HexColor("#FFF9C4"))
        c.setStrokeColor(colors.HexColor("#B89C14"))
        c.setLineWidth(0.8)
        c.rect(cx, cy, cell_size, cell_size, fill=1, stroke=1)

        items = boxes.get(r_idx, [])
        if items:
            c.setFillColor(colors.HexColor("#0B3D91"))
            c.setFont(font_bold, 8.2)
            # Wrap neatly up to 2 planets per line inside the cell
            lines = [" ".join(items[i : i + 2]) for i in range(0, len(items), 2)]
            ty = cy + cell_size - 12
            for ln in lines[:4]:
                c.drawString(cx + 4, ty, ln[:18])
                ty -= 10

    # Center 2x2 white box
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#B89C14"))
    c.setLineWidth(0.9)
    c.rect(x + cell_size, y + cell_size, cell_size * 2, cell_size * 2, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0B3D91"))
    c.setFont(font_bold, 11)
    c.drawCentredString(x + size / 2.0, y + size / 2.0 - 4, center_label)


def generate_patrika_pdf(birth: BirthDetails, chart: ChartResult, lang: str = "ta") -> bytes:
    """
    Generate a single-page Janma Patrika ("screenshot"-style) Unicode Tamil PDF
    matching the on-screen Patrika card and its verification banner.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_reg, font_bold = _register_tamil_fonts(pdfmetrics, TTFont)
    pdata = build_patrika_data(birth, chart)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4

    # Verification banner at top above the Patrika card
    if chart.verification_status == VerificationStatus.VERIFIED:
        b_bg, b_border, b_fg = "#ECFDF5", "#A7F3D0", "#065F46"
        b_txt = (
            f"{chart.system_label_ta}: Verified astronomical computation"
            if lang == "en"
            else f"{chart.system_label_ta}: சரிபார்க்கப்பட்ட கணக்கீடு"
        )
    elif chart.verification_status == VerificationStatus.MISSING_DEPENDENCY:
        b_bg, b_border, b_fg = "#FEF2F2", "#FECACA", "#991B1B"
        b_txt = (
            f"{chart.system_label_ta}: Calculation engine dependency missing."
            if lang == "en"
            else f"{chart.system_label_ta}: கணக்கீட்டுத் தொகுப்பு இல்லை."
        )
    else:
        b_bg, b_border, b_fg = "#FFFBEB", "#FDE68A", "#92400E"
        b_txt = (
            f"{chart.system_label_ta}: Āryabhaṭīya + Parahita Śakābda 444 Bīja active"
            if lang == "en"
            else f"{chart.system_label_ta}: ஆரியபட்டீயம் + பரஹித சகாப்தம் 444 பீஜ கணிப்பு"
        )

    c.setFillColor(colors.HexColor(b_bg))
    c.setStrokeColor(colors.HexColor(b_border))
    c.setLineWidth(1.0)
    c.roundRect(26, height - 48, width - 52, 22, 4, fill=1, stroke=1)
    c.setFillColor(colors.HexColor(b_fg))
    c.setFont(font_bold, 8.8)
    c.drawString(34, height - 40, b_txt[:96])

    # Double blue outer border
    card_x, card_y = 26, 26
    card_w, card_h = width - 52, height - 82
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#1B365D"))
    c.setLineWidth(1.8)
    c.rect(card_x, card_y, card_w, card_h, fill=1, stroke=1)

    c.setStrokeColor(colors.HexColor("#335C9C"))
    c.setLineWidth(0.9)
    c.rect(card_x + 3, card_y + 3, card_w - 6, card_h - 6, fill=0, stroke=1)

    # Header section
    y = card_y + card_h - 22
    c.setFillColor(colors.HexColor("#0B7A2A"))
    c.setFont(font_bold, 12.5)
    c.drawCentredString(width / 2.0, y, str(pdata["sys_title"]))
    y -= 15
    c.setFillColor(colors.HexColor("#B22222"))
    c.setFont(font_bold, 10.5)
    c.drawCentredString(width / 2.0, y, f"பிறப்பு ஜாதகம் : {birth.name}")
    y -= 13
    c.setFillColor(colors.HexColor("#0D2B6B"))
    c.setFont(font_reg, 8.5)
    c.drawCentredString(width / 2.0, y, f"{pdata['sys_sub']} · {pdata['status_pill']}")
    y -= 7
    c.setStrokeColor(colors.HexColor("#0D2B6B"))
    c.setLineWidth(1.1)
    c.line(card_x + 12, y, card_x + card_w - 12, y)

    # Sloka bar
    y -= 14
    c.setFillColor(colors.HexColor("#0B7A2A"))
    c.setFont(font_bold, 9.5)
    c.drawString(card_x + 14, y, "ஜெய் ஸ்ரீ")
    c.setFillColor(colors.HexColor("#0D2B6B"))
    c.setFont(font_reg, 7.3)
    c.drawRightString(
        card_x + card_w - 14,
        y,
        "ஜனனீ ஜன்ம ஸௌக்யானாம் வர்த்தனீ குலஸம்பதாம் | பதவீ பூர்வ புண்யானாம் லிக்யதே ஜன்ம பத்ரிகா.",
    )

    # 2-column Metadata Table
    y -= 16
    left_pairs = pdata["left_pairs"]
    right_pairs = pdata["right_pairs"]
    c1_k, c1_v = card_x + 14, card_x + 106
    c2_k, c2_v = width / 2.0 + 6, width / 2.0 + 104
    for (lk, lv), (rk, rv) in zip(left_pairs, right_pairs):  # type: ignore[arg-type]
        c.setFillColor(colors.HexColor("#111827"))
        c.setFont(font_reg, 8.3)
        c.drawString(c1_k, y, str(lk))
        c.drawString(c1_v - 8, y, ":")
        c.drawString(c2_k, y, str(rk))
        c.drawString(c2_v - 8, y, ":")

        c.setFillColor(colors.HexColor("#0B3D91"))
        c.setFont(font_bold, 8.3)
        c.drawString(c1_v, y, str(lv)[:26])
        c.drawString(c2_v, y, str(rv)[:28])
        y -= 13.5

    # Planetary table title
    y -= 6
    c.setFillColor(colors.HexColor("#0B3D91"))
    c.setFont(font_bold, 9.5)
    sys_short = "திருக்கணிதம்" if pdata["is_thiru"] else "வாக்கிய பஞ்சாங்கம்"
    c.drawCentredString(width / 2.0, y, f"துல்லியமான கிரக நிலைகள் ({sys_short})")

    # Green-bordered 7-column planetary table
    y -= 8
    tbl_x = card_x + 14
    tbl_w = card_w - 28
    col_widths = [52, 66, 94, 34, 68, 76, tbl_w - (52 + 66 + 94 + 34 + 68 + 76)]
    headers = ["கிரகம்", "பாகை", "நட்சத்திரம்", "பாதம்", "நட்-அதிபதி", "ராசி", "பாகை"]
    row_h = 15.5
    planet_rows = pdata["planet_rows"]
    total_rows = 1 + len(planet_rows)  # type: ignore[arg-type]
    tbl_h = total_rows * row_h

    # Header background
    c.setFillColor(colors.HexColor("#F6FBF6"))
    c.rect(tbl_x, y - row_h, tbl_w, row_h, fill=1, stroke=0)

    # Outer border
    c.setStrokeColor(colors.HexColor("#1F7A38"))
    c.setLineWidth(1.2)
    c.rect(tbl_x, y - tbl_h, tbl_w, tbl_h, fill=0, stroke=1)

    # Header bottom line & vertical dividers
    c.line(tbl_x, y - row_h, tbl_x + tbl_w, y - row_h)
    c.setStrokeColor(colors.HexColor("#C8DECB"))
    c.setLineWidth(0.7)
    vx = tbl_x
    for cw in col_widths[:-1]:
        vx += cw
        c.line(vx, y, vx, y - tbl_h)

    # Header text
    vx = tbl_x
    c.setFillColor(colors.HexColor("#B22222"))
    c.setFont(font_bold, 8.2)
    for idx, hdr in enumerate(headers):
        if idx == 3:
            c.drawCentredString(vx + col_widths[idx] / 2.0, y - 11, hdr)
        else:
            c.drawString(vx + 4, y - 11, hdr)
        vx += col_widths[idx]

    # Data rows
    ry = y - row_h
    for r_idx, row in enumerate(planet_rows):  # type: ignore[arg-type]
        if r_idx < len(planet_rows) - 1:  # type: ignore[arg-type]
            c.setStrokeColor(colors.HexColor("#E5EFE5"))
            c.setLineWidth(0.6)
            c.line(tbl_x, ry - row_h, tbl_x + tbl_w, ry - row_h)

        vals = [
            row["abbr"],
            row["deg_360"],
            row["nakshatra_ta"],
            row["pada"],
            row["nak_lord_ta"],
            row["rasi_ta"],
            row["deg_30"],
        ]
        vx = tbl_x
        c.setFillColor(colors.HexColor("#0B3D91"))
        for c_i, val in enumerate(vals):
            c.setFont(font_bold if c_i == 0 else font_reg, 8.0)
            if c_i == 3:
                c.drawCentredString(vx + col_widths[c_i] / 2.0, ry - 11, str(val))
            else:
                c.drawString(vx + 4, ry - 11, str(val))
            vx += col_widths[c_i]
        ry -= row_h

    # Side-by-side yellow Rasi & Navamsa grids
    grid_size = 200.0
    grid_y = ry - grid_size - 16
    if grid_y < card_y + 76:
        grid_size = max(160.0, ry - (card_y + 92))
        grid_y = ry - grid_size - 12

    gap = 28.0
    left_grid_x = width / 2.0 - grid_size - gap / 2.0
    right_grid_x = width / 2.0 + gap / 2.0
    _draw_patrika_south_indian_grid(
        c, left_grid_x, grid_y, grid_size, pdata["rasi_boxes"], "ராசி", font_reg, font_bold  # type: ignore[arg-type]
    )
    _draw_patrika_south_indian_grid(
        c, right_grid_x, grid_y, grid_size, pdata["navamsa_boxes"], "நவாம்சம்", font_reg, font_bold  # type: ignore[arg-type]
    )

    # Footer separator & 4 summary lines
    fy = grid_y - 12
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.8)
    c.line(card_x + 14, fy, card_x + card_w - 14, fy)
    fy -= 14

    footer_items = [
        ("கிரக வக்ர நிலை :", str(pdata["retro_text"])),
        ("பாவக மாற்றம் :", str(pdata["bhava_text"])),
        ("திசை இருப்பு :", str(pdata["dasa_bal_text"])),
        ("நடப்பு திசை புத்தி :", str(pdata["cur_maha_line"])),
    ]
    for lbl, val in footer_items:
        c.setFillColor(colors.HexColor("#111827"))
        c.setFont(font_bold, 8.2)
        c.drawString(card_x + 14, fy, lbl)
        c.setFillColor(colors.HexColor("#0B3D91"))
        c.setFont(font_bold, 8.2)
        c.drawString(card_x + 118, fy, val[:74])
        fy -= 13.5

    c.showPage()
    c.save()
    return buf.getvalue()

