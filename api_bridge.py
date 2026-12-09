"""
Clean JSON API / CLI bridge for future integration with Mupporul (Node/React) or external clients.
Runs strictly using independent Thirukanitha and Vakya calculation engines.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from comparison.diff_engine import compare_charts
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from geo.places import parse_ics_coord, parse_ics_offset, parse_place_text
from models.types import BirthDetails
from panchangam.calendar_builder import (
    compute_gocharam_payload,
    compute_monthly_dual_calendar,
)
from transit.graha_drishti import DEFAULT_PARASHARI_CONVENTIONS
from transit.transit_analysis import analyze_transits_against_natal, generate_tamil_interpretation
from transit.transit_comparison import compare_transit_analyses
from transit.transit_jupiter import compute_transit_jupiter
from transit.transit_saturn import compute_transit_saturn


def _normalize_time_24h(tob_raw: object, ampm_raw: object = None) -> str:
    import re

    s = str(tob_raw or "").strip()
    m_ap = re.search(r"(AM|PM)\s*$", s, flags=re.IGNORECASE)
    ampm = m_ap.group(1).upper() if m_ap else (str(ampm_raw).strip().upper() if ampm_raw else "")
    if ampm not in ("AM", "PM"):
        ampm = ""
    core = re.sub(r"\s*(AM|PM)\s*$", "", s, flags=re.IGNORECASE).strip()

    if ":" not in core and core.isdigit():
        if len(core) == 3:
            core = f"0{core[0]}:{core[1:3]}:00"
        elif len(core) == 4:
            core = f"{core[0:2]}:{core[2:4]}:00"
        elif len(core) == 6:
            core = f"{core[0:2]}:{core[2:4]}:{core[4:6]}"

    parts = core.split(":")
    if len(parts) not in (2, 3):
        return core
    h = int(parts[0])
    m = int(parts[1])
    sec = int(parts[2]) if len(parts) == 3 and parts[2] != "" else 0
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= sec <= 59):
        raise ValueError(f"Invalid time: {tob_raw}")

    if ampm and 1 <= h <= 12:
        if ampm == "AM":
            h = 0 if h == 12 else h
        else:
            h = 12 if h == 12 else h + 12

    return f"{h:02d}:{m:02d}:{sec:02d}"


def _norm_dob_tob(dob_raw: object, tob_raw: object, ampm_raw: object = None) -> tuple[str, str]:
    dob_s = str(dob_raw or "").strip()
    if "/" in dob_s:
        parts = dob_s.split("/")
        if len(parts) == 3 and len(parts[2]) == 4:
            dob_s = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    tob_s = _normalize_time_24h(tob_raw, ampm_raw)
    return dob_s, tob_s


def _birth_from_payload(payload: Dict[str, Any]) -> BirthDetails:
    dob_iso, tob_hms = _norm_dob_tob(
        payload["date_of_birth"],
        payload["time_of_birth"],
        payload.get("ampm"),
    )
    place_raw = payload.get("place") or payload.get("birthplace") or "Chennai"
    city, parsed_country = parse_place_text(str(place_raw))
    country = str(payload.get("country") if payload.get("country") is not None else parsed_country).strip()
    return BirthDetails(
        name=str(payload.get("name") or "").strip(),
        gender=str(payload.get("gender", "")),
        date_of_birth=dob_iso,
        time_of_birth=tob_hms,
        country=country,
        state=str(payload.get("state", "")),
        district=str(payload.get("district", city)),
        birthplace=city or "Chennai",
        latitude=parse_ics_coord(payload.get("latitude", 13.0827), is_lat=True),
        longitude=parse_ics_coord(payload.get("longitude", 80.2707), is_lat=False),
        timezone_name=str(payload.get("timezone_name", "")),
        utc_offset_hours=parse_ics_offset(payload.get("utc_offset_hours", 5.5)),
        dst_hours=parse_ics_offset(payload.get("dst_hours", 0.0)),
    )


def calculate_jathagam_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    birth = _birth_from_payload(payload)
    ayanamsa_label = str(payload.get("ayanamsa_label", "Lahiri / Chitrapaksha"))
    use_true_node = bool(payload.get("use_true_node", True))

    thiru = ThirukanithaEngine().calculate(
        birth, ayanamsa_label=ayanamsa_label, use_true_node=use_true_node
    )
    vakya = VakyaEngine().calculate(birth)
    comparison = compare_charts(thiru, vakya)

    def _serialize_chart(chart) -> Dict[str, Any]:
        out = asdict(chart)
        out["system"] = chart.system.value
        out["verification_status"] = chart.verification_status.value
        return out

    return {
        "birth": asdict(birth),
        "thirukanitha": _serialize_chart(thiru),
        "vakya": _serialize_chart(vakya),
        "comparison": [asdict(row) for row in comparison],
    }


def calculate_transit_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    from datetime import date as _date

    birth = _birth_from_payload(payload)
    ayanamsa_label = str(payload.get("ayanamsa_label", "Lahiri / Chitrapaksha"))
    use_true_node = bool(payload.get("use_true_node", True))
    transit_date = str(payload.get("transit_date") or _date.today().isoformat())
    transit_time = str(payload.get("transit_time") or "06:00:00")
    conv_key = str(payload.get("aspect_convention") or "parashari_standard")
    conv = DEFAULT_PARASHARI_CONVENTIONS.get(conv_key, DEFAULT_PARASHARI_CONVENTIONS["parashari_standard"])
    compute_timeline = bool(payload.get("compute_timeline", True))

    thiru_natal = ThirukanithaEngine().calculate(
        birth, ayanamsa_label=ayanamsa_label, use_true_node=use_true_node
    )
    vakya_natal = VakyaEngine().calculate(birth)

    t_sat = compute_transit_saturn(
        birth,
        thiru_natal,
        transit_date,
        transit_time,
        ayanamsa_label=ayanamsa_label,
        use_true_node=use_true_node,
        compute_timeline=compute_timeline,
    )
    t_jup = compute_transit_jupiter(
        birth,
        thiru_natal,
        transit_date,
        transit_time,
        ayanamsa_label=ayanamsa_label,
        use_true_node=use_true_node,
        compute_timeline=compute_timeline,
    )
    thiru_analysis = analyze_transits_against_natal(thiru_natal, t_sat, t_jup, convention=conv)

    v_sat = compute_transit_saturn(
        birth,
        vakya_natal,
        transit_date,
        transit_time,
        compute_timeline=compute_timeline,
    )
    v_jup = compute_transit_jupiter(
        birth,
        vakya_natal,
        transit_date,
        transit_time,
        compute_timeline=compute_timeline,
    )
    vakya_analysis = analyze_transits_against_natal(vakya_natal, v_sat, v_jup, convention=conv)

    comparison = compare_transit_analyses(thiru_analysis, vakya_analysis)

    def _serialize_analysis(a) -> Dict[str, Any]:
        return asdict(a)

    return {
        "birth": asdict(birth),
        "transit_date": transit_date,
        "transit_time": transit_time,
        "convention": asdict(conv),
        "thirukanitha": _serialize_analysis(thiru_analysis),
        "vakya": _serialize_analysis(vakya_analysis),
        "thirukanitha_interpretation": generate_tamil_interpretation(thiru_analysis),
        "vakya_interpretation": generate_tamil_interpretation(vakya_analysis),
        "comparison": [asdict(r) for r in comparison],
    }


def calculate_gocharam_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    birth = _birth_from_payload(payload)
    return compute_gocharam_payload(birth)


def calculate_calendar_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    from datetime import date as _date

    today = _date.today()
    year = int(payload.get("year") or today.year)
    month = int(payload.get("month") or today.month)
    place_raw = payload.get("place") or payload.get("birthplace") or "Chennai"
    city, parsed_country = parse_place_text(str(place_raw))
    country = str(payload.get("country") if payload.get("country") is not None else parsed_country).strip()
    return compute_monthly_dual_calendar(
        year=year,
        month=month,
        place=city or "Chennai",
        country=country,
        latitude=parse_ics_coord(payload.get("latitude", 13.0827), is_lat=True),
        longitude=parse_ics_coord(payload.get("longitude", 80.2707), is_lat=False),
        timezone_name=str(payload.get("timezone_name", "Asia/Kolkata")),
        utc_offset_hours=parse_ics_offset(payload.get("utc_offset_hours", 5.5)),
        dst_hours=parse_ics_offset(payload.get("dst_hours", 0.0)),
    )


class _BridgeHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path not in (
            "/api/jathagam/calculate",
            "/api/jathagam/transit",
            "/api/jathagam/gocharam",
            "/api/jathagam/calendar",
        ):
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
            if self.path == "/api/jathagam/transit":
                result = calculate_transit_payload(body)
            elif self.path == "/api/jathagam/gocharam":
                result = calculate_gocharam_payload(body)
            elif self.path == "/api/jathagam/calendar":
                result = calculate_calendar_payload(body)
            else:
                result = calculate_jathagam_payload(body)
            data = json.dumps(result, default=lambda o: o.value if hasattr(o, "value") else str(o), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as exc:
            err = json.dumps({"error": str(exc)}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(err)))
            self.end_headers()
            self.wfile.write(err)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--serve":
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 8502
        server = HTTPServer(("127.0.0.1", port), _BridgeHandler)
        print(f"Tamil Jathagam JSON bridge listening on http://127.0.0.1:{port}/api/jathagam/{{calculate,transit}}")
        server.serve_forever()
    else:
        sample = {
            "name": "CLI Verification",
            "date_of_birth": "1995-05-15",
            "time_of_birth": "06:30:00",
            "latitude": 13.0827,
            "longitude": 80.2707,
        }
        print(json.dumps(calculate_jathagam_payload(sample), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
