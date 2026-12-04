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
    for p in PLACES_CATALOG:
        if p.birthplace.lower() == needle:
            return p
    return None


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
