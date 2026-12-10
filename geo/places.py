from __future__ import annotations

import gzip
import os
import shutil
import sqlite3
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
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


_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_DB_GZ_PATH = _DATA_DIR / "places.sqlite.gz"
_DB_RAW_PATH = _DATA_DIR / "places.sqlite"
_DB_CACHE_PATH = Path(tempfile.gettempdir()) / "tamil_jathagam_places_v1.sqlite"
_DB_LOCK = threading.Lock()


def _ensure_places_db_path() -> Optional[Path]:
    if _DB_RAW_PATH.is_file():
        return _DB_RAW_PATH
    if not _DB_GZ_PATH.is_file():
        return None
    if _DB_CACHE_PATH.is_file() and _DB_CACHE_PATH.stat().st_size > 1_000_000:
        return _DB_CACHE_PATH
    with _DB_LOCK:
        if _DB_CACHE_PATH.is_file() and _DB_CACHE_PATH.stat().st_size > 1_000_000:
            return _DB_CACHE_PATH
        tmp_path = _DB_CACHE_PATH.with_suffix(f".tmp.{os.getpid()}")
        with gzip.open(_DB_GZ_PATH, "rb") as f_in, open(tmp_path, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        os.replace(tmp_path, _DB_CACHE_PATH)
        return _DB_CACHE_PATH


def _open_places_conn() -> Optional[sqlite3.Connection]:
    db_path = _ensure_places_db_path()
    if db_path is None:
        return None
    con = sqlite3.connect(str(db_path), timeout=5.0)
    con.execute("PRAGMA query_only = ON")
    return con


def _std_offset_for_tz(tz_name: str) -> float:
    if not tz_name:
        return 0.0
    try:
        from zoneinfo import ZoneInfo

        dt = datetime(2024, 1, 15, 12, 0, tzinfo=ZoneInfo(tz_name))
        dst = dt.dst()
        off = dt.utcoffset()
        total = off.total_seconds() / 3600.0 if off else 0.0
        dst_h = dst.total_seconds() / 3600.0 if dst else 0.0
        return total - dst_h
    except Exception:
        return 5.5 if tz_name == "Asia/Kolkata" else 0.0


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
    raw = birthplace.strip()
    if not raw:
        return None
    needle = raw.lower()
    parts = [part.strip() for part in needle.split(",") if part.strip()]
    city_part = parts[0] if parts else needle
    country_part = parts[-1] if len(parts) >= 2 else ""
    state_part = parts[1] if len(parts) >= 3 else ""

    for p in PLACES_CATALOG:
        if p.birthplace.lower() == city_part and (
            not country_part or p.country.lower() == country_part
        ):
            return p
    if not country_part:
        for p in PLACES_CATALOG:
            if p.birthplace.lower() == needle:
                return p

    hits = search_places(raw, limit=5)
    for h in hits:
        if h.birthplace.lower() == city_part:
            if country_part and h.country.lower() != country_part:
                continue
            if state_part and h.state.lower() != state_part:
                continue
            return h
    return hits[0] if hits else None


def format_place_label(place: PlaceRecord) -> str:
    return f"{place.birthplace} , {place.country}" if place.country else place.birthplace


def format_place_suggestion(place: PlaceRecord) -> str:
    if place.state and place.state.lower() != place.birthplace.lower() and place.country:
        return f"{place.birthplace} , {place.state} , {place.country}"
    return format_place_label(place)


def parse_place_text(raw: str) -> Tuple[str, str]:
    text = str(raw or "").strip()
    if not text:
        return "", ""
    if "," in text:
        parts = [p.strip() for p in text.split(",") if p.strip()]
        if len(parts) >= 2:
            return parts[0], parts[-1]
        return parts[0] if parts else "", ""
    return text, ""


def search_places(query: str, limit: int = 15) -> List[PlaceRecord]:
    q_raw = str(query or "").strip()
    if len(q_raw) < 2:
        return list(PLACES_CATALOG[:limit])

    parts = [p.strip().lower() for p in q_raw.split(",") if p.strip()]
    city_q = parts[0] if parts else q_raw.lower()
    ctx_parts = parts[1:]

    con = _open_places_conn()
    if con is not None:
        try:
            hi = city_q + "\uffff"
            sql = """
                SELECT COALESCE(NULLIF(p.name, ''), p.ascii_name), a.name, c.name, p.lat, p.lon, t.name, p.pop
                FROM (
                    SELECT id FROM places WHERE search_name >= ? AND search_name < ?
                    UNION
                    SELECT place_id AS id FROM aliases WHERE alt_name >= ? AND alt_name < ?
                ) hits
                JOIN places p ON p.id = hits.id
                JOIN admins a ON a.id = p.admin_id
                JOIN countries c ON c.id = p.country_id
                JOIN tzs t ON t.id = p.tz_id
            """
            params: List[object] = [city_q, hi, city_q, hi]
            wheres: List[str] = []
            for ctx in ctx_parts:
                wheres.append("(LOWER(c.name) LIKE ? OR LOWER(a.name) LIKE ?)")
                like_val = ctx + "%"
                params.extend([like_val, like_val])
            if wheres:
                sql += " WHERE " + " AND ".join(wheres)
            sql += " ORDER BY (p.search_name = ? AND p.pop >= 20000) DESC, p.pop DESC LIMIT ?"
            params.extend([city_q, max(limit * 2, 20)])

            rows = con.execute(sql, params).fetchall()
            out: List[PlaceRecord] = []
            seen: set[tuple[str, str, str]] = set()
            for name, admin1, country, lat, lon, tz, _pop in rows:
                key = (name.lower(), admin1.lower(), country.lower())
                if key in seen:
                    continue
                seen.add(key)
                out.append(
                    PlaceRecord(
                        country=country,
                        state=admin1 or name,
                        district=admin1 or name,
                        birthplace=name,
                        latitude=float(lat),
                        longitude=float(lon),
                        timezone_name=tz,
                        std_offset_hours=_std_offset_for_tz(tz),
                    )
                )
                if len(out) >= limit:
                    break
            if out:
                return out
        finally:
            con.close()

    out_fb: List[PlaceRecord] = []
    for p in PLACES_CATALOG:
        hay = f"{p.birthplace} {p.district} {p.state} {p.country}".lower()
        if all(part in hay for part in parts):
            out_fb.append(p)
            if len(out_fb) >= limit:
                break
    return out_fb


_TZ_ALIASES = {
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Rangoon": "Asia/Yangon",
    "Europe/Kiev": "Europe/Kyiv",
    "US/Eastern": "America/New_York",
    "US/Central": "America/Chicago",
    "US/Mountain": "America/Denver",
    "US/Pacific": "America/Los_Angeles",
}


def find_nearest_place(latitude: float, longitude: float) -> PlaceRecord:
    """Return the closest populated PlaceRecord to the given (lat, lon)."""
    import math

    lat_f = float(latitude)
    lon_f = float(longitude)
    cos_sq = max(0.05, math.cos(math.radians(lat_f)) ** 2)

    con = _open_places_conn()
    if con is not None:
        try:
            for span in (0.75, 2.5, 8.0):
                sql = """
                    SELECT COALESCE(NULLIF(p.name, ''), p.ascii_name), a.name, c.name, p.lat, p.lon, t.name, p.pop
                    FROM places p
                    JOIN admins a ON a.id = p.admin_id
                    JOIN countries c ON c.id = p.country_id
                    JOIN tzs t ON t.id = p.tz_id
                    WHERE p.lat BETWEEN ? AND ?
                      AND p.lon BETWEEN ? AND ?
                    ORDER BY (((p.lat - ?) * (p.lat - ?)) + ((p.lon - ?) * (p.lon - ?) * ?)) ASC, p.pop DESC
                    LIMIT 1
                """
                row = con.execute(
                    sql,
                    (
                        lat_f - span,
                        lat_f + span,
                        lon_f - span,
                        lon_f + span,
                        lat_f,
                        lat_f,
                        lon_f,
                        lon_f,
                        cos_sq,
                    ),
                ).fetchone()
                if row:
                    name, admin1, country, plat, plon, tz, _pop = row
                    return PlaceRecord(
                        country=country,
                        state=admin1 or name,
                        district=admin1 or name,
                        birthplace=name,
                        latitude=float(plat),
                        longitude=float(plon),
                        timezone_name=tz,
                        std_offset_hours=_std_offset_for_tz(tz),
                    )
        finally:
            con.close()

    return min(
        PLACES_CATALOG,
        key=lambda p: ((p.latitude - lat_f) ** 2) + (((p.longitude - lon_f) ** 2) * cos_sq),
    )


def find_default_place_for_timezone(tz_name: str) -> PlaceRecord:
    """Return a clean representative PlaceRecord for an IANA timezone."""
    raw = str(tz_name or "").strip()
    norm_tz = _TZ_ALIASES.get(raw, raw)
    if norm_tz:
        for p in PLACES_CATALOG:
            if p.timezone_name == norm_tz:
                return p
        con = _open_places_conn()
        if con is not None:
            try:
                row = con.execute(
                    """
                    SELECT COALESCE(NULLIF(p.name, ''), p.ascii_name), a.name, c.name, p.lat, p.lon, t.name
                    FROM places p
                    JOIN admins a ON a.id = p.admin_id
                    JOIN countries c ON c.id = p.country_id
                    JOIN tzs t ON t.id = p.tz_id
                    WHERE t.name = ?
                    ORDER BY p.pop DESC
                    LIMIT 1
                    """,
                    (norm_tz,),
                ).fetchone()
                if row:
                    name, admin1, country, plat, plon, tz = row
                    return PlaceRecord(
                        country=country,
                        state=admin1 or name,
                        district=admin1 or name,
                        birthplace=name,
                        latitude=float(plat),
                        longitude=float(plon),
                        timezone_name=tz,
                        std_offset_hours=_std_offset_for_tz(tz),
                    )
            finally:
                con.close()
    return PLACES_CATALOG[0]


def now_in_timezone(
    timezone_name: str,
    fallback_std_offset: float = 5.5,
) -> Tuple[str, str, float, float]:
    """Return (dob_iso, tob_hms_24h, std_offset_hours, dst_hours) for current moment in zone."""
    from datetime import timedelta, timezone

    tz_norm = _TZ_ALIASES.get(str(timezone_name or "").strip(), str(timezone_name or "").strip())
    if tz_norm:
        try:
            from zoneinfo import ZoneInfo

            dt_loc = datetime.now(ZoneInfo(tz_norm))
            dst = dt_loc.dst()
            utcoff = dt_loc.utcoffset()
            dst_h = dst.total_seconds() / 3600.0 if dst else 0.0
            tot_h = utcoff.total_seconds() / 3600.0 if utcoff else fallback_std_offset
            std_h = tot_h - dst_h
            return dt_loc.strftime("%Y-%m-%d"), dt_loc.strftime("%H:%M:%S"), std_h, dst_h
        except Exception:
            pass
    dt_fb = datetime.now(timezone.utc) + timedelta(hours=float(fallback_std_offset))
    return dt_fb.strftime("%Y-%m-%d"), dt_fb.strftime("%H:%M:%S"), float(fallback_std_offset), 0.0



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
