from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from engines.constants import BHAVA_NAMES, PLANET_META, RASIS
from models.types import ChartResult, SystemType, VerificationStatus
from transit.graha_drishti import (
    DEFAULT_PARASHARI_CONVENTIONS,
    AspectConvention,
    AspectTarget,
    compute_aspect_targets,
    house_count_from_anchor,
)
from transit.transit_saturn import TransitPlanetState


@dataclass
class HouseAspectImpact:
    transit_planet_key: str
    transit_planet_ta: str
    transit_planet_en: str
    aspect_number: int
    target_rasi_index: int
    target_rasi_ta: str
    target_rasi_en: str
    house_from_lagna: Optional[int]
    bhava_name_ta: str
    bhava_name_en: str
    house_from_janma_rasi: Optional[int]
    hits_janma_lagna: bool
    hits_janma_rasi: bool


@dataclass
class PlanetAspectImpact:
    transit_planet_key: str
    transit_planet_ta: str
    transit_planet_en: str
    aspect_number: int
    target_rasi_index: int
    target_rasi_ta: str
    target_rasi_en: str
    natal_planet_key: str
    natal_planet_ta: str
    natal_planet_en: str
    natal_planet_abbr: str
    natal_house_from_lagna: Optional[int]


@dataclass
class CombinedRasiImpact:
    rasi_index: int
    rasi_ta: str
    rasi_en: str
    house_from_lagna: Optional[int]
    saturn_aspects: List[int] = field(default_factory=list)
    jupiter_aspects: List[int] = field(default_factory=list)
    natal_planets_ta: List[str] = field(default_factory=list)
    hits_janma_lagna: bool = False
    hits_janma_rasi: bool = False


@dataclass
class TransitAnalysisResult:
    system: SystemType
    verification_status: VerificationStatus
    convention: AspectConvention
    natal_lagna_rasi_index: Optional[int]
    natal_moon_rasi_index: Optional[int]
    saturn: TransitPlanetState
    jupiter: TransitPlanetState
    saturn_targets: List[AspectTarget] = field(default_factory=list)
    jupiter_targets: List[AspectTarget] = field(default_factory=list)
    saturn_house_aspects: List[HouseAspectImpact] = field(default_factory=list)
    jupiter_house_aspects: List[HouseAspectImpact] = field(default_factory=list)
    saturn_planet_aspects: List[PlanetAspectImpact] = field(default_factory=list)
    jupiter_planet_aspects: List[PlanetAspectImpact] = field(default_factory=list)
    combined_impacts: List[CombinedRasiImpact] = field(default_factory=list)


@dataclass(frozen=True)
class GocharaInterpretationConfig:
    saturn_favorable_from_rasi: tuple[int, ...] = (3, 6, 11)
    jupiter_favorable_from_rasi: tuple[int, ...] = (2, 5, 7, 9, 11)
    flag_sade_sati_phases: bool = True


def analyze_transits_against_natal(
    natal_chart: ChartResult,
    saturn_transit: TransitPlanetState,
    jupiter_transit: TransitPlanetState,
    convention: Optional[AspectConvention] = None,
) -> TransitAnalysisResult:
    """
    Strictly separates transit positions from natal positions and analyzes:
    - Transit Saturn (3, 7, 10) & Transit Jupiter (5, 7, 9) Graha Drishti
    - Distinct impacts on Natal Houses (Bhavas) vs Natal Planets
    - Joint impacts when both Saturn and Jupiter aspect the same Rasi
    """
    conv = convention or DEFAULT_PARASHARI_CONVENTIONS["parashari_standard"]

    natal_lagna = natal_chart.planets.get("lagna")
    natal_moon = natal_chart.planets.get("moon")
    lagna_idx = natal_lagna.rasi_index if natal_lagna else None
    moon_idx = natal_moon.rasi_index if natal_moon else None

    sat_targets: List[AspectTarget] = []
    if saturn_transit.position and saturn_transit.position.rasi_index is not None:
        sat_targets = compute_aspect_targets("saturn", saturn_transit.position.rasi_index, conv)

    jup_targets: List[AspectTarget] = []
    if jupiter_transit.position and jupiter_transit.position.rasi_index is not None:
        jup_targets = compute_aspect_targets("jupiter", jupiter_transit.position.rasi_index, conv)

    def _map_house_and_planet_impacts(
        targets: List[AspectTarget],
    ) -> tuple[List[HouseAspectImpact], List[PlanetAspectImpact]]:
        h_impacts: List[HouseAspectImpact] = []
        p_impacts: List[PlanetAspectImpact] = []

        for t in targets:
            h_lagna = (
                house_count_from_anchor(t.target_rasi_index, lagna_idx)
                if lagna_idx is not None
                else None
            )
            h_moon = (
                house_count_from_anchor(t.target_rasi_index, moon_idx)
                if moon_idx is not None
                else None
            )
            if h_lagna is not None:
                b_ta, b_en = BHAVA_NAMES[h_lagna - 1]
            else:
                b_ta, b_en = "—", "—"

            h_impacts.append(
                HouseAspectImpact(
                    transit_planet_key=t.planet_key,
                    transit_planet_ta=t.planet_ta,
                    transit_planet_en=t.planet_en,
                    aspect_number=t.aspect_number,
                    target_rasi_index=t.target_rasi_index,
                    target_rasi_ta=t.target_rasi_ta,
                    target_rasi_en=t.target_rasi_en,
                    house_from_lagna=h_lagna,
                    bhava_name_ta=b_ta,
                    bhava_name_en=b_en,
                    house_from_janma_rasi=h_moon,
                    hits_janma_lagna=(lagna_idx == t.target_rasi_index),
                    hits_janma_rasi=(moon_idx == t.target_rasi_index),
                )
            )

            # Separate check: natal planets occupying target_rasi_index (excluding lagna cusp)
            for p_key, _ta, _en, _abbr in PLANET_META:
                if p_key == "lagna":
                    continue
                npos = natal_chart.planets.get(p_key)
                if npos and npos.rasi_index == t.target_rasi_index:
                    np_h = (
                        house_count_from_anchor(npos.rasi_index, lagna_idx)
                        if lagna_idx is not None
                        else None
                    )
                    p_impacts.append(
                        PlanetAspectImpact(
                            transit_planet_key=t.planet_key,
                            transit_planet_ta=t.planet_ta,
                            transit_planet_en=t.planet_en,
                            aspect_number=t.aspect_number,
                            target_rasi_index=t.target_rasi_index,
                            target_rasi_ta=t.target_rasi_ta,
                            target_rasi_en=t.target_rasi_en,
                            natal_planet_key=p_key,
                            natal_planet_ta=npos.name_ta,
                            natal_planet_en=npos.name_en,
                            natal_planet_abbr=npos.abbr_ta,
                            natal_house_from_lagna=np_h,
                        )
                    )
        return h_impacts, p_impacts

    sat_h, sat_p = _map_house_and_planet_impacts(sat_targets)
    jup_h, jup_p = _map_house_and_planet_impacts(jup_targets)

    # Combined 12-Rasi impact map
    sat_by_rasi: Dict[int, List[int]] = {}
    for t in sat_targets:
        sat_by_rasi.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    jup_by_rasi: Dict[int, List[int]] = {}
    for t in jup_targets:
        jup_by_rasi.setdefault(t.target_rasi_index, []).append(t.aspect_number)

    combined: List[CombinedRasiImpact] = []
    for r_idx in sorted(set(sat_by_rasi.keys()) | set(jup_by_rasi.keys())):
        r_ta, r_en = RASIS[r_idx]
        h_l = house_count_from_anchor(r_idx, lagna_idx) if lagna_idx is not None else None
        n_planets = [
            natal_chart.planets[k].name_ta
            for k, _, _, _ in PLANET_META
            if k != "lagna" and k in natal_chart.planets and natal_chart.planets[k].rasi_index == r_idx
        ]
        combined.append(
            CombinedRasiImpact(
                rasi_index=r_idx,
                rasi_ta=r_ta,
                rasi_en=r_en,
                house_from_lagna=h_l,
                saturn_aspects=sat_by_rasi.get(r_idx, []),
                jupiter_aspects=jup_by_rasi.get(r_idx, []),
                natal_planets_ta=n_planets,
                hits_janma_lagna=(lagna_idx == r_idx),
                hits_janma_rasi=(moon_idx == r_idx),
            )
        )

    # Combined status preserves strict partial/missing flags if either natal or transit is unverified
    overall_status = natal_chart.verification_status
    for st_obj in (saturn_transit, jupiter_transit):
        if st_obj.verification_status != VerificationStatus.VERIFIED:
            overall_status = st_obj.verification_status
            break

    return TransitAnalysisResult(
        system=natal_chart.system,
        verification_status=overall_status,
        convention=conv,
        natal_lagna_rasi_index=lagna_idx,
        natal_moon_rasi_index=moon_idx,
        saturn=saturn_transit,
        jupiter=jupiter_transit,
        saturn_targets=sat_targets,
        jupiter_targets=jup_targets,
        saturn_house_aspects=sat_h,
        jupiter_house_aspects=jup_h,
        saturn_planet_aspects=sat_p,
        jupiter_planet_aspects=jup_p,
        combined_impacts=combined,
    )


def generate_tamil_interpretation(
    analysis: TransitAnalysisResult,
    config: Optional[GocharaInterpretationConfig] = None,
) -> List[Dict[str, str]]:
    """
    Traditional Tamil Gochara + Parashari Graha Drishti interpretation summary.
    Explicitly separates mathematical facts from interpretive traditional guidelines,
    and avoids unsupported predictions.
    """
    cfg = config or GocharaInterpretationConfig()
    items: List[Dict[str, str]] = []

    # 1. Transit Saturn from Janma Rasi
    s_pos = analysis.saturn.position
    s_hr = analysis.saturn.house_from_janma_rasi
    if s_pos and s_pos.rasi_ta and s_hr is not None:
        sat_context_ta = "சாதாரண சனி கோச்சார நிலை."
        sat_context_en = "Standard transit Saturn placement from Janma Rasi."
        if cfg.flag_sade_sati_phases:
            if s_hr in (12, 1, 2):
                phase = {12: "விரய சனி (ஏழரை ஆரம்பம்)", 1: "ஜென்ம சனி", 2: "பாத சனி (ஏழரை நிறைவு)"}[s_hr]
                sat_context_ta = f"பாரம்பரிய கோச்சார விதிப்படி இது {phase} நிலையாகக் கருதப்படுகிறது."
                sat_context_en = f"Traditional Gochara counts house {s_hr} from Moon as Sade Sati phase."
            elif s_hr == 4:
                sat_context_ta = "ஜென்ம ராசிக்கு 4-ல் சனி — அர்த்தாஷ்டம சனி கோச்சார நிலை."
                sat_context_en = "4th from Janma Rasi — Ardhashtama Sani Gochara placement."
            elif s_hr == 8:
                sat_context_ta = "ஜென்ம ராசிக்கு 8-ல் சனி — அஷ்டம சனி கோச்சார நிலை."
                sat_context_en = "8th from Janma Rasi — Ashtama Sani Gochara placement."
            elif s_hr in cfg.saturn_favorable_from_rasi:
                sat_context_ta = f"ஜென்ம ராசிக்கு {s_hr}-ம் இடம் பாரம்பரிய கோச்சாரத்தில் அனுகூல சஞ்சாரமாகக் குறிக்கப்படுகிறது."
                sat_context_en = f"House {s_hr} from Moon is noted as favorable Gochara placement."

        retro_txt = " (வக்ரம் / Retrograde)" if s_pos.retrograde else " (நேர் கதி / Direct)"
        items.append(
            {
                "q_ta": "1. கோ சனி ஜென்ம ராசியிலிருந்து எத்தனையாவது இடத்தில் இருக்கிறார்?",
                "q_en": "1. Which house from Janma Rasi is Transit Saturn occupying?",
                "fact_ta": f"கோச்சார சனி {s_pos.rasi_ta} ராசியில் ({s_pos.deg_dms}{retro_txt}) — ஜென்ம ராசியிலிருந்து {s_hr}-ம் இடத்திலும், லக்னத்திலிருந்து {analysis.saturn.house_from_janma_lagna or '—'}-ம் இடத்திலும் உள்ளார்.",
                "fact_en": f"Transit Saturn is in {s_pos.rasi_en} ({s_pos.deg_dms}), {s_hr}th from Janma Rasi and {analysis.saturn.house_from_janma_lagna or '—'}th from Lagna.",
                "guideline_ta": sat_context_ta,
                "guideline_en": sat_context_en,
            }
        )

    # 2. Which houses/rasis Saturn aspects
    if analysis.saturn_house_aspects:
        targets_ta = ", ".join(
            f"{h.aspect_number}-ம் பார்வை → {h.target_rasi_ta} ({h.house_from_lagna or '—'}-ம் பாவம்)"
            for h in analysis.saturn_house_aspects
        )
        targets_en = ", ".join(
            f"{h.aspect_number}th → {h.target_rasi_en} (House {h.house_from_lagna or '—'})"
            for h in analysis.saturn_house_aspects
        )
        items.append(
            {
                "q_ta": "2. சனி எந்தெந்த இடங்களைப் பார்க்கிறார்?",
                "q_en": "2. Which Rasis and natal houses does Saturn aspect?",
                "fact_ta": targets_ta,
                "fact_en": targets_en,
                "guideline_ta": "பாராசர கிரக திருஷ்டி விதிப்படி சனி தான் நின்ற ராசியிலிருந்து 3, 7, 10-ம் இடங்களைப் பார்க்கிறார் (நிற்கும் ராசியை 1-ஆக எண்ணி).",
                "guideline_en": "Per Parashari Graha Drishti, Saturn casts full aspects on the 3rd, 7th, and 10th signs counted inclusively.",
            }
        )

    # 3. Transit Jupiter from Janma Rasi
    j_pos = analysis.jupiter.position
    j_hr = analysis.jupiter.house_from_janma_rasi
    if j_pos and j_pos.rasi_ta and j_hr is not None:
        is_fav = j_hr in cfg.jupiter_favorable_from_rasi
        j_guide_ta = (
            f"ஜென்ம ராசிக்கு {j_hr}-ம் இடத்தில் குரு — பாரம்பரிய குரு பலம் உள்ள இடங்களில் ஒன்றாகக் கருதப்படுகிறது."
            if is_fav
            else f"ஜென்ம ராசிக்கு {j_hr}-ம் இடத்தில் குரு — குரு சஞ்சாரம் & பார்வை பலன்கள் இணைந்து பார்க்கப்பட வேண்டும்."
        )
        j_guide_en = (
            f"House {j_hr} from Moon is traditionally listed among Guru Bala placements (2, 5, 7, 9, 11)."
            if is_fav
            else f"House {j_hr} from Moon; consider Jupiter's 5/7/9 aspect houses alongside natal strength."
        )
        j_retro = " (வக்ரம் / Retrograde)" if j_pos.retrograde else " (நேர் கதி / Direct)"
        items.append(
            {
                "q_ta": "3. கோ குரு எத்தனையாவது இடத்தில் இருக்கிறார்?",
                "q_en": "3. Which house from Janma Rasi is Transit Jupiter occupying?",
                "fact_ta": f"கோச்சார குரு {j_pos.rasi_ta} ராசியில் ({j_pos.deg_dms}{j_retro}) — ஜென்ம ராசியிலிருந்து {j_hr}-ம் இடத்திலும், லக்னத்திலிருந்து {analysis.jupiter.house_from_janma_lagna or '—'}-ம் இடத்திலும் உள்ளார்.",
                "fact_en": f"Transit Jupiter is in {j_pos.rasi_en} ({j_pos.deg_dms}), {j_hr}th from Janma Rasi and {analysis.jupiter.house_from_janma_lagna or '—'}th from Lagna.",
                "guideline_ta": j_guide_ta,
                "guideline_en": j_guide_en,
            }
        )

    # 4. Which houses/rasis Jupiter aspects
    if analysis.jupiter_house_aspects:
        j_targets_ta = ", ".join(
            f"{h.aspect_number}-ம் பார்வை → {h.target_rasi_ta} ({h.house_from_lagna or '—'}-ம் பாவம்)"
            for h in analysis.jupiter_house_aspects
        )
        j_targets_en = ", ".join(
            f"{h.aspect_number}th → {h.target_rasi_en} (House {h.house_from_lagna or '—'})"
            for h in analysis.jupiter_house_aspects
        )
        items.append(
            {
                "q_ta": "4. குரு எந்தெந்த இடங்களைப் பார்க்கிறார்?",
                "q_en": "4. Which Rasis and natal houses does Jupiter aspect?",
                "fact_ta": j_targets_ta,
                "fact_en": j_targets_en,
                "guideline_ta": "குரு பார்வை (5, 7, 9) சுப திருஷ்டியாகக் கருதப்பட்டு, அந்தந்த பாவ விஷயங்களில் வளர்ச்சி மற்றும் பாதுகாப்பைத் தூண்டும் விதியாகப் பார்க்கப்படுகிறது.",
                "guideline_en": "Jupiter's 5th, 7th, and 9th Graha Drishti are traditionally considered benefic stabilizing aspects.",
            }
        )

    # 5. Which natal planets receive aspects
    sat_p_str = (
        ", ".join(f"{p.natal_planet_ta} ({p.target_rasi_ta}, சனி-{p.aspect_number})" for p in analysis.saturn_planet_aspects)
        or "இல்லை"
    )
    jup_p_str = (
        ", ".join(f"{p.natal_planet_ta} ({p.target_rasi_ta}, குரு-{p.aspect_number})" for p in analysis.jupiter_planet_aspects)
        or "இல்லை"
    )
    items.append(
        {
            "q_ta": "5. எந்த ஜென்ம கிரகங்களுக்கு பார்வை கிடைக்கிறது?",
            "q_en": "5. Which natal planets receive transit aspects?",
            "fact_ta": f"சனி பார்வை பெறும் ஜென்ம கிரகங்கள்: {sat_p_str} | குரு பார்வை பெறும் ஜென்ம கிரகங்கள்: {jup_p_str}",
            "fact_en": (
                "Saturn aspects natal: "
                + (", ".join(f"{p.natal_planet_en} ({p.aspect_number}th)" for p in analysis.saturn_planet_aspects) or "None")
                + " | Jupiter aspects natal: "
                + (", ".join(f"{p.natal_planet_en} ({p.aspect_number}th)" for p in analysis.jupiter_planet_aspects) or "None")
            ),
            "guideline_ta": "ஜென்ம கிரகம் நிற்கும் ராசி கோச்சார பார்வையைப் பெறும்போது, நடப்பு தசா-புத்தியோடு இணைத்துப் பலன் ஆராயப்பட வேண்டும்.",
            "guideline_en": "Aspects on natal planets should be evaluated alongside the native's running Dasa and Bhukti.",
        }
    )

    # 6. Which natal bhavas receive aspects (including combined)
    dual_notes_ta: List[str] = []
    for c in analysis.combined_impacts:
        tag = ""
        if c.saturn_aspects and c.jupiter_aspects:
            tag = f" [இரு பார்வை: சனி({','.join(map(str, c.saturn_aspects))}) + குரு({','.join(map(str, c.jupiter_aspects))})]"
        elif c.saturn_aspects:
            tag = f" [சனி({','.join(map(str, c.saturn_aspects))})]"
        elif c.jupiter_aspects:
            tag = f" [குரு({','.join(map(str, c.jupiter_aspects))})]"
        h_lbl = f"{c.house_from_lagna}-ம் பாவம்" if c.house_from_lagna is not None else "—"
        dual_notes_ta.append(f"{h_lbl} ({c.rasi_ta}){tag}")

    items.append(
        {
            "q_ta": "6. எந்த பாவங்களுக்கு பார்வை கிடைக்கிறது?",
            "q_en": "6. Which natal houses (Bhavas) receive transit aspects?",
            "fact_ta": "; ".join(dual_notes_ta) if dual_notes_ta else "பார்வை எதுவும் தேர்ந்தெடுக்கப்படவில்லை",
            "fact_en": "; ".join(
                f"House {c.house_from_lagna or '—'} ({c.rasi_en})"
                for c in analysis.combined_impacts
            )
            or "None",
            "guideline_ta": "இரண்டு கோச்சார கிரகங்களும் ஒரே பாவத்தைப் பார்க்கும்போது (Double Transit / இரு பார்வை), அந்த பாவம் சார்ந்த நிகழ்வுகள் முக்கியத்துவம் பெறும் என்பது பாரம்பரிய விதி.",
            "guideline_en": "When both Saturn and Jupiter simultaneously aspect the same Bhava, traditional Jyotisha highlights heightened activation of that house's significations.",
        }
    )

    return items
