"""
Generates an honest side-by-side comparison report between:
  Engine A: Thirukanitha (Swiss Ephemeris Drik Ganita, Lahiri Ayanamsa)
  Engine B: Vakya / Surya Siddhanta (Mandaphala + Sighraphala + Carakhanda Rasimana)
for identical birth details (1995-05-15 06:30:00 IST, Chennai).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from comparison.diff_engine import compare_charts
from engines.thirukanitha import ThirukanithaEngine
from engines.vakya import VakyaEngine
from models.types import BirthDetails
from transit.transit_analysis import analyze_transits_against_natal
from transit.transit_comparison import compare_transit_analyses
from transit.transit_jupiter import compute_transit_jupiter
from transit.transit_saturn import compute_transit_saturn


def main() -> None:
    birth = BirthDetails(
        name="Benchmark Sample",
        gender="",
        date_of_birth="1995-05-15",
        time_of_birth="06:30:00",
        country="India",
        state="Tamil Nadu",
        district="Chennai",
        birthplace="Chennai",
        latitude=13.0827,
        longitude=80.2707,
        timezone_name="Asia/Kolkata",
        utc_offset_hours=5.5,
        dst_hours=0.0,
    )

    thiru = ThirukanithaEngine().calculate(birth, ayanamsa_label="Lahiri / Chitrapaksha", use_true_node=True)
    vakya = VakyaEngine().calculate(birth)

    print("=== SAMPLE BENCHMARK: 1995-05-15 06:30:00 IST | Chennai (13.0827 N, 80.2707 E) ===")
    print(f"Thirukanitha Status: {thiru.verification_status.value}")
    print(f"Vakya Status:        {vakya.verification_status.value}")
    for flg in vakya.flags:
        print(f"  [Vakya Flag] {flg.code}: {flg.message_en}")
    print()

    rows = compare_charts(thiru, vakya)
    print(f"{'Field':<22} | {'Thirukanitha':<26} | {'Vakya (Surya Siddhanta)':<26} | {'Delta':<16}")
    print("-" * 98)
    for r in rows:
        print(f"{r.label_en:<22} | {r.thirukanitha_val:<26} | {r.vakya_val:<26} | {r.delta_deg_str:<16}")

    if thiru.panchangam and vakya.panchangam:
        print("\n--- Panchangam ---")
        print(f"Thithi:    Thiru={thiru.panchangam.thithi_en} | Vakya={vakya.panchangam.thithi_en}")
        print(f"Nakshatra: Thiru={thiru.panchangam.nakshatra_en} (P{thiru.panchangam.pada}) | Vakya={vakya.panchangam.nakshatra_en} (P{vakya.panchangam.pada})")
        print(f"Sunrise:   Thiru={thiru.panchangam.sunrise} | Vakya={vakya.panchangam.sunrise}")

    # Transit Saturn & Jupiter Graha Drishti Check (2024-08-15)
    t_sat = compute_transit_saturn(birth, thiru, "2024-08-15", "06:00:00")
    t_jup = compute_transit_jupiter(birth, thiru, "2024-08-15", "06:00:00")
    v_sat = compute_transit_saturn(birth, vakya, "2024-08-15", "06:00:00")
    v_jup = compute_transit_jupiter(birth, vakya, "2024-08-15", "06:00:00")
    t_an = analyze_transits_against_natal(thiru, t_sat, t_jup)
    v_an = analyze_transits_against_natal(vakya, v_sat, v_jup)

    print("\n=== TRANSIT SATURN & JUPITER GRAHA DRISHTI (2024-08-15) ===")
    for trow in compare_transit_analyses(t_an, v_an):
        print(f"{trow.feature_en:<24} | {trow.thirukanitha_val:<34} | {trow.vakya_val:<34}")


if __name__ == "__main__":
    main()
