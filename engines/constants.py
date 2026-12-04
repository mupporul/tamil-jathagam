from __future__ import annotations

from typing import Dict, List, Tuple

RASIS: List[Tuple[str, str]] = [
    ("மேஷம்", "Mesham (Aries)"),
    ("ரிஷபம்", "Rishabam (Taurus)"),
    ("மிதுனம்", "Mithunam (Gemini)"),
    ("கடகம்", "Kadagam (Cancer)"),
    ("சிம்மம்", "Simmam (Leo)"),
    ("கன்னி", "Kanni (Virgo)"),
    ("துலாம்", "Thulam (Libra)"),
    ("விருச்சிகம்", "Viruchigam (Scorpio)"),
    ("தனுசு", "Dhanusu (Sagittarius)"),
    ("மகரம்", "Makaram (Capricorn)"),
    ("கும்பம்", "Kumbam (Aquarius)"),
    ("மீனம்", "Meenam (Pisces)"),
]

NAKSHATRAS: List[Tuple[str, str, str]] = [
    ("அஸ்வினி", "Ashwini", "ketu"),
    ("பரணி", "Bharani", "venus"),
    ("கார்த்திகை", "Krittika", "sun"),
    ("ரோகிணி", "Rohini", "moon"),
    ("மிருகசீரிஷம்", "Mrigashirsha", "mars"),
    ("திருவாதிரை", "Thiruvathirai", "rahu"),
    ("புனர்பூசம்", "Punarvasu", "jupiter"),
    ("பூசம்", "Pushya", "saturn"),
    ("ஆயில்யம்", "Ashlesha", "mercury"),
    ("மகம்", "Magha", "ketu"),
    ("பூரம்", "Purva Phalguni", "venus"),
    ("உத்திரம்", "Uttara Phalguni", "sun"),
    ("ஹஸ்தம்", "Hasta", "moon"),
    ("சித்திரை", "Chitra", "mars"),
    ("சுவாதி", "Swati", "rahu"),
    ("விசாகம்", "Vishakha", "jupiter"),
    ("அனுஷம்", "Anuradha", "saturn"),
    ("கேட்டை", "Jyeshtha", "mercury"),
    ("மூலம்", "Mula", "ketu"),
    ("பூராடம்", "Purva Ashadha", "venus"),
    ("உத்திராடம்", "Uttara Ashadha", "sun"),
    ("திருவோணம்", "Shravana", "moon"),
    ("அவிட்டம்", "Dhanishta", "mars"),
    ("சதயம்", "Shatabhisha", "rahu"),
    ("பூரட்டாதி", "Purva Bhadrapada", "jupiter"),
    ("உத்திரட்டாதி", "Uttara Bhadrapada", "saturn"),
    ("ரேவதி", "Revati", "mercury"),
]

# Ordered tuple: (key, Tamil name, English name, Tamil abbr)
PLANET_META: List[Tuple[str, str, str, str]] = [
    ("lagna", "லக்னம்", "Lagna (Ascendant)", "ல"),
    ("sun", "சூரியன்", "Sun", "சூ"),
    ("moon", "சந்திரன்", "Moon", "சந்"),
    ("mars", "செவ்வாய்", "Mars", "செ"),
    ("mercury", "புதன்", "Mercury", "பு"),
    ("jupiter", "குரு", "Jupiter", "கு"),
    ("venus", "சுக்கிரன்", "Venus", "சு"),
    ("saturn", "சனி", "Saturn", "ச"),
    ("rahu", "ராகு", "Rahu", "ரா"),
    ("ketu", "கேது", "Ketu", "கே"),
]

MANDI_META: Tuple[str, str, str, str] = ("mandi", "மாந்தி", "Mandi (Gulika)", "மா")

PLANET_META_MAP: Dict[str, Tuple[str, str, str]] = {
    k: (ta, en, abbr) for k, ta, en, abbr in [*PLANET_META, MANDI_META]
}

BHAVA_NAMES: List[Tuple[str, str]] = [
    ("லக்னம் (தனு)", "1st - Lagna / Self"),
    ("தனம் / குடும்பம்", "2nd - Wealth / Family"),
    ("சகோதரம் / தைரியம்", "3rd - Siblings / Courage"),
    ("மாத்ரு / சுகம்", "4th - Mother / Home"),
    ("புத்திர / பூர்வ புண்ணியம்", "5th - Children / Intellect"),
    ("ரோக / ருண / சத்ரு", "6th - Debt / Health / Enemies"),
    ("களத்திரம்", "7th - Spouse / Partnership"),
    ("ஆயுள்", "8th - Longevity / Transformation"),
    ("பாக்கியம் / பித்ரு", "9th - Fortune / Father"),
    ("கர்மம் / தொழில்", "10th - Career / Karma"),
    ("லாபம்", "11th - Gains / Desires"),
    ("விரயம் / மோட்சம்", "12th - Expense / Liberation"),
]


def normalize_deg(deg: float) -> float:
    val = deg % 360.0
    return val if val >= 0 else val + 360.0


def format_dms(deg_in_rasi: float) -> str:
    d = int(deg_in_rasi)
    rem_min = (deg_in_rasi - d) * 60.0
    m = int(rem_min)
    s = int(round((rem_min - m) * 60.0))
    if s == 60:
        s = 0
        m += 1
    if m == 60:
        m = 0
        d += 1
    return f"{d:02d}° {m:02d}′ {s:02d}″"


def rasi_from_longitude(lon: float) -> Tuple[int, str, str, float]:
    norm = normalize_deg(lon)
    idx = int(norm // 30.0) % 12
    deg_in = norm - idx * 30.0
    ta, en = RASIS[idx]
    return idx, ta, en, deg_in


def nakshatra_from_longitude(lon: float) -> Tuple[int, str, str, int]:
    norm = normalize_deg(lon)
    span_nak = 360.0 / 27.0  # 13°20'
    span_pada = span_nak / 4.0  # 3°20'
    nak_idx = int(norm // span_nak) % 27
    pada = int((norm - nak_idx * span_nak) // span_pada) + 1
    pada = min(max(pada, 1), 4)
    ta, en, _lord = NAKSHATRAS[nak_idx]
    return nak_idx, ta, en, pada


def navamsa_rasi_from_longitude(lon: float) -> Tuple[int, str, str]:
    """Traditional Parashara D9 Navamsa sign calculation (3°20' per pada)."""
    norm = normalize_deg(lon)
    pada_total = int(norm // (30.0 / 9.0))  # 0..107
    nav_idx = pada_total % 12
    ta, en = RASIS[nav_idx]
    return nav_idx, ta, en
