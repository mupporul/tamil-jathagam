from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from engines.constants import PLANET_META
from models.types import ChartResult


@dataclass
class ComparisonRow:
    field_key: str
    label_ta: str
    label_en: str
    thirukanitha_val: str
    vakya_val: str
    delta_deg_str: str
    has_difference: bool
    highlight_note: str = ""


def _shortest_angular_diff(deg_a: float, deg_b: float) -> float:
    raw = (deg_b - deg_a + 180.0) % 360.0 - 180.0
    return raw


def _format_delta(deg_delta: float) -> str:
    sign = "+" if deg_delta >= 0 else "-"
    abs_val = abs(deg_delta)
    d = int(abs_val)
    rem_m = (abs_val - d) * 60.0
    m = int(rem_m)
    s = int(round((rem_m - m) * 60.0))
    if s == 60:
        s = 0
        m += 1
    if m == 60:
        m = 0
        d += 1
    return f"{sign}{d}° {m:02d}′ {s:02d}″"


def compare_charts(thiru: ChartResult, vakya: ChartResult) -> List[ComparisonRow]:
    """
    Compare Thirukanitha and Vakya charts side by side using identical birth details.
    Never reconciles or hides differences.
    """
    rows: List[ComparisonRow] = []

    # 1. Moon Rasi & Nakshatra / Pada
    t_moon = thiru.planets.get("moon")
    v_moon = vakya.planets.get("moon")
    if t_moon and v_moon:
        rows.append(
            ComparisonRow(
                field_key="rasi",
                label_ta="ராசி",
                label_en="Rasi (Moon Sign)",
                thirukanitha_val=t_moon.rasi_ta,
                vakya_val=v_moon.rasi_ta,
                delta_deg_str="—",
                has_difference=t_moon.rasi_index != v_moon.rasi_index,
                highlight_note="Rasi differs!" if t_moon.rasi_index != v_moon.rasi_index else "",
            )
        )
        rows.append(
            ComparisonRow(
                field_key="nakshatra",
                label_ta="நட்சத்திரம்",
                label_en="Nakshatra",
                thirukanitha_val=t_moon.nakshatra_ta,
                vakya_val=v_moon.nakshatra_ta,
                delta_deg_str="—",
                has_difference=t_moon.nakshatra_index != v_moon.nakshatra_index,
                highlight_note="Nakshatra differs!" if t_moon.nakshatra_index != v_moon.nakshatra_index else "",
            )
        )
        rows.append(
            ComparisonRow(
                field_key="pada",
                label_ta="பாதம்",
                label_en="Nakshatra Pada",
                thirukanitha_val=str(t_moon.pada or "—"),
                vakya_val=str(v_moon.pada or "—"),
                delta_deg_str="—",
                has_difference=t_moon.pada != v_moon.pada,
                highlight_note="Pada differs!" if t_moon.pada != v_moon.pada else "",
            )
        )

    # 2. Lagna & All 9 Planets
    for key, p_ta, p_en, _abbr in PLANET_META:
        tp = thiru.planets.get(key)
        vp = vakya.planets.get(key)
        t_str = f"{tp.rasi_ta} {tp.deg_dms}" if tp and tp.longitude_deg is not None else (tp.rasi_ta if tp else "—")
        v_str = f"{vp.rasi_ta} {vp.deg_dms}" if vp and vp.longitude_deg is not None else (vp.rasi_ta if vp else "—")

        if tp and vp and tp.longitude_deg is not None and vp.longitude_deg is not None:
            diff_deg = _shortest_angular_diff(tp.longitude_deg, vp.longitude_deg)
            delta_str = _format_delta(diff_deg)
            has_diff = abs(diff_deg) > (1.0 / 3600.0)
            note = "Rasi differs!" if tp.rasi_index != vp.rasi_index else ""
        else:
            delta_str = "Unverified / Missing"
            has_diff = True
            note = "Verification required"

        rows.append(
            ComparisonRow(
                field_key=key,
                label_ta=p_ta,
                label_en=f"{p_en} position",
                thirukanitha_val=t_str,
                vakya_val=v_str,
                delta_deg_str=delta_str,
                has_difference=has_diff,
                highlight_note=note,
            )
        )

    if "mandi" in thiru.planets or "mandi" in vakya.planets:
        key, p_ta, p_en, _abbr = ("mandi", "மாந்தி", "Mandi (Gulika)", "மா")
        tp = thiru.planets.get(key)
        vp = vakya.planets.get(key)
        t_str = f"{tp.rasi_ta} {tp.deg_dms}" if tp and tp.longitude_deg is not None else (tp.rasi_ta if tp else "—")
        v_str = f"{vp.rasi_ta} {vp.deg_dms}" if vp and vp.longitude_deg is not None else (vp.rasi_ta if vp else "—")
        if tp and vp and tp.longitude_deg is not None and vp.longitude_deg is not None:
            diff_deg = _shortest_angular_diff(tp.longitude_deg, vp.longitude_deg)
            delta_str = _format_delta(diff_deg)
            has_diff = abs(diff_deg) > (1.0 / 3600.0)
            note = "Rasi differs!" if tp.rasi_index != vp.rasi_index else ""
        else:
            delta_str = "Unverified / Missing"
            has_diff = True
            note = "Verification required"
        rows.append(
            ComparisonRow(
                field_key=key,
                label_ta=p_ta,
                label_en=f"{p_en} position",
                thirukanitha_val=t_str,
                vakya_val=v_str,
                delta_deg_str=delta_str,
                has_difference=has_diff,
                highlight_note=note,
            )
        )

    # 3. Dasa Starting Balance
    t_bal = thiru.dasa.balance_text_ta if thiru.dasa else "—"
    v_bal = vakya.dasa.balance_text_ta if vakya.dasa else "—"
    rows.append(
        ComparisonRow(
            field_key="dasa_balance",
            label_ta="தசை இருப்பு",
            label_en="Dasa Starting Balance",
            thirukanitha_val=t_bal,
            vakya_val=v_bal,
            delta_deg_str="—",
            has_difference=(t_bal != v_bal),
            highlight_note="Dasa balance differs!" if t_bal != v_bal else "",
        )
    )

    return rows
