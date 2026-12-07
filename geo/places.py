from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class PlaceRecord:
    country: str
    state: str
    district: str
    birthplace: str
    latitude: float
    longitude: float
    timezone_name: str
    std_offset_hours: float


PLACES_CATALOG: List[PlaceRecord] = [
    PlaceRecord("India", "Tamil Nadu", "Chennai", "Chennai", 13.0827, 80.2707, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Madurai", "Madurai", 9.9252, 78.1198, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Coimbatore", "Coimbatore", 11.0168, 76.9558, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Tiruchirappalli", "Tiruchirappalli", 10.7905, 78.7047, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Salem", "Salem", 11.6643, 78.1460, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Tirunelveli", "Tirunelveli", 8.7139, 77.7567, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Thanjavur", "Thanjavur", 10.7870, 79.1378, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Kumbakonam", "Kumbakonam", 10.9602, 79.3845, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Erode", "Erode", 11.3410, 77.7172, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Vellore", "Vellore", 12.9165, 79.1325, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Kanchipuram", "Kanchipuram", 12.8342, 79.7036, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Thoothukudi", "Thoothukudi", 8.7642, 78.1348, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Dindigul", "Dindigul", 10.3624, 77.9695, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Nagercoil", "Nagercoil", 8.1833, 77.4119, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Pudukkottai", "Viralimalai", 10.6022, 78.5453, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Tamil Nadu", "Chidambaram", "Chidambaram", 11.3982, 79.6954, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Puducherry", "Puducherry", "Puducherry", 11.9416, 79.8083, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Andhra Pradesh", "NTR", "Vijayawada", 16.5062, 80.6480, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Karnataka", "Bengaluru Urban", "Bengaluru", 12.9716, 77.5946, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Kerala", "Thiruvananthapuram", "Thiruvananthapuram", 8.5241, 76.9366, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Maharashtra", "Mumbai", "Mumbai", 19.0760, 72.8777, "Asia/Kolkata", 5.5),
    PlaceRecord("India", "Delhi", "New Delhi", "New Delhi", 28.6139, 77.2090, "Asia/Kolkata", 5.5),
    PlaceRecord("Sri Lanka", "Northern", "Jaffna", "Jaffna", 9.6615, 80.0255, "Asia/Colombo", 5.5),
    PlaceRecord("Singapore", "Central", "Singapore", "Singapore", 1.3521, 103.8198, "Asia/Singapore", 8.0),
    PlaceRecord("Malaysia", "Kuala Lumpur", "Kuala Lumpur", "Kuala Lumpur", 3.1390, 101.6869, "Asia/Kuala_Lumpur", 8.0),
    PlaceRecord("United Kingdom", "England", "Greater London", "London", 51.5072, -0.1276, "Europe/London", 0.0),
    PlaceRecord("United States", "New York", "New York", "New York", 40.7128, -74.0060, "America/New_York", -5.0),
    PlaceRecord("United States", "California", "Santa Clara", "San Jose", 37.3382, -121.8863, "America/Los_Angeles", -8.0),
    PlaceRecord("Canada", "Ontario", "Toronto", "Toronto", 43.7000, -79.4000, "America/Toronto", -5.0),
]


def get_countries() -> List[str]:
    return sorted({p.country for p in PLACES_CATALOG})


def get_states(country: str) -> List[str]:
    return sorted({p.state for p in PLACES_CATALOG if p.country == country})


def get_districts(country: str, state: str) -> List[str]:
    return sorted({p.district for p in PLACES_CATALOG if p.country == country and p.state == state})


def get_places(country: str, state: str, district: str) -> List[PlaceRecord]:
    return [
        p
        for p in PLACES_CATALOG
        if p.country == country and p.state == state and p.district == district
    ]


def find_place(birthplace: str) -> Optional[PlaceRecord]:
    needle = birthplace.strip().lower()
    if "," in needle:
        parts = [part.strip() for part in needle.split(",", 1)]
        city_part, country_part = parts[0], parts[1]
        for p in PLACES_CATALOG:
            if p.birthplace.lower() == city_part and (
                not country_part or p.country.lower() == country_part
            ):
                return p
        needle = city_part
    for p in PLACES_CATALOG:
        if p.birthplace.lower() == needle:
            return p
    return None


def format_place_label(place: PlaceRecord) -> str:
    return f"{place.birthplace} , {place.country}" if place.country else place.birthplace


def parse_place_text(raw: str) -> Tuple[str, str]:
    text = str(raw or "").strip()
    if not text:
        return "", ""
    if "," in text:
        city, country = text.split(",", 1)
        return city.strip(), country.strip()
    return text, ""


def search_places(query: str, limit: int = 25) -> List[PlaceRecord]:
    q = str(query or "").strip().lower()
    if not q:
        return list(PLACES_CATALOG[:limit])
    out: List[PlaceRecord] = []
    for p in PLACES_CATALOG:
        hay = f"{p.birthplace} {p.district} {p.state} {p.country}".lower()
        if q in hay:
            out.append(p)
            if len(out) >= limit:
                break
    return out


def format_ics_coord(deg_val: float, is_lat: bool = True) -> str:
    hemi = ("N" if deg_val >= 0 else "S") if is_lat else ("E" if deg_val >= 0 else "W")
    abs_val = abs(float(deg_val))
    d = int(abs_val)
    m = int(round((abs_val - d) * 60.0))
    if m == 60:
        d += 1
        m = 0
    return f"{d}.{m}.{hemi}"


def parse_ics_coord(raw: object, is_lat: bool = True) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw or "").strip().upper()
    if not s:
        raise ValueError("Empty coordinate")
    hemi = None
    for ch in ("N", "S", "E", "W"):
        if ch in s:
            hemi = ch
            break
    sign = -1.0 if (hemi in ("S", "W") or s.startswith("-")) else 1.0
    cleaned = s
    for ch in ("N", "S", "E", "W", "+", "-", "°", "'", '"', "′", "″"):
        cleaned = cleaned.replace(ch, " ")
    tokens = [tok for tok in cleaned.replace(":", ".").replace(" ", ".").split(".") if tok]
    if not tokens:
        raise ValueError(f"Invalid coordinate: {raw}")
    if hemi is None and len(tokens) <= 2 and "." in s and ":" not in s and " " not in s.strip():
        return float(s)
    if len(tokens) == 1:
        return sign * float(tokens[0])
    deg = float(tokens[0])
    mins = float(tokens[1]) if len(tokens) > 1 else 0.0
    secs = float(tokens[2]) if len(tokens) > 2 else 0.0
    return sign * (deg + mins / 60.0 + secs / 3600.0)


def format_ics_offset(hours_val: float) -> str:
    hemi = "E" if hours_val >= 0 else "W"
    abs_h = abs(float(hours_val))
    hh = int(abs_h)
    mm = int(round((abs_h - hh) * 60.0))
    if mm == 60:
        hh += 1
        mm = 0
    return f"{hh}.{mm:02d}.{hemi}" if mm else f"{hh}.0.{hemi}"


def parse_ics_offset(raw: object) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw or "").strip().upper()
    if not s:
        return 0.0
    hemi = "W" if "W" in s else ("E" if "E" in s else None)
    sign = -1.0 if (hemi == "W" or s.startswith("-")) else 1.0
    cleaned = s
    for ch in ("E", "W", "+", "-"):
        cleaned = cleaned.replace(ch, " ")
    tokens = [tok for tok in cleaned.replace(":", ".").replace(" ", ".").split(".") if tok]
    if not tokens:
        raise ValueError(f"Invalid offset: {raw}")
    if hemi is None and len(tokens) <= 2 and "." in s and ":" not in s:
        return float(s)
    hh = float(tokens[0])
    mm = float(tokens[1]) if len(tokens) > 1 else 0.0
    return sign * (hh + mm / 60.0)


def compute_timezone_offsets(
    timezone_name: str,
    dob_str: str,
    tob_str: str,
    fallback_std_offset: float = 5.5,
) -> Tuple[float, float]:
    """Return (base_utc_offset_hours, dst_hours) using Python zoneinfo if available."""
    try:
        from zoneinfo import ZoneInfo

        dt_naive = datetime.fromisoformat(f"{dob_str}T{tob_str}")
        tz = ZoneInfo(timezone_name)
        dt_local = dt_naive.replace(tzinfo=tz)
        dst = dt_local.dst()
        utcoff = dt_local.utcoffset()
        dst_hours = dst.total_seconds() / 3600.0 if dst else 0.0
        total_hours = utcoff.total_seconds() / 3600.0 if utcoff else fallback_std_offset
        std_hours = total_hours - dst_hours
        return std_hours, dst_hours
    except Exception:
        return fallback_std_offset, 0.0
