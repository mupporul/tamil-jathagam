from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from engines.constants import RASIS

EXPLANATION_GRAHA_VS_RASI_DRISHTI = (
    "Parashari Graha Drishti counts houses clockwise from the planet's occupied Rasi "
    "(inclusive of the occupied sign as 1). It is strictly distinct from Jaimini Rasi Drishti "
    "(which pairs Chara/Sthira/Ubhaya signs regardless of planetary occupancy)."
)


@dataclass(frozen=True)
class AspectConvention:
    name: str
    name_ta: str
    saturn_aspects: Tuple[int, ...] = (3, 7, 10)
    jupiter_aspects: Tuple[int, ...] = (5, 7, 9)
    include_occupied_house_note: bool = True
    description_en: str = EXPLANATION_GRAHA_VS_RASI_DRISHTI
    description_ta: str = (
        "பாராசர கிரக திருஷ்டி விதி: கிரகம் நிற்கும் ராசியை 1-ஆக எண்ணி "
        "சனிக்கு 3, 7, 10-ம் இடங்களும், குருவுக்கு 5, 7, 9-ம் இடங்களும் பார்வையாகும்."
    )


DEFAULT_PARASHARI_CONVENTIONS: Dict[str, AspectConvention] = {
    "parashari_standard": AspectConvention(
        name="Parashari Standard Graha Drishti (Full Special Aspects)",
        name_ta="பாராசர கிரக திருஷ்டி (முழு விசேஷ பார்வை)",
        saturn_aspects=(3, 7, 10),
        jupiter_aspects=(5, 7, 9),
    ),
    "seventh_only": AspectConvention(
        name="Common 7th-House Opposition Aspect Only",
        name_ta="சம சப்தம (7-ம்) பார்வை மட்டும்",
        saturn_aspects=(7,),
        jupiter_aspects=(7,),
    ),
}


@dataclass(frozen=True)
class AspectTarget:
    planet_key: str  # "saturn" | "jupiter"
    planet_ta: str
    planet_en: str
    source_rasi_index: int
    aspect_number: int  # 3, 7, 10 or 5, 7, 9
    target_rasi_index: int
    target_rasi_ta: str
    target_rasi_en: str
    symbol: str
    label_ta: str
    label_en: str


def house_count_from_anchor(target_rasi_index: int, anchor_rasi_index: int) -> int:
    """Count clockwise 1..12 inclusive of anchor_rasi_index as house 1."""
    return ((target_rasi_index - anchor_rasi_index) % 12) + 1


def _ord_en(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}" + {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def compute_aspect_targets(
    planet_key: str,
    source_rasi_index: int,
    convention: AspectConvention | None = None,
) -> List[AspectTarget]:
    """
    Compute Parashari Graha Drishti receiving Rasis for transit Saturn or Jupiter.
    Counts occupied Rasi as 1st, so 3rd aspect = (source + 2) % 12, etc.
    """
    conv = convention or DEFAULT_PARASHARI_CONVENTIONS["parashari_standard"]
    if planet_key == "saturn":
        aspects = conv.saturn_aspects
        p_ta, p_en, sym_prefix = "சனி", "Saturn", "♄"
    elif planet_key == "jupiter":
        aspects = conv.jupiter_aspects
        p_ta, p_en, sym_prefix = "குரு", "Jupiter", "♃"
    else:
        raise ValueError(f"Unsupported Graha Drishti transit planet: {planet_key}")

    targets: List[AspectTarget] = []
    for asp in aspects:
        tgt_idx = (source_rasi_index + asp - 1) % 12
        r_ta, r_en = RASIS[tgt_idx]
        targets.append(
            AspectTarget(
                planet_key=planet_key,
                planet_ta=p_ta,
                planet_en=p_en,
                source_rasi_index=source_rasi_index,
                aspect_number=asp,
                target_rasi_index=tgt_idx,
                target_rasi_ta=r_ta,
                target_rasi_en=r_en,
                symbol=f"{sym_prefix}{asp}",
                label_ta=f"{p_ta} {asp}-ம் பார்வை",
                label_en=f"{p_en} {_ord_en(asp)} Aspect",
            )
        )
    return targets
