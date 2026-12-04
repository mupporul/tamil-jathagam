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
from models.types import BirthDetails


def calculate_jathagam_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    birth = BirthDetails(
        name=str(payload.get("name", "Unnamed")),
        gender=str(payload.get("gender", "")),
        date_of_birth=str(payload["date_of_birth"]),
        time_of_birth=str(payload["time_of_birth"]),
        country=str(payload.get("country", "India")),
        state=str(payload.get("state", "Tamil Nadu")),
        district=str(payload.get("district", "Chennai")),
        birthplace=str(payload.get("birthplace", "Chennai")),
        latitude=float(payload.get("latitude", 13.0827)),
        longitude=float(payload.get("longitude", 80.2707)),
        timezone_name=str(payload.get("timezone_name", "Asia/Kolkata")),
        utc_offset_hours=float(payload.get("utc_offset_hours", 5.5)),
        dst_hours=float(payload.get("dst_hours", 0.0)),
    )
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


class _BridgeHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path != "/api/jathagam/calculate":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
            result = calculate_jathagam_payload(body)
            data = json.dumps(result, ensure_ascii=False).encode("utf-8")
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
        print(f"Tamil Jathagam JSON bridge listening on http://127.0.0.1:{port}/api/jathagam/calculate")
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
