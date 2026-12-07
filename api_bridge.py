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
from transit.graha_drishti import DEFAULT_PARASHARI_CONVENTIONS
from transit.transit_analysis import analyze_transits_against_natal, generate_tamil_interpretation
from transit.transit_comparison import compare_transit_analyses
from transit.transit_jupiter import compute_transit_jupiter
from transit.transit_saturn import compute_transit_saturn


def _norm_dob_tob(dob_raw: object, tob_raw: object) -> tuple[str, str]:
    dob_s = str(dob_raw or "").strip()
    if "/" in dob_s:
        parts = dob_s.split("/")
        if len(parts) == 3 and len(parts[2]) == 4:
            dob_s = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    tob_s = str(tob_raw or "").strip()
    if len(tob_s) == 5 and tob_s.count(":") == 1:
        tob_s = f"{tob_s}:00"
    elif len(tob_s) == 4 and tob_s.count(":") == 1:
        tob_s = f"0{tob_s}:00"
    return dob_s, tob_s


def _birth_from_payload(payload: Dict[str, Any]) -> BirthDetails:
    dob_iso, tob_hms = _norm_dob_tob(payload["date_of_birth"], payload["time_of_birth"])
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


class _BridgeHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path not in ("/api/jathagam/calculate", "/api/jathagam/transit"):
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
            if self.path == "/api/jathagam/transit":
                result = calculate_transit_payload(body)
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
