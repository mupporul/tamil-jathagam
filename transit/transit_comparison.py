from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from transit.graha_drishti import _ord_en
from transit.transit_analysis import TransitAnalysisResult


@dataclass
class TransitComparisonRow:
    feature_key: str
    feature_ta: str
    feature_en: str
    thirukanitha_val: str
    vakya_val: str
    differs: bool
    note: str = ""


def _fmt_aspect(targets, asp_num: int, lagna_idx: Optional[int]) -> str:
    for t in targets:
        if t.aspect_number == asp_num:
            h_str = (
                f" ({((t.target_rasi_index - lagna_idx) % 12) + 1}-ம் பாவம்)"
                if lagna_idx is not None
                else ""
            )
            return f"{t.target_rasi_ta}{h_str}"
    return "—"


def compare_transit_analyses(
    thiru: TransitAnalysisResult,
    vakya: TransitAnalysisResult,
) -> List[TransitComparisonRow]:
    """
    Build the exact 10+ row side-by-side comparison table between
    Thirukanitha and Vakya Transit Saturn & Transit Jupiter aspects.
    Never forces both engines to agree.
    """
    rows: List[TransitComparisonRow] = []

    def _planet_str(st) -> str:
        p = st.position
        if not p or p.rasi_index is None:
            return "Unavailable"
        r_mark = " (வக்ரம்)" if p.retrograde else ""
        return f"{p.rasi_ta} {p.deg_dms}{r_mark} · ராசியிலிருந்து {st.house_from_janma_rasi or '—'}"

    t_sat = _planet_str(thiru.saturn)
    v_sat = _planet_str(vakya.saturn)
    rows.append(
        TransitComparisonRow(
            feature_key="transit_saturn_rasi",
            feature_ta="கோச்சார சனி ராசி",
            feature_en="Transit Saturn Rasi",
            thirukanitha_val=t_sat,
            vakya_val=v_sat,
            differs=(
                (thiru.saturn.position.rasi_index if thiru.saturn.position else None)
                != (vakya.saturn.position.rasi_index if vakya.saturn.position else None)
                or t_sat != v_sat
            ),
            note="Rasi differs"
            if (
                thiru.saturn.position
                and vakya.saturn.position
                and thiru.saturn.position.rasi_index != vakya.saturn.position.rasi_index
            )
            else "",
        )
    )

    t_jup = _planet_str(thiru.jupiter)
    v_jup = _planet_str(vakya.jupiter)
    rows.append(
        TransitComparisonRow(
            feature_key="transit_jupiter_rasi",
            feature_ta="கோச்சார குரு ராசி",
            feature_en="Transit Jupiter Rasi",
            thirukanitha_val=t_jup,
            vakya_val=v_jup,
            differs=(
                (thiru.jupiter.position.rasi_index if thiru.jupiter.position else None)
                != (vakya.jupiter.position.rasi_index if vakya.jupiter.position else None)
                or t_jup != v_jup
            ),
            note="Rasi differs"
            if (
                thiru.jupiter.position
                and vakya.jupiter.position
                and thiru.jupiter.position.rasi_index != vakya.jupiter.position.rasi_index
            )
            else "",
        )
    )

    for asp in (3, 7, 10):
        tv = _fmt_aspect(thiru.saturn_targets, asp, thiru.natal_lagna_rasi_index)
        vv = _fmt_aspect(vakya.saturn_targets, asp, vakya.natal_lagna_rasi_index)
        rows.append(
            TransitComparisonRow(
                feature_key=f"saturn_aspect_{asp}",
                feature_ta=f"சனி {asp}-ம் பார்வை",
                feature_en=f"Saturn {_ord_en(asp)} aspect",
                thirukanitha_val=tv,
                vakya_val=vv,
                differs=(tv != vv),
            )
        )

    for asp in (5, 7, 9):
        tv = _fmt_aspect(thiru.jupiter_targets, asp, thiru.natal_lagna_rasi_index)
        vv = _fmt_aspect(vakya.jupiter_targets, asp, vakya.natal_lagna_rasi_index)
        rows.append(
            TransitComparisonRow(
                feature_key=f"jupiter_aspect_{asp}",
                feature_ta=f"குரு {asp}-ம் பார்வை",
                feature_en=f"Jupiter {_ord_en(asp)} aspect",
                thirukanitha_val=tv,
                vakya_val=vv,
                differs=(tv != vv),
            )
        )

    t_houses = ", ".join(
        f"{c.house_from_lagna or '—'} ({c.rasi_ta})" for c in thiru.combined_impacts
    ) or "—"
    v_houses = ", ".join(
        f"{c.house_from_lagna or '—'} ({c.rasi_ta})" for c in vakya.combined_impacts
    ) or "—"
    rows.append(
        TransitComparisonRow(
            feature_key="affected_natal_houses",
            feature_ta="பார்வை பெறும் ஜென்ம பாவங்கள்",
            feature_en="Affected natal houses",
            thirukanitha_val=t_houses,
            vakya_val=v_houses,
            differs=(t_houses != v_houses),
        )
    )

    def _planets_summary(a: TransitAnalysisResult) -> str:
        parts: List[str] = []
        for p in a.saturn_planet_aspects:
            parts.append(f"{p.natal_planet_ta}(சனி-{p.aspect_number})")
        for p in a.jupiter_planet_aspects:
            parts.append(f"{p.natal_planet_ta}(குரு-{p.aspect_number})")
        return ", ".join(parts) if parts else "இல்லை (None)"

    t_pl = _planets_summary(thiru)
    v_pl = _planets_summary(vakya)
    rows.append(
        TransitComparisonRow(
            feature_key="affected_natal_planets",
            feature_ta="பார்வை பெறும் ஜென்ம கிரகங்கள்",
            feature_en="Affected natal planets",
            thirukanitha_val=t_pl,
            vakya_val=v_pl,
            differs=(t_pl != v_pl),
        )
    )

    return rows
